"""Verificação local do lote, sem requisições externas nem alterações no projeto."""

from aprovar import *
import unittest, tempfile, shutil


class Testes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = ROOT.parent / "resultado-rr" / "mapa.json"
        cls.r = ler(cls.base)["registros"]
        cls.idx = {x["id"]: x for x in cls.r}

    def test_series(self):
        self.assertEqual(len(self.r), len(self.idx))
        self.assertEqual(
            Counter(x["serie"] for x in self.r if x["grupo"] == "Extrato"),
            {"lei": 538, "lc": 64, "E": 658},
        )
        self.assertNotEqual(self.idx["lc-375"]["ato"], self.idx["lei-375"]["ato"])

    def test_publicacao(self):
        a = self.idx["lei-2327"]
        if a["link"]:
            self.assertEqual(
                (a["veiculo"], a["edicao"], a["pagina"]), ("ALE", "4586", 4)
            )
        self.assertNotEqual(a["citacoes"][0]["edicao"], a["edicao"])
        if self.idx["E-22349"]["link"]:
            self.assertEqual(self.idx["E-22349"]["pagina"], 6)
        for r in self.r:
            if r["estado"] == "Texto localizado":
                self.assertTrue(
                    r["edicao"]
                    and r["pagina"]
                    and r["pagina_pdf"]
                    and r["link"]
                    and not r["alertas"]
                )
            self.assertNotIn("CPF", json.dumps(r.get("citacoes", [])))

    def test_aprovacao(self):
        a = self.idx["lei-2327"]
        if (
            a["estado"] != "Texto localizado"
            or a.get("externa_atual")
            or a["portal"] != "nao_localizado"
        ):
            self.skipTest("Lote inicial incompleto")
        prova = "|".join(
            map(
                str,
                [
                    a["link"],
                    a["data_ato"],
                    a["edicao"],
                    a["pagina"],
                    a["ocorrencias"][0]["sha256"],
                ],
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            orig = t / "orig.csv"
            sel = t / "sel.json"
            orig.write_bytes(csv_bytes([], CAMPOS))
            salvar(sel, [{"id": a["id"], "prova": prova}])
            self.assertEqual(preparar(self.base, sel, orig, t / "a.csv"), 1)
            self.assertEqual(preparar(self.base, sel, t / "a.csv", t / "b.csv"), 0)
            self.assertRaises(ValueError, preparar, self.base, sel, orig, orig)
            for k in ["lei-2327", "E-22349", "lei-2328"]:
                salvar(sel, [{"id": k, "prova": "divergente"}])
                self.assertRaises(
                    ValueError, preparar, self.base, sel, orig, t / "x.csv"
                )

    def test_complemento(self):
        a = self.idx["lei-2299"]
        if (
            not a.get("externa_atual")
            or a["estado"] != "Texto localizado"
            or a["portal"] not in ("fora_do_doe", "nao_localizado")
        ):
            self.skipTest("Sem caso de complemento na coleta")
        prova = "|".join(
            map(
                str,
                [
                    a["link"],
                    a["data_ato"],
                    a["edicao"],
                    a["pagina"],
                    a["ocorrencias"][0]["sha256"],
                ],
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            orig = t / "orig.csv"
            sel = t / "sel.json"
            row = dict(
                tipo=a["tipo"],
                numero=a["numero"],
                ano=a["ano"],
                link=a["ficha"],
                assunto="Assunto mantido",
            )
            orig.write_bytes(csv_bytes([row], CAMPOS))
            salvar(sel, [{"id": a["id"], "prova": prova, "acao": "completar"}])
            self.assertEqual(preparar(self.base, sel, orig, t / "a.csv"), 0)
            self.assertEqual(preparar(self.base, sel, t / "a.csv", t / "b.csv"), 0)
            self.assertEqual((t / "a.csv").read_bytes(), (t / "b.csv").read_bytes())
            self.assertIn(a["link"], (t / "a.csv").read_text("utf8"))
            self.assertIn("Assunto mantido", (t / "a.csv").read_text("utf8"))
            row["pagina"] = 999
            orig.write_bytes(csv_bytes([row], CAMPOS))
            self.assertRaises(ValueError, preparar, self.base, sel, orig, t / "nao.csv")

    def test_identidade(self):
        self.assertEqual(chave(dict(tipo=2, numero="2.299")), ("lei", 2299))
        self.assertEqual(chave(dict(tipo=2, numero="15-A")), ("lei", "15-A"))
        self.assertFalse(seguro("https://sapl.al.rr.leg.br.example.org/teste"))
        self.assertFalse(seguro("http://localhost"))


if __name__ == "__main__":
    unittest.main()
