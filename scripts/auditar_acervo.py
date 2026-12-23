"""Confere o acervo com as listas mensais do site oficial, de 1998 até hoje.

Para cada mês: quantos arquivos o site lista, quantos estão no padrão das edições (doe-AAAAMMDD.pdf)
e quantos estão no acervo. Edições listadas que faltam no acervo fazem o ano ser reprocessado
(o robô só baixa o que falta). Arquivos fora do padrão são apenas relatados, nunca baixados.

Uso: python scripts/auditar_acervo.py [--anos 1998-2026] [--pasta trabalho]
Saídas: conferencia.json, resumo no GITHUB_STEP_SUMMARY e "pendentes" (lista de anos) no GITHUB_OUTPUT.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
from collections import Counter
from pathlib import Path

import requests

from processar_ano import CABECALHOS, RX_PASTA, listar_pdfs_do_mes, nome_valido


def mes_do_link(url):
    p = RX_PASTA.search(url)
    return (int(p.group(1)), int(p.group(2))) if p else None


def manifesto_do_ano(ano, pasta):
    destino = pasta / str(ano)
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / f"manifesto-{ano}.json"
    subprocess.run(["gh", "release", "download", f"acervo-{ano}", "-p", arq.name, "-D", str(destino),
                    "--clobber"], capture_output=True)
    return json.loads(arq.read_text()) if arq.exists() else {}


def main():
    hoje = dt.date.today()
    ap = argparse.ArgumentParser()
    ap.add_argument("--anos", default=f"1998-{hoje.year}")
    ap.add_argument("--pasta", default="trabalho")
    a = ap.parse_args()
    a1, a2 = (a.anos.split("-") + [None])[:2]
    anos = range(int(a1), int(a2 or a1) + 1)
    pasta = Path(a.pasta)
    sessao = requests.Session()
    sessao.headers.update(CABECALHOS)

    relatorio, pendentes = [], []
    tot = Counter()
    for ano in anos:
        manifesto = manifesto_do_ano(ano, pasta)
        no_acervo = {u for u, v in manifesto.items() if v.get("status") == "ok"}
        listados = []
        for mes in range(1, 13):
            if (ano, mes) > (hoje.year, hoje.month):
                break
            listados += listar_pdfs_do_mes(sessao, ano, mes)
        validos = [u for u in listados if nome_valido(u)]
        fora = [u for u in listados if not nome_valido(u)]
        faltam = sorted(u for u in validos if u not in no_acervo
                        and manifesto.get(u, {}).get("status") not in ("suspeito", "ignorado"))
        sobram = sorted(u for u in no_acervo if u not in set(listados))
        por_mes = []
        for mes in range(1, 13):
            l = sum(1 for u in listados if mes_do_link(u) == (ano, mes))
            v = sum(1 for u in validos if mes_do_link(u) == (ano, mes))
            c = sum(1 for u in no_acervo if mes_do_link(u) == (ano, mes))
            por_mes.append({"mes": mes, "site": l, "edicoes": v, "acervo": c})
        item = {"ano": ano, "site": len(listados), "edicoes": len(validos), "acervo": len(no_acervo),
                "faltam": faltam, "fora_do_padrao": fora, "fora_da_lista": sobram,
                "suspeitos": sorted(u for u, v in manifesto.items() if v.get("status") == "suspeito"),
                "meses": por_mes}
        relatorio.append(item)
        tot.update(site=len(listados), edicoes=len(validos), acervo=len(no_acervo))
        if faltam:
            pendentes.append(str(ano))
        print(f"{ano}: site {len(listados)} | edições {len(validos)} | acervo {len(no_acervo)}"
              + (f" | faltam {len(faltam)}" if faltam else "")
              + (f" | fora do padrão {len(fora)}" if fora else ""), flush=True)

    Path("conferencia.json").write_text(json.dumps(
        {"em": dt.datetime.now().isoformat(timespec="minutes"), "total": dict(tot), "anos": relatorio},
        ensure_ascii=False, indent=1))

    linhas = [f"## Conferência do acervo com o site oficial ({hoje:%d/%m/%Y})", "",
              f"Arquivos listados no site: **{tot['site']}** · edições no padrão: **{tot['edicoes']}** · "
              f"no acervo: **{tot['acervo']}**", ""]
    dif = [r for r in relatorio if r["faltam"] or r["fora_do_padrao"] or r["fora_da_lista"] or r["suspeitos"]]
    if not dif:
        linhas.append("Tudo confere: cada edição listada no site está no acervo.")
    for r in dif:
        linhas.append(f"### {r['ano']}")
        for chave, titulo in (("faltam", "Faltam no acervo (o robô vai buscar)"),
                              ("fora_do_padrao", "Fora do padrão doe-AAAAMMDD (não baixados)"),
                              ("suspeitos", "Bloqueados por conter código suspeito"),
                              ("fora_da_lista", "No acervo, mas o site não lista mais")):
            if r[chave]:
                linhas.append(f"- {titulo}: " + ", ".join(u.split('/_edicoes/')[-1] for u in r[chave]))
        linhas.append("")
    resumo = "\n".join(linhas) + "\n"
    print(resumo)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(resumo)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"pendentes={json.dumps(pendentes)}\n")


if __name__ == "__main__":
    main()
