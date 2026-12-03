"""Funções compartilhadas: banco de dados, normalização de texto e classificação."""
import json
import os
import re
import sqlite3
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CONFIG_CLASSIFICACAO = RAIZ / "config" / "classificacao.json"
BASE_URL = os.environ.get("DOE_BASE_URL", "https://www.imprensaoficial.rr.gov.br")

ESQUEMA = """
PRAGMA page_size = 4096;
CREATE TABLE IF NOT EXISTS edicoes (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,            -- AAAA-MM-DD
    edicao TEXT,                   -- número da edição, se identificado
    arquivo TEXT NOT NULL,         -- nome da cópia (DOE_DD-MM-AAAA.pdf)
    nome_original TEXT,
    url_original TEXT UNIQUE,
    url_copia TEXT,
    paginas INTEGER,
    ocr INTEGER DEFAULT 0,         -- 1 = precisou de leitura por imagem (OCR)
    bytes INTEGER,
    sha256 TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    id INTEGER PRIMARY KEY,        -- mesmo id de conteudo / busca
    edicao_id INTEGER NOT NULL,
    pagina INTEGER NOT NULL,
    data TEXT NOT NULL,
    orgaos TEXT DEFAULT '',        -- formato |SIGLA1|SIGLA2|
    areas TEXT DEFAULT '',
    categorias TEXT DEFAULT '',
    tipos TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_meta_data ON meta(data);
CREATE INDEX IF NOT EXISTS ix_meta_edicao ON meta(edicao_id);
CREATE TABLE IF NOT EXISTS conteudo (
    id INTEGER PRIMARY KEY,
    texto TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS busca USING fts5(
    texto, content='conteudo', content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);
"""


def abrir_banco(caminho: Path) -> sqlite3.Connection:
    novo = not Path(caminho).exists()
    con = sqlite3.connect(caminho)
    if novo:
        con.executescript(ESQUEMA)
    con.execute("PRAGMA journal_mode = DELETE")
    return con


def normalizar(texto: str) -> str:
    """Maiúsculas, sem acentos, espaços simples (só para classificar)."""
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.upper())


class Classificador:
    """Lê config/classificacao.json e marca cada página com órgãos, áreas, tipos e categorias.

    Cada termo do JSON é uma expressão simples (ex.: "SECRETARIA DE ESTADO DA SAUDE").
    Termos que começam com "re:" são expressões regulares sobre o texto normalizado.
    """

    GRUPOS = ("orgaos", "areas", "categorias", "tipos")

    def __init__(self, caminho: Path = CONFIG_CLASSIFICACAO):
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
        self.regras = {}
        for grupo in self.GRUPOS:
            self.regras[grupo] = []
            for rotulo, termos in dados.get(grupo, {}).items():
                partes = []
                for termo in termos:
                    if termo.startswith("re:"):
                        partes.append(termo[3:])
                    else:
                        p = re.escape(normalizar(termo)).replace(r"\ ", r"\s+")
                        partes.append(r"(?<![A-Z0-9])" + p + r"(?![A-Z0-9])")
                self.regras[grupo].append((rotulo, re.compile("|".join(partes))))

    def classificar(self, texto: str) -> dict:
        t = normalizar(texto)
        saida = {}
        for grupo, regras in self.regras.items():
            achados = [rotulo for rotulo, rx in regras if rx.search(t)]
            saida[grupo] = ("|" + "|".join(achados) + "|") if achados else ""
        return saida


RX_EDICAO = re.compile(r"EDI[CÇ][AÃ]O\s*N\s*[°ºO]?\s*\.?\s*:?\s*(\d{3,5})", re.I)


def achar_edicao(texto_primeira_pagina: str):
    m = RX_EDICAO.search(texto_primeira_pagina or "")
    return m.group(1) if m else None
