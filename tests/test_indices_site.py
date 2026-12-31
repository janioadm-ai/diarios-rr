"""Testes dos arquivos que aceleram a busca do site (scripts/indices_site.py) e da numeração dos atos por data.

Montam um banco pequeno, com a mesma estrutura do acervo, e conferem que:
1. "quente" traz todas as páginas de navegação do banco, com o conteúdo certo (o motor depende disso para achar cada
   registro sem perguntar ao servidor);
2. "fichas" traz os mesmos dados que o SQL devolve;
3. uma edição relida depois das outras continua no lugar dela, por data (o filtro de período depende disso).
"""
import json
import random
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import unittest
from array import array
from pathlib import Path

import regressao  # noqa: F401  (põe scripts/ no caminho de importação)
import atos
import comum
import indices_site

RAIZ = Path(__file__).resolve().parent.parent
PALAVRAS = [f"palavra{i}" for i in range(3000)] + ["decreto", "portaria", "saúde", "orçamento"] * 200


def ato(n, tipo="Portaria de pessoal"):
    return {"data_ato": None, "especie": "Portarias", "tipo": tipo, "rotina": "Férias" if n % 3 == 0 else "", "orgao": "|SESAU|",
            "pagina": 1, "meta_id": n, "cabecalho": f"PORTARIA Nº {n}", "ementa": "ementa " * 5, "numero": str(n),
            "numero_base": n, "numero_norm": str(n), "texto": None, "corpo": " ".join(random.choices(PALAVRAS, k=300))}


class IndicesDoSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        random.seed(1)
        cls.pasta = Path(tempfile.mkdtemp())
        cls.banco = cls.pasta / "doe-2099.sqlite"
        con = comum.abrir_banco(cls.banco)
        con.executescript(atos.ESQUEMA_ATOS)
        n = 0
        for ed in range(1, 31):
            con.execute("INSERT INTO edicoes(id,data,edicao,arquivo,url_original,paginas) VALUES(?,?,?,?,?,?)",
                        (ed, f"2099-01-{ed:02d}", str(5000 + ed), "x.pdf", f"https://exemplo/{ed}", 40))
            for pag in range(1, 41):
                n += 1
                texto = " ".join(random.choices(PALAVRAS, k=random.choice((20, 900, 2500))))  # curtas e com transbordo
                con.execute("INSERT INTO meta(id,edicao_id,pagina,data,orgaos,areas,categorias,tipos) VALUES(?,?,?,?,?,?,?,?)",
                            (n, ed, pag, f"2099-01-{ed:02d}", "|SESAU|" if n % 2 else "|SEED|IDJUV|", "|Saúde|" if n % 5 else "", "", ""))
                con.execute("INSERT INTO conteudo(id,texto) VALUES(?,?)", (n, texto))
                con.execute("INSERT INTO busca(rowid,texto) VALUES(?,?)", (n, texto))
            atos._inserir_edicao(con, ed, f"2099-01-{ed:02d}", [ato(n - 40 + i) for i in range(1, 41)])
        for t in ("busca", "atos_busca"):
            con.execute(f"INSERT INTO {t}({t}) VALUES('optimize')")
        con.commit()
        con.execute("VACUUM")
        cls.con, cls.dados = con, cls.banco.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        shutil.rmtree(cls.pasta, ignore_errors=True)

    def quente(self, grupo):
        b = indices_site.gerar_quente(self.dados, self.con, grupo)
        n = struct.unpack("<I", b[:4])[0]
        nums = struct.unpack(f"<{n}I", b[4:4 + 4 * n])
        self.assertEqual(len(b), 4 + 4 * n + 4096 * n)
        return {p: b[4 + 4 * n + i * 4096:4 + 4 * n + (i + 1) * 4096] for i, p in enumerate(nums)}

    def test_quente_tem_a_navegacao_inteira(self):
        arq = indices_site.Arquivo(self.dados)
        raiz = dict(self.con.execute("SELECT name, rootpage FROM sqlite_master WHERE rootpage > 0"))
        for grupo, tabelas in (("paginas", ("conteudo", "busca_data", "busca_docsize")), ("atos", ("atos", "atos_busca_data"))):
            q = self.quente(grupo)
            for p, conteudo in q.items():
                self.assertEqual(conteudo, self.dados[p * 4096:(p + 1) * 4096])
            self.assertIn(0, q)
            for t in tabelas:
                ids = [r[0] for r in self.con.execute(f"SELECT rowid FROM {t}")]
                for ident in random.sample(ids, min(200, len(ids))):
                    folha = arq.folhas_da_faixa(raiz[t], ident, ident)
                    self.assertEqual(len(folha), 1)
                    n = raiz[t]                      # desce da raiz até a folha só com o que está em "quente"
                    while n != folha[0]:
                        self.assertIn(n - 1, q, f"{t}: página de navegação {n} fora de quente-{grupo}")
                        n = next(f for f, chave in arq.filhos(n)[1] if chave is None or chave >= ident)
            self.assertLess(len(q), len(self.dados) / 4096 / 5)

    def fichas(self, grupo):
        b, em_ordem = indices_site.gerar_fichas(self.con, grupo)
        cab = struct.unpack("<I", b[:4])[0]
        f = json.loads(b[4:4 + cab])
        for nome, tam, n, pos in f["colunas"]:
            v = array({1: "B", 2: "H", 4: "I"}[tam])
            v.frombytes(b[4 + cab + pos:4 + cab + pos + tam * n])
            f[nome] = list(v)
        return f, em_ordem

    def test_fichas_iguais_ao_sql(self):
        f, em_ordem = self.fichas("paginas")
        self.assertTrue(em_ordem)
        achado = [(i, f["edicoes"][e][0], p, f["dic"]["p_orgaos"][o], f["dic"]["p_areas"][a])
                  for i, e, p, o, a in zip(f["p_id"], f["p_ed"], f["p_pag"], f["p_orgaos"], f["p_areas"])]
        self.assertEqual(achado, self.con.execute("SELECT id, edicao_id, pagina, orgaos, areas FROM meta ORDER BY id").fetchall())
        f, em_ordem = self.fichas("atos")
        self.assertTrue(em_ordem)
        achado = [(i, f["edicoes"][e][0], m, f["dic"]["a_tipo"][t], f["dic"]["a_rotina"][r], f["dic"]["a_areas"][a])
                  for i, e, m, t, r, a in zip(f["a_id"], f["a_ed"], f["a_meta"], f["a_tipo"], f["a_rotina"], f["a_areas"])]
        self.assertEqual(achado, self.con.execute("SELECT a.id, a.edicao_id, a.meta_id, a.tipo, a.rotina, m.areas FROM atos a "
                                                  "JOIN meta m ON m.id = a.meta_id ORDER BY a.id").fetchall())

    def test_edicao_relida_fica_no_lugar_por_data(self):
        copia = self.pasta / "relida.sqlite"
        shutil.copy(self.banco, copia)
        con = sqlite3.connect(copia)
        con.execute("DELETE FROM atos WHERE edicao_id = 5")
        atos._inserir_edicao(con, 5, "2099-01-05", [ato(5000 + i) for i in range(60)])
        por_id = con.execute("SELECT data FROM atos ORDER BY id").fetchall()
        self.assertEqual(por_id, sorted(por_id))
        a, b = con.execute("SELECT MIN(id), MAX(id) FROM atos WHERE data = '2099-01-05'").fetchone()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM atos WHERE id BETWEEN ? AND ?", (a, b)).fetchone()[0], 60)
        con.close()

    @unittest.skipUnless(shutil.which("node"), "sem Node nesta máquina")
    def test_motor_sem_erro_de_sintaxe(self):
        r = subprocess.run(["node", "--check", str(RAIZ / "site" / "motor.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
