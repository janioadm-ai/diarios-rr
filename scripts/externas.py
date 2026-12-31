"""Leis (e outros atos) publicados FORA do Diário Oficial do Executivo, informados por fonte externa.

Arquivo: config/publicacoes_externas.csv (abre no Excel; separador ";"; uma linha por ato). Colunas:
  tipo            "Lei ordinária" ou "Lei complementar"
  numero, ano     número sem pontos (2171) e ano da lei
  data_ato        data da lei (AAAA-MM-DD)
  ementa          ementa oficial (ficha do SAPL); arquivos antigos usam a coluna "assunto" (resumo)
  veiculo         onde foi publicada (ex.: "Diário da ALE", "DOE"); vazio = a fonte não informa
  edicao          número da edição do diário, se conhecido
  data_publicacao AAAA-MM-DD, se informada
  pagina          página impressa, se conhecida
  link            prova da publicação: o PDF do diário na página (ou, sem ele, o texto integral no SAPL)
  ficha           ficha da norma no SAPL
  situacao        fora_do_doe | anterior_ao_acervo (antes de 1998) | publicacao_nao_informada
  observacao      ex.: "Promulgada pelo Presidente da ALE após veto rejeitado", "Revogada pela Lei nº 499/2005"
  fonte           de onde vieram os dados e como foram conferidos

Por que existe: leis promulgadas pela Assembleia (veto rejeitado ou sanção tácita, Constituição Estadual,
art. 43) saem no Diário da ALE e nunca aparecem nos diários do Executivo. Sem esta lista, elas ficariam como
"não localizadas" para sempre. Fonte das primeiras linhas: fichas públicas do SAPL da ALE-RR, conferidas em
31/12/2026.
"""
import csv
import re
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent.parent / "config" / "publicacoes_externas.csv"
SERIE = {"Lei ordinária": "lei", "Lei complementar": "lc"}
RX_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def ler(caminho=ARQUIVO):
    if not Path(caminho).exists():
        return []
    out = []
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        for i, r in enumerate(csv.DictReader(f, delimiter=";"), 2):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            if not r.get("numero"):
                continue
            if r["tipo"] not in SERIE:
                raise ValueError(f"{caminho}, linha {i}: tipo '{r['tipo']}' não previsto ({', '.join(SERIE)})")
            for c in ("data_ato", "data_publicacao"):
                if r.get(c) and not RX_DATA.match(r[c]):
                    raise ValueError(f"{caminho}, linha {i}: {c} '{r[c]}' fora do formato AAAA-MM-DD")
            r["numero"] = int(re.sub(r"\D", "", r["numero"]))
            r["ano"] = int(r["ano"])
            r["serie"] = SERIE[r["tipo"]]
            r["pagina"] = int(r["pagina"]) if r.get("pagina", "").isdigit() else None
            r["ementa"] = r.get("ementa") or r.get("assunto", "")
            r.setdefault("edicao", ""); r.setdefault("ficha", ""); r.setdefault("fonte", "")
            if not r.get("situacao"):
                r["situacao"] = "fora_do_doe" if r["veiculo"] else "publicacao_nao_informada"
            out.append(r)
    return out


def como_normas(externas, chaves_existentes):
    """Linhas no formato do ementário (ementario.gravar) para as leis que NÃO estão no acervo do DOE."""
    from ementario import _titulo
    linhas = []
    for e in externas:
        if (e["serie"], e["numero"], e["ano"]) in chaves_existentes:
            continue
        numero = f"{e['numero']:,}".replace(",", ".")
        data_ref = e["data_ato"] or e["data_publicacao"] or f"{e['ano']}-12-31"
        linhas.append({"ordem": (data_ref, e["ano"], 10**9 + e["numero"]), "ano": int(data_ref[:4]), "tipo": e["tipo"],
                       "titulo": _titulo(e["tipo"], numero, e["data_ato"], f"LEI Nº {numero}"), "numero": numero,
                       "numero_base": e["numero"], "data_ato": e["data_ato"], "data_pub": e["data_publicacao"],
                       "ementa": e["ementa"], "orgao": "", "edicao": e["edicao"], "pagina": e["pagina"],
                       "url_original": e["link"] or e["ficha"], "url_copia": e["ficha"] or None, "texto": "",
                       "veiculo": e["veiculo"] or "Publicação não informada", "observacao": e["observacao"],
                       "situacao": e["situacao"]})
    return linhas
