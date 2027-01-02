# Segunda prova: os mesmos trechos, divididos em pedaços pequenos. Uso: python prova/ler2.py LEITOR MAQUINA
import json, platform, sys, time
from pathlib import Path

sys.argv = [sys.argv[0], *sys.argv[1:]]
LEITOR, MAQ = sys.argv[1], sys.argv[2]
fonte = open("prova/ler.py").read().split('if LEITOR == "pp_medio"')[0].replace("LEITOR = sys.argv[1]", "")
exec(fonte)
PEDIDO = {"glm_ocr": "Text Recognition:", "lighton2": "", "lighton3": ""}[LEITOR]
f = servidor("modelo.gguf", "olho.gguf", PEDIDO)
P = json.load(open("prova/pedacos.json"))
with open(SAIDA / f"{LEITOR}-{MAQ}.jsonl", "w") as h:
    for escala in (1.0, 0.75):
        for r in P:
            pg, _ = recorte({**r, "r": [0, 0, 1, 1]})
            t0, partes, infos = time.time(), [], []
            for x0, y0, x1, y1, dpi in r["c"]:
                px = pg.get_pixmap(matrix=pymupdf.Matrix(dpi * escala / 72, dpi * escala / 72), clip=pymupdf.Rect(x0, y0, x1, y1), colorspace=pymupdf.csRGB)
                t, info = f(px); partes.append(t); infos.append({**info, "px": [px.width, px.height]})
            reg = {"leitor": f"{LEITOR}-{MAQ}", "n": r["n"], "modo": f"pedacos-{escala}", "s": round(time.time() - t0, 1), "texto": "\n".join(partes), "partes": partes, "info": infos, "erro": ""}
            h.write(json.dumps(reg, ensure_ascii=False) + "\n"); h.flush()
            print(LEITOR, MAQ, platform.machine(), r["n"], escala, reg["s"], "s", len(partes), "pedaços", len(reg["texto"]), "caracteres", flush=True)
