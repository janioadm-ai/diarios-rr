"""Relê as páginas escaneadas dos diários antigos (1998 a 2007).

De 1998 a 2005, quase toda página do PDF é a foto do papel com um texto invisível por cima, feito pelo programa do
escâner da Imprensa Oficial e cheio de erros ("PORLARIA", "LEI N* 289", nomes trocados). A busca do site usava esse texto.

Aqui cada página escaneada é lida de novo por programas diferentes (as "leituras"), e as leituras são combinadas palavra
por palavra, pela posição na página: fica a forma com mais apoio, que soma os votos das leituras (com a confiança de cada
uma) e pontos para palavra que existe nos diários digitais (config/vocabulario.txt.xz). O texto antigo também vota. Nada é
inventado: toda palavra do resultado foi lida na imagem por pelo menos um dos programas. A única correção é a do "rn" que
todos leram como "m": "Femandes" não existe, "Fernandes" existe. Nos números de CPF e CNPJ, vale a leitura em que o dígito
verificador confere. Página que já nasceu digital (quase todas de 2006 e 2007) fica como está: o texto dela é o original, e
reler a imagem só pioraria.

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
import statistics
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
BOA = 0.985  # com esta proporção de palavras conhecidas, duas leituras bastam

# uma palavra lida: (bloco, parágrafo, linha, x, y, largura, altura, confiança 0-100, texto); medidas em décimos de ponto
B, P, L, X, Y, LA, AL, CONF, TXT = range(9)


# ---------------------------------------------------------------- vocabulário
def sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


_vocabulario = None


def _ler_vocabulario():
    """Linhas do arquivo: "secretaria" (palavra que existe nos diários digitais), "dasilva=da silva" (duas palavras coladas) ou
    "familias>famílias" (palavra que nos diários digitais leva acento em 97% das vezes ou mais; MAIÚSCULAS à parte)."""
    global _vocabulario
    if _vocabulario is None:
        linhas = lzma.decompress(VOCABULARIO.read_bytes()).decode().split("\n")
        _vocabulario = (frozenset(w for w in linhas if "=" not in w and ">" not in w),
                        {w: par.index(" ") for w, _, par in (x.partition("=") for x in linhas if "=" in x)},
                        {w: certa for w, _, certa in (x.partition(">") for x in linhas if ">" in x)})
    return _vocabulario


def conhecidas():
    return _ler_vocabulario()[0]


def descolar(palavra):
    """"DASILVA" -> "DA SILVA": só pares que, nos diários digitais, aparecem separados pelo menos 100 vezes mais."""
    m = re.fullmatch(r"(\W*)([^\W\d_]{6,})(\W*)", palavra)
    onde = m and _ler_vocabulario()[1].get(sem_acento(m[2]))
    return f"{m[1]}{m[2][:onde]} {m[2][onde:]}{m[3]}" if onde else palavra


def acentuar(texto):
    """"familias" e "famílìas" -> "famílias": só palavra que, sem acento, praticamente não existe. Nome de pessoa ("Antonio",
    "Antônio") e palavra que muda de sentido ("secretaria", "secretária") ficam como foram lidos."""
    mapa = _ler_vocabulario()[2]

    def troca(m):
        w = m[0]
        nua = "".join(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) != "Mn")
        certa = mapa.get(nua) or mapa.get(nua.lower())
        if not certa or w.isupper() and nua not in mapa:
            return w
        return certa[0].upper() + certa[1:] if w[0].isupper() and not certa.isupper() else certa

    return re.sub(r"(?<![\w@/.-])[^\W\d_]{3,}(?![\w@/]|[.-]\w)", troca, texto)  # endereço de site e de e-mail fica como está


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


def _desenhar(page, dpi, cor, recorte=None, giro=0):
    """Imagem da página (ou de um recorte dela) e a posição do canto. Recorte girado tem posição própria, a partir de zero."""
    matriz = fitz().Matrix(dpi / 72, dpi / 72).prerotate(giro)
    px = page.get_pixmap(matrix=matriz, colorspace=cor, clip=recorte)
    return px, *((round(recorte.x0 * 10), round(recorte.y0 * 10)) if recorte and not giro else (0, 0))


def leitura_tesseract(page, dpi, modelo, recorte=None, giro=0):
    px, x0, y0 = _desenhar(page, dpi, fitz().csGRAY, recorte, giro)
    png = px.tobytes("png")
    pasta = ["--tessdata-dir", str(MODELO_PRECISO)] if modelo == "preciso" else []
    r = subprocess.run(["tesseract", "-", "-", *pasta, "-l", "por", "--psm", "1", "--dpi", str(dpi), "tsv"],
                       input=png, capture_output=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=True)
    k, fora = 720 / dpi, []
    for linha in r.stdout.decode("utf-8", "replace").split("\n")[1:]:
        c = linha.split("\t")
        if len(c) >= 12 and c[0] == "5" and c[11].strip():
            x, y, la, al = (round(int(v) * k) for v in c[6:10])
            fora.append([int(c[2]), int(c[3]), int(c[4]), x0 + x, y0 + y, la, al, round(float(c[10])), c[11].strip()])
    return fora


_pp = {}


def leitura_pp(page, dpi=200, recorte=None, giro=0, reforco=False):
    """PP-OCRv6 (RapidOCR). Sem os dois limites de fábrica, que cortam página densa: mil linhas por página e 2000 pontos de lado.
    reforco: usa o reconhecedor maior, dez vezes mais lento, que erra bem menos em imagem ruim."""
    import numpy as np
    if reforco not in _pp:
        import logging
        logging.disable(logging.INFO)
        from rapidocr import ModelType, RapidOCR
        _pp[reforco] = RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 1,
                               "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                               "Global.use_cls": False, "Global.text_score": 0.3,
                               "Global.max_side_len": 7000, "Det.max_candidates": 8000,
                               "Rec.model_type": ModelType.MEDIUM if reforco else ModelType.SMALL})
    px, x0, y0 = _desenhar(page, dpi, fitz().csRGB, recorte, giro)
    img = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.width, 3)[:, :, ::-1].copy()
    k, fora = 720 / dpi, []
    for n, palavras in enumerate(_pp[reforco](img, return_word_box=True).word_results or ()):
        for texto, conf, caixa in (p for p in palavras if isinstance(p, (list, tuple)) and len(p) == 3):  # sem letra, vem vazio
            xs, ys = [p[0] for p in caixa], [p[1] for p in caixa]
            if texto.strip():
                fora.append([n, 0, 0, x0 + round(min(xs) * k), y0 + round(min(ys) * k), round((max(xs) - min(xs)) * k),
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
PARTIDA = {"t230": 1.0, "b300": 0.985, "t200": 0.985, "pp": 0.96}              # preferência para ser a leitura de partida
VOTO = {"t230": 1.0, "b300": 1.0, "t200": 1.0, "pp": 0.9, "antiga": 0.55}      # peso na escolha da palavra
GRAFIA = {"t230": 1.0, "b300": 1.05, "t200": 0.95, "pp": 0.55, "antiga": 0.5}  # peso na escolha de acento e pontuação
# imagem colada em diário digital (scripts/paginas_imagem.py): o PP-OCR lê em várias resoluções e manda; o Tesseract ("z...")
# erra muito em tabela e imagem de pouca nitidez, mas acentua melhor
PARTIDA.update({"m200": 1.05, "pp200": 1.0, "pp150": 0.9, "pp300": 0.9, "pp250": 0.9, "pp100": 0.9, "pp400": 0.9})
VOTO.update({"m200": 1.0, "pp200": 1.0, "pp150": 1.0, "pp300": 1.0, "pp250": 1.0, "pp100": 1.0, "pp400": 1.0, "z230": 0.5, "z300": 0.5})
GRAFIA.update({"m200": 0.6, "pp200": 0.6, "pp150": 0.6, "pp300": 0.6, "pp250": 0.6, "pp100": 0.6, "pp400": 0.6, "z230": 1.0, "z300": 1.05})
MARGEM = 0.35  # vantagem mínima para trocar a palavra da leitura de partida


def chave(t):
    return sem_acento(re.sub(r"[^\w$%]", "", t))


# letras que o papel gasto confunde: "rn" parece "m", "cl" parece "d", "ri" parece "n"
CONFUSOES = [("rn", "m"), ("cl", "d"), ("ri", "n"), ("ii", "u"), ("vv", "w"), ("li", "h")]


def _desenho(k):
    """A palavra como ela se parece no papel: "fernandes" e "femandes" dão o mesmo desenho."""
    for letras, parece in CONFUSOES:
        k = k.replace(letras, parece)
    return k


def _rn(palavra):
    """"Femandes" e "Govemo" não existem: no papel está "rn". Só troca quando a forma lida não existe e a outra existe."""
    if len(palavra) < 5 or "m" not in palavra or re.search(r"\d", palavra):
        return palavra
    for m in RX_LETRAS.finditer(palavra):
        w = m.group(0)
        if len(w) >= 5 and not conhecida(w):
            for i, letra in enumerate(w):
                if letra == "m" and conhecida(w[:i] + "rn" + w[i + 1:]):
                    return palavra[:m.start()] + w[:i] + "rn" + w[i + 1:] + palavra[m.end():]
    return palavra


def nota(t):
    """0 a 1: parte das letras que está em palavras conhecidas. None = tem número (o vocabulário não opina)."""
    if re.search(r"\d", t):
        return None
    p = RX_LETRAS.findall(t)
    total = sum(map(len, p))
    return sum(len(w) for w in p if conhecida(w)) / total if total else None


def _centro(w):
    return w[X] + w[LA] / 2, w[Y] + w[AL] / 2


def _encosta(a, b, px, py):
    """As duas palavras ocupam o mesmo lugar: cobrem px da largura e py da altura da menor."""
    x = min(a[X] + a[LA], b[X] + b[LA]) - max(a[X], b[X])
    y = min(a[Y] + a[AL], b[Y] + b[AL]) - max(a[Y], b[Y])
    return x > px * min(a[LA], b[LA]) and y > py * min(a[AL], b[AL])


class Grade:
    """Procura rápida das palavras perto de um lugar da página."""
    LADO = 300

    def __init__(self, palavras):
        self.casas = collections.defaultdict(list)
        for w in palavras:
            self.inclui(w)

    def _casas(self, x, y, la, al):
        for a in range(x // self.LADO, (x + la) // self.LADO + 1):
            for b in range(y // self.LADO, (y + al) // self.LADO + 1):
                yield a, b

    def inclui(self, w):
        for c in self._casas(w[X], w[Y], w[LA], w[AL]):
            self.casas[c].append(w)

    def perto(self, w, dx=0, dy=0):
        vistas = set()
        for c in self._casas(w[X] - dx, w[Y] - dy, w[LA] + 2 * dx, w[AL] + 2 * dy):
            for o in self.casas.get(c, ()):
                if id(o) not in vistas:
                    vistas.add(id(o))
                    yield o


def _pares(base, outra):
    """Pares (i, j) de palavras das duas leituras que ocupam o mesmo lugar da página."""
    ordem = sorted(range(len(outra)), key=lambda j: outra[j][Y])
    ys = [outra[j][Y] for j in ordem]
    alto = max((o[AL] for o in outra), default=0)
    for i, b in enumerate(base):
        for k in range(bisect.bisect_left(ys, b[Y] - min(alto, 600)), bisect.bisect_right(ys, b[Y] + b[AL])):
            o = outra[ordem[k]]
            if o[AL] < 4 * b[AL] and b[AL] < 4 * o[AL] and _encosta(b, o, 0.5, 0.5):
                yield i, ordem[k]


def _peso(tabela, nome, palavras):
    conf = sum(w[CONF] for w in palavras) / len(palavras)
    return tabela.get(nome, 0.5) * (0.3 + 0.7 * max(conf, 0) / 100)


def _votar(cand, trocas=None):
    """cand: [(palavras, leitura)], a primeira é a leitura de partida. Devolve as palavras da forma com mais apoio."""
    textos = [" ".join(w[TXT] for w in ps) for ps, _ in cand]
    chaves = [chave(t) for t in textos]
    partida, nota0 = chaves[0], nota(textos[0])
    votos = collections.Counter()
    for (ps, nome), k in zip(cand, chaves):
        votos[k] += _peso(VOTO, nome, ps)
    total = sum(votos.values())
    apoio0 = votos[partida] / total + (nota0 or 0)
    melhor, corte = partida, apoio0 + MARGEM
    for t, k in zip(textos[1:], chaves[1:]):
        n = nota(t)
        if not k or k == partida:
            continue
        if (n is None) != (nota0 is None):  # número e palavra só disputam quando quase todos os leitores concordam
            if chaves.count(k) >= 3 and votos[k] > 2 * votos[partida]:
                melhor = k
                break
            continue
        if not 0.6 * len(partida) - 1 <= len(k) <= 1.5 * len(partida) + 2:
            continue
        pontos = votos[k] / total + (n or 0)
        if pontos > corte or (n == 1 and nota0 != 1 and melhor == partida and pontos > apoio0 and _desenho(k) == _desenho(partida)):
            melhor, corte = k, pontos
    # entre as leituras que deram a palavra vencedora, a grafia (acento, pontuação, espaço) também vai a voto
    grafias, dono = collections.Counter(), {}
    for (ps, nome), t, k in zip(cand, textos, chaves):
        if k == melhor:
            grafias[t] += _peso(GRAFIA, nome, ps)
            dono.setdefault(t, ps)
    escolhida = max(grafias, key=grafias.get)
    if melhor == partida and grafias[escolhida] <= grafias[textos[0]] + 0.15:
        escolhida = textos[0]
    if trocas is not None and escolhida != textos[0]:
        trocas.append((textos[0], escolhida, [(t, nome) for t, (_, nome) in zip(textos, cand)]))
    return dono[escolhida]


def _aparar(palavras):
    """O leitor às vezes dá à primeira palavra a largura da linha toda ("OTTOMAR" por cima de "DE SOUSA PINTO"): a caixa
    dela passa a terminar onde começa a palavra seguinte, e na mesma altura."""
    for a, b in zip(palavras, palavras[1:]):
        if a[:X] == b[:X] and a[X] < b[X] < a[X] + a[LA]:
            a = [*a[:X + 1], b[Y], max(b[X] - a[X] - b[AL] // 4, (b[X] - a[X]) // 2), b[AL], *a[CONF:]]
        yield a
    yield from palavras[-1:]


def combinar(leituras, trocas=None):
    """Combina as leituras de uma página, trecho a trecho, pela posição. Devolve as palavras escolhidas, com a posição."""
    leituras = {k: list(_aparar(v)) for k, v in leituras.items()}
    conhecidas_em = {k: qualidade(" ".join(w[TXT] for w in v))[1] * PARTIDA[k] for k, v in leituras.items() if k in PARTIDA and v}
    partida = max(conhecidas_em, key=conhecidas_em.get) if conhecidas_em else "antiga"
    base, outras = leituras[partida], {k: v for k, v in leituras.items() if k != partida and v}
    # trecho = palavras da leitura de partida e das outras que se cobrem ("TRAB ALHO" x "TRABALHO")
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
        for lista in dono.values():
            for i in lista[1:]:
                pai[raiz(i)] = raiz(lista[0])
        ligadas[nome] = dono
    trechos = collections.defaultdict(list)
    formas = collections.defaultdict(lambda: collections.defaultdict(list))
    for i, w in enumerate(base):
        trechos[raiz(i)].append(w)
    for nome, dono in ligadas.items():
        for j in sorted(dono):
            formas[raiz(dono[j][0])][nome].append(outras[nome][j])
    res = []
    for r, palavras in trechos.items():
        if r in formas and len(palavras) <= 12:
            palavras = _votar([(palavras, partida)] + [(ps, nome) for nome, ps in formas[r].items()], trocas)
        res += palavras
    grades = {k: Grade(v) for k, v in leituras.items() if v}
    if len(outras) >= 2:
        res = [w for w in res if not _ruido(w, grades)]
    res = [w[:TXT] + [descolar(_rn(w[TXT]))] for w in _acrescentar(res, leituras, grades, partida)]
    return _documentos(res, leituras)


# ---------------------------------------------------------------- CPF e CNPJ
def _resto11(digitos, pesos):
    r = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
    return 0 if r < 2 else 11 - r


def cpf_valido(d):
    return len(d) == 11 and len(set(d)) > 1 and all(int(d[n]) == _resto11(d, range(n + 1, 1, -1)) for n in (9, 10))


def cnpj_valido(d):
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return len(d) == 14 and len(set(d)) > 1 and int(d[12]) == _resto11(d, pesos[1:]) and int(d[13]) == _resto11(d, pesos)


_D, _SEP = r"[\dOoQIl|SBZ]", r"([ .,:/\\|–—-]{0,3}?)"
RX_DOCUMENTOS = [
    (re.compile(rf"(?<!\d)({_D}{{3}}){_SEP}({_D}{{3}}){_SEP}({_D}{{3}}){_SEP}({_D}{{2}})(?![\dA-Za-z])"), cpf_valido, 2, 9,
     lambda d: f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"),
    (re.compile(rf"(?<!\d)({_D}{{2}}){_SEP}({_D}{{3}}){_SEP}({_D}{{3}}){_SEP}({_D}{{4}}){_SEP}({_D}{{2}})(?![\dA-Za-z])"), cnpj_valido, 3, 12,
     lambda d: f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"),
]
LETRA_POR_DIGITO = str.maketrans("OoQIl|SBZ", "000111582")


def _documentos_lidos(palavras):
    """CPF e CNPJ com dígito verificador certo nas linhas de uma leitura: [(forma oficial, x0, y0, x1, y1)]."""
    linhas, fora = collections.defaultdict(list), []
    for w in palavras:
        linhas[tuple(w[:X])].append(w)
    for ln in linhas.values():
        ln.sort(key=lambda w: w[X])
        t, inicios = "", []
        for w in ln:
            inicios.append(len(t))
            t += w[TXT] + " "
        for rx, valido, sinais, digitos, forma in RX_DOCUMENTOS:
            for m in rx.finditer(t):
                g = m.groups()
                d = "".join(g[::2])
                # pontuação de documento ou a palavra antes do número: um total qualquer de 11 algarismos não serve
                pista = re.search(r"(?i)CPF|CIC|CNPJ|CGC|C\.?G\.?C|C\.?P\.?F", t[max(0, m.start() - 25):m.start()])
                if (sum(c.isdigit() for c in d) < digitos or not valido(d.translate(LETRA_POR_DIGITO))
                        or sum(bool(s.strip()) for s in g[1::2]) < sinais and not pista):
                    continue
                usadas = ln[bisect.bisect_right(inicios, m.start()) - 1:bisect.bisect_right(inicios, m.end() - 1)]
                fora.append((forma(d.translate(LETRA_POR_DIGITO)), min(w[X] for w in usadas), min(w[Y] for w in usadas),
                             max(w[X] + w[LA] for w in usadas), max(w[Y] + w[AL] for w in usadas)))
    return fora


def _documentos(res, leituras):
    """CPF e CNPJ têm dígito verificador: se alguma leitura traz ali um número válido e o resultado não, vale o dela."""
    lugares = []  # [(caixa, votos por documento)]
    for palavras in leituras.values():
        for doc, x0, y0, x1, y1 in _documentos_lidos(palavras):
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            for (a0, b0, a1, b1), votos in lugares:
                if a0 < cx < a1 and b0 < cy < b1:
                    votos[doc] += 1
                    break
            else:
                lugares.append(((x0, y0, x1, y1), collections.Counter({doc: 1})))
    if not lugares:
        return res
    ordem, tirar, por, novas = {id(w): n for n, w in enumerate(res)}, set(), {}, []
    grade = Grade(res)
    for (x0, y0, x1, y1), votos in lugares:
        caixa = [0, 0, 0, x0, y0, x1 - x0, y1 - y0, 95, ""]
        doc, n = votos.most_common(1)[0]
        dentro = []
        for w in grade.perto(caixa, x1 - x0, y1 - y0):
            lado = (min(x1, w[X] + w[LA]) - max(x0, w[X])) / max(1, w[LA])
            alto = (min(y1, w[Y] + w[AL]) - max(y0, w[Y])) / max(1, min(w[AL], y1 - y0))
            letras = re.sub(r"[\W\d_]", "", w[TXT])
            if lado > 0.5 and alto > 0.5 and id(w) not in tirar and (
                    any(c.isdigit() for c in w[TXT]) or len(letras) < 3 or n > 1 or nota(w[TXT]) != 1):  # número lido como "aIzaao"
                dentro.append(w)
        dentro.sort(key=lambda w: w[X])
        ja = [d[0] for d in _documentos_lidos([[0, 0, 0, *w[X:]] for w in dentro])]
        atual = " ".join(w[TXT] for w in dentro)
        ja_esta = re.compile(re.escape(doc) + r"(?!\d)")
        if (ja_esta.search(atual) or any(d != doc and votos[d] >= n for d in ja) or sum(c.isdigit() for c in atual) > 1.6 * len(doc)
                or any(ja_esta.search(w[TXT]) for w in grade.perto(caixa, 300, y1 - y0))):
            continue
        antes = re.match(r"^\D*[A-Za-zÀ-ú]{2}\D*(?=\d)|", dentro[0][TXT])[0] if dentro else ""  # "CPF:446..."
        depois = re.search(r"[\W_]*$", dentro[-1][TXT])[0].strip("-–—./") if dentro else ""
        nova = [*(dentro[0][:X] if dentro else (0, 0, 0)), *caixa[X:CONF], 95, f"{antes}{doc}{depois}"]
        tirar.update(id(w) for w in dentro)
        if dentro:
            por[min(ordem[id(w)] for w in dentro)] = nova
        else:
            novas.append(nova)
    saida = []
    for n, w in enumerate(res):
        if n in por:
            saida.append(por.pop(n))
        if id(w) not in tirar:
            saida.append(w)
    return saida + novas


def _ruido(w, grades):
    """Rabisco de assinatura, carimbo ou sujeira do papel que um leitor tomou por letra e os outros não."""
    apoio = sum(any(_encosta(w, o, 0.25, 0.35) for o in g.perto(w)) for g in grades.values()) - 1
    k = chave(w[TXT])
    if not k:
        return w[CONF] < 70 or apoio < 2
    if apoio <= 0:
        return not (len(k) > 2 and nota(w[TXT]) == 1 and w[CONF] >= 60)
    return apoio == 1 and len(k) <= 2 and w[CONF] < 60


def _acrescentar(res, leituras, grades, partida):
    """Palavras que a leitura de partida não viu e outra viu: entram se outra leitura confirma ou se são palavra certa."""
    grade = Grade(res)
    for nome in ("b300", "t230", "t200", "pp", "m200", "pp200", "pp300", "pp150", "pp250", "pp400", "pp100", "z300", "z230", "antiga"):
        if nome == partida or nome not in leituras:
            continue
        linhas = collections.defaultdict(list)
        for w in leituras[nome]:
            k = chave(w[TXT])
            if not k or any(_encosta(w, o, 0.25, 0.35) for o in grade.perto(w)):
                continue
            dx, dy = (900, 220) if len(k) > 3 else (200, 60)  # a mesma palavra logo ao lado: é repetição, não falta
            x, y = _centro(w)
            if any(chave(o[TXT]) == k and abs(_centro(o)[0] - x) < dx and abs(_centro(o)[1] - y) < dy
                   for o in grade.perto(w, dx, dy)):
                continue
            linhas[tuple(w[:X])].append(w)
        for palavras in linhas.values():
            for w in palavras:
                k, n = chave(w[TXT]), nota(w[TXT])
                votos = sum(any(chave(o[TXT]) == k and _encosta(w, o, 0.5, 0.5) for o in g.perto(w))
                            for outra, g in grades.items() if outra != nome)
                certa = n == 1 and len(k) > 2
                if (votos and (certa or n is None or votos > 1 or len(k) > 3 or w[TXT] in ("Nº", "nº", "N°", "n°"))
                        or certa and len(k) > 3 and w[CONF] >= 75 and nome != "antiga"
                        or votos and n == 1 and len(palavras) >= 3):
                    res.append(w)
                    grade.inclui(w)
    return res


# ---------------------------------------------------------------- linhas e colunas
def _inclinacao(palavras, h):
    """Inclinação geral da página: mediana entre palavras vizinhas da mesma linha."""
    grade, v = Grade(palavras), []
    for w in palavras:
        x, y = _centro(w)
        perto = [(o[X] - w[X] - w[LA], *_centro(o)) for o in grade.perto(w, 900) if o is not w]
        perto = [(d, (oy - y) / (ox - x)) for d, ox, oy in perto if -5 < d < 1.2 * h and abs(oy - y) < 0.5 * h and ox > x]
        if perto:
            v.append(min(perto)[1])
    return max(-0.05, min(0.05, statistics.median(v))) if len(v) > 30 else 0.0


PESO_DESVIO = 0.6


def _encadear(palavras, h, inclinacao):
    """Linhas: cada palavra se liga à vizinha da esquerda na mesma altura. Aguenta página torta."""
    linhas, faixas = [], collections.defaultdict(set)  # faixas: altura na página -> linhas cuja última palavra está ali
    faixa = lambda w: int(_centro(w)[1]) // 200
    for w in sorted(palavras, key=lambda w: w[X]):
        x, melhor = _centro(w)[0], None
        b = (w[Y], w[Y] + w[AL])
        perto = set().union(*(faixas.get(faixa(w) + k, ()) for k in (-2, -1, 0, 1, 2)))
        for n in sorted(perto):
            linha = linhas[n]
            u = linha[-1]
            if x <= u[X] + 0.8 * u[LA]:
                continue
            inc = inclinacao
            if len(linha) > 2:
                p, q = _centro(linha[max(0, len(linha) - 6)]), _centro(u)
                if q[0] - p[0] >= 300:
                    inc = max(-0.06, min(0.06, (q[1] - p[1]) / (q[0] - p[0])))
            cobre, desvio = 0, h
            for u in linha[-3:]:
                d = u[Y] + inc * (x - _centro(u)[0])
                desvio = min(desvio, abs(d + u[AL] / 2 - _centro(w)[1]))
                a, menor = (d, d + u[AL]), min(u[AL], w[AL])
                if menor < 0.45 * h:  # traço, ponto, apóstrofo: basta o meio dele cair na faixa da outra palavra
                    pq, gr = (a, b) if u[AL] < w[AL] else (b, a)
                    if gr[0] - 0.15 * h <= (pq[0] + pq[1]) / 2 <= gr[1] + 0.15 * h:
                        cobre = max(cobre, 0.9)
                else:
                    cobre = max(cobre, (min(a[1], b[1]) - max(a[0], b[0])) / menor)
            if cobre >= 0.5:
                custo = (1 - min(cobre, 1)) * 0.5 * h + desvio * PESO_DESVIO + max(w[X] - linha[-1][X] - linha[-1][LA], 0) * 0.03
                if melhor is None or custo < melhor[0]:
                    melhor = custo, n
        if melhor:
            n = melhor[1]
            faixas[faixa(linhas[n][-1])].discard(n)
            linhas[n].append(w)
        else:
            n = len(linhas)
            linhas.append([w])
        faixas[faixa(w)].add(n)
    return _encaixar(linhas, h, inclinacao)


def _encaixar(linhas, h, inclinacao):
    """Pedaço de linha que ficou sozinho ("em", "- P/98") volta para o vão da linha de onde saiu."""
    cheias, todas = [ln for ln in linhas if len(ln) > 3], []
    por_altura = collections.defaultdict(list)
    for n, ln in enumerate(cheias):
        for k in {int(_centro(w)[1]) // 200 for w in ln}:
            por_altura[k].append(n)
    for ln in linhas:
        if len(ln) > 3 or sum(len(chave(w[TXT])) for w in ln) > 8:
            todas.append(ln)
            continue
        ini, fim = ln[0][X], max(w[X] + w[LA] for w in ln)
        x, y = _centro(ln[len(ln) // 2])
        for n in dict.fromkeys(n for k in (-1, 0, 1) for n in por_altura.get(int(y) // 200 + k, ())):
            outra = cheias[n]
            if not outra[0][X] <= ini <= outra[-1][X] + outra[-1][LA] + 2 * h:
                continue
            u = min(outra, key=lambda o: abs(_centro(o)[0] - x))
            d = u[Y] + inclinacao * (x - _centro(u)[0])
            w = max(ln, key=lambda o: o[AL])
            cobre = (min(d + u[AL], w[Y] + w[AL]) - max(d, w[Y])) / max(1, min(u[AL], w[AL]))
            ocupa = sum(max(0, min(fim, o[X] + o[LA]) - max(ini, o[X])) for o in outra)
            curta = len(ln) == 1 and len(chave(ln[0][TXT])) <= 3
            if cobre > (0.5 if curta else 0.35) and (curta or ocupa < 0.3 * (fim - ini)):
                outra += ln
                outra.sort(key=lambda o: o[X])
                break
        else:
            todas.append(ln)
    return todas


def _calha(palavras, larg, alt, inclinacao=0.0):
    """Espaço vertical entre as duas colunas: (posição no meio da página, inclinação), ou None se a página não tem colunas."""
    corpo = [w for w in palavras if w[Y] > 0.09 * alt and len(chave(w[TXT])) > 1]
    if len(corpo) < 40:
        return None
    melhor = None
    for s in (k * 0.005 for k in range(-8, 9)):
        ini = sorted(w[X] - s * (_centro(w)[1] - alt / 2) for w in corpo)
        fim = sorted(w[X] + w[LA] - s * (_centro(w)[1] - alt / 2) for w in corpo)
        for x in range(int(larg * 0.38), int(larg * 0.64), 15):
            antes, acabou = bisect.bisect_left(ini, x - 3), bisect.bisect_right(fim, x + 3)
            cruza = max(0, antes - acabou)  # palavras por cima dessa linha vertical
            folga = 0
            if not cruza:
                folga = (ini[antes] if antes < len(ini) else larg) - (fim[acabou - 1] if acabou else 0)
            # página torta entorta as linhas e as colunas do mesmo tanto: espaço "inclinado" em página reta é o de uma tabela
            nota_ = (cruza + min(1.5, 150 * max(0, abs(s + inclinacao) - 0.005)), -folga, abs(s), abs(x - larg / 2), x, s, cruza)
            if melhor is None or nota_[:4] < melhor[:4]:
                melhor = nota_
    x, s, cruza = melhor[4:]
    esq = sum(_centro(w)[0] - s * (_centro(w)[1] - alt / 2) < x for w in corpo)
    if min(esq, len(corpo) - esq) < 0.12 * len(corpo) or cruza > max(6, 0.035 * len(corpo)):
        return None
    return x, s


def _moda(valores, passo):
    c = collections.Counter(round(v / passo) for v in valores)
    return max(c, key=lambda k: c[k] + 0.6 * (c[k - 1] + c[k + 1])) * passo if c else None


def _centralizado(linha, n, meio, larguras):
    """Título centralizado por cima das duas colunas, com as palavras espaçadas ("OTTOMAR DE   SOUSA PINTO", no expediente):
    o grupo em volta do espaço entre as colunas é simétrico, longe das margens e isolado do resto da linha."""
    vao = lambda i: (linha[i + 1][X] - linha[i][X] - linha[i][LA]) / max(1, min(linha[i][AL], linha[i + 1][AL]))
    ini, fim = n, n + 1
    if vao(n) >= 1.6:
        return None
    while ini and vao(ini - 1) < 1.6:
        ini -= 1
    while fim < len(linha) - 1 and vao(fim) < 1.6:
        fim += 1
    grupo = linha[ini:fim + 1]
    esq, dir_ = meio - grupo[0][X], grupo[-1][X] + grupo[-1][LA] - meio
    if (abs(esq - dir_) < 0.2 * (esq + dir_) and esq < 0.85 * larguras[0] and dir_ < 0.85 * larguras[1]
            and (not ini or vao(ini - 1) > 3) and (fim == len(linha) - 1 or vao(fim) > 3)
            and sum(len(chave(w[TXT])) for w in grupo) >= 10):
        return grupo
    return None


def _tres_colunas(palavras, larg, alt, h, inc):
    """Trecho em três colunas no meio de uma página de duas (editais da Justiça do Trabalho, de 2001 a 2003). Devolve
    (o que vem acima, [coluna 1, coluna 2, coluna 3], o que vem abaixo), ou None se a página não tem esse trecho."""
    passo = 1.5 * h
    lugar = lambda w: (w[X] + inc * (_centro(w)[1] - alt / 2), _centro(w)[1] - inc * (_centro(w)[0] - larg / 2))  # página desentortada
    corpo = [(*lugar(w), w[LA]) for w in palavras if w[Y] > 0.09 * alt and len(chave(w[TXT])) > 1]
    faixas = int(alt / passo) + 2
    cobre = lambda x: collections.Counter(int(y / passo) for x0, y, la in corpo if x0 + 3 < x < x0 + la - 3)
    passam = {x: cobre(x) for x in [*range(int(0.28 * larg), int(0.40 * larg), 40), *range(int(0.60 * larg), int(0.72 * larg), 40)]}
    centro = [cobre(k * larg / 100) for k in (46, 48, 50, 52, 54)]  # em duas colunas, uma dessas linhas passa livre
    cheia = [all(c[f] for c in centro[1:4]) or sum(bool(c[f]) for c in centro) >= 4 for f in range(faixas)]
    melhor = (11, None)
    for a in passam:
        for b in passam:
            if not a < 0.5 * larg < b:
                continue
            soma, ini = 0, 0
            for f in range(faixas):
                n = passam[a][f] + passam[b][f]
                soma += -min(4, 2 * n) if n else cheia[f]  # assinatura e carimbo passam por cima dos espaços: não encerram o trecho
                if soma <= 0:
                    soma, ini = 0, f + 1
                elif soma > melhor[0]:
                    melhor = soma, (a, b, ini * passo, (f + 1) * passo)
    if not melhor[1]:
        return None
    a, b, y0, y1 = melhor[1]
    acima, colunas, abaixo = [], ([], [], []), []
    for w in palavras:
        x, y = lugar(w)
        x += w[LA] / 2
        (acima if y < y0 else abaixo if y >= y1 else colunas[(x > a) + (x > b)]).append(w)
    for col in colunas:  # tabela também tem espaços verticais: aqui só vale texto corrido
        linhas = [ln for ln in _encadear(col, h, inc) if len(ln) > 3 and len(re.sub(r"[\W\d_]", "", "".join(w[TXT] for w in ln))) >= 16]
        if sum(map(len, linhas)) < 0.6 * len(col) or len(col) < 40:
            return None
    return acima, colunas, abaixo


RX_TOPO_PAGINA = re.compile(r"DI[ÁA]RIO|OFICIAL|BOA\s?VISTA\s?,|P[ÁA]G", re.I)


def montar(palavras, larg, alt, inc=None, colunas=True):
    """Linhas na ordem de leitura: coluna da esquerda inteira, depois a da direita, faixa por faixa (as faixas são
    separadas pelas linhas que atravessam a página, como títulos). colunas=False: lê de fora a fora (tabela)."""
    letras = [w[AL] for w in palavras if len(chave(w[TXT])) > 1]
    if not letras:
        return [[w] for w in palavras]
    h = statistics.median(letras)
    palavras = [w for w in palavras if w[AL] < 3.2 * h or len(chave(w[TXT])) > 2]  # risco de assinatura lido como letra
    inc = _inclinacao(palavras, h) if inc is None else inc
    topo = lambda linha: statistics.mean(_centro(w)[1] - inc * _centro(w)[0] for w in linha)
    em_ordem = lambda ps: sorted(_encadear(ps, h, inc), key=topo)
    if colunas and (tres := _tres_colunas(palavras, larg, alt, h, inc)):
        acima, colunas, abaixo = tres
        return [*montar(acima, larg, alt, inc), *(sorted(ln, key=lambda w: w[X]) for col in colunas for ln in em_ordem(col)),
                *montar(abaixo, larg, alt, inc)]
    calha = _calha(palavras, larg, alt, inc) if colunas else None
    if not calha:
        return [sorted(linha, key=lambda w: w[X]) for linha in em_ordem(palavras)]
    meio = lambda w: calha[0] + calha[1] * (_centro(w)[1] - alt / 2)
    esquerda = lambda w: _centro(w)[0] < meio(w)
    corpo = [w for w in palavras if w[Y] > 0.09 * alt]
    linhas_esq = [ln for ln in em_ordem([w for w in corpo if esquerda(w)]) if len(ln) > 3]
    linhas_dir = [ln for ln in em_ordem([w for w in corpo if not esquerda(w)]) if len(ln) > 3]
    fim_esq = [max(w[X] + w[LA] - meio(w) for w in ln) for ln in linhas_esq]
    ini_dir = [min(w[X] - meio(w) for w in ln) for ln in linhas_dir]
    larguras = (_moda([meio(ln[0]) - min(w[X] for w in ln) for ln in linhas_esq], 0.5 * h) or 0,  # largura de cada coluna
                _moda([max(w[X] + w[LA] for w in ln) - meio(ln[0]) for ln in linhas_dir], 0.5 * h) or 0)
    fim_esq = _moda([v for v in fim_esq if -5 * h < v <= 0.5 * h], 0.25 * h)   # margem de dentro de cada coluna
    ini_dir = _moda([v for v in ini_dir if -0.5 * h <= v < 5 * h], 0.25 * h)
    fim_esq = -0.5 * h if fim_esq is None else fim_esq
    ini_dir = 0.5 * h if ini_dir is None else ini_dir
    inteiras, resto = [], []
    for linha in em_ordem(palavras):
        linha.sort(key=lambda w: w[X])
        atravessa = (min(w[Y] for w in linha) < 0.09 * alt  # cabeçalho da página ("BOA VISTA, 16 DE MARÇO... PÁG. 11")
                     and bool(RX_TOPO_PAGINA.search(" ".join(w[TXT] for w in linha))))
        for n, (a, b) in enumerate(zip(linha, linha[1:])):
            if esquerda(a) and not esquerda(b):  # texto seguido por cima do espaço entre as colunas
                invade = a[X] + a[LA] - meio(a) > fim_esq + 0.5 * h or b[X] - meio(b) < ini_dir - 0.5 * h
                menor = min(a[AL], b[AL])
                atravessa |= (invade or menor > 1.4 * h) and b[X] - a[X] - a[LA] < max(0.8 * h, 0.6 * menor)
                if not atravessa and (titulo := _centralizado(linha, n, meio(a), larguras)):
                    resto.append([w for w in linha if w not in titulo])
                    linha, atravessa = titulo, True
                    break
        atravessa |= any(w[X] + 0.15 * w[LA] < meio(w) < w[X] + 0.85 * w[LA] and len(chave(w[TXT])) > 2 for w in linha)
        (inteiras if atravessa else resto).append(linha)
    resto = [w for linha in resto for w in linha]
    colunas = [em_ordem([w for w in resto if esquerda(w)]), em_ordem([w for w in resto if not esquerda(w)])]
    saida = []
    for inteira in [*inteiras, None]:
        corte = topo(inteira) if inteira else float("inf")
        for col in colunas:
            n = sum(topo(linha) < corte for linha in col)
            saida += col[:n]
            del col[:n]
        if inteira:
            saida.append(inteira)
    return [sorted(linha, key=lambda w: w[X]) for linha in saida]


RX_N_COLADO = re.compile(r"^(\W{0,3})(LEI COMPLEMENTAR|LEI|DECRETO|PORTARIA|RESOLUÇÃO)\s*N\s?[^\w\s]{0,2}[º°o]?[^\w\s]{0,2}\s*(?=\d)", re.M)
RX_REAIS = re.compile(r"\bR[S5§](?=\s?\d[\d.]*,\d\d\b)")


def texto(linhas):
    """Uma linha do diário por linha de texto. Desfaz dois enganos certos da leitura: "LEIN* 289" é "LEI Nº 289", e
    "RS 1.000,00" é "R$ 1.000,00"."""
    t = "\n".join(" ".join(w[TXT] for w in linha) for linha in linhas)
    return RX_REAIS.sub("R$", RX_N_COLADO.sub(r"\1\2 Nº ", t))


def _combinar_linha(linha):
    reg = json.loads(linha)
    leituras, medida = reg["r"], reg["m"]
    if reg["t"] == "com_imagem":
        # página digital com imagem grande dentro: o texto digital fica como está; entra só o que está na imagem
        digital = list(leituras["antiga"])
        grades = {k: Grade(v) for k, v in leituras.items() if v}
        novas = _acrescentar(digital, leituras, grades, "antiga")[len(leituras["antiga"]):]
        t = texto(montar(novas, *medida)) if novas else ""
    else:
        t = texto(montar(combinar(leituras), *medida))
    return {"a": reg["a"], "p": reg["p"], "t": reg["t"], "n": len(leituras),
            "antes": qualidade(" ".join(w[TXT] for w in leituras["antiga"])), "depois": qualidade(t), "texto": t}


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


# ---------------------------------------------------------------- troca do texto no banco do ano
def pontos(t):
    """Palavras certas menos metade das que não existem: serve para comparar duas leituras da mesma página."""
    total, boas = qualidade(t)
    return boas - 0.5 * (total - boas)


def contem(novo, atual):
    """Todas as linhas do texto atual estão no novo, na mesma ordem?"""
    fim = 0
    for linha in atual.split("\n"):
        fim = novo.find(linha, fim)
        if fim < 0:
            return False
        fim += len(linha)
    return True


def texto_final(tipo, atual, novo):
    """O texto que fica: o novo só entra se for melhor que o atual."""
    if tipo == "imagem":  # diário digital (scripts/paginas_imagem.py): o texto de hoje, inteiro, com o das imagens no meio
        return novo if novo != atual and contem(novo, atual) else atual
    if tipo == "com_imagem":
        return atual if qualidade(novo)[1] < 5 or novo in atual else f"{atual}\n{novo}"
    vantagem = 1.1 if tipo == "digital_ruim" else 1.0
    return novo if novo and pontos(novo) >= vantagem * pontos(atual) else atual


def aplicar(banco, textos):
    """Troca o texto das páginas relidas no banco do ano, refaz os filtros e a busca. Grava BANCO.mudou com o nº de páginas."""
    import sqlite3
    sys.path.insert(0, str(Path(__file__).parent))
    from comum import LIGADURAS, Classificador
    from paginas_imagem import encaixar, faixas, paginas_de
    con, cl = sqlite3.connect(banco), Classificador()
    mudou, ficou, sem, editadas, com_imagem = 0, 0, 0, set(), collections.defaultdict(set)
    coladas = con.execute("SELECT id, texto FROM conteudo WHERE texto GLOB ?", (f"*[{''.join(map(chr, LIGADURAS))}]*",)).fetchall()
    con.executemany("UPDATE conteudo SET texto = ? WHERE id = ?", [(t.translate(LIGADURAS), i) for i, t in coladas])
    with lzma.open(textos, "rt", encoding="utf-8") as f:
        for reg in map(json.loads, f):
            achado = con.execute("SELECT c.id, c.texto, m.edicao_id, e.ocr FROM edicoes e JOIN meta m ON m.edicao_id = e.id "
                                 "JOIN conteudo c ON c.id = m.id WHERE e.arquivo = ? AND m.pagina = ?", (reg["a"], reg["p"])).fetchone()
            if not achado:
                sem += 1
                continue
            ident, atual, edicao, ocr = achado
            if reg["t"] == "escaneada":
                editadas.add(edicao)
            if reg["t"] == "imagem":  # imagem colada num diário digital (scripts/paginas_imagem.py): o texto de hoje não muda nem uma
                # letra, e o das imagens entra no lugar delas. Página já feita, ou lida inteira pelo OCR antigo, fica como está.
                feita = reg["p"] in paginas_de(ocr) or qualidade(atual or "")[0] > reg["antes"][0] + 20
                novo = atual if feita else encaixar(atual or "", [([a.translate(LIGADURAS) for a in ancoras], t) for ancoras, t in reg["partes"]])
            else:
                novo = texto_final(reg["t"], atual or "", reg["texto"].translate(LIGADURAS))
            if novo == atual:
                ficou += 1
                continue
            mudou += 1
            if reg["t"] == "imagem":
                com_imagem[edicao].add(reg["p"])
            con.execute("UPDATE conteudo SET texto = ? WHERE id = ?", (novo, ident))
            t = cl.classificar(novo)
            con.execute("UPDATE meta SET orgaos=?, areas=?, categorias=?, tipos=? WHERE id=?",
                        (t["orgaos"], t["areas"], t["categorias"], t["tipos"], ident))
    # o site avisa que o texto dessas edições foi lido de imagem e pode ter pequenos erros
    marcadas = con.executemany("UPDATE edicoes SET ocr = 1 WHERE id = ? AND ocr <> 1", [(e,) for e in editadas]).rowcount
    for e, paginas in com_imagem.items():  # edição digital: o aviso vale só para as páginas que tinham imagem
        con.execute("UPDATE edicoes SET ocr = ? WHERE id = ? AND ocr <> 1",
                    (faixas(paginas | paginas_de(con.execute("SELECT ocr FROM edicoes WHERE id = ?", (e,)).fetchone()[0])), e))
    con.commit()
    if mudou or marcadas > 0 or coladas:
        con.execute("INSERT INTO busca(busca) VALUES('rebuild')")
        con.execute("INSERT INTO busca(busca) VALUES('optimize')")
        con.commit()
        con.execute("VACUUM")
    con.close()
    print(f"{Path(banco).name}: {mudou} página(s) com texto novo, {ficou} com o texto que já estava, {sem} fora do banco, "
          f"{len(coladas)} com letra colada separada")
    Path(f"{banco}.mudou").write_text(str(mudou + max(marcadas, 0) + len(coladas)))


if __name__ == "__main__":
    etapa, *args = sys.argv[1:] or [""]
    if etapa == "ler":
        ler(int(args[0]), int(args[1]), args[2])
    elif etapa == "combinar":
        combinar_ano(int(args[0]), args[1])
    elif etapa == "aplicar":
        aplicar(*args)
    else:
        sys.exit(__doc__)
