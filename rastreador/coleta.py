"""Leitura de fontes oficiais públicas. Cache em disco. Nenhum login."""

import json, os, re, time, threading, tempfile, ssl, urllib.request, urllib.parse, urllib.error
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from datetime import datetime, timezone

SAPL = "https://sapl.al.rr.leg.br"
ALE = "https://diarios.al.rr.leg.br/api/v1/portal/diarios"
DOE = "https://www.imprensaoficial.rr.gov.br"
SF = "https://sefaz.rr.gov.br/downloads/legislacao?dir=02%20-%20LEGISLACAO%20ESTADUAL%2F07%20-%20DECRETOS"
CAT = SAPL + "/api/norma/normajuridica/?format=json&get_all=True"
# Consultas ao SAPL suspensas até a Assembleia autorizar o acesso automatizado (a API recusa os servidores do
# GitHub com erro 403). Enquanto isso, vale a cópia guardada em semente/sapl.json. Para religar depois da
# autorização, use CONSULTAR_SAPL=sim (no GitHub, em .github/workflows/rastrear-normas.yml) e ajuste a
# frequência e o intervalo ao que a Casa definir.
CONSULTAR_SAPL = os.environ.get("CONSULTAR_SAPL", "nao").strip().lower() == "sim"
HOSTS = {
    "sapl.al.rr.leg.br",
    "al.rr.leg.br",
    "diarios.al.rr.leg.br",
    "www.imprensaoficial.rr.gov.br",
    "sefaz.rr.gov.br",
    "www.sefaz.rr.gov.br",
    "seplan.rr.gov.br",
    "diarios-rr.pages.dev",
    "www.normasbrasil.com.br",
}


def seguro(url):
    u = urllib.parse.urlparse(url)
    return (
        u.scheme == "https"
        and u.hostname in HOSTS
        and u.netloc == u.hostname
        and not u.username
    )


def suspenso(url):
    """Verdadeiro para os endereços do SAPL enquanto as consultas a ele estiverem suspensas."""
    return (
        not CONSULTAR_SAPL
        and urllib.parse.urlparse(url).hostname == urllib.parse.urlparse(SAPL).hostname
    )


class Redirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not seguro(newurl) or suspenso(newurl):
            raise ValueError("Redirecionamento não previsto")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def gravar(p, b):
    p = Path(p)
    p.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(b)
    os.replace(f.name, p)


def salvar(p, x):
    gravar(p, json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode())


def ler(p, padrao=None):
    return (
        json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).is_file() else padrao
    )


def chave(x):
    n = str(x["numero"]).replace(".", "").strip()
    return ("lei" if x["tipo"] == 2 else "lc", int(n) if n.isdigit() else n)


def catalogo(dados):
    return {
        chave(k): k
        for k in dados
        if k["tipo"] in [2, 3]
        and k["esfera_federacao"] == "E"
        and int(k["ano"]) >= 1988
    }


def oficial(x):
    v = re.sub("[^A-Z]", "", x["veiculo_publicacao"].upper())
    return "ALE" if "AL" in v else "DOE" if v in ("DOE", "DOERR") else ""


def integral(x):
    u = (x.get("texto_integral") or "").replace("http://", "https://")
    return (
        u
        if u.startswith(SAPL + "/media/sapl/public/normajuridica/")
        and u.lower().endswith(".pdf")
        else ""
    )


def mes(m):
    return ALE + "?mes=" + str(int(m[5:7])) + "&ano=" + m[:4]


def doe(d):
    return (
        DOE
        + "/_edicoes/"
        + d[:4]
        + "/"
        + d[5:7]
        + "/doe-"
        + d.replace("-", "")
        + ".pdf"
    )


def sefaz(ano):
    return SF + "%2F" + str(ano)


class Coleta:
    def __init__(self, pasta, limite=10000):
        self.p = Path(pasta)
        self.p.mkdir(exist_ok=True, parents=True)
        self.locks = defaultdict(threading.Lock)
        self.ult = defaultdict(float)
        self.global_lock = threading.Lock()
        self.limite = limite
        self.n = 0
        self.erros = []
        self.pausas = {}
        self.http = urllib.request.build_opener(Redirecionar())

    def pegar(self, nome, url, renovar=False):
        arq = self.p / nome
        if not renovar and arq.exists():
            return arq
        if not url or not seguro(url):
            return None
        if suspenso(url):
            return arq if arq.exists() else None
        host = urllib.parse.urlparse(url).hostname
        with self.global_lock:
            if self.n >= self.limite:
                return None
            self.n += 1
        with self.locks[host]:
            if self.pausas.get(host, 0) > time.monotonic():
                return None
            time.sleep(max(0, self.ult[host] + 1.15 - time.monotonic()))
            self.ult[host] = time.monotonic()
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Consulte-o-DOE-RR/1.0 (pesquisa de normas publicas; github.com/janioadm-ai/diarios-rr)"
                },
            )
            with self.http.open(req, timeout=85) as f:
                if not seguro(f.geturl()):
                    raise ValueError("host")
                b = f.read(160 * 1024 * 1024 + 1)
            if len(b) > 160 * 1024 * 1024:
                raise ValueError("Arquivo acima de 160 MiB")
            if nome.endswith(".json"):
                j = json.loads(b)
                if nome == "portal.json":
                    if (
                        not isinstance(j, dict)
                        or not j.get("lacunas")
                        or not all(
                            isinstance(r, dict)
                            and {"serie", "numero", "ano", "situacao"} <= r.keys()
                            for r in j["lacunas"]
                        )
                    ):
                        raise ValueError("Lista de pendências inválida")
                if nome.startswith("mes/") and not isinstance(j.get("data"), list):
                    raise ValueError("Calendário inválido")
                if nome == "sapl.json":
                    if not isinstance(j, list) or len(catalogo(j)) < 2500:
                        raise ValueError("Catálogo incompleto")
                    campos = "id texto_integral numero ano esfera_federacao data data_publicacao veiculo_publicacao pagina_inicio_publicacao pagina_fim_publicacao ementa observacao tipo".split()
                    salvar(
                        arq,
                        [
                            {k: x.get(k) for k in campos}
                            for x in j
                            if x["tipo"] in [2, 3]
                        ],
                    )
                    return arq
            if nome.endswith(".pdf"):
                if not b.lstrip().startswith(b"%PDF") or b"%%EOF" not in b[-5000:]:
                    raise ValueError("PDF inválido")
                if re.search(
                    rb"/S\s*/(?:JavaScript|Launch|SubmitForm|ImportData)\b|/JS\s*[(<]",
                    b,
                ):
                    raise ValueError("PDF com ação ativa")
            gravar(arq, b)
            return arq
        except Exception as e:
            if getattr(e, "code", None) == 429:
                self.pausas[host] = time.monotonic() + 120
            with self.global_lock:
                self.erros.append((nome, str(e)))
                with open(self.p / "erros.log", "a", encoding="utf8") as f:
                    print(
                        datetime.now(timezone.utc).isoformat(),
                        nome,
                        url,
                        str(e)[:180],
                        file=f,
                    )
            return arq if arq.exists() else None

    def lote(self, pares, n=3):
        pares = list(dict.fromkeys(pares))
        with ThreadPoolExecutor(n) as pool:
            list(pool.map(lambda x: self.pegar(*x), pares))


def consulta(serie, n, ano):
    termo = (
        {"lei": "", "lc": "Lei Complementar ", "E": "Decreto "}[serie]
        + (f"{n:,}".replace(",", ".") if isinstance(n, int) else n)
        + ("-E" if serie == "E" else "")
    )
    return (
        ALE.rsplit("/", 1)[0]
        + "/pesquisa?q="
        + urllib.parse.quote(termo)
        + "&ano="
        + str(ano)
    )


def pesquisar(c, s, it):
    serie, n, ano = it
    if not isinstance(n, int):
        return
    caminho = "busca/" + serie + str(n) + "-" + str(ano) + ".json"
    arq = c.pegar(caminho, consulta(serie, n, ano))
    if not arq:
        return
    for d in ler(arq).get("data", [])[:8]:
        t = (
            " ".join(
                "".join(y["texto"] for y in a["segmentos"])
                for a in d.get("trechos", [])
            )
            .upper()
            .replace(".", "")
        )
        if serie == "E" or re.search(
            r"LEI\s*(?:COMPLEMENTAR\s*)?(?:N[^0-9]{0,5})?0*" + str(n) + r"\b", t
        ):
            c.pegar("ale/" + str(int(d["id"])) + ".pdf", d["url"])
