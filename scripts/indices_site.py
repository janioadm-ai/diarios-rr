"""Arquivos auxiliares que deixam a busca do site rápida. Ficam ao lado dos pedaços de cada banco (db/AAAA/<versão>/).

O navegador lê o banco SQLite pela internet, aos pedaços. Cada pedido leva cerca de 0,1 s (a distância até o servidor),
e as consultas liam uma página de 4 KB por vez, uma depois da outra: uma busca rara, nos 29 anos, fazia mais de 500
pedidos em fila. Estes arquivos cortam quase todos eles:

- quente-*.gz: as páginas do banco que TODA consulta precisa ler (o esquema, os níveis internos dos índices e o índice
  de palavras). São menos de 1% do banco. Com elas na memória, o site sabe onde está cada coisa e pede tudo de uma vez.
- fichas-*.gz: data, edição, página, órgão, área, categoria e tipo de cada registro, em colunas de números. Os filtros
  (órgão, nº do diário, período...) são resolvidos na memória, sem ler tabelas inteiras.

Há um par para a busca nas páginas do diário ("paginas") e outro para a busca nos atos ("atos"): cada pesquisa usa um só.
Quem lê os arquivos é site/motor.js. Mudou o formato aqui, mude lá também (e o teste em tests/test_indices_site.py).
"""
import gzip
import json
import sqlite3
import struct
import sys
from array import array

# tabelas que cada grupo de arquivos atende (as que o banco não tiver são ignoradas)
GRUPOS = {"paginas": ("busca", "conteudo", "normas_busca", "normas", "textos", "relacoes"), "atos": ("atos_busca", "atos")}


def _u16(d, o):
    return (d[o] << 8) | d[o + 1]


def _u32(d, o):
    return int.from_bytes(d[o:o + 4], "big")


def _varint(d, o):
    v = 0
    for i in range(8):
        c = d[o + i]
        v = (v << 7) | (c & 0x7F)
        if c < 0x80:
            return v
    return (v << 8) | d[o + 8]


class Arquivo:
    """Leitura direta das páginas de um arquivo SQLite (formato: https://www.sqlite.org/fileformat2.html)."""

    def __init__(self, dados):
        self.d = dados
        self.tam_pag = _u16(dados, 16) if _u16(dados, 16) != 1 else 65536

    def filhos(self, n):
        """(tipo, [(página filha, maior rowid)]) da página n (1 = primeira). Folhas: lista vazia."""
        o = (n - 1) * self.tam_pag
        h = o + (100 if n == 1 else 0)
        tipo = self.d[h]
        if tipo not in (0x02, 0x05):
            return tipo, []
        out = []
        for i in range(_u16(self.d, h + 3)):
            c = o + _u16(self.d, h + 12 + 2 * i)
            out.append((_u32(self.d, c), _varint(self.d, c + 4) if tipo == 0x05 else None))
        out.append((_u32(self.d, h + 8), None))
        return tipo, out

    def internas(self, raiz, com_folhas=False):
        """Páginas internas (de navegação) de uma tabela ou índice; com_folhas=True traz a árvore inteira."""
        out, pilha = [], [raiz]
        while pilha:
            n = pilha.pop()
            tipo, filhos = self.filhos(n)
            if tipo in (0x02, 0x05):
                out.append(n)
                pilha += [f for f, _ in filhos]
            elif com_folhas or n == raiz:
                out.append(n)
        return out

    def folhas_da_faixa(self, raiz, menor, maior):
        """Páginas-folha de uma tabela que guardam os rowids de menor a maior."""
        tipo, filhos = self.filhos(raiz)
        if tipo != 0x05:
            return [raiz]
        out, antes = [], None
        for pagina, chave in filhos:
            if (chave is None or chave >= menor) and (antes is None or antes < maior):
                out += self.folhas_da_faixa(pagina, menor, maior)
            antes = chave
        return out


def paginas_quentes(dados, con, grupo):
    """Números (1 = primeira) das páginas do banco que toda consulta do grupo usa."""
    arq = Arquivo(dados)
    itens = con.execute("SELECT name, type, rootpage, tbl_name FROM sqlite_master WHERE rootpage > 0").fetchall()
    raiz = {n: r for n, _, r, _ in itens}
    pags = set(arq.internas(1, com_folhas=True))
    for t in GRUPOS[grupo]:
        if t in raiz:                                                     # tabela comum
            pequena = t == "relacoes"                                     # ementário: cabe inteira, com seus índices
            pags.update(arq.internas(raiz[t], com_folhas=pequena))
            if t in ("normas", "relacoes"):
                for n, tipo, r, dono in itens:
                    if tipo == "index" and dono == t:
                        pags.update(arq.internas(r, com_folhas=pequena))
        if f"{t}_idx" not in raiz:
            continue
        for parte in ("data", "docsize"):                                 # índice de palavras (FTS5)
            if f"{t}_{parte}" in raiz:
                pags.update(arq.internas(raiz[f"{t}_{parte}"]))
        pags.update(arq.internas(raiz[f"{t}_idx"], com_folhas=True))      # palavra -> onde começa a lista dela
        pags.update(arq.internas(raiz[f"{t}_config"], com_folhas=True))
        lista = raiz[f"{t}_data"]
        pags.update(arq.folhas_da_faixa(lista, 1, 10))                    # médias (1) e estrutura do índice (10)
        for (seg,) in con.execute(f"SELECT DISTINCT segid FROM {t}_idx").fetchall():
            ini, fim = (seg << 37) + (1 << 36), ((seg + 1) << 37) - 1     # atalhos dentro das listas longas
            pags.update(arq.folhas_da_faixa(lista, ini, fim))
    return sorted(pags), arq.tam_pag


def gerar_quente(dados, con, grupo):
    """[quantidade][número de cada página, 0 = primeira][conteúdo das páginas], tudo little-endian."""
    pags, tam = paginas_quentes(dados, con, grupo)
    cab = struct.pack(f"<I{len(pags)}I", len(pags), *[p - 1 for p in pags])
    return cab + b"".join(dados[(p - 1) * tam:p * tam] for p in pags)


def _codigos(valores):
    """Troca textos repetidos por números: devolve (dicionário na ordem de aparição, códigos)."""
    dic, cod = {}, []
    for v in valores:
        cod.append(dic.setdefault(v or "", len(dic)))
    return list(dic), cod


def gerar_fichas(con, grupo):
    """[tamanho do cabeçalho][cabeçalho JSON][colunas]. Cada coluna é um vetor de números de 1, 2 ou 4 bytes.

    Devolve (arquivo, os registros estão numerados em ordem de data?)."""
    eds = con.execute("SELECT id, data, edicao, paginas, url_original, url_copia, ocr FROM edicoes ORDER BY id").fetchall()
    pos_ed = {e[0]: i for i, e in enumerate(eds)}
    datas = [e[1] for e in eds]
    dic, colunas = {}, []

    def coluna(nome, valores):
        maior = max(valores, default=0)
        colunas.append((nome, array("B" if maior < 256 else "H" if maior < 65536 else "I", valores)))

    def texto(nome, valores):
        dic[nome], cod = _codigos(valores)
        coluna(nome, cod)

    if grupo == "paginas":
        regs = con.execute("SELECT id, edicao_id, pagina, orgaos, areas, categorias, tipos FROM meta ORDER BY id").fetchall()
        letra, numeros, textos = "p", ("id", "ed", "pag"), ("orgaos", "areas", "categorias", "tipos")
    else:  # área e categoria do ato são as da página em que ele começa
        regs = con.execute("SELECT a.id, a.edicao_id, a.pagina, COALESCE(a.meta_id, 0), a.orgao, a.tipo, a.especie, a.rotina, "
                           "m.areas, m.categorias FROM atos a LEFT JOIN meta m ON m.id = a.meta_id ORDER BY a.id").fetchall()
        letra, numeros = "a", ("id", "ed", "pag", "meta")
        textos = ("orgao", "tipo", "especie", "rotina", "areas", "categorias")
    for i, nome in enumerate(numeros):
        coluna(f"{letra}_{nome}", [pos_ed[r[i]] for r in regs] if nome == "ed" else [r[i] for r in regs])
    for i, nome in enumerate(textos, len(numeros)):
        texto(f"{letra}_{nome}", [r[i] for r in regs])
    em_ordem = all(datas[pos_ed[a[1]]] <= datas[pos_ed[b[1]]] for a, b in zip(regs, regs[1:]))

    desc, corpo, pos = [], [], 0
    for nome, v in colunas:
        if sys.byteorder == "big":
            v.byteswap()
        b = v.tobytes()
        desc.append([nome, v.itemsize, len(v), pos])
        b += b"\0" * (-len(b) % 4)
        corpo.append(b)
        pos += len(b)
    cab = json.dumps({"edicoes": eds, "dic": dic, "colunas": desc}, ensure_ascii=False, separators=(",", ":")).encode()
    cab += b" " * (-len(cab) % 4)
    return struct.pack("<I", len(cab)) + cab + b"".join(corpo), em_ordem


def gravar(dados, caminho_banco, destino):
    """Grava os arquivos ao lado dos pedaços do banco e devolve {grupo: registros em ordem de data?}.
    Cada um sai em .gz e em .bin (sem compressão), para navegadores que não abrem .gz por conta própria."""
    con = sqlite3.connect(f"file:{caminho_banco}?mode=ro", uri=True)
    tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    arquivos, ordem = {}, {}
    for grupo, donas in GRUPOS.items():
        if not tabelas & set(donas):
            continue
        arquivos[f"quente-{grupo}"] = gerar_quente(dados, con, grupo)
        if {"meta", "atos", "edicoes"} <= tabelas:
            arquivos[f"fichas-{grupo}"], ordem[grupo] = gerar_fichas(con, grupo)
    con.close()
    for nome, b in arquivos.items():
        (destino / f"{nome}.bin").write_bytes(b)
        (destino / f"{nome}.gz").write_bytes(gzip.compress(b, 9, mtime=0))
    return ordem
