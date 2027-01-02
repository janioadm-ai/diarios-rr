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
    ocr INTEGER DEFAULT 0,         -- 1 = edição escaneada; "p12,115-243" = páginas com texto lido de imagem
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


RX_ESPACOS = re.compile(r"[ \t]{2,}")
RX_ESPACO_FIM = re.compile(r"[ \t]+\n")
LIGADURAS = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"})  # quem procura "oficial" não acharia "oﬁcial"


def compactar(texto: str) -> str:
    """Tira espaços de alinhamento do layout (o texto fica ~30% menor; a busca não muda) e separa as letras coladas."""
    return RX_ESPACOS.sub(" ", RX_ESPACO_FIM.sub("\n", texto.translate(LIGADURAS))).strip()


def tirar_selo(page):
    """O selo "IMPRENSA OFICIAL 1944" do rodapé, de 2024 em diante, cai por cima das últimas linhas da página, e o texto saía
    misturado: "DecretoIMPRENSAnº". Apaga o selo na cópia aberta do PDF; o arquivo não muda."""
    com_a_fonte = {f[6] for f in page.get_fonts(full=True) if "UnitSlabPro" in f[3]}  # f[6] = o desenho em que a fonte aparece
    for desenho, _, _, caixa in page.get_xobjects():
        if desenho in com_a_fonte and caixa[3] - caixa[1] < 120:  # a capa e o expediente usam a mesma fonte, mas são da página inteira
            page.parent.update_stream(desenho, b" ")


def texto_pagina(page) -> str:
    """Texto de uma página na ORDEM DE LEITURA.

    Diários antigos (ex.: 2020 e anteriores) são diagramados em DUAS COLUNAS; a leitura linha a linha
    juntaria a coluna da esquerda com a da direita na mesma linha. Quando a página tem duas colunas,
    lê-se a esquerda inteira e depois a direita, faixa por faixa (faixas separadas pelos blocos que
    ocupam a largura toda, como títulos e tabelas). Páginas de coluna única seguem a leitura normal.
    """
    tirar_selo(page)
    W = page.rect.width
    blocos = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if blocos:
        esq = [b for b in blocos if b[2] <= W * 0.56]
        dir_ = [b for b in blocos if b[0] >= W * 0.44 and b[2] > W * 0.56]
        ids = {id(b) for b in esq} | {id(b) for b in dir_}
        cruz = [b for b in blocos if id(b) not in ids]
        n = lambda bs: sum(len(b[4]) for b in bs)
        total = n(blocos)
        if total and n(esq) > 0.2 * total and n(dir_) > 0.2 * total and n(cruz) < 0.4 * total:
            cortes = sorted(b[1] for b in cruz) + [float("inf")]
            partes, inicio, usados = [], float("-inf"), set()
            for corte in cortes:
                for col in (esq, dir_):
                    for b in sorted((b for b in col if inicio <= b[1] < corte), key=lambda b: (b[1], b[0])):
                        partes.append(b[4])
                        usados.add(id(b))
                for b in cruz:
                    if b[1] == corte and id(b) not in usados:
                        partes.append(b[4])
                        usados.add(id(b))
                inicio = corte
            partes += [b[4] for b in blocos if id(b) not in usados]
            return compactar("\n".join(p.rstrip() for p in partes))
    return compactar(page.get_text("text", sort=True))
