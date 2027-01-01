"""Testes do número do diário lido no topo da primeira página (scripts/numero_diario.py)."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import numero_diario as nd  # noqa: E402


class Candidatos(unittest.TestCase):
    def numero(self, texto):
        c = nd.candidatos(texto)
        return max(c, key=c.get) if c else None

    def test_formas_do_topo(self):
        topo = "DIÁRIO OFICIAL\nGovernador do Estado - Neudo Ribeiro Campos\n"
        for texto, certo in [
            (topo + "BOA VISTA-RR, (SEXTA-FEIRA) 03 DE JULHO DE 1998\nNº 1.833\nANO VIII 108º ANO DA REPÚBLICA\nSUMÁRIO\n", 1833),
            (topo + "BOA VISTA-RR, (QUARTA-FEIRA) 01 DE SETEMBRO DE 1999\nANO IX 111º ANO DA REPÚBLICA E 9º ANO DA INSTALAÇÃO DO ESTADO N° 163\nSUMÁRIO", 163),
            (topo + "Boa Vista-RR, (segunda-feira) 1º de agosto de 2005 (142)\nRoraima - XV anos\nSUMÁRIO\n", 142),
            ("Roraima - ano XXV\n2022\nBoa Vista-RR, (terça-feira) 30 de abril de 2013\nS U M Á R I O\n", 2022),
        ]:
            with self.subTest(certo):
                self.assertEqual(self.numero(texto), certo)

    def test_dia_e_ano_nao_sao_numero(self):
        self.assertEqual(nd.candidatos("BOA VISTA-RR, (QUINTA-FEIRA) 12 DE MARÇO DE 1998\nANO VIII 108º ANO DA REPÚBLICA\nSUMÁRIO\n"), {})


class Sequencia(unittest.TestCase):
    DIAS = ["1999-03-01", "1999-03-02", "1999-03-03", "1999-03-04", "1999-03-05", "1999-03-08", "1999-03-09"]

    def test_erro_de_leitura_sai_e_o_vao_que_fecha_e_preenchido(self):
        lidos = [{41: 4}, {42: 4}, {}, {94: 4}, {45: 4, 105: 1}, {46: 4}, {47: 4}]
        self.assertEqual(nd.sequencia(list(zip(self.DIAS, lidos))), {0: 41, 1: 42, 2: 43, 3: 44, 4: 45, 5: 46, 6: 47})

    def test_vao_que_nao_fecha_fica_sem_numero(self):  # falta um diário entre o 42 e o 46: não dá para saber qual é qual
        lidos = [{41: 4}, {42: 4}, {}, {}, {46: 4}, {47: 4}, {48: 4}]
        self.assertEqual(nd.sequencia(list(zip(self.DIAS, lidos))), {0: 41, 1: 42, 4: 46, 5: 47, 6: 48})

    def test_numero_ja_conhecido_nao_muda(self):
        con = sqlite3.connect(":memory:")
        con.executescript("CREATE TABLE edicoes(id INTEGER PRIMARY KEY, data TEXT, edicao TEXT); CREATE TABLE meta(id INTEGER PRIMARY KEY, "
                          "edicao_id INTEGER, pagina INTEGER); CREATE TABLE conteudo(id INTEGER PRIMARY KEY, texto TEXT);")
        for i, (dia, ed) in enumerate(zip(self.DIAS, ["41", None, "", "44", None, None, "47"]), 1):
            con.execute("INSERT INTO edicoes VALUES (?,?,?)", (i, dia, ed))
            con.execute("INSERT INTO meta VALUES (?,?,1)", (i, i))
            con.execute("INSERT INTO conteudo VALUES (?,?)", (i, "DIÁRIO OFICIAL"))
        self.assertEqual(nd.numerar(con), (4, 0))
        self.assertEqual([r[0] for r in con.execute("SELECT edicao FROM edicoes ORDER BY id")], ["41", "42", "43", "44", "45", "46", "47"])


class Repetidas(unittest.TestCase):
    def test_vale_a_copia_da_data_impressa(self):
        """O diário de 13/07/1998 também está no arquivo de 13/01/1998, e o de 22/04/2002 abre o arquivo do dia 23."""
        julho = ["DIÁRIO OFICIAL\nBOA VISTA-RR, (SEGUNDA-FEIRA ) 13 DE JULHO DE 1998\n[Nº 1.838\n" + "Atos do Poder Executivo " * 20,
                 "PORTARIA Nº 1 " * 30, "PORTARIA Nº 2 " * 30]
        abril = ["DIÁRIO OFICIAL\nBOA VISTA-RR, ( Segunda —\nFeira) 22 DE ABRIL DE 2002\n" + "Atos do Poder Executivo " * 20,
                 "DECRETO Nº 3 " * 30, "DECRETO Nº 4 " * 30]
        outro = ["DIÁRIO OFICIAL\nBOA VISTA-RR, ( Terça —\nFeira) 23 DE ABRIL DE 2002\n" + "Atos do Poder Legislativo " * 20, "DECRETO Nº 5 " * 30]
        con = sqlite3.connect(":memory:")
        con.executescript("CREATE TABLE edicoes(id INTEGER PRIMARY KEY, data TEXT, edicao TEXT); CREATE TABLE meta(id INTEGER PRIMARY KEY, "
                          "edicao_id INTEGER, pagina INTEGER); CREATE TABLE conteudo(id INTEGER PRIMARY KEY, texto TEXT);")
        for ed, (data, paginas) in enumerate([("1998-01-13", julho), ("1998-07-13", julho), ("2002-04-22", abril), ("2002-04-23", abril + outro)], 1):
            con.execute("INSERT INTO edicoes VALUES (?,?,NULL)", (ed, data))
            for n, texto in enumerate(paginas, 1):
                con.execute("INSERT INTO meta VALUES (?,?,?)", (100 * ed + n, ed, n))
                con.execute("INSERT INTO conteudo VALUES (?,?)", (100 * ed + n, texto))
        fora = nd.paginas_repetidas(con)
        self.assertEqual(fora, {1: {101, 102, 103}, 4: {401, 402, 403}})
        nd.numerar(con, fora)
        self.assertEqual([r[0] for r in con.execute("SELECT edicao FROM edicoes ORDER BY id LIMIT 2")], [None, "1838"])


if __name__ == "__main__":
    unittest.main()
