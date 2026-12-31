"""Rastreador de normas: com as consultas ao SAPL suspensas, a rotina usa só a cópia guardada.

Roda só com a biblioteca padrão e sem rede: a abertura de endereços é trocada por uma função que anota os pedidos.
"""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rastreador"))
import coleta  # noqa: E402

DIARIO_ALE = "https://diarios.al.rr.leg.br/api/v1/portal/diarios/294/pdf"
PDF_SAPL = "https://sapl.al.rr.leg.br/media/sapl/public/normajuridica/2025/4889/lei.pdf"


class ConsultasAoSapl(unittest.TestCase):
    def preparar(self, valor, pasta):
        with mock.patch.dict(os.environ, {"CONSULTAR_SAPL": valor}):
            importlib.reload(coleta)
        self.addCleanup(importlib.reload, coleta)
        c, pedidos = coleta.Coleta(pasta), []

        def abrir(req, timeout=None):
            pedidos.append(req.full_url)
            raise OSError("sem rede no teste")

        c.http.open = abrir
        return c, pedidos

    def test_suspensas(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, pedidos = self.preparar("nao", tmp)
            copia = Path(tmp) / "sapl.json"
            copia.write_text("[]", encoding="utf-8")
            self.assertEqual(c.pegar("sapl.json", coleta.CAT, True), copia)  # devolve a cópia, sem consultar
            self.assertIsNone(c.pegar("sapl/4889.pdf", PDF_SAPL))
            self.assertEqual((pedidos, c.n, c.erros), ([], 0, []))  # nem gasta o limite diário
            c.pegar("ale/294.pdf", DIARIO_ALE)
            self.assertEqual(pedidos, [DIARIO_ALE])  # as outras fontes seguem normais

    def test_liberadas(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, pedidos = self.preparar("sim", tmp)
            c.pegar("sapl.json", coleta.CAT, True)
            self.assertEqual(pedidos, [coleta.CAT])


if __name__ == "__main__":
    unittest.main()
