"""Correções pontuais no acervo, conferidas uma a uma (rodar uma vez pelo robô "Corrigir acervo").

Origem: conferência de 23/12/2026 entre as listas mensais do site oficial (1998-2025) e o acervo.
O acervo bateu mês a mês em todos os anos, exceto:

1) 2025/01 - o site oficial listou três arquivos que não são edições: "test.pdf", "1.pdf" e
   "1.php26wcfks4ms.pdf". Os dois primeiros não abriram; o terceiro é um PDF de 1 página com
   código que roda ao abrir e tenta enviar dados a um servidor externo. Ele entrou no acervo
   como DOE_01-01-2025_2.pdf e sai agora: do banco, do manifesto e da cópia de segurança.
2) 2024/01 - "doe-20230103.pdf" é a edição nº 4591 de 03/01/2024 (data impressa na capa) com o
   ano errado no nome. Estava no acervo como 03/01/2023; passa a 03/01/2024.

Uso: python scripts/corrigir_acervo.py 2025 --pasta trabalho [--enviar]
O script é idempotente: rodar de novo não muda nada.
"""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BASE = "https://www.imprensaoficial.rr.gov.br/_edicoes"

CORRECOES = {
    2025: {
        "remover": [f"{BASE}/2025/01/1.php26wcfks4ms.pdf"],
        "ignorar": {
            f"{BASE}/2025/01/1.php26wcfks4ms.pdf": "PDF com código malicioso listado no site oficial; não é edição",
            f"{BASE}/2025/01/1.pdf": "arquivo de teste listado no site oficial; não é edição",
            f"{BASE}/2025/01/test.pdf": "arquivo de teste listado no site oficial; não é edição",
        },
    },
    2024: {
        "redatar": {f"{BASE}/2024/01/doe-20230103.pdf": ("2024-01-03", "DOE_03-01-2024.pdf")},
    },
}


def gh(*args, check=True):
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True).stdout


def id_do_asset(tag, nome):
    repo = os.environ["GITHUB_REPOSITORY"]
    saida = gh("api", f"repos/{repo}/releases/tags/{tag}", "--jq",
               f'.assets[] | select(.name=="{nome}") | .id', check=False).strip()
    return saida or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ano", type=int)
    ap.add_argument("--pasta", default="trabalho")
    ap.add_argument("--enviar", action="store_true")
    a = ap.parse_args()
    regras = CORRECOES.get(a.ano)
    if not regras:
        sys.exit(f"Nenhuma correção prevista para {a.ano}.")

    pasta = Path(a.pasta) / str(a.ano)
    banco = pasta / f"doe-{a.ano}.sqlite"
    man_arq = pasta / f"manifesto-{a.ano}.json"
    manifesto = json.loads(man_arq.read_text())
    con = sqlite3.connect(banco)
    tag = f"acervo-{a.ano}"
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    mudou, apagar, renomear = False, [], []

    for url in regras.get("remover", []):
        ed = con.execute("SELECT id, arquivo FROM edicoes WHERE url_original=?", (url,)).fetchone()
        if ed:
            con.execute("DELETE FROM busca WHERE rowid IN (SELECT id FROM meta WHERE edicao_id=?)", (ed[0],))
            con.execute("DELETE FROM conteudo WHERE id IN (SELECT id FROM meta WHERE edicao_id=?)", (ed[0],))
            con.execute("DELETE FROM meta WHERE edicao_id=?", (ed[0],))
            con.execute("DELETE FROM edicoes WHERE id=?", (ed[0],))
            print(f"Removida do banco: {url} ({ed[1]})")
            mudou = True
        arq = manifesto.get(url, {}).get("arquivo")
        if arq:
            apagar.append(arq)

    for url, motivo in regras.get("ignorar", {}).items():
        novo = {"status": "ignorado", "motivo": motivo}
        if manifesto.get(url) != novo:
            manifesto[url] = novo
            mudou = True

    for url, (data, arquivo) in regras.get("redatar", {}).items():
        ed = con.execute("SELECT id, data, arquivo FROM edicoes WHERE url_original=?", (url,)).fetchone()
        if not ed:
            print(f"Não está no banco (nada a fazer): {url}")
            continue
        if ed[1] != data or ed[2] != arquivo:
            copia = f"https://github.com/{repo}/releases/download/{tag}/{arquivo}" if repo else ""
            con.execute("UPDATE edicoes SET data=?, arquivo=?, url_copia=? WHERE id=?", (data, arquivo, copia, ed[0]))
            con.execute("UPDATE meta SET data=? WHERE edicao_id=?", (data, ed[0]))
            print(f"Data corrigida: {url}  {ed[1]} -> {data}  ({ed[2]} -> {arquivo})")
            if ed[2] != arquivo:
                renomear.append((ed[2], arquivo))
            mudou = True
        m = manifesto.get(url, {})
        if m.get("data") != data or m.get("arquivo") != arquivo:
            m.update(data=data, arquivo=arquivo)
            manifesto[url] = m
            mudou = True

    con.commit()
    if mudou:
        con.execute("INSERT INTO busca(busca) VALUES('optimize')")
        con.commit()
        con.execute("VACUUM")
    con.close()
    man_arq.write_text(json.dumps(manifesto, ensure_ascii=False, indent=1))

    if not a.enviar:
        print("Teste local: nada enviado." if mudou else "Nada a corrigir.")
        return
    if mudou:
        gh("release", "upload", tag, "--clobber", str(banco), str(man_arq))
        print("Banco e manifesto atualizados no acervo.")
    for velho, novo in renomear:
        aid = id_do_asset(tag, velho)
        if aid and not id_do_asset(tag, novo):
            gh("api", "-X", "PATCH", f"repos/{repo}/releases/assets/{aid}", "-f", f"name={novo}")
            print(f"Cópia renomeada: {velho} -> {novo}")
    for nome in apagar:
        if id_do_asset(tag, nome):
            gh("release", "delete-asset", tag, nome, "-y")
            print(f"Cópia apagada do acervo: {nome}")


if __name__ == "__main__":
    main()
