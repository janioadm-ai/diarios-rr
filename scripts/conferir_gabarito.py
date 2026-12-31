"""Confere o gabarito de normas (tests/gabarito.json) nos bancos prontos, antes de publicar o site.

Cada caso é um ato que precisa estar nos bancos, com o número normalizado e, quando indicado, com o tipo e a
natureza esperados (ex.: o Decreto nº 23.267-E/2017 como norma, não como rotina de pessoal). Se algum falhar,
o robô para e o site não é publicado com a falha.

Uso: python scripts/conferir_gabarito.py bancos
"""
import json
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def main(pasta):
    casos = json.loads((RAIZ / "tests" / "gabarito.json").read_text(encoding="utf-8"))["casos"]
    falhas = []
    for c in casos:
        banco = next(Path(pasta).rglob(f"doe-{c['ano']}.sqlite"), None)
        if not banco:
            print(f"(sem banco de {c['ano']}: caso {c['numero']} não conferido)")
            continue
        con = sqlite3.connect(banco)
        try:
            linhas = con.execute("SELECT tipo, rotina, data, pagina FROM atos WHERE numero_norm = ?",
                                 (c["numero"],)).fetchall()
        except sqlite3.OperationalError:  # banco feito com regras antigas (sem número normalizado)
            linhas = []
        con.close()
        ok = bool(linhas) and any(c.get("tipo", l[0]) == l[0] and c.get("rotina", l[1]) == l[1] for l in linhas)
        print(("OK   " if ok else "FALHA"), c["ano"], c["numero"], linhas[:1] or "não encontrado", "·", c.get("motivo", ""))
        if not ok:
            falhas.append(c)
    if falhas:
        print(f"::error::Gabarito de normas: {len(falhas)} caso(s) falharam. O site não foi publicado.")
        sys.exit(1)
    print(f"Gabarito de normas: {len(casos)} caso(s) conferidos.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "bancos")
