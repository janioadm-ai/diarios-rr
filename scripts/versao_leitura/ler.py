"""Versão de leitura, etapa 1: lê a foto de cada página com seis programas gratuitos.

Três são rápidos e dizem onde está cada palavra: o Tesseract (três vezes), o PP-OCR (três vezes) e o texto invisível que já
vem no PDF. Os outros três são modelos de IA de código aberto, que rodam na própria máquina do GitHub, sem serviço pago:
LightOnOCR-2, LightOnOCR-3 e GLM-OCR. Acertam bem mais, mas não dizem a posição e às vezes inventam. Por isso nenhum vale
sozinho: quem decide palavra por palavra é a etapa 2 (juntar.py).

Uso: python scripts/versao_leitura/ler.py LISTA PARTE SAIDA
  LISTA: config/versao_leitura.json ou outro arquivo com {"partes": [[["1999-09-27", 1], ...], ...]} (edição e página)
  PARTE: qual das listas de páginas esta máquina lê
  SAIDA: arquivo .jsonl.xz, uma página por linha
"""
import base64
import json
import lzma
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import releitura as R  # noqa: E402

X, Y, LA, AL, TXT = R.X, R.Y, R.LA, R.AL, R.TXT
REPO = os.environ.get("GITHUB_REPOSITORY", "janioadm-ai/diarios-rr")
LEITORES = {"L2": "", "L3": "", "GLM": "Text Recognition:"}  # leitor -> o que ele espera que se peça
LETRA = 20  # altura da letra, em pontos da imagem, com que os três leem melhor


# ---------------------------------------------------------------- leituras rápidas, com a posição das palavras
def rapidas(tarefa):
    pdf, edicao, pagina = tarefa
    t0 = time.time()
    with R.fitz().open(pdf) as doc:
        page = doc[pagina - 1]
        reg = {"d": edicao, "p": pagina, "t": R.tipo_pagina(page), "m": [round(page.rect.width * 10), round(page.rect.height * 10)],
               "l": {"antiga": R.leitura_antiga(page)}}
        for nome, (dpi, modelo) in R.TESSERACT.items():
            reg["l"][nome] = R.leitura_tesseract(page, dpi, modelo)
        for dpi in (150, 200, 300):
            reg["l"][f"pp{dpi}"] = R.leitura_pp(page, dpi)
    reg["s"] = round(time.time() - t0, 1)
    return reg


# ---------------------------------------------------------------- corte da página em pedaços
def caixa(palavras):
    return (min(w[X] for w in palavras), min(w[Y] for w in palavras),
            max(w[X] + w[LA] for w in palavras), max(w[Y] + w[AL] for w in palavras))


def altura(linhas):
    return statistics.median([w[AL] for ln in linhas for w in ln if len(R.chave(w[TXT])) > 2] or [90])


def coluna(linha, calha, alt):
    """E (esquerda), D (direita) ou A (atravessa a página)."""
    if not calha:
        return "A"
    x0, y0, x1, y1 = caixa(linha)
    meio = calha[0] + calha[1] * ((y0 + y1) / 2 - alt / 2)
    return "E" if x1 < meio + 60 else "D" if x0 > meio - 60 else "A"


def fatiar(linhas, maximo, medida=None):
    """Junta linhas vizinhas da mesma coluna até o tamanho que os leitores de IA aguentam sem se perder."""
    grupos, atual = [], []
    palavras = [w for ln in linhas for w in ln]
    calha = R._calha(palavras, *medida, R._inclinacao(palavras, altura(linhas))) if medida else None
    onde = [coluna(ln, calha, medida[1]) if medida else "A" for ln in linhas]
    for i, ln in enumerate(linhas):
        if atual:
            todas = [linhas[j] for j in atual]
            a, b = caixa([w for lin in todas for w in lin]), caixa(ln)
            h = altura(todas + [ln])
            escala = LETRA / h  # pontos da imagem por décimo de ponto do papel
            larg, alt = max(a[2], b[2]) - min(a[0], b[0]), max(a[3], b[3]) - min(a[1], b[1])
            ultima = caixa(linhas[atual[-1]])
            if (onde[i] != onde[atual[-1]] or larg * escala * alt * escala / 784 > maximo or b[1] < ultima[1] - h
                    or min(a[2], b[2]) - max(a[0], b[0]) < -2 * h or b[1] - a[3] > 7 * h):
                grupos.append(atual)
                atual = []
        atual.append(i)
    if atual:
        grupos.append(atual)
    fora = []
    for g in grupos:
        todas = [linhas[j] for j in g]
        x0, y0, x1, y1 = caixa([w for lin in todas for w in lin])
        h = altura(todas)
        fora.append({"r": [round(max(0, x0 - h) / 10, 1), round(max(0, y0 - .5 * h) / 10, 1), round((x1 + h) / 10, 1), round((y1 + .5 * h) / 10, 1)],
                     "dpi": round(max(110, min(400, 720 * LETRA / h))), "g": g})
    return fora


def margem_direita(palavras, larg, alt):
    """Onde começa a coluna da direita, pela margem em que mais linhas começam no meio da página. Serve para página de tabela,
    em que o espaço entre descrição e valor parece ser o espaço entre as colunas. Devolve x, ou None se não houver margem clara
    (ao menos 15 linhas e 40% delas começando ali, e no máximo duas palavras passando por cima) ou se o corte comum já acertou."""
    h = statistics.median([w[AL] for w in palavras if len(R.chave(w[TXT])) > 1] or [90])
    linhas = [sorted(ln, key=lambda w: w[X]) for ln in R._encadear(palavras, h, R._inclinacao(palavras, h))]
    inicios = [b[X] for ln in linhas for a, b in zip([None] + ln, ln)
               if (a is None or b[X] - a[X] - a[LA] > 1.1 * h) and len(R.chave(b[TXT])) > 1 and .36 * larg < b[X] < .64 * larg]
    if not inicios:
        return None
    junto = lambda x: [a for a in inicios if abs(a - x) <= .45 * h]
    melhor = max(range(int(.36 * larg), int(.64 * larg), 10), key=lambda x: len(junto(x)))
    x = min(junto(melhor))
    cruzam = sum(w[X] < x - .3 * h and w[X] + w[LA] > x + .5 * h for w in palavras if w[Y] > .07 * alt)
    if len(junto(melhor)) < max(15, .4 * len(linhas)) or cruzam > 2:
        return None
    calha = R._calha(palavras, larg, alt, R._inclinacao(palavras, h))
    return x - .6 * h if not calha or x - calha[0] > 2 * h else None


def cortar(reg):
    """Linhas da página na ordem de leitura e os pedaços: {"r": recorte em pontos, "dpi", "g": as linhas que estão nele}."""
    palavras, medida = R.combinar(reg["l"]), reg["m"]
    linhas = R.montar(palavras, *medida)
    if not linhas:
        return [], []
    margem = margem_direita([w for ln in linhas for w in ln], *medida)
    if margem is None:
        return linhas, fatiar(linhas, 620, medida)
    # tabela: topo da página, coluna da esquerda até o valor e coluna da direita, cada um por sua vez
    meio = lambda w: w[Y] + w[AL] / 2
    topo = [w for w in palavras if meio(w) < .063 * medida[1]]
    corpo = [w for w in palavras if meio(w) >= .063 * medida[1]]
    linhas, pedacos = [], []
    for grupo in (topo, [w for w in corpo if w[X] + w[LA] / 2 < margem], [w for w in corpo if w[X] + w[LA] / 2 >= margem]):
        if grupo:
            novas = R.montar(grupo, *medida, colunas=False)
            pedacos += [{**q, "g": [len(linhas) + j for j in q["g"]]} for q in fatiar(novas, 560)]
            linhas += novas
    return linhas, pedacos


# ---------------------------------------------------------------- leitores de IA, na própria máquina
def servidor(leitor, pasta="leitores"):
    """Liga o leitor (llama.cpp) e devolve (processo, função que lê uma imagem)."""
    exe = next(iter(sorted(Path(pasta).rglob("llama-server"))))
    log = open(f"servidor-{leitor}.log", "w")
    proc = subprocess.Popen([str(exe), "-m", f"{pasta}/{leitor}.gguf", "--mmproj", f"{pasta}/{leitor}-olho.gguf", "--temp", "0",
                             "-c", "16384", "-np", "1", "-t", str(os.cpu_count()), "--port", "8080", "--jinja"], stdout=log, stderr=log,
                            env={**os.environ, "LD_LIBRARY_PATH": str(exe.parent)})
    for _ in range(300):
        try:
            if urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2).status == 200:
                break
        except OSError:
            time.sleep(1)
    else:
        raise SystemExit(f"{leitor} não ligou:\n" + Path(log.name).read_text()[-4000:])

    def ler(png, limite):
        partes = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}]
        if LEITORES[leitor]:
            partes.append({"type": "text", "text": LEITORES[leitor]})
        corpo = {"messages": [{"role": "user", "content": partes}], "temperature": 0, "max_tokens": limite, "cache_prompt": False}
        pedido = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", json.dumps(corpo).encode(), {"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(pedido, timeout=1500))["choices"][0]
        return r["message"]["content"], r["finish_reason"]
    return proc, ler


def ler_pedacos(ler, page, pedacos):
    fora = []
    for q in pedacos:
        px = page.get_pixmap(matrix=R.fitz().Matrix(q["dpi"] / 72, q["dpi"] / 72), clip=R.fitz().Rect(q["r"]), colorspace=R.fitz().csRGB)
        try:
            t, fim = ler(px.tobytes("png"), 120 + 14 * q["n"])
            fora.append({"t": t, "fim": fim})
        except Exception as e:  # um pedaço com defeito não derruba a página: os outros leitores votam nele
            fora.append({"t": "", "fim": f"erro {type(e).__name__}: {e}"[:200]})
    return fora


def baixar(edicao, pasta):
    a, m, d = edicao.split("-")
    nome = f"DOE_{d}-{m}-{a}.pdf"
    destino = Path(pasta) / nome
    if not destino.exists():
        subprocess.run(["curl", "-sSfL", "--retry", "6", "--retry-delay", "10", "--retry-all-errors", "-o", str(destino),
                        f"https://github.com/{REPO}/releases/download/acervo-{a}/{nome}"], check=True)
    return destino


def main(lista, parte, saida):
    from multiprocessing import Pool
    tarefas = json.loads(Path(lista).read_text())["partes"][int(parte)]
    Path("pdfs").mkdir(exist_ok=True)
    pdfs = {e: baixar(e, "pdfs") for e in sorted({e for e, _ in tarefas})}
    t0 = time.time()
    with Pool(os.cpu_count()) as pool:
        regs = pool.map(rapidas, [(str(pdfs[e]), e, p) for e, p in tarefas], chunksize=1)
    for reg in regs:
        linhas, pedacos = cortar(reg)
        reg["c"] = [{"r": q["r"], "dpi": q["dpi"], "n": sum(len(linhas[j]) for j in q["g"])} for q in pedacos]
        reg["q"] = {}
    print(f"{len(regs)} páginas, {sum(len(r['c']) for r in regs)} pedaços; leituras rápidas em {time.time() - t0:.0f} s", flush=True)
    for leitor in LEITORES:
        proc, ler = servidor(leitor)
        for reg in regs:
            t0 = time.time()
            with R.fitz().open(pdfs[reg["d"]]) as doc:
                reg["q"][leitor] = ler_pedacos(ler, doc[reg["p"] - 1], reg["c"])
            reg["s"] += round(time.time() - t0, 1)
            print(leitor, reg["d"], "p.", reg["p"], f"{time.time() - t0:.0f} s, {len(reg['c'])} pedaços,",
                  sum(q["fim"] != "stop" for q in reg["q"][leitor]), "sem terminar", flush=True)
        proc.terminate()
        proc.wait()
    with lzma.open(saida, "wt", encoding="utf-8", preset=6) as f:
        for reg in regs:
            f.write(json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
