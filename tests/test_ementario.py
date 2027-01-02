"""Testes do ementário: de quem é a lei, número lido errado, palavras partidas, contagem por ano e leis que faltam."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ementario  # noqa: E402


def norma(tipo, numero, data, ementa="Dispõe sobre o teste", **extra):
    base = int(numero.split("/")[0].replace(".", "").split("-")[0])
    return {"ordem": (data, 0, base), "ano": int(data[:4]), "tipo": tipo, "titulo": f"{tipo} {numero}", "numero": numero,
            "numero_base": base, "data_ato": data, "data_pub": data, "ementa": ementa, "orgao": "", "edicao": "1", "pagina": 1,
            "url_original": f"https://exemplo/{data}.pdf", "url_copia": "", "texto": "", **extra}


class Republicacao(unittest.TestCase):
    def test_mesmo_numero_com_outra_ementa_nao_e_republicacao(self):
        linhas = [norma("Resolução", "1", "2008-01-15", "Remover, a pedido, a Defensora Pública para a Comarca de Caracaraí"),
                  norma("Resolução", "1", "2008-02-11", "A Comissão Intergestora Bipartite, em reunião extraordinária, aprova o plano"),
                  norma("Resolução", "1", "2008-03-01", "A Comissão Intergestora Bipartite, em reuniâo extraordinaria, aprova o piano")]
        unicas = ementario.deduplicar(linhas)
        self.assertEqual([u["data_pub"] for u in unicas], ["2008-01-15", "2008-02-11"])
        self.assertEqual([r["data"] for r in unicas[1]["repub"]], ["2008-03-01"])

    def test_duas_leis_com_o_mesmo_numero(self):
        """O DOE deu o nº 265 a duas Leis Complementares de 2018; as frases de praxe não fazem delas a mesma lei."""
        linhas = [norma("Lei complementar", "265", "2018-01-22", "Altera a Lei nº 091, de 10 de novembro de 2005, e dá outras providências."),
                  norma("Lei complementar", "265", "2018-02-07", "Altera e acresce dispositivos a Lei Complementar nº 052, de 28 de dezembro "
                        "de 2001, criando a Subcoordenadoria Estadual de Proteção e Defesa Civil e dá outras providências.")]
        self.assertEqual(len(ementario.deduplicar(linhas)), 2)
        creditos = [norma("Decreto orçamentário (créditos)", "100-E", "2009-05-22", f"Abre no orçamento vigente o crédito suplementar de {v} e dá "
                          "outras providências.") for v in ("R$ 942.981,00 (novecentos e quarenta e dois mil reais)", "R$ 50.000,00 (cinquenta mil reais)")]
        self.assertEqual(len(ementario.deduplicar(creditos)), 2)

    def test_numero_de_lei_com_um_algarismo_errado(self):
        """DOE de 29/08/2003: a Lei nº 392 foi lida como "LEI Nº 3922"."""
        catalogo = [{"tipo": 2, "numero": n, "ano": 2003, "data": "2003-08-14", "ementa": e} for n, e in (
            ("392", "Dispõe sobre o plano de cargos e salários dos servidores públicos efetivos do quadro geral."),
            ("391", "Dispõe sobre o serviço voluntário."))]
        linhas = [norma("Lei ordinária", "3922", "2003-08-14", "Dispõe sobre o Plano de Cargos e Salários dos Servidores Públicos Efetivos do Quadro Geral."),
                  norma("Lei ordinária", "3911", "2003-08-14", "Autoriza a doação de imóvel ao Município.")]
        ementario.arrumar_ementas(linhas, catalogo)
        self.assertEqual([(l["numero"], l["numero_base"], l["titulo"]) for l in linhas],
                         [("392", 392, "Lei Ordinária nº 392, de 14 de agosto de 2003"), ("3911", 3911, linhas[1]["titulo"])])

    def test_endereco_de_numero_repetido_leva_a_data(self):
        linhas = [norma("Lei complementar", "265", "2018-01-22", "Altera a Lei nº 091, de 10 de novembro de 2005, e dá outras providências."),
                  norma("Lei complementar", "265", "2018-02-07", "Cria a Subcoordenadoria Estadual de Proteção e Defesa Civil."),
                  norma("Lei complementar", "266", "2018-02-08", "Dispõe sobre o subsídio dos Defensores Públicos.")]
        with tempfile.TemporaryDirectory() as tmp:
            ementario.gravar(linhas, Path(tmp) / "e.sqlite")
            con = sqlite3.connect(Path(tmp) / "e.sqlite")
            self.assertEqual(con.execute("SELECT numero, homonima FROM normas ORDER BY id").fetchall(), [("265", 1), ("265", 1), ("266", None)])
            con.close()

    def test_parte_vetada_e_a_mesma_lei(self):
        plano = "Dispõe sobre o Plano de Cargos, Carreiras e Salários dos Servidores Públicos do Instituto de Terras"
        linhas = [norma("Lei ordinária", "556", "2006-07-25", plano),
                  norma("Lei ordinária", "556", "2006-09-19", f"Parte vetada pelo Governador do Estado, do Projeto de Lei nº 015/06, "
                                                              f"convertido na Lei nº 556, de 25 de julho de 2006, que “{plano}")]
        self.assertEqual(len(ementario.deduplicar(linhas)), 1)

    def test_sem_a_data_do_ato_so_junta_a_mesma_ementa(self):
        def sem_data(data, ementa):
            return {**norma("Resolução", "1/2007", data, ementa), "data_ato": None}
        linhas = [sem_data("2007-01-30", "Fica instituído o Sistema de Cadastramento, Acompanhamento e Fiscalização de Obras Públicas"),
                  sem_data("2007-03-06", "Fica instituído o Sistema de Cadastramento, Acompanhamento e Fiscalização de Obras Públicas"),
                  sem_data("2007-04-10", "O TRIBUNAL DE CONTAS DO ESTADO DE RORAIMA, no exercício de sua competência constitucional"),
                  sem_data("2007-05-22", "O TRIBUNAL DE CONTAS DO ESTADO DE RORAIMA, no exercício de sua competência constitucional")]
        self.assertEqual([u["data_pub"] for u in ementario.deduplicar(linhas)], ["2007-01-30", "2007-04-10", "2007-05-22"])


class Esfera(unittest.TestCase):
    def test_do_estado(self):
        self.assertIsNone(ementario.esfera("Lei ordinária", "LEI Nº 936\n\nInstitui o PAA.\nO GOVERNADOR DO ESTADO DE RORAIMA:\nFaço saber"))
        self.assertIsNone(ementario.esfera("Lei ordinária", "LEI N° 732\nESTADO DE RORAIMA\nG O V E R N A D O R D O E S T A D O D E R O R A I M A"))

    def test_municipal(self):
        for texto in ("LEI Nº 255\n“ISENÇÃO DE IPTU”\nA PREFEITA MUNICIPAL DE CANTÁ - RORAIMA, no uso",
                      "LEI Nº 228/2015\nPLANO MUNICIPAL\nPREFEITA MUNICIPAL DE BONFIM/RR, faço saber",
                      "LEI Nº 201\nO PREFEITO DO MUNICÍPIO DE NORMANDIA, no uso",
                      # o expediente do diário, com o nome do Governador, vem depois de quem assina
                      "LEI N° 011\nA Prefeita Municipal de Mucajaí,\nFAÇO saber que\nDIÁRIO OFICIAL\nGOVERNADOR DO ESTADO\nAIRTON"):
            self.assertEqual(ementario.esfera("Lei ordinária", texto), "municipal", texto)

    def test_decreto_do_estado_que_cita_prefeito(self):
        self.assertIsNone(ementario.esfera("Decreto regulamentar / normativo",
                                           'DECRETO N° 5.925-E\n"Outorga a medalha ao\nPrefeito do Município de Caracaraí."\nO GOVERNADOR DO ESTADO DE RORAIMA, no uso'))

    def test_federal_e_outros_tipos(self):
        self.assertEqual(ementario.esfera("Lei ordinária", "LEI N° 9.804\nFaço saber que o Presidente da República adotou a Medida\n"
                                          "Provisória, que o Congresso Nacional\nAprovou"), "federal")
        self.assertIsNone(ementario.esfera("Portaria normativa", "PORTARIA Nº 1\nO PREFEITO MUNICIPAL DE CANTÁ"))


class NumeroLidoPorImagem(unittest.TestCase):
    def ler(self, cabecalho, numero, data):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / f"doe-{data[:4]}.sqlite"
            con = sqlite3.connect(banco)
            con.executescript("""
                CREATE TABLE edicoes (id INTEGER PRIMARY KEY, data TEXT, edicao TEXT, url_original TEXT, url_copia TEXT);
                CREATE TABLE atos (id INTEGER PRIMARY KEY, data TEXT, data_ato TEXT, tipo TEXT, rotina TEXT, orgao TEXT,
                                   edicao_id INTEGER, pagina INTEGER, cabecalho TEXT, ementa TEXT, numero TEXT, numero_base INTEGER);
                CREATE TABLE atos_texto (id INTEGER PRIMARY KEY, texto TEXT);""")
            con.execute("INSERT INTO edicoes VALUES (1, ?, '1', 'u', 'c')", (data,))
            con.execute("INSERT INTO atos VALUES (1, ?, ?, 'Lei ordinária', '', '', 1, 1, ?, 'Institui o Selo Verde', ?, ?)",
                        (data, data, cabecalho, numero, int(numero.replace(".", ""))))
            con.execute("INSERT INTO atos_texto VALUES (1, 'O GOVERNADOR DO ESTADO DE RORAIMA')")
            con.commit()
            con.close()
            l = ementario.coletar(banco)[0]
        return l["numero"], l["numero_base"], l["titulo"]

    def test_ordinal_que_virou_algarismo(self):
        self.assertEqual(self.ler("LEI N.2 377 DE 26 DE JUNHO DE 2003.", "2", "2003-06-26"),
                         ("377", 377, "Lei Ordinária nº 377, de 26 de junho de 2003"))
        self.assertEqual(self.ler("LEI N.11 380 DE 04 DE JULHO DE 2003.", "11", "2003-07-04")[:2], ("380", 380))

    def test_numero_certo_fica_como_esta(self):
        self.assertEqual(self.ler("LEI Nº 377 DE 26 DE JUNHO DE 2003.", "377", "2003-06-26")[:2], ("377", 377))
        self.assertEqual(self.ler("LEI N.2 171 DE 13 DE MAIO DE 2025.", "2.171", "2025-05-13")[:2], ("2.171", 2171))


class Ementas(unittest.TestCase):
    def arrumar(self, *ementas, catalogo=(), tipo="Lei ordinária", numero="943", data="2013-12-30", texto=""):
        ls = [norma(tipo, numero, data, e, texto=texto) for e in ementas]
        ementario.arrumar_ementas(ls, catalogo)
        return [l["ementa"] for l in ls]

    def test_palavras_partidas(self):
        self.assertEqual(self.arrumar("Altera a lei orça- mentária e dá outras provi- dências", "Dispõe sobre a lei orçamentária e outras providências",
                                      "Cria o curso de pós- graduação", "Cria a bolsa de pós-graduação", "Cria o Fundo CEDCAR- conselho", "Cria\r\num  fundo"),
                         ["Altera a lei orçamentária e dá outras providências", "Dispõe sobre a lei orçamentária e outras providências",
                          "Cria o curso de pós-graduação", "Cria a bolsa de pós-graduação", "Cria o Fundo CEDCAR- conselho", "Cria um fundo"])

    def test_o_que_e_da_pagina_sai(self):
        for lida, limpa in (
                ('Institui o Selo Verde e dá outras providências." 0 GOVERNADOR DO ESTADO DE RORAIMA', "Institui o Selo Verde e dá outras providências."),
                ("Dispõe sobre o registro de recém-nascidos às instituições, entidades BOA VISTA, 13 DE SETEMBRO DE 2016 Diário Oficial Nº. 2843 PÁG.2 e associações",
                 "Dispõe sobre o registro de recém-nascidos às instituições, entidades e associações"),
                ("OFICIAL Dispõe sobre a promoção da Polícia 1944 Militar do Estado", "Dispõe sobre a promoção da Polícia Militar do Estado"),
                ("Altera o Plano de Carreira Voltar ao topo dos Servidores", "Altera o Plano de Carreira dos Servidores"),
                ("Autoriza a contratar crédito junto à Caixa ESTADO DE RORAIMA DIÁRIO OFICIAL JOSÉ DE ANCHIETA", "Autoriza a contratar crédito junto à Caixa…"),
                ("CAPÍTULO II “Institui o Plano de Carreira dos servidores”. Da Estrutura", "Institui o Plano de Carreira dos servidores"),
                ("Altera a Lei nº 431, que “Declara área turística”.", "Altera a Lei nº 431, que “Declara área turística”.")):
            self.assertEqual(ementario.limpar_ementa(lida), limpa)

    def test_ementa_cortada_vem_do_proprio_diario(self):
        inteira = "Altera dispositivos da Lei nº 53 e " + "da Lei nº 99, " * 40 + "e dá outras providências."
        self.assertEqual(self.arrumar(inteira[:419] + "…", texto=f"LEI Nº 943\n{inteira}\nO GOVERNADOR DO ESTADO DE RORAIMA, faço saber"), [inteira])

    def test_catalogo_so_quando_o_diario_confirma(self):
        ficha = {"tipo": 2, "numero": "943", "data": "2013-12-30", "id": 1, "ementa": "Institui o Programa de Gestão Socioassistencial, no valor de 100, e dá outras providências."}
        mista = "Art. 7º Para que possa desincumbir-se “Institui o Programa de Gestão Socioassistencial, no valor de 100, e dá outorgadas as competências: outras providências.” I"
        self.assertEqual(self.arrumar(mista, catalogo=[ficha], texto=mista), [ficha["ementa"]])
        # número diferente, outro ano ou ementa bem lida: fica o que está no diário
        lida = "Institui o Programa de Gestão Socioassistencial, no valor de 100, e dá outorgadas as competências: outras providências."
        self.assertEqual(self.arrumar(mista, catalogo=[{**ficha, "ementa": ficha["ementa"].replace("100", "200")}], texto=mista), [lida])
        self.assertEqual(self.arrumar(mista, catalogo=[{**ficha, "data": "2015-01-28"}], texto=mista), [lida])
        self.assertEqual(self.arrumar("Institui o Programa e fixa prazo", catalogo=[ficha], texto=mista), ["Institui o Programa e fixa prazo"])

    def test_sem_ementa_no_diario(self):
        def ler(artigo, lida="BOA VISTA, 19 DE JUNHO DE 2007 Diário Oficial PÁG. 05"):
            return self.arrumar(lida, tipo="Decreto regulamentar / normativo",
                                texto=f"DECRETO Nº 8.025-E\nO GOVERNADOR DO ESTADO DE RORAIMA, no uso\nR E S O L V E:\nArt. 1º {artigo}")[0]
        self.assertEqual(ler("Fica instituída a Carteira de Identidade Funcional dos Agentes Penitenciários do Estado."),
                         "Ementa não localizada. Art. 1º Fica instituída a Carteira de Identidade Funcional dos Agentes Penitenciários do…")
        # nome, CPF e matrícula de pessoas nunca viram ementa
        for artigo in ("EXONERAR a pedido FULANA DE TAL SILVA, do cargo de Auxiliar", "Nomear o servidor de CPF nº 000.000.000-00 para o cargo",
                       "Ceder o servidor de matrícula nº 1296, lotado na Secretaria"):
            self.assertEqual(ler(artigo), "Ementa não localizada. Veja o texto da publicação.")
        self.assertEqual(ler("Declara luto", lida="Governador do Estado de Roraima"), "Ementa não localizada. Veja o texto da publicação.")

    def test_releitura_nao_entra_no_corpo_do_ato(self):
        cortada = "Regulamenta o funcionamento do Fundo Estadual de Infraestrutura, requisitos de " + "projeto, " * 40
        texto = f"DECRETO Nº 1\n{cortada} CONSIDERANDO o plano\nO GOVERNADOR DO ESTADO DE RORAIMA"
        self.assertTrue(self.arrumar(cortada[:300] + "…", texto=texto)[0].endswith("…"))


class LeiDoEstadoEDoMunicipio(unittest.TestCase):
    def test_mesmo_numero_e_ano_nao_se_misturam(self):
        with tempfile.TemporaryDirectory() as tmp:
            destino = Path(tmp) / "ementario.sqlite"
            ementario.gravar([norma("Lei ordinária", "281", "2001-02-01", "Estima a receita do Município", esfera="municipal"),
                              norma("Lei ordinária", "281", "2001-02-10", "Estima a receita do Estado"),
                              norma("Lei ordinária", "300", "2001-10-18", "Altera a Lei nº 281, de 10 de fevereiro de 2001"),
                              norma("Lei ordinária", "9", "2001-11-01", "Altera a Lei nº 300, de 18 de outubro de 2001", esfera="municipal")], destino)
            con = sqlite3.connect(destino)
            normas = con.execute("SELECT numero_base, esfera, republicacoes FROM normas ORDER BY id").fetchall()
            ligadas = con.execute("SELECT o.numero_base, d.ementa FROM relacoes r JOIN normas o ON o.id = r.origem "
                                  "LEFT JOIN normas d ON d.id = r.destino ORDER BY r.origem").fetchall()
            con.close()
        self.assertEqual(normas, [(281, "municipal", None), (281, None, None), (300, None, None), (9, "municipal", None)])
        self.assertEqual(ligadas, [(300, "Estima a receita do Estado"), (9, None)])


class NormasDoAno(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        destino = Path(self.tmp.name) / "ementario.sqlite"
        ementario.gravar([norma("Lei ordinária", "10", "2003-05-01"), norma("Lei ordinária", "12", "2003-08-01"),
                          norma("Lei ordinária", "15", "2004-02-01"), norma("Lei ordinária", "13", "2004-01-05", esfera="municipal"),
                          norma("Decreto regulamentar / normativo", "5.000-E", "2004-03-01")], destino)
        self.con = sqlite3.connect(destino)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_por_ano(self):
        self.assertEqual(ementario.por_ano(self.con), {"Lei ordinária": {2003: 2, 2004: 2}, "Decreto regulamentar / normativo": {2004: 1}})

    def test_faltantes(self):
        catalogo = [{"tipo": 2, "numero": n, "data": d, "id": i} for n, d, i in
                    (("9", "2002-12-30", 90), ("10", "2003-05-01", 100), ("13", "2003-12-30", 130), ("1.6", "2004-02-02", 160), ("15-A", "2004-02-02", 999))]
        catalogo.append({"tipo": 3, "numero": "1", "data": "2003-01-01", "id": 1})
        # 11: sem ficha, fica no ano da lei anterior; 13: a do município não vale pela do Estado; 14: sem ficha; 1 a 8: ano desconhecido
        self.assertEqual(ementario.faltantes(self.con, catalogo),
                         {"Lei ordinária": {2002: [[9, 90]], 2003: [[11, 0], [13, 130], [14, 0]], 2004: [[16, 160]]},
                          "Lei complementar": {2003: [[1, 1]]}})

    def test_numero_nao_utilizado_nao_falta(self):
        catalogo = [{"tipo": 2, "numero": "11", "data": "2003-06-01", "id": 11, "ementa": "Não Utilizado."},
                    {"tipo": 2, "numero": "14", "data": "2004-01-20", "id": 14, "ementa": "Dispõe sobre o bem não utilizado"}]
        self.assertEqual(ementario.nao_usados(catalogo), {"Lei ordinária": {2003: [11]}})
        self.assertEqual(ementario.faltantes(self.con, catalogo)["Lei ordinária"], {2003: [[13, 0]], 2004: [[14, 14]]})

    def test_sem_catalogo(self):
        self.assertEqual(ementario.catalogo_ale(Path(self.tmp.name) / "nao-existe.json"), [])
        self.assertEqual(ementario.faltantes(self.con, []), {"Lei ordinária": {2003: [[11, 0], [13, 0], [14, 0]]}})

    def test_catalogo_do_repositorio(self):
        catalogo = ementario.catalogo_ale()
        self.assertGreater(sum(x["tipo"] in ementario.TIPO_ALE.values() for x in catalogo), 2500)
        json.dumps(ementario.faltantes(self.con, catalogo))


if __name__ == "__main__":
    unittest.main()
