"""Relê as páginas escaneadas dos diários antigos (1998 a 2007).

De 1998 a 2005, quase toda página do PDF é a foto do papel com um texto invisível por cima, feito pelo programa do
escâner da Imprensa Oficial e cheio de erros ("PORLARIA", "LEI N* 289", nomes trocados). A busca do site usava esse texto.

Aqui cada página escaneada é lida de novo por programas diferentes (as "leituras"), e as leituras são combinadas palavra
por palavra, pela posição na página: fica a forma com mais apoio, que soma os votos das leituras (com a confiança de cada
uma) e pontos para palavra que existe nos diários digitais (config/vocabulario.txt.xz). O texto antigo também vota. Nada é
inventado: toda palavra do resultado foi lida na imagem por pelo menos um dos programas. Página que já nasceu digital
(quase todas de 2006 e 2007) fica como está: o texto dela é o original, e reler a imagem só pioraria.

Etapas:
  python scripts/releitura.py ler ANO PARTE PASTA         lê os PDFs de PASTA/pdfs; grava leituras-ANO-PARTE.jsonl.xz
  python scripts/releitura.py combinar ANO PASTA          junta as leituras de cada página; grava textos-ANO.jsonl.xz
  python scripts/releitura.py aplicar BANCO TEXTOS         troca o texto das páginas no banco do ano e refaz a busca
"""
import bisect
import collections
import json
import lzma
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
VOCABULARIO = RAIZ / "config" / "vocabulario.txt.xz"
MODELO_PRECISO = Path(os.environ.get("TESSDATA_PRECISO", RAIZ / "tessdata_preciso"))

# leituras: nome -> (resolução, modelo do Tesseract). "antiga" é o texto invisível do PDF; "pp" é o PP-OCRv6 (RapidOCR)
TESSERACT = {"t230": (230, "rapido"), "b300": (300, "preciso"), "t200": (200, "rapido")}
PESO = {"t230": 1.0, "b300": 1.0, "t200": 1.0, "pp": 0.9, "antiga": 0.55}
BASE = "t230"  # a leitura que dá a ordem das linhas e das colunas
BOA = 0.985    # com esta proporção de palavras conhecidas, duas leituras bastam

# uma palavra lida: (bloco, parágrafo, linha, x, y, largura, altura, confiança 0-100, texto); medidas em décimos de ponto
B, P, L, X, Y, LA, AL, CONF, TXT = range(9)


# ---------------------------------------------------------------- vocabulário
def sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


_conhecidas = None


def conhecidas():
    global _conhecidas
    if _conhecidas is None:
        _conhecidas = frozenset(lzma.decompress(VOCABULARIO.read_bytes()).decode().split("\n"))
    return _conhecidas


def conhecida(palavra):
    p = sem_acento(palavra)
    return p in conhecidas() if len(p) > 1 else p in "aeo"


RX_LETRAS = re.compile(r"[^\W\d_]+")


def qualidade(texto):
    """(nº de palavras de 3+ letras, quantas delas existem nos diários digitais)."""
    p = [w for w in RX_LETRAS.findall(texto) if len(w) > 2]
    return len(p), sum(map(conhecida, p))


# ---------------------------------------------------------------- leitura das páginas
def tipo_pagina(page):
    """'escaneada' (foto do papel), 'com_imagem' (digital, com imagem grande dentro) ou 'digital'."""
    area = page.rect.get_area() or 1
    img = sum((fitz().Rect(i["bbox"]) & page.rect).get_area() for i in page.get_image_info()) / area
    invisivel = visivel = 0
    for t in page.get_texttrace():
        if t["type"] == 3:
            invisivel += len(t["chars"])
        else:
            visivel += len(t["chars"])
    if img >= 0.6 and visivel <= invisivel:
        return "escaneada"
    return "com_imagem" if img >= 0.25 else "digital"


def fitz():
    import pymupdf
    return pymupdf


def leitura_antiga(page):
    return [[w[5], 0, w[6], round(w[0] * 10), round(w[1] * 10), round((w[2] - w[0]) * 10), round((w[3] - w[1]) * 10),
             50, w[4]] for w in page.get_text("words")]


def leitura_tesseract(page, dpi, modelo):
    png = page.get_pixmap(dpi=dpi, colorspace=fitz().csGRAY).tobytes("png")
    pasta = ["--tessdata-dir", str(MODELO_PRECISO)] if modelo == "preciso" else []
    r = subprocess.run(["tesseract", "-", "-", *pasta, "-l", "por", "--psm", "1", "--dpi", str(dpi), "tsv"],
                       input=png, capture_output=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=True)
    k, fora = 720 / dpi, []
    for linha in r.stdout.decode("utf-8", "replace").split("\n")[1:]:
        c = linha.split("\t")
        if len(c) >= 12 and c[0] == "5" and c[11].strip():
            x, y, la, al = (round(int(v) * k) for v in c[6:10])
            fora.append([int(c[2]), int(c[3]), int(c[4]), x, y, la, al, round(float(c[10])), c[11].strip()])
    return fora


_pp = None


def leitura_pp(page, dpi=200):
    global _pp
    import numpy as np
    if _pp is None:
        import logging
        logging.disable(logging.INFO)
        from rapidocr import RapidOCR
        _pp = RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 1,
                               "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                               "Global.use_cls": False, "Global.text_score": 0.3})
    px = page.get_pixmap(dpi=dpi, colorspace=fitz().csRGB)
    img = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.width, 3)[:, :, ::-1].copy()
    k, fora = 720 / dpi, []
    for n, palavras in enumerate(_pp(img, return_word_box=True).word_results or ()):
        for texto, conf, caixa in palavras:
            xs, ys = [p[0] for p in caixa], [p[1] for p in caixa]
            if texto.strip():
                fora.append([n, 0, 0, round(min(xs) * k), round(min(ys) * k), round((max(xs) - min(xs)) * k),
                             round((max(ys) - min(ys)) * k), round(float(conf) * 100), texto.strip()])
    return fora


def ler_pagina(tarefa):
    """Todas as leituras de uma página. Página boa com duas leituras para por aí; as outras ganham mais duas."""
    pdf, n = tarefa
    t0 = time.time()
    with fitz().open(pdf) as doc:
        page = doc[n - 1]
        tipo = tipo_pagina(page)
        antiga = leitura_antiga(page)
        if tipo == "digital":
            total, boas = qualidade(" ".join(w[TXT] for w in antiga))
            if total < 60 or boas >= 0.85 * total:
                return None
            tipo = "digital_ruim"
        reg = {"a": Path(pdf).name, "p": n, "t": tipo, "m": [round(page.rect.width * 10), round(page.rect.height * 10)],
               "r": {"antiga": antiga}}
        try:
            for nome in ("t230", "b300"):
                reg["r"][nome] = leitura_tesseract(page, *TESSERACT[nome])
            if tipo == "escaneada":
                total, boas = qualidade(" ".join(w[TXT] for w in combinar(reg["r"])))
                if total < 60 or boas < BOA * total:
                    reg["r"]["t200"] = leitura_tesseract(page, *TESSERACT["t200"])
                    reg["r"]["pp"] = leitura_pp(page)
        except Exception as e:  # uma página com defeito não derruba o ano: fica com as leituras que deu para fazer
            reg["erro"] = f"{type(e).__name__}: {e}"[:300]
    reg["s"] = round(time.time() - t0, 1)
    return reg


def ler(ano, parte, pasta):
    """Lê todos os PDFs de PASTA/pdfs e grava PASTA/leituras-ANO-PARTE.jsonl.xz, uma página por linha."""
    from multiprocessing import Pool
    pasta, tarefas = Path(pasta), []
    pdfs = sorted((pasta / "pdfs").glob("DOE_*.pdf"))
    for pdf in pdfs:
        with fitz().open(pdf) as doc:
            tarefas += [(str(pdf), n) for n in range(1, len(doc) + 1)]
    print(f"{ano}, parte {parte}: {len(pdfs)} edições, {len(tarefas)} páginas", flush=True)
    t0, feitas, tipos = time.time(), 0, collections.Counter()
    saida = pasta / f"leituras-{ano}-{parte:02d}.jsonl.xz"
    with Pool(os.cpu_count()) as pool, lzma.open(saida, "wt", encoding="utf-8", preset=6) as f:
        for reg in pool.imap_unordered(ler_pagina, tarefas, chunksize=1):
            feitas += 1
            tipos[(reg or {"t": "digital"})["t"]] += 1
            if reg:
                if "erro" in reg:
                    print(f"::warning::{reg['a']} p. {reg['p']}: {reg['erro']}")
                f.write(json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + "\n")
            if feitas % 50 == 0:
                print(f"{feitas} de {len(tarefas)} páginas, {time.time() - t0:.0f} s", flush=True)
    print(f"Pronto: {dict(tipos)}, {time.time() - t0:.0f} s, {saida.stat().st_size / 1e6:.1f} MB")


# ---------------------------------------------------------------- combinação das leituras
def chave(t):
    return sem_acento(re.sub(r"[^\w$%]", "", t))


def nota(t):
    """0 a 1: parte das letras que está em palavras conhecidas. None = tem número (o vocabulário não opina)."""
    if re.search(r"\d", t):
        return None
    p = RX_LETRAS.findall(t)
    total = sum(map(len, p))
    return sum(len(w) for w in p if conhecida(w)) / total if total else None


def _mesmo_lugar(a, b):
    x = min(a[X] + a[LA], b[X] + b[LA]) - max(a[X], b[X])
    y = min(a[Y] + a[AL], b[Y] + b[AL]) - max(a[Y], b[Y])
    return x > 0.5 * min(a[LA], b[LA]) and y > 0.5 * min(a[AL], b[AL])


def _pares(base, outra):
    """Pares (i, j) de palavras das duas leituras que ocupam o mesmo lugar da página."""
    ordem = sorted(range(len(outra)), key=lambda j: outra[j][Y])
    ys = [outra[j][Y] for j in ordem]
    alto = max((o[AL] for o in outra), default=0)
    for i, b in enumerate(base):
        for k in range(bisect.bisect_left(ys, b[Y] - min(alto, 600)), bisect.bisect_right(ys, b[Y] + b[AL])):
            o = outra[ordem[k]]
            if o[AL] < 4 * b[AL] and b[AL] < 4 * o[AL] and _mesmo_lugar(b, o):
                yield i, ordem[k]


def combinar(leituras, margem=0.35, trocas=None):
    """Combina as leituras de uma página. Devolve as palavras na ordem da leitura principal."""
    base = leituras.get(BASE) or next((v for k, v in leituras.items() if k != "antiga" and v), None) or leituras["antiga"]
    outras = {k: v for k, v in leituras.items() if v is not base and v}
    pai = list(range(len(base)))

    def raiz(x):
        while pai[x] != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    ligadas = {}
    for nome, o in outras.items():
        dono = collections.defaultdict(list)
        for i, j in _pares(base, o):
            dono[j].append(i)
        for j, lst in dono.items():
            for i in lst[1:]:
                pai[raiz(i)] = raiz(lst[0])
        ligadas[nome] = dono
    grupos, formas = collections.defaultdict(list), collections.defaultdict(lambda: collections.defaultdict(list))
    for i in range(len(base)):
        grupos[raiz(i)].append(i)
    for nome, dono in ligadas.items():
        for j in sorted(dono):
            formas[raiz(dono[j][0])][nome].append(outras[nome][j])
    nova = {}
    for r, idx in grupos.items():
        if r not in formas or len(idx) > 12:
            continue
        texto_base = " ".join(base[i][TXT] for i in idx)
        cand = [(texto_base, sum(base[i][CONF] for i in idx) / len(idx), BASE)]
        cand += [(" ".join(p[TXT] for p in ps), sum(p[CONF] for p in ps) / len(ps), nome) for nome, ps in formas[r].items()]
        votos = collections.Counter()
        for t, c, nome in cand:
            votos[chave(t)] += PESO.get(nome, 1) * (0.3 + 0.7 * max(c, 0) / 100)
        total = sum(votos.values())
        pontos = lambda t, n: votos[chave(t)] / total + (n or 0)
        nb, kb = nota(texto_base), chave(texto_base)
        corte, melhor = pontos(texto_base, nb) + margem, None
        for t, c, nome in cand[1:]:
            k, n = chave(t), nota(t)
            if not k or k == kb or (n is None) != (nb is None) or not 0.6 * len(kb) - 1 <= len(k) <= 1.5 * len(kb) + 2:
                continue
            p = pontos(t, n)
            if p > corte:
                corte, melhor = p, k
        if melhor:
            forma = max((c * PESO.get(nome, 1), t) for t, c, nome in cand[1:] if chave(t) == melhor)[1]
            if trocas is not None:
                trocas.append((texto_base, forma, cand))
            nova[idx[0]] = forma
            nova.update(dict.fromkeys(idx[1:]))
    return [w[:TXT] + [nova.get(i, w[TXT])] for i, w in enumerate(base) if nova.get(i, w[TXT]) is not None]


def texto(palavras):
    """Uma linha do diário por linha de texto."""
    linhas, anterior = [], None
    for w in palavras:
        if w[:X] != anterior:
            linhas.append([])
            anterior = w[:X]
        linhas[-1].append(w[TXT])
    return "\n".join(" ".join(x) for x in linhas)


def _combinar_linha(linha):
    reg = json.loads(linha)
    palavras = combinar(reg["r"])
    t = texto(palavras)
    total, boas = qualidade(t)
    antes = qualidade(" ".join(w[TXT] for w in reg["r"]["antiga"]))
    return {"a": reg["a"], "p": reg["p"], "t": reg["t"], "n": len(reg["r"]), "antes": antes, "depois": (total, boas),
            "texto": t}


def combinar_ano(ano, pasta):
    """Junta as leituras de PASTA/leituras-ANO-*.jsonl.xz e grava PASTA/textos-ANO.jsonl.xz (uma página por linha)."""
    from multiprocessing import Pool
    pasta = Path(pasta)

    def linhas():
        for arq in sorted(pasta.glob(f"leituras-{ano}-*.jsonl.xz")):
            with lzma.open(arq, "rt", encoding="utf-8") as f:
                yield from f

    with Pool(os.cpu_count()) as pool:
        regs = sorted(pool.imap_unordered(_combinar_linha, linhas(), chunksize=8), key=lambda r: (r["a"], r["p"]))
    with lzma.open(pasta / f"textos-{ano}.jsonl.xz", "wt", encoding="utf-8", preset=9) as f:
        for r in regs:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    esc = [r for r in regs if r["t"] == "escaneada"]
    a, d = ([sum(r[k][i] for r in esc) for i in (0, 1)] for k in ("antes", "depois"))
    print(f"{ano}: {len(regs)} páginas relidas, {len(esc)} escaneadas; palavras que existem nos diários digitais: "
          f"antes {a[1]} de {a[0]}, depois {d[1]} de {d[0]}")


if __name__ == "__main__":
    etapa, *args = sys.argv[1:] or [""]
    if etapa == "ler":
        ler(int(args[0]), int(args[1]), args[2])
    elif etapa == "combinar":
        combinar_ano(int(args[0]), args[1])
    else:
        sys.exit(__doc__)
