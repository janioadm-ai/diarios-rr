"""Gera nova cópia para revisão. Nunca sobrescreve o CSV de produção."""

import argparse, io, csv
from mapa import *


def preparar(mapa, selecao, atual, destino):
    if destino.exists():
        raise ValueError("Escolha outro destino. O arquivo já existe.")
    rows = ler(mapa)["registros"]
    with atual.open("r", encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f, delimiter=";")
        if rd.fieldnames != CAMPOS:
            raise ValueError("Layout do projeto mudou. Conferir antes de importar.")
        orig = list(rd)
    chaves = {(r["tipo"], int(r["numero"].replace(".", ""))) for r in orig}
    n = 0
    vistos = set()
    completadas = 0
    idx = {x["id"]: x for x in rows}
    for sel in ler(selecao):
        r = idx[sel["id"]]
        if r["id"] in vistos:
            raise ValueError("Seleção repetida")
        vistos.add(r["id"])
        if not (
            r["grupo"] == "Extrato"
            and r["portal"] in ("nao_localizado", "fora_do_doe")
            and r["estado"] == "Texto localizado"
            and r["veiculo"] == "ALE"
            and r["serie"] in ["lei", "lc"]
            and r["pagina"]
            and r["edicao"]
            and r["publicacao"]
            and not r["alertas"]
        ):
            raise ValueError("Caso não elegível " + r["ato"])
        if not re.fullmatch(
            r"https://diarios\.al\.rr\.leg\.br/api/v1/portal/diarios/\d+/pdf#page=\d+",
            r["link"],
        ):
            raise ValueError("Fonte inesperada")
        prova = "|".join(
            map(
                str,
                [
                    r["link"],
                    r["data_ato"],
                    r["edicao"],
                    r["pagina"],
                    r["ocorrencias"][0]["sha256"],
                ],
            )
        )
        if prova != sel["prova"]:
            raise ValueError("A evidência mudou. Conferir novamente.")
        if sel.get("acao", "incluir") not in ("incluir", "completar"):
            raise ValueError("Ação não prevista")
        if sel.get("acao") == "completar":
            if not r.get("externa_atual"):
                raise ValueError("Registro sem indicação anterior")
            poss = [
                linha
                for linha in orig
                if (linha["tipo"], int(str(linha["numero"]).replace(".", "")))
                == (r["tipo"], r["numero"])
            ]
            if len(poss) != 1:
                raise ValueError("Conferir a linha atual de " + r["ato"])
            atualizada = poss[0]
            antes = atualizada.copy()
            campos = {
                "ano": str(r["ano"]),
                "data_ato": r["data_ato"],
                "pagina": str(r["pagina"]),
                "data_publicacao": r["publicacao"],
                "veiculo": "Diário da ALE",
            }
            for k, v in campos.items():
                if atualizada[k] and atualizada[k] != v:
                    raise ValueError("Conflito em " + k + " para " + r["ato"])
                if v:
                    atualizada[k] = v
            antigo = atualizada["link"]
            if antigo not in (
                "",
                r["link"],
                r["ficha"],
                r["externa_atual"].get("link"),
            ):
                raise ValueError("O link anterior mudou. Conferir a fonte.")
            adendo = "Diário da ALE, edição " + r["edicao"] + ". " + r["ficha"]
            if adendo not in atualizada["observacao"]:
                atualizada["observacao"] = (
                    atualizada["observacao"] + " | " + adendo
                ).strip(" |")
            if (
                antigo
                and antigo != r["link"]
                and antigo not in atualizada["observacao"]
            ):
                atualizada["observacao"] += " | " + antigo
            atualizada["link"] = r["link"]
            completadas += int(antes != atualizada)
            continue
        if r.get("externa_atual") or r["portal"] != "nao_localizado":
            raise ValueError("Use a opção de completar o cadastro existente")
        if (r["tipo"], r["numero"]) in chaves:
            print("Mantida linha existente:", r["ato"])
            continue
        if not r["ementa"]:
            raise ValueError("Conferir ementa antes de incluir " + r["ato"])
        orig.append(
            dict(
                tipo=r["tipo"],
                numero=r["numero"],
                ano=r["ano"],
                data_ato=r["data_ato"],
                assunto=r["ementa"],
                veiculo="Diário da ALE",
                data_publicacao=r["publicacao"],
                pagina=r["pagina"],
                link=r["link"],
                observacao="Diário da ALE, edição " + r["edicao"] + ". " + r["ficha"],
            )
        )
        chaves.add((r["tipo"], r["numero"]))
        n += 1
    if not vistos:
        raise ValueError("Seleção vazia")
    destino.parent.mkdir(exist_ok=True, parents=True)
    with destino.open("xb") as f:
        f.write(csv_bytes(orig, CAMPOS))
    print("Linhas novas:", n, "| Completadas:", completadas, "| Total:", len(orig))
    return n


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ["mapa", "selecao", "atual", "destino"]:
        p.add_argument(arg, type=Path)
    preparar(**vars(p.parse_args()))
