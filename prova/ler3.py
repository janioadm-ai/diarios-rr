# Terceira prova: o reconhecedor maior do mesmo leitor (PP-OCRv6 medium), com as posições das palavras, para combinar.
import json, sys, time
from pathlib import Path
import numpy as np, pymupdf
fonte = open("prova/ler.py").read().split("def imagem(pg, c, lado):")[0].replace("LEITOR = sys.argv[1]", "LEITOR = 'x'")
exec(fonte)
from rapidocr import ModelType, RapidOCR
def motor(det, rec):
    return RapidOCR(params={"Global.use_cls": False, "Global.text_score": 0.3, "Global.max_side_len": 7000, "Det.max_candidates": 8000,
                            "Det.model_type": det, "Rec.model_type": rec})
M = {"mr": motor(ModelType.SMALL, ModelType.MEDIUM), "mm": motor(ModelType.MEDIUM, ModelType.MEDIUM)}
with open(SAIDA / "pp_medio_pos.jsonl", "w") as h:
    for r in RECORTES:
        pg, c = recorte(r)
        for nome, m in M.items():
            for dpi in (100, 150, 200):
                t0 = time.time(); px = pg.get_pixmap(dpi=dpi, clip=c, colorspace=pymupdf.csRGB)
                img = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.width, 3)[:, :, ::-1].copy(); k = 720 / dpi; f = []
                for n, ps in enumerate(m(img, return_word_box=True).word_results or ()):
                    for t, cf, cx in (q for q in ps if len(q) == 3):
                        xs, ys = [q[0] for q in cx], [q[1] for q in cx]
                        if t.strip(): f.append([n, 0, 0, round(c.x0 * 10 + min(xs) * k), round(c.y0 * 10 + min(ys) * k), round((max(xs) - min(xs)) * k), round((max(ys) - min(ys)) * k), round(float(cf) * 100), t.strip()])
                s = round(time.time() - t0, 1); h.write(json.dumps({"n": r["n"], "k": f"{nome}{dpi}", "s": s, "w": f}, ensure_ascii=False) + "\n"); h.flush(); print(r["n"], nome, dpi, s, "s", len(f), "palavras", flush=True)
