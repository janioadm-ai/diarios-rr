"""Testes da releitura das páginas escaneadas (scripts/releitura.py) e dos cabeçalhos antigos (scripts/atos.py)."""
import json
import lzma
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import atos  # noqa: E402
import releitura  # noqa: E402

PAGINA = json.loads(lzma.decompress((RAIZ / "tests" / "leituras" / "1998-03-12_p2.json.xz").read_bytes()))


def palavra(texto, x, y, conf=90, largura=None, altura=60, linha=0):
    return [0, 0, linha, x, y, largura or 45 * len(texto), altura, conf, texto]


class Votacao(unittest.TestCase):
    def leituras(self, *formas):
        """Uma linha de apoio igual em todas e uma palavra que cada leitor leu de um jeito."""
        nomes = ["t230", "b300", "t200", "pp", "antiga"]
        return {n: [palavra("Secretaria", 100, 100), palavra("de", 600, 100), palavra(f, 720, 100, largura=400)]
                for n, f in zip(nomes, formas)}

    def lido(self, *formas):
        return [w[-1] for w in releitura.combinar(self.leituras(*formas))][-1]

    def test_vence_a_palavra_certa(self):
        self.assertEqual(self.lido("Administraçao", "Adminiwtração", "Administração", "Administração", "Admimstraçlo"), "Administração")

    def test_nome_raro_fica_com_a_maioria(self):  # nome que não está no vocabulário: decide o voto
        self.assertEqual(self.lido("Zwqkim", "Zwqkim", "Zwqkim", "Zwqkin", "Zwokim"), "Zwqkim")

    def test_numero_so_disputa_com_numero(self):
        self.assertEqual(self.lido("4.201", "4.201", "4.201", "Estado", "Estado"), "4.201")

    def test_rabisco_de_assinatura_sai(self):
        leit = self.leituras(*["Saúde"] * 5)
        leit["t230"].append(palavra("Ze", 900, 900, conf=40))
        self.assertNotIn("Ze", [w[-1] for w in releitura.combinar(leit)])

    def test_palavra_que_um_leitor_nao_viu_entra(self):
        leit = self.leituras(*["Saúde"] * 5)
        for n in ("b300", "pp"):
            leit[n].append(palavra("Governador", 100, 400))
        self.assertIn("Governador", [w[-1] for w in releitura.combinar(leit)])


class Coladas(unittest.TestCase):
    def test_so_separa_o_que_nos_diarios_digitais_vem_separado(self):
        for lido, certo in (("DASILVA", "DA SILVA"), ("daCosta,", "da Costa,"), ("(DESOUZA)", "(DE SOUZA)"), ("demarço", "de março"),
                            ("GERALDO", "GERALDO"), ("Década", "Década"), ("MINAS", "MINAS"), ("estruturada", "estruturada"), ("SILVA", "SILVA")):
            self.assertEqual(releitura.descolar(lido), certo)


class Documentos(unittest.TestCase):
    """CPF e CNPJ (números fictícios de praxe): vale a leitura em que o dígito verificador confere."""
    def ler(self, *formas):
        nomes, leituras = ["t230", "b300", "t200", "pp", "antiga"], {}
        for nome, linha in zip(nomes, formas):
            x, leituras[nome] = 1000, []
            for t in linha.split():
                leituras[nome].append([0, 0, 0, x, 2000, 24 * len(t), 60, 80, t])
                x += 24 * len(t) + 30
        return " ".join(w[8] for w in sorted(releitura.combinar(leituras), key=lambda w: w[3]))

    def test_vence_o_numero_valido(self):
        self.assertEqual(self.ler("CPF 529.982.247-26", "CPF 529.982.247-26", "CPF 529,982.247-25", "CPF 529.982.241-25"), "CPF 529.982.247-25")
        self.assertEqual(self.ler("CGC 11.222.333/0001 81", "CGC 11.222.333/000181", "CGC 11.222.333/0001-81"), "CGC 11.222.333/0001-81")

    def test_numero_lido_como_letras(self):
        self.assertIn("529.982.247-25", self.ler("aIzaaoxxTITAZS", "TIGA72.202-49x", "MGxA72202ADxxx", "529.982.247-25", "529.982.247-25"))

    def test_numero_sem_digito_certo_fica_como_foi_lido(self):  # erro do próprio diário: nada é "consertado"
        self.assertEqual(self.ler("CPF 529.982.247-26", "CPF 529.982.247-26", "CPF 529.982.247-26"), "CPF 529.982.247-26")


class OrdemDeLeitura(unittest.TestCase):
    def pagina(self, torta=0.0):
        ps = []
        for n in range(30):
            y = 900 + n * 110
            for base, lado in ((300, "esq"), (3200, "dir")):
                for k in range(5):
                    x = base + k * 480
                    ps.append(palavra(f"{lado}{n}", x, round(y + torta * x), largura=420, altura=80))
        return ps

    def test_duas_colunas(self):
        for torta in (0.0, 0.02, -0.02):
            linhas = [x.split()[0] for x in releitura.texto(releitura.montar(self.pagina(torta), 5950, 8420)).split("\n")]
            self.assertEqual(linhas, [f"esq{n}" for n in range(30)] + [f"dir{n}" for n in range(30)], f"inclinação {torta}")

    def test_pagina_de_verdade(self):
        t = releitura.texto(releitura.montar(releitura.combinar(PAGINA["r"]), *PAGINA["m"]))
        self.assertIn("LEI Nº 191 de 12 de Março de 1998.", t)
        self.assertIn("ficam obrigados a realizar exames preventivos de câncer, gratuitamente, em\nmulheres carentes.", t)
        self.assertIn("HÉRCIA CIDADE NOGUEIRA", t)
        self.assertLess(t.index("LEI Nº 191"), t.index("DECRETO Nº 1.868-E"))

    def test_caixa_larga_demais_nao_parte_a_linha(self):  # o leitor deu a "OTTOMAR" a largura da assinatura toda
        linha = [palavra("OTTOMAR", 100, 112, largura=1160, altura=66), palavra("DE", 560, 100, altura=100), palavra("SOUSA", 700, 100, altura=100),
                 palavra("PINTO", 1010, 100, altura=100)]
        palavras = releitura.combinar({n: linha for n in ("t230", "b300", "antiga")})
        self.assertEqual(releitura.texto(releitura.montar(palavras, 6000, 8400)), "OTTOMAR DE SOUSA PINTO")

    def test_titulo_centralizado_sobre_as_duas_colunas(self):  # expediente: "OTTOMAR DE  SOUSA PINTO", com as palavras espaçadas
        colunas = [palavra(t, x + 420 * i, 1000 + 90 * n, largura=380) for n in range(30) for x in (300, 3100)
                   for i, t in enumerate(["Secretaria", "de", "Estado", "da", "Saúde", "pública"])]
        nome = [palavra("OTTOMAR", 2150, 3900, largura=440), palavra("DE", 2670, 3900, largura=150),
                palavra("SOUSA", 2910, 3900, largura=330), palavra("PINTO", 3320, 3900, largura=330)]
        linhas = releitura.texto(releitura.montar(colunas + nome, 6000, 8400)).split("\n")
        self.assertEqual(linhas[-1], "OTTOMAR DE SOUSA PINTO")
        self.assertEqual(len(linhas), 61)  # as 30 linhas de cada coluna continuam separadas

    def test_editais_em_tres_colunas(self):  # Justiça do Trabalho em três colunas em cima, o resto da página em duas
        frase = ["Dado", "e", "passado", "na", "Secretaria"]
        tres = [palavra(f"{t}{lado}{n}", x + 340 * i, 900 + 90 * n, largura=300) for n in range(25)
                for lado, x in (("a", 250), ("b", 2150), ("c", 4050)) for i, t in enumerate(frase)]
        duas = [palavra(f"{t}{lado}{n}", x + 520 * i, 3600 + 90 * n, largura=480) for n in range(25)
                for lado, x in (("e", 250), ("d", 3100)) for i, t in enumerate(frase)]
        linhas = [x.split()[0] for x in releitura.texto(releitura.montar(tres + duas, 6000, 8400)).split("\n")]
        self.assertEqual(linhas, [f"Dado{lado}{n}" for lado in "abced" for n in range(25)])

    def test_enganos_certos_da_leitura(self):
        def linha(t):
            return releitura.texto([[palavra(p, 0, 0) for p in t.split(" ")]])
        self.assertEqual(linha("LEIN* 289 de 17"), "LEI Nº 289 de 17")
        self.assertEqual(linha("DECRETON° 3.511-E"), "DECRETO Nº 3.511-E")
        self.assertEqual(linha("no valor de RS 1.000,00"), "no valor de R$ 1.000,00")
        self.assertEqual(linha("Porto Alegre RS 2001"), "Porto Alegre RS 2001")


class TrocaNoBanco(unittest.TestCase):
    def test_so_troca_se_for_melhor(self):
        bom, ruim = "O Governador do Estado de Roraima nomeia o servidor", "O Govemador do Eslado de Roraíma nomcia o scrvidor"
        self.assertEqual(releitura.texto_final("escaneada", ruim, bom), bom)
        self.assertEqual(releitura.texto_final("escaneada", bom, ruim), bom)
        self.assertEqual(releitura.texto_final("escaneada", bom, ""), bom)
        self.assertEqual(releitura.texto_final("com_imagem", bom, "Projeção atuarial das receitas e despesas do regime"),
                         bom + "\nProjeção atuarial das receitas e despesas do regime")

    def test_aplicar(self):
        with tempfile.TemporaryDirectory() as d:
            banco, textos = Path(d) / "doe-1998.sqlite", Path(d) / "textos.jsonl.xz"
            con = sqlite3.connect(banco)
            con.executescript("""
                CREATE TABLE edicoes(id INTEGER PRIMARY KEY, data TEXT, arquivo TEXT, ocr INTEGER DEFAULT 0);
                CREATE TABLE meta(id INTEGER PRIMARY KEY, edicao_id INTEGER, pagina INTEGER, data TEXT, orgaos TEXT, areas TEXT,
                                  categorias TEXT, tipos TEXT);
                CREATE TABLE conteudo(id INTEGER PRIMARY KEY, texto TEXT);
                CREATE VIRTUAL TABLE busca USING fts5(texto, content='conteudo', content_rowid='id');
                INSERT INTO edicoes VALUES (1, '1998-03-12', 'DOE_12-03-1998.pdf', 0), (2, '1998-03-13', 'DOE_13-03-1998.pdf', 0);
                INSERT INTO meta(id, edicao_id, pagina, data) VALUES (1, 1, 2, '1998-03-12'), (2, 2, 1, '1998-03-13');
                INSERT INTO conteudo VALUES (1, 'O Govemador do Eslado nomcia o scrvidor'), (2, 'outra');
                INSERT INTO busca(busca) VALUES ('rebuild');""")
            con.commit()
            con.close()
            with lzma.open(textos, "wt", encoding="utf-8") as f:
                f.write(json.dumps({"a": "DOE_12-03-1998.pdf", "p": 2, "t": "escaneada", "texto": "O Governador do Estado nomeia o servidor"}) + "\n")
            releitura.aplicar(banco, textos)
            con = sqlite3.connect(banco)
            self.assertEqual(con.execute("SELECT rowid FROM busca WHERE busca MATCH 'governador'").fetchall(), [(1,)])
            self.assertEqual(con.execute("SELECT rowid FROM busca WHERE busca MATCH 'scrvidor'").fetchall(), [])
            self.assertEqual(con.execute("SELECT id, ocr FROM edicoes ORDER BY id").fetchall(), [(1, 1), (2, 0)])
            con.close()


class CabecalhosAntigos(unittest.TestCase):
    CASOS = [
        ("1998-07-03", "LEIN* 208 de 03 de julho de 1998.", "LEI Nº 208 de 03 de julho de 1998."),
        ("1998-07-03", "LEI Nº 207 de 03 de julho de 199€.", "LEI Nº 207 de 03 DE JULHO DE 1998."),
        ("2001-07-10", "LEI N* 290 DE 06 DE suLmo DE 2001.", "LEI Nº 290 DE 06 DE JULHO DE 2001."),
        ("1999-09-01", "LEI 230 de 02 de agosto de 1999.", "LEI Nº 230 de 02 de agosto de 1999."),
        ("2000-05-11", "DECRETO Nº3. 869-E de 10de MAIO de 2000,", "DECRETO Nº 3.869-E de 10 DE MAIO DE 2000,"),
        ("2003-01-10", "SEINF/DPAF/PORTARIA DE N° 1983/2002 - Designar o (os)", "PORTARIA Nº 1983/2002/SEINF/DPAF\nDesignar o (os)"),
        ("1998-10-21", "DECRETO Nº 2614 — E de 02 de abril de 1998.", "DECRETO Nº 2614-E de 02 de abril de 1998."),
        ("1998-04-03", "DECRETO Nº 1.892-E de31 de março de 1998.", "DECRETO Nº 1.892-E de 31 de março de 1998."),
        ("1998-05-19", "DECRETO Nº I918-E DE 31 DE MARÇO DE 1998", "DECRETO Nº 1918-E DE 31 DE MARÇO DE 1998"),
        ("2003-07-16", "PORTARIA/GAB/SEAD N° 539 DE 15 DE JULHO DE 2003", "PORTARIA Nº 539/GAB/SEAD DE 15 DE JULHO DE 2003"),
        ("2007-01-10", "PORTARIA/JUCERR/PRESI/N.º01/2007", "PORTARIA Nº 01/2007/JUCERR/PRESI"),
        ("2001-10-19", "SETRABES PORTARIA N.º 393/01", "PORTARIA Nº 393/01/SETRABES"),
        ("2003-06-27", "LEI N.2 377 DE 26 DE JUNHO DE 2003.", "LEI Nº 377 DE 26 DE JUNHO DE 2003."),  # "º" lido como 2
        ("2002-04-19", "PORTARIA N° 0 3 9 / 2 0 0 2", "PORTARIA Nº 039/2002"),
        ("2002-05-02", "DECRETO N° 4 . 7 3 6-E", "DECRETO Nº 4.736-E"),
        ("2004-03-09", "DECRETO N.2 5.662-E DE 08 DE MARÇO DE 2004.", "DECRETO Nº 5.662-E DE 08 DE MARÇO DE 2004."),
        ("2004-12-27", "DECRETO\n2004.\nN°6125-E DE 23 DE\nDEZEMBRO\nDE\nAbre no", "DECRETO Nº 6125-E DE 23 DE DEZEMBRO DE 2004.\n\n\n\n\nAbre no"),
        ("2003-06-04", "DECRETO\nN.°\n81 - P - de 02\nde\nJunho\nde\n2003.", "DECRETO Nº 81-P - de 02 de Junho de 2003.\n\n\n\n\n\n"),
        ("1999-11-08", "DECRETO Nº 3.632-K, DE 8 DE NOVEMBRO DE 1999", "DECRETO Nº 3.632-E, DE 8 DE NOVEMBRO DE 1999"),
        ("2005-03-04", "DECRETO Nº 6.178-E DE 4 DE\nFEVEREIRO DE 2005.", "DECRETO Nº 6.178-E DE 4 DE FEVEREIRO DE 2005.\n"),
        # citação, anexo e texto corrido ficam como estão
        ("2002-01-10", "ANEXO DA PORTARIA N.° 0108/03", "ANEXO DA PORTARIA N.° 0108/03"),
        ("2002-01-10", "Art. 2º Revoga a PORTARIA Nº 12/2001", "Art. 2º Revoga a PORTARIA Nº 12/2001"),
        ("1999-01-10", "de acordo com a LEI Nº 20", "de acordo com a LEI Nº 20"),
    ]

    def test_forma_de_hoje(self):
        for data, lido, certo in self.CASOS:
            with self.subTest(lido):
                self.assertEqual(atos._arrumar_antigo(lido, data), certo)

    def test_portaria_com_sigla_vira_ato(self):
        pagina = ("PROGE/GAB/PORTARIA N.º 089-P/2003\nO PROCURADOR-GERAL DO ESTADO DE RORAIMA, no uso de suas atribuições legais,\n"
                  "RESOLVE:\nDesignar o servidor FULANO DE TAL para responder pela chefia da Divisão.\n")
        lidos = atos.Extrator().extrair_edicao([(1, 4, pagina)], "2003-09-01")
        self.assertEqual([(a["tipo"][:8], a["numero"]) for a in lidos], [("Portaria", "089-P/2003/PROGE/GAB")])

    def test_decreto_sem_ementa_vale_o_artigo_primeiro(self):
        pagina = ("DECRETO Nº 1.974-E, de 05 de maio de 1998.\nO GOVERNADOR DO ESTADO DE RORAIMA, no uso das atribuições que lhe confere o "
                  "artigo 62 da Constituição Estadual,\nDECRETA:\nArt. 1º - Fica criada a Escola Estadual CRISTO REIS, localizada na Vicinal 1, "
                  "Município de Alto Alegre.\nArt. 2º - Este Decreto entra em vigor na data de sua publicação.\n"
                  "Palácio Senador Hélio Campos - RR, 05 de maio de 1998.\nNEUDO RIBEIRO CAMPOS\nGovernador do Estado\n")
        (a,) = atos.Extrator().extrair_edicao([(1, 2, pagina)], "1998-05-14")
        self.assertEqual(a["tipo"], "Decreto regulamentar / normativo")
        self.assertEqual(a["ementa"], "Fica criada a Escola Estadual CRISTO REIS, localizada na Vicinal 1, Município de Alto Alegre")

    def ler(self, data, *atos_):
        corpo = ("\nO GOVERNADOR DO ESTADO DE RORAIMA, no uso das atribuições de seu cargo,\nDECRETA:\nArt. 1º É concedido o Diploma "
                 "Amigo de Roraima a {}, bombeiro.\n")
        portaria = "\nO SECRETÁRIO DE ESTADO DA SAÚDE, no uso das atribuições legais, RESOLVE:\nDesignar a servidora {} para a comissão.\n"
        texto = "".join(c + (corpo if c.startswith("DECRETO") else portaria).format(f"PESSOA {i}") for i, c in enumerate(atos_))
        return [(a["cabecalho"], a["corpo"].count("PESSOA")) for a in atos.Extrator().extrair_edicao([(1, 1, texto)], data)]

    def test_cabecalho_sujo_ou_ilegivel_nao_gruda_no_anterior(self):
        lidos = self.ler("1998-01-05", "PORTARIA Nº 1354-P/98 - GAB/SEAD, 05 de Janeiro de 1998.",
                         "PORTARIA Nº 1355 P/98 - GAB/SEAD, 05 .de Janeiro de 1998.", "PORTARIA NO MSIES PAIS GAB/SEAD, 07 de Janeiro de 1998,")
        self.assertEqual(lidos, [("PORTARIA Nº 1354-P/98 - GAB/SEAD, 05 de Janeiro de 1998.", 1),
                                 ("PORTARIA Nº 1355-P/98 - GAB/SEAD, DE 5 DE JANEIRO DE 1998", 1),
                                 ("PORTARIA Nº (ilegível), DE 7 DE JANEIRO DE 1998", 1)])

    def test_numero_pela_sequencia(self):
        d = "DECRETO Nº {} de 02 de abril de 1998."
        certos = [c for c, _ in self.ler("1999-07-26", d.format("2874-E"), d.format("2575-E"), d.format("2876-E"),
                                         "DECRETO Nº AS9 E de 02 de abril de 1998.", d.format("2878-E"))]
        self.assertEqual([c.split(" de ")[0].split(",")[0] for c in certos], [f"DECRETO Nº {n}-E" for n in range(2874, 2879)])
        # portarias saem fora de ordem: número legível fica como foi lido
        p = "PORTARIA Nº {}/SESAU/DEPAF, 08 de Junho de 1998."
        self.assertEqual([c for c, _ in self.ler("1998-06-17", p.format(316), p.format(313), p.format(318))],
                         [p.format(n) for n in (316, 313, 318)])
        # o 2.024-E que falta entre os dois está mais adiante na edição: o 2.026-E fica
        certos = [c for c, _ in self.ler("1998-06-02", *(d.format(n) for n in ("2.023-E", "2.026-E", "2.025-E", "2.024-E")))]
        self.assertEqual([c.split(" de ")[0] for c in certos], [f"DECRETO Nº 2.0{n}-E" for n in (23, 26, 25, 24)])

    def test_palavra_do_cabecalho_com_letra_errada(self):
        g = "O GOVERNO DO ESTADO DE RORAIMA, no uso de suas\natribuições legais,\nDECRETA:\nArt. 1º Fica criada a Escola Estadual.\n"
        p = "O LIQUIDANTE / INVENTARIANTE DO DEPARTAMENTO DE ESTRADAS, no uso de suas\natribuições legais, RESOLVE:\nDesignar a servidora.\n"
        def um(data, cab, corpo):
            return [c for c, _ in self.ler(data, "DECRETO Nº 3.604-E DE 07 DE OUTUBRO DE 1999.", cab + "\n" + corpo)][1:]
        self.assertEqual(um("1999-11-17", "DESRETO Nº 3.605 E Boa Vista - RR, 08 de outubro de 1999.", g), ["DECRETO Nº 3.605-E, DE 8 DE OUTUBRO DE 1999"])
        self.assertEqual(um("2003-07-22", "PORIARIA Nº 015/2003 GAB/LIQ/INV/DER-RR Em extinção", p), ["PORTARIA Nº 015/2003 - GAB/LIQ/INV/DER"])
        self.assertEqual(um("1999-09-01", "Gab.Civil-PORTARIA N.º 039/99", p), ["PORTARIA Nº 039/99/GAB/CIVIL"])
        self.assertEqual(um("2005-02-16", "EXTRATO DA PORTARIA Nº 253/2005. O Diretor Presidente da", p), ["PORTARIA Nº 253/2005 (extrato)"])
        self.assertEqual(um("2003-06-17", "SEAAB/GAB/PORTARIA Nº /2003.", p.replace("LIQUIDANTE / INVENTARIANTE", "SECRETÁRIO")), ["PORTARIA Nº (ilegível)"])
        # citação no meio do texto não é cabeçalho
        self.assertEqual(um("2003-07-22", "Considerando o disposto na\nPORTARIA Nº 015/2003, resolve", p), [])

    def test_diario_recente_nao_muda(self):
        pagina = "SEINF/DPAF/PORTARIA Nº 1983/2022\nDesignar o servidor.\n"
        self.assertEqual(atos.Extrator().extrair_edicao([(1, 1, pagina)], "2022-09-01"), [])


class LeisLocalizadas(unittest.TestCase):
    def test_lei_impressa_com_o_numero_errado(self):
        """No DOE de 12/03/1998, a Lei nº 192 saiu como "LEI Nº 191": vale o número da planilha."""
        leis = next(v for k, v in atos.leis_localizadas().items() if k.endswith("doe-19980312.pdf"))
        t = releitura.texto(releitura.montar(releitura.combinar(PAGINA["r"]), *PAGINA["m"]))
        lidos = atos.Extrator().extrair_edicao([(1, 2, t)], "1998-03-12", localizadas=leis)
        (lei,) = [a for a in lidos if a["tipo"] == "Lei ordinária"]
        self.assertEqual((lei["numero"], lei["data_ato"]), ("192", "1998-03-12"))
        self.assertIn("exames preventivos de câncer", lei["texto"])
        self.assertNotIn("CRISTINA", lei["texto"])
        self.assertEqual([a["numero"] for a in lidos if a["especie"] == "Decretos"], ["1.867-E", "1.868-E"])

    def test_mensagem_de_veto_com_a_mesma_ementa(self):
        """O veto parcial cita a ementa antes da lei: o texto começa na lei, não na mensagem."""
        ementa = "Institui o Programa Meu Primeiro Emprego e dá outras providências."
        pagina = ("MENSAGEM GOVERNAMENTAL Nº 21\nComunico a Vossa Excelência que decidi vetar\nPARCIALMENTE o Projeto de Lei nº 022/02, "
                  f"que \"{ementa}\"\nRazões do veto: falta de previsão orçamentária.\nLE1 N* 3 de DE 2002\n{ementa}\n"
                  "O GOVERNADOR DO ESTADO DE RORAIMA, faço saber que a Assembléia Legislativa aprovou e eu sanciono a seguinte Lei:\n"
                  "Art. 1º Fica instituído o Programa.\n")
        lei = {"pagina": 4, "tipo": "Lei ordinária", "numero": 334, "data_ato": "2002-06-06", "ementa": ementa}
        (a,) = [x for x in atos.Extrator().extrair_edicao([(1, 4, pagina)], "2002-06-07", localizadas=[lei]) if x["tipo"] == "Lei ordinária"]
        self.assertEqual(a["cabecalho"], "LEI Nº 334, DE 6 DE JUNHO DE 2002")
        self.assertNotIn("veto", a["texto"])
        self.assertIn("Art. 1º", a["texto"])

    def test_ementa_ilegivel_vale_a_linha_do_numero(self):
        """DOE de 28/06/2001: "LEI COMPLEMENTAR Nº 040 DE 18 DE Junho D 2001.", com a ementa quase toda ilegível."""
        pagina = ("LEI COMPLEMENTAR Nº 040 DE 18 DE Junho D 2001.\nde Altera dezembro dopoolsives do I.el Complementar nº eoa, de 30\n"
                  "O GOVERNADOR DO ESTADO DE RORAIMA, faço saber que a Assembléia aprovou e eu sanciono a seguinte Lei:\n"
                  "Art. 1º Fica revogado o inciso III do art. 7º do Código Tributário.\n"
                  "DECRETO Nº 4.312-E DE 26 DE JUNHO DE 2001.\nO GOVERNADOR DO ESTADO DE RORAIMA DECRETA:\nArt. 1º Ficam nomeados os representantes.\n")
        lei = {"pagina": 1, "tipo": "Lei complementar", "numero": 40, "data_ato": "2001-06-28",
               "ementa": "Altera dispositivo da Lei Complementar Nº 008, de 30 de dezembro de 1994 e dá outras providências."}
        lidos = atos.Extrator().extrair_edicao([(1, 1, pagina)], "2001-06-28", localizadas=[lei])
        self.assertEqual([a["numero"] for a in lidos], ["40", "4.312-E"])
        self.assertIn("Fica revogado", lidos[0]["texto"])


if __name__ == "__main__":
    unittest.main()
