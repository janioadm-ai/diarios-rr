"""Listas para revisão por Márcio. A planilha final é produzida apenas por aprovar.py."""

from mapa import *


def separar(dados, out):
    orig = [x for x in dados["registros"] if x["grupo"] == "Extrato"]
    keys = "id ato ano data_ato veiculo publicacao edicao pagina pagina_pdf estado classe ementa link ficha alertas portal".split()
    for nome, rs in [
        (
            "pendentes_com_pagina",
            [
                a
                for a in orig
                if a["estado"] == "Texto localizado" and a["portal"] == "nao_localizado"
            ],
        ),
        (
            "decretos_prioritarios",
            [
                a
                for a in orig
                if a["serie"] == "E"
                and a["classe"]
                in (
                    "Regulamentação",
                    "Tributário",
                    "Possível norma geral",
                    "Execução orçamentária",
                    "Competência administrativa",
                )
            ],
        ),
        (
            "leis_ale_para_revisao",
            [
                a
                for a in orig
                if a["estado"] == "Texto localizado"
                and a["veiculo"] == "ALE"
                and a["serie"] != "E"
                and a["portal"] == "nao_localizado"
                and a["ementa"]
                and not a["externa_atual"]
            ],
        ),
        ("releitura_doe", [a for a in orig if a["veiculo"] == "DOE" and a["link"]]),
        ("conferir_divergencias", [a for a in orig if a["alertas"]]),
        ("diferencas_portal", [a for a in orig if a["portal"] != "nao_localizado"]),
        ("completar_externas", [a for a in orig if a["externa_atual"] and a["link"]]),
    ]:
        gravar(out / (nome + ".csv"), csv_bytes(rs, keys))
    linhas = []
    for y in sorted(set(a["ano_estimado"] for a in orig), reverse=True):
        for ser in ["lei", "lc", "E"]:
            rs = [r for r in orig if r["ano_estimado"] == y and r["serie"] == ser]
            if not rs:
                continue
            linhas.append(
                dict(
                    ano_estimado=y,
                    tipo=ROT[ser],
                    extrato=len(rs),
                    sapl=sum(bool(a["sapl_id"]) for a in rs),
                    ale=sum(bool(a["link"]) and a["veiculo"] == "ALE" for a in rs),
                    doe=sum(bool(a["link"]) and a["veiculo"] == "DOE" for a in rs),
                    sefaz=sum("sefaz.rr.gov.br" in a["ficha"] for a in rs),
                    portal_privado=sum(bool(a["referencia_publica"]) for a in rs),
                    localizados=sum(a["estado"] == "Texto localizado" for a in rs),
                    revisar=sum(a["estado"] == "Revisar" for a in rs),
                )
            )
    gravar(out / "cobertura_por_fonte.csv", csv_bytes(linhas, list(linhas[0])))
    vincs = [
        dict(
            id=r["id"],
            ato=r["ato"],
            ano=r["ano"],
            relacao_a_revisar=v,
            fonte=r["ficha"] or r["link"],
        )
        for r in dados["registros"]
        for v in r["relacoes"]
    ]
    gravar(
        out / "relacoes.csv",
        csv_bytes(vincs, ["id", "ato", "ano", "relacao_a_revisar", "fonte"]),
    )
    sugs = [
        dict(
            id=r["id"],
            ato=r["ato"],
            ano=r["ano"],
            data_indicada=r["referencia_publica"][0],
            link=r["referencia_publica"][1],
        )
        for r in orig
        if r["referencia_publica"]
    ]
    gravar(
        out / "metadados_publicos.csv",
        csv_bytes(sugs, ["id", "ato", "ano", "data_indicada", "link"]),
    )
    if len(orig) != 1260 or len({x["id"] for x in orig}) != 1260:
        raise ValueError("Conferir alterações da lista original")


if __name__ == "__main__":
    import sys

    out = Path(sys.argv[1])
    separar(ler(out / "mapa.json"), out)
