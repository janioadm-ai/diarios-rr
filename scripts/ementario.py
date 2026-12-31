"""Monta o EMENTÁRIO DE NORMAS (ementario.sqlite) a partir dos bancos anuais já com atos.

Uma linha por norma (leis, decretos regulamentares/tributários/de calamidade, portarias normativas,
resoluções, instruções normativas e deliberações), em ordem cronológica, com:
título no estilo do SAPL, número, ementa, órgão, data do ato, publicação (DOE nº, data, página, link),
texto integral e RELACIONAMENTOS lidos da ementa (Altera / Revoga / Regulamenta ... e o inverso:
"Alterado(a) por ...").
"""
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from atos import EMENTARIO  # noqa: E402

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro"]
NOME_TIPO = {"Lei ordinária": "Lei Ordinária", "Lei complementar": "Lei Complementar",
             "Decreto regulamentar / normativo": "Decreto", "Decreto tributário / fiscal": "Decreto",
             "Decreto de calamidade / emergência": "Decreto", "Portaria normativa": "Portaria",
             "Decreto orçamentário (créditos)": "Decreto", "Decreto de imóveis / desapropriação": "Decreto",
             "Decreto de ponto facultativo / feriado": "Decreto",
             "Resolução": "Resolução", "Instrução normativa": "Instrução Normativa", "Deliberação": "Deliberação"}
# espécie usada para casar referências ("Decreto nº 26.695-E" -> família "decreto")
FAMILIA = {"Lei Ordinária": "lei", "Lei Complementar": "lc", "Decreto": "decreto", "Portaria": "portaria",
           "Resolução": "resolucao", "Instrução Normativa": "in", "Deliberação": "deliberacao"}

ESQUEMA = """
PRAGMA page_size = 4096;
CREATE TABLE normas (
    id INTEGER PRIMARY KEY,      -- ordem cronológica (data do ato)
    ano INTEGER, tipo TEXT, titulo TEXT, numero TEXT, numero_base INTEGER,
    data_ato TEXT, data_pub TEXT, ementa TEXT, orgao TEXT,
    edicao TEXT, pagina INTEGER, url_original TEXT, url_copia TEXT,
    republicacoes TEXT,          -- JSON: outras publicações do mesmo ato (republicação, retificação)
    veiculo TEXT,                -- só para atos publicados FORA do DOE (ex.: "Diário da ALE"); NULL = DOE
    observacao TEXT,             -- ex.: "Promulgada pelo Presidente da ALE após veto rejeitado"
    situacao TEXT                -- só externos: fora_do_doe | anterior_ao_acervo | publicacao_nao_informada
);
CREATE INDEX ix_n_tipo ON normas(tipo, id);
CREATE INDEX ix_n_numero ON normas(numero_base);
CREATE INDEX ix_n_ano ON normas(ano, id);
CREATE INDEX ix_n_data_ato ON normas(data_ato);
CREATE INDEX ix_n_data_pub ON normas(data_pub);
CREATE TABLE textos (id INTEGER PRIMARY KEY, texto TEXT);
CREATE TABLE relacoes (origem INTEGER, destino INTEGER, verbo TEXT, referencia TEXT);
CREATE INDEX ix_r_origem ON relacoes(origem);
CREATE INDEX ix_r_destino ON relacoes(destino);
CREATE VIRTUAL TABLE normas_busca USING fts5(
    titulo, ementa, content='normas', content_rowid='id', tokenize="unicode61 remove_diacritics 2"
);
"""

RX_REF = re.compile(
    r"(?P<esp>Lei\s+Complementar|Lei|Decreto|Portaria|Resolu[çc][ãa]o|Instru[çc][ãa]o\s+Normativa|Delibera[çc][ãa]o)"
    r"(?:\s+(?:Estadual|Federal|Conjunta|Governamental))?\s*n?\s*[º°o.]*\s*\.?\s*"
    r"(?P<num>\d[\d.]*(?:\s*[-–]\s*[A-Z]{1,2}\b)?)"
    r"(?P<resto>[^,;)]{0,40}?)"
    r"(?:,?\s*de\s+(?P<data>\d{1,2}[º°o]?\s+de\s+[A-Za-zçÇ]+\s+de\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4}))?", re.I)
RX_VERBO = re.compile(r"\b(revoga|altera|alteram|regulamenta|acrescenta|acrescentam|d[áa]\s+nova\s+reda[çc][ãa]o|"
                      r"prorroga|suspende|consolida|complementa|modifica|torna\s+sem\s+efeito|convalida|ratifica)", re.I)
VERBO_ROTULO = {"revoga": "Revoga", "altera": "Altera", "alteram": "Altera", "regulamenta": "Regulamenta",
                "acrescenta": "Altera", "acrescentam": "Altera", "da nova redacao": "Altera", "prorroga": "Prorroga",
                "suspende": "Suspende", "consolida": "Consolida", "complementa": "Complementa",
                "modifica": "Altera", "torna sem efeito": "Torna sem efeito", "convalida": "Convalida",
                "ratifica": "Ratifica"}


def _sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).lower()


def _familia_ref(esp):
    e = _sem_acento(esp)
    if e.startswith("lei complementar"):
        return "lc"
    for k, v in (("lei", "lei"), ("decreto", "decreto"), ("portaria", "portaria"), ("resolucao", "resolucao"),
                 ("instrucao", "in"), ("deliberacao", "deliberacao")):
        if e.startswith(k):
            return v
    return None


def _ano_ref(data):
    if not data:
        return None
    m = re.search(r"(\d{4})$", data.strip()) or re.search(r"/(\d{2,4})$", data.strip())
    if not m:
        return None
    a = int(m.group(1))
    return a + 2000 if a < 100 and a < 50 else (a + 1900 if a < 100 else a)


def _titulo(tipo, numero, data_ato, cabecalho):
    nome = NOME_TIPO.get(tipo, tipo)
    if not numero:
        return cabecalho
    t = f"{nome} nº {numero}"
    if data_ato:
        a, m, d = int(data_ato[:4]), int(data_ato[5:7]), int(data_ato[8:10])
        t += f", de {d:02d} de {MESES[m - 1]} de {a}"
    return t


def coletar(caminho):
    """Lê as normas do ementário de um banco anual doe-AAAA.sqlite (com tabelas atos/atos_texto)."""
    linhas = []
    if True:
        ano_db = int(Path(caminho).stem.split("-")[1])
        con = sqlite3.connect(caminho)
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='atos_texto'").fetchone():
            con.close()
            return linhas
        q = ("SELECT a.id, a.tipo, a.numero, a.numero_base, a.data_ato, a.data, a.cabecalho, a.ementa, a.orgao, "
             "a.pagina, e.edicao, e.url_original, e.url_copia, t.texto FROM atos a "
             "JOIN atos_texto t ON t.id = a.id JOIN edicoes e ON e.id = a.edicao_id "
             f"WHERE a.rotina = '' AND a.tipo IN ({','.join('?' * len(EMENTARIO))})")
        for r in con.execute(q, EMENTARIO):
            (aid, tipo, numero, nb, data_ato, data_pub, cab, ementa, orgao, pagina, edicao, url, copia, texto) = r
            data_ref = data_ato if data_ato and data_ato <= data_pub else data_pub
            linhas.append({"ordem": (data_ref, ano_db, aid), "ano": int(data_ref[:4]), "tipo": tipo,
                           "titulo": _titulo(tipo, numero, data_ato, cab), "numero": numero, "numero_base": nb,
                           "data_ato": data_ato, "data_pub": data_pub, "ementa": ementa, "orgao": orgao,
                           "edicao": edicao, "pagina": pagina, "url_original": url, "url_copia": copia,
                           "texto": texto})
        con.close()
    return linhas


def montar(bancos_anuais, destino):
    """bancos_anuais: lista de caminhos doe-AAAA.sqlite."""
    linhas = []
    for caminho in bancos_anuais:
        linhas += coletar(caminho)
    return gravar(linhas, destino)


def _chave_ato(l):
    """Mesmo ato publicado mais de uma vez (republicação): mesma família, mesmo número e mesmo ano."""
    fam = FAMILIA.get(NOME_TIPO.get(l["tipo"], ""))
    if not (fam and l["numero"] and l["data_ato"]):
        return None
    num = re.sub(r"[^0-9A-Z/]", "", _sem_acento(l["numero"]).upper()).lstrip("0")
    return fam, num, l["data_ato"][:4]


def deduplicar(linhas):
    """Cruza os diários: cada norma aparece uma vez; as demais publicações viram 'republicações'."""
    linhas.sort(key=lambda x: (x["data_pub"], x["ordem"]))
    unicas, por_chave = [], {}
    for l in linhas:
        k = _chave_ato(l)
        if k and k in por_chave:
            base = por_chave[k]
            base.setdefault("repub", []).append({"edicao": l["edicao"], "data": l["data_pub"], "pagina": l["pagina"],
                                                 "url": l["url_original"], "copia": l["url_copia"]})
            continue
        if k:
            por_chave[k] = l
        unicas.append(l)
    return unicas


def gravar(linhas, destino):
    import json
    linhas = deduplicar(linhas)
    linhas.sort(key=lambda x: x["ordem"])

    Path(destino).unlink(missing_ok=True)
    out = sqlite3.connect(destino)
    out.executescript(ESQUEMA)
    indice = {}  # (família, número, ano) -> id ; (família, número) -> [ids]
    for i, l in enumerate(linhas, 1):
        l["id"] = i
        out.execute("INSERT INTO normas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i, l["ano"], l["tipo"], l["titulo"], l["numero"], l["numero_base"], l["data_ato"],
                     l["data_pub"], l["ementa"], l["orgao"], l["edicao"], l["pagina"], l["url_original"],
                     l["url_copia"], json.dumps(l["repub"], ensure_ascii=False) if l.get("repub") else None,
                     l.get("veiculo"), l.get("observacao"), l.get("situacao")))
        out.execute("INSERT INTO textos VALUES (?,?)", (i, l["texto"]))
        fam = FAMILIA.get(NOME_TIPO.get(l["tipo"], ""))
        if fam and l["numero_base"] is not None:
            indice.setdefault((fam, l["numero_base"], l["ano"]), i)
            indice.setdefault((fam, l["numero_base"]), []).append(i)

    # relacionamentos lidos da ementa
    for l in linhas:
        ementa = l["ementa"] or ""
        vistos = set()
        for m in RX_REF.finditer(ementa):
            fam = _familia_ref(m.group("esp"))
            try:
                nb = int(re.match(r"\d[\d.]*", m.group("num")).group(0).replace(".", ""))
            except (AttributeError, ValueError):
                continue
            if "federal" in _sem_acento(m.group(0)):
                continue
            ano = _ano_ref(m.group("data"))
            alvo = indice.get((fam, nb, ano)) if ano else None
            if alvo is None and ano is None:
                cands = indice.get((fam, nb), [])
                alvo = cands[0] if len(cands) == 1 else None
            if alvo == l["id"]:
                continue
            verbos = [v for v in RX_VERBO.finditer(ementa[:m.start()])]
            verbo = VERBO_ROTULO.get(_sem_acento(verbos[-1].group(1)).replace("  ", " "), "Cita") if verbos else "Cita"
            ref = re.sub(r"\s+", " ", m.group(0)).strip(" ,.;")
            chave = (alvo, ref)
            if chave in vistos:
                continue
            vistos.add(chave)
            out.execute("INSERT INTO relacoes VALUES (?,?,?,?)", (l["id"], alvo, verbo, ref))
    out.execute("INSERT INTO normas_busca(normas_busca) VALUES('rebuild')")
    out.execute("INSERT INTO normas_busca(normas_busca) VALUES('optimize')")
    out.commit()
    out.execute("VACUUM")
    n = len(linhas)
    rel = out.execute("SELECT COUNT(*), SUM(destino IS NOT NULL) FROM relacoes").fetchone()
    out.close()
    return n, rel


if __name__ == "__main__":
    print(montar(sys.argv[2:], sys.argv[1]))
