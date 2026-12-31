"""Identificação de cabeçalhos em diários. Citação em texto corrido não fecha uma pendência."""

import hashlib, unicodedata, subprocess, os
from datetime import date
from coleta import *
import fitz

MESES = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
RXMES = "(" + "|".join(MESES) + ")"
DATA = r"(\d{1,2})\s*(?:o|º|°)?\s*(?:de\s*)?" + RXMES + r"\s*(?:de\s*)?((?:19|20)\d\d)"
CAB = re.compile(
    r'(?m)^[ \t"”“*]*(lei(?:\s+complementar|\s+ordinaria)?|decreto)\s*(?:estadual\s*)?(?:de\s+)?n[.\sº°o°:’\'°-]*([\d.]{1,8})\s*(?:[-–—]\s*([ep]))?\s*[,.-]?\s*(?:de\s*)?'
    + DATA
)


def normal(t):
    return "".join(
        x
        for x in unicodedata.normalize(
            "NFD",
            t.lower().replace("\xad", "").replace("\u200b", " ").replace("\xa0", " "),
        )
        if not unicodedata.combining(x)
    )


def curta(s):
    return " ".join(s.split())


def data(g):
    try:
        return date(int(g[2]), MESES.index(g[1]) + 1, int(g[0])).isoformat()
    except (ValueError, TypeError):
        return ""


def classe(t):
    for exp, n in [
        (
            r"(?:promocao (?:de |a |da )|reserva remunerada|licenciamento do servico|transfere integrante|nomear|exonerar|designar|tornar sem efeito a nomeacao|dispensar|conceder .{0,55}(?:ferias|licenca|diarias)|autorizar .{0,35}(?:viagem|afastamento)|(?:prorrog|interromp).{1,30}ferias)",
            "Pessoal",
        ),
        (
            r"abre .{0,90}credito|credito (?:suplementar|especial|extraordinario)|quadro de detalhamento da despesa",
            "Crédito orçamentário",
        ),
        (r"regulamenta|regulamento|regulacao", "Regulamentação"),
        (r"icms|tributari|ipva", "Tributário"),
        (r"orcament|programacao financeira", "Execução orçamentária"),
        (r"calamidade|emergencia", "Emergência"),
        (r"estrutura|cargos", "Estrutura"),
        (r"ponto facultativo|feriado", "Calendário"),
        (r"dispoe|institui|estabelece|altera", "Possível norma geral"),
    ]:
        if re.search(exp, normal(t)):
            return n
    return "A classificar"


def ocr(p):
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    pic = p.get_pixmap(dpi=185, colorspace=fitz.csGRAY)
    return subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "por", "--psm", "6"],
        input=pic.tobytes("png"),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        check=True,
        timeout=60,
    ).stdout.decode(errors="replace")


def examinar(arq, veiculo, alvos, quantos=0, numeros_fiscais=()):
    resultado = []
    ocrpag = []
    escaneadas = []
    edi = ""
    d_capa = ""
    hits = []
    with fitz.open(arq) as doc:
        for j, p in enumerate(doc):
            if p.rect.width * p.rect.height > 2400000:
                continue
            texto = p.get_text()
            if len(texto.strip()) < 120:
                escaneadas.append(j + 1)
                if len(ocrpag) < quantos:
                    try:
                        texto = ocr(p)
                        ocrpag.append(j + 1)
                    except Exception:
                        quantos = 0
            t = re.sub(r"(?<=\d)\.[ \t]+(?=\d{3}\b)", ".", normal(texto))
            cab = curta(t[:1250])
            if j == 0 or (j <= 2 and not (edi and d_capa)):
                a = re.search(
                    r"(?:edicao|\bed\.)\s*(?:n[º°o.: ]*)?\s*([0-9]{1,2}\.?[0-9]{2,3}[a-z]?)\b",
                    cab,
                )
                if not a:
                    a = re.search(r"diario oficial n[º°.: ]+(\d{3,4})\b", cab[:220])
                if not a:
                    a = re.search(
                        r"(?:paginas |executivo )(\d{3,4}) boa vista", cab[:320]
                    )
                if a and not edi:
                    edi = a[1].replace(".", "")
                m = re.search(DATA, cab[:800])
                if (
                    m
                    and not d_capa
                    and (
                        "boa vista" in cab[: m.start()] or "edicao" in cab[: m.start()]
                    )
                ):
                    d_capa = data(m.groups())
            numimp = (
                re.search(r"^\s*(\d{1,4})\s*\n\s*boa vista", t)
                if veiculo == "ale"
                else re.search(r"pagina\s+(\d{1,4})\b", cab[:180])
            )
            if not numimp and veiculo == "doe":
                numimp = re.search(r"boa vista[^\n]{1,75}\n\s*(\d{1,4})\s*\n", t[:180])
            if not numimp and veiculo == "doe":
                numimp = re.search(
                    r"\b(\d{1,3}) diario oficial n", cab[:165]
                ) or re.search(r"pag\.\s*(\d{1,3})\b", cab[:165])
            for m in CAB.finditer(t):
                esp, num, suf, *g = m.groups()
                if not num.strip(".") or suf == "p":
                    continue
                serie = (
                    "E"
                    if esp == "decreto"
                    else ("lc" if "complementar" in esp else "lei")
                )
                sem_sufixo = serie == "E" and not suf
                if serie != "E" and suf:
                    continue
                if sem_sufixo and not (
                    veiculo == "doe" and int(num.replace(".", "")) in numeros_fiscais
                ):
                    continue
                n = int(num.replace(".", ""))
                if (serie, n) not in alvos:
                    continue
                dat = data(g)
                if not dat:
                    continue
                corpo = curta(CAB.split(t[m.end() : m.end() + 2300], maxsplit=1)[0])
                trecho = curta(t[max(0, m.start() - 52) : m.start()])
                parte = bool(
                    re.search(
                        r"partes? vetad|dispositivos? vetad|trechos? vetad", corpo[:270]
                    )
                )
                rep = bool(re.search("republica|retifica|errata", trecho))
                forma = bool(
                    re.search(
                        r"\bart\.?\s*1\b|\bart\.?\s*1[º°o]|faz saber|faco saber|promulgo|\bdecreta\b|\bresolve\b|o governador|o presidente da assembleia",
                        corpo,
                    )
                )
                if re.search(
                    r"\b(?:altera|revoga|disposto na|nos termos da|projeto de|conforme a|regulamenta a|dispositivos da)$",
                    trecho,
                ):
                    forma = False
                if (
                    not forma
                    and j + 1 < len(doc)
                    and len(corpo) < 720
                    and not CAB.search(t[m.end() :])
                ):
                    cont = curta(normal(doc[j + 1].get_text()[:1000]))
                    if re.search(
                        "faco saber|faz saber|promulgo|o governador do estado",
                        cont[:580],
                    ) and not CAB.search(cont[:400]):
                        forma = True
                c = classe(corpo[:710]) if serie == "E" else ""
                if re.search(
                    r"resolve\s*:?\s*(?:art\.?\s*1[º°o]?\s*)?(?:nomear|designar|exonerar|conceder|dispensar|autorizar o afastamento)",
                    corpo[:1300],
                ):
                    c = "Pessoal"
                obs = (
                    "Sufixo ausente no diário"
                    if sem_sufixo
                    else "Parte vetada"
                    if parte
                    else "Republicação ou retificação"
                    if rep
                    else "Texto do ato"
                    if forma
                    else "Cabeçalho a revisar"
                )
                # O número de série e a data ficam separados do conteúdo pessoal do ato.
                sumario = ""
                if serie == "E" and c != "Pessoal":
                    inic = re.split(
                        r"\bo governador|\ba governadora|\bresolve|\bdecreta\b|\bconsiderando|\bo vice-governador",
                        corpo,
                    )[0].strip(' .,;-"“”')
                    if (
                        len(inic) > 18
                        and "suplementacao" not in inic
                        and not re.search(r"\bcpf|matricula|\d{3}\.\d{3}", inic)
                    ):
                        sumario = inic[:230]
                resultado.append(
                    dict(
                        serie=serie,
                        numero=n,
                        data_ato=dat,
                        pagina_pdf=j + 1,
                        pagina=int(numimp[1]) if numimp else None,
                        natureza=obs,
                        classe=c,
                        sumario=sumario,
                        ocr=j + 1 in ocrpag,
                    )
                )
        return dict(
            achados=resultado,
            edicao=edi,
            data_capa=d_capa,
            paginas=len(doc),
            ocr=ocrpag,
            sem_texto=escaneadas,
            sha256=hashlib.sha256(arq.read_bytes()).hexdigest(),
        )


def digitalizar(cache, base, usar_ocr=0):
    alvos = {(x["serie"], x["numero"]) for x in base}
    assinatura = hashlib.sha256(
        ("v5" + str(sorted(str(k) for k in alvos))).encode()
    ).hexdigest()[:10]
    # Não descarta resultados de OCR já verificados.
    for v in ("ale", "doe"):
        for p in sorted((cache / v).glob("*.pdf")):
            out = cache / "leitura" / v / (p.stem + ".json")
            anterior = ler(out, {})
            if (
                anterior.get("escopo") == assinatura
                and anterior.get("bytes") == p.stat().st_size
                and (
                    not usar_ocr
                    or len(anterior["ocr"]) >= min(usar_ocr, len(anterior["sem_texto"]))
                )
            ):
                continue
            try:
                d = examinar(
                    p,
                    v,
                    alvos,
                    usar_ocr,
                    {
                        int(f.stem)
                        for f in (cache / "fiscal").glob("*")
                        if f.stem.isdigit()
                    },
                )
                d.update(escopo=assinatura, bytes=p.stat().st_size)
                if len(d["ocr"]) < len(anterior.get("ocr", [])) and d[
                    "sha256"
                ] == anterior.get("sha256"):
                    d["ocr"] = anterior["ocr"]
                    d["achados"] += [
                        h
                        for h in anterior["achados"]
                        if h["ocr"] and h not in d["achados"]
                    ]
                salvar(out, d)
            except Exception as e:
                print("Falha de leitura", p.name, str(e)[:100])
