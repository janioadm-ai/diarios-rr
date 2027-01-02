"""Conferência da numeração dos atos do Executivo, com todo o acervo de uma vez.

Séries conferidas:
- "E":   decretos com sufixo -E (numeração contínua desde a década de 1990, não recomeça no ano);
- "P":   decretos com sufixo -P (de pessoal; a numeração recomeça a cada ano);
- "lei": leis ordinárias (numeração contínua);
- "lc":  leis complementares (numeração contínua).

Como funciona
1. Junta todos os atos numerados de todos os anos. Um decreto de 29/12 publicado em janeiro conta no ano da sua
   data, não no ano do diário.
2. Monta a "cadeia confiável": a maior sequência em que número e data crescem juntos. Fica de fora o que não
   combina, como um erro de digitação no diário ("24.097-E de 24 de abril de 2018", quando a sequência de abril
   estava em 25.0xx) ou a citação de um número antigo. Antes, esses erros alargavam a faixa do ano e criavam
   centenas de lacunas falsas.
3. A faixa de cada ano vai do primeiro ao último número da cadeia daquele ano. Nas séries contínuas, o ano começa
   logo depois do último número do ano anterior.
4. Cada número que falta na faixa recebe uma situação:
   - "sem_diarios": a data provável cai num período em que o acervo não tem diários;
   - "leitura_insuficiente": o ano tem leitura fraca (menos de 60% dos decretos -E reconhecidos ou, até 2005, quando os
     diários são escaneados, menos de 90%). Listar cada número desses anos seria ruído;
   - "fora_do_doe": consta de fonte oficial externa como publicada em outro veículo (ex.: lei promulgada pela
     Assembleia e publicada no Diário da ALE), conforme config/publicacoes_externas.csv;
   - "nao_localizado": o acervo tem os diários do período e o ato não foi achado. Esta é a lista que vale procurar
     em outras fontes.
5. Para cada número não localizado, o texto completo dos diários é varrido em busca de citações
   (ex.: "alterado pelo Decreto nº 24.705-E"). A citação comprova que o ato existe e dá uma pista da data e do
   assunto.
"""
import bisect
import re
from datetime import date, timedelta

SERIES = {
    "E": ("Decretos", "numero_norm GLOB '*[0-9]E' AND especie='Decretos' AND tipo NOT IN "
          "('Decreto municipal','Decreto legislativo (ALE)')"),
    "P": ("Decretos", "numero_norm GLOB '*[0-9]P' AND especie='Decretos' AND tipo NOT IN "
          "('Decreto municipal','Decreto legislativo (ALE)')"),
    "lei": ("Leis", "tipo='Lei ordinária' AND numero_norm GLOB '[0-9]*'"),
    "lc": ("Leis", "tipo='Lei complementar' AND numero_norm GLOB '[0-9]*'"),
}
CONTINUAS = ("E", "lei", "lc")
NOME = {"E": "Decreto {n}-E", "P": "Decreto {n}-P", "lei": "Lei {n}", "lc": "Lei Complementar {n}"}
COBERTURA_MINIMA = 0.6  # só para decretos -E e -P: abaixo disso o ano tem leitura insuficiente
# diários escaneados (até 2005): o número impresso muitas vezes não dá para ler, e o decreto está lá
ESCANEADOS_ATE, COBERTURA_ESCANEADOS = 2005, 0.9
BURACO_SEM_DIARIOS = 10  # dias seguidos sem edição no acervo
RX_CPF = re.compile(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}|[*X]{3}\.\d{3}\.\d{3}-[*X\d]{2}")


def _data(s):
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def _num_fmt(n):
    return f"{n:,}".replace(",", ".")


def nome_ato(serie, n):
    return NOME[serie].format(n=_num_fmt(n))


def coletar(con):
    """(serie, numero, data_ato, data_pub, edicao, pagina) de um banco anual + datas das edições."""
    linhas = []
    tem_norm = con.execute("SELECT 1 FROM pragma_table_info('atos') WHERE name='numero_norm'").fetchone()
    if tem_norm:
        for serie, (_, onde) in SERIES.items():
            for norm, d_ato, d_pub, ed, pag in con.execute(
                    f"SELECT a.numero_norm, a.data_ato, a.data, e.edicao, a.pagina FROM atos a "
                    f"JOIN edicoes e ON e.id = a.edicao_id WHERE {onde.replace('numero_norm', 'a.numero_norm')}"):
                dig = re.sub(r"\D", "", norm)
                if dig and len(dig) <= 6:
                    linhas.append((serie, int(dig), d_ato or "", d_pub, (ed or "").strip(), pag))
    datas = [r[0] for r in con.execute("SELECT DISTINCT data FROM edicoes")]
    return linhas, datas


def _cadeia(pontos):
    """Maior subsequência em que número e data crescem juntos (pontos já ordenados por data, número)."""
    fins, idx, ant = [], [], [None] * len(pontos)
    for i, (_, n) in enumerate(pontos):
        k = bisect.bisect_right(fins, n)
        if k == len(fins):
            fins.append(n)
            idx.append(i)
        else:
            fins[k] = n
            idx[k] = i
        ant[i] = idx[k - 1] if k else None
    out, i = [], idx[-1] if idx else None
    while i is not None:
        out.append(pontos[i])
        i = ant[i]
    return out[::-1]


def calcular(linhas, datas_edicoes, ano_min=1998, ano_max=None, externas=()):
    eds = sorted({d for d in map(_data, datas_edicoes) if d})
    ano_max = ano_max or (eds[-1].year if eds else date.today().year)
    anos_com_diarios = {e.year for e in eds}

    def sem_diarios(d1, d2):
        if not eds:
            return True
        d1, d2 = min(d1, d2), max(d1, d2)
        i, j = bisect.bisect_left(eds, d1), bisect.bisect_right(eds, d2)
        marcos = [d1] + eds[i:j] + [d2]
        return max((b - a).days for a, b in zip(marcos, marcos[1:])) > BURACO_SEM_DIARIOS

    fora = {(e["serie"], e["numero"]): e for e in externas}  # publicadas fora do DOE (config/publicacoes_externas.csv)
    faixas, lacunas = [], []
    for serie in SERIES:
        ls = [r for r in linhas if r[0] == serie]
        # data do ato; sem ela (ou absurda), a data da publicação
        pts_all = []
        for _, n, d_ato, d_pub, ed, pag in ls:
            d = _data(d_ato)
            dp = _data(d_pub)
            if not d or not dp or abs(d.year - dp.year) > 1 or d > dp + timedelta(days=3):
                d = dp
            if d:
                pts_all.append((d, n))
        grupos = ([sorted(set(pts_all))] if serie in CONTINUAS else
                  [sorted({p for p in pts_all if p[0].year == a}) for a in range(ano_min, ano_max + 1)])
        ult_hi = None
        for pts in grupos:
            if not pts:
                continue
            cad = _cadeia(pts)
            presentes_serie = ({n for _, n in pts_all} if serie in CONTINUAS
                               else {n for d, n in pts_all if d.year == pts[0][0].year})
            por_ano = {}
            for d, n in cad:
                por_ano.setdefault(d.year, []).append((d, n))
            for ano in sorted(por_ano):
                if ano < ano_min or ano > ano_max or ano not in anos_com_diarios:
                    continue  # só anos que têm diários no acervo
                cadeia_ano = por_ano[ano]
                # pontas soltas: um número muito distante do vizinho no começo ou no fim do ano é erro de leitura que
                # a cadeia aceitou por estar "em ordem" (ex.: um "2.395-E" em 2 de janeiro); não define a faixa
                while len(cadeia_ano) >= 5:
                    lim = max(20, (cadeia_ano[-1][1] - cadeia_ano[0][1]) // 10)
                    if cadeia_ano[1][1] - cadeia_ano[0][1] > lim:
                        cadeia_ano = cadeia_ano[1:]
                    elif cadeia_ano[-1][1] - cadeia_ano[-2][1] > lim:
                        cadeia_ano = cadeia_ano[:-1]
                    else:
                        break
                if len(cadeia_ano) < 5:
                    continue
                lo, hi = cadeia_ano[0][1], cadeia_ano[-1][1]
                if serie in CONTINUAS and ult_hi is not None and ult_hi < lo and lo - ult_hi < (hi - lo) // 2 + 20:
                    lo = ult_hi + 1
                ult_hi = hi if serie in CONTINUAS else None
                falta = [n for n in range(lo, hi + 1) if n not in presentes_serie]
                total = hi - lo + 1
                cob = 1 - len(falta) / total
                fraca = serie in ("E", "P") and cob < (COBERTURA_ESCANEADOS if ano <= ESCANEADOS_ATE else COBERTURA_MINIMA)
                anc_n = [n for _, n in cad]
                cont = {"sem_diarios": 0, "leitura_insuficiente": 0, "nao_localizado": 0, "fora_do_doe": 0}
                for n in falta:
                    k = bisect.bisect_left(anc_n, n)
                    a = cad[max(k - 1, 0)][0]
                    b = cad[min(k, len(cad) - 1)][0]
                    ext = fora.get((serie, n))
                    if ext and ext.get("situacao", "fora_do_doe") == "fora_do_doe" and ext["veiculo"] \
                            and ext["veiculo"].upper() != "DOE":
                        sit = "fora_do_doe"  # ex.: lei promulgada pela Assembleia e publicada no Diário da ALE
                    elif sem_diarios(a, b):
                        sit = "sem_diarios"
                    elif fraca:
                        sit = "leitura_insuficiente"
                    else:
                        sit = "nao_localizado"
                    cont[sit] += 1
                    lac = {"serie": serie, "numero": n, "ano": ano, "situacao": sit,
                           "entre": [min(a, b).isoformat(), max(a, b).isoformat()]}
                    if ext:
                        lac["fonte_externa"] = {k: ext.get(k) for k in ("veiculo", "edicao", "data_publicacao", "pagina",
                                                                        "link", "ficha", "observacao")}
                    lacunas.append(lac)
                faixas.append({"serie": serie, "ano": ano, "primeiro": lo, "ultimo": hi,
                               "encontrados": total - len(falta), "cobertura": round(cob * 100, 1), **cont})
    return {"faixas": faixas, "lacunas": lacunas}


def _consulta(serie, n):
    mil = f"{n // 1000} {n % 1000:03d}" if n >= 1000 else str(n)
    if serie == "E":
        return f'NEAR("decreto" "{mil} e", 4)'
    if serie == "P":
        return f'NEAR("decreto" "{mil} p", 4)'
    if serie == "lc":
        return f'NEAR("complementar" "{mil}", 4)'
    return f'NEAR("lei" "{mil}", 3)'


def citacoes(con, alvos, max_por_ato=3):
    """Procura no texto completo do banco citações dos números não localizados. alvos: lista de lacunas (dicts),
    atualizadas no lugar com 'citacoes': [{data, edicao, pagina, trecho}]."""
    for lac in alvos:
        ja = lac.setdefault("citacoes", [])
        if len(ja) >= max_por_ato:
            continue
        n = lac["numero"]
        num_rx = re.compile((rf"{n // 1000}\.?{n % 1000:03d}" if n >= 1000 else rf"(?<![\d.]){n}") + r"(?!\d)")
        try:
            ids = [r[0] for r in con.execute("SELECT rowid FROM busca WHERE busca MATCH ? LIMIT 8",
                                             (_consulta(lac["serie"], n),))]
        except Exception:  # noqa: BLE001
            continue
        for rid in ids:
            if len(ja) >= max_por_ato:
                break
            r = con.execute("SELECT m.data, e.edicao, m.pagina, c.texto FROM meta m JOIN edicoes e ON e.id = m.edicao_id "
                            "JOIN conteudo c ON c.id = m.id WHERE m.id = ?", (rid,)).fetchone()
            if not r:
                continue
            m = num_rx.search(r[3] or "")
            trecho = ""
            if m:
                trecho = " ".join((r[3][max(0, m.start() - 90): m.end() + 110]).split())
                trecho = RX_CPF.sub("***", trecho)
            ja.append({"data": r[0], "edicao": (r[1] or "").strip(), "pagina": r[2], "trecho": trecho})
