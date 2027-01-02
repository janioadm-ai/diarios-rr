"""Monta o EMENTÁRIO DE NORMAS (ementario.sqlite) a partir dos bancos anuais já com atos.

Uma linha por norma (leis, decretos regulamentares/tributários/de calamidade, portarias normativas,
resoluções, instruções normativas e deliberações), em ordem cronológica, com:
título no estilo do SAPL, número, ementa, órgão, data do ato, publicação (DOE nº, data, página, link),
texto integral e RELACIONAMENTOS lidos da ementa (Altera / Revoga / Regulamenta ... e o inverso:
"Alterado(a) por ...").
"""
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from atos import EMENTARIO, _um_algarismo  # noqa: E402

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro"]
NOME_TIPO = {"Lei ordinária": "Lei Ordinária", "Lei complementar": "Lei Complementar",
             "Decreto regulamentar / normativo": "Decreto", "Decreto tributário / fiscal": "Decreto",
             "Decreto de calamidade / emergência": "Decreto", "Portaria normativa": "Portaria",
             "Decreto orçamentário (créditos)": "Decreto", "Decreto de imóveis / desapropriação": "Decreto",
             "Decreto de ponto facultativo / feriado": "Decreto",
             "Resolução": "Resolução", "Instrução normativa": "Instrução Normativa", "Deliberação": "Deliberação"}
# espécie usada para casar referências ("Decreto nº 26.695-E" -> família "decreto")
FAMILIA = {"Lei Ordinária": "lei", "Lei Complementar": "lc", "Decreto": "decreto", "Portaria": "portaria",
           "Resolução": "resolucao", "Instrução Normativa": "in", "Deliberação": "deliberacao"}

ESQUEMA = """
PRAGMA page_size = 4096;
CREATE TABLE normas (
    id INTEGER PRIMARY KEY,      -- ordem cronológica (data do ato)
    ano INTEGER, tipo TEXT, titulo TEXT, numero TEXT, numero_base INTEGER,
    data_ato TEXT, data_pub TEXT, ementa TEXT, orgao TEXT,
    edicao TEXT, pagina INTEGER, url_original TEXT, url_copia TEXT,
    republicacoes TEXT,          -- JSON: outras publicações do mesmo ato (republicação, retificação)
    veiculo TEXT,                -- só nos externos (config/publicacoes_externas.csv): onde a ficha diz que saiu; NULL = lida no DOE
    observacao TEXT,             -- ex.: "Promulgada pelo Presidente da ALE após veto rejeitado"
    situacao TEXT,               -- só externos: fora_do_doe | no_doe | anterior_ao_acervo | publicacao_nao_informada
    esfera TEXT,                 -- NULL = ato do Estado; "municipal" ou "federal" = ato de outro ente publicado no DOE
    homonima INTEGER             -- 1 = há outra norma com o mesmo número e ano: o endereço fixo dela leva também o dia e o mês
);
CREATE INDEX ix_n_tipo ON normas(tipo, id);
CREATE INDEX ix_n_numero ON normas(numero_base);
CREATE INDEX ix_n_ano ON normas(ano, id);
CREATE INDEX ix_n_data_ato ON normas(data_ato);
CREATE INDEX ix_n_data_pub ON normas(data_pub);
CREATE TABLE textos (id INTEGER PRIMARY KEY, texto TEXT);
CREATE TABLE relacoes (origem INTEGER, destino INTEGER, verbo TEXT, referencia TEXT);
CREATE INDEX ix_r_origem ON relacoes(origem);
CREATE INDEX ix_r_destino ON relacoes(destino);
CREATE VIRTUAL TABLE normas_busca USING fts5(
    titulo, ementa, content='normas', content_rowid='id', tokenize="unicode61 remove_diacritics 2"
);
"""

RX_REF = re.compile(
    r"(?P<esp>Lei\s+Complementar|Lei|Decreto|Portaria|Resolu[çc][ãa]o|Instru[çc][ãa]o\s+Normativa|Delibera[çc][ãa]o)"
    r"(?:\s+(?:Estadual|Federal|Conjunta|Governamental))?\s*n?\s*[º°o.]*\s*\.?\s*"
    r"(?P<num>\d[\d.]*(?:\s*[-–]\s*[A-Z]{1,2}\b)?)"
    r"(?P<resto>[^,;)]{0,40}?)"
    r"(?:,?\s*de\s+(?P<data>\d{1,2}[º°o]?\s+de\s+[A-Za-zçÇ]+\s+de\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4}))?", re.I)
RX_VERBO = re.compile(r"\b(revoga|altera|alteram|regulamenta|acrescenta|acrescentam|d[áa]\s+nova\s+reda[çc][ãa]o|"
                      r"prorroga|suspende|consolida|complementa|modifica|torna\s+sem\s+efeito|convalida|ratifica)", re.I)
VERBO_ROTULO = {"revoga": "Revoga", "altera": "Altera", "alteram": "Altera", "regulamenta": "Regulamenta",
                "acrescenta": "Altera", "acrescentam": "Altera", "da nova redacao": "Altera", "prorroga": "Prorroga",
                "suspende": "Suspende", "consolida": "Consolida", "complementa": "Complementa",
                "modifica": "Altera", "torna sem efeito": "Torna sem efeito", "convalida": "Convalida",
                "ratifica": "Ratifica"}


# O Diário do Estado também publica leis e decretos de municípios e já republicou lei federal. Quem assina aparece no
# começo do ato ("A PREFEITA MUNICIPAL DE BONFIM/RR, faço saber..."). Vale a PRIMEIRA fórmula: o nome do Governador
# reaparece no expediente do diário, e a ementa de um decreto do Estado pode citar um prefeito.
RX_ESTADO = re.compile(r"^\W*[OA0]?\s*G\s?O\s?V\s?E\s?R\s?N\s?A\s?D\s?O\s?R\s?A?\s+D", re.I | re.M)
RX_MUNICIPIO = re.compile(r"^\W*(?:[OA0]\s+PREFEIT[OA]\b|PREFEIT[OA]\s+MUNICIPAL\b|(?:[OA0]\s+)?C[ÂA]MARA\s+MUNICIPAL\b)",
                          re.I | re.M)
RX_UNIAO = re.compile(r"Presidente\s+da\s+Rep[úu]blica[\s\S]{0,300}Congresso\s+Nacional", re.I)

# "LEI N.º 377" lido por imagem como "LEI N.2 377" ou "LEI N.11 380": o "º" virou algarismo. Só vale até 2014, quando
# as leis do Estado ainda tinham três algarismos (a nº 1.000 é de 2015).
RX_ORDINAL_LIDO_COMO_NUMERO = re.compile(r"^LEI\s+N\.\s?\d{1,2}\s+(\d{3})\s+DE\b", re.I)

# --- limpeza da ementa: o que gruda nela quando o diário tem duas colunas ou muda de página
_MES = "JANEIRO|FEVEREIRO|MAR[ÇC]O|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO"
# cabeçalho de página: "BOA VISTA, 27 DE DEZEMBRO DE 2016 Diário Oficial Nº. 2910 PÁG.9"
RX_PAGINA = re.compile(
    r"(?:Rua\s+Coronel\s+P[ií ì]nto,\s*210\s*-\s*Centro\s*-\s*69\.301-150\s*)?(?:Di[áa]rio\s+Oficial\s+(?=P[ÁA]G))?"
    r"(?:P[ÁA]G\.?\s*\d*\s*)?(?:(?:\w+|D\s?i\s?á\s?r\s?i\s?o)\s+Oficia[li]\s+)?"
    rf"BOA\s*VISTA,\s*\d{{1,2}}[º°]?\s+DE\s+(?:{_MES})\s+DE\s+\d{{4}}(?:\s*\d{{1,3}}(?=\s+Di[áa]rio))?"
    r"(?:\s*Di[áa]rio\s+Oficial(?:\s+N[º°o]\.?\s*\d+)?)?(?:\s*P[ÁA]G\.?\s*\d*)?")
# marca do cabeçalho novo do diário ("IMPRENSA OFICIAL 1944"), no começo ou no fim
RX_MARCA = re.compile(r"^(?:IMPRENSA\s+)?OFICIAL\s+(?=[A-ZÀ-Ý\d])|\s+(?:IMPRENSA\s+)?OFICIAL(?=(?:\s+1944)?$)")
# daqui em diante não é mais ementa: quem assina ou o expediente do diário
RX_FIM_EMENTA = re.compile(
    r"\s*(?:\b[OA0ÒÓ]\s+)?(?:\bO?GOVERNADORA?\s+D[OAE]\b|\bGOVERNO\s+DO\s+ESTADO\s+DE\s+RORAIMA|\bPRESIDENTE\s+DA\s+ASSEMBL[EÉ]IA|"
    r"\bPREFEIT[OA]\s+(?:MUNICIPAL|D[OE])\b|\bC[ÂA]MARA\s+MUNICIPAL,|"
    r"\bESTADO\s+DE\s+RORAIMA\s+(?:DI[ÁA]RIO\s+OFICIAL|SUELY\s+CAMPOS|FRANCISCO\s+DE\s+ASSIS)|\bE\s+S\s+T\s+A\s+D\s+O\b).*$", re.S)
# palavra com que uma ementa começa: "Dispõe sobre...", "Altera a Lei..."
_VERBO = ("abre|acrescenta|acresce|adota|afeta|altera|amplia|anula|aprova|assegura|autoriz[ao]|cancela|concede|confere|considera|consolida|"
          "constitui|convalida|convoca|corrige|credencia|cria|decreta|declara|declaração|define|delega|delegação|denomina|descentraliza|"
          "determina|disciplina|disp[õo]e|dá|estabelece|estende|estima|exige|extingue|fica|fixa|garante|homologa|inclui|incorpora|insere|"
          "institui|introduz|isenta|licencia|modifica|obriga|outorga|permite|prioriza|pro[íi]be|promove|prop[õo]e|prorroga|ratifica|reajusta|"
          "reconhece|reconvoca|reestrutura|regula|regulamentam?|regulamentado|republicação|rerratifica|restabelece|restitui|retifica|reverte|"
          "revigora|revoga|suprime|suspende|torna|transfere|transforma|veda|vincula|ofi?cializada")
RX_COMECO = re.compile(rf"^\W*(?:{_VERBO})r?\b", re.I)
RX_COMECO_ENTRE_ASPAS = re.compile(rf"^.{{1,260}}?[“\"]\s*(?=(?:{_VERBO})\b)", re.I | re.S)
# cabeçalho de outro ato no meio do texto (página em duas colunas): "DECRETO Nº 28.585-E DE 13 DE MARÇO DE 2020"
RX_OUTRO_ATO = re.compile(rf"(?:DECRETO|LEI|PORTARIA|RESOLU[ÇC][ÃA]O)\s[^a-z]{{3,40}}\sDE\s+\d{{1,2}}[º°]?\s+DE\s+(?:{_MES})")
# sinais de que já é o corpo do ato, e não a ementa
RX_CORPO = re.compile(r"\bArt\.?\s*\d+\s*[º°o]?\W+[A-ZÀ-Ý][a-zà-ÿ]|\bCONSIDERANDO\b|\bDECRETA\b|\bR\s?E\s?S\s?O\s?L\s?V\s?E\b|:\s+I\s*[-–]")
# assinatura ou expediente no lugar da ementa
RX_SEM_EMENTA = re.compile(r"\W*$|(?:Governador|Pal[áa]cio Senador|Secretári[ao]|ANTONIO DENARIUM\W*$|ESTADO DE RORAIMA\b)")
RX_ARTIGO_1 = re.compile(r"\bArt(?:igo)?\.?\s*1\s*[º°oª]?\W+(?=[A-ZÀ-Ý])[\s\S]{15,260}")
# sinal no meio da palavra, típico de página escaneada que o leitor não entendeu: "Ppirkbtfifpj íyli)ití«j", "pro\\ idências"
RX_BORRAO = re.compile(r"[A-Za-zÀ-ÿ][()«»^~{}\\|=]+[A-Za-zÀ-ÿ]|[«»^~{}\\|]")
# documento ou nome de pessoa (em maiúsculas): esse trecho do ato não vira ementa
RX_DOCUMENTO = re.compile(r"\bCPF\b|\bRG\b|matr[íi]cula", re.I)
RX_NOME = re.compile(r"\b[A-ZÀ-Ý]{2,}(?:\s+(?:D[AEO]S?\s+)?[A-ZÀ-Ý]{3,})+\b")
# palavra partida no fim da linha do diário: "provi- dências"
RX_PARTIDA = re.compile(r"([A-Za-zÀ-ÿ]{2,})- ([a-zà-ÿ]{2,})")
RX_PALAVRA = re.compile(r"[A-Za-zÀ-ÿ]+(?:-[A-Za-zÀ-ÿ]+)*")


def _sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).lower()


def _familia_ref(esp):
    e = _sem_acento(esp)
    if e.startswith("lei complementar"):
        return "lc"
    for k, v in (("lei", "lei"), ("decreto", "decreto"), ("portaria", "portaria"), ("resolucao", "resolucao"),
                 ("instrucao", "in"), ("deliberacao", "deliberacao")):
        if e.startswith(k):
            return v
    return None


def _ano_ref(data):
    if not data:
        return None
    m = re.search(r"(\d{4})$", data.strip()) or re.search(r"/(\d{2,4})$", data.strip())
    if not m:
        return None
    a = int(m.group(1))
    return a + 2000 if a < 100 and a < 50 else (a + 1900 if a < 100 else a)


def _titulo(tipo, numero, data_ato, cabecalho):
    nome = NOME_TIPO.get(tipo, tipo)
    if not numero and "(ilegível)" not in (cabecalho or ""):
        return cabecalho
    t = f"{nome} nº {numero or '(ilegível)'}"
    if data_ato:
        a, m, d = int(data_ato[:4]), int(data_ato[5:7]), int(data_ato[8:10])
        t += f", de {d:02d} de {MESES[m - 1]} de {a}"
    return t


def esfera(tipo, texto):
    """De quem é a lei ou o decreto: None = do Estado; "municipal" ou "federal" = de outro ente, publicado no DOE."""
    if not tipo.startswith(("Lei", "Decreto")):
        return None
    inicio = (texto or "")[:2500]
    estado, municipio = RX_ESTADO.search(inicio), RX_MUNICIPIO.search(inicio)
    if municipio and not (estado and estado.start() < municipio.start()):
        return "municipal"
    return "federal" if not estado and RX_UNIAO.search(inicio) else None


def limpar_ementa(ementa):
    """Tira da ementa o que é da página, e não dela: cabeçalho do diário, assinatura, expediente, aspas sem par."""
    e = re.sub(r"\s+", " ", re.sub(r"[\u0600-\u06ff]", "", ementa or "")).strip()  # há letra árabe solta no PDF de 08/10/2015
    e = re.sub(r"\s*\bVoltar ao topo\b", " ", RX_PAGINA.sub(" ", e)).strip()
    if RX_MARCA.search(e):
        e = re.sub(r"(?:^|\s)1944\b", "", RX_MARCA.sub("", e), count=1).strip()
    if (m := RX_FIM_EMENTA.search(e)) and (m.start() >= 20 or not m.start()):
        e = e[:m.start()].rstrip(" ,-–")
        if e and not re.search(r"(?:[.;!)”\"’']|provid[êe]ncias)$", e):
            e += "…"  # a frase foi interrompida pela página: avisa que falta o resto
    if not RX_COMECO.match(e) and (m := RX_COMECO_ENTRE_ASPAS.match(e)):  # texto da outra coluna antes das aspas da ementa
        e = e[m.end():]
        if (f := re.search(r"[”\"]|(?<=[a-zà-ÿ]{4})\.\s+(?=[a-zà-ÿ])", e)) and f.start() >= 20:  # fim das aspas ou da frase
            e = e[:f.start()]
    e = re.sub(r"\s+", " ", e).strip(" -–")
    if m := re.fullmatch(r"[“\"]([^“”\"]+)[”\"][.;]?", e):  # ementa inteira entre aspas
        e = m[1].strip()
    for abre, fecha in ("“”", '""'):
        if e.count('"') % 2 if abre == fecha else e.count(abre) != e.count(fecha):
            e = re.sub(rf"^[{abre}{fecha}]\s*|\s*[{abre}{fecha}](?=[.;]?$)", "", e)
    return e.strip()


def ementa_do_texto(l):
    """Ementa inteira, relida do texto do ato: a extração para em 420 letras, e a ementa vai até a fórmula de quem assina."""
    texto = re.sub(r"\s+", " ", l["texto"] or "")[:6000]
    i = texto.find(l["ementa"][:40])
    fim = RX_FIM_EMENTA.search(texto, i) if i >= 0 else None
    if not fim or not 20 <= fim.start() - i <= 1500 or any(rx.search(texto, i, fim.start()) for rx in (RX_OUTRO_ATO, RX_CORPO, RX_DOCUMENTO)):
        return None
    return limpar_ementa(texto[i:fim.start() + 60])


def _palavras(t):
    return re.findall(r"[a-z0-9]+", _sem_acento(t or ""))


ESCANEADO_ATE = "2006"  # até aqui, quase todo diário é página escaneada: o texto tem letra errada


def ementa_do_catalogo(l, fichas):
    """Ementa da ficha da Assembleia, só se as palavras e os números dela estiverem, em ordem, no texto do diário.

    O diário é a fonte: o catálogo tem erros de digitação (valor de crédito, número de emenda) e, às vezes, a ementa de
    outra lei. Por isso ele só completa o que não deu para ler, e só quando o próprio diário confirma."""
    x = fichas.get((l["tipo"], l["numero_base"], (l["data_ato"] or "")[:4]))
    if not x or l.get("esfera"):
        return None
    oficial = limpar_ementa(x["ementa"])
    a, b = _palavras((l["texto"] or "")[:6000]), _palavras(oficial)
    if not b or not RX_COMECO.match(oficial) or not {p for p in b if p.isdigit()} <= set(a):
        return None
    iguais = sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return oficial if iguais >= (0.7 if l["data_pub"] < ESCANEADO_ATE else 0.85) * len(b) else None


def numero_do_catalogo(l, fichas):
    """Lei do Estado lida com um algarismo errado ("LEI Nº 3922", de 14/08/2003): se o número não existe no catálogo da
    Assembleia e uma lei do mesmo dia, com a mesma ementa, difere dele por um algarismo só, vale o número do catálogo."""
    if (not fichas or l["tipo"] not in TIPO_ALE or l.get("esfera") or not l["numero_base"] or not l["data_ato"]
            or (l["tipo"], l["numero_base"], l["data_ato"][:4]) in fichas):
        return
    lida = _sem_acento(l["ementa"] or "").upper()[:150]
    for (tipo, numero, ano), x in fichas.items():
        if (tipo == l["tipo"] and x.get("data") == l["data_ato"] and _um_algarismo(str(numero), str(l["numero_base"]))
                and SequenceMatcher(None, lida, _sem_acento(x.get("ementa") or "").upper()[:150], autojunk=False).ratio() >= 0.7):
            l["numero"], l["numero_base"] = str(numero), numero
            l["titulo"] = _titulo(l["tipo"], l["numero"], l["data_ato"], l["titulo"])
            return


def arrumar_ementas(linhas, catalogo=()):
    """Deixa as ementas legíveis: limpa o que é da página, relê do diário a que ficou cortada, refaz palavras partidas
    ("provi- dências", "pós- graduação") e, se ainda assim não deu para ler, usa a do catálogo da Assembleia (leis) ou o
    começo do art. 1º (sem nomes nem documentos de pessoas)."""
    vistas = Counter()
    for l in linhas:
        l["lida"] = l["ementa"]  # os relacionamentos continuam vindo da ementa como o extrator a leu
        l["mista"] = not RX_COMECO.match(l["ementa"] or "") and bool(RX_COMECO_ENTRE_ASPAS.match(l["ementa"] or ""))
        l["ementa"] = limpar_ementa(l["ementa"])
        if l["ementa"].endswith("…") and l["tipo"].startswith(("Lei", "Decreto")) and RX_COMECO.match(l["ementa"]):
            l["ementa"] = ementa_do_texto(l) or l["ementa"]
        vistas.update(p.lower() for p in RX_PALAVRA.findall(RX_PARTIDA.sub(" ", l["ementa"])))

    def juntar(m):  # só junta quando a palavra inteira, com ou sem hífen, aparece em alguma outra ementa
        inteira, com_hifen = m[1] + m[2], f"{m[1]}-{m[2]}"
        a, b = vistas[inteira.lower()], vistas[com_hifen.lower()]
        return m[0] if not (a or b) else inteira if a >= b else com_hifen

    fichas = {}
    for x in catalogo:
        numero = str(x["numero"]).replace(".", "")
        if numero.isdigit():
            fichas[TIPO_DO_CATALOGO.get(x["tipo"]), int(numero), (x.get("data") or "")[:4]] = x
    for l in linhas:
        numero_do_catalogo(l, fichas)
        e = RX_PARTIDA.sub(juntar, l["ementa"])
        if l.pop("mista") or not RX_COMECO.match(e) or e.endswith("…") or l["data_pub"] < ESCANEADO_ATE and RX_BORRAO.search(e):
            e = ementa_do_catalogo(l, fichas) or e
        if RX_SEM_EMENTA.match(e):
            m = RX_ARTIGO_1.search(re.sub(r"\s+", " ", (l["texto"] or "")[:6000]))
            artigo = RX_PARTIDA.sub(juntar, m[0]).rsplit(" ", 1)[0] + "…" if m and not (RX_DOCUMENTO.search(m[0]) or RX_NOME.search(m[0])) else ""
            e = f"Ementa não localizada. {artigo or 'Veja o texto da publicação.'}"
        l["ementa"] = e


def coletar(caminho):
    """Lê as normas do ementário de um banco anual doe-AAAA.sqlite (com tabelas atos/atos_texto)."""
    linhas = []
    if True:
        ano_db = int(Path(caminho).stem.split("-")[1])
        con = sqlite3.connect(caminho)
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='atos_texto'").fetchone():
            con.close()
            return linhas
        q = ("SELECT a.id, a.tipo, a.numero, a.numero_base, a.data_ato, a.data, a.cabecalho, a.ementa, a.orgao, "
             "a.pagina, e.edicao, e.url_original, e.url_copia, t.texto FROM atos a "
             "JOIN atos_texto t ON t.id = a.id JOIN edicoes e ON e.id = a.edicao_id "
             f"WHERE a.rotina = '' AND a.tipo IN ({','.join('?' * len(EMENTARIO))})")
        for r in con.execute(q, EMENTARIO):
            (aid, tipo, numero, nb, data_ato, data_pub, cab, ementa, orgao, pagina, edicao, url, copia, texto) = r
            if tipo == "Lei ordinária" and data_pub < "2015" and (m := RX_ORDINAL_LIDO_COMO_NUMERO.match(cab or "")):
                numero, nb = m.group(1), int(m.group(1))
            data_ref = data_ato if data_ato and data_ato <= data_pub else data_pub
            linhas.append({"ordem": (data_ref, ano_db, aid), "ano": int(data_ref[:4]), "tipo": tipo,
                           "titulo": _titulo(tipo, numero, data_ato, cab), "numero": numero, "numero_base": nb,
                           "data_ato": data_ato, "data_pub": data_pub, "ementa": ementa, "orgao": orgao,
                           "edicao": edicao, "pagina": pagina, "url_original": url, "url_copia": copia,
                           "texto": texto, "esfera": esfera(tipo, texto)})
        con.close()
    return linhas


def montar(bancos_anuais, destino):
    """bancos_anuais: lista de caminhos doe-AAAA.sqlite."""
    linhas = []
    for caminho in bancos_anuais:
        linhas += coletar(caminho)
    return gravar(linhas, destino)


def _chave_ato(l):
    """Mesmo ato publicado mais de uma vez (republicação): mesma família, mesmo número, mesmo ano e mesmo ente."""
    fam = FAMILIA.get(NOME_TIPO.get(l["tipo"], ""))
    if not (fam and l["numero"]):
        return None
    num = re.sub(r"[^0-9A-Z/]", "", _sem_acento(l["numero"]).upper()).lstrip("0")
    return fam, num, (l["data_ato"] or l["data_pub"])[:4], l.get("esfera")


def _endereco(l):
    """O que o endereço fixo da norma traz (site/index.html, eChave): "lei-complementar-265-2018"."""
    k = _chave_ato(l)
    return k[:3] if k and l["data_ato"] else None


# frases que se repetem em ementas de normas diferentes: não provam que são a mesma
PALAVRAS_COMUNS = set("""ALTERA ALTERAR ACRESCE ACRESCENTA DISPOSITIVO DISPOSITIVOS DISPOE SOBRE OUTRAS PROVIDENCIAS ESTADO ESTADUAL RORAIMA
    COMPLEMENTAR DECRETO RESOLUCAO ARTIGO ABRE ABRIR ORCAMENTO VIGENTE CREDITO SUPLEMENTAR REAIS MILHAO MILHOES PARA PELO PELA COMO
    AMBITO INSTITUI APROVA APROVAR FICA CRIA REDACAO PASSA VIGORAR SEGUINTE JANEIRO FEVEREIRO MARCO ABRIL MAIO JUNHO JULHO AGOSTO
    SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO""".split())


def _mesma_norma(a, b):
    """Mesmo número no mesmo ano só é republicação se a ementa também for (quase) a mesma: cada conselho tem a sua Resolução
    nº 1, e o diário às vezes repete por engano o número de uma lei ou de um decreto. Uma ementa dentro da outra também vale:
    "Parte vetada (...) da Lei nº 556, que dispõe sobre o Plano de Cargos..."."""
    x, y = sorted((re.sub(r"[^A-Z0-9.,]+", " ", _sem_acento(l["ementa"] or "").upper())[:600] for l in (a, b)), key=len)
    x = x[:200]
    datas = bool(a["data_ato"] and b["data_ato"])
    if len(x) < 25 or not datas and re.match(r"(?:O|A|OS|AS) (?:TRIBUNAL|CONSELHO|COLEGIAD|COMISSAO|PRESIDENT|SECRETARI|DIRETOR|PROCURADOR)", x):
        return datas  # sem ementa que dê para comparar
    iguais = sum(m.size for m in SequenceMatcher(None, x, y, autojunk=False).get_matching_blocks() if m.size > 5)
    if iguais < (0.5 if datas else 0.8) * len(x):  # sem a data do ato, a ementa tem de ser a mesma
        return False
    p, q = ({w.strip(".,") for w in re.findall(r"[A-Z]{4,}|\d[\d.,]*", t)} - PALAVRAS_COMUNS for t in (x, y))
    return not p or len({w for w in p if w in q or w in y}) >= 0.5 * len(p)


def deduplicar(linhas):
    """Cruza os diários: cada norma aparece uma vez; as demais publicações viram 'republicações'."""
    linhas.sort(key=lambda x: (x["data_pub"], x["ordem"]))
    unicas, por_chave = [], {}
    for l in linhas:
        k = _chave_ato(l)
        base = next((b for b in por_chave.get(k, ()) if _mesma_norma(b, l)), None) if k else None
        if base:
            base.setdefault("repub", []).append({"edicao": l["edicao"], "data": l["data_pub"], "pagina": l["pagina"],
                                                 "url": l["url_original"], "copia": l["url_copia"]})
            continue
        if k:
            por_chave.setdefault(k, []).append(l)
        unicas.append(l)
    return unicas


def gravar(linhas, destino, catalogo=()):
    arrumar_ementas(linhas, catalogo)  # antes de juntar as republicações, que são reconhecidas pela ementa
    linhas = deduplicar(linhas)
    linhas.sort(key=lambda x: x["ordem"])

    Path(destino).unlink(missing_ok=True)
    out = sqlite3.connect(destino)
    out.executescript(ESQUEMA)
    indice = {}  # (família, número, ano) -> id ; (família, número) -> [ids]
    enderecos = Counter(map(_endereco, linhas))
    enderecos[None] = 0
    for i, l in enumerate(linhas, 1):
        l["id"] = i
        out.execute("INSERT INTO normas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i, l["ano"], l["tipo"], l["titulo"], l["numero"], l["numero_base"], l["data_ato"],
                     l["data_pub"], l["ementa"], l["orgao"], l["edicao"], l["pagina"], l["url_original"],
                     l["url_copia"], json.dumps(l["repub"], ensure_ascii=False) if l.get("repub") else None,
                     l.get("veiculo"), l.get("observacao"), l.get("situacao"), l.get("esfera"),
                     1 if enderecos[_endereco(l)] > 1 else None))
        out.execute("INSERT INTO textos VALUES (?,?)", (i, l["texto"]))
        fam = FAMILIA.get(NOME_TIPO.get(l["tipo"], ""))
        if fam and l["numero_base"] is not None and not l.get("esfera"):  # "Lei nº 255" é a do Estado, não a de um município
            indice.setdefault((fam, l["numero_base"], l["ano"]), i)
            indice.setdefault((fam, l["numero_base"]), []).append(i)

    # relacionamentos lidos da ementa
    for l in linhas:
        ementa = l["lida"] or ""
        vistos = set()
        for m in RX_REF.finditer(ementa):
            fam = _familia_ref(m.group("esp"))
            try:
                nb = int(re.match(r"\d[\d.]*", m.group("num")).group(0).replace(".", ""))
            except (AttributeError, ValueError):
                continue
            if "federal" in _sem_acento(m.group(0)):
                continue
            ano = _ano_ref(m.group("data"))
            alvo = indice.get((fam, nb, ano)) if ano else None
            if alvo is None and ano is None:
                cands = indice.get((fam, nb), [])
                alvo = cands[0] if len(cands) == 1 else None
            if l.get("esfera"):
                alvo = None  # a lei municipal cita as do próprio município, que o site não tem
            if alvo == l["id"]:
                continue
            verbos = [v for v in RX_VERBO.finditer(ementa[:m.start()])]
            verbo = VERBO_ROTULO.get(_sem_acento(verbos[-1].group(1)).replace("  ", " "), "Cita") if verbos else "Cita"
            ref = re.sub(r"\s+", " ", m.group(0)).strip(" ,.;")
            chave = (alvo, ref)
            if chave in vistos:
                continue
            vistos.add(chave)
            out.execute("INSERT INTO relacoes VALUES (?,?,?,?)", (l["id"], alvo, verbo, ref))
    out.execute("INSERT INTO normas_busca(normas_busca) VALUES('rebuild')")
    out.execute("INSERT INTO normas_busca(normas_busca) VALUES('optimize')")
    out.commit()
    out.execute("VACUUM")
    n = len(linhas)
    rel = out.execute("SELECT COUNT(*), SUM(destino IS NOT NULL) FROM relacoes").fetchone()
    out.close()
    return n, rel


def por_ano(con):
    """{tipo: {ano: quantidade}}: na aba Download, a pessoa vê quantas normas há em cada ano antes de baixar."""
    contagem = {}
    for tipo, ano, n in con.execute("SELECT tipo, ano, COUNT(*) FROM normas GROUP BY tipo, ano"):
        contagem.setdefault(tipo, {})[ano] = n
    return contagem


CATALOGO_ALE = Path(__file__).resolve().parent.parent / "rastreador" / "semente" / "sapl.json"
TIPO_ALE = {"Lei ordinária": 2, "Lei complementar": 3}  # código do tipo no SAPL da Assembleia
TIPO_DO_CATALOGO = {codigo: tipo for tipo, codigo in TIPO_ALE.items()}
RX_NAO_USADO = re.compile(r"\W*n[ãa]o\s+utilizad[oa]\W*$", re.I)


def catalogo_ale(caminho=CATALOGO_ALE):
    """Cópia guardada do catálogo de leis da Assembleia (SAPL); vazio se o arquivo não existir."""
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else []


def nao_usados(catalogo):
    """Números de lei que não foram usados, segundo a ficha da Assembleia: {tipo: {ano: [número, ...]}}."""
    saida = {}
    for x in catalogo:
        tipo = TIPO_DO_CATALOGO.get(x["tipo"])
        if tipo and RX_NAO_USADO.match(x.get("ementa") or "") and x.get("data"):
            saida.setdefault(tipo, {}).setdefault(int(x["data"][:4]), []).append(int(str(x["numero"]).replace(".", "")))
    return saida


def faltantes(con, catalogo):
    """Leis do Estado que ainda não estão no ementário: {tipo: {ano: [[número, id da ficha no SAPL ou 0], ...]}}.

    A numeração das leis é contínua, então um número pulado é uma lei que falta (ou um número que nunca foi usado).
    O ano vem do catálogo da Assembleia; sem ficha, é o da última lei conhecida antes daquele número."""
    saida, fora = {}, nao_usados(catalogo)
    for tipo, codigo in TIPO_ALE.items():
        temos = dict(con.execute("SELECT numero_base, ano FROM normas WHERE tipo = ? AND esfera IS NULL", (tipo,)))
        fichas = {}
        for x in catalogo:
            numero = str(x["numero"]).replace(".", "")
            if x["tipo"] == codigo and numero.isdigit() and x.get("data"):
                fichas[int(numero)] = (int(x["data"][:4]), x["id"])
        ano = None
        for n in range(1, max([*temos, *fichas], default=0) + 1):
            if n in temos:
                ano = temos[n]
                continue
            ano, ficha = fichas.get(n, (ano, 0))
            if ano and n not in fora.get(tipo, {}).get(ano, ()):
                saida.setdefault(tipo, {}).setdefault(ano, []).append([n, ficha])
    return saida


if __name__ == "__main__":
    print(montar(sys.argv[2:], sys.argv[1]))
