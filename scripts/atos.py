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

# ---------------------------------------------------------------- taxonomia (fonte única do site)
TAXONOMIA = [
    ("Leis", ["Lei ordinária", "Lei complementar"]),
    ("Decretos", ["Decreto regulamentar / normativo", "Decreto orçamentário (créditos)",
                  "Decreto tributário / fiscal", "Decreto de calamidade / emergência",
                  "Decreto de ponto facultativo / feriado", "Decreto de imóveis / desapropriação",
                  "Decreto de pessoal", "Decreto legislativo (ALE)", "Decreto municipal", "Outros decretos"]),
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
             "Decreto de calamidade / emergência", "Portaria normativa", "Resolução", "Instrução normativa", "Deliberação"]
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
RX_DATA_CAB = re.compile(r"(?:,?\s*(?:DE|de|De)\s+)?\d{1,2}[º°o]?\s+(?:DE|de)\s+[A-Za-zÇçÃãÉéÊêÍíÓóÔôÚú]+\s*(?:DE|de)\s+\d{4}\.?"
                         r"|\d{1,2}[./]\d{1,2}[./]\d{4}\.?")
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


RX_NAO_EMENTA = re.compile(r"\bno uso d|atribui[çc][õo]es|\bRESOLVE\b|\bResolve\b|CONSIDERANDO|Considerando|"
                           r"^\d|^[a-zà-ú]|^(?:O|A|Ao|AO)\s+(?:SECRET|Secret|PRESID|Presid|DIRET|Diret|GOVERN|Govern)")


def R(p):
    return re.compile(p)


# ---------------------------------------------------------------- regras de classificação (texto normalizado)
DEC_CALAMIDADE = R(r"CALAMIDADE|SITUACAO DE EMERGENCIA|ESTADO DE EMERGENCIA|EMERGENCIA EM SAUDE")
DEC_ORCAMENTO = R(r"ABRE NO ORCAMENTO|CREDITO (?:SUPLEMENTAR|ESPECIAL|EXTRAORDINARIO|ADICIONAL)|REMANEJAD|"
                  r"FICA DISTRIBUIDO|QUADRO DE DETALHAMENTO|TRANSPOSICAO|TRANSFERENCIA DE DOTAC|REMANEJAMENTO")
DEC_FISCAL = R(r"BENEFICIOS? FISCA|\bICMS\b|\bIPVA\b|\bITCD\b|TRIBUT|ISENCAO|DIFERIMENTO|CREDITO PRESUMIDO|"
               r"REGULAMENTO DO ICMS|CONVENIO ICMS|SUBSTITUICAO TRIBUTARIA")
DEC_PONTO = R(r"PONTO FACULTATIVO|PONTO SERA FACULTATIVO|PONTO E FACULTATIVO|FERIADO|EXPEDIENTE NAS REPARTICOES|HORARIO DE EXPEDIENTE|EXPEDIENTE DOS ORGAOS")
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


RX_CARGO_ASSINATURA = re.compile(r"^(?:Secret[áa]ri|SECRET[ÁA]RI|Diret|DIRET|President|PRESIDENT|Procurador|PROCURADOR|"
                                 r"Controlador|CONTROLADOR|Comandante|COMANDANTE|Coordenador|COORDENADOR|Chefe|CHEFE|"
                                 r"Superintendente|SUPERINTENDENTE|Delegad|DELEGAD|Reitor|REITOR|Defensor|DEFENSOR|Ordenador)")


def _numero(cab):
    """'DECRETO Nº 41.610-E, DE 13...' -> ('41.610-E', 41610); 'PORTARIA Nº 274/DETRAN/PRESI' -> ('274/DETRAN/PRESI', 274)."""
    m = RX_NUM_ATO.search(cab)
    if not m:
        return None, None
    num = re.split(r",|\s+(?:DE|de|De)\s+\d", m.group("num"))[0].strip(" .,-–/")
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


def _limpar_pagina(t):
    t = RX_TOPO.sub("", t)
    return RX_RODAPE.sub("", t)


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
FORMULA = {"LEI": R(r"SANCIONO|PROMULGO|FACO SABER|ASSEMBLEIA LEGISLATIVA (?:DO ESTADO DE RORAIMA )?APROV|"
                    r"DECRETA E EU SANCIONO|NOS TERMOS DO ART\.? ?4[23]"),
           "DECRETO": R(r"\bDECRETA\b|D E C R E T A|NO USO D[AE]S? (?:ATRIBUI|SUAS)|CONFERE O ART"),
           "OUTRO": R(r"\bRESOLVE|R E S O L V E|\bRESOLVEM|NO USO D[AE]S? (?:ATRIBUI|SUAS|COMPETENCIA)|APROVOU|\bART\.? ?1")}
RX_ANO_NO_NUMERO = re.compile(r"^\s*N\S*\s*[\d.]+\s*(?:/\s*(\d{4}|\d{2})\b|,?\s+DE\s+(\d{4})\b)", re.I)
CRIA_ORGAO = R(r"^(?:INSTITUI|CRIA|DEFINE|REGULAMENTA|ESTABELECE|DISPOE SOBRE A (?:INSTITUICAO|CRIACAO|REGULAMENTACAO))"
               r"(?!.*(?:NOMEACAO|MEMBRO|CESSAO|SUBSTITUICAO|DESIGNACAO|INDICACAO))")


def parece_ementa(t):
    """Ementa de verdade é frase: muitas letras, não começa com título de tabela."""
    t = (t or "").strip()
    if len(t) < 15:
        return False
    amostra = [ch for ch in t[:200] if not ch.isspace()]
    letras = sum(ch.isalpha() for ch in amostra)
    digitos = sum(ch.isdigit() for ch in amostra)
    if letras < 0.7 * len(amostra) or digitos > 0.25 * len(amostra):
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
    if data_edicao and not (_menos_dias(data_edicao, 400) <= data <= data_edicao):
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
        if DEC_CALAMIDADE.search(D):
            return "Decreto de calamidade / emergência", ""
        if DEC_ORCAMENTO.search(D):
            return "Decreto orçamentário (créditos)", ""
        if DEC_FISCAL.search(D):
            return "Decreto tributário / fiscal", ""
        if DEC_PONTO.search(D):
            return "Decreto de ponto facultativo / feriado", ""
        if DEC_IMOVEL.search(D) and not PESSOAL_INICIO.search(D):
            return "Decreto de imóveis / desapropriação", ""
        rotina = _primeira_rotina(D)
        if suf == "P" or rotina or PESSOAL_INICIO.search(D):
            return "Decreto de pessoal", rotina
        if NAO_NORMATIVO.search(D) and not CRIA_ORGAO.search(D):
            return "Outros decretos", ""
        if tem_ementa or NORMATIVO_INICIO.search(D):
            return "Decreto regulamentar / normativo", ""
        return "Outros decretos", ""
    if especie in ("PORTARIA", "PORT_CONJ"):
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
    numero_base INTEGER          -- ex.: 41610 ; 274 (para busca por número)
);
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

    def extrair_edicao(self, paginas, data_edicao=None):
        """paginas: [(meta_id, n_pagina, texto)] em ordem. A edição é lida como um texto corrido."""
        partes, inicios, pos = [], [], 0
        for _, _, texto in paginas:
            t = _limpar_pagina(texto) + "\n"
            inicios.append(pos)
            partes.append(t)
            pos += len(t)
        full = re.sub(r"[\u200b\u200c\u200d\u2060\ufeff]", "", "".join(partes))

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
                if any(ch.islower() for ch in so_cab) or "(DOE" in resto:
                    continue  # citação no meio do texto ("DECRETO n° 617-P, de 29/04/2025 (DOE...)")
            cabs.append((m, especie))

        atos, secao, k = [], None, 0
        for i, (m, especie) in enumerate(cabs):
            while k < len(marcos) and marcos[k][0] < m.start():
                secao = marcos[k][1]
                k += 1
            fim_seg = cabs[i + 1][0].start() if i + 1 < len(cabs) else len(full)
            cab, sobra = _separar_cabecalho(m.group("tipo"), m.group("resto"))
            sl = sobra.lstrip(" .")
            if especie in NUMERADOS and sl and (sl[0] in ",;)" or sl[0].islower()):
                continue  # "DECRETO Nº 644-P, DE 7 DE ABRIL DE 2026, publicado..." = citação
            cab = re.sub(r"\s+", " ", cab)
            segmento = (sobra + "\n" if sobra.strip() else "") + full[m.end():fim_seg]
            depois = segmento[:4000]
            data_local = None
            ml = RX_LOCAL_DATA.match(depois.lstrip("\n"))
            if ml:
                data_local = _data_ato(ml.group(0))
                depois = depois.lstrip("\n")[ml.end():]
            fim = RX_FIM_EMENTA.search(depois)
            ementa = _limpar(depois[:fim.start()] if fim else depois[:600], 420)
            tem_ementa = len(ementa) >= 15 and not RX_NAO_EMENTA.search(ementa)
            if not tem_ementa:  # sem ementa (pessoal): resume pelo Art. 1º ou pelo que vem após RESOLVE
                rv = RX_RESOLVE.search(depois)
                a1 = RX_ART1.search(depois, rv.end() if rv else 0)
                if a1:
                    corpo = depois[a1.end():]
                else:
                    corpo = depois[rv.end():] if rv else depois
                ementa = _limpar(corpo, 300)
            tipo, rotina = classificar(especie, cab, ementa, segmento, tem_ementa)
            if tipo in EMENTARIO and not rotina and not norma_valida(especie, cab, ementa, segmento, tem_ementa,
                                                                     data_edicao):
                if especie in ("LEI", "LEI_C"):
                    continue  # "LEI Nº 1030/2016" em título de tabela/anexo ou citação: não é lei publicada
                tipo = {"DECRETO": "Outros decretos", "PORTARIA": "Outras portarias"}.get(especie, "Outros atos de colegiados")
            # órgão: sigla no número > (decreto/lei: Governadoria + órgão citado na ementa)
            #        > contratante/signatário no texto > seção do diário
            orgaos = [self.sigla_orgao[s] for s in RX_SIGLAS.findall(normalizar(cab)) if s in self.sigla_orgao]
            if not orgaos and especie in ("DECRETO", "LEI", "LEI_C") and tipo != "Decreto municipal":
                orgaos = ["Governadoria / Casa Civil"] + [
                    o for o in self.orgao_do_texto(ementa) if o != "Governadoria / Casa Civil"][:2]
            if not orgaos and especie not in NUMERADOS:
                orgaos = [o for o in self.orgao_do_texto(cab + " " + segmento[:900])
                          if o != "Governadoria / Casa Civil"][:2]
            if not orgaos and secao:
                orgaos = [secao]
            if not orgaos:
                orgaos = self.orgao_do_texto(cab + " " + ementa)[:2]
            orgaos = list(dict.fromkeys(orgaos))
            data_ato = _data_ato(cab) or data_local
            if (data_edicao and data_ato and especie in ("DECRETO", "LEI", "LEI_C")
                    and data_ato < _menos_dias(data_edicao, 60)):
                continue  # ex.: "DECRETO Nº 26.695-E DE 15 DE ABRIL DE 2019" citado numa justificativa de 2026
            if (data_edicao and data_ato and especie in NUMERADOS and especie not in ("DECRETO", "LEI", "LEI_C")
                    and data_ato < _menos_dias(data_edicao, 365)):
                continue  # ex.: "RESOLUÇÃO Nº 17, DE 20 DE JUNHO DE 2011" citada num diário de 2026
            if data_edicao and data_ato and especie == "DECRETO" and data_ato < _menos_dias(data_edicao, 3):
                antes = full[max(0, m.start() - 200):m.start()].rstrip().rsplit("\n", 1)[-1].strip()
                if RX_CARGO_ASSINATURA.match(antes):
                    continue  # decreto de nomeação citado sob a assinatura de quem assina o ato
            meta_id, npag, _ = pagina_de(m.start())
            numero, numero_base = _numero(cab)
            atos.append({"especie": ESPECIE_DE[tipo], "tipo": tipo, "rotina": rotina,
                         "numero": numero, "numero_base": numero_base,
                         "texto": "" if tipo in EMENTARIO and not rotina else None,
                         "cabecalho": cab[:200], "ementa": ementa, "corpo": None,
                         "data_ato": data_ato, "meta_id": meta_id, "pagina": npag,
                         "orgao": ("|" + "|".join(orgaos) + "|") if orgaos else "",
                         "_m": m, "_sobra": sobra})
        # O texto de cada ato vai até o próximo ato ACEITO. Um cabeçalho descartado (citação, título de
        # tabela, "LEI Nº 1030/2016" num anexo) não corta o ato anterior: seu texto, com nomes e tudo,
        # continua pesquisável dentro do ato em que aparece.
        for j, a in enumerate(atos):
            m, sobra = a.pop("_m"), a.pop("_sobra")
            fim = atos[j + 1]["_m"].start() if j + 1 < len(atos) else len(full)
            segmento = (sobra + "\n" if sobra.strip() else "") + full[m.end():fim]
            a["corpo"] = segmento[:120000]
            if a["texto"] is not None:
                a["texto"] = _texto_legivel(a["cabecalho"] + "\n" + segmento[:60000])
        return atos


def recriar_atos(caminho):
    con = sqlite3.connect(caminho)
    con.executescript(ESQUEMA_ATOS)
    ex = Extrator()
    total = 0
    for ed_id, data in con.execute("SELECT id, data FROM edicoes ORDER BY data, id").fetchall():
        paginas = con.execute(
            "SELECT m.id, m.pagina, c.texto FROM meta m JOIN conteudo c ON c.id = m.id "
            "WHERE m.edicao_id = ? ORDER BY m.pagina", (ed_id,)).fetchall()
        for a in ex.extrair_edicao(paginas, data):
            cur = con.execute(
                "INSERT INTO atos(data,data_ato,especie,tipo,rotina,orgao,edicao_id,pagina,meta_id,cabecalho,ementa,"
                "numero,numero_base) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (data, a["data_ato"], a["especie"], a["tipo"], a["rotina"], a["orgao"], ed_id, a["pagina"],
                 a["meta_id"], a["cabecalho"], a["ementa"], a["numero"], a["numero_base"]))
            if a["texto"]:
                con.execute("INSERT INTO atos_texto(id, texto) VALUES(?,?)", (cur.lastrowid, a["texto"]))
            con.execute("INSERT INTO atos_busca(rowid,cabecalho,ementa,corpo) VALUES(?,?,?,?)",
                        (cur.lastrowid, a["cabecalho"], a["ementa"], a["corpo"]))
            total += 1
    con.execute("INSERT INTO atos_busca(atos_busca) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.close()
    return total


if __name__ == "__main__":
    for c in sys.argv[1:]:
        print(c, recriar_atos(c), "atos")
