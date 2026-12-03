"""Separa os ATOS (decretos, portarias, leis, extratos...) de cada edição do Diário Oficial.

Cada ato vira uma linha da tabela `atos`: tipo, cabeçalho ("DECRETO Nº 41.610-E, DE 13 DE
OUTUBRO DE 2026"), ementa (ou resumo), órgão, data do ato, edição e página. Assim o site
consegue listar atos só por filtros (tipo, órgão, período), sem palavra-chave.

Uso: python scripts/atos.py trabalho/2026/doe-2026.sqlite   (recria a tabela atos do banco)
"""
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from comum import Classificador, normalizar  # noqa: E402

# Cabeçalho de ato: começo de linha, tipo em MAIÚSCULAS. (tipo canônico = rótulo do filtro "Tipo de ato")
TIPOS = [
    (r"LEI\s+COMPLEMENTAR", "Lei"),
    (r"LEI", "Lei"),
    (r"DECRETO", "Decreto"),
    (r"PORTARIA(?:\s+CONJUNTA)?", "Portaria"),
    (r"RESOLU[ÇC][ÃA]O(?:\s+CONJUNTA)?", "Resolução"),
    (r"INSTRU[ÇC][ÃA]O\s+NORMATIVA", "Instrução Normativa"),
    (r"EXTRATO\s+D[OEA]S?\s+TERMO\s+ADITIVO", "Termo aditivo"),
    (r"(?:\d+[ºª°]?\s+)?TERMO\s+ADITIVO", "Termo aditivo"),
    (r"EXTRATO\s+D[OEA]S?\s+CONV[ÊE]NIO", "Convênio"),
    (r"EXTRATO\s+D[OEA]S?\s+(?:CONTRATO|ATA)", "Extrato de contrato"),
    (r"ATA\s+DE\s+REGISTRO\s+DE\s+PRE[ÇC]OS", "Ata de registro de preços"),
    (r"(?:AVISO|TERMO)\s+DE\s+(?:HOMOLOGA[ÇC][ÃA]O|ADJUDICA[ÇC][ÃA]O)", "Homologação / Adjudicação"),
    (r"AVISO\s+DE\s+(?:LICITA[ÇC][ÃA]O|PREG[ÃA]O|ABERTURA|CHAMAMENTO|DISPENSA|CONCORR[ÊE]NCIA)", "Aviso de licitação"),
    (r"ERRATA|RETIFICA[ÇC][ÃA]O|TORNAR\s+SEM\s+EFEITO", "Errata / Retificação"),
    (r"EDITAL", "Edital"),
    (r"CONV[ÊE]NIO", "Convênio"),
    (r"AVISO|COMUNICADO", "Aviso / Comunicado"),
]
RX_CABECALHO = re.compile(
    r"^[ \t]*(?P<tipo>" + "|".join(f"(?:{p})" for p, _ in TIPOS) + r")\b(?P<resto>[^\n]{0,180})$",
    re.M)
TIPO_ROTULO = [(re.compile(r"^(?:" + p + r")$"), rot) for p, rot in TIPOS]
NUMERADOS = {"Lei", "Decreto", "Portaria", "Resolução", "Instrução Normativa"}
RX_NUMERO = re.compile(r"^\s*(?:N\s*[º°o.]+|N[º°]|Nº|nº|n°|N\.º)\s*:?\s*\S", re.I)
# onde a ementa termina: começo do texto dispositivo
RX_FIM_EMENTA = re.compile(
    r"^\s*(?:O|A|OS|AS)\s+(?:GOVERNADOR|VICE|SECRET[ÁA]RI|PRESIDENTE|DIRETOR|PROCURADOR|CONTROLADOR|"
    r"COMANDANTE|DEFENSOR|REITOR|DELEGAD|CHEFE|SUPERINTENDENTE|COORDENADOR|ASSEMBLEIA|CONSELHO|PREFEIT)"
    r"|^\s*(?:CONSIDERANDO|RESOLVE|DECRETA|Art\.?\s*1|ART\.?\s*1|Fa[çc]o saber|FA[ÇC]O SABER|Processo|PROCESSO|"
    r"Partes|PARTES|Objeto|OBJETO|CONTRATANTE|Contratante)", re.M)
MESES = {m: i for i, m in enumerate(
    "JANEIRO FEVEREIRO MARCO ABRIL MAIO JUNHO JULHO AGOSTO SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO".split(), 1)}
RX_DATA_EXT = re.compile(r"(\d{1,2})[º°o]?\s+DE\s+([A-Z]+)\s+DE\s+(\d{4})")
RX_DATA_NUM = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")
RX_SIGLAS = re.compile(r"[/\-–]\s*([A-Z][A-Z0-9]{1,12})")
RX_LOCAL_DATA = re.compile(r"^\s*(?:BOA\s+VISTA|Boa\s+Vista|Palácio|PAL[ÁA]CIO)[^\n]{0,80}?\d{4}\.?[ \t]*$\n?", re.M)
RX_ART1 = re.compile(r"\bArt(?:igo)?\.?\s*1[º°o]?\s*\.?\s*[-–]?\s*", re.I)
# só linhas que começam assim podem ser título de seção (órgão) — deixa a extração rápida
RX_SECAO = re.compile(r"^[ \t]*(?:SECRETARIA|INSTITUTO|FUNDA[ÇC][ÃA]O|POL[ÍI]CIA|CORPO|DEPARTAMENTO|AG[ÊE]NCIA|"
                      r"COMPANHIA|PROCURADORIA|CONTROLADORIA|CASA|GOVERNADORIA|GABINETE|UNIVERSIDADE|DEFENSORIA|"
                      r"MINIST[ÉE]RIO|TRIBUNAL|ASSEMBLEIA|JUNTA|IMPRENSA|ESCOLA|HOSPITAL|CENTRO|[A-Z]{3,10}[ \t]*$)"
                      r"[^\n]{0,110}$", re.M)
SEM_MINUSCULAS = re.compile(r"N\.?\s*[º°o]|n\.?\s*[º°o]|nº|n°")

ESQUEMA_ATOS = """
DROP TABLE IF EXISTS atos;
DROP TABLE IF EXISTS atos_busca;
CREATE TABLE atos (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,          -- data da edição (AAAA-MM-DD)
    data_ato TEXT,               -- data escrita no cabeçalho, quando houver
    tipo TEXT NOT NULL,          -- rótulo do filtro "Tipo de ato"
    orgao TEXT DEFAULT '',       -- formato |SIGLA|
    edicao_id INTEGER NOT NULL,
    pagina INTEGER NOT NULL,
    meta_id INTEGER,             -- página (meta.id) onde o ato começa
    cabecalho TEXT,
    ementa TEXT
);
CREATE INDEX ix_atos_data ON atos(data);
CREATE INDEX ix_atos_tipo_data ON atos(tipo, data);
CREATE VIRTUAL TABLE atos_busca USING fts5(
    cabecalho, ementa, content='atos', content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);
"""


def _rotulo(tipo_txt):
    t = re.sub(r"\s+", " ", tipo_txt.strip().upper())
    for rx, rot in TIPO_ROTULO:
        if rx.match(t):
            return rot
    return None


def _data_ato(cab):
    n = normalizar(cab)
    m = RX_DATA_EXT.search(n)
    if m and m.group(2) in MESES:
        d, mes, a = int(m.group(1)), MESES[m.group(2)], int(m.group(3))
    else:
        m = RX_DATA_NUM.search(cab)
        if not m:
            return None
        d, mes, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if 1 <= d <= 31 and 1 <= mes <= 12 and 1900 < a < 2100:
        return f"{a:04d}-{mes:02d}-{d:02d}"
    return None


RX_MARCA_DAGUA = re.compile(r"(?<=[a-zà-ú,.;])\s*IMPRENSA\s*(?=[a-zà-ú])|\s{2,}IMPRENSA\s{2,}|IMPRENSA(?=[a-zà-ú])")


def _limpar(txt, limite):
    txt = RX_MARCA_DAGUA.sub(" ", txt)  # marca d'água "IMPRENSA" que o PDF mistura ao texto
    txt = re.sub(r"\s+", " ", txt).strip(" .;:-–")
    return (txt[:limite].rsplit(" ", 1)[0] + "…") if len(txt) > limite else txt


class Extrator:
    def __init__(self):
        self.cl = Classificador()
        # siglas e nomes → rótulo de órgão (para cabeçalhos tipo PORTARIA Nº 12/2026/SEED/GAB)
        self.sigla_orgao = {}
        for rot, rx in self.cl.regras["orgaos"]:
            for termo in re.findall(r"\(\?<!\[A-Z0-9\]\)(.+?)\(\?!\[A-Z0-9\]\)", rx.pattern):
                t = termo.replace("\\s+", " ").replace("\\", "")
                if re.fullmatch(r"[A-Z][A-Z0-9]{1,12}", t):
                    self.sigla_orgao[t] = rot
        self.rx_orgaos = self.cl.regras["orgaos"]

    def orgao_do_texto(self, texto):
        t = normalizar(texto)
        achados = [rot for rot, rx in self.rx_orgaos if rx.search(t)]
        return achados

    def extrair_edicao(self, paginas):
        """paginas: lista de (meta_id, n_pagina, texto). Devolve atos (dicts)."""
        atos, secao = [], None
        for meta_id, npag, texto in paginas:
            # títulos de seção (linhas curtas em maiúsculas que nomeiam um órgão)
            marcos = []
            for m in RX_SECAO.finditer(texto):
                linha = m.group(0).strip()
                if any(ch.islower() for ch in linha) or RX_CABECALHO.match(linha):
                    continue
                org = self.orgao_do_texto(linha)
                if len(org) == 1:
                    marcos.append((m.start(), org[0]))
            for m in RX_CABECALHO.finditer(texto):
                tipo = _rotulo(m.group("tipo"))
                if not tipo:
                    continue
                resto = m.group("resto")
                if tipo in NUMERADOS and not RX_NUMERO.match(resto):
                    continue  # "DECRETO" sem número = provável citação/título solto
                if resto[:1].islower():
                    continue
                if tipo in NUMERADOS and (any(ch.islower() for ch in SEM_MINUSCULAS.sub("", resto)) or "(DOE" in resto):
                    continue  # citação no meio do texto ("DECRETO n° 617-P, de 29/04/2025 (DOE...)")
                for pos, org in marcos:
                    if pos < m.start():
                        secao = org
                cab = re.sub(r"\s+", " ", (m.group("tipo") + resto)).strip()
                depois = texto[m.end():m.end() + 1500]
                data_local = None
                ml = RX_LOCAL_DATA.match(depois.lstrip("\n"))
                if ml:
                    data_local = _data_ato(ml.group(0))
                    depois = depois.lstrip("\n")[ml.end():]
                fim = RX_FIM_EMENTA.search(depois)
                prox = RX_CABECALHO.search(depois)
                corte = min(x.start() for x in (fim, prox) if x) if (fim or prox) else 600
                ementa = _limpar(depois[:corte], 420)
                if len(ementa) < 15:  # sem ementa (ex.: portarias): resume pelo Art. 1º
                    corpo = depois[:prox.start()] if prox else depois
                    a1 = RX_ART1.search(corpo)
                    if a1:
                        corpo = corpo[a1.end():]
                    else:
                        corpo = re.split(r"\bRESOLVE\s*:?|\bDECRETA\s*:?", corpo, maxsplit=1)[-1]
                    ementa = _limpar(corpo, 300)
                # órgão: sigla no número > (decreto/lei: Governadoria + órgão citado na ementa)
                #        > contratante/signatário no texto > seção do diário
                orgaos = [self.sigla_orgao[s] for s in RX_SIGLAS.findall(normalizar(cab)) if s in self.sigla_orgao]
                if not orgaos and tipo in ("Decreto", "Lei"):
                    orgaos = ["Governadoria / Casa Civil"] + [
                        o for o in self.orgao_do_texto(ementa) if o != "Governadoria / Casa Civil"][:2]
                if not orgaos and tipo not in NUMERADOS:
                    trecho = depois[:prox.start()] if prox else depois[:900]
                    orgaos = [o for o in self.orgao_do_texto(cab + " " + trecho)
                              if o != "Governadoria / Casa Civil"][:2]
                if not orgaos and secao:
                    orgaos = [secao]
                if not orgaos:
                    orgaos = self.orgao_do_texto(cab + " " + ementa)[:2]
                orgaos = list(dict.fromkeys(orgaos))
                atos.append({"tipo": tipo, "cabecalho": cab[:200], "ementa": ementa,
                             "data_ato": _data_ato(cab) or data_local, "meta_id": meta_id, "pagina": npag,
                             "orgao": ("|" + "|".join(orgaos) + "|") if orgaos else ""})
            for pos, org in marcos:
                secao = org
        return atos


def recriar_atos(caminho):
    con = sqlite3.connect(caminho)
    con.executescript(ESQUEMA_ATOS)
    ex = Extrator()
    edicoes = con.execute("SELECT id, data FROM edicoes ORDER BY data, id").fetchall()
    total = 0
    for ed_id, data in edicoes:
        paginas = con.execute(
            "SELECT m.id, m.pagina, c.texto FROM meta m JOIN conteudo c ON c.id = m.id "
            "WHERE m.edicao_id = ? ORDER BY m.pagina", (ed_id,)).fetchall()
        for a in ex.extrair_edicao(paginas):
            cur = con.execute(
                "INSERT INTO atos(data,data_ato,tipo,orgao,edicao_id,pagina,meta_id,cabecalho,ementa)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (data, a["data_ato"], a["tipo"], a["orgao"], ed_id, a["pagina"], a["meta_id"],
                 a["cabecalho"], a["ementa"]))
            con.execute("INSERT INTO atos_busca(rowid,cabecalho,ementa) VALUES(?,?,?)",
                        (cur.lastrowid, a["cabecalho"], a["ementa"]))
            total += 1
    con.execute("INSERT INTO atos_busca(atos_busca) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.close()
    return total


if __name__ == "__main__":
    for c in sys.argv[1:]:
        print(c, recriar_atos(c), "atos")
