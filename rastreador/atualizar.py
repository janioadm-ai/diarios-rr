"""Pesquisa incremental. Execute no projeto com python rastreador/atualizar.py --ajuda."""

import argparse, random, datetime as dt, shutil
from mapa import *
from candidatos import separar
from publico import catalogar, metadados, secundarias


def etapas(c, origem, limite, ocr_pag, offline):
    if not offline:
        c.pegar("sapl.json", CAT, True)
        if origem and origem.is_file():
            atual = ler(origem)
            if not isinstance(atual.get("lacunas"), list):
                raise ValueError("Lista de lacunas inválida")
            salvar(c.p / "portal.json", atual)
        else:
            c.pegar("portal.json", PORTAL, True)
    if not ler(c.p / "portal.json", {}).get("lacunas"):
        raise RuntimeError(
            "Lista do portal indisponível. Preserve a última consulta e tente novamente."
        )
    if not (c.p / "sapl.json").exists():
        raise RuntimeError(
            "SAPL indisponível e sem cópia local. Último painel preservado."
        )
    base = ler(ROOT / "lista.json")
    s = catalogo(ler(c.p / "sapl.json"))
    chaves = set(map(cod, base))
    outras = [
        r
        for r in ler(c.p / "portal.json", {}).get("lacunas", [])
        if r["serie"] in ROT and cod(r) not in chaves
    ]
    hoje = dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).date()
    rota = hoje.toordinal()
    if not offline:
        # Índices públicos em rodízio. Os metadados privados nunca aprovam atos.
        ano_web = 1991 + rota % max(1, hoje.year - 1990)
        for ano in (hoje.year, ano_web):
            f = c.p / "publicos" / f"{ano}-1.json"
            if (
                f.exists()
                and dias(
                    dt.date.fromtimestamp(f.stat().st_mtime).isoformat(),
                    hoje.isoformat(),
                )
                >= 1
            ):
                f.rename(f.with_suffix(".bak"))
            metadados(c, ano)
            if not f.exists() and f.with_suffix(".bak").exists():
                f.with_suffix(".bak").rename(f)
        filas = defaultdict(list)
        done = set()

        def fila(g, p, u, refazer=False):
            if p in done or not u or suspenso(u):
                return
            done.add(p)
            if not (c.p / p).exists() or refazer:
                filas[g].append((p, u, refazer))

        # Catalogar novas edições mensais e revisitar uma parcela dos índices a cada dia.
        for y in range(hoje.year, 1987, -1):
            fila(
                "sefaz",
                f"sefaz/{y}.html",
                sefaz(y),
                y == hoje.year or y % 40 == rota % 40,
            )
        for n, (d, url) in secundarias(c.p).items():
            if ("E", int(n)) in chaves:
                fila("fisco", "doe/" + d + ".pdf", doe(d))
        atual = hoje.isoformat()[:7]
        fila("mes", "mes/" + atual + ".json", mes(atual), True)
        datas = {}
        for r in base + outras:
            x = s.get(cod(r))
            if x:
                d = x.get("data_publicacao")
                if oficial(x) == "ALE" and d:
                    m = d[:7]
                    datas[d] = 1
                    fila("mes", "mes/" + m + ".json", mes(m))
                elif oficial(x) == "DOE" and d:
                    fila("doe", "doe/" + d + ".pdf", doe(d))
                fila("sapl", "sapl/" + str(x["id"]) + ".pdf", integral(x))
            if r["serie"] == "E":
                for a in r.get("citacoes", []):
                    if r.get("entre") and dias(a["data"], r["entre"][0]) < 14:
                        fila("pistas", "doe/" + a["data"] + ".pdf", doe(a["data"]))
                if (
                    r.get("entre")
                    and r.get("situacao", "nao_localizado") == "nao_localizado"
                ):
                    for d in r["entre"]:
                        fila("periodo", "doe/" + d + ".pdf", doe(d))
        for x in sorted(s.values(), key=lambda t: (t["ano"] >= 1998, -t["ano"])):
            fila("historico", "sapl/" + str(x["id"]) + ".pdf", integral(x))
        for n, a in indice_fazenda(c.p).items():
            if ("E", n) not in chaves:
                continue
            ext = a[0]["nome"].rsplit(".", 1)[-1].lower()
            if ext in ["pdf", "doc", "docx"]:
                fila("docs", f"fiscal/{n}.{ext}", a[0]["url"])
        for m in memoria_fiscal(c.p).values():
            d = m["publicacao"]
            if d:
                fila("fisco", "doe/" + d + ".pdf", doe(d))
        for a in ler(ROOT / "leis.json", {}).values():
            if a.get("arquivo") and a.get("ficha"):
                fila("anexos", a["arquivo"], a["ficha"])
        # Retoma a fila preservando um intervalo para erros repetidos e páginas ainda indisponíveis.
        recusas = ler(c.p / "tentativas.json", {})

        def pode(p):
            return not recusas.get(p) or dias(recusas[p], hoje.isoformat()) >= 7

        def baixar(pares):
            c.lote([a for a in pares if pode(a[0])][: max(c.limite - c.n, 0)])

        baixar(filas.pop("mes", [])[: max(2, limite // 6)])
        datasale, _ = periodos(c.p)
        for d in datas:
            for a in datasale.get(d, []):
                fila("ale", "ale/" + a["url"].split("/")[-2] + ".pdf", a["url"])
        pendentes = [
            r
            for r in base + outras
            if (cod(r) not in s or not oficial(s[cod(r)]))
            and r.get("situacao", "nao_localizado") == "nao_localizado"
        ]
        if pendentes:
            j = rota * 8 % len(pendentes)
            for r in (pendentes + pendentes)[j : j + min(8, len(pendentes))]:
                if c.n >= c.limite:
                    break
                busca = (
                    c.p
                    / "busca"
                    / (r["serie"] + str(r["numero"]) + "-" + str(r["ano"]) + ".json")
                )
                if (
                    busca.exists()
                    and dias(
                        dt.date.fromtimestamp(busca.stat().st_mtime).isoformat(),
                        hoje.isoformat(),
                    )
                    >= 30
                ):
                    busca.rename(busca.with_suffix(".bak"))
                pesquisar(c, s, (r["serie"], r["numero"], r["ano"]))
                if not busca.exists() and busca.with_suffix(".bak").exists():
                    busca.with_suffix(".bak").rename(busca)
        ordem = [
            "ale",
            "pistas",
            "sapl",
            "sefaz",
            "doe",
            "docs",
            "anexos",
            "fisco",
            "periodo",
            "historico",
        ]
        pares = []
        for i in range(max(map(len, filas.values()), default=0)):
            for k in ordem:
                if i < len(filas[k]):
                    pares.append(filas[k][i])
        baixar(pares)
        if c.n < c.limite:
            catalogar(c, ano_web)
        for p, _ in c.erros:
            recusas[p] = hoje.isoformat()
        salvar(c.p / "tentativas.json", recusas)
    digitalizar(c.p, base + outras, ocr_pag)


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ajuda", action="help")
    p.add_argument("--cache", type=Path, default=Path("arquivo-rr"))
    p.add_argument("--saida", type=Path, default=Path("resultado-rr"))
    p.add_argument(
        "--limite",
        type=int,
        default=100,
        help="Máximo aproximado de consultas por execução",
    )
    p.add_argument(
        "--ocr",
        type=int,
        default=0,
        help="Páginas sem texto por PDF para reconhecimento em português",
    )
    p.add_argument("--offline", action="store_true")
    p.add_argument("--portal", type=Path)
    a = p.parse_args()
    c = Coleta(a.cache, max(2, a.limite))
    etapas(c, a.portal, a.limite, a.ocr, a.offline)
    anterior = ler(a.saida / "mapa.json") or ler(c.p / "ultimo-mapa.json", {})
    m = gravar_mapa(c.p, a.saida)
    prev = {r["id"]: r for r in anterior.get("registros", [])}
    mudancas = []
    for r in m["registros"]:
        prev_r = prev.pop(r["id"], {})
        for k in (
            (
                "estado",
                "link",
                "portal",
                "edicao",
                "pagina",
                "classe",
                "data_ato",
                "publicacao",
                "alertas",
            )
            if prev_r
            else ("estado",)
        ):
            if r[k] != prev_r.get(k):
                mudancas.append(
                    dict(
                        id=r["id"],
                        ato=r["ato"],
                        campo=k,
                        antes=prev_r.get(k, ""),
                        depois=r[k],
                        fonte=r["link"] or r["ficha"],
                    )
                )
    for r in prev.values():
        mudancas.append(
            dict(
                id=r["id"],
                ato=r["ato"],
                campo="presença no catálogo",
                antes=r["grupo"],
                depois="ausente no novo lote",
                fonte=r["link"] or r["ficha"],
            )
        )
    delta = csv_bytes(mudancas, ["id", "ato", "campo", "antes", "depois", "fonte"])
    gravar(a.saida / "mudancas.csv", delta)
    if not a.offline:
        chave = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        gravar(c.p / "historico" / (chave + ".csv"), delta)
        salvar(c.p / "ultimo-mapa.json", m)

    separar(m, a.saida)
    salvar(
        a.saida / "execucao.json",
        {
            "dia": m["gerado"],
            "consultas": c.n,
            "falhas": c.erros,
            "ocr_max_por_edicao": a.ocr,
            "offline": a.offline,
        },
    )
    print(
        len(c.erros),
        "falhas. Conferir execucao.json e o arquivo de erros na pasta de coleta.",
    )


if __name__ == "__main__":
    principal()
