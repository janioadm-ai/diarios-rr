# Amostra da versão de leitura: as dez páginas do DOE de 27/09/1999, em pedaços. Uso: python prova/ler4.py LEITOR
import json, sys, time
LEITOR = sys.argv[1]
fonte = open("prova/ler.py").read().split('if LEITOR == "pp_medio"')[0].replace("LEITOR = sys.argv[1]", "").replace('"max_tokens": 4000', '"max_tokens": LIMITE[0]')
LIMITE = [4000]
exec(fonte)
f = servidor("modelo.gguf", "olho.gguf", {"glm_ocr": "Text Recognition:", "lighton2": "", "lighton3": ""}[LEITOR])
with open(SAIDA / f"amostra-{LEITOR}.jsonl", "w") as h:
    for r in json.load(open("prova/amostra2.json")):
        pg, _ = recorte({**r, "r": [0, 0, 1, 1]}); t0 = time.time(); q = []
        for x0, y0, x1, y1, dpi, n in r["c"]:
            LIMITE[0] = 120 + 14 * n
            px = pg.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), clip=pymupdf.Rect(x0, y0, x1, y1), colorspace=pymupdf.csRGB)
            try: t, info = f(px)
            except Exception as e: t, info = "", {"erro": str(e)[:200]}
            q.append({"t": t, "fim": info.get("fim"), "n": info.get("completion_tokens"), "ms": round(info.get("prompt_ms", 0) + info.get("predicted_ms", 0))})
        h.write(json.dumps({"leitor": LEITOR, "p": r["p"], "s": round(time.time() - t0, 1), "q": q}, ensure_ascii=False) + "\n"); h.flush()
        print(LEITOR, r["n"], round(time.time() - t0, 1), "s", len(q), "pedaços", sum(x["fim"] == "length" for x in q), "cortados", flush=True)
