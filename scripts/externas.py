"""Leis que a leitura dos diários do Executivo não trouxe, informadas por fonte externa (ficha do SAPL, Diário da ALE).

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
  situacao        fora_do_doe               publicada em outro veículo (ex.: Diário da ALE)
                  no_doe                    está no acervo, na página indicada, mas a leitura automática (página antiga,
                                            escaneada) não a reconheceu sozinha, ou ela saiu com o número trocado: o
                                            separador de atos acha a ementa na página e corta o texto dali (scripts/atos.py);
                                            se nem assim achar, o site dá o link da página, sem o texto
                  anterior_ao_acervo        antes de 1998
                  publicacao_nao_informada  não localizada nos diários do Executivo; veículo e data são os da ficha
  observacao      ex.: "Promulgada pelo Presidente da ALE após veto rejeitado", "Revogada pela Lei nº 499/2005"
  fonte           de onde vieram os dados e como foram conferidos

Por que existe: leis promulgadas pela Assembleia (veto rejeitado ou sanção tácita, Constituição Estadual,
art. 43) saem no Diário da ALE e nunca aparecem nos diários do Executivo. Sem esta lista, elas ficariam como
"não localizadas" para sempre. Fonte das primeiras linhas: fichas públicas do SAPL da ALE-RR, conferidas em
31/12/2026.

Se a lei aparecer depois nos atos lidos do DOE, a linha daqui deixa de ser usada sozinha: vale a do diário.
"""
import csv
import re
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent.parent / "config" / "publicacoes_externas.csv"
SERIE = {"Lei ordinária": "lei", "Lei complementar": "lc"}
SITUACOES = ("fora_do_doe", "no_doe", "anterior_ao_acervo", "publicacao_nao_informada")
SEM_DIARIO = "O site não tem o Diário Oficial dessa data"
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
            if r["situacao"] not in SITUACOES:
                raise ValueError(f"{caminho}, linha {i}: situação '{r['situacao']}' não prevista ({', '.join(SITUACOES)})")
            if r["situacao"] == "no_doe" and not (r["link"] and r["pagina"] and r["data_publicacao"]):
                raise ValueError(f"{caminho}, linha {i}: lei no acervo do DOE precisa de link, página e data de publicação")
            out.append(r)
    return out


def no_acervo(externas):
    """Leis achadas no acervo sem que a leitura automática as reconhecesse, no formato de numeracao.coletar."""
    return [(e["serie"], e["numero"], e["data_ato"], e["data_publicacao"], e["edicao"], e["pagina"])
            for e in externas if e["situacao"] == "no_doe"]


def anotar(normas, externas):
    """Leva a observação da planilha ("Impressa no diário com o nº 191") para a lei que o separador de atos leu no DOE."""
    notas = {(e["tipo"], e["numero"], e["ano"], e["data_publicacao"]): e["observacao"]
             for e in externas if e["situacao"] == "no_doe" and e["observacao"]}
    for nm in normas:
        nota = notas.get((nm["tipo"], nm["numero_base"], nm["ano"], nm["data_pub"]))
        if nota and not nm.get("esfera"):
            nm["observacao"] = nota


def como_normas(externas, chaves_existentes, datas_doe=()):
    """Linhas no formato do ementário (ementario.gravar) para as leis que a leitura do acervo do DOE não trouxe.

    datas_doe: datas (AAAA-MM-DD) das edições do acervo; com elas, a lei não localizada informa quando falta o diário."""
    from ementario import _titulo
    linhas, datas_doe = [], set(datas_doe)
    for e in externas:
        if (e["serie"], e["numero"], e["ano"]) in chaves_existentes:
            continue
        observacao = e["observacao"]
        if datas_doe and e["situacao"] == "publicacao_nao_informada" and e["veiculo"] == "DOE" and e["data_publicacao"] \
                and e["data_publicacao"] not in datas_doe:
            observacao = f"{observacao}. {SEM_DIARIO}" if observacao else SEM_DIARIO
        numero = f"{e['numero']:,}".replace(",", ".")
        data_ref = e["data_ato"] or e["data_publicacao"] or f"{e['ano']}-12-31"
        linhas.append({"ordem": (data_ref, e["ano"], 10**9 + e["numero"]), "ano": int(data_ref[:4]), "tipo": e["tipo"],
                       "titulo": _titulo(e["tipo"], numero, e["data_ato"], f"LEI Nº {numero}"), "numero": numero,
                       "numero_base": e["numero"], "data_ato": e["data_ato"], "data_pub": e["data_publicacao"],
                       "ementa": e["ementa"], "orgao": "", "edicao": e["edicao"], "pagina": e["pagina"],
                       "url_original": e["link"] or e["ficha"], "url_copia": e["ficha"] or None, "texto": "",
                       "veiculo": e["veiculo"] or ("Diário não informado," if e["data_publicacao"] else "Publicação não informada"),
                       "observacao": observacao,
                       "situacao": e["situacao"]})
    return linhas
