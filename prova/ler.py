# Prova de leitores gratuitos em recortes do Diário. Uso: python prova/ler.py LEITOR
import base64, json, os, subprocess, sys, time, urllib.request
from pathlib import Path

import pymupdf

LEITOR = sys.argv[1]
RECORTES = json.load(open("prova/recortes.json"))
SAIDA = Path("saida"); SAIDA.mkdir(exist_ok=True)
Path("pdfs").mkdir(exist_ok=True)


def recorte(r):
    a, m, d = r["d"].split("-")
    f = Path("pdfs") / f"{r['d']}.pdf"
    if not f.exists():
        urllib.request.urlretrieve(f"https://github.com/janioadm-ai/diarios-rr/releases/download/acervo-{a}/DOE_{d}-{m}-{a}.pdf", f)
    pg = pymupdf.open(f)[r["p"] - 1]
    x0, y0, x1, y1 = r["r"]
    w, h = pg.rect.width, pg.rect.height
    return pg, pymupdf.Rect(w * x0, h * y0, w * x1, h * y1)


def imagem(pg, c, lado):
    z = lado / max(c.width, c.height)
    return pg.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=c, colorspace=pymupdf.csRGB)


def faixas(c, n):
    h = c.height / n
    for i in range(n):
        yield pymupdf.Rect(c.x0, c.y0 + i * h - (6 if i else 0), c.x1, c.y0 + (i + 1) * h + (6 if i < n - 1 else 0))


def rapid(**k):
    import numpy as np
    from rapidocr import RapidOCR
    motor = RapidOCR(params={"Global.use_cls": False, "Global.text_score": 0.3, "Global.max_side_len": 4000, **k})

    def f(px):
        img = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.width, 3)[:, :, ::-1].copy()
        r = motor(img)
        return "\n".join(r.txts or ()), {}
    return f


def servidor(modelo, olho, pedido, extra=()):
    log = open("servidor.log", "w")
    exe = next(iter(sorted(Path("llama").rglob("llama-server"))), None)
    cmd = [str(exe)] if exe else [str(next(iter(sorted(x for x in Path("llama").rglob("llama") if x.is_file())))), "serve"]
    subprocess.Popen([*cmd, "-m", modelo, "--mmproj", olho, "--temp", "0", "-c", "16384", "-np", "1",
                      "-t", "4", "--port", "8080", "--jinja", *extra], stdout=log, stderr=log)
    for _ in range(300):
        try:
            if urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2).status == 200:
                break
        except Exception:
            time.sleep(1)
    else:
        print(open("servidor.log").read()[-4000:]); raise SystemExit("o servidor não subiu")

    def f(px, pedido=pedido):
        url = "data:image/png;base64," + base64.b64encode(px.tobytes("png")).decode()
        partes = [{"type": "image_url", "image_url": {"url": url}}] + ([{"type": "text", "text": pedido}] if pedido else [])
        corpo = {"messages": [{"role": "user", "content": partes}], "temperature": 0, "max_tokens": 4000, "cache_prompt": False}
        q = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", json.dumps(corpo).encode(), {"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(q, timeout=1500))
        return r["choices"][0]["message"]["content"], {"fim": r["choices"][0]["finish_reason"], **r.get("usage", {}), **{k: round(v, 1) for k, v in r.get("timings", {}).items() if isinstance(v, (int, float))}}
    return f


if LEITOR == "pp_medio":
    from rapidocr import ModelType
    f = rapid(**{"Det.model_type": ModelType.MEDIUM, "Rec.model_type": ModelType.MEDIUM})
    planos = [("inteiro", 1, l) for l in (900, 1200, 1600, 2200, 3000)]
elif LEITOR == "pp_pequeno":
    f = rapid()
    planos = [("inteiro", 1, l) for l in (900, 1200, 1600, 2200, 3000)]
elif LEITOR.startswith("pp_latino"):
    from rapidocr import LangRec, ModelType, OCRVersion
    f = rapid(**{"Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.lang_type": LangRec.LATIN, "Rec.model_type": ModelType.MOBILE})
    planos = [("inteiro", 1, l) for l in (1200, 1600, 2200)]
else:
    PEDIDO = {"paddle_vl": "OCR:", "paddle_vl_tabela": "Table Recognition:", "glm_ocr": "Text Recognition:", "lighton2": "", "lighton3": "", "lighton3_08": ""}[LEITOR]
    f = servidor("modelo.gguf", "olho.gguf", PEDIDO)
    planos = [("inteiro", 1, 1540), ("faixas3", 3, 1540), ("faixas3", 3, 1100)]
    if LEITOR.startswith("lighton"):
        planos = [("inteiro", 1, 1540), ("faixas2", 2, 1540), ("inteiro", 1, 1200)]

with open(SAIDA / f"{LEITOR}.jsonl", "w") as h:
    for r in RECORTES:
        pg, c = recorte(r)
        for nome, n, lado in planos:
            t0, partes, infos = time.time(), [], []
            try:
                for fx in (faixas(c, n) if n > 1 else [c]):
                    t, info = f(imagem(pg, fx, lado)); partes.append(t); infos.append(info)
                erro = ""
            except Exception as e:
                erro = f"{type(e).__name__}: {e}"[:300]
            reg = {"leitor": LEITOR, "n": r["n"], "modo": f"{nome}-{lado}", "s": round(time.time() - t0, 1), "texto": "\n".join(partes), "info": infos, "erro": erro}
            h.write(json.dumps(reg, ensure_ascii=False) + "\n"); h.flush()
            print(LEITOR, r["n"], reg["modo"], reg["s"], "s", len(reg["texto"]), "caracteres", erro, flush=True)
