"""Reconciliação de séries numéricas estaduais. Não altera a base do ementário."""

from fontes import *
from publico import secundarias
from collections import Counter
from datetime import timedelta
import csv, io

ROOT = Path(__file__).resolve().parent
PORTAL = "https://diarios-rr.pages.dev/numeracao.json"
ROT = {"lei": "Lei ordinária", "lc": "Lei complementar", "E": "Decreto -E"}
CAMPOS = "tipo numero ano data_ato assunto veiculo data_publicacao pagina link observacao".split()


def idato(t, n):
    return t + "-" + str(n)


def cod(r):
    return (r["serie"], r["numero"])


def titulo(k):
    t, n = k
    return (
        {"lei": "Lei", "lc": "LC", "E": "Decreto"}[t]
        + " "
        + (f"{n:,}".replace(",", ".") if isinstance(n, int) else n)
        + ("-E" if t == "E" else "")
    )


def dias(a, b):
    try:
        return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
    except (TypeError, ValueError):
        return 999999


def limp(s):
    return re.sub(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", "[oculto]", curta(s or ""))


def topicos(s):
    base = normal(s)
    temas = {
        "Orçamento": "orcament|dotacao|credito adicional",
        "Tributos": "icms|tribut|fiscal|ipva",
        "Administração": "administr|poder executivo|servidor|cargo",
        "Educação": "ensino|educa|escola",
        "Saúde": "saude|hospital|medic|vacina",
        "Esporte e juventude": "esport|juventude|desporto",
        "Proteção social": "crianca|adolescente|deficiencia|social|idoso",
        "Transportes": "transporte|rodovi|transito",
        "Segurança": "seguranca|policia|bombeiro",
        "Meio ambiente": "ambienta|floresta|residuos",
        "Economia": "empres|comerc|producao|cooperativ",
        "Habitação": "habitacao|moradia|habitacional",
    }
    return [k for k, v in temas.items() if re.search(v, base)]


def palavras(s):
    ban = set(
        "para pelo pela sobre como esta outras outras disposicoes providencias dispoe roraima estado estadual institui decreto altera estabelece outros especifica janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro ambito cento termos complementar concede seja referido aprova seguinte dispõem".split()
    )
    return list(
        dict.fromkeys(
            w for w in re.findall(r"[a-zá-úç]{4,}", s.lower()) if normal(w) not in ban
        )
    )[:9]


def relacoes(s):
    pares = defaultdict(list)
    for k, x in s.items():
        txt = normal(x.get("ementa") or "")
        for m in re.finditer(
            r"\b(lei complementar|lei|decreto)\s+(?:estadual\s+)?(?:n[ºo.° ]{0,6})?(\d{1,3}(?:\.\d{3})|\d{1,5})\b(?![.-]\d)([^,;]{0,7},?\s*(?:de\s+)?(?:\d{1,2}\s+de\s+\w+\s+de\s+)?(?:19|20)\d\d)?",
            txt,
        ):
            b = (
                {"lei complementar": "lc", "lei": "lei", "decreto": "E"}[m[1]],
                int(m[2].replace(".", "")),
            )
            if b == k or b not in s or s[b]["ano"] > x["ano"]:
                continue
            if m[3] and str(s[b]["ano"]) != m[3][-4:]:
                continue
            a = re.findall(
                "regulamenta|revoga|altera|acrescenta|modifica|prorroga",
                txt[max(0, m.start() - 75) : m.start()],
            )
            v = a[-1] if a else "cita"
            for orig, dest, verbo in [(k, b, v), (b, k, "referida por")]:
                texto = f"{verbo} {titulo(dest)}/{s[dest]['ano']}"
                if texto not in pares[orig]:
                    pares[orig].append(texto)
    return pares


def periodos(cache):
    dates = defaultdict(list)
    byid = {}
    for p in sorted((cache / "mes").glob("*.json")) + sorted(
        (cache / "busca").glob("*.json")
    ):
        for a in ler(p).get("data", []):
            url = ALE + "/" + str(int(a["id"])) + "/pdf"
            if a.get("url") != url:
                continue
            val = dict(
                veiculo="ALE",
                edicao=str(a["edicao"]),
                publicacao=a["data_publicacao"],
                url=url,
            )
            if str(a["id"]) not in byid:
                dates[a["data_publicacao"]].append(val)
            byid[str(a["id"])] = val
    return dates, byid


def indices(cache, byid):
    res = defaultdict(list)
    dindex = {}
    for v in ("ale", "doe"):
        for p in sorted((cache / "leitura" / v).glob("*.json")):
            a = ler(p)
            if v == "ale":
                if p.stem not in byid:
                    continue
                conferir_colunas(cache, p, a)
                r = byid[p.stem].copy()
            else:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem):
                    continue
                capa_antiga(cache, p, a)
                r = dict(
                    veiculo="DOE",
                    edicao=a["edicao"],
                    publicacao=p.stem,
                    url=doe(p.stem),
                )
                dindex[p.stem] = r
            for h in a["achados"]:
                if not isinstance(h["numero"], int):
                    continue
                diff = []
                if a["edicao"] and r["edicao"] != a["edicao"]:
                    diff.append("Edição da capa difere do índice")
                if a["data_capa"] and a["data_capa"] != r["publicacao"]:
                    diff.append("Data da capa difere do índice")
                if h["data_ato"] > r["publicacao"]:
                    diff.append("Ato posterior à publicação")
                res[cod(h)].append(
                    {
                        **r,
                        **h,
                        "avisos": diff,
                        "capa": a["data_capa"],
                        "sha256": a["sha256"],
                    }
                )
    return res, dindex


def reunir(cache, adicionais=True):
    s = catalogo(ler(cache / "sapl.json"))
    b = ler(ROOT / "lista.json")
    portal = ler(cache / "portal.json", {})
    ind = indice_fazenda(cache)
    original = {cod(x): x for x in b}
    lac = {cod(x): x for x in portal.get("lacunas", []) if x["serie"] in ROT}
    grupos = {k: "Extrato" for k in original}
    if adicionais:
        for k, x in lac.items():
            grupos.setdefault(k, "Outras lacunas")
        for k, x in s.items():
            grupos.setdefault(
                k, "Histórico até 1997" if x["ano"] < 1998 else "Catálogo SAPL"
            )
        for n, xx in ind.items():
            if any(z["ano"] >= 1991 for z in xx):
                grupos.setdefault(("E", n), "Catálogo SEFAZ")
    datas, ids = periodos(cache)
    occ, dfiles = indices(cache, ids)
    fiscal = memoria_fiscal(cache)
    links = relacoes(s)
    avulsas = ler(ROOT / "leis.json")
    sec = {**secundarias(cache), **ler(ROOT / "referencias.json")}
    saida = []
    conv = defaultdict(list)
    for k, grupo in grupos.items():
        se, n = k
        src = original.get(k, lac.get(k, {}))
        sap = s.get(k, {})
        ano = src.get("ano")
        cit = src.get("citacoes", [])
        raw = src.get("entre", [])
        sf = [
            f
            for f in ind.get(n, [])
            if se == "E" and f["ano"] >= 1991 and (not ano or f["ano"] == ano)
        ]
        meta = fiscal.get(n, {}) if sf else {}
        ref = sec.get(str(n)) if se == "E" else None
        extra = avulsas.get(str(n), {}) if se == "lei" else {}
        veic = oficial(sap) if sap else "DOE" if meta.get("edicao") else ""
        dt = sap.get("data") or meta.get("data_ato", "") or extra.get("data", "")
        dp = sap.get("data_publicacao") or meta.get("publicacao", "")
        anobase = sap.get("ano") or ano or (sf[0]["ano"] if sf else 0)
        alertas = []
        if sap and ano and ano != sap["ano"]:
            alertas.append("Ano estimado difere do SAPL")
        if dt and dp and dt > dp:
            alertas.append("A data de publicação informada antecede o ato")
        ficha = (
            SAPL + "/norma/" + str(sap["id"]) + "?display"
            if sap
            else sf[0]["url"]
            if sf
            else extra.get("ficha", "")
        )
        achados = sorted(
            occ.get(k, []),
            key=lambda a: (
                a["natureza"] != "Texto do ato",
                bool(a["avisos"]),
                a["data_ato"] != dt,
                a["publicacao"] != dp,
                a["publicacao"],
                a["pagina_pdf"],
            ),
        )
        achados = [a for a in achados if abs(int(a["data_ato"][:4]) - anobase) <= 1]
        a = achados[0] if achados else {}
        if a:
            if dt and a["data_ato"] != dt:
                alertas.append("A data no cabeçalho difere do cadastro")
            if dp and dp != a["publicacao"]:
                alertas.append("A publicação encontrada tem outra data")
            if veic and veic != a["veiculo"]:
                alertas.append("Veículo diferente da ficha")
            if a["natureza"] != "Texto do ato":
                alertas.append(a["natureza"])
            if a["ocr"]:
                alertas.append("Reconhecimento por OCR")
            if not a.get("capa"):
                alertas.append("Conferir data na capa")
            if a.get("pagina") and a["pagina"] != a["pagina_pdf"]:
                alertas.append("Paginação impressa diferente do PDF")
            if meta.get("edicao") and a["edicao"] and meta["edicao"] != a["edicao"]:
                alertas.append("Número de edição divergente")
            alertas.extend(a["avisos"])
            if (
                not dt
                and ano
                and (
                    a["data_ato"][:4] != str(ano)
                    or (raw and min(dias(a["data_ato"], x) for x in raw) > 32)
                )
            ):
                alertas.append("Data fora da estimativa")
        op = (
            datas.get(dp, [])
            if veic == "ALE"
            else [dfiles[dp]]
            if dp in dfiles and veic == "DOE"
            else []
        )
        candidato = op[0] if len(op) == 1 else {}
        v = a.get("veiculo", veic)
        dpub = a.get("publicacao", dp)
        ed = a.get("edicao") or (meta.get("edicao", "") if dp == dpub else "")
        pagina = a.get("pagina")
        pagina_pdf = a.get("pagina_pdf")
        if a and not ed:
            alertas.append("Falta identificar a edição")
        if a and not pagina:
            alertas.append("Conferir página impressa")
        if a and dias(a["data_ato"], dpub) > 190:
            alertas.append("Conferir intervalo entre ato e publicação")
        if k == ("E", 18238) and not a:
            alertas.append(
                "A SEFAZ indica 31/12. A edição de 31/12 traz cabeçalho de 30/12."
            )
        if (
            k == ("E", 7507)
            and a.get("sha256")
            == "a79520c53bff752db5dbd040ff1ddaa27daa4848c8d6bec35ec9b3434e0de998"
            and a.get("pagina") == 2
            and ed == "458"
            and dpub == "2006-11-17"
            and a.get("data_ato") == "2006-11-09"
        ):
            # Texto conferido nas páginas 2 e 3 da cópia identificada. Outra versão exige nova revisão.
            alertas = [i for i in alertas if i != "Cabeçalho a revisar"]
            a["natureza"] = "Texto do ato conferido nas páginas 2 e 3"
        if a and not alertas:
            estado = "Texto localizado"
        elif alertas:
            estado = "Revisar"
        elif meta.get("edicao"):
            estado = "Referência oficial"
        elif sap or sf or extra:
            estado = "Ficha oficial"
        elif cit or ref:
            estado = "Indício"
        else:
            estado = "Sem evidência"
        classe = (
            a.get("classe") or ("Tributário" if sf else "A classificar")
            if se == "E"
            else ROT[se]
        )
        ementa = limp(sap.get("ementa") or extra.get("assunto"))
        if not ementa and sf:
            ementa = sf[0]["nome"].rsplit(".", 1)[0]
        if not ementa and a.get("sumario"):
            ementa = a["sumario"].capitalize()
        if se == "E" and sf and classe in ("A classificar", "Possível norma geral"):
            classe = "Tributário"
        if k == ("E", 20446):
            classe = "Estrutura"
            ementa = "Aprova o regimento interno de conselho diretor. Conferir o texto na publicação."
        if k == ("E", 35766):
            ementa = "Regulamenta a concessão de subsídio no Programa Estadual de Habitação Aqui Tem Morar Melhor."
        if k == ("E", 22349):
            ementa = "Altera o Regulamento do ICMS aprovado pelo Decreto nº 4.335-E, de 3 de agosto de 2001."
        if k == ("E", 34755):
            ementa = "Institui regime especial de simplificação da emissão de documentos fiscais."
        if k == ("E", 18238):
            ementa = "Altera o Decreto nº 16.612-E/2014, referente ao Regulamento do ICMS de Roraima."
        if k == ("E", 7507):
            ementa = "Trata da não exigência de créditos de ICMS sobre prestações de serviços de comunicação."
        if k == ("E", 10333):
            ementa = "Regulamenta o tratamento favorecido, diferenciado e simplificado para microempresas e empresas de pequeno porte."
            classe = "Regulamentação"
        if k == ("E", 7300):
            ementa = "Regulamenta a concessão de parcelamento nos termos do Convênio ICMS 74/06."
            classe = "Regulamentação"
        if se == "E" and a and k in original:
            if n in (
                39278,
                32174,
                30358,
                31000,
                31332,
                31340,
                28352,
                28356,
                28497,
                29681,
                26660,
                26699,
                26807,
                26818,
                27320,
                27321,
                27322,
                27327,
                27729,
                28040,
                28041,
                24749,
                25605,
                25617,
                26245,
                26246,
                26247,
                26248,
                23005,
                23993,
                21000,
                22182,
                22183,
                22184,
                22185,
                18840,
                16615,
            ):
                classe = "Pessoal"
            if n in (27673, 26261, 26262, 13520):
                classe = "Honraria"
            if n in (39525, 29901, 27670):
                classe = "Comissão"
            if n == 29901:
                ementa = "Prorroga o prazo e altera a composição da comissão que estuda a regulamentação da Lei Federal nº 13.967/2019."
            if n == 25838:
                classe = "Competência administrativa"
            if n == 29545:
                ementa = "Regulamenta em Roraima as ações emergenciais para o setor cultural previstas na Lei Federal nº 14.017/2020."
                links[k].append("regulamenta a Lei Federal 14.017/2020")
            if n == 29007:
                ementa = "Altera o Regulamento de Uniformes e Insígnias da Polícia Militar de Roraima."
                links[k].append("altera o Decreto 8.537-E/2007")
            if n in (8406, 18842):
                ementa = "Altera o Regulamento do ICMS de Roraima."
                links[k].append("altera o Decreto 4.335-E/2001")
        if classe == "Pessoal":
            ementa = "Ato de pessoal. Conferir o assunto no diário."
        if k == ("E", 35766):
            links[k].append("regulamenta benefício previsto na Lei 1.823/2023")
        if k == ("lei", 1823):
            links[k].append("regulamentação pelo Decreto 35.766-E/2024")
        if k == ("lei", 2327):
            links[k].append(
                "regulamentada pelo Decreto 40.928-E/2026 (DOE 5.192, p. 79)"
            )
        if k == ("E", 6856):
            links[k].append(
                "A SEFAZ identifica 6.856-E. O cabeçalho do DOE omite o sufixo."
            )
        if k == ("E", 7507):
            links[k].append("alterado pelo Decreto 7.544-E/2006 (referência da SEFAZ)")
        if k == ("E", 22349):
            links[k].append("altera o Decreto 4.335-E/2001")
        if k == ("E", 28684):
            links[k].append("altera o Decreto 28.405-E/2020")
        if sap.get("observacao") and re.search(
            r"revog|alter|regulament", normal(sap["observacao"])
        ):
            links[k].append(limp(sap["observacao"])[:300])
        tr = topicos(ementa)
        if sf and "Tributos" not in tr:
            tr.append("Tributos")
        st = (
            lac[k]["situacao"]
            if k in lac
            else "ausente_da_lista_atual"
            if k in original
            else "referencia"
        )
        row = dict(
            id=idato(*k),
            grupo=grupo,
            ato=titulo(k),
            tipo=ROT[se],
            serie=se,
            numero=n,
            ano=anobase,
            ano_estimado=ano,
            entre=raw,
            folha=src.get("pdf"),
            portal=st,
            externa_atual=lac.get(k, {}).get("fonte_externa") or None,
            estado=estado,
            classe=classe,
            orgao="Poder Executivo de Roraima" if se == "E" else "Estado de Roraima",
            temas=tr,
            palavras=palavras(ementa),
            ementa=ementa,
            origem_ementa="Resumo da pesquisa"
            if se == "E"
            and n
            in (
                20446,
                35766,
                22349,
                34755,
                18238,
                7507,
                10333,
                7300,
                29901,
                29545,
                29007,
                8406,
                18842,
            )
            else "Classificação"
            if classe == "Pessoal"
            else "SAPL"
            if sap
            else "Arquivo da SEFAZ"
            if sf
            else "Resumo da pesquisa"
            if extra
            else "Leitura automática"
            if ementa
            else "",
            data_ato=a.get("data_ato", dt),
            data_cadastro=dt,
            veiculo=v,
            publicacao=dpub,
            edicao=ed,
            pagina=pagina,
            pagina_pdf=pagina_pdf,
            link=a["url"] + "#page=" + str(pagina_pdf) if a else "",
            ficha=ficha,
            integra=integral(sap) if sap else "",
            sapl_id=sap.get("id"),
            arquivo_sapl=bool(
                sap and (cache / "sapl" / (str(sap["id"]) + ".pdf")).exists()
            ),
            veiculo_cadastro=veic,
            publicacao_cadastro=dp,
            pagina_cadastro=sap.get("pagina_inicio_publicacao") or None,
            edicao_candidata=candidato.get("edicao", "") if not a else "",
            candidatos=op if not a else [],
            citacoes=cit,
            ocorrencias=achados,
            relacoes=links.get(k, []),
            alertas=list(dict.fromkeys(alertas)),
            referencia_publica=ref,
            sefaz=meta,
            indice_sefaz=sf[0]["indice"] if sf else "",
        )
        saida.append(row)
    return saida


def csv_bytes(linhas, campos):
    f = io.StringIO(newline="")
    w = csv.writer(f, delimiter=";")
    w.writerow(campos)
    for r in linhas:
        vals = []
        for k in campos:
            v = r.get(k, "")
            if isinstance(v, list):
                v = " | ".join(str(x) for x in v)
            if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
                v = "'" + v
            vals.append(v)
        w.writerow(vals)
    return f.getvalue().encode("utf-8-sig")


def gravar_mapa(cache, out):
    out.mkdir(exist_ok=True, parents=True)
    rows = reunir(cache)
    data_ref = datetime.now(timezone(timedelta(hours=-4))).date().isoformat()
    cab = {
        "gerado": data_ref,
        "versao": 1,
        "fonte": PORTAL,
        "acervo": {
            v: len(list((cache / v).glob("*.pdf")))
            for v in ("ale", "doe", "sapl", "fiscal")
        },
        "registros": rows,
    }
    sf = indice_fazenda(cache)
    trans = [
        dict(
            ano=x["ano"],
            numero=n,
            arquivo=x["nome"],
            fonte=x["url"],
            observacao="Verificar natureza estadual ou territorial. Sufixo não confirmado.",
        )
        for n, xx in sf.items()
        for x in xx
        if x["ano"] < 1991
    ]
    gravar(
        out / "transicao.csv",
        csv_bytes(trans, ["ano", "numero", "arquivo", "fonte", "observacao"]),
    )
    salvar(out / "mapa.json", cab)
    col = "id grupo ato tipo numero ano ano_estimado estado classe data_ato veiculo publicacao edicao pagina pagina_pdf link ficha integra ementa origem_ementa temas palavras relacoes alertas folha entre portal publicacao_cadastro veiculo_cadastro edicao_candidata arquivo_sapl".split()
    for nome, gr in [
        ("extrato", [x for x in rows if x["grupo"] == "Extrato"]),
        ("catalogo", rows),
    ]:
        gravar(out / (nome + ".csv"), csv_bytes(gr, col))
        if nome == "extrato":
            salvar(out / "extrato.json", gr)
    print(
        len(rows),
        "registros",
        Counter(r["estado"] for r in rows if r["grupo"] == "Extrato"),
    )
    dados = json.dumps(cab, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    modelo = ROOT / "painel.html"
    if modelo.exists():
        gravar(
            out / "Rastreador_RR.html",
            modelo.read_text("utf8").replace("/*DADOS*/null", dados).encode(),
        )
    return cab
