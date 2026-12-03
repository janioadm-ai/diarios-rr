"""Recalcula os filtros (órgão, área, categoria, tipo) de um banco já pronto,
sem baixar nem ler os PDFs de novo. Use depois de editar config/classificacao.json.

Uso: python scripts/reclassificar.py trabalho/2019/doe-2019.sqlite
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from comum import Classificador, abrir_banco  # noqa: E402

for caminho in sys.argv[1:]:
    con = abrir_banco(Path(caminho))
    cl = Classificador()
    linhas = con.execute("SELECT id, texto FROM conteudo").fetchall()
    for id_, texto in linhas:
        t = cl.classificar(texto or "")
        con.execute("UPDATE meta SET orgaos=?, areas=?, categorias=?, tipos=? WHERE id=?",
                    (t["orgaos"], t["areas"], t["categorias"], t["tipos"], id_))
    con.commit()
    con.execute("VACUUM")
    con.close()
    print(f"{caminho}: {len(linhas)} páginas reclassificadas")
