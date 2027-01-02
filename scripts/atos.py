"""Separa e classifica os ATOS de cada edição do Diário Oficial (decretos, portarias, leis, extratos...).

Classificação baseada no Manual de Redação da Presidência da República (3ª ed., 2018), Parte II,
caps. 19 a 25, adaptada à prática do DOE/RR:
- Lei ordinária x Lei complementar (itens 20 e 21);
- Decretos (item 24): singulares/de efeitos concretos (pessoal, abertura de crédito, desapropriação,
  cessão de imóvel), regulamentares e autônomos. No DOE/RR o número traz o sufixo -P (pessoal) ou
  -E (executivo), mas muitos -E também tratam de pessoal: por isso a classificação lê o conteúdo;
- Portarias (item 25): organização e funcionamento (normativas) x questões de pessoal (sem ementa).

Cada ato recebe também uma "natureza": vazia (ato relevante) ou o tipo de ROTINA de pessoal
(férias, viagens, licenças...), para o filtro "Natureza" do site.

Uso: python scripts/atos.py trabalho/2026/doe-2026.sqlite   (recria as tabelas de atos do banco)
"""
import bisect
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from comum import Classificador, normalizar  # noqa: E402
from numero_diario import numerar, paginas_repetidas  # noqa: E402

# ---------------------------------------------------------------- taxonomia (fonte única do site)
TAXONOMIA = [
    ("Leis", ["Lei ordinária", "Lei complementar"]),
    ("Decretos", ["Decreto regulamentar / normativo", "Decreto orçamentário (créditos)",
                  "Decreto tributário / fiscal", "Decreto de calamidade / emergência",
                  "Decreto de ponto facultativo / feriado", "Decreto de imóveis / desapropriação",
                  "Decreto de cargos / estrutura", "Decreto de pessoal", "Decreto legislativo (ALE)", "Decreto municipal",
                  "Outros decretos"]),
    ("Portarias", ["Portaria normativa", "Portaria de comissão / fiscalização", "Portaria de pessoal",
                   "Portaria conjunta", "Outras portarias"]),
    ("Normas de colegiados", ["Resolução", "Instrução normativa", "Deliberação", "Outros atos de colegiados"]),
    ("Licitações e contratos", ["Aviso de licitação", "Dispensa / Inexigibilidade", "Homologação / Adjudicação",
                                "Ata de registro de preços", "Extrato de contrato", "Termo aditivo",
                                "Convênio / Parceria"]),
    ("Editais", ["Edital de concurso / seleção", "Edital de convocação", "Edital de notificação / intimação",
                 "Outros editais"]),
    ("Outros", ["Errata / Retificação", "Aviso / Comunicado"]),
]
ROTINAS = ["Férias", "Viagens, afastamentos e diárias", "Licenças e readaptações",
           "Frequência, jornada e dispensas", "Substituições", "Vida funcional (progressões, averbações, adicionais)"]
ESPECIE_DE = {t: g for g, ts in TAXONOMIA for t in ts}
# Normas que entram no EMENTÁRIO (e guardam o texto integral)
EMENTARIO = ["Lei ordinária", "Lei complementar", "Decreto regulamentar / normativo", "Decreto tributário / fiscal",
             "Decreto de calamidade / emergência", "Decreto orçamentário (créditos)", "Decreto de imóveis / desapropriação",
             "Decreto de ponto facultativo / feriado", "Portaria normativa", "Resolução", "Instrução normativa", "Deliberação"]
VALIDAR = ["Lei ordinária", "Lei complementar", "Decreto regulamentar / normativo", "Decreto tributário / fiscal",
           "Decreto de calamidade / emergência", "Portaria normativa", "Resolução", "Instrução normativa", "Deliberação"]
LIMITE_TEXTO = {"Decreto orçamentário (créditos)": 6000}  # anexos de crédito são tabelas longas: guarda o começo
RX_NUM_ATO = re.compile(r"N\s*[º°o.]*\s*\.?\s*:?\s*(?P<num>\d[\w./\-–]*(?:\s*[-–]\s*[A-Z]\b)?)", re.I)

# ---------------------------------------------------------------- reconhecimento do cabeçalho
CABECALHOS = [  # (padrão no início da linha, espécie provisória)
    (r"LEI\s+COMPLEMENTAR", "LEI_C"), (r"LEI", "LEI"),
    (r"DECRETO\s+LEGISLATIVO", "DEC_LEG"), (r"DECRETO", "DECRETO"),
    (r"PORTARIA\s+CONJUNTA", "PORT_CONJ"), (r"PORTARIA", "PORTARIA"),
    (r"RESOLU[ÇC][ÃA]O(?:\s+CONJUNTA)?", "RESOLUCAO"), (r"INSTRU[ÇC][ÃA]O\s+NORMATIVA", "IN"),
    (r"DELIBERA[ÇC][ÃA]O", "DELIBERACAO"),
    (r"EXTRATO\s+D[OEA]S?\s+(?:\d+[ºª°]?\s+)?TERMO\s+ADITIVO", "ADITIVO"), (r"(?:\d+[ºª°]?\s+)?TERMO\s+ADITIVO", "ADITIVO"),
    (r"EXTRATO\s+D[OEA]S?\s+(?:CONV[ÊE]NIO|TERMO\s+DE\s+(?:FOMENTO|COLABORA[ÇC][ÃA]O)|ACORDO)", "CONVENIO"),
    (r"(?:AVISO|EXTRATO|TERMO)\s+D[EOA]S?\s+(?:DISPENSA|INEXIGIBILIDADE|RATIFICA[ÇC][ÃA]O)", "DISPENSA"),
    (r"EXTRATO\s+D[OEA]S?\s+(?:CONTRATO|ATA)", "CONTRATO"),
    (r"ATA\s+DE\s+REGISTRO\s+DE\s+PRE[ÇC]OS", "ATA_RP"),
    (r"(?:AVISO|TERMO)\s+DE\s+(?:HOMOLOGA[ÇC][ÃA]O|ADJUDICA[ÇC][ÃA]O)", "HOMOLOGACAO"),
    (r"AVISO\s+DE\s+(?:LICITA[ÇC][ÃA]O|PREG[ÃA]O|ABERTURA|CHAMAMENTO|CONCORR[ÊE]NCIA)", "LICITACAO"),
    (r"ERRATA|RETIFICA[ÇC][ÃA]O|TORNAR\s+SEM\s+EFEITO", "ERRATA"),
    (r"EDITAL", "EDITAL"),
    (r"(?:TERMO\s+DE\s+)?CONV[ÊE]NIO|TERMO\s+DE\s+(?:FOMENTO|COLABORA[ÇC][ÃA]O)", "CONVENIO"),
    (r"AVISO|COMUNICADO", "AVISO"),
]
RX_CABECALHO = re.compile(
    r"^[ \t]*(?P<tipo>" + "|".join(f"(?:{p})" for p, _ in CABECALHOS) + r")\b(?P<resto>[^\n]{0,600})$", re.M)
RX_DATA_CAB = re.compile(r"(?:,?\s*DE\s+)?\d{1,2}[º°o]?\s+DE\s+[A-Za-zÇçÃãÉéÊêÍíÓóÔôÚú]+\s*(?:DE\s+)?\d{4}\.?"
                         r"|\d{1,2}[./]\d{1,2}[./]\d{4}\.?", re.I)  # "DE 1º DE ABRIL 2022", "10 dE JULHO"
RX_PREAMBULO = re.compile(r"\s(?:O|A|AO|Ao|O\(A\))\s+(?:[A-ZÀ-Ý][A-Za-zÀ-ú\-]+)|\sRESOLVE|\sCONSIDERANDO|\sno uso d")


def _separar_cabecalho(tipo, resto):
    """Linhas longas trazem o preâmbulo junto: o cabeçalho vai até a data (ou até o preâmbulo)."""
    linha = tipo + resto
    m = RX_DATA_CAB.search(linha)
    if m and m.end() < len(linha):
        corte = m.end()
    elif len(linha) > 140:
        p = RX_PREAMBULO.search(linha, 12)
        corte = p.start() if p else 180
    else:
        corte = len(linha)
    return linha[:corte].strip(" ,;-–"), linha[corte:]
CAB_ESPECIE = [(re.compile(r"^(?:" + p + r")$"), e) for p, e in CABECALHOS]
NUMERADOS = {"LEI_C", "LEI", "DEC_LEG", "DECRETO", "PORT_CONJ", "PORTARIA", "RESOLUCAO", "IN", "DELIBERACAO"}
RX_NUMERO = re.compile(r"^\s*(?:N\s*[º°o.]+|N[º°]|Nº|nº|n°|N\.º)\s*:?\s*\S", re.I)
SEM_MINUSCULAS = re.compile(r"N\.?\s*[º°o]|n\.?\s*[º°o]|nº|n°")

RX_FIM_EMENTA = re.compile(
    r"^\s*(?:O|A|OS|AS|O\(A\))\s+(?:GOVERNADOR|VICE|SECRET[ÁA]RI|PRESIDENTE|DIRETOR|PROCURADOR|CONTROLADOR|"
    r"COMANDANTE|DEFENSOR|REITOR|DELEGAD|CHEFE|SUPERINTENDENTE|COORDENADOR|ASSEMBLEIA|CONSELHO|PREFEIT|CORREGEDOR|"
    r"Governador|Vice|Secret[áa]ri|Presidente|Diretor|Procurador|Controlador|Comandante|Defensor|Reitor|Delegad|"
    r"Chefe|Superintendente|Coordenador|Corregedor|Prefeit)"
    r"|^\s*(?:CONSIDERANDO|Considerando|RESOLVE|R E S O L V E|Resolve|DECRETA|Decreta|Art\.?\s*1|ART\.?\s*1|Fa[çc]o saber|FA[ÇC]O SABER|"
    r"Processo|PROCESSO|Partes|PARTES|Objeto|OBJETO|CONTRATANTE|Contratante)", re.M)
RX_LOCAL_DATA = re.compile(r"^\s*(?:BOA\s+VISTA|Boa\s+Vista|Palácio|PAL[ÁA]CIO|Em\s+\d|EM\s+\d)[^\n]{0,80}?\d{4}\.?[ \t]*$\n?", re.M)
RX_ART1 = re.compile(r"\bArt(?:igo)?\.?\s*1(?:\s*[º°o]|(?=[\s.\-–]))(?!\d)\s*\.?\s*[-–]?\s*", re.I)
RX_RESOLVE = re.compile(r"\b(?:R\s?E\s?S\s?O\s?L\s?V\s?E|Resolve|resolve|D\s?E\s?C\s?R\s?E\s?T\s?A|Decreta|decreta)\b\s*:?\s*")
RX_SIGLAS = re.compile(r"[/\-–]\s*([A-Z][A-Z0-9]{1,12})")
RX_SUFIXO = re.compile(r"N\S*\s*[\d.]+\s*[-–]\s*([A-Z])\b")
RX_SECAO = re.compile(r"^[ \t]*(?:SECRETARIA|INSTITUTO|FUNDA[ÇC][ÃA]O|POL[ÍI]CIA|CORPO|DEPARTAMENTO|AG[ÊE]NCIA|"
                      r"COMPANHIA|PROCURADORIA|CONTROLADORIA|CASA|GOVERNADORIA|GABINETE|UNIVERSIDADE|DEFENSORIA|"
                      r"MINIST[ÉE]RIO|TRIBUNAL|ASSEMBLEIA|JUNTA|IMPRENSA|ESCOLA|HOSPITAL|CENTRO|[A-Z]{3,10}[ \t]*$)"
                      r"[^\n]{0,110}$", re.M)
# cabeçalho e rodapé de cada página do DOE (não fazem parte dos atos)
RX_TOPO = re.compile(r"^[^\n]*Edi[çc][ãa]o\s*N[°º.]*\s*:?\s*\d+[^\n]*P[áa]gina\s+\d+(?:\s+de\s+\d+)?[^\n]*$", re.M)
RX_RODAPE = re.compile(r"^[^\n]*(?:imprensaoficial\.rr\.gov\.br|Sum[áa]rio\s*$)[^\n]*$", re.M)
RX_MARCA_DAGUA = re.compile(r"(?<=[a-zà-ú,.;])\s*IMPRENSA\s*(?=[a-zà-ú])|\s{2,}IMPRENSA\s{2,}|IMPRENSA(?=[a-zà-ú])"
                            r"|(?:IMPRENSA\s*)?(?:\d{1,4}\s*)?OFICIAL\s*D\s*O\s+E\s*S\s*T\s*A\s*D\s*O"
                            r"(?:\s*D\s*E\s*R\s*O\s*R\s*A\s*I\s*M\s*A)?")
MESES = {m: i for i, m in enumerate(
    "JANEIRO FEVEREIRO MARCO ABRIL MAIO JUNHO JULHO AGOSTO SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO".split(), 1)}
RX_DATA_EXT = re.compile(r"(\d{1,2})[º°oO]?\s+(?:DE\s+)?([A-Z]{3,10}?)\s*(?:DE)?\s*(\d{4})")
RX_DATA_NUM = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")


RX_NAO_EMENTA = re.compile(r"\bno uso d|atribui[çc][õo]es\s+(?:legais|que lhe|conferidas|constitucionais)|\bRESOLVE\b|\bResolve\b|CONSIDERANDO|Considerando|"
                           r"^\d|^[a-zà-ú]|^(?:O|A|Ao|AO)\s+(?:SECRET|Secret|PRESID|Presid|DIRET|Diret|GOVERN|Govern)|^GOVERNADORA?\b")


def R(p):
    return re.compile(p)


# ---------------------------------------------------------------- regras de classificação (texto normalizado)
DEC_CALAMIDADE = R(r"CALAMIDADE|SITUACAO DE EMERGENCIA|ESTADO DE EMERGENCIA|EMERGENCIA EM SAUDE")
DEC_ORCAMENTO = R(r"ABRE NO ORCAMENTO|CREDITO (?:SUPLEMENTAR|ESPECIAL|EXTRAORDINARIO|ADICIONAL)|REMANEJAD|"
                  r"FICA DISTRIBUIDO|QUADRO DE DETALHAMENTO|TRANSPOSICAO|TRANSFERENCIA DE DOTAC|REMANEJAMENTO")
# Crédito orçamentário = ato que MEXE nos valores do orçamento. Decide pelo verbo que abre a ementa (ou o Art. 1º),
# não por uma palavra solta: "Dispõe sobre procedimentos para abertura de créditos" é norma, não crédito.
DEC_CREDITO = R(r"^(?:\W|ANTONIO DENARIUM|\(?ASSINATURA ELETRONICA\)?|OFICIAL)*(?:"
                r"(?:RE)?ABRE (?:NO |AO |O )?(?:ORCAMENTO|CREDITO)|FICA(?:M)? (?:RE)?ABERTOS? (?:NO |AO |O )?(?:ORCAMENTO|CREDITO)|"
                r"FICA(?:M)? (?:REMANEJAD|DISTRIBUID|DEVOLVID|TRANSPOST|TRANSFERID)|"
                r"DISPOE SOBRE (?:O |A )?(?:REMANEJAMENTO|DEVOLUCAO|TRANSPOSICAO|TRANSFERENCIA DE DOTAC)|"
                r"REMANEJA |TRANSPOE |(?:APROVA|ALTERA) O QUADRO DE DETALHAMENTO|ABRE CREDITO)")
# Remanejamento, distribuição ou devolução de CARGOS entre órgãos: mexe na estrutura, não no orçamento.
DEC_CARGOS = R(r"^(?:FICA(?:M)? (?:REMANEJAD|DISTRIBUID|DEVOLVID|TRANSFERID|TRANSPOST)\w*\b.{0,60}?\bCAR?GO|"
               r"DISPOE SOBRE (?:O |A )?(?:REMANEJAMENTO|DEVOLUCAO|DISTRIBUICAO|TRANSFERENCIA)\w*(?: TEMPORARI[OA])?"
               r"(?: D[EOA]S?)? CAR?GO)")
# Norma sobre a execução do orçamento (não mexe em valores, dá regras): fica no ementário de normas.
DEC_EXECUCAO = R(r"LIMITACAO DE EMPENHO|LIMITADO O EMPENHO|CONTINGENCIAMENTO|PROGRAMACAO (?:E EXECUCAO )?F\w*NANCEIRA|"
                 r"EXECUCAO ORCAMENTARIA|ENCERRAMENTO D[OA] (?:EXERCICIO|EXECUCAO)|CRONOGRAMA (?:MENSAL )?DE DESEMBOLSO|"
                 r"GESTAO ORCAMENTARIA|EMENDAS PARLAMENTARES|UNIDADES ORCAMENTARIAS")
DEC_FISCAL = R(r"BENEFICIOS? FISCA|\bICMS\b|\bIPVA\b|\bITCD\b|TRIBUT|ISENCAO|DIFERIMENTO|CREDITO PRESUMIDO|"
               r"REGULAMENTO DO ICMS|CONVENIO ICMS|SUBSTITUICAO TRIBUTARIA")
DEC_PONTO = R(r"PONTO FACULTATIVO|PONTO SERA FACULTATIVO|PONTO E FACULTATIVO|FERIADO|EXPEDIENTE NAS REPARTICOES|HORARIO DE EXPEDIENTE|EXPEDIENTE DOS ORGAOS")
# ato sobre militar determinado (reserva, reforma, promoção, convocação, inclusão...): é de pessoal, mesmo que comece com
# "Dispõe sobre". As regras gerais da carreira (regulamentos, interstício para promoções, quadros) continuam normativas.
_MILITAR = (r"(?:OFICIAL|OFICIAIS|OFI CIAL|PRACAS?|POLICIA(?:L|IS) MILITAR(?:ES)?|BOMBEIROS? MILITAR(?:ES)?|ASPIRANTES?|CADETES?|TENENTES?|"
            r"CAPITAO|MAJOR|CORONEL|SARGENTOS?|SUBTENENTES?|SOLDADOS?|CABOS?|INTEGRANTES? DA CARREIRA)")
DEC_MILITAR = R(r"RESERVA RE(?:MU|NU)NERADA|\bREFORMA\b.{0,60}\b" + _MILITAR + r"\b|ASPIRANTES?.?A.?OFICIA|RESSARCIMENTO DE PRETERI|"
                r"\bPROMO(?:CAO|COES|VE)\b.{0,80}\b(?:POSTO|GRADUACAO|" + _MILITAR + r")\b|"
                r"\b(?:AGREGACAO|REVERSAO|REVERTE|LICENCIA|LICENCIAR|LICENCIAMENTO|DEMISSAO|REINCLUSAO|EXCLUSAO|VACANCIA|TRANSFERENCIA|"
                r"TRANSFERE|RETORNO)\b.{0,80}\b" + _MILITAR + r"\b|"
                r"\b(?:RE)?CONVOCA(?:CAO|COES|R)?\b.{0,80}\b(?:OFICIAL|OFICIAIS|OFI CIAL|PRACAS?|CURSO DE FORMACAO)\b|"
                r"\bCONVOCA E INCLUI CONCURSAD")
DEC_MILITAR_REGRA = R(r"^(?:REGULAMENTA|APROVA|INSTITUI|CRIA|ESTABELECE|DISCIPLINA|FIXA|DELEGA|EXTINGUE|OUTORGA)|CRITERIOS|REGULAMENT|"
                      r"\bNORMAS\b|CONDICOES|LIMITES|\bVAGAS\b|CALENDARIO|\bCENSO\b|COMISSAO|SUSPENSAO DAS PROMOCOES")
DEC_IMOVEL = R(r"DESAPROPRIA|UTILIDADE PUBLICA|INTERESSE SOCIAL|AFETACAO|DESAFETA|CESSAO DE USO|DOACAO DE (?:IMOVEL|AREA)|"
               r"\bIMOVE(?:L|IS)\b|DECLARA AREA|PERMISSAO DE USO|CONCESSAO DE USO")
VERBOS_PESSOAL = (r"CEDENCIA|CONCESSAO|TRANSFERENCIA PARA A RESERVA|TRANSFERENCIA DE (?:OFICIA|PRACA|MILITAR)|PENSAO|NOMEAR|NOMEIA|EXONERAR|EXONERA|DECLARAR VAG|DECLARA VAG|DESIGNAR|DESIGNA|DISPENSAR|CESSAO|CEDER|"
                  r"AUTORIZAR A CESSAO|PRORROGAR A CESSAO|INTERROMPER A CESSAO|PROGRESSAO|PROMOCAO|PROMOVER|REVERSAO|"
                  r"REVERTER|REFORMA|AGREGACAO|AGREGAR|DECLARAR ESTAVE|TRANSFERE INTEGRANTE|TRANSFERIR PARA A RESERVA|"
                  r"RESERVA REMUNERADA|APOSENTA|CONCEDER|LOTAR|RELOTAR|REMOVER|REDISTRIBU|RECONDUZ|ENQUADRAR|READAPTAR|"
                  r"AVERBAR|HOMOLOGAR|INTERROMPER|SUSPENDER|ALTERAR O GOZO|REMARCAR|TORNAR PUBLICO|PUBLICAR OS RESULTADOS|"
                  r"AUTORIZAR O AFASTAMENTO|AUTORIZAR A AUSENTAR|RETIFICAR|FICAM HOMOLOGADAS|EXCLUIR|INCLUIR|REINTEGRAR|"
                  r"CONVOCAR O SERVIDOR|ATRIBUIR|ARBITRAR|PRORROGAR O PRAZO DE CESSAO|POSSE|RETROAGIR|DESTITU|"
                  r"RECONHECER O TEMPO|TORNAR SEM EFEITO A NOMEACAO|FICA DESTITUID|ADMITIR|EFETIVAR|INCLUIR NO QUADRO")
PESSOAL_INICIO = R(r"^(?:DISPOE SOBRE (?:A |O |AS |OS )?|FICA[M]? (?:AUTORIZAD[OA]S?|DESIGNAD[OA]S?|NOMEAD[OA]S?|"
                   r"EXONERAD[OA]S?|DISPENSAD[OA]S?|CEDID[OA]S?|LOTAD[OA]S?|CONCEDID[OA]S?)\b.{0,60}?)?"
                   r"(?:" + VERBOS_PESSOAL + r"|A SE AUSENTAR|A AUSENTAR|PARA RESPONDER|O DESLOCAMENTO|"
                   r"AUTORIZAR A CONCESSAO|A PARTICIPAR)")
NORMATIVO_INICIO = R(r"^(?:DISPOE|DISPOEM|INSTITUI|REGULAMENTA|APROVA|ESTABELECE|DELEGA|DEFINE|ALTERA|FIXA|DISCIPLINA|"
                     r"CRIA|ATUALIZA|NORMATIZA|ACRESCENTA|REVOGA|PRORROGA|DECLARA|INSTITUEM|ORIENTA|PADRONIZA|"
                     r"UNIFORMIZA|CONSOLIDA|RECONHECE|INSTAURA|REGULA|DA NOVA REDACAO|DISP)")
PORT_COMISSAO = R(r"COMISSAO|FISCAL|GESTOR D[OE]S? CONTRATO|FISCALIZA|PREGOEIRO|AGENTE DE CONTRATACAO|"
                  r"EQUIPE|GRUPO DE TRABALHO|COMITE|CONSELHO GESTOR|SINDICANCIA|PROCESSO ADMINISTRATIVO DISCIPLINAR")
ATO_INDIVIDUAL = R(r"\bLTDA\b|\bEIRELI\b|\bS/?A\b|\bCNPJ\b|\bCPF\b|MATRICULA|CREDENCIAMENTO D[AOE]|DA EMPRESA|DO SERVIDOR|DA SERVIDORA")
ROTINA_REGRAS = [
    ("Substituições", R(r"INTERINAMENTE|EM SUBSTITUICAO|SUBSTITUTO EVENTUAL|RESPONDER (?:PELO|PELA|INTERINA)|"
                        r"SUBSTITUIR\b.{0,80}(?:FERIAS|LICENCA|AFASTAMENTO|IMPEDIMENTO|AUSENCIA)")),
    ("Férias", R(r"\bFERIAS\b|USUFRUTO|\bGOZO\b|ABONO PECUNIARIO|PERIODO AQUISITIVO")),
    ("Viagens, afastamentos e diárias", R(r"\bDIARIAS?\b|AUSENTAR-SE|AUSENTAR SE|DESLOCAMENTO|VIAGE[MN]|PASSAGE(?:M|NS)|"
                                          r"AUTORIZAR O AFASTAMENTO|AUTORIZA O AFASTAMENTO|AFASTAR-SE|EM MISSAO|"
                                          r"PARA REALIZAR O TRANSPORTE|CONDUZIR VEICULO|AUTORIZO O AFASTAMENTO|SE DESLOCOU|COM DESTINO A|"
                                          r"SUPRIMENTO DE FUNDOS?")),
    ("Licenças e readaptações", R(r"\bLICENCA|READAPT|AFASTAMENTO PARA TRATAMENTO|AUXILIO-DOENCA|JUNTA MEDICA|"
                                  r"DIAS DE AFASTAMENTO|AUSENCIA AO SERVICO|OBITO|FALECIMENTO|CASAMENTO|\bNOJO\b|\bGALA\b")),
    ("Frequência, jornada e dispensas", R(r"SERVICO EXTRAORDINARIO|HORAS? EXTRA|PLANTA[OÕ]|ESCALA DE SERVICO|"
                                         r"DISPENSA DO SERVICO|DISPENSA DE PONTO|DISPENSA DO PONTO|ABONO DE FALTA|ABONAR|"
                                 r"\bFOLGA|COMPENSACAO DE HORAS|HORARIO ESPECIAL|FREQUENCIA|JUSTICA ELEITORAL|"
                                 r"BANCO DE HORAS|JORNADA REDUZIDA")),
    ("Vida funcional (progressões, averbações, adicionais)",
     R(r"PROGRESSAO|AVERBA|ADICIONAL DE (?:QUALIFICACAO|TITULACAO|INSALUBRIDADE|PERICULOSIDADE)|"
       r"AVALIACAO (?:ESPECIAL )?DE DESEMPENHO|AVERBAR|ESTAGIO PROBATORIO|ANUENIO|QUINQUENIO|GRATIFICACAO DE TITULACAO|"
       r"INCORPORACAO DE|ABONO DE PERMANENCIA|ENQUADRAMENTO|AVALIACOES ESPECIAIS DE DESEMPENHO")),
]
EDITAL_REGRAS = [
    ("Edital de concurso / seleção", R(r"CONCURSO|PROCESSO SELETIVO|SELETIVO|SELECAO|CREDENCIAMENTO|INSCRIC")),
    ("Edital de convocação", R(r"CONVOCA")),
    ("Edital de notificação / intimação", R(r"NOTIFICA|INTIMA|CITACAO|CIENTIFICA|CITA\b")),
]


def _mes(nome):
    """Nome do mês, tolerando letra sobrando do PDF ('JJULHO')."""
    return MESES.get(nome) or next((i for m, i in MESES.items() if nome.endswith(m) and len(nome) - len(m) <= 1), None)


def _data_ato(cab):
    cab = _arrumar_cab(cab)
    n = normalizar(cab)
    m = next((x for x in RX_DATA_EXT.finditer(n) if _mes(x.group(2))), None)
    if m:
        d, mes, a = int(m.group(1)), _mes(m.group(2)), int(m.group(3))
    else:
        m = RX_DATA_NUM.search(cab)
        if not m:
            return None
        d, mes, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if 1 <= d <= 31 and 1 <= mes <= 12 and 1900 < a < 2100:
        return f"{a:04d}-{mes:02d}-{d:02d}"
    return None


RX_CORPO_DECRETO = re.compile(r"GOVERNADORA?\s+DO\s+ESTADO|VICE-?\s?GOVERNADOR|D\s?E\s?C\s?R\s?E\s?T\s?A\s*:")
RX_CARGO_ASSINATURA = re.compile(r"^(?:Secret[áa]ri|SECRET[ÁA]RI|Diret|DIRET|President|PRESIDENT|Procurador|PROCURADOR|"
                                 r"Controlador|CONTROLADOR|Comandante|COMANDANTE|Coordenador|COORDENADOR|Chefe|CHEFE|"
                                 r"Superintendente|SUPERINTENDENTE|Delegad|DELEGAD|Reitor|REITOR|Defensor|DEFENSOR|Ordenador)")


MESES_RX = "JANEIRO|FEVEREIRO|MAR[CÇ]O|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO"


def _arrumar_cab(cab):
    """Desfaz quebras do PDF no cabeçalho, sem mudar o que ele diz:
    'Nº 14. 392-E' -> 'Nº 14.392-E'; 'Nº 39.278- E' -> 'Nº 39.278-E';
    'Nº279DE17DEJULHO DE 2019' -> 'Nº279 DE 17 DE JULHO DE 2019'. Antes, o número virava '14' ou perdia o
    sufixo, e a data colada não era lida (4.266 atos com número errado no acervo em 31/12/2026)."""
    c = re.sub(r"(?<=\d)\.\s+(?=\d{3}\b)", ".", cab or "")
    c = re.sub(r"(?<=\d)\s*[-–]\s+([A-Za-z])\b", r"-\1", c)
    c = re.sub(r"(?<=\d)\s+[-–]\s*([A-Za-z])\b", r"-\1", c)
    c = re.sub(r"(?<=\d)DE(?=\d|\s|(?:" + MESES_RX + r")\b)", " DE", c)
    c = re.sub(r"\bDE(?=\d)", "DE ", c)
    c = re.sub(r"\b(DE)(" + MESES_RX + r")\b", r"\1 \2", c)
    c = re.sub(r"(?<=\d)(" + MESES_RX + r")\b", r" \1", c)
    return c


def _numero(cab):
    """'DECRETO Nº 41.610-E, DE 13...' -> ('41.610-E', 41610); 'PORTARIA Nº 274/DETRAN/PRESI' -> ('274/DETRAN/PRESI', 274)."""
    m = RX_NUM_ATO.search(_arrumar_cab(cab))
    if not m:
        return None, None
    num = re.split(r",|\s+(?:DE|de|De)\s+\d", m.group("num"))[0].strip(" .,-–/")
    num = re.sub(r"(?<=\d)\s*[-–]\s*([a-z])$", lambda x: "-" + x.group(1).upper(), num)  # "39.960-e" -> "39.960-E"
    base = re.match(r"\d[\d.]*", num)
    try:
        return num[:60], int(base.group(0).replace(".", "")) if base else None
    except ValueError:
        return num[:60], None


def _menos_dias(data_iso, dias):
    import datetime as _dt
    return (_dt.date.fromisoformat(data_iso) - _dt.timedelta(days=dias)).isoformat()


RX_IMPRENSA_SOLTA = re.compile(r"(?:(?<=^)|(?<=\s))IMPRENSA\s+(?!OFICIAL)(?=[A-ZÀ-Ýa-zà-ú])")


def _limpar(txt, limite):
    txt = RX_MARCA_DAGUA.sub(" ", txt)  # marca d'água "IMPRENSA" que o PDF mistura ao texto
    txt = RX_IMPRENSA_SOLTA.sub("", txt)
    txt = re.sub(r"\s+", " ", txt).strip(" .;:-–,")
    txt = re.sub(r"^[“\"']+|[”\"']+$", "", txt).strip()
    return (txt[:limite].rsplit(" ", 1)[0] + "…") if len(txt) > limite else txt


def _texto_legivel(t):
    """Texto integral para leitura: sem marca d'água, sem espaços de alinhamento, quebras preservadas."""
    t = RX_MARCA_DAGUA.sub(" ", t)
    t = RX_IMPRENSA_SOLTA.sub("", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n[ \t]+", "\n", t)
    # junta linhas quebradas pelo PDF no meio da frase (próxima linha começa em minúscula)
    t = re.sub(r"(?<=[^\n.;:!?])\n(?=[a-zà-ú(])", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


ESPACOS = str.maketrans({c: " " for c in "\u00a0\u2007\u202f\u2009\u200a\u2002\u2003\u2004\u2005\u2006\u2008\u205f\u3000"})
RX_LARGURA_ZERO = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
# o "espaço de largura zero" às vezes é o único separador entre palavras ("LEI Nº 2.103, DE 14 DE\u200bJANEIRO DE 2025"):
# apagado, a data vira "DEJANEIRO" e a lei some. Vira espaço quando um dos lados é palavra de data ou conectivo; no
# resto (antes de pontuação, no meio de nomes: "PEREI\u200bRA") é apagado.
SEPARA_ZW = {"DE", "DA", "DO", "DOS", "DAS", "E", "JANEIRO", "FEVEREIRO", "MARÇO", "MARCO", "ABRIL", "MAIO", "JUNHO",
             "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"}
RX_ZW_ENTRE = re.compile(r"(\w+)[\u200b\u2060](?=(\w+))")


def _zw_espaco(m):
    return m.group(1) + (" " if m.group(1).upper() in SEPARA_ZW or m.group(2).upper() in SEPARA_ZW else "")


def _limpar_pagina(t):
    # o PDF da Imprensa usa espaços "não separáveis" no início das linhas ("\xa0DECRETO Nº..."): viram espaço comum,
    # senão o cabeçalho do ato não é reconhecido (era a causa de decretos fora do ementário)
    t = RX_LARGURA_ZERO.sub("", RX_ZW_ENTRE.sub(_zw_espaco, (t or "").translate(ESPACOS)))
    t = RX_TOPO.sub("", t)
    return RX_RODAPE.sub("", t)


# ---------------------------------------------------------------- diários até 2007
# De 1998 a 2005 a página é escaneada: o "Nº" sai "N*", "N?" ou "N'", e o mês escrito à máquina sai "suLmo". E as portarias
# traziam a sigla do órgão junto do nome: "SEINF/DPAF/PORTARIA Nº 1983/2002", "PORTARIA/GAB/SEAD Nº 539 DE 15 DE JULHO...".
# Estas regras põem o cabeçalho na forma de hoje ("PORTARIA Nº 1983/2002/SEINF/DPAF"), só para reconhecer o ato.
ANTIGO_ATE = "2008"
# siglas daquele tempo -> órgão que hoje responde pelo assunto (os nomes dos filtros do site)
SIGLAS_ANTIGAS = {"SECD": "SEED", "SEAD": "SEGAD", "SOSP": "SEINF", "SEOSP": "SEINF", "SEAAB": "SEADI", "SEAPA": "SEADI",
                  "GM": "Casa Militar", "PROGE": "PGE", "FEMACT": "FEMARH", "IPEM": "IPEM", "TCE": "Tribunal de Contas", "CORREGEPOL": "Polícia Civil",
                  "CIVIL": "Governadoria / Casa Civil", "DER": "SEINF"}  # DER: extinto em 2002 (Lei nº 332), absorvido pelas Obras
# quem assina diz o órgão quando o cabeçalho não traz sigla ("O PROCURADOR-GERAL DE JUSTIÇA..., no uso de suas atribuições")
_SEC = r"SECRETARI[OA] (?:DE ESTADO |ESTADUAL )?(?:D[AEO]S? )?(?:ESTADO D[AE] )?"
AUTORIDADES = [(re.compile(rx), orgao) for rx, orgao in [
    (r"PROCURADORA?\W{1,3}GERAL D[EA] JUSTICA", "Ministério Público"), (r"PROCURADORA?\W{1,3}GERAL D[OE] ESTADO", "PGE"),
    (r"PRESIDENTE D[OA] (?:EGREGIO |COLENDO )?TRIBUNAL DE CONTAS", "Tribunal de Contas"),
    (r"PRESIDENTE D[OA] (?:EGREGIO |COLENDO )?TRIBUNAL DE JUSTICA", "Tribunal de Justiça"),
    (r"PRESIDENTE DA (?:MESA DA )?ASSEMBLEIA", "Assembleia Legislativa"), (r"DEFENSORA? PUBLIC[OA]\W{1,3}GERAL", "Defensoria Pública"),
    (_SEC + "FAZENDA", "SEFAZ"), (_SEC + "SAUDE", "SESAU"), (_SEC + "ADMINISTRACAO", "SEGAD"), (_SEC + "EDUCACAO", "SEED"),
    (_SEC + "SEGURANCA", "SESP"), (_SEC + "JUSTICA", "SEJUC"), (_SEC + "AGRICULTURA", "SEADI"), (_SEC + "(?:OBRAS|INFRA)", "SEINF"),
    (_SEC + "PLANEJAMENTO", "SEPLAN"), (_SEC + "TRABALHO", "SETRABES"),
    (r"COMANDANTE\W{1,3}GERAL D[AO] POLICIA MILITAR", "Polícia Militar"), (r"COMANDANTE\W{1,3}GERAL DO CORPO DE BOMBEIROS", "Corpo de Bombeiros"),
]]
# resoluções e instruções: o conselho ou o órgão que assina (o título da seção do diário antigo costuma ser de outro órgão)
COLEGIADOS = [(re.compile(rx), orgao) for rx, orgao in [
    (r"TRIBUNAL DE CONTAS", "Tribunal de Contas"), (r"DEFENSORIA PUBLICA", "Defensoria Pública"),
    (r"COLEGIO DE PROCURADORES|CONSELHO SUPERIOR DO MINISTERIO PUBLICO|PROCURADORA?\W{1,3}GERAL D[EA] JUSTICA", "Ministério Público"),
    (r"UNIVERSIDADE ESTADUAL DE RORAIMA|EDUCACAO SUPERIOR DE RORAIMA|\bFESUR\b|INSTITUTO SUPERIOR DE EDUCACAO", "UERR"),
    (r"CONSELHO ESTADUAL D[AE] ASSISTENCIA SOCIAL|INTERGESTORA.{0,250}ASSISTENCIA SOCIAL|\bCEAS\b", "SETRABES"),
    (r"CONSELHO ESTADUAL DE SAUDE|INTERGESTORES? BIPARTITE", "SESAU"), (r"CONSELHO ESTADUAL DE TRANSITO|\bCETRAN\b", "DETRAN"),
    (r"CONSELHO ESTADUAL DE (?:EDUCACAO|CULTURA)|MAGISTERIO PUBLICO ESTADUAL", "SEED"), (r"JUNTA COMERCIAL", "JUCERR"),
    (r"ESTRADAS DE RODAGEM|CONSELHO RODOVIARIO", "SEINF"), (r"\bFEMACT\b|FUNDACAO (?:ESTADUAL )?D[EO] MEIO AMBIENTE", "FEMARH"),
    (r"CONSELHO DE PROCURADORES DO ESTADO", "PGE"), (r"DESENVOLVIMENTO RURAL SUSTENTAVEL", "SEADI"),
    (r"CAMARA DE JULGAMENTO|RECURSOS FISCAIS", "SEFAZ"), (r"INSTITUTO SUPERIOR DE SEGURANCA", "SESP"),
]]
# repartições internas: sozinhas, não dizem de que órgão é a portaria
SIGLAS_INTERNAS = {"GAB", "GABINETE", "DEPLAF", "DPAF", "DPLAF", "DEPAF", "DCCP", "DRH", "CPG", "DCE", "PRES", "PRESI",
                   "PRESIDENCIA", "UGAM", "CPL", "DAF", "DEO", "DEIT", "CONJUNTA", "DIRETORIA"}
_SIGLA = r"(?!N[O0]?\b|D[EAO]S?\b|INTERNA|NORMATIVA)[A-ZÇÃÕÉÍÓÚÂÊÔ][A-ZÇÃÕÉÍÓÚÂÊÔ.]*(?: (?!PORTARIA|N[O0]?\b)[A-ZÇÃÕÉÍÓÚÂÊÔ]{2,}){0,2}"
RX_LINHA_ANTIGA = re.compile(r"^[ \t]*(?P<antes>[^\n]{0,45}?)(?P<tipo>LEI[ \t]*COMPLEMENTAR|LE[I1l|](?![A-Za-zÀ-ú]{3})|DECRETO[ \t]+LEGISLATIVO|"
                             r"DECRETO|PORTARIA[ \t]+CONJUNTA|PORTARIA|RESOLU[CÇ][AÃ]O|INSTRU[CÇ][AÃ]O[ \t]+NORMATIVA)"
                             r"(?P<depois>[^\n]{1,500})$", re.M)
RX_SIGLAS_ANTES = re.compile(r"^" + _SIGLA + r"(?:\s?[/\-–]\s?" + _SIGLA + r"){0,3}$")
RX_NAO_SIGLA = re.compile(r"\b(?:ANEXO|ERRATA|EXTRATO|RESUMO|NOVA|PRESENTE|ORDEM|DECRETO|LEI|CONSIDERANDO|RESOLVE|TORNAR|D[AEO]S?|N[AO]S?|PEL[AO]S?|EST[AE]|EM|COM|E|OU)\b")
RX_SIGLAS_DEPOIS = re.compile(r"^\s?[/\-–. ]\s?(?:(?:INTERNA|NORMATIVA)\s?[/\-– ]\s?)?(?P<s>" + _SIGLA + r"(?:\s?[/\-–]\s?" + _SIGLA + r"){0,4})?"
                              r"\s?[/\-–,]?\s?(?=N\W|N[º°oO0]|\d)")
RX_N_TORTO = re.compile(r"^\s*[/\-–]?\s*(?:DE\s+)?N\s*[^\w\s]{0,3}\s*(?:[º°o]{1,2}|[OC0€](?=[\s.,]))?[^\w\s]{0,3}\s*(?:[º°o]\s+)?(?=\d)", re.I)
RX_ORDINAL_TORTO = re.compile(r"^\s*N\s?(?:[.,]\s?[-–]?|[-–])\s?(?:\d{1,2}|[a-zA-Z])\s+(?=\d{2,4}\b|\d{1,2}\.\d{3}\b)")
RX_SEM_N = re.compile(r"^\s+(?=\d{1,2}[. ]?\d{0,3}(?:-[A-Z])?\s+(?:de|DE|De)\s*\d{1,2}\s)")
RX_NUM_ANTIGO = re.compile(r"^\d[\d.,]*(?:\s?[-–]\s?[A-Z](?![A-Za-z]))?(?:\s?/\s?\d{2,4})?")
RX_DATA_TORTA = re.compile(r"(?P<d>\d{1,2})\s?[º°o]?\.?\s*(?:d[ec]|D[Ee])?\s*(?P<mes>[A-Za-zÀ-ú=|!]{3,13})\s*\.?\s*(?:d[ec]|D[Eer])?\s*\.?\s*"
                           r"(?P<ano>[12=zZ][\dOoIl€$S=]{2,3})(?!\w)")
NOME_MES = ["", "JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO",
            "NOVEMBRO", "DEZEMBRO"]


def _siglas_tortas(cab):
    """Siglas do cabeçalho com os enganos mais comuns da leitura: "GABINETE CIVIL", "TCEIRRI", "JOSP/DPAF" (SOSP)."""
    t = re.sub(r"\bGAB(?:INETE)?\.? ?CIVIL", "GAB/CIVIL", normalizar(cab))
    t = re.sub(r"\bTCE[^A-Z\d]?[IVU]?R[A-Z]{0,2}\b", "TCE/RR", t)
    return re.sub(r"(?<=[/\- ])(?!SEINF|SOSP|SEOSP)[A-Z\d]{1,5}/(?:DPA[FP]|DA[FP]F|DPLAF)\b", "SOSP/DPAF", t)


def _verbo_de_hoje(ementa):
    return RX_FICA.sub(lambda m: VERBO_HOJE[m[1]], normalizar(ementa).strip(" “\"'"))


def _sem_topo_antigo(texto):
    linhas = texto.split("\n")
    for i, linha in enumerate(linhas[:4]):
        if RX_TOPO_ANTIGO.match(linha):
            return "\n".join(linhas[:i] + linhas[i + 1:])
    return texto


def _mes_parecido(nome, mes_edicao):
    """Mês de nome mais parecido com o lido; no empate (JUNHO x JULHO), o mais perto da data do diário."""
    import difflib
    n = normalizar(nome)
    nota, _, mes = max((round(difflib.SequenceMatcher(None, n, m).ratio(), 2), -((mes_edicao - i) % 12), i) for m, i in MESES.items())
    return mes if nota >= 0.6 else None


def _data_por_extenso(linha, data_edicao):
    """Conserta a data do cabeçalho quando a leitura errou letra do mês ou algarismo do ano ("06 DE suLmo DE 2001")."""
    n = normalizar(linha)
    certa = next((x for x in RX_DATA_EXT.finditer(n) if _mes(x.group(2))), None)
    ano_ed, mes_ed = int(data_edicao[:4]), int(data_edicao[5:7])
    if certa and 1988 <= int(certa.group(3)) <= ano_ed:  # data legível: fica, mesmo antiga (ex.: lei de 1992 republicada em 1999)
        return linha
    for m in RX_DATA_TORTA.finditer(linha):
        mes = _mes_parecido(m["mes"], mes_ed)
        if not mes or not 1 <= int(m["d"]) <= 31:
            continue
        iguais = lambda a: sum(x == y for x, y in zip(m["ano"], str(a)))
        if max(map(iguais, (ano_ed, ano_ed - 1))) < 2:
            continue
        ano = ano_ed if (mes, int(m["d"])) <= (mes_ed, int(data_edicao[8:10])) else ano_ed - 1
        return linha[:m.start()] + f"{m['d']} DE {NOME_MES[mes]} DE {ano}" + linha[m.end():]
    return linha


# topo das páginas antigas: "BOA VISTA, 19 DE OUTUBRO DE 2001   Diário Oficial   PÁG. 07"
RX_TOPO_ANTIGO = re.compile(r"^[^\n]{0,70}(?:\bVISTA\b[^\n]{0,90}\bP?[ÁA]G\b|\bP?[ÁA]G\b[^\n]{0,70}\bVISTA\b)[^\n]{0,40}$", re.I)
RX_SOBRA_INICIO = re.compile(r"^[\W_ºª°]*(?:[a-z\d]\W?\s+(?=[A-ZÀ-Ý]))?")  # "º Ficam", "r É ponto facultativo"
RX_VIGENCIA = re.compile(r"\b(?:Est[ea]|[OA]\s+presente)\s+(?:Decreto|Portaria|Resolu\w+|Ato)\s+(?:entra|ter[áa])|\bRevog\w+[- ]se\b|"
                         r"\bPal[áa]cio\s+Sen", re.I)
RX_FIM_DO_ARTIGO = re.compile(r"\s*(?:\bArt\w{0,4}\W{0,3})?\s*(?:\b\d\s?[º°ªo*\"']?\W{0,6})?$")
# "Art. 1º" como sai das páginas escaneadas: "Art.lo -", "Artl" -", "Am. 1º -", "Art. io -"
RX_ART1_ANTIGO = re.compile(r"^\W{0,4}A[rmn][tifl]{0,2}\W{0,3}\s?(?:[1lIiTt](?:[º°o0*\"'•a9]{1,2}|\b)|[ÉE]º)\W{0,6}\s*", re.M)
# decreto antigo sem ementa: "Fica nomeada a servidora..." e "Fica criada a Escola..." dizem o mesmo que "Nomear" e "Cria"
VERBO_HOJE = {"NOME": "NOMEAR", "NONE": "NOMEAR", "EXONER": "EXONERAR", "DISPENS": "DISPENSAR", "DESIGN": "DESIGNAR", "AGREG": "AGREGAR",
              "REVERT": "REVERTER", "REFORM": "TRANSFERIR PARA A RESERVA", "PROMOV": "PROMOVER", "TRANSFER": "TRANSFERE",
              "CRI": "CRIA", "INSTITU": "INSTITUI", "DECLAR": "DECLARA", "RATIFIC": "APROVA A RATIFICACAO", "APROV": "APROVA",
              "FIX": "FIXA", "REGULAMENT": "REGULAMENTA", "ESTABELEC": "ESTABELECE", "DELEG": "DELEGA", "PRORROG": "PRORROGA",
              "ALTER": "ALTERA", "REVOG": "REVOGA", "DENOMIN": "DECLARA A DENOMINACAO", "HOMOLOG": "APROVA A HOMOLOGACAO"}
RX_SUJEIRA_INICIO = re.compile(r"^\W*(?:\w{1,2}\W+)?(?=[A-Z]{3})")
RX_NORMA_ANTIGA = re.compile(NORMATIVO_INICIO.pattern + r"|^(?:INTRODUZ|REDUZ|CONCEDE|AUTORIZA|TRANSFORMA|EXTINGUE|ACRESCE|INCLUI|EXCLUI|"
                             r"SUSPENDE|DETERMINA|MODIFICA|DA |TORNA|ESTENDE|CRIAD|AMPLIA|ADOTA|TRANSFERE|RATIFICA|RETIFICA|HOMOLOGA|DENOMINA|"
                             r"ORGANIZA|IMPLANTA|PROIBE|VEDA|OBRIGA|CONVOCA|CREDENCIA|DESCENTRALIZA|CONVALIDA|REAJUSTA|RENOVA|REESTRUTURA|"
                             r"INSTALA|LIMITA|INCORPORA|ISENTA|QUALIFICA|CONSTITUI|APLICA|ATRIBUI|PERMITE|ANTECIPA|DISPENSA|REGULARIZA|"
                             r"RESTABELECE|SUBORDINA|SUBSTITUI|TOMBA|FICA TOMBAD|UNIFICA|VINCULA|ABRE|OFICIALIZA|INTERVEM|DECRETA)")
RX_FICA = re.compile(r"^(?:E|SAO|FICAM?)\s+(" + "|".join(VERBO_HOJE) + r")[AI]D[OA]S?\b")
RX_CORPO_ANTIGO = re.compile(r"\bGOV\w*\s+(?:D[OEA]\s+)?\w|\bD ?E ?C ?R ?E ?T ?A\b|\bR ?E ?S ?O ?L ?V ?E\b")
RX_DECRETO_SEM_N = re.compile(r"^\s*\S{1,3}?\s*(?=\d[\d.]{2,5}\s?[-–—]\s?[EP]\b)")


def _num_decreto(t):
    """Número do decreto como sai hoje: "2614 — E", "2635 E", "2004E", "1-869-E" e "2121-6 de" viram "2614-E", "2635-E"..."""
    t = re.sub(r"^\d\s(?=\d(?:\s?[.,:]\s?|\s?)\d\s?\d\s?\d\s?[-–—_]\s?E\b)", "", t)  # "2 5.662-E": o 2 é o "º"
    t = re.sub(r"^([1-9])(\s?[.,:;]{0,2}\s?)([\dIlO|!])\s?([\dIlO|!])\s?([\dIlO|!])\s?[-–—_]\s?E\b",  # "4 . 6 9 8-E", "4.,187-E", "5.6I7-E"
               lambda m: f"{m[1]}{'.' if m[2] else ''}{re.sub('[Il|!]', '1', m[3] + m[4] + m[5]).replace('O', '0')}-E", t)
    t = re.sub(r"^(\d)[-,](?=\d{3}\b)", r"\1.", t)
    t = re.sub(r"^(\d)\s+(?=\d{3}\s*[-–—]*\s*E\b)", r"\1.", t)  # "2 614-E"
    t = re.sub(r"^(\d[\d.]*)\s*[-–—]+\s*[FÉ]?([EPep])(?=de\b|DE\b|\W|$)", lambda m: f"{m[1]}-{m[2].upper()}", t)
    t = re.sub(r"^(\d[\d.]*)\s*([EP])(?=\s*,?\s*(?:de|DE|De)\b)", r"\1-\2", t)
    t = re.sub(r"^(\d[\d.]{2,5})-[6£€](?=\s+(?:de|DE)\b)", r"\1-E", t)
    m = re.match(r"^(\d[\d.]*)\s?-\s?[BFRS8ghzx6ÉÈÊ€£K](?=de\b|DE\b|\W|$)", t)
    if m and 1800 <= int(m[1].replace(".", "") or 0) < 10000:  # o sufixo -P só existe em números menores
        t = f"{m[1]}-E{t[m.end():]}"
    return re.sub(r"^(\d[\d.]*-[EP])(?=[a-zA-Z])", r"\1 ", t)


# texto da portaria na mesma linha do cabeçalho: "SEINF/DPAF/PORTARIA DE Nº 1983/2002 - Designar o servidor..."
_VERBOS_PORTARIA = ("Designar|Autorizar|Nomear|Exonerar|Conceder|Tornar|Lotar|Remover|Dispensar|Prorrogar|Homologar|Constituir|Instituir|"
                    "Interromper|Suspender|Transferir|Retificar|Determinar|Delegar|Aprovar|Instaurar|Substituir|Revogar|Colocar|Ceder|"
                    "Alterar|Cessar|Fixar|Atribuir|Elogiar|Aplicar|Retornar|Credenciar|Remanejar|Reconduzir|Readaptar|Redistribuir|"
                    "Aposentar|Relotar")
RX_TEXTO_NA_LINHA = re.compile(r"\s*[-–—.:,]{1,2}\s*(?=(?:" + re.sub(r"r(?=\||$)", "r?", _VERBOS_PORTARIA) + "|" + _VERBOS_PORTARIA.upper()
                               + r")\b)|\s+(?=(?:" + _VERBOS_PORTARIA + r")\b)")


RX_TIPO_TORTO = re.compile(r"^(?P<antes>[^\n]{0,26}?)(?<![A-Za-zÀ-ú\d])(?P<tipo>[DP][A-ZÀ-Ý\d|!]{5,8})(?=[^A-Za-zÀ-ú\d\n]{0,3}(?:[NMI]\W|[NM][º°oO0]|II?[»>°º]|GAB|[º°]|\d)[^\n]{0,24}?\d)", re.M)
# começo de linha com a sigla da Casa Civil e do Tribunal de Contas como a leitura as entrega: "Gab.Civil-PORTARIA", ":E/RR/PORTARIA"
RX_CASA_CIVIL = re.compile(r"^\W{0,3}[Gg]?[Aa][Bb]\.?\s?[Cc][Ii][Vv][Ii][Ll]\s?[-–—/.]?\s?(?=PORTARIA)", re.M)
RX_TRIBUNAL = re.compile(r"^\W{0,3}(?:T?[CG]?\W?E|TC)\W{1,2}[RP]R\s?[-–—/]\s?(?=PORTARIA)", re.M)


def _tipo_torto(m):
    """"DESRETO Nº 5.284-E", "PORIARIA Nº 2236-P": uma letra errada escondia o ato. Só vale seguida de número."""
    import difflib
    lida = normalizar(m["tipo"]).replace("1", "I").replace("0", "O").replace("4", "A").replace("|", "I").replace("!", "I")
    if lida.startswith(("DECRETA", "DECRETO", "PORTARIA", "PORTUARI")):  # certa, ou com o "N" colado ("PORTARIAN.º 216")
        return m.group(0)[:m.start("tipo") - m.start()] + (lida if lida in ("DECRETO", "PORTARIA") else m["tipo"])
    for certa in ("DECRETO", "PORTARIA"):
        if difflib.SequenceMatcher(None, lida, certa).ratio() >= 0.8:
            return m["antes"] + certa
    return m.group(0)


def _arrumar_antigo(texto, data_edicao):
    def troca(m):
        antes, tipo, depois = m["antes"].strip(" \t.,:;'\"“”*_|~•·-–/"), m["tipo"], m["depois"]
        siglas = ""
        if len(antes) <= 2 and antes not in ("O", "o", "A", "a", "E", "e", "Do", "DO", "Ao", "AO", "No", "NO") and tipo[:2] in ("LE", "DE"):
            antes = ""  # sujeira do papel antes do cabeçalho
        if antes:
            if not tipo.startswith("PORTARIA") or not RX_SIGLAS_ANTES.match(antes) or RX_NAO_SIGLA.search(antes):
                return m.group(0)
            siglas = antes
        if tipo.startswith("PORTARIA"):
            s = RX_SIGLAS_DEPOIS.match(depois)
            if s:
                siglas, depois = "/".join(filter(None, (siglas, s["s"]))), depois[s.end():]
        depois = re.sub(r"\b(de|DE|De)(?=\d)", r"\1 ", depois)  # "de31 de março"
        depois = re.sub(r"^(\D{0,8})(\d(?: \d){1,3})(?=\s?[-–/]|\s+(?:de|DE|De)\b|$)(\s?/\s?[12] \d \d \d\b)?",
                        lambda x: x[1] + (x[2] + (x[3] or "")).replace(" ", ""), depois)  # "Nº 0 3 9 / 2 0 0 2"
        depois = re.sub(r"\b(\d{1,2})[!|'’.]{1,2}(?=\s*(?:de|DE)\s+[A-Za-zç]{3,9}\b)", r"\1", depois)  # "31! de março"
        if tipo == "DECRETO":
            depois = re.sub(r"(?<=[\sº°.*'])[Il](?=[.,]?\d{3}\s?[-–—]\s?[EP]\b)", "1", depois, count=1)  # "Nº I845-E"
            depois = re.sub(r"^(\D{0,8})(\d.*)$", lambda x: x[1] + _num_decreto(x[2]), depois)
        if tipo[:2] == "LE" or RX_ORDINAL_TORTO.match(depois) and not re.match(r"\D*\d{1,2}\s+\d{3}\s?[-–]", depois):
            depois = RX_ORDINAL_TORTO.sub("Nº ", depois)  # "LEI N.2 377", "LEI N.a 379": o "º" lido como número ou letra
        n = RX_N_TORTO.match(depois) or (RX_SEM_N.match(depois) if tipo[:2] in ("LE", "DE") else None) or (
            RX_DECRETO_SEM_N.match(depois) if tipo == "DECRETO" else None) or (re.match(r"\s*(?=\d)", depois) if siglas else None)
        if not n:
            return m.group(0)
        resto = _arrumar_cab(re.sub(r"(?<=\d),(?=\d{3}\b)", ".", depois[n.end():], count=1))
        resto = re.sub(r"^(\d[\d.]*)\.(?=(?:de|DE)\b)", r"\1 ", resto)  # "9.804.DE 30 DE JUNHO"
        num = RX_NUM_ANTIGO.match(resto)
        if not num:
            return m.group(0)
        tipo = re.sub(r"\s+", " ", re.sub(r"^LE[1l|]", "LEI", tipo)).replace("LEICOMPLEMENTAR", "LEI COMPLEMENTAR")
        if tipo.startswith("PORTARIA"):
            siglas = re.sub(r"\s*[/\-–]\s*", "/", siglas).strip("/. ")
            fim = resto[num.end():]
            corpo = RX_TEXTO_NA_LINHA.search(fim[:80])
            if corpo:
                fim = fim[:corpo.start()] + "\n" + fim[corpo.end():]
            return f"{tipo} Nº {num.group(0).rstrip('.,') if siglas else num.group(0)}{'/' + siglas if siglas else ''}{fim}"
        return _data_por_extenso(f"{tipo} Nº {resto}", data_edicao)
    texto = RX_TRIBUNAL.sub("TCE/RR/", RX_CASA_CIVIL.sub("GAB/CIVIL/", RX_TIPO_TORTO.sub(_tipo_torto, _juntar_partido(texto))))
    return _juntar_data(RX_LINHA_ANTIGA.sub(troca, texto))


def _juntar_partido(texto):
    """Cabeçalho picado em várias linhas: "DECRETO" / "N.°" / "81 - P - de 02" / "de" / "Junho" / "de" / "2003."."""
    linhas = texto.split("\n")
    for i, linha in enumerate(linhas):
        if linha.strip() != "DECRETO":
            continue
        partes = []
        for parte in linhas[i + 1:i + 11]:
            parte = parte.strip()
            if len(parte) > 45 or re.match(r"[\"“]|[OA] GOVERNADOR|Abre|ABRE|Art", parte):
                break
            partes.append(parte)
            junto = " ".join(p for p in partes if p)
            if re.search(r"\d.*\b(?:19|20)\d\d\W*$", junto) or re.match(r"(?i)(?:DE )?(?:19|20)\d\d\W.*\bDE [A-ZÇ]{4,}(?: DE)?$", junto):
                # o ano subiu: "DE 2004." / "N°6114-E DE 17 DE DEZEMBRO"; "2004." / "N°6125-E DE 23 DE" / "DEZEMBRO" / "DE"
                junto = re.sub(r"(?i)^(?:DE )?((?:19|20)\d\d)\W+(.*?)(?: DE)?$", r"\2 DE \1.", junto)
                junto = re.sub(r"^(?:[iIlTJ]?V|W|M|H|N[a-z*])[\W_º]{0,3}\s?(?=[\dI])", "N° ", junto)
                if re.match(r"N\W{0,4}(?:[º°o]\W{0,3})?\s*\d", junto):
                    linhas[i:i + 1 + len(partes)] = [f"DECRETO {junto}"] + [""] * len(partes)
                    if "".join(linhas[i + 1 + len(partes):i + 2 + len(partes)]).strip().upper() == "DE":
                        linhas[i + 1 + len(partes)] = ""
                break
    return "\n".join(linhas)


RX_CAB_SEM_DATA = re.compile(r"^(?:LEI(?: COMPLEMENTAR)?|DECRETO|PORTARIA) Nº \d[^\n]{0,60}$")


def _juntar_data(texto):
    """A data do cabeçalho às vezes cai na linha de baixo: "DECRETO Nº 6.178-E DE 4 DE" / "FEVEREIRO DE 2005"."""
    linhas = texto.split("\n")
    for i in range(len(linhas) - 1):
        cab, prox = linhas[i].rstrip(), linhas[i + 1].strip()
        if RX_CAB_SEM_DATA.match(cab) and prox and not RX_DATA_CAB.search(cab):
            junto = f"{cab} {prox}"
            m = RX_DATA_CAB.search(junto)
            if m and len(cab) - 14 <= m.start() <= len(cab) + 1 < m.end():
                linhas[i], linhas[i + 1] = junto[:m.end()], junto[m.end():].strip()
    return "\n".join(linhas)


def _primeira_rotina(D):
    for rot, rx in ROTINA_REGRAS:
        if rx.search(D):
            return rot
    return ""


# ementário: o que não é norma de verdade (designações, comissões, cessões, nomeações...)
NAO_NORMATIVO = R(r"NOMEACAO|NOMEIA|NOMEAR|DESIGNA|EQUIPE|COMISSAO|COMITE|GRUPO DE TRABALHO|GESTOR|FISCA(?:L|IS) D[EO]S? CONTRATO|"
                  r"FISCAL TITULAR|FISCAIS|INDICACAO|INDICA |EXONERA|FUNC(?:AO|OES) GRATIFICADA|CARGOS? EM COMISSAO|"
                  r"SUBSTITU|LOTACAO|LOTA |CESSAO|CEDE |CEDER|AGREGA|PARTICIPAR|CONSELHO DE (?:JUSTIFICACAO|DISCIPLINA)|"
                  r"SINDICANCIA|PROCESSO ADMINISTRATIVO DISCIPLINAR|MEMBROS?\b|PRORROGACAO DO PRAZO DE VALIDADE|"
                  r"EXERCICIO DE FUNCAO|INTERESSE POLICIAL|AFASTAMENTO|LICENCIAMENTO|DESLIGAMENTO|EXCLUSAO DE ALUNO|"
                  r"FREQUENTAR|AUTORIZACAO DE POLICIA|REVERSAO|ESCALA|\bCPF\b|\bLTDA\b|CNPJ|MATRICULA")
PESSOAL_DIRETO = R(r"^(?:NOMEAR|EXONERAR|TORNAR SEM EFEITO|DECLARAR VAG|DESIGNAR|DISPENSAR|APOSENTAR|CONCEDER APOSENT|"
                   r"TRANSFERIR|PROMOVER|REVERTER|REINTEGRAR|AGREGAR|CEDER|LOTAR|REMOVER|RECONDUZIR)")
FORMULA = {"LEI": R(r"SANCIONO|PROMULGO|PROMULGA A SEGUINTE|FACO SABER|FAZ SABER|PLENARIO APROVOU|"
                    r"ASSEMBLEIA LEGISLATIVA (?:DO ESTADO DE RORAIMA )?APROV|"
                    r"DECRETA E EU SANCIONO|NOS TERMOS DO ART\.? ?4[23]"),
           "DECRETO": R(r"\bDECRETA\b|D E C R E T A|NO USO D[AE]S? (?:ATRIBUI|SUAS)|CONFERE O ART"),
           "OUTRO": R(r"\bRESOLVE|R E S O L V E|\bRESOLVEM|NO USO D[AE]S? (?:ATRIBUI|SUAS|COMPETENCIA)|APROVOU|\bART\.? ?1")}
RX_ANO_NO_NUMERO = re.compile(r"^\s*N\S*\s*[\d.]+\s*(?:/\s*(\d{4}|\d{2})\b|,?\s+DE\s+(\d{4})\b)", re.I)
CRIA_ORGAO = R(r"^(?:INSTITUI|CRIA|DEFINE|REGULAMENTA|ESTABELECE|DISPOE SOBRE A (?:INSTITUICAO|CRIACAO|REGULAMENTACAO))"
               r"(?!.*(?:NOMEACAO|MEMBRO|CESSAO|SUBSTITUICAO|DESIGNACAO|INDICACAO))")


GERAL = R(r"DA OUTRAS PROVIDENCIAS|NO AMBITO D|AOS SERVIDORES|DOS SERVIDORES|SERVIDORES PUBLICOS|SERVIDOR PUBLICO|"
          r"ADMINISTRACAO PUBLICA|ORGAOS E ENTIDADES|PODER EXECUTIVO|REGULAMENTA|\bNORMAS\b|PROCEDIMENTOS|CRITERIOS|"
          r"REGIMENTO|REGULAMENTO|DIRETRIZES|POLITICA ESTADUAL|PROGRAMA ESTADUAL")
# pessoa identificada = documento com número (não basta citar "nome, cargo" num formulário de requerimento)
CONCRETO = R(r"\bCPF\b\W{0,6}[\dX*]|\d{3}\.\d{3}\.\d{3}-\d{2}|[*X]{3}\.\d{3}\.\d{3}|MATRICULA\W{0,6}(?:N\S{0,2}\W{0,3})?\d|"
             r"\bRG\W{0,6}\d")


REGULA = R(r"REGULAMENT|PROCEDIMENTOS?\b|CRITERIOS?\b|\bNORMAS\b|DIRETRIZ|DISCIPLINA|\bREGRAS\b|REGIMENTO")


def efeito_geral(D, segmento):
    """Norma de efeito geral e abstrato (vale para todos, cria regras): ementa normativa e genérica, texto com
    vários artigos ou capítulos e SEM pessoas identificadas (nome/CPF/matrícula). Ex.: o Decreto nº 23.267-E/2017,
    que 'dispõe sobre o pagamento de diárias aos servidores públicos estaduais', é norma, não rotina de diária."""
    if not NORMATIVO_INICIO.search(D) or PESSOAL_DIRETO.search(D) or not GERAL.search(D):
        return False
    if PORT_COMISSAO.search(D) or (NAO_NORMATIVO.search(D) and not CRIA_ORGAO.search(D)):
        return False  # composição de comissão, designação, nomeação...: efeito concreto
    if PESSOAL_INICIO.search(D) and not REGULA.search(D):
        return False  # "dispõe sobre a promoção de...", "declarar estáveis...": ato de pessoal, salvo se regulamenta
    s = normalizar(segmento[:20000])
    artigos = len(set(re.findall(r"\bART\.?\s*(\d{1,3})", s)))
    if artigos < 3 and "CAPITULO" not in s:
        return False
    a1 = re.search(r"\bART\.?\s*1\S{0,2}\s*[-–.]?\s*(.{0,60})", s)
    if a1 and re.match(r"(?:" + VERBOS_PESSOAL + r"|AUTORIZAR O AFASTAMENTO|CONCEDER)", a1.group(1)):
        return False  # "Art. 1º Autorizar o afastamento do servidor...": efeito concreto, mesmo com ementa genérica
    return not CONCRETO.search(s[:8000])


RX_VERBO_EMENTA = re.compile(r"^(?:Altera|Revoga|Inclui|Acrescenta|Disp[õo]e|Institui|Fixa|Cria|Autoriza|Denomina|"
                             r"Declara|Estabelece|Reconhece|Regulamenta|Modifica|Torna|Pro[íi]be|Obriga|Assegura|"
                             r"Garante|Concede|Abre|Aprova|Extingue|Transforma|Reajusta|Prorroga|Suspende|Ratifica)\b")


def parece_ementa(t):
    """Ementa de verdade é frase: muitas letras, não começa com título de tabela."""
    t = (t or "").strip()
    if len(t) < 15:
        return False
    amostra = [ch for ch in t[:200] if not ch.isspace()]
    letras = sum(ch.isalpha() for ch in amostra)
    digitos = sum(ch.isdigit() for ch in amostra)
    verbo = RX_VERBO_EMENTA.match(t)  # "Revoga a Lei nº 1.302, de 22 de janeiro de 2019": curta e cheia de números
    if letras < (0.55 if verbo else 0.7) * len(amostra) or digitos > (0.4 if verbo else 0.25) * len(amostra):
        return False
    return not re.match(r"^(?:DATA|NOME|CPF|MATR[IÍ]CULA|CARGO|ANEXO|TABELA|QUADRO|ITEM|N[º°]|ORD)\b", normalizar(t))


def norma_valida(especie, cab, ementa, segmento, tem_ementa, data_edicao=None):
    """Confirma que o cabeçalho é o ATO publicado, não uma citação, título de tabela ou anexo.
    Exige: data por extenso no cabeçalho, ano do número compatível, ementa de verdade e a fórmula
    de edição do ato (sanciono / decreta / resolve) no começo do texto."""
    data = _data_ato(cab)
    colegiado = especie in ("RESOLUCAO", "IN", "DELIBERACAO")
    if not data and colegiado and data_edicao:
        a = RX_ANO_NO_NUMERO.match(re.sub(r"^.*?(?=N\s*[º°.])", "", cab, count=1))  # "RESOLUÇÃO Nº 034/2026/CEAS-RR"
        ano = a and (a.group(1) or a.group(2))
        if ano and len(ano) == 4 and abs(int(ano) - int(data_edicao[:4])) <= 1:
            data = data_edicao
    if not data:
        return False
    if data_edicao and not (_menos_dias(data_edicao, 400) <= data <= _menos_dias(data_edicao, -3)):
        return False
    m = RX_ANO_NO_NUMERO.match(re.sub(r"^.*?(?=N\s*[º°.])", "", cab, count=1))
    if m:
        a = m.group(1) or m.group(2)
        if (len(a) == 4 and a != data[:4]) or (len(a) == 2 and a != data[2:4]):
            return False
    if not ((tem_ementa or colegiado) and parece_ementa(ementa)):
        return False
    chave = "LEI" if especie in ("LEI", "LEI_C") else "DECRETO" if especie == "DECRETO" else "OUTRO"
    return bool(FORMULA[chave].search(normalizar(segmento[:6000])))


def classificar(especie, cab, ementa, segmento, tem_ementa):
    """Devolve (tipo, rotina). 'ementa' é a ementa real ou o resumo do Art. 1º."""
    D = normalizar(ementa).strip(" “\"'")
    C = normalizar(cab)
    seg = normalizar(segmento[:900])
    suf = RX_SUFIXO.search(C)
    suf = suf.group(1) if suf else ""
    if especie in ("LEI", "LEI_C"):
        return ("Lei complementar" if especie == "LEI_C" else "Lei ordinária"), ""
    if especie == "DEC_LEG":
        return "Decreto legislativo (ALE)", ""
    if especie == "DECRETO":
        if not suf and re.search(r"PREFEITURA|MUNICIPI|MUNICIPAL", seg):
            return "Decreto municipal", ""
        if suf == "P" or PESSOAL_DIRETO.search(D):
            return "Decreto de pessoal", _primeira_rotina(D)
        if DEC_CARGOS.search(D):
            return "Decreto de cargos / estrutura", ""
        if DEC_CREDITO.search(D):
            return "Decreto orçamentário (créditos)", ""
        if NORMATIVO_INICIO.search(D) and DEC_EXECUCAO.search(D):
            return "Decreto regulamentar / normativo", ""
        if DEC_CALAMIDADE.search(D):
            return "Decreto de calamidade / emergência", ""
        if DEC_ORCAMENTO.search(D) and not NORMATIVO_INICIO.search(D):
            return "Decreto orçamentário (créditos)", ""
        if DEC_FISCAL.search(D):
            return "Decreto tributário / fiscal", ""
        if DEC_PONTO.search(D):
            return "Decreto de ponto facultativo / feriado", ""
        if DEC_IMOVEL.search(D) and not PESSOAL_INICIO.search(D):
            return "Decreto de imóveis / desapropriação", ""
        if DEC_MILITAR.search(D) and not DEC_MILITAR_REGRA.search(D):
            return "Decreto de pessoal", _primeira_rotina(D)
        if efeito_geral(D, segmento):
            return "Decreto regulamentar / normativo", ""
        rotina = _primeira_rotina(D)
        if suf == "P" or rotina or PESSOAL_INICIO.search(D):
            return "Decreto de pessoal", rotina
        if NAO_NORMATIVO.search(D) and not CRIA_ORGAO.search(D):
            return "Outros decretos", ""
        if tem_ementa or NORMATIVO_INICIO.search(D):
            return "Decreto regulamentar / normativo", ""
        return "Outros decretos", ""
    if especie in ("PORTARIA", "PORT_CONJ"):
        if especie == "PORTARIA" and tem_ementa and efeito_geral(D, segmento):
            return "Portaria normativa", ""
        rotina = _primeira_rotina(D)
        if especie == "PORT_CONJ":
            return "Portaria conjunta", rotina
        if rotina:
            return "Portaria de pessoal", rotina
        if PORT_COMISSAO.search(D) and re.match(r"^(?:DESIGNA|INSTITUI|CONSTITUI|NOMEA|CRIA|ALTERA|COMPOR|INSTAURA|"
                                                r"DISPOE SOBRE A (?:DESIGNACAO|CONSTITUICAO|COMPOSICAO|CRIACAO))", D):
            return "Portaria de comissão / fiscalização", ""
        if suf == "P" or PESSOAL_INICIO.search(D):
            return "Portaria de pessoal", ""
        if PORT_COMISSAO.search(D) and not CRIA_ORGAO.search(D):
            return "Portaria de comissão / fiscalização", ""
        if (tem_ementa and NORMATIVO_INICIO.search(D) and not ATO_INDIVIDUAL.search(D)
                and (not NAO_NORMATIVO.search(D) or CRIA_ORGAO.search(D))):
            return "Portaria normativa", ""
        return "Outras portarias", ""
    if especie == "RESOLUCAO":
        return "Resolução", ""
    if especie == "IN":
        return "Instrução normativa", ""
    if especie == "DELIBERACAO":
        return "Deliberação", ""
    if especie == "EDITAL":
        alvo = C + " " + D
        if re.search(r"LICITA|PREGAO|CHAMAMENTO PUBLICO|CONCORRENCIA", alvo):
            return "Aviso de licitação", ""
        for rot, rx in EDITAL_REGRAS:
            if rx.search(alvo):
                return rot, ""
        return "Outros editais", ""
    return {"ADITIVO": "Termo aditivo", "CONVENIO": "Convênio / Parceria", "DISPENSA": "Dispensa / Inexigibilidade",
            "CONTRATO": "Extrato de contrato", "ATA_RP": "Ata de registro de preços",
            "HOMOLOGACAO": "Homologação / Adjudicação", "LICITACAO": "Aviso de licitação",
            "ERRATA": "Errata / Retificação", "AVISO": "Aviso / Comunicado"}[especie], ""


ESQUEMA_ATOS = """
DROP TABLE IF EXISTS atos;
DROP TABLE IF EXISTS atos_busca;
DROP TABLE IF EXISTS atos_texto;
CREATE TABLE atos (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,          -- data da edição (AAAA-MM-DD)
    data_ato TEXT,               -- data escrita no ato, quando houver
    especie TEXT NOT NULL,       -- grupo: Leis, Decretos, Portarias...
    tipo TEXT NOT NULL,          -- subtipo (filtro "Tipo de ato")
    rotina TEXT DEFAULT '',      -- '' = ato relevante; senão, o tipo de rotina de pessoal
    orgao TEXT DEFAULT '',       -- formato |SIGLA|
    edicao_id INTEGER NOT NULL,
    pagina INTEGER NOT NULL,
    meta_id INTEGER,             -- página (meta.id) onde o ato começa
    cabecalho TEXT,
    ementa TEXT,
    numero TEXT,                 -- ex.: 41.610-E ; 274/DETRAN/PRESI/GAB
    numero_base INTEGER,         -- ex.: 41610 ; 274 (para busca por número)
    numero_norm TEXT             -- ex.: 41610E ; 274 (forma única: '41.610-E', '41610-e'... = '41610E')
);
DROP TABLE IF EXISTS lacunas;
CREATE TABLE lacunas (          -- conferência da numeração: números que faltaram na sequência do ano
    familia TEXT, sufixo TEXT, numero INTEGER, ano INTEGER,
    situacao TEXT,               -- 'recuperado' (achado no texto dos diários) | 'nao_localizado'
    data TEXT, pagina INTEGER    -- onde foi achado
);
CREATE INDEX ix_atos_num ON atos(numero_norm);
CREATE INDEX ix_atos_edicao ON atos(edicao_id, id);  -- filtro "Nº do diário": sem ele, a busca lia a tabela inteira de cada ano
CREATE TABLE atos_texto (id INTEGER PRIMARY KEY, texto TEXT);   -- texto integral, só normas do ementário
CREATE INDEX ix_atos_data ON atos(data, id);
CREATE INDEX ix_atos_tipo ON atos(tipo, rotina, id);
CREATE INDEX ix_atos_especie ON atos(especie, rotina, id);
CREATE INDEX ix_atos_rotina ON atos(rotina, id);
-- busca no texto INTEIRO de cada ato (só o índice; o texto já está nas páginas)
CREATE VIRTUAL TABLE atos_busca USING fts5(
    cabecalho, ementa, corpo, content='', tokenize="unicode61 remove_diacritics 2"
);
"""


def numero_norm(numero):
    """Forma única do número para busca: '23.267-E', '23267-e', '23.267 E' -> '23267E'; '274/DETRAN' -> '274'."""
    m = re.match(r"\s*(\d[\d.]*)\s*(?:[-–]\s*([A-Za-z])\b)?", numero or "")
    if not m:
        return None
    try:
        return str(int(m.group(1).replace(".", ""))) + (m.group(2) or "").upper()
    except ValueError:
        return None


FAMILIA_CAB = {"decreto": ("DECRETO", r"DECRETO"), "lei": ("LEI", r"LEI(?!\s+COMPLEMENTAR)"),
               "lc": ("LEI_C", r"LEI\s+COMPLEMENTAR")}


def _num_flex(n):
    r"""41030 -> '41\.?\s?030' (aceita o ponto de milhar e quebras do PDF entre os grupos)."""
    t = str(n)
    grupos = []
    while t:
        grupos.insert(0, t[-3:])
        t = t[:-3]
    return r"\W{0,3}".join(grupos)


class _Forcado:
    """Imita o 'match' do cabeçalho para um ato recuperado pela conferência da numeração."""
    def __init__(self, ini, fim, tipo, resto):
        self._i, self._f, self._g = ini, fim, {"tipo": tipo, "resto": resto}

    def start(self):
        return self._i

    def end(self):
        return self._f

    def group(self, k):
        return self._g[k]


# O que pode vir antes do cabeçalho de um número que faltou. O PDF cola o cabeçalho em outras linhas:
# "(assinatura eletrônica)DECRETO Nº 28.583-E", "PÁG. 15 DECRETO Nº 29.578-E", "Governador do Estado de Roraima DECRETO
# Nº 28.684- E". Fica de fora só o que é citação ou título de anexo: "ANEXO ÚNICO DO DECRETO", "alterado pelo DECRETO".
_ESQUERDA_FORCADO = (r"(?<![A-Za-zÀ-ú])(?<!\bDO )(?<!\bDA )(?<!\bAO )(?<!\bNO )(?<!\bNA )(?<!\bO )(?<!\bPELO )"
                     r"(?<!\bPELA )(?<!\bdo )(?<!\bda )(?<!\bao )(?<!\bno )(?<!\bna )(?<!\bo )(?<!\bpelo )(?<!\bpela )"
                     r"(?<!\bE )(?<!\be )(?<!\bDOS )(?<!\bdos )")


def _cabecalhos_forcados(full, forcar):
    """Acha o cabeçalho de um número que faltou: 'DECRETO' em MAIÚSCULAS, mesmo colado a outro trecho (ver
    _ESQUERDA_FORCADO), seguido do número exato e da data com o mês em maiúsculas ('DE 2 DE JULHO DE 2026').
    Citações ('nos termos do Decreto nº 41.030-E, de 2 de julho de 2026') ficam de fora pelo mês em minúsculas
    e pela palavra que vem antes."""
    achados = []
    for fam, n, suf in forcar:
        especie, rx_tipo = FAMILIA_CAB[fam]
        sufixo = (r"\s*[-–]\s*" + suf + r"\b") if suf else r"(?![\d.])"
        rx = re.compile(_ESQUERDA_FORCADO + r"(?P<tipo>" + rx_tipo + r")\s*N\s*[º°o.]*\s*\.?\s*:?\s*"
                        + _num_flex(n) + sufixo + r"(?P<resto>[^\n]{0,300})", re.M | (re.I if False else 0))
        for m in rx.finditer(full):
            resto = m.group("resto")
            if not re.match(r"\s*,?\s*(?:DE|De)?\s*\d{1,2}[º°o]?\s+(?:DE\s+)?[A-ZÇÃÉÊÍÓÔÚ]{3,}\s+(?:DE\s+)?\d{4}", resto):
                continue
            num_txt = f"{n:,}".replace(",", ".") + (f"-{suf}" if suf else "")
            achados.append((_Forcado(m.start("tipo"), m.end(), m.group("tipo"), f" Nº {num_txt}{resto}"), especie))
            break
    return achados


# ---------------------------------------------------------------- leis já localizadas (config/publicacoes_externas.csv, no_doe)
# Há leis cujo cabeçalho nenhuma leitura reconhece (número escrito à mão, letra empastada) ou que saíram com o número trocado
# ("LEI Nº 191" no lugar da 192). Para elas, a planilha diz o diário, a página, o número certo, a data e a ementa oficial: o
# separador acha a ementa na página, mesmo com erros de leitura, e daí corta o texto da lei.
def leis_localizadas():
    """{endereço do PDF do diário: [{'pagina', 'tipo', 'numero', 'data_ato', 'ementa'}]}"""
    import externas
    por_pdf = {}
    for e in externas.ler():
        if e["situacao"] == "no_doe":
            pdf, _, pag = e["link"].partition("#page=")
            por_pdf.setdefault(pdf, []).append({"pagina": int(pag or e["pagina"]), "tipo": e["tipo"], "numero": e["numero"],
                                                "data_ato": e["data_ato"], "ementa": e["ementa"]})
    return por_pdf


def assinatura_localizadas(ano):
    """Código das leis da planilha publicadas no ano ("" se não há nenhuma): muda quando a planilha muda."""
    import hashlib
    leis = sorted((pdf, str(leis)) for pdf, leis in leis_localizadas().items() if f"/_edicoes/{ano}/" in pdf)
    return "-" + hashlib.sha256(repr(leis).encode()).hexdigest()[:12] if leis else ""


def _so_letras(t):
    """(letras e números sem acento, em maiúsculas; posição de cada um no texto)"""
    import unicodedata
    letras, pos = [], []
    for i, c in enumerate(t):
        d = unicodedata.normalize("NFD", c)[0].upper()
        if d.isalnum():
            letras.append(d)
            pos.append(i)
    return "".join(letras), pos


def _achar_ementa(texto, ementa):
    """Lugares da página onde a ementa aparece: [(semelhança de 0 a 1, posição)], do mais parecido ao menos.
    Compara grupos de 3 letras, para aguentar erro de leitura."""
    import difflib
    alvo = _so_letras(ementa)[0][:220]
    pagina, pos = _so_letras(texto)
    grupos = {alvo[i:i + 3] for i in range(len(alvo) - 2)}
    if len(grupos) < 12 or len(pagina) < 30:
        return []
    onde = [pagina[i:i + 3] if pagina[i:i + 3] in grupos else None for i in range(len(pagina) - 2)]
    notas = sorted(((len(set(onde[i:i + len(alvo)]) - {None}) / len(grupos), -i) for i in range(0, max(1, len(onde) - 20), 4)),
                   reverse=True)
    achados = []
    for nota, i in notas:
        if nota < max(0.5, 0.75 * notas[0][0]) or len(achados) == 4:
            break
        if all(abs(-i - j) > len(alvo) for _, j, _ in achados):
            semelhanca = lambda k: difflib.SequenceMatcher(None, pagina[k:k + 30], alvo[:30], autojunk=False).ratio()
            k = max(range(max(0, -i - 40), min(len(pagina) - 1, -i + 41)), key=semelhanca)
            achados.append((nota, -i, pos[k]))
    return [(nota, p) for nota, _, p in achados]


RX_CAB_LEI_TORTO = re.compile(r"^\W{0,6}(?:\w{1,2}\W{1,3})?(?:L\s?E\s?[I1l|]|COMPLEMENTAR)")
# resto do cabeçalho que a leitura pôs em outra linha: "Nº 085 DE 27 DE JULHO", "BRO DE 2002."
RX_SOBRA_CAB = re.compile(r"^\W*(?:N\s?[º°o.]*\s*\d+\W*)?(?:DE\s+)?(?:\d{1,2}\s*(?:DE\s+)?)?[A-ZÇ]{0,10}\W*(?:DE)?\s*(?:\d{4})?\W*$", re.I)


RX_CAB_TORTO = re.compile(r"^(?P<antes>[^\n]{0,28}?)(?P<tipo>DECRETO|PORTARIA)\b(?P<resto>[^\n]{0,110})$", re.M)
RX_CORPO_TORTO = R(r"^.{0,40}?\b(?:(?:O|A|SR|SRA)\.? (?:EXCELENTISSIM[OA] )?(?:SENHORA? )?(?:SECRETARI[OA]|GOVERNADORA?|VICE|PRESIDENTE|DIRETORA?|"
                   r"PROCURADORA?|COMANDANTE|DELEGAD[OA]|CORREGEDORA?|REITORA?|CHEFE|DEFENSORA?|SUPERINTENDENTE|CORONEL|TENENTE)|RESOLVE|DECRETA|"
                   r"ABRE NO ORCAMENTO|DISPOE SOBRE|(?:" + _VERBOS_PORTARIA.upper() + r") (?:[OA]S? |SEM |A PEDIDO|[A-Z]{3,} ))")
RX_NAO_CAB_TORTO = R(r"\b(?:QUE|PUBLICAD[OA]S?|REFERENTE|CONFORME|CITAD[OA]S?|ALTERA\w*|REVOGA\w*|D\.?O\.?E|DIARIO|CONSIDERANDO|ANEXO|DEST[AE]|PRESENTE|"
                     r"ENTRA\w*|LEGISLATIVO|SUPRA|ACIMA|ABAIXO|NESTA|MUNICIPAL|PRESIDENCIAL|FEDERAL|CONTRARIO|HOMOLOGA\w*)\b")
RX_PISTA_TORTA = R(r"\bN\b|\bN[O0]\b|GAB|SEA[DO]|\d{2,4}|\bDE\b|^\W*$")
RX_NUM_TORTO = re.compile(r"^\W{0,3}(?:D[EO]S?\s+)?(?:[NM]\W{0,4}(?:[º°oOe0]\W{0,3})?)?\s*(?P<num>\d{1,2}[.,]\d{3}|\d{2,4}|\d(?=\s?[/–-]))(?![\d%*])(?P<suf>\s?[-–—.]?\s?[EP](?![A-Za-zÀ-ú]))?"
                          r"(?P<ano>\s?/\s?(?:19|20)?\d\d(?!\d))?(?P<siglas>(?:\s?[-–/ ]\s?(?!D[EAO]\b)[A-Z]{2,16}\b){0,4})")


# preâmbulo de um ato, com qualquer autoridade: "O GOVERNO DO ESTADO..., no uso de suas atribuições", "O LIQUIDANTE ... RESOLVE"
RX_PREAMBULO_ANTIGO = R(r"\bUSO D[AEO]S?\b.{0,25}?\bATRIB|\b(?:SECRETARI[OA]|GOVERN\w+|DIRETORA?|PRESIDENTE|CHEFE|COMANDANTE|COORDENADORA?|PREFEIT[OA]|"
                        r"LIQUIDANTE|REPRESENTANTE|CORREGEDORA?|DEFENSORA?|PROCURADORA?)\b.{0,200}?\b(?:RESOLVE|DECRETA)\b")
RX_OUTRO_CAB = re.compile(r"^[^\n]{0,28}?(?:DECRETO|PORTARIA|LEI|RESOLUÇÃO|EXTRATO|EDITAL)\b[^\n]{0,20}\d", re.M)
RX_FRASE_ABERTA = R(r"(?:,|\b(?:[AOE]|[DN][AO]S?|DE|EM|COM|PEL[AO]S?|AS|OS|AOS?|SOBRE|CONFORME|ATRAVES|TERMOS|REFERENTE|CONSIDERANDO|SUPRACITAD[AO]))$")


def _tem_corpo(full, ini, fim, numerado):
    """O texto de um ato começa logo abaixo da linha? (e não é a citação de outro ato no meio de uma frase)"""
    trecho = full[fim:fim + 340]
    if RX_CORPO_TORTO.search(re.sub(r"\s+", " ", normalizar(trecho[:300])).strip()):
        return True
    antes = normalizar(full[max(0, ini - 120):ini]).strip()
    if not numerado or RX_FRASE_ABERTA.search(antes) or antes.endswith("ERRATA") or re.search(r"ONDE SE L", normalizar(trecho[:160])):
        return False
    outro = RX_OUTRO_CAB.search(trecho, 1)
    return bool(RX_PREAMBULO_ANTIGO.search(re.sub(r"\s+", " ", normalizar(trecho[:outro.start()] if outro else trecho))))


def _cabecalhos_tortos(full, cabs, data_edicao):
    """Diário antigo: decreto ou portaria com o cabeçalho sujo ("PORTARIA Nº 1355 P/98 - GAB/SEAD, 05 .de Janeiro de 1998") ou
    com o número ilegível ("DECRETO Nº AS9 E DE..."), desde que o corpo do ato venha logo abaixo. Sem isso, o ato inteiro
    ficaria grudado no anterior, e quem é citado nele apareceria no ato errado."""
    ja, saida = {m.start() for m, _ in cabs}, []
    for m in RX_CAB_TORTO.finditer(full):
        antes, tipo, resto = m["antes"], m["tipo"], m["resto"]
        extrato = tipo == "PORTARIA" and re.fullmatch(r"\W{0,3}EXTRATO\s+(?:D[AE]\s+)?", antes)  # CODESAIMA, Comunicação Social
        antes = "" if extrato else antes
        letras = re.sub(r"[^A-Za-zÀ-ú]", "", antes)
        if (m.start() in ja or letras and not letras.isupper() and len(letras) > 6 or len(letras) > 3 and tipo == "DECRETO"
                or RX_NAO_SIGLA.search(normalizar(antes))):  # sujeira do papel tem até 6 letras; "da", "pela", "desta" é citação
            continue
        plano, fim = normalizar(resto), m.end()
        n = None if re.match(r"\W*N\W{0,3}[º°o]?\s?/", resto) else RX_NUM_TORTO.match(resto)  # "Nº /2003": o número faltou
        if RX_NAO_CAB_TORTO.search(plano) or not RX_PISTA_TORTA.search(plano) or not _tem_corpo(full, m.start(), fim, bool(n)):
            continue
        if not n and tipo == "DECRETO":  # número carimbado um pouco abaixo da linha: "DECRETO de 02 de abril de 1998." / "Nº 2.796 E"
            baixo = re.match(r"\n\s*(N[\Wº][^\n]{3,60}?)(?=\n|\W*\bO GOVERNADOR)", full[fim:fim + 80])
            n = RX_NUM_TORTO.match(baixo[1]) if baixo else None
            fim += baixo.end() if n else 0
        numero = ""
        if n:
            numero, suf = n["num"].replace(",", "."), re.sub(r"[^EP]", "", n["suf"] or "")
            base = int(numero.replace(".", ""))
            if tipo == "DECRETO" and not (suf == "P" or 1800 <= base < 10000):
                numero = ""  # "DECRETO Nº 40R2-E": falta um algarismo
            elif tipo == "DECRETO":
                numero += f"-{suf or 'E'}"
            else:
                siglas = re.sub(r"\s*[-–/ ]\s*", "/", n["siglas"]).strip("/")
                numero += (f"-{suf}" if suf else "") + re.sub(r"\s", "", n["ano"] or "") + (f" - {siglas}" if siglas else "")
        data, d = "", RX_DATA_TORTA.search(resto)
        mes = _mes_parecido(d["mes"], int(data_edicao[5:7])) if d else None
        ano = re.sub(r"\D", "", d["ano"].replace("O", "0").replace("o", "0").replace("I", "1").replace("l", "1")) if d else ""
        if mes and 1 <= int(d["d"]) <= 31 and (len(ano) == 4 and 1988 <= int(ano) <= int(data_edicao[:4])):
            data = f", DE {int(d['d'])} DE {NOME_MES[mes]} DE {ano}"
        saida.append((_Forcado(m.start(), fim, tipo, f" Nº {numero or '(ilegível)'}{' (extrato)' if extrato else ''}{data}"), tipo))
    return saida


RX_CAB_NUMERO = re.compile(r"^(?P<tipo>DECRETO|PORTARIA) Nº (?P<num>\d[\d.]*|\(ilegível\))(?P<resto>.*)$", re.S)


def _um_algarismo(a, b):
    """Números que diferem por um algarismo trocado, a mais ou a menos: 2575 e 2875, 413 e 4139, 53722 e 5372."""
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    curto, longo = sorted((a, b), key=len)
    return len(longo) - len(curto) == 1 and any(longo[:i] + longo[i + 1:] == curto for i in range(len(longo)))


def _pela_sequencia(atos):
    """Número ilegível entre dois atos seguidos da mesma série, na mesma edição: entre a Portaria 143 e a 145 está a 144. Número
    legível só é corrigido em decreto e se um único algarismo destoa (entre o 2.874-E e o 2.876-E, um "2575-E" é o 2.875-E; entre
    o 4.138-E e o 4.140-E, um "4.13-E" é o 4.139-E):
    as portarias saem fora de ordem (313, 317, 318...), e trocar o que foi lido estragaria números certos."""
    def serie(a, c):
        if c["tipo"] == "DECRETO":
            return (re.search(r"^[^\w\n]{0,4}([EP])\b", c["resto"]) or [0, ""])[1]
        return a["orgao"], bool(re.match(r"\s?-?\s?P\b", c["resto"]))

    cabs = [RX_CAB_NUMERO.match(a["cabecalho"]) if a["especie"] in ("Decretos", "Portarias") else None for a in atos]
    bons = [i for i, c in enumerate(cabs) if c and atos[i]["numero_base"] and "ilegível" not in c["num"]]
    ja_tem = {(cabs[i]["tipo"], serie(atos[i], cabs[i]), atos[i]["numero_base"]) for i in bons}
    for n, i in enumerate(bons):
        for j in bons[n + 1:n + 7]:
            base = atos[i]["numero_base"]
            if j - i < 2 or atos[j]["numero_base"] - base != j - i or j - i > 6:
                continue
            a, b = cabs[i], cabs[j]
            if a["tipo"] != b["tipo"] or serie(atos[i], a) != serie(atos[j], b):
                continue
            meio = range(i + 1, j)
            errados = [k for k in meio if not (cabs[k] and atos[k]["numero_base"] == base + k - i)]

            def troca(k):
                c, certo = cabs[k], str(base + k - i)
                if not c or c["tipo"] != a["tipo"] or (a["tipo"], serie(atos[i], a), base + k - i) in ja_tem:
                    return False  # ou o número que falta já é de outro ato da edição
                if "ilegível" in c["num"]:
                    return a["tipo"] == "DECRETO" or atos[k]["orgao"] in ("", atos[i]["orgao"])
                lido = re.sub(r"\D", "", c["num"])
                return a["tipo"] == "DECRETO" and j - i == 2 and serie(atos[k], c) == serie(atos[i], a) and _um_algarismo(lido, certo)
            if not errados or not all(map(troca, errados)):
                break
            for k in errados:
                c, num = cabs[k], str(base + k - i)
                if "." in a["num"] and len(num) > 3:
                    num = f"{num[:-3]}.{num[-3:]}"
                sufixo = ""
                if "ilegível" in c["num"]:
                    sufixo = f"-{serie(atos[i], a)}" if a["tipo"] == "DECRETO" else (
                        re.match(r"(?:\s?-?\s?P\b)?(?:\s?/\s?\d{2,4}\b)?(?:\s?[-–/]\s?[A-Z]{2,12})*", a["resto"])[0])
                cab = f"{c['tipo']} Nº {num}{sufixo}{re.sub(r'^[^\w\n]{2,4}(?=[EP]\b)', '-', c['resto'])}"  # "14] -P"
                numero, numero_base = _numero(cab)
                atos[k].update(cabecalho=cab[:200], numero=numero, numero_base=numero_base, numero_norm=numero_norm(numero))
                cabs[k] = RX_CAB_NUMERO.match(cab)
            break


def _forcar_localizada(lei, full, ini, fim, cabs):
    """Cabeçalho certo para a lei da planilha: o que a leitura reconheceu, o que ela leu errado, ou um criado antes da ementa."""
    especie = "LEI_C" if lei["tipo"] == "Lei complementar" else "LEI"
    d = lei["data_ato"]
    num = f"{lei['numero']:,}".replace(",", ".")
    data = f", DE {int(d[8:10])}{'º' if d[8:10] == '01' else ''} DE {NOME_MES[int(d[5:7])]} DE {d[:4]}" if d else ""

    def cabecalho(inicio, final):
        m = _Forcado(inicio, final, "LEI COMPLEMENTAR" if especie == "LEI_C" else "LEI", f" Nº {num}{data}")
        m.lei = lei
        return m

    na_pagina = [m for m, e in cabs if ini <= m.start() < fim and e in ("LEI", "LEI_C")]
    certos = [m for m, e in cabs if m in na_pagina and e == especie
              and _numero(m.group("tipo") + m.group("resto"))[1] == lei["numero"]]
    linha = lambda m: _separar_cabecalho(m.group("tipo"), m.group("resto"))[0]
    so_este = [m for m in certos if _data_ato(linha(m)) == d]
    if len(so_este) == 1:
        return cabecalho(so_este[0].start(), so_este[0].start() + len(linha(so_este[0])))
    candidatos = []
    for nota, p in _achar_ementa(full[ini:fim], lei["ementa"]):
        p += ini
        antes = [m for m in na_pagina if p - 700 <= m.start() <= p]
        nota += 0.5 * any(m in certos for m in antes) + 0.15 * bool(antes)
        nota += 0.2 * bool(FORMULA["LEI"].search(normalizar(full[p:p + 900])))
        nota -= 0.5 * bool(re.search(r"PROJETO DE LEI|VETAR|VETO", normalizar(full[max(ini, p - 160):p])))
        candidatos.append((nota, p, antes))
    if not candidatos:
        if len(certos) == 1:
            return cabecalho(certos[0].start(), certos[0].start() + len(linha(certos[0])))
        # ementa ilegível: vale a linha que traz o número, mesmo com a data torta ("LEI COMPLEMENTAR Nº 040 DE 18 DE Junho D 2001.")
        milhar, resto = divmod(lei["numero"], 1000)
        rx = (rf"^\W{{0,6}}LEI\s*{'COMPLEMENTAR' if especie == 'LEI_C' else ''}\s*N[^\w\n]{{0,2}}[º°ªo]?[^\w\n]{{0,3}}"
              + (rf"{milhar}\W?{resto:03d}" if milhar else rf"0*{resto}") + r"\b(?![.,]?\d)[^\n]*")
        com_numero = list(re.finditer(rx, full[ini:fim], re.M))
        return cabecalho(ini + com_numero[0].start(), ini + com_numero[0].end()) if len(com_numero) == 1 else None
    _, onde, antes = max(candidatos, key=lambda c: c[0])
    if antes:
        return cabecalho(antes[-1].start(), antes[-1].start() + len(linha(antes[-1])))
    inicio = final = p = full.rfind("\n", 0, onde) + 1
    for _ in range(8):  # o cabeçalho torto fica até 8 linhas acima da ementa
        q = full.rfind("\n", 0, max(p - 1, 0)) + 1
        if q == p or q < ini:
            break
        if RX_CAB_LEI_TORTO.match(full[q:p]) and p - q < 120:
            inicio, final = q, max(q, p - 1)
            break
        p = q
    return cabecalho(inicio, final)


class Extrator:
    def __init__(self):
        self.cl = Classificador()
        self.sigla_orgao = {}
        for rot, rx in self.cl.regras["orgaos"]:
            for termo in re.findall(r"\(\?<!\[A-Z0-9\]\)(.+?)\(\?!\[A-Z0-9\]\)", rx.pattern):
                t = termo.replace("\\s+", " ").replace("\\", "")
                if re.fullmatch(r"[A-Z][A-Z0-9]{1,12}", t):
                    self.sigla_orgao[t] = rot
        for rot, _ in self.cl.regras["orgaos"]:
            if re.fullmatch(r"[A-Z]{2,10}", rot):
                self.sigla_orgao.setdefault(rot, rot)
        self.rx_orgaos = self.cl.regras["orgaos"]

    def orgao_do_texto(self, texto):
        t = normalizar(texto)
        return [rot for rot, rx in self.rx_orgaos if rx.search(t)]

    def extrair_edicao(self, paginas, data_edicao=None, forcar=(), localizadas=()):
        """paginas: [(meta_id, n_pagina, texto)] em ordem. A edição é lida como um texto corrido.
        forcar: números que faltam na sequência do ano [(família, número, sufixo)] e que a conferência achou
        nesta edição; o cabeçalho é procurado com regra mais tolerante (ver _cabecalhos_forcados).
        localizadas: leis da planilha que estão nesta edição (ver leis_localizadas)."""
        partes, inicios, pos = [], [], 0
        for _, _, texto in paginas:
            t = _limpar_pagina(texto) + "\n"
            if data_edicao and data_edicao < ANTIGO_ATE:
                t = _arrumar_antigo(_sem_topo_antigo(t), data_edicao)
            inicios.append(pos)
            partes.append(t)
            pos += len(t)
        full = "".join(partes)

        def pagina_de(p):
            i = bisect.bisect_right(inicios, p) - 1
            return paginas[max(i, 0)]

        marcos = []
        for m in RX_SECAO.finditer(full):
            linha = m.group(0).strip()
            if any(ch.islower() for ch in linha) or RX_CABECALHO.match(linha):
                continue
            org = self.orgao_do_texto(linha)
            if len(org) == 1:
                marcos.append((m.start(), org[0]))

        cabs = []
        for m in RX_CABECALHO.finditer(full):
            tipo_txt = re.sub(r"\s+", " ", m.group("tipo").upper())
            especie = next((e for rx, e in CAB_ESPECIE if rx.match(tipo_txt)), None)
            resto = m.group("resto")
            if not especie or resto[:1].islower():
                continue
            if especie in NUMERADOS:
                if not RX_NUMERO.match(resto) or not re.match(r"^\s*(?:N\s*[º°o.]+|N[º°]|Nº|nº|n°|N\.º)\s*\.?\s*:?\s*\d", resto, re.I):
                    continue  # sem número = título solto, citação ou cabeçalho de tabela ("LEI Nº LEI Nº RD...")
                so_cab = _separar_cabecalho(m.group("tipo"), resto)[0][len(m.group("tipo")):]
                so_cab = RX_DATA_CAB.sub("", SEM_MINUSCULAS.sub("", so_cab))
                so_cab = re.sub(r"(?<=\d)\s*[-–]\s*[a-z]\b", "", so_cab)  # sufixo minúsculo: "39.960-e"
                if (any(ch.islower() for ch in so_cab) or "(DOE" in resto) and not (
                        data_edicao and data_edicao < ANTIGO_ATE and especie == "DECRETO" and re.match(r"^\s*Nº \d[\d.]*-[EP]\b", resto)
                        and RX_CORPO_DECRETO.search(full[m.end():m.end() + 700]) and "(DOE" not in resto):
                    continue  # citação no meio do texto ("DECRETO n° 617-P, de 29/04/2025 (DOE...)")
            cabs.append((m, especie))
        if forcar:
            ja = {mm.start() for mm, _ in cabs}
            for m, especie in _cabecalhos_forcados(full, forcar):
                if not any(abs(m.start() - x) <= 8 for x in ja):
                    cabs.append((m, especie))
            cabs.sort(key=lambda c: c[0].start())
        if data_edicao and data_edicao < ANTIGO_ATE:
            cabs = sorted(cabs + _cabecalhos_tortos(full, cabs, data_edicao), key=lambda c: c[0].start())
        for lei in localizadas:
            i = next((i for i, pg in enumerate(paginas) if pg[1] == lei["pagina"]), None)
            if i is None:
                continue
            m = _forcar_localizada(lei, full, inicios[i], inicios[i + 1] if i + 1 < len(inicios) else len(full), cabs)
            if m:
                cabs = [c for c in cabs if c[0].start() != m.start()]
                cabs.append((m, "LEI_C" if lei["tipo"] == "Lei complementar" else "LEI"))
                cabs.sort(key=lambda c: c[0].start())

        atos, secao, inicio_secao, k, lidos = [], None, 0, 0, set()
        antigo = bool(data_edicao) and data_edicao < ANTIGO_ATE
        for i, (m, especie) in enumerate(cabs):
            while k < len(marcos) and marcos[k][0] < m.start():
                inicio_secao, secao = marcos[k]
                k += 1
            fim_seg = cabs[i + 1][0].start() if i + 1 < len(cabs) else len(full)
            cab, sobra = _separar_cabecalho(m.group("tipo"), m.group("resto"))
            sl = sobra.lstrip(" .")
            if antigo and len(sl) <= 12:  # ponto final lido como vírgula, sujeira do papel: "DE 12 DE MARÇO DE 1998, |"
                sl = sobra = ""
            if especie in NUMERADOS and sl and (sl[0] in ",;)" or sl[0].islower()):
                # "DECRETO Nº 644-P, DE 7 DE ABRIL DE 2026, publicado..." = citação. Mas o cabeçalho que fecha a data
                # com ponto ("...DE 8 DE JULHO DE 2013. janeiro de 2014, será d") é a coluna vizinha colada pelo PDF:
                # fica, se logo depois vier o corpo do ato
                coluna = (sl[0].islower() and re.search(r"\d{4}\s*\.\s*$", cab.rstrip())
                          and (FORMULA["LEI" if especie in ("LEI", "LEI_C") else "DECRETO"].search(
                              normalizar(full[m.end():m.end() + 2500])) or RX_CORPO_DECRETO.search(full[m.end():m.end() + 2500])))
                if not coluna:
                    continue
            cab = _arrumar_cab(re.sub(r"\s+", " ", cab))
            segmento = (sobra + "\n" if sobra.strip() else "") + full[m.end():fim_seg]
            depois = segmento[:4000]
            data_local = None
            ml = RX_LOCAL_DATA.match(depois.lstrip("\n"))
            if ml:
                data_local = _data_ato(ml.group(0))
                depois = depois.lstrip("\n")[ml.end():]
            fim = RX_FIM_EMENTA.search(depois)
            ementa = _limpar(depois[:fim.start()] if fim else depois[:600], 420)
            if antigo and especie in ("LEI", "LEI_C", "DECRETO"):
                ementa = RX_SOBRA_INICIO.sub("", ementa)  # "i Dispõe sobre..."
            tem_ementa = len(ementa) >= 15 and not RX_NAO_EMENTA.search(ementa)
            if not tem_ementa:  # sem ementa (pessoal): resume pelo Art. 1º ou pelo que vem após RESOLVE
                rv = RX_RESOLVE.search(depois)
                a1 = RX_ART1.search(depois, rv.end() if rv else 0)
                if a1:
                    corpo = depois[a1.end():]
                else:
                    corpo = depois[rv.end():] if rv else depois
                if antigo:
                    corpo = RX_ART1_ANTIGO.sub("", corpo.lstrip(" \n.:;-–"), count=1)
                    vigor = RX_VIGENCIA.search(corpo, 15)  # "Art. 2º - Este Decreto entra em vigor..." e a assinatura não são o assunto
                    corpo = RX_FIM_DO_ARTIGO.sub("", corpo[:vigor.start()]) if vigor else corpo
                ementa = _limpar(corpo, 300)
            if antigo:
                ementa = RX_SOBRA_INICIO.sub("", ementa)
            resumo = _verbo_de_hoje(ementa) if antigo else ementa
            # decreto antigo quase nunca tinha ementa: o Art. 1º ("Fica criada a Escola...") vale por ela
            vale_ementa = tem_ementa or (antigo and especie == "DECRETO" and bool(NORMATIVO_INICIO.search(resumo)))
            tipo, rotina = classificar(especie, cab, resumo, segmento, vale_ementa)
            if antigo and tipo == "Decreto regulamentar / normativo" and not RX_NORMA_ANTIGA.search(
                    RX_SUJEIRA_INICIO.sub("", normalizar(resumo))):
                tipo = "Outros decretos"  # texto ilegível no lugar da ementa
            lei = getattr(m, "lei", None)
            if lei:
                ementa = lei["ementa"]
            geral = lei or especie in ("DECRETO", "PORTARIA") and tem_ementa and efeito_geral(normalizar(ementa), segmento)
            if tipo in VALIDAR and not rotina and not geral and not norma_valida(especie, cab, ementa, segmento, vale_ementa,
                                                                     data_edicao):
                if especie in ("LEI", "LEI_C"):
                    continue  # "LEI Nº 1030/2016" em título de tabela/anexo ou citação: não é lei publicada
                tipo = {"DECRETO": "Outros decretos", "PORTARIA": "Outras portarias"}.get(especie, "Outros atos de colegiados")
            # órgão: sigla no número > (decreto/lei: Governadoria + órgão citado na ementa)
            #        > contratante/signatário no texto > seção do diário
            mapa = {**self.sigla_orgao, **SIGLAS_ANTIGAS} if antigo else self.sigla_orgao
            siglas = RX_SIGLAS.findall(_siglas_tortas(cab) if antigo else normalizar(cab))
            orgaos = [mapa[s] for s in siglas if s in mapa]
            # portaria antiga de órgão sem correspondente (ex.: DER): a seção do diário daria o órgão errado
            sem_mapa = antigo and not orgaos and especie in ("PORTARIA", "PORT_CONJ") and any(
                len(s) > 2 and s not in SIGLAS_INTERNAS for s in siglas)
            if not orgaos and especie in ("DECRETO", "LEI", "LEI_C") and tipo != "Decreto municipal":
                orgaos = ["Governadoria / Casa Civil"] + [
                    o for o in self.orgao_do_texto(ementa) if o != "Governadoria / Casa Civil"][:2]
            if not orgaos and especie not in NUMERADOS:
                orgaos = [o for o in self.orgao_do_texto(cab + " " + segmento[:900])
                          if o != "Governadoria / Casa Civil"][:2]
            if antigo and not orgaos and especie in ("PORTARIA", "PORT_CONJ"):
                quem = normalizar(segmento[:450])
                orgaos = [o for rx, o in AUTORIDADES if rx.search(quem)][:1]
            if antigo and not orgaos and especie in ("RESOLUCAO", "IN", "DELIBERACAO"):
                quem = normalizar(cab + " " + segmento[:700])
                orgaos = ([o for rx, o in COLEGIADOS + AUTORIDADES if rx.search(quem)]
                          or [o for o in self.orgao_do_texto(quem) if o != "Governadoria / Casa Civil"])[:1]
                sem_mapa = not orgaos
            # no diário escaneado, o título da seção (em moldura) muitas vezes não é lido: vale só se estiver por perto
            if not orgaos and secao and not sem_mapa and not (antigo and m.start() - inicio_secao > 6000):
                orgaos = [secao]
            if not orgaos:
                orgaos = self.orgao_do_texto(cab + " " + ementa)[:2]
            orgaos = list(dict.fromkeys(orgaos))
            data_ato = _data_ato(cab) or data_local
            if (data_edicao and data_ato and especie in ("DECRETO", "LEI", "LEI_C") and not lei
                    and data_ato < _menos_dias(data_edicao, 60)):
                # ex.: "DECRETO Nº 26.695-E DE 15 DE ABRIL DE 2019" citado numa justificativa de 2026. Fica se o corpo do
                # ato vem logo depois (ementa + "O GOVERNADOR..."/"promulga"): ano digitado errado no cabeçalho
                # ("DECRETO Nº 36.066-E, DE 28 DE MAIO DE 2023" num diário de 28/05/2024) ou lei publicada meses depois
                inicio = segmento[:900]
                dia_mes = data_ato[5:7] == data_edicao[5:7] and abs(int(data_ato[8:10]) - int(data_edicao[8:10])) <= 3
                corpo = RX_CORPO_DECRETO.search(inicio) or FORMULA["LEI"].search(normalizar(inicio)) or (
                    antigo and RX_CORPO_ANTIGO.search(normalizar(inicio[:500])))
                antes_cab = normalizar(full[max(0, m.start() - 1500):m.start()])
                if (not corpo or not (dia_mes or tem_ementa or antigo) or re.search(r"PUBLICAD[OA] NO D", normalizar(segmento[:250]))
                        # o sumário de hoje lista os decretos; o antigo, só os órgãos
                        or (not antigo and re.search(r"S ?U ?M ?A ?R ?I ?O", antes_cab))):
                    continue
            if (data_edicao and data_ato and especie in NUMERADOS and especie not in ("DECRETO", "LEI", "LEI_C")
                    and data_ato < _menos_dias(data_edicao, 365)
                    and not (antigo and RX_CORPO_TORTO.search(re.sub(r"\s+", " ", normalizar(segmento[:300])).strip()))):
                continue  # ex.: "RESOLUÇÃO Nº 17, DE 20 DE JUNHO DE 2011" citada num diário de 2026
            if data_edicao and data_ato and especie == "DECRETO" and data_ato < _menos_dias(data_edicao, 3):
                antes = full[max(0, m.start() - 200):m.start()].rstrip().rsplit("\n", 1)[-1].strip()
                if RX_CARGO_ASSINATURA.match(antes) and not RX_CORPO_DECRETO.search(segmento[:1500]):
                    continue  # decreto de nomeação citado sob a assinatura de quem assina o ato
                    # (um decreto de verdade logo após uma assinatura tem "O GOVERNADOR..." ou "DECRETA": fica)
            meta_id, npag, _ = pagina_de(m.start())
            numero, numero_base = _numero(cab)
            # o anexo do decreto repete o cabeçalho dele ("DECRETO Nº 6.512-E DE 27 DE JULHO DE 2005", sem o corpo do ato)
            este = (especie, numero_norm(numero))
            if antigo and especie in ("DECRETO", "LEI", "LEI_C") and not lei and numero:
                if este in lidos and not RX_CORPO_ANTIGO.search(normalizar(segmento[:600])):
                    continue
                lidos.add(este)
            atos.append({"especie": ESPECIE_DE[tipo], "tipo": tipo, "rotina": rotina,
                         "numero": numero, "numero_base": numero_base, "numero_norm": numero_norm(numero),
                         "texto": "" if tipo in EMENTARIO and not rotina else None,
                         "cabecalho": cab[:200], "ementa": ementa, "corpo": None,
                         "data_ato": data_ato, "meta_id": meta_id, "pagina": npag,
                         "orgao": ("|" + "|".join(orgaos) + "|") if orgaos else "",
                         "_m": m, "_sobra": sobra})
        if antigo:
            _pela_sequencia(atos)
        # O texto de cada ato vai até o próximo ato ACEITO. Um cabeçalho descartado (citação, título de
        # tabela, "LEI Nº 1030/2016" num anexo) não corta o ato anterior: seu texto, com nomes e tudo,
        # continua pesquisável dentro do ato em que aparece.
        for j, a in enumerate(atos):
            m, sobra = a.pop("_m"), a.pop("_sobra")
            fim = atos[j + 1]["_m"].start() if j + 1 < len(atos) else len(full)
            segmento = (sobra + "\n" if sobra.strip() else "") + full[m.end():fim]
            if getattr(m, "lei", None):
                linhas = segmento.lstrip("\n").split("\n", 2)
                while len(linhas) > 1 and len(linhas[0]) < 45 and RX_SOBRA_CAB.match(linhas[0]):
                    linhas = linhas[1:] if len(linhas) == 2 else [linhas[1], *linhas[2].split("\n", 1)]
                segmento = "\n" + "\n".join(linhas)
            a["corpo"] = segmento[:120000]
            if a["texto"] is not None:
                a["texto"] = _texto_legivel(a["cabecalho"] + "\n" + segmento[:LIMITE_TEXTO.get(a["tipo"], 60000)])
        return atos


ATOS_POR_EDICAO = 10_000


def _inserir_edicao(con, ed_id, data, atos):
    """Grava os atos de uma edição. O id do ato é (posição da edição no ano, por data) x 10.000 + ordem na edição.

    A busca do site mostra os atos por id, supondo a ordem de data. Com id corrido, uma edição relida depois
    (conferir_numeracao) ia para o fim da fila: os atos de maio apareciam antes dos de dezembro, e o filtro de período
    trazia atos de fora dele (31/12/2026)."""
    posicao = con.execute("SELECT COUNT(*) FROM edicoes WHERE (data, id) <= (?, ?)", (data, ed_id)).fetchone()[0]
    if len(atos) >= ATOS_POR_EDICAO:
        raise ValueError(f"edição de {data} com {len(atos)} atos: aumente ATOS_POR_EDICAO")
    for ident, a in enumerate(atos, posicao * ATOS_POR_EDICAO + 1):
        con.execute(
            "INSERT INTO atos(id,data,data_ato,especie,tipo,rotina,orgao,edicao_id,pagina,meta_id,cabecalho,ementa,"
            "numero,numero_base,numero_norm) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ident, data, a["data_ato"], a["especie"], a["tipo"], a["rotina"], a["orgao"], ed_id, a["pagina"],
             a["meta_id"], a["cabecalho"], a["ementa"], a["numero"], a["numero_base"], a["numero_norm"]))
        if a["texto"]:
            con.execute("INSERT INTO atos_texto(id, texto) VALUES(?,?)", (ident, a["texto"]))
        con.execute("INSERT INTO atos_busca(rowid,cabecalho,ementa,corpo) VALUES(?,?,?,?)",
                    (ident, a["cabecalho"], a["ementa"], a["corpo"]))


def _paginas(con, ed_id, repetidas=None):
    """Páginas da edição em ordem, sem as que são cópia de outra edição (ver numero_diario.paginas_repetidas)."""
    fora = (repetidas or {}).get(ed_id, ())
    return [p for p in con.execute("SELECT m.id, m.pagina, c.texto FROM meta m JOIN conteudo c ON c.id = m.id "
                                   "WHERE m.edicao_id = ? ORDER BY m.pagina", (ed_id,)) if p[0] not in fora]


# famílias com numeração sequencial no ano: (família, sufixo, salto máximo dentro da mesma sequência)
SEQUENCIAS = [("decreto", "E", 400), ("decreto", "P", 300), ("lei", "", 60), ("lc", "", 30)]


def _sequencias(con):
    """Números aceitos por família, só da sequência principal do ano (descarta números soltos/errados)."""
    out = {}
    for fam, suf, salto in SEQUENCIAS:
        if fam == "decreto":
            q = ("SELECT DISTINCT numero_norm FROM atos WHERE especie='Decretos' AND tipo NOT IN "
                 "('Decreto municipal','Decreto legislativo (ALE)') AND numero_norm GLOB ?")
            nums = sorted(int(x[0][:-1]) for x in con.execute(q, (f"*[0-9]{suf}",)) if x[0][:-1].isdigit())
        else:
            tipo = "Lei ordinária" if fam == "lei" else "Lei complementar"
            nums = sorted(int(x[0]) for x in con.execute(
                "SELECT DISTINCT numero_norm FROM atos WHERE tipo=? AND numero_norm GLOB '[0-9]*'", (tipo,))
                if x[0].isdigit())
        if len(nums) < 10:
            continue
        grupos, atual = [], [nums[0]]
        for a, b in zip(nums, nums[1:]):
            if b - a > salto:
                grupos.append(atual)
                atual = []
            atual.append(b)
        grupos.append(atual)
        principal = max(grupos, key=len)
        out[(fam, suf)] = principal
    return out


def _lacunas(seq):
    falta = {}
    for (fam, suf), nums in seq.items():
        tem = set(nums)
        falta[(fam, suf)] = [n for n in range(nums[0], nums[-1] + 1) if n not in tem]
    return falta


def _localizadas_da_edicao(con, localizadas, ed_id):
    (url,) = con.execute("SELECT url_original FROM edicoes WHERE id = ?", (ed_id,)).fetchone()
    return localizadas.get(url, ())


def conferir_numeracao(con, ex, ano, localizadas={}, repetidas=None):
    """Toda lacuna na numeração é procurada no texto completo dos diários do ano. Se o cabeçalho for achado, a
    edição é relida com esse número 'forçado' e o ato entra. O que não for achado fica em 'lacunas'."""
    falta = _lacunas(_sequencias(con))
    if not any(falta.values()):
        return 0, 0
    pal = {"decreto": "decreto", "lei": "lei", "lc": "complementar"}
    por_edicao = {}
    for (fam, suf), nums in falta.items():
        for n in nums:
            frase = " ".join(re.findall(r"\d{1,3}", f"{n:,}".replace(",", " "))) + (f" {suf.lower()}" if suf else "")
            try:
                hits = con.execute("SELECT m.edicao_id FROM busca JOIN meta m ON m.id = busca.rowid WHERE busca MATCH ? "
                                   "LIMIT 20", (f'NEAR("{pal[fam]}" "{frase}", 4)',)).fetchall()
            except sqlite3.OperationalError:
                hits = []
            for (ed,) in dict.fromkeys(hits):
                por_edicao.setdefault(ed, set()).add((fam, n, suf))
    recuperados = 0
    for ed_id, forcar in sorted(por_edicao.items()):
        data = con.execute("SELECT data FROM edicoes WHERE id=?", (ed_id,)).fetchone()[0]
        paginas = _paginas(con, ed_id, repetidas)
        leis = _localizadas_da_edicao(con, localizadas, ed_id)
        antigos = ex.extrair_edicao(paginas, data, localizadas=leis)
        novos = ex.extrair_edicao(paginas, data, forcar=sorted(forcar), localizadas=leis)
        chaves = lambda lst: {a["numero_norm"] for a in lst if a["numero_norm"]}
        ganho = {f"{n}{suf}" for _, n, suf in forcar} & (chaves(novos) - chaves(antigos))
        if not ganho:
            continue
        ids = [r[0] for r in con.execute("SELECT id FROM atos WHERE edicao_id=? ORDER BY id", (ed_id,))]
        if len(ids) != len(antigos):
            print(f"::warning::{data}: releitura não confere com a primeira leitura; edição mantida como estava")
            continue
        for aid, a in zip(ids, antigos):
            con.execute("INSERT INTO atos_busca(atos_busca, rowid, cabecalho, ementa, corpo) VALUES('delete',?,?,?,?)",
                        (aid, a["cabecalho"], a["ementa"], a["corpo"]))
        con.execute("DELETE FROM atos_texto WHERE id IN (SELECT id FROM atos WHERE edicao_id=?)", (ed_id,))
        con.execute("DELETE FROM atos WHERE edicao_id=?", (ed_id,))
        _inserir_edicao(con, ed_id, data, novos)
        recuperados += len(ganho)
    # o que continua faltando (e o que foi recuperado) fica registrado
    falta_depois = _lacunas(_sequencias(con))
    for (fam, suf), nums in falta.items():
        resta = set(falta_depois.get((fam, suf), []))
        for n in nums:
            onde = None
            if n not in resta:
                onde = con.execute("SELECT data, pagina FROM atos WHERE numero_norm=? ORDER BY id LIMIT 1",
                                   (f"{n}{suf}",)).fetchone()
            con.execute("INSERT INTO lacunas VALUES (?,?,?,?,?,?,?)",
                        (fam, suf, n, ano, "nao_localizado" if n in resta else "recuperado",
                         onde[0] if onde else None, onde[1] if onde else None))
    nao = sum(1 for n in falta.values() for _ in n) - recuperados
    return recuperados, nao


def recriar_atos(caminho):
    con = sqlite3.connect(caminho)
    # Em ~900 páginas (2013 em diante), travessões e aspas do PDF viraram um caractere nulo, e o navegador cortava o texto
    # ali. Vira espaço: não inventa o sinal, e o índice de palavras não muda (os dois separam palavras do mesmo jeito).
    # (o replace() do SQLite não aceita o caractere nulo; por isso a troca é feita aqui)
    for ident, texto in con.execute("SELECT id, texto FROM conteudo WHERE instr(texto, char(0))").fetchall():
        con.execute("UPDATE conteudo SET texto = ? WHERE id = ?", (texto.replace("\0", " "), ident))
    con.executescript(ESQUEMA_ATOS)
    repetidas = paginas_repetidas(con)
    if repetidas:
        print(f"{Path(caminho).name}: {len(repetidas)} edições com páginas de outra data ({sum(map(len, repetidas.values()))} páginas)")
    novas, sem = numerar(con, repetidas)
    if novas or sem:
        print(f"{Path(caminho).name}: número do diário recuperado em {novas} edições; {sem} continuam sem número")
    ex, localizadas = Extrator(), leis_localizadas()
    for ed_id, data in con.execute("SELECT id, data FROM edicoes ORDER BY data, id").fetchall():
        leis = _localizadas_da_edicao(con, localizadas, ed_id)
        _inserir_edicao(con, ed_id, data, ex.extrair_edicao(_paginas(con, ed_id, repetidas), data, localizadas=leis))
    ano = int(re.search(r"(\d{4})", Path(caminho).stem).group(1)) if re.search(r"(\d{4})", Path(caminho).stem) else 0
    rec, nao = conferir_numeracao(con, ex, ano, localizadas, repetidas)
    total = con.execute("SELECT COUNT(*) FROM atos").fetchone()[0]
    print(f"{Path(caminho).name}: {total} atos; conferência da numeração: {rec} recuperados, {nao} não localizados")
    con.execute("INSERT INTO atos_busca(atos_busca) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.close()
    return total


if __name__ == "__main__":
    for c in sys.argv[1:]:
        print(c, recriar_atos(c), "atos")
