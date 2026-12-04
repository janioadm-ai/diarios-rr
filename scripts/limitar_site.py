"""Reduz um site já montado ao limite de tamanho (ex.: GitHub Pages ~1 GB), mantendo os anos mais recentes.

Uso: python scripts/limitar_site.py publicar 900
"""
import json
import shutil
import sys
from pathlib import Path

pasta, limite = Path(sys.argv[1]), float(sys.argv[2])
anos = json.loads((pasta / "anos.json").read_text())
fora = json.loads((pasta / "fora.json").read_text()) if (pasta / "fora.json").exists() else []
ficam, usado = [], 0.0
for a in sorted(anos, key=lambda x: -x["ano"]):
    if usado + a["mb"] <= limite:
        ficam.append(a)
        usado += a["mb"]
    else:
        fora.append(a["ano"])
        shutil.rmtree(pasta / "db" / str(a["ano"]), ignore_errors=True)
(pasta / "anos.json").write_text(json.dumps(ficam, ensure_ascii=False))
(pasta / "fora.json").write_text(json.dumps(sorted(set(fora))))
print(f"Site limitado a {usado:.0f} MB; fora: {sorted(set(fora))}")
