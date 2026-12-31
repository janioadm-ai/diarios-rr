import html, re, urllib.parse
from coleta import *
from leitura import *


def indice_fazenda(cache):
    out = defaultdict(list)
    for f in sorted((cache / "sefaz").glob("*.html")):
        if not f.stem.isdigit():
            continue
        for a in re.findall(
            r'href="(/downloads/legislacao\?file=[^"]+)"',
            f.read_text("utf8", errors="replace"),
        ):
            arq = urllib.parse.unquote(html.unescape(a)).rsplit("/", 1)[-1]
            m = re.match(r"(?i)\s*dec(?:reto|\.)?[^0-9]{0,14}([0-9][0-9.]+)", arq)
            if not m or not m[1].strip("."):
                continue
            n = int(m[1].replace(".", ""))
            if not n or n > 90000:
                continue
            out[n].append(
                dict(
                    ano=int(f.stem),
                    url="https://sefaz.rr.gov.br" + html.unescape(a),
                    nome=arq,
                    indice=sefaz(f.stem),
                )
            )
    return out


def memoria_fiscal(pasta):
    import zipfile

    res = {int(n): m for n, m in ler(pasta / "fiscal.json", {}).items()}
    for arq in (pasta / "fiscal").glob("*"):
        if not arq.stem.isdigit():
            continue
        if arq.suffix == ".doc":
            txt = arq.read_bytes().decode("cp1252", errors="ignore")
        elif arq.suffix == ".pdf":
            with fitz.open(arq) as f:
                txt = f[0].get_text()
        elif arq.suffix == ".docx":
            with zipfile.ZipFile(arq) as z:
                if z.getinfo("word/document.xml").file_size > 12000000:
                    continue
                txt = re.sub(
                    "<[^>]*>", "", z.read("word/document.xml").decode("utf-8", "ignore")
                )
        else:
            continue
        t = curta(normal(txt))
        m = re.search(
            r"publicado no d\.?o\.?e[., ]+n[º° .]*(\d{2,5}),? de (\d\d/\d\d/\d{2,4})", t
        )
        ato = re.search(r"decreto n[.º° ]+([0-9.]+)-e de " + DATA, t)
        if ato and int(ato[1].replace(".", "")) != int(arq.stem):
            continue
        if m or ato:
            d = m[2].split("/") if m else []
            if d and len(d[2]) == 2:
                d[2] = ("20" if int(d[2]) < 70 else "19") + d[2]
            res[int(arq.stem)] = dict(
                edicao=m[1] if m else "",
                publicacao="-".join(reversed(d)),
                data_ato=data(ato.groups()[1:]) if ato else "",
                arquivo=arq.name,
            )
    return res


def capa_antiga(cache, p, a):
    # 2003–2014. Número solto ao lado do ano de circulação. Duas marcas
    # simultâneas, posição na capa e contexto textual. Sem extrapolar a série.
    pdf = cache / "doe" / (p.stem + ".pdf")
    if not pdf.is_file() or a["edicao"] or not "2003" <= p.stem[:4] <= "2014":
        return
    with fitz.open(pdf) as doc:
        folha = doc[0]
        c = curta(normal(folha.get_text()))
        m = re.search(
            r"(?:ano da instalacao do estado|roraima\s*-\s*ano [xivl]+)\s+(\d{3,4})\b",
            c,
        )
        if not m:
            return
        xs = [
            w[4]
            for w in folha.get_text("words")
            if w[0] > folha.rect.width * 0.77
            and 0.21 < w[1] / folha.rect.height < 0.32
            and re.fullmatch(r"\d{3,4}", w[4])
        ]
        if xs.count(m[1]) != 1:
            return
        a["edicao"] = m[1]
        a["origem_edicao"] = "Número na faixa do ano de circulação"
        for h in a["achados"]:
            if h.get("pagina"):
                continue
            j = h["pagina_pdf"]
            t = curta(normal(doc[j - 1].get_text()[:180]))
            n = re.search(r"\bpag\.?\s+(\d{1,3})\b", t)
            if n and int(n[1]) == j:
                h["pagina"] = j
        salvar(p, a)


def conferir_colunas(cache, p, a):
    # Algumas edições da ALE codificam a coluna direita antes da esquerda.
    # Só reconsiderar o cabeçalho quando o próprio bloco alcança o artigo inicial.
    pdf = cache / "ale" / (p.stem + ".pdf")
    if not pdf.is_file():
        return
    alterou = False
    for h in a["achados"]:
        if h["natureza"] != "Cabeçalho a revisar" or h.get("colunas_conferidas"):
            continue
        with fitz.open(pdf) as doc:
            pag = doc[h["pagina_pdf"] - 1]
            blocos = sorted(
                pag.get_text("blocks"),
                key=lambda b: (b[0] > pag.rect.width * 0.5, b[1], b[0]),
            )
            t = normal("\n".join(b[4] for b in blocos))
            h["colunas_conferidas"] = True
            alterou = True
            for m in CAB.finditer(t):
                if (
                    m[2].replace(".", "") != str(h["numero"])
                    or data(m.groups()[3:]) != h["data_ato"]
                ):
                    continue
                if ("complementar" in m[1]) != (h["serie"] == "lc") or "lei" not in m[
                    1
                ]:
                    continue
                a1 = curta(CAB.split(t[m.end() :], maxsplit=1)[0])[:1800]
                if re.search(
                    "partes? vetad|dispositivos? vetad|trechos? vetad|partes? da lei",
                    a1[:245],
                ):
                    continue
                if re.search(r"\bart\.?\s*1[º°o ]", a1) and re.search(
                    "presidente da assembleia|promulg|faz saber|faco saber", a1
                ):
                    h["natureza"] = "Texto do ato"
                    h["leitura"] = "Ordem visual das colunas"
    if alterou:
        salvar(p, a)
