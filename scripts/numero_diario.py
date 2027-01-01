"""Número do Diário Oficial, lido no topo da primeira página e conferido pela sequência do ano.

Até meados de 2016, o número não vinha escrito como "Edição Nº 1234": ficava solto no topo ("Nº 1.739", "081", "(142)",
"729"), e o site mostrava "DOE nº —". Aqui o topo dá os números candidatos de cada edição, e só vale o que entra na
sequência: sempre crescente, num passo parecido com o dos dias úteis entre uma edição e outra. Entre dois números
conferidos, o vão que fecha certinho (de 124 a 127 há duas edições) também é preenchido. O que não fecha fica sem número.
"""
import collections
import datetime
import re

# de dezembro de 2005 a abril de 2006, o número está só no desenho do topo. Pontos conferidos a olho: {data: número}
CONFERIDOS = {"2005-12-05": 226, "2005-12-30": 244, "2006-01-02": 245, "2006-04-11": 313}
CERTO = 20  # peso de um número já conhecido ou conferido
RX_SUMARIO = re.compile(r"\n\W*S\s?U\s?M\s?[AÁ]\s?R\s?I\s?O", re.I)
RX_NUMERO = re.compile(r"(N\s?[º°O.*'\"”“]{0,3}\s*)?([(\[]?)(?<![\d.,/])(\d{1,2}[.,]\s?\d{3}|\d{2,4})(?![\d/]|[.,]\d|\s*[º°ª])([)\]]?)")


def candidatos(texto):
    """{número: peso} do topo da primeira página (antes do sumário)."""
    m = RX_SUMARIO.search(texto)
    topo, fora = texto[:m.start() if m and m.start() > 60 else 900][:1100], {}
    for linha in topo.upper().split("\n"):
        for m in RX_NUMERO.finditer(linha):
            n, antes = int(re.sub(r"\D", "", m[3])), linha[:m.start()]
            sozinho = linha.strip() == m[0].strip()
            if 1985 <= n <= 2030 and not (sozinho or m[1] or re.search(r"[.,]", m[3])):
                continue  # ano (mas "1985" a "2030" também foram números de edição, em 2013: ali vêm sozinhos na linha)
            if n <= 31 and (re.search(r"\bDE\s*$", antes) or re.match(r"\s*DE\s+[A-ZÇ]{4,}", linha[m.end():])):
                continue  # dia
            peso = (1 + 2 * bool(m[1]) + bool(re.search(r"INSTALA|ESTADO\s*$|DE (?:19|20)\d\d", antes)) + bool(m[2] or m[4])
                    + sozinho)
            if 1 <= n <= 6000:
                fora[n] = max(fora.get(n, 0), peso)
    return fora


def _dias_uteis(a, b):
    a, b = map(datetime.date.fromisoformat, (a, b))
    return sum((a + datetime.timedelta(k + 1)).weekday() < 5 for k in range((b - a).days))


def sequencia(edicoes):
    """edicoes: [(data, {número: peso})] por data. Devolve {posição: número} da sequência com mais apoio no ano."""
    nos = [(i, n, p) for i, (_, c) in enumerate(edicoes) for n, p in c.items()]
    if not nos:
        return {}
    valor, anterior = [p for _, _, p in nos], [-1] * len(nos)
    for a, (i, n, p) in enumerate(nos):
        for b in range(a - 1, -1, -1):
            j, m, q = nos[b]
            if j == i or i - j > 25 and not (p >= CERTO and q >= CERTO):
                continue
            uteis, passo = _dias_uteis(edicoes[j][0], edicoes[i][0]), n - m
            if passo < max(1, i - j - 2) or passo > 1.15 * uteis + 3 or passo < 0.6 * uteis - 3:
                continue
            v = valor[b] + p - 0.15 * (i - j - 1)
            if v > valor[a]:
                valor[a], anterior[a] = v, b
    a, fora = max(range(len(nos)), key=valor.__getitem__), {}
    while a >= 0:
        fora[nos[a][0]] = nos[a][1]
        a = anterior[a]
    lidos = sorted(fora)
    for a, b in zip(lidos, lidos[1:]):
        if b - a > 1 and fora[b] - fora[a] == b - a:
            fora.update({k: fora[a] + k - a for k in range(a + 1, b)})
    return fora


def numerar(con):
    """Preenche edicoes.edicao das edições sem número. Devolve (quantas ganharam número, quantas continuam sem)."""
    linhas = con.execute("SELECT e.id, e.data, e.edicao, (SELECT c.texto FROM meta m JOIN conteudo c ON c.id = m.id WHERE m.edicao_id = e.id "
                         "AND m.pagina = 1) FROM edicoes e ORDER BY e.data, e.id").fetchall()
    if all((ed or "").strip() for _, _, ed, _ in linhas):
        return 0, 0
    # os números já conhecidos (e os conferidos a olho) entram com peso alto, para a sequência passar por eles
    edicoes = [(data, {int(ed): CERTO} if (ed or "").strip().isdigit() else {CONFERIDOS[data]: CERTO} if data in CONFERIDOS
                else candidatos(texto or "")) for _, data, ed, texto in linhas]
    numeros, novas, sem = sequencia(edicoes), 0, 0
    for i, (ident, _, ed, _) in enumerate(linhas):
        if (ed or "").strip():
            continue
        if i in numeros:
            con.execute("UPDATE edicoes SET edicao = ? WHERE id = ?", (str(numeros[i]), ident))
            novas += 1
        else:
            sem += 1
    return novas, sem
