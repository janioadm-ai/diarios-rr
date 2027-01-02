"""Lê o que a Imprensa Oficial publica como IMAGEM dentro de um diário digital.

De 2008 em diante o diário já nasce digital, mas muita coisa entra como foto colada na página: emendas à LOA, QDD, PPA,
listas de candidatos, balanços. O cabeçalho dessas páginas é texto, e o robô só lia a imagem quando a página não tinha
NENHUM texto. Resultado: a busca não achava nada nelas.

Aqui cada pedaço de página com conteúdo e sem texto digital (uma "zona") é lido por programas gratuitos diferentes, em
várias resoluções, e as leituras são combinadas palavra por palavra (ver scripts/releitura.py). O texto digital da página
fica como está; o que foi lido na imagem entra no lugar em que a imagem aparece.
"""
import collections
import hashlib
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import releitura as R  # noqa: E402
from comum import compactar, texto_pagina  # noqa: E402

X, Y, LA, AL, CONF, TXT = R.X, R.Y, R.LA, R.AL, R.CONF, R.TXT
POUCO_TEXTO = 260     # página só com cabeçalho e rodapé
AREA_MINIMA = 0.04    # parte da página que a imagem precisa ocupar quando a página tem texto (menos que isso é selo, assinatura)
RODAPE = re.compile(r"(?i)imprensaoficial\.rr\.gov\.br|^sum[áa]rio$|voltar ao topo")


# ---------------------------------------------------------------- onde há conteúdo sem texto digital
def _caixas_de_imagem(page):
    """Caixas das imagens da página (só a parte visível), uma por imagem colocada."""
    Rect = R.fitz().Rect
    fora = []
    for i in page.get_image_info():
        b = Rect(i["bbox"]) & page.rect
        if not b.is_empty and b.width > 2 and b.height > 2:
            fora.append((b, i["width"] / max(1.0, Rect(i["bbox"]).width) * 72))
    return fora


def _marca(b):
    return round(b.x0), round(b.y0), round(b.width), round(b.height)


def repetidas(doc):
    """Imagens que se repetem no mesmo lugar em boa parte das páginas (logotipo, fundo do cabeçalho): não são conteúdo."""
    c = collections.Counter(m for page in doc for m in {_marca(b) for b, _ in _caixas_de_imagem(page)})
    return {m for m, n in c.items() if n >= max(4, 0.4 * len(doc))}


def _unir(caixas, folga=4):
    """Junta as caixas que se encostam: a mesma tabela às vezes vem cortada em dezenas de tiras."""
    grupos = []
    for b, dpi in sorted(caixas, key=lambda c: (c[0].y0, c[0].x0)):
        b = R.fitz().Rect(b)
        mudou = True
        while mudou:
            mudou = False
            for g in grupos:
                if (b + (-folga, -folga, folga, folga)).intersects(g[0]):
                    b |= g[0]
                    dpi = max(dpi, g[1])
                    grupos.remove(g)
                    mudou = True
                    break
        grupos.append([b, dpi])
    return grupos


def zonas(page, comuns=frozenset()):
    """[(retângulo, pontos por polegada da imagem)]: partes da página com conteúdo e sem texto digital. 0 = desenho (letra em curvas)."""
    Rect = R.fitz().Rect
    largura, altura = page.rect.width, page.rect.height
    palavras = [Rect(w[:4]) for w in page.get_text("words")]
    linhas = sorted({(round(w.y0, 1), round(w.y1, 1), w.x0, w.x1) for w in palavras})
    vazia = len(page.get_text().strip()) < POUCO_TEXTO
    grupos = _unir([(b, d) for b, d in _caixas_de_imagem(page) if _marca(b) not in comuns])
    fora = []
    for b, dpi in grupos:
        # texto digital por cima da imagem (fundo colorido, cabeçalho dentro da caixa): sobra só o que está entre as linhas dele
        cortes, topo = [], b.y0
        for y0, y1, x0, x1 in linhas:
            if y1 > b.y0 and y0 < b.y1 and x1 > b.x0 and x0 < b.x1:
                if y0 - topo > 25:
                    cortes.append(Rect(b.x0, topo, b.x1, y0))
                topo = max(topo, y1)
        if b.y1 - topo > 25 or not cortes and topo == b.y0:
            cortes.append(Rect(b.x0, topo, b.x1, b.y1))
        fora += [(c, dpi) for c in cortes if c.width >= 60 and c.height >= 12]
    minimo = 0.008 if vazia else AREA_MINIMA
    fora = [(c, d) for c, d in fora if c.get_area() >= minimo * largura * altura]
    if vazia and not fora:  # letra transformada em desenho: o corpo todo, entre o cabeçalho e o rodapé
        ys = [w.y1 for w in palavras if w.y1 < 0.14 * altura]
        ye = [w.y0 for w in palavras if w.y0 > 0.86 * altura]
        corpo = Rect(0, max(ys, default=0) + 1, largura, min(ye, default=altura) - 1)
        if _tem_tinta(page, corpo):
            fora = [(corpo, 0)]
    return fora


def _tem_tinta(page, r):
    """O pedaço tem alguma coisa desenhada (não é papel em branco)?"""
    px = page.get_pixmap(dpi=36, clip=r, colorspace=R.fitz().csGRAY)
    return sum(v < 200 for v in px.samples) > 0.004 * len(px.samples)


# ---------------------------------------------------------------- leitura de uma zona
def _plano(dpi):
    """Resoluções do PP-OCR conforme a nitidez da imagem: ampliar demais uma imagem ruim só piora."""
    if dpi and dpi < 110:
        return ("pp150", "pp200"), ("pp100", "pp250", "pp300")
    if dpi and dpi < 190:
        return ("pp200", "pp300"), ("pp150", "pp250")
    return ("pp200", "pp300"), ("pp150", "pp400")


def _ler(page, zona, nome, giro=0):
    if nome == "m200":
        return R.leitura_pp(page, 200, zona, giro, reforco=True)
    if nome.startswith("pp"):
        return R.leitura_pp(page, int(nome[2:]), zona, giro)
    return R.leitura_tesseract(page, int(nome[1:]), "preciso" if nome == "z300" and R.MODELO_PRECISO.exists() else "rapido", zona, giro)


def acordo(leituras):
    """0 a 1: parte das palavras em que as duas primeiras leituras dizem o mesmo no mesmo lugar."""
    a, b = list(leituras.values())[:2]
    if not a or not b:
        return 0.0
    grade = R.Grade(b)
    iguais = sum(any(R.chave(o[TXT]) == R.chave(w[TXT]) and R._encosta(w, o, 0.4, 0.4) for o in grade.perto(w)) for w in a)
    return iguais / max(len(a), len(b))


def _certas(palavras):
    total, boas = R.qualidade(" ".join(w[TXT] for w in palavras))
    return boas - 0.5 * (total - boas), total


def ler_zona(page, zona, dpi, reforcar=True):
    """({leitura: palavras}, giro). Duas leituras bastam quando concordam; senão, mais resoluções e o Tesseract, que acentua
    melhor. Tabela deitada na página (organograma, planilha larga) é lida com a página virada."""
    primeiras, outras = _plano(dpi)
    giro, leituras = 0, {primeiras[0]: _ler(page, zona, primeiras[0])}
    pontos, total = _certas(leituras[primeiras[0]])
    if total >= 15 and pontos < 0.4 * total:
        for g in (90, 270):
            virada = _ler(page, zona, primeiras[0], g)
            p, t = _certas(virada)
            if p > max(pontos * 1.5, 10) and p > 0.4 * t:
                giro, pontos, leituras = g, p, {primeiras[0]: virada}
    for nome in (*primeiras[1:], "z230"):
        leituras[nome] = _ler(page, zona, nome, giro)
    if acordo(leituras) < 0.96:
        leituras.update({nome: _ler(page, zona, nome, giro) for nome in (*outras, "z300")})
    if reforcar:
        reforco(page, zona, leituras, giro)
    return leituras, giro


DUVIDA = 0.93  # abaixo deste acordo entre as duas primeiras leituras, entra o reconhecedor maior


def reforco(page, zona, leituras, giro):
    """Imagem ruim: mais uma leitura, com o reconhecedor maior. Sem ele (falha ao baixar o modelo), fica o que já foi lido."""
    if acordo(leituras) >= DUVIDA or "m200" in leituras:
        return False
    try:
        leituras["m200"] = _ler(page, zona, "m200", giro)
    except Exception as e:
        print(f"::warning::reconhecedor maior fora do ar ({type(e).__name__}: {e})"[:300], flush=True)
        return False
    return True


# ---------------------------------------------------------------- das leituras ao texto
def em_colunas(palavras, larg, alt):
    """Texto corrido em duas colunas ou duas tabelas lado a lado? Numa tabela só, o vão do meio separa células da mesma linha:
    a borda esquerda do vão é irregular, e cortar ali separaria o nome do valor."""
    calha = R._calha(palavras, larg, alt, 0.0)
    if not calha:
        return False
    meio = lambda w: calha[0] + calha[1] * (R._centro(w)[1] - alt / 2)
    h = statistics.median(w[AL] for w in palavras)
    esq = [max(w[X] + w[LA] for w in ln) for ln in R._encadear([w for w in palavras if R._centro(w)[0] < meio(w)], h, 0.0)]
    dir_ = [min(w[X] for w in ln) for ln in R._encadear([w for w in palavras if R._centro(w)[0] >= meio(w)], h, 0.0)]
    cheias = lambda v, alvo: sum(abs(x - alvo) < 2.5 * h for x in v) / max(1, len(v))
    return cheias(esq, max(esq)) >= 0.5 and cheias(dir_, min(dir_)) >= 0.5


def linhas_da_zona(leituras, zona, giro=0):
    # foto, brasão, gráfico: nenhuma leitura achou letra, ou só o Tesseract viu alguma, que é rabisco
    palavras = R.combinar(leituras) if any(v for nome, v in leituras.items() if nome in R.PARTIDA) else []
    if not palavras:
        return []
    x0, y0, larg, alt = (round(v * 10) for v in (zona.x0, zona.y0, zona.width, zona.height))
    if giro:
        x0, y0, larg, alt = 0, 0, alt, larg
    dentro = [[*w[:X], w[X] - x0, w[Y] - y0, *w[LA:]] for w in palavras]
    linhas = R.montar(dentro, larg, alt, colunas=em_colunas(dentro, larg, alt))
    return [[[*w[:X], w[X] + x0, w[Y] + y0, *w[LA:]] for w in ln] for ln in linhas]


def ancora(page, zona):
    """Trechos digitais que ficam logo acima da imagem, do mais certo para o menos: dizem onde o texto lido entra."""
    acima = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip() and b[3] <= zona.y0 + 6
             and min(b[2], zona.x1) - max(b[0], zona.x0) > 0]
    fora = []
    for b in sorted(acima, key=lambda b: b[3], reverse=True)[:4]:
        linhas = compactar(b[4]).strip().split("\n")
        fora += ["\n".join(linhas[-n:]) for n in (3, 2) if len(linhas) >= n] + [linhas[-1]]
    return [t for t in fora if t.strip()]


def encaixar(atual, partes):
    """Põe cada texto lido de imagem no lugar dele, logo depois da linha digital que fica acima da imagem.
    partes: [(âncoras, texto)], de cima para baixo. O texto digital não muda nem uma letra."""
    texto = atual
    for ancoras, novo in reversed(partes):
        novo = novo.strip()
        if not novo:
            continue
        onde = -1
        for a in ancoras:
            m = re.search(r"(?m)^[^\S\n]*" + re.escape(a) + r"[^\S\n]*$", texto) or re.search(re.escape(a) + r"(?=\n|$)", texto)
            if m:
                onde = m.end()
                break
        if onde >= 0:
            texto = f"{texto[:onde]}\n{novo}{texto[onde:]}"
        elif ancoras or not atual.strip():
            texto = f"{texto}\n{novo}" if texto.strip() else novo
        else:  # nada acima: a imagem abre a página
            texto = f"{novo}\n{texto}"
    return texto


def juntar_letras(linha):
    """Letra espaçada na imagem sai em pedaços ("D atu m", "JA ZID A"): junta quando o inteiro é palavra e algum pedaço não é."""
    p, fora, i = linha.split(" "), [], 0
    while i < len(p):
        for n in range(min(16, len(p) - i), 1, -1):
            ps = p[i:i + n]
            if max(map(len, ps)) > 5 or not all(re.fullmatch(r"[^\W\d_]+", x) for x in ps[:-1]) or not re.fullmatch(r"[^\W\d_]+[.,;:)]?", ps[-1]):
                continue
            todo = "".join(ps)
            letras = re.sub(r"[\W\d_]", "", todo)
            soltas = sum(not R.conhecida(re.sub(r"\W", "", x)) for x in ps)
            if soltas and R.conhecida(letras) and (len(letras) > 3 or max(map(len, ps)) == 1) and len({x.isupper() for x in ps if len(x) > 1}) < 2:
                fora.append(todo)
                i += n
                break
        else:
            fora.append(p[i])
            i += 1
    return " ".join(fora)


def _digital(page, zona):
    """Impressão digital da imagem: o mesmo anúncio publicado em várias edições dá a mesma."""
    return hashlib.md5(page.get_pixmap(dpi=40, clip=zona, colorspace=R.fitz().csGRAY).samples).hexdigest()[:12]


def limpar(texto):
    """O PP-OCR também lê chinês: um risco ou uma caixinha às vezes sai como "三" ou "口", e o romano III, como "Ⅲ".
    E em imagem ruim ele troca a vírgula dos centavos por ponto: "775.786.236.18"."""
    texto = re.sub(r"[\uff01-\uff5e\u2160-\u217f\u2103\u2109]", lambda m: unicodedata.normalize("NFKC", m[0]), texto)
    texto = re.sub(r"[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff]+", "", texto)
    texto = re.sub(r"(?<![\d.,/-])(\d{1,3}(?:\.\d{3})+)\.(\d{2})(?![\d.,/-]*\d)", r"\1,\2", texto)
    return "\n".join(filter(None, (re.sub(r" {2,}", " ", linha).strip() for linha in texto.split("\n"))))


SELO = 12  # menos palavras que isto numa página com texto é logotipo, timbre ou assinatura
CARIMBO = re.compile(r"(?i)assinado\s+eletronicamente")  # assinatura eletrônica do SEI, umas 50 palavras
# dois anúncios repetidos em 350 páginas de 2008 a 2015: uma colagem de diários antigos ("20 anos documentando a nossa história"),
# que viraria ato de mentira, e o do site do servidor
ANUNCIO = re.compile(r"(?i)documentando[\s\S]*nossa\s+hist|nossa\s+hist[\s\S]*documentando|anos\s+1988/2008|nele\s+voc[eê]\s+tem\s+acesso")


def serve(texto, vazia, digital=""):
    """O que saiu da imagem é texto de verdade? Rabisco fica de fora. Numa página que já tem texto digital, também ficam o
    timbre do órgão e o carimbo de assinatura eletrônica: não trazem nada, e a página ganharia à toa o aviso de leitura por imagem."""
    total, boas = R.qualidade(texto)
    numeros = len(re.findall(r"\d[\d.,/-]*\d", texto))
    if boas < 0.55 * total and numeros <= total or len(texto.split()) < 300 and ANUNCIO.search(texto):
        return False
    if vazia:
        return total + numeros >= 3
    palavras = lambda t: set(re.findall(r"[^\W_]{2,}", R.sem_acento(t)))
    timbre = total + numeros < 20 and len(palavras(texto) - palavras(digital)) < SELO
    carimbos = len(CARIMBO.findall(texto))
    return total + numeros >= SELO and not timbre and not (carimbos and len(texto.split()) <= 65 * carimbos)


def faixas(paginas):
    """[12, 115, 116, 117] -> "p12,115-117": é o que a coluna "ocr" da edição guarda, para o site avisar só nessas páginas."""
    grupos = []
    for n in sorted(set(paginas)):
        if grupos and n == grupos[-1][1] + 1:
            grupos[-1][1] = n
        else:
            grupos.append([n, n])
    return "p" + ",".join(str(a) if a == b else f"{a}-{b}" for a, b in grupos) if grupos else 0


def paginas_de(faixa):
    """O contrário de faixas()."""
    if not isinstance(faixa, str) or not faixa.startswith("p"):
        return set()
    return {n for f in faixa[1:].split(",") for a, _, b in [f.partition("-")] for n in range(int(a), int(b or a) + 1)}


# ---------------------------------------------------------------- uma edição inteira (robô diário)
def ler_pagina(tarefa):
    """Lê as zonas de uma página: {"a": arquivo, "p": página, "d": texto digital, "v": vazia?, "z": [zona, ...]}."""
    pdf, n, caixas = tarefa
    t0 = time.time()
    with R.fitz().open(pdf) as doc:
        page = doc[n - 1]
        digital = texto_pagina(page)
        reg = {"a": Path(pdf).name, "p": n, "d": digital, "v": len(page.get_text().strip()) < POUCO_TEXTO, "z": []}
        for x0, y0, x1, y1, dpi in caixas:
            zona = R.fitz().Rect(x0, y0, x1, y1)
            try:
                leituras, giro = ler_zona(page, zona, dpi)
            except Exception as e:  # uma imagem com defeito não derruba a edição
                reg["erro"] = f"{type(e).__name__}: {e}"[:300]
                continue
            reg["z"].append({"r": [x0, y0, x1, y1], "dpi": round(dpi), "g": giro, "m": _digital(page, zona), "c": ancora(page, zona),
                             "ac": round(acordo(leituras), 3), "l": leituras})
    reg["s"] = round(time.time() - t0, 1)
    return reg


def procurar(pdf):
    """Páginas da edição com imagem sem texto: [(pdf, página, [(x0, y0, x1, y1, dpi), ...])]."""
    fora = []
    with R.fitz().open(pdf) as doc:
        comuns = repetidas(doc)
        for page in doc:
            caixas = [(round(z.x0, 1), round(z.y0, 1), round(z.x1, 1), round(z.y1, 1), d) for z, d in zonas(page, comuns)]
            if caixas:
                fora.append((str(pdf), page.number + 1, caixas))
    return fora


def partes_da_pagina(reg):
    """[(âncoras, texto)] do que foi lido em cada imagem da página e é texto de verdade."""
    partes = []
    for z in reg["z"]:
        t = limpar(R.texto(linhas_da_zona(z["l"], R.fitz().Rect(z["r"]), z["g"])))
        if serve(t, reg["v"], reg["d"]):
            partes.append((z["c"], R.acentuar("\n".join(map(juntar_letras, t.split("\n"))))))
    return partes


def completar(pdf, textos, tarefas=None):
    """Robô diário: devolve os textos da edição com o que está nas imagens e a lista das páginas que mudaram.
    Se nenhum leitor funcionar (não instalou, por exemplo), avisa com uma exceção, para o robô tentar de novo depois."""
    from multiprocessing import Pool
    import os
    tarefas = procurar(pdf) if tarefas is None else tarefas
    if not tarefas:
        return textos, []
    textos, mudaram, lidas, erro = list(textos), [], 0, ""
    with Pool(os.cpu_count()) as pool:
        for reg in pool.imap(ler_pagina, tarefas, chunksize=1):
            lidas += len(reg["z"])
            erro = reg.get("erro", erro)
            if partes := partes_da_pagina(reg):
                textos[reg["p"] - 1] = encaixar(reg["d"], partes)
                mudaram.append(reg["p"])
    if not lidas:
        raise RuntimeError(f"nenhuma imagem pôde ser lida ({erro})")
    return textos, mudaram


# ---------------------------------------------------------------- acervo inteiro (GitHub: .github/workflows/ler-imagens.yml)
def ler(pasta, saida):
    """Lê as páginas com imagem de todos os PDFs de PASTA (um por linha de leitura em SAIDA, comprimido)."""
    import json
    import lzma
    import os
    from multiprocessing import Pool
    pdfs = sorted(Path(pasta).glob("DOE_*.pdf"), key=lambda p: (p.name[10:14], p.name))
    t0, c = time.time(), collections.Counter()
    with Pool(os.cpu_count()) as pool, lzma.open(saida, "wt", encoding="utf-8", preset=6) as f:
        tarefas = [t for lista in pool.imap(_procurar_sem_cair, pdfs, chunksize=4) for t in lista]
        print(f"{len(pdfs)} edições, {len(tarefas)} páginas com imagem sem texto, {time.time() - t0:.0f} s", flush=True)
        for reg in pool.imap_unordered(ler_pagina, tarefas, chunksize=1):
            c["páginas"] += 1
            c["zonas"] += len(reg["z"])
            if "erro" in reg:
                print(f"::warning::{reg['a']} p. {reg['p']}: {reg['erro']}")
            f.write(json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + "\n")
            if c["páginas"] % 50 == 0:
                print(f"{c['páginas']} de {len(tarefas)} páginas, {time.time() - t0:.0f} s", flush=True)
    print(f"Pronto: {dict(c)}, {time.time() - t0:.0f} s, {Path(saida).stat().st_size / 1e6:.1f} MB")


def _procurar_sem_cair(pdf):
    try:
        return procurar(pdf)
    except Exception as e:
        print(f"::warning::{Path(pdf).name}: {type(e).__name__}: {e}", flush=True)
        return []


def _reforcar_pagina(tarefa):
    import json
    pasta, linha = tarefa
    reg, t0, n = json.loads(linha), time.time(), 0
    if any(z["ac"] < DUVIDA and "m200" not in z["l"] for z in reg["z"]):
        with R.fitz().open(Path(pasta) / reg["a"]) as doc:
            for z in reg["z"]:
                if z["ac"] < DUVIDA:
                    n += reforco(doc[reg["p"] - 1], R.fitz().Rect(z["r"]), z["l"], z["g"])
    return json.dumps(reg, ensure_ascii=False, separators=(",", ":")), n, time.time() - t0


def _fatia(leituras, fatia, total):
    """As páginas FATIA, FATIA + TOTAL, FATIA + 2*TOTAL... do arquivo: divide o trabalho entre máquinas."""
    import lzma
    with lzma.open(leituras, "rt", encoding="utf-8") as f:
        return [linha for n, linha in enumerate(f) if n % int(total) == int(fatia) - 1]


def reforcar(leituras, pasta, saida, fatia=1, total=1):
    """Passa de novo nas zonas em que as primeiras leituras discordam, com o reconhecedor maior, e relê a página em que alguma
    leitura falhou. LEITURAS e SAIDA: imagens-NN.jsonl.xz."""
    import json
    import lzma
    import os
    from multiprocessing import Pool
    linhas = _fatia(leituras, fatia, total)
    falhas = {(reg["a"], reg["p"]) for reg in map(json.loads, linhas) if "erro" in reg}
    tarefas = [(pasta, linha) for linha in linhas if "erro" not in json.loads(linha)]
    t0, zonas_ = time.time(), 0
    with Pool(os.cpu_count()) as pool, lzma.open(saida, "wt", encoding="utf-8", preset=6) as f:
        for feitas, (linha, n, _) in enumerate(pool.imap_unordered(_reforcar_pagina, tarefas, chunksize=1), 1):
            f.write(linha + "\n")
            zonas_ += n
            if feitas % 50 == 0:
                print(f"{feitas} de {len(tarefas)} páginas, {zonas_} zonas reforçadas, {time.time() - t0:.0f} s", flush=True)
        outra_vez = [t for lista in pool.imap(_procurar_sem_cair, sorted({Path(pasta) / a for a, _ in falhas}), chunksize=1)
                     for t in lista if (Path(t[0]).name, t[1]) in falhas]
        for reg in pool.imap_unordered(ler_pagina, outra_vez, chunksize=1):
            if "erro" in reg:
                print(f"::warning::{reg['a']} p. {reg['p']}: {reg['erro']}")
            f.write(json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"Pronto: {len(linhas)} páginas, {zonas_} zonas reforçadas, {len(outra_vez)} de {len(falhas)} páginas relidas, {time.time() - t0:.0f} s")


def em_duvida(leituras, fatia=1, total=1):
    """Nomes dos PDFs de que o reforço precisa."""
    import json
    nomes = {reg["a"] for reg in map(json.loads, _fatia(leituras, fatia, total))
             if "erro" in reg or any(z["ac"] < DUVIDA for z in reg["z"])}
    print("\n".join(sorted(nomes)))


def _partes_prontas(linha):
    import json
    reg = json.loads(linha)
    partes = partes_da_pagina(reg)
    return {"a": reg["a"], "p": reg["p"], "t": "imagem", "antes": R.qualidade(reg["d"]), "depois": R.qualidade(encaixar(reg["d"], partes)),
            "ac": min(z["ac"] for z in reg["z"]), "partes": partes} if partes else None


def combinar(primeiras, reforcadas, saida):
    """Junta as leituras (imagens-*.jsonl.xz das duas pastas; a reforçada vale mais que a primeira da mesma página) e grava
    SAIDA/textos-AAAA.jsonl.xz: o que foi lido em cada página que ganhou alguma coisa, no formato que scripts/releitura.py aplica
    nos bancos."""
    import json
    import lzma
    import os
    from multiprocessing import Pool

    def linhas():
        ja = set()
        for pasta in (reforcadas, primeiras):
            antes = len(ja)
            for arq in sorted(Path(pasta).glob("imagens-*.jsonl.xz")):
                with lzma.open(arq, "rt", encoding="utf-8") as f:
                    for linha in f:
                        pagina = (reg := json.loads(linha))["a"], reg["p"]
                        if pagina not in ja:
                            ja.add(pagina)
                            yield linha
            print(f"{pasta}: {len(ja) - antes} páginas aproveitadas", flush=True)

    Path(saida).mkdir(parents=True, exist_ok=True)
    por_ano, lidas = collections.defaultdict(list), 0
    with Pool(os.cpu_count()) as pool:
        for reg in pool.imap_unordered(_partes_prontas, linhas(), chunksize=8):
            lidas += 1
            if reg:
                por_ano[reg["a"][10:14]].append(reg)
    print(f"{lidas} páginas com imagem; {sum(map(len, por_ano.values()))} ganharam texto")
    for ano, regs in sorted(por_ano.items()):
        regs.sort(key=lambda r: (r["a"], r["p"]))
        with lzma.open(Path(saida) / f"textos-{ano}.jsonl.xz", "wt", encoding="utf-8", preset=9) as f:
            for r in regs:
                f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
        print(f"{ano}: {len(regs)} páginas em {len({r['a'] for r in regs})} edições, "
              f"{sum(r['depois'][0] - r['antes'][0] for r in regs)} palavras a mais")


if __name__ == "__main__":
    acao, *resto = sys.argv[1:]
    {"ler": ler, "reforcar": reforcar, "em_duvida": em_duvida, "combinar": combinar}[acao](*resto)
