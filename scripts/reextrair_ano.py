"""Relê o texto de um ano já processado a partir dos PDFs guardados no acervo, com a leitura
em ordem de leitura (scripts/comum.py:texto_pagina), e refaz o índice de busca e os filtros.

Usado quando a forma de tirar o texto melhora: a detecção de duas colunas (2020 e anteriores) e, em 02/01/2027, o selo do rodapé
que se misturava às frases e as letras "fi" e "fl" que sumiam (2024 a 2026). Não acessa o site oficial.
Uso: python scripts/reextrair_ano.py trabalho/2020/doe-2020.sqlite trabalho/2020/pdfs
"""
import os
import sqlite3
import sys
from multiprocessing import Pool
from pathlib import Path

import pymupdf as fitz

sys.path.insert(0, str(Path(__file__).parent))
from comum import Classificador, texto_pagina  # noqa: E402
from paginas_imagem import paginas_de  # noqa: E402


def ler(tarefa):
    pdf, edicao = tarefa
    with fitz.open(pdf) as doc:
        return edicao, [texto_pagina(page) for page in doc]


def reextrair(banco, pasta_pdfs):
    con, cl = sqlite3.connect(banco), Classificador()
    # edição toda escaneada (ocr = 1): o texto bom é o da releitura (scripts/releitura.py), não o que vem escondido no PDF
    edicoes = {e: (arquivo, paginas_de(ocr)) for e, arquivo, ocr in con.execute("SELECT id, arquivo, ocr FROM edicoes WHERE ocr <> 1 ORDER BY id")}
    tarefas = [(Path(pasta_pdfs) / arquivo, e) for e, (arquivo, _) in edicoes.items() if (Path(pasta_pdfs) / arquivo).exists()]
    mudou = total = 0
    with Pool(os.cpu_count()) as pool:
        for edicao, textos in pool.imap(ler, tarefas, chunksize=1):
            lidas = edicoes[edicao][1]  # páginas com texto lido de imagem (scripts/paginas_imagem.py): não mexe
            for ident, n, antigo in con.execute("SELECT m.id, m.pagina, c.texto FROM meta m JOIN conteudo c ON c.id = m.id "
                                                "WHERE m.edicao_id = ?", (edicao,)).fetchall():
                if n in lidas or n > len(textos):
                    continue
                total += 1
                novo = textos[n - 1]
                if novo != antigo:
                    mudou += 1
                    con.execute("UPDATE conteudo SET texto = ? WHERE id = ?", (novo, ident))
                    t = cl.classificar(novo)
                    con.execute("UPDATE meta SET orgaos=?, areas=?, categorias=?, tipos=? WHERE id=?",
                                (t["orgaos"], t["areas"], t["categorias"], t["tipos"], ident))
    con.commit()
    if mudou:
        con.execute("INSERT INTO busca(busca) VALUES('rebuild')")
        con.execute("INSERT INTO busca(busca) VALUES('optimize')")
        con.commit()
        con.execute("VACUUM")
    con.close()
    print(f"{Path(banco).name}: {mudou} de {total} páginas com texto novo ({len(edicoes) - len(tarefas)} PDF(s) não encontrados)")
    Path(f"{banco}.mudou").write_text(str(mudou))


if __name__ == "__main__":
    reextrair(*sys.argv[1:3])
