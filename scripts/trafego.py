"""Coleta o tráfego do site (Cloudflare Web Analytics) e acumula o histórico diário em trafego.json.

O arquivo fica na release "estatisticas" do GitHub, fora do site: nada é acrescentado às páginas além
do pequeno sinalizador da própria Cloudflare (ativado no painel da Cloudflare, não neste código).

Uso: python scripts/trafego.py trafego.json   (lê CLOUDFLARE_API_TOKEN e CLOUDFLARE_ACCOUNT_ID)
Nunca falha a execução: sem permissão ou sem dados, só avisa.
"""
import datetime as dt
import json
import os
import sys
import urllib.request

HOSTS = {"diarios-rr.pages.dev"}
API = "https://api.cloudflare.com/client/v4/graphql"
CONSULTA = """
query($conta: String!, $de: Date!, $ate: Date!) {
  viewer { accounts(filter: {accountTag: $conta}) {
    dias: rumPageloadEventsAdaptiveGroups(filter: {date_geq: $de, date_leq: $ate}, limit: 5000,
                                          orderBy: [date_ASC]) {
      count sum { visits } dimensions { date requestHost }
    }
    paises: rumPageloadEventsAdaptiveGroups(filter: {date_geq: $de, date_leq: $ate}, limit: 5000) {
      count sum { visits } dimensions { date requestHost countryName }
    }
  } }
}"""


def consultar(token, conta, de, ate):
    corpo = json.dumps({"query": CONSULTA, "variables": {"conta": conta, "de": de, "ate": ate}}).encode()
    req = urllib.request.Request(API, data=corpo, headers={"Authorization": f"Bearer {token}",
                                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        resp = json.load(r)
    if resp.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "?") for e in resp["errors"]))
    return resp["data"]["viewer"]["accounts"][0]


def main(caminho):
    token, conta = os.environ.get("CLOUDFLARE_API_TOKEN"), os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    try:
        with open(caminho, encoding="utf-8") as f:
            hist = json.load(f)
    except (OSError, ValueError):
        hist = {"site": "https://diarios-rr.pages.dev", "dias": {}}
    if not (token and conta):
        print("::warning::Sem token/conta da Cloudflare; tráfego não coletado")
        return 0
    hoje = dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).date()  # horário de Manaus
    de = (hoje - dt.timedelta(days=6)).isoformat()
    try:
        dados = consultar(token, conta, de, hoje.isoformat())
    except Exception as e:  # permissão ausente, Web Analytics desligado, rede...
        print(f"::warning::Tráfego não coletado: {e}")
        return 0
    hosts = {}
    for g in dados["dias"]:
        hosts[g["dimensions"]["requestHost"]] = hosts.get(g["dimensions"]["requestHost"], 0) + g["count"]
    print(f"Endereços vistos na Cloudflare (páginas): {hosts or 'nenhum ainda'}")
    novos = {}
    for g in dados["dias"]:
        d = g["dimensions"]
        if d["requestHost"] in HOSTS or d["requestHost"].endswith(".diarios-rr.pages.dev"):
            dia = novos.setdefault(d["date"], {"visitas": 0, "paginas": 0, "paises": {}})
            dia["visitas"] += g["sum"]["visits"]
            dia["paginas"] += g["count"]
    for g in dados["paises"]:
        d = g["dimensions"]
        if (d["requestHost"] in HOSTS or d["requestHost"].endswith(".diarios-rr.pages.dev")) and d["date"] in novos:
            p = novos[d["date"]]["paises"]
            p[d["countryName"] or "?"] = p.get(d["countryName"] or "?", 0) + g["sum"]["visits"]
    hist["dias"].update(novos)  # os últimos 7 dias são recontados a cada coleta
    hist["dias"] = dict(sorted(hist["dias"].items()))
    hist["atualizado"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, indent=1)
    with open(os.path.splitext(caminho)[0] + ".csv", "w", encoding="utf-8") as f:  # para o painel no Claude
        f.write("data,visitas,paginas\n")
        for d, v in hist["dias"].items():
            f.write(f"{d},{v['visitas']},{v['paginas']}\n")
    total = sum(v["visitas"] for v in hist["dias"].values())
    print(f"Tráfego: {len(novos)} dia(s) atualizados; {len(hist['dias'])} dias no histórico; {total} visitas no total")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "trafego.json"))
