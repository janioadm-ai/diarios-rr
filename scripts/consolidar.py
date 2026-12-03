"""Junta todos os diários de um ano em um PDF único: "Diarios-AAAA.pdf".

Cada edição vira um marcador (sumário lateral do leitor de PDF) no formato
"DOE dd/mm/aaaa - Ed. nº". Se o ano passar de ~1,8 GB, o arquivo é dividido em
volumes (Diarios-AAAA-vol1.pdf, vol2...), porque o GitHub aceita até 2 GB por arquivo.

Uso: python scripts/consolidar.py 2019 --pasta trabalho
(os PDFs individuais devem estar em trabalho/2019/pdfs e o banco em trabalho/2019)
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import pymupdf as fitz

LIMITE = int(1.8 * 1024 ** 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ano", type=int)
    ap.add_argument("--pasta", default="trabalho")
    a = ap.parse_args()
    pasta = Path(a.pasta) / str(a.ano)
    con = sqlite3.connect(pasta / f"doe-{a.ano}.sqlite")
    edicoes = con.execute(
        "SELECT arquivo, data, edicao, bytes FROM edicoes ORDER BY data, id").fetchall()
    if not edicoes:
        sys.exit("Nenhuma edição no banco.")

    # agrupa em volumes pelo tamanho somado dos arquivos
    volumes, atual, soma = [], [], 0
    for e in edicoes:
        if atual and soma + (e[3] or 0) > LIMITE:
            volumes.append(atual)
            atual, soma = [], 0
        atual.append(e)
        soma += e[3] or 0
    volumes.append(atual)

    saidas = []
    for n, vol in enumerate(volumes, 1):
        nome = f"Diarios-{a.ano}.pdf" if len(volumes) == 1 else f"Diarios-{a.ano}-vol{n}.pdf"
        saida = fitz.open()
        toc = []
        for arquivo, data, edicao, _ in vol:
            caminho = pasta / "pdfs" / arquivo
            if not caminho.exists():
                print("faltando:", arquivo)
                continue
            d = f"{data[8:10]}/{data[5:7]}/{data[0:4]}"
            titulo = f"DOE {d}" + (f" - Ed. {edicao}" if edicao else "")
            toc.append([1, titulo, saida.page_count + 1])
            with fitz.open(caminho) as src:
                saida.insert_pdf(src)
        saida.set_toc(toc)
        saida.set_metadata({"title": f"Diário Oficial do Estado de Roraima - {a.ano}"
                            + (f" (volume {n})" if len(volumes) > 1 else ""),
                            "subject": "Consolidação anual das edições"})
        destino = pasta / nome
        saida.save(destino, garbage=3, deflate=True)
        saida.close()
        print("gerado:", destino, f"{destino.stat().st_size / 1e6:.0f} MB")
        saidas.append(str(destino))
    Path(pasta / "consolidados.txt").write_text("\n".join(saidas))


if __name__ == "__main__":
    main()
