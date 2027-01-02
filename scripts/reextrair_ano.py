"""Relê o texto de um ano já processado a partir dos PDFs guardados no acervo, com a leitura
em ordem de leitura (scripts/comum.py:texto_pagina), e refaz o índice de busca e os filtros.

Usado para corrigir anos lidos antes da detecção de duas colunas. Não acessa o site oficial.
Uso: python scripts/reextrair_ano.py trabalho/2020/doe-2020.sqlite trabalho/2020/pdfs
"""
import sqlite3
import sys
from pathlib import Path

import pymupdf as fitz

sys.path.insert(0, str(Path(__file__).parent))
from comum import Classificador, texto_pagina  # noqa: E402
from paginas_imagem import paginas_de  # noqa: E402

banco, pasta_pdfs = Path(sys.argv[1]), Path(sys.argv[2])
con = sqlite3.connect(banco)
cl = Classificador()
mudou = total = faltando = 0
for ed_id, arquivo, ocr in con.execute("SELECT id, arquivo, ocr FROM edicoes ORDER BY id").fetchall():
    if ocr == 1:  # edição escaneada: o texto bom é o da releitura (scripts/releitura.py), não o que vem escondido no PDF
        continue
    lidas = paginas_de(ocr)  # páginas com texto lido de imagem (scripts/paginas_imagem.py)
    pdf = pasta_pdfs / arquivo
    if not pdf.exists():
        faltando += 1
        continue
    paginas = dict(con.execute("SELECT pagina, id FROM meta WHERE edicao_id = ?", (ed_id,)).fetchall())
    with fitz.open(pdf) as doc:
        for n, page in enumerate(doc, 1):
            mid = paginas.get(n)
            if mid is None or n in lidas:
                continue
            novo = texto_pagina(page)
            (antigo,) = con.execute("SELECT texto FROM conteudo WHERE id = ?", (mid,)).fetchone()
            total += 1
            if novo != antigo:
                mudou += 1
                con.execute("UPDATE conteudo SET texto = ? WHERE id = ?", (novo, mid))
                t = cl.classificar(novo)
                con.execute("UPDATE meta SET orgaos=?, areas=?, categorias=?, tipos=? WHERE id=?",
                            (t["orgaos"], t["areas"], t["categorias"], t["tipos"], mid))
con.commit()
if mudou:
    con.execute("INSERT INTO busca(busca) VALUES('rebuild')")
    con.execute("INSERT INTO busca(busca) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
con.close()
print(f"{banco.name}: {mudou} de {total} páginas relidas em nova ordem ({faltando} PDF(s) não encontrados)")
Path(str(banco) + ".mudou").write_text(str(mudou))
