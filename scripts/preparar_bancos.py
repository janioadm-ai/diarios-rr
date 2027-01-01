"""Prepara os bancos do site, com os atos já separados, reaproveitando o trabalho anterior.

Para cada ano do acervo (release acervo-AAAA):
- se já existe "site-AAAA.sqlite" feito a partir do MESMO banco de origem e com as MESMAS regras
  de classificação, baixa esse pronto (rápido);
- senão, baixa o banco de origem, separa os atos (scripts/atos.py) e guarda "site-AAAA.sqlite"
  no release para as próximas publicações.

Uso (nos robôs): python scripts/preparar_bancos.py --saida bancos
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from atos import assinatura_localizadas, recriar_atos  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVOS_REGRAS = ["scripts/atos.py", "scripts/comum.py", "scripts/numero_diario.py", "config/classificacao.json"]


def regras_hash():
    h = hashlib.sha256()
    for a in ARQUIVOS_REGRAS:
        h.update((RAIZ / a).read_bytes())
    return h.hexdigest()[:16]


def gh_json(*args):
    return json.loads(subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout)


def baixar(tag, nome, pasta):
    subprocess.run(["gh", "release", "download", tag, "-p", nome, "-D", str(pasta), "--clobber"], check=True)
    return Path(pasta) / nome


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default="bancos")
    a = ap.parse_args()
    repo = os.environ["GITHUB_REPOSITORY"]
    regras = regras_hash()
    saida = Path(a.saida)
    tmp = Path("tmp-bancos")
    tmp.mkdir(exist_ok=True)
    tags = [t["tagName"] for t in gh_json("release", "list", "--limit", "300", "--json", "tagName")
            if t["tagName"].startswith("acervo-")]
    for tag in sorted(tags):
        ano = tag.split("-", 1)[1]
        rel = gh_json("api", f"repos/{repo}/releases/tags/{tag}")
        assets = {x["name"]: x for x in rel["assets"]}
        fonte = assets.get(f"doe-{ano}.sqlite")
        if not fonte:
            continue
        # mudou uma lei da planilha publicada no ano (config/publicacoes_externas.csv): só os atos daquele ano são refeitos
        esperado = {"fonte_id": fonte["id"], "regras": regras + assinatura_localizadas(ano)}
        destino = saida / ano / f"doe-{ano}.sqlite"
        destino.parent.mkdir(parents=True, exist_ok=True)
        nome_site, nome_marca = f"site-{ano}.sqlite", f"site-{ano}.json"
        if nome_site in assets and nome_marca in assets:
            marca = json.loads(baixar(tag, nome_marca, tmp).read_text())
            if marca == esperado:
                shutil.move(baixar(tag, nome_site, tmp), destino)
                print(f"{ano}: atos já separados (reaproveitado)")
                continue
        origem = baixar(tag, fonte["name"], tmp)
        n = recriar_atos(origem)
        site = tmp / nome_site
        shutil.move(origem, site)
        (tmp / nome_marca).write_text(json.dumps(esperado))
        # guardar é só um atalho para as próximas publicações: tenta 3 vezes e, se falhar, segue sem ele
        for tentativa in range(3):
            r = subprocess.run(["gh", "release", "upload", tag, "--clobber", str(site), str(tmp / nome_marca)])
            if r.returncode == 0:
                break
            time.sleep(20 * (tentativa + 1))
        else:
            print(f"::warning::{ano}: não consegui guardar o banco pronto no acervo; será refeito na próxima publicação")
        shutil.move(site, destino)
        print(f"{ano}: {n} atos separados e guardados para as próximas publicações")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
