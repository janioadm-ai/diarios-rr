"""Somente títulos, URLs e datas visíveis no catálogo gratuito. Não segue links de assinantes."""

from coleta import *
import html

DOM = "https://www.normasbrasil.com.br"


def metadados(c, y, pag=1):
    arq = c.p / "publicos" / f"{y}-{pag}.json"
    if not arq.exists():
        url = f"{DOM}/normas/estadual/roraima/decreto/{y}_38_23.html" + (
            f"?pag={pag}" if pag > 1 else ""
        )
        tmp = c.pegar("temp-nb/" + str(y) + "-" + str(pag) + ".html", url)
        if not tmp:
            return {}
        t = tmp.read_bytes().decode("latin1")
        tmp.unlink(missing_ok=True)
        if "Estado de Roraima" not in t:
            return {}
        entradas = []
        for m in re.finditer(
            r'<h5>\s*<a href="(/norma/decreto-[^"]*?-rr_\d+.html)">([^<]+)</a></h5>\s*<p class="datado[^"]*">([^<]+)',
            t,
        ):
            titulo = html.unescape(m[2])
            n = re.search(r"(?i)decreto n[º°o. ]*([\d.]+)\s*-\s*e\b", titulo)
            dp = re.search(r"(\d{1,2}) (\w{3}) (\d{4})", m[3])
            if not n or not dp:
                continue
            meses = "jan fev mar abr mai jun jul ago set out nov dez".split()
            if dp[2] not in meses:
                continue
            d = f"{dp[3]}-{meses.index(dp[2]) + 1:02}-{int(dp[1]):02}"
            entradas.append([int(n[1].replace(".", "")), d, DOM + m[1]])
        total = max([int(i) for i in re.findall(r"_38_23.html\?pag=(\d+)", t)] + [1])
        salvar(arq, {"itens": entradas, "paginas": min(total, 25), "url": url})
    return ler(arq)


def catalogar(c, ano):
    y = metadados(c, ano)
    for i in range(2, y.get("paginas", 1) + 1):
        if c.n >= c.limite:
            break
        metadados(c, ano, i)


def secundarias(cache):
    return {
        str(n): [d, url]
        for p in sorted((cache / "publicos").glob("*.json"))
        for n, d, url in ler(p)["itens"]
    }
