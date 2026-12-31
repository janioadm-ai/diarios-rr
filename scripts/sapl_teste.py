"""Teste do SAPL da Assembleia Legislativa (sapl.al.rr.leg.br): o que vem preenchido nas leis de um ano?

Não grava nada no acervo. Só baixa as normas jurídicas do ano pedido pela API pública do SAPL e mostra:
- quantas normas há, de que tipos;
- em quantas vêm preenchidos a data, o veículo e a página da publicação (o que permite ir direto à edição do DOE);
- alguns exemplos.
O resultado decide se o SAPL serve para conferir as leis do Consulte o DOE.

Uso: python scripts/sapl_teste.py 2025 2026
"""
import json
import sys
from collections import Counter

import requests

BASE = "https://sapl.al.rr.leg.br"
CAMPOS = ("numero", "ano", "data", "ementa", "data_publicacao", "veiculo_publicacao", "pagina_inicio_publicacao",
          "pagina_fim_publicacao", "texto_integral", "esfera_federacao", "tipo")


def baixar(sessao, url, params=None):
    r = sessao.get(url, params=params, timeout=60)
    print(f"GET {r.url} -> {r.status_code}")
    r.raise_for_status()
    return r.json()


def main(anos):
    s = requests.Session()
    s.headers["User-Agent"] = "consulte-o-doe (teste do SAPL; contato pelo repositório janioadm-ai/diarios-rr)"
    tipos = {}
    try:
        url = f"{BASE}/api/norma/tiponormajuridica/"
        while url:
            j = baixar(s, url, {"page_size": 100} if "page=" not in url else None)
            for t in j.get("results", []):
                tipos[t["id"]] = t.get("descricao") or t.get("sigla")
            url = (j.get("pagination") or {}).get("links", {}).get("next") or j.get("next")
    except Exception as e:  # noqa: BLE001
        print("Tipos de norma: falhou", e)
    print("Tipos de norma:", tipos)
    resumo = {}
    for ano in anos:
        normas, url, params = [], f"{BASE}/api/norma/normajuridica/", {"ano": ano, "page_size": 100}
        while url:
            j = baixar(s, url, params)
            params = None
            normas += j.get("results", [])
            url = (j.get("pagination") or {}).get("links", {}).get("next") or j.get("next")
        if normas:
            print("Campos de uma norma:", sorted(normas[0].keys()))
        cont = Counter(tipos.get(n.get("tipo"), n.get("tipo")) for n in normas)
        preench = {c: sum(1 for n in normas if n.get(c) not in (None, "", [])) for c in CAMPOS}
        veiculos = Counter(str(n.get("veiculo_publicacao") or "")[:40] for n in normas).most_common(10)
        print(f"\n== {ano}: {len(normas)} normas; tipos {dict(cont)}")
        print("Preenchidos:", preench)
        print("Veículos mais comuns:", veiculos)
        for n in normas[:5]:
            print({c: (str(n.get(c))[:90] if n.get(c) is not None else None) for c in CAMPOS})
        resumo[ano] = {"total": len(normas), "tipos": dict(cont), "preenchidos": preench, "veiculos": veiculos,
                       "exemplos": [{c: n.get(c) for c in CAMPOS} for n in normas[:20]]}
    with open("sapl-teste.json", "w", encoding="utf-8") as f:
        json.dump({"tipos": tipos, "anos": resumo}, f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]] or [2025, 2026])
