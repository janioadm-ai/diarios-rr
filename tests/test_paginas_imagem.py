"""Testes da leitura do que é publicado como imagem dentro do diário digital (scripts/paginas_imagem.py)."""
import contextlib
import io
import json
import lzma
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import paginas_imagem as P  # noqa: E402
import releitura as R  # noqa: E402

CABECALHO = "Edição Nº: 5315 Boa Vista-RR, terça-feira, 29 de dezembro de 2026 Página 180 de 440"


def figura(larg=300, alt=200):
    """Uma imagem qualquer, com alguma tinta dentro."""
    px = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, larg, alt), False)
    px.clear_with(255)
    px.set_rect(pymupdf.IRect(20, 20, larg - 20, 60), (0,))
    return px


def palavras(texto, x=500, y=3000, alt=90):
    """Linhas de palavras como um leitor devolve."""
    fora = []
    for n, linha in enumerate(texto.split("\n")):
        cx = x
        for w in linha.split(" "):
            fora.append([n, 0, 0, cx, y + n * 140, 55 * len(w), alt, 95, w])
            cx += 55 * len(w) + 40
    return fora


class Zonas(unittest.TestCase):
    """Onde há conteúdo sem texto digital."""

    def doc(self):
        return pymupdf.open()

    def pagina(self, doc, texto=CABECALHO, y=40):
        pg = doc.new_page(width=595, height=842)
        for n, linha in enumerate(texto.split("\n")):
            pg.insert_text((40, y + 14 * n), linha, fontsize=9)
        return pg

    def test_pagina_com_cabecalho_digital_e_tabela_em_imagem(self):
        # o caso das emendas à LOA 2027: o robô via os 90 caracteres do cabeçalho e pulava a página
        pg = self.pagina(self.doc())
        pg.insert_image(pymupdf.Rect(40, 80, 555, 700), pixmap=figura(), keep_proportion=False)
        (zona, dpi), = P.zonas(pg)
        self.assertAlmostEqual(zona.y0, 80, delta=2)
        self.assertAlmostEqual(zona.y1, 700, delta=2)
        self.assertLess(dpi, 72)

    def test_pagina_so_de_texto_nao_tem_zona(self):
        self.assertEqual(P.zonas(self.pagina(self.doc(), "\n".join(["Resolve nomear o servidor para o cargo em comissão"] * 30))), [])

    def test_pagina_em_branco_nao_tem_zona(self):
        self.assertEqual(P.zonas(self.pagina(self.doc())), [])

    def test_tabela_em_tiras_e_uma_zona_so(self):
        pg = self.pagina(self.doc())
        for n in range(20):
            pg.insert_image(pymupdf.Rect(40, 80 + 28 * n, 555, 108 + 28 * n), pixmap=figura(500, 28), keep_proportion=False)
        self.assertEqual(len(P.zonas(pg)), 1)

    def test_logotipo_repetido_e_selo_pequeno_ficam_de_fora(self):
        doc = self.doc()
        texto = "\n".join(["Resolve nomear o servidor para o cargo em comissão de Chefe de Divisão"] * 12)
        for _ in range(6):
            pg = self.pagina(doc, texto)
            pg.insert_image(pymupdf.Rect(40, 400, 300, 560), pixmap=figura(), keep_proportion=False)      # o mesmo logotipo em toda página
        doc[2].insert_image(pymupdf.Rect(400, 700, 460, 760), pixmap=figura(60, 60), keep_proportion=False)  # selo
        doc[3].insert_image(pymupdf.Rect(40, 600, 555, 800), pixmap=figura(), keep_proportion=False)         # tabela de verdade
        comuns = P.repetidas(doc)
        self.assertEqual([len(P.zonas(pg, comuns)) for pg in doc], [0, 0, 0, 1, 0, 0])

    def test_texto_digital_sobre_a_imagem_nao_e_lido_de_novo(self):
        pg = self.pagina(self.doc())
        pg.insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=figura(), keep_proportion=False)  # fundo da página inteira
        for n in range(20):
            pg.insert_text((40, 100 + 14 * n), "Texto digital por cima do fundo colorido da página", fontsize=9)
        zonas = P.zonas(pg)
        self.assertTrue(all(z.y0 > 360 or z.y1 < 95 for z, _ in zonas), zonas)


class Encaixe(unittest.TestCase):
    ATUAL = "CABEÇALHO\nPORTARIA Nº 1\nPublique-se.\nPORTARIA Nº 2\nPublique-se."

    def test_entra_depois_da_linha_de_cima_e_o_digital_nao_muda(self):
        t = P.encaixar(self.ATUAL, [(["PORTARIA Nº 1\nPublique-se.", "Publique-se."], "ANEXO\n1 Maria")])
        self.assertEqual(t, "CABEÇALHO\nPORTARIA Nº 1\nPublique-se.\nANEXO\n1 Maria\nPORTARIA Nº 2\nPublique-se.")
        self.assertTrue(R.contem(t, self.ATUAL))

    def test_ancora_nao_acerta_pedaco_de_linha(self):
        t = P.encaixar("Boa Vista-RR, 2 de maio\nBoa Vista", [(["Boa Vista"], "TABELA")])
        self.assertEqual(t, "Boa Vista-RR, 2 de maio\nBoa Vista\nTABELA")

    def test_duas_imagens_ficam_na_ordem(self):
        t = P.encaixar("A\nB", [(["A"], "um"), (["B"], "dois")])
        self.assertEqual(t, "A\num\nB\ndois")

    def test_sem_nada_acima_abre_a_pagina_e_sem_ancora_achada_vai_para_o_fim(self):
        self.assertEqual(P.encaixar("A", [([], "um")]), "um\nA")
        self.assertEqual(P.encaixar("A", [(["não existe"], "um")]), "A\num")
        self.assertEqual(P.encaixar("", [([], "um")]), "um")

    def test_so_troca_no_banco_se_o_texto_digital_continuar_inteiro(self):
        self.assertEqual(R.texto_final("imagem", "A\nB", "A\num\nB"), "A\num\nB")
        self.assertEqual(R.texto_final("imagem", "A\nB corrigido", "A\num\nB"), "A\nB corrigido")


class Texto(unittest.TestCase):
    def test_letra_espacada_volta_a_ser_palavra(self):
        for lido, certo in (("JA ZID A DE BRITA", "JAZIDA DE BRITA"), ("FIM D O TRECHO", "FIM DO TRECHO"), ("M apa de Localização", "Mapa de Localização"),
                            ("o Estado de R oraim a, pensando", "o Estado de Roraima, pensando"), ("de a e o que a de um", "de a e o que a de um"),
                            ("sala de aula", "sala de aula")):
            self.assertEqual(P.juntar_letras(lido), certo)

    def test_acento_so_onde_nao_ha_duvida(self):
        self.assertEqual(R.acentuar("saude das familias nos municipios"), "saúde das famílias nos municípios")
        for fica in ("Antonio Jose", "a secretaria", "esta", "www.publicacoes.rr.gov.br", "contato@numero.com", "SAUDE"):
            self.assertEqual(R.acentuar(fica), fica)

    def test_acento_lido_ao_contrario(self):
        self.assertEqual(R.acentuar("Transferèncias e Variacões do exercicio"), "Transferências e Variações do exercício")
        for fica in ("a secretária", "Antônio", "José"):
            self.assertEqual(R.acentuar(fica), fica)

    def test_centavos_lidos_com_ponto(self):
        self.assertEqual(P.limpar("Impostos 775.786.236.18 688.604.912,56"), "Impostos 775.786.236,18 688.604.912,56")
        for fica in ("3.3.90.39", "08.244.055", "149.741.262-53", "07.909.169/0001-19", "1.500 0000", "150,000.00", "Lei 4.320/64", "78.9"):
            self.assertEqual(P.limpar(fica), fica)

    def test_logotipo_e_rabisco_nao_entram(self):
        self.assertFalse(P.serve("GOVERNO DE RORAIMA CADA DIA MELHOR", False))
        self.assertFalse(P.serve("xq wz kkj trw plm qqz bnv xcz wqe rty jkl mnb vcx", False))
        self.assertTrue(P.serve("PORTARIA Nº 29 O COMANDANTE GERAL DO CORPO DE BOMBEIROS MILITAR DO ESTADO DE RORAIMA resolve designar os militares abaixo", False))
        self.assertTrue(P.serve("TOTAL 1.588.688,00 750.000,00 99.999.099 39.901 20.601 0000 1.500 3.3.50.41 9999 2179 10.301.078 20", False))

    def test_anuncio_repetido_nao_entra(self):
        colagem = "EDITAL DELICIA 20 anos ATUREZA: Toñada de Preços n9 357 documentando ESPÉCIE: MATERIAL PERMANENTE OBJETO A presente Tomada de a nossa história."
        site = "SITE DO SERVIDOR PÚBLICO ESTADUAL. Nele você tem acesso a: >> Contra Cheque >> Cédula C >> Calendário de Pagamento >> Legislação"
        for texto in (colagem, site):
            self.assertFalse(P.serve(texto, True) or P.serve(texto, False))
        self.assertTrue(P.serve("O museu vem documentando a vida no lavrado desde a criação do Estado, em 1988, com fotografias e entrevistas.", True))

    def test_timbre_e_carimbo_numa_pagina_com_texto_ficam_de_fora(self):
        digital = "PROJETO DE LEI que estima a receita e fixa a despesa do Estado de Roraima AUTORIA Deputada Ângela Águida"
        timbre = 'ASSEMBLEIA LEGISLATIVA DO ESTADO DE RORAIMA "Amazônia: Patrimônio dos Brasileiros" Roraima Assembleia Legislativa O Poder do Povo'
        carimbo = ("sei! assinatura eletrônica Documento assinado eletronicamente por Fulano de Tal, Governador do Estado de Roraima, em 01/12/2026, "
                   'às 16:02, conforme Art. 5°, XIII, "b", do Decreto Nº 27.971-E/2019. A autenticidade do documento pode ser conferida no endereço '
                   "https://sei.rr.gov.br/autenticar informando o código verificador 24879366 e o código CRC CFB283F8.")
        lista = " ".join(f"{n}. SERVIDOR NÚMERO {n} 149.741.262-5{n} ASSISTENTE DE GABINETE CDI-II" for n in range(1, 6))
        for texto, entra in ((timbre, False), (carimbo, False), (f"{carimbo} {carimbo}", False), (f"{lista} {carimbo}", True)):
            self.assertEqual(P.serve(texto, False, digital), entra, texto[:60])
            self.assertTrue(P.serve(texto, True, digital))  # página que é toda imagem: entra tudo

    def test_ato_parecido_com_outro_da_pagina_entra(self):
        ato = ("PORTARIA Nº {} DE 02 DE MARÇO DE 2017. A SECRETÁRIA DE ESTADO, no uso das atribuições do seu cargo, RESOLVE: Art. 1º Tornar público "
               "o gozo de férias da servidora abaixo relacionada, lotada nesta Secretaria, no mês de fevereiro de 2017.")
        self.assertTrue(P.serve(ato.format("029"), False, ato.format("028")))

    def test_letra_chinesa_nao_entra(self):
        self.assertEqual(P.limpar("LRF, Art. 52, inciso Ⅱ 三 Em Reais\n口\n30 一 Material de consumo"), "LRF, Art. 52, inciso II Em Reais\n30 Material de consumo")

    def test_faixas_de_paginas(self):
        self.assertEqual(P.faixas([116, 12, 115, 117]), "p12,115-117")
        self.assertEqual(P.faixas([1]), "p1")  # começa com "p" para o banco não guardar como número (1 = edição toda)
        self.assertEqual(P.faixas([]), 0)
        self.assertEqual(P.paginas_de("p12,115-117"), {12, 115, 116, 117})
        self.assertEqual((P.paginas_de(0), P.paginas_de(1), P.paginas_de(None)), (set(), set(), set()))


class Tabela(unittest.TestCase):
    """Numa tabela, o nome e o valor da mesma linha ficam juntos."""
    LINHAS = [("Construção de Prédios Públicos", "4.4.90.51", "100.000,00"), ("Manutenção", "3.3.90.30", "60.849,00"),
              ("Ampliação do Estacionamento do Prédio da SEINF", "4.4.90.51", "800.000,00"), ("Serviços de Transportes", "3.3.90.39", "5.040,00"),
              ("Recursos Humanos", "3.1.90.11", "1.830.000,00"), ("Ações de Informática", "4.4.90.52", "48.000,00")] * 4

    def test_linha_da_tabela_fica_inteira(self):
        ws = []
        for n, (nome, natureza, valor) in enumerate(self.LINHAS):
            ws += palavras(nome, 300, 1000 + 150 * n) + palavras(natureza, 3400, 1000 + 150 * n) + palavras(valor, 4600, 1000 + 150 * n)
        zona = pymupdf.Rect(20, 80, 575, 560)
        linhas = R.texto(P.linhas_da_zona({"pp200": ws}, zona)).split("\n")
        self.assertEqual(linhas[0], "Construção de Prédios Públicos 4.4.90.51 100.000,00")
        self.assertEqual(len(linhas), len(self.LINHAS))


class Acervo(unittest.TestCase):
    """A leitura do acervo inteiro: junta as leituras e encaixa o resultado no texto que estiver no banco."""

    def gravar(self, arq, linhas):
        arq.parent.mkdir(exist_ok=True)
        with lzma.open(arq, "wt", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in linhas)

    def test_reforco_que_faltou_nao_derruba_o_resto(self):
        reg = lambda p, texto: {"a": "DOE_29-12-2026.pdf", "p": p, "d": CABECALHO, "v": True, "z": [
            {"r": [40, 80, 555, 700], "dpi": 200, "g": 0, "m": "", "c": [CABECALHO], "ac": 1.0, "l": {"pp200": palavras(texto), "pp300": palavras(texto)}}]}
        with tempfile.TemporaryDirectory() as pasta, contextlib.redirect_stdout(io.StringIO()):
            pasta = Path(pasta)
            self.gravar(pasta / "primeiras/imagens-01.jsonl.xz", [reg(1, "Ginasio de esportes"), reg(2, "Reforma da escola estadual em Mucajaí")])
            self.gravar(pasta / "reforcadas/imagens-01-1.jsonl.xz", [reg(1, "Ginásio de esportes em Caracaraí")])
            P.combinar(pasta / "primeiras", pasta / "reforcadas", pasta / "textos")
            with lzma.open(pasta / "textos/textos-2026.jsonl.xz", "rt", encoding="utf-8") as f:
                partes = {r["p"]: r["partes"] for r in map(json.loads, f)}
        self.assertEqual(partes, {1: [[[CABECALHO], "Ginásio de esportes em Caracaraí"]], 2: [[[CABECALHO], "Reforma da escola estadual em Mucajaí"]]})

    def test_aplicar_encaixa_uma_vez_so(self):
        digital = "ANEXO I\nFicam nomeados os servidores abaixo:\nBoa Vista, 29 de dezembro de 2026"
        escaneada = "Texto que o OCR antigo tirou da página inteira, " + "com muitas palavras, " * 12
        with tempfile.TemporaryDirectory() as pasta, contextlib.redirect_stdout(io.StringIO()):
            banco, textos = Path(pasta) / "doe-2026.sqlite", Path(pasta) / "textos-2026.jsonl.xz"
            con = sqlite3.connect(banco)
            con.executescript("""
                CREATE TABLE edicoes(id INTEGER PRIMARY KEY, data TEXT, arquivo TEXT, ocr INTEGER DEFAULT 0);
                CREATE TABLE meta(id INTEGER PRIMARY KEY, edicao_id INTEGER, pagina INTEGER, data TEXT, orgaos TEXT, areas TEXT, categorias TEXT, tipos TEXT);
                CREATE TABLE conteudo(id INTEGER PRIMARY KEY, texto TEXT);
                CREATE VIRTUAL TABLE busca USING fts5(texto, content='conteudo', content_rowid='id');
                INSERT INTO edicoes VALUES (1, '2026-12-29', 'DOE_29-12-2026.pdf', 0);
                INSERT INTO meta(id, edicao_id, pagina) VALUES (1, 1, 1), (2, 1, 2), (3, 1, 3);""")
            con.executemany("INSERT INTO conteudo VALUES (?, ?)", [(1, digital), (2, escaneada), (3, "Diário Oﬁcial")])
            con.execute("INSERT INTO busca(busca) VALUES ('rebuild')")
            con.commit()
            con.close()
            self.gravar(textos, [{"a": "DOE_29-12-2026.pdf", "p": p, "t": "imagem", "antes": [n, n], "depois": [0, 0], "ac": 1,
                                  "partes": [[["Ficam nomeados os servidores abaixo:"], "1. ESTELA BARROS ASSISTENTE"]]} for p, n in ((1, 12), (2, 3))])
            for vez in (1, 2):
                R.aplicar(banco, textos)
                con = sqlite3.connect(banco)
                um, dois, tres = (t for (t,) in con.execute("SELECT texto FROM conteudo ORDER BY id"))
                self.assertEqual(um, digital.replace("abaixo:", "abaixo:\n1. ESTELA BARROS ASSISTENTE"))
                self.assertEqual((dois, tres), (escaneada, "Diário Oficial"))  # a já lida inteira não muda; a letra colada se separa
                self.assertEqual(con.execute("SELECT ocr FROM edicoes").fetchone()[0], "p1")
                self.assertEqual(con.execute("SELECT rowid FROM busca WHERE busca MATCH 'estela'").fetchall(), [(1,)])
                self.assertEqual(con.execute("SELECT rowid FROM busca WHERE busca MATCH 'oficial'").fetchall(), [(3,)])
                con.close()
                self.assertEqual(Path(f"{banco}.mudou").read_text(), "2" if vez == 1 else "0")


class Edicao(unittest.TestCase):
    """O robô diário: a edição sai com o texto das imagens, e um defeito numa imagem não derruba a edição."""

    def pdf(self, pasta):
        doc = pymupdf.open()
        for n in range(3):
            pg = doc.new_page(width=595, height=842)
            pg.insert_text((40, 40), CABECALHO, fontsize=9)
            if n == 1:
                pg.insert_image(pymupdf.Rect(40, 80, 555, 700), pixmap=figura(), keep_proportion=False)
            else:
                for k in range(20):
                    pg.insert_text((40, 80 + 14 * k), "Resolve nomear o servidor para o cargo em comissão", fontsize=9)
        arq = Path(pasta) / "DOE_29-12-2026.pdf"
        doc.save(arq)
        return arq

    def textos(self, arq):
        with pymupdf.open(arq) as doc:
            return [P.texto_pagina(p) for p in doc]

    class Aqui:
        """Faz o trabalho neste processo, em vez de abrir outros."""
        def __init__(self, *_): pass
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def imap(self, f, tarefas, chunksize=1): return map(f, tarefas)

    def ler(self, leitura):
        """Lê com um leitor de mentira: o teste não depende de nenhum OCR instalado."""
        with tempfile.TemporaryDirectory() as pasta, mock.patch("multiprocessing.Pool", self.Aqui), mock.patch.object(P, "ler_zona", leitura):
            arq = self.pdf(pasta)
            antes = self.textos(arq)
            return antes, *P.completar(arq, antes)

    def test_a_pagina_ganha_o_texto_da_imagem(self):
        antes, depois, mudaram = self.ler(lambda *_: ({"pp200": palavras("AUTORIA: Comissão Mista de Orçamento\nMETA: Ofertar atenção basica"),
                                                       "pp300": palavras("AUTORIA: Comissão Mista de Orçamento\nMETA: Ofertar atenção basica")}, 0))
        self.assertEqual(mudaram, [2])
        self.assertEqual((depois[0], depois[2]), (antes[0], antes[2]))
        self.assertIn("Comissão Mista de Orçamento\nMETA: Ofertar atenção básica", depois[1])
        self.assertTrue(depois[1].startswith(antes[1].split("\n")[0]))

    def test_foto_sem_letra_nao_atrapalha(self):
        for rabisco in ([], palavras("Ginásio de esportes")):
            antes, depois, mudaram = self.ler(lambda *_: ({"pp200": [], "pp300": [], "z230": rabisco}, 0))
            self.assertEqual((depois, mudaram), (antes, []))

    def test_leitor_fora_do_ar_avisa_o_robo(self):
        def falha(*_):
            raise ImportError("rapidocr não instalou")
        with self.assertRaisesRegex(RuntimeError, "nenhuma imagem pôde ser lida"):
            self.ler(falha)

    def test_edicao_que_entrou_sem_as_imagens_e_completada_depois(self):
        sys.modules.setdefault("requests", mock.MagicMock())  # o teste não acessa a internet
        import processar_ano as robo
        from comum import Classificador, abrir_banco
        leitura = lambda *_: ({"pp200": palavras("AUTORIA: Deputada Angela Aguida\nMETA: reforma do ginásio de esportes"),
                               "pp300": palavras("AUTORIA: Deputada Angela Aguida\nMETA: reforma do ginásio de esportes")}, 0)
        with tempfile.TemporaryDirectory() as pasta:
            pasta = Path(pasta)
            (pasta / "pdfs").mkdir()
            arq = self.pdf(pasta)
            con = abrir_banco(pasta / "doe-2026.sqlite")
            con.execute("INSERT INTO edicoes(id, data, arquivo, url_original, ocr) VALUES(1, '2026-12-29', 'DOE_29-12-2026.pdf', 'u', 0)")
            for n, t in enumerate(self.textos(arq), 1):
                con.execute("INSERT INTO meta(id, edicao_id, pagina, data) VALUES(?, 1, ?, '2026-12-29')", (n, n))
                con.execute("INSERT INTO conteudo VALUES(?, ?)", (n, t))
                con.execute("INSERT INTO busca(rowid, texto) VALUES(?, ?)", (n, t))
            manifesto = {"u": {"status": "ok", "data": "2026-12-29", "arquivo": "DOE_29-12-2026.pdf", "imagens": "faltam"},
                         "velha": {"status": "ok", "data": "2026-11-03", "arquivo": "DOE_03-11-2026.pdf"}}
            baixar = lambda sessao, url, destino: destino.write_bytes(arq.read_bytes())
            rodar = lambda ate=float("inf"): robo.completar_imagens(con, Classificador(), None, manifesto, pasta, ate)
            with mock.patch("multiprocessing.Pool", self.Aqui), mock.patch.object(P, "ler_zona", leitura), mock.patch.object(robo, "baixar", baixar):
                self.assertEqual(rodar(ate=0), 0)  # passou da hora: fica para a próxima execução
                self.assertEqual(rodar(), 1)
                self.assertEqual(rodar(), 0)  # na segunda vez não há o que fazer
            self.assertEqual(con.execute("SELECT ocr FROM edicoes").fetchone()[0], "p2")
            self.assertEqual(con.execute("SELECT rowid FROM busca WHERE busca MATCH 'ginasio angela'").fetchall(), [(2,)])
            self.assertEqual(manifesto["u"]["imagens"], 1)
            self.assertNotIn("imagens", manifesto["velha"])
            con.close()

    def test_robo_nao_atrasa_a_edicao_com_muitas_imagens(self):
        sys.modules.setdefault("requests", mock.MagicMock())
        import processar_ano as robo
        with tempfile.TemporaryDirectory() as pasta:
            arq = self.pdf(Path(pasta))
            antes = self.textos(arq)
            leitura = lambda *_: ({"pp200": palavras("AUTORIA: Comissão Mista\nMETA: atenção básica à saúde"),
                                   "pp300": palavras("AUTORIA: Comissão Mista\nMETA: atenção básica à saúde")}, 0)
            with mock.patch("multiprocessing.Pool", self.Aqui), mock.patch.object(P, "ler_zona", leitura), mock.patch.object(robo, "log"):
                textos, lidas, imagens = robo.ler_imagens(arq, antes)
                self.assertEqual((lidas, imagens), ([2], 1))
                self.assertIn("atenção básica à saúde", textos[1])
                with mock.patch.object(robo, "MUITAS_IMAGENS", 0):
                    self.assertEqual(robo.ler_imagens(arq, antes), (antes, [], "faltam"))
                with mock.patch.object(P, "procurar", side_effect=ValueError("PDF com defeito")):
                    self.assertEqual(robo.ler_imagens(arq, antes), (antes, [], "faltam"))

    def test_edicao_do_robo_antigo_so_sai_do_acervo_quando_a_leitura_nova_esta_pronta(self):
        sys.modules.setdefault("requests", mock.MagicMock())
        import processar_ano as robo
        url = f"{robo.BASE_URL}/_edicoes/2026/12/doe-20261231.pdf"
        leitura = lambda *_: ({"pp200": palavras("AUTORIA: Deputada Angela Aguida\nMETA: reforma do ginásio de esportes"),
                               "pp300": palavras("AUTORIA: Deputada Angela Aguida\nMETA: reforma do ginásio de esportes")}, 0)
        with tempfile.TemporaryDirectory() as pasta:
            arq = self.pdf(pasta)
            ano = Path(pasta) / "2026"
            ano.mkdir()
            con = robo.abrir_banco(ano / "doe-2026.sqlite")
            con.execute("INSERT INTO edicoes(id, data, arquivo, url_original, ocr) VALUES(1, '2026-12-31', 'DOE_31-12-2026.pdf', ?, 0)", (url,))
            con.execute("INSERT INTO meta(id, edicao_id, pagina, data) VALUES(1, 1, 1, '2026-12-31')")
            con.execute("INSERT INTO conteudo VALUES(1, 'gratifcação')")
            con.execute("INSERT INTO busca(rowid, texto) VALUES(1, 'gratifcação')")
            con.commit()
            con.close()
            (ano / "manifesto-2026.json").write_text(json.dumps({url: {"status": "ok", "data": "2026-12-31", "arquivo": "DOE_31-12-2026.pdf"}}))

            def rodar(baixar):
                with mock.patch.multiple(robo, baixar=baixar, PAUSA=0, log=mock.DEFAULT, adivinhar_pdfs_do_mes=lambda *_, **__: [],
                                         listar_pdfs_do_mes=lambda sessao, a, mes: [url] if mes == 12 else []), \
                        mock.patch("multiprocessing.Pool", self.Aqui), mock.patch.object(P, "ler_zona", leitura), \
                        mock.patch.object(sys, "argv", ["processar_ano.py", "2026", "--pasta", pasta, "--manter-pdfs"]):
                    robo.main()
                con = sqlite3.connect(ano / "doe-2026.sqlite")
                paginas = con.execute("SELECT e.ocr, m.pagina, c.texto FROM edicoes e JOIN meta m ON m.edicao_id = e.id JOIN conteudo c ON c.id = m.id").fetchall()
                achadas = con.execute("SELECT COUNT(*) FROM busca WHERE busca MATCH 'gratifcacao'").fetchone()[0]
                con.close()
                return paginas, achadas, json.loads((ano / "manifesto-2026.json").read_text())[url]

            paginas, achadas, anotado = rodar(lambda *_: None)  # o site da Imprensa Oficial não respondeu
            self.assertEqual((paginas, achadas, anotado["status"]), ([(0, 1, "gratifcação")], 1, "ok"))
            paginas, achadas, anotado = rodar(lambda sessao, u, destino: destino.write_bytes(arq.read_bytes()))
            self.assertEqual(([(o, n) for o, n, _ in paginas], achadas, anotado["imagens"]), ([("p2", 1), ("p2", 2), ("p2", 3)], 0, 1))
            self.assertIn("reforma do ginásio", paginas[1][2])


if __name__ == "__main__":
    unittest.main()
