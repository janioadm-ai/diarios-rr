"""O texto digital tirado do PDF: nenhuma letra pode sumir.

Em 18/12/2026 saiu a versão 2.3 do PyMuPDF, a biblioteca que abre os PDFs, e o robô passou a usá-la sozinho. Ela engole a segunda
letra de "fi" e "fl" em algumas fontes: "Ofcial", "fns", "gratifcação". Todo o texto de 2026 ficou assim até 02/01/2027. Por isso a
versão está travada em requirements.txt; antes de trocar por outra, este teste precisa passar com ela.
"""
import re
import sys
import unittest
from pathlib import Path

import pymupdf

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
from comum import compactar, texto_pagina  # noqa: E402


class TextoDigital(unittest.TestCase):
    def test_fi_e_fl_inteiros(self):
        with pymupdf.open(RAIZ / "tests/amostras/DOE_29-12-2026_p11.pdf") as doc:  # página real, sem as figuras
            texto = texto_pagina(doc[0])
        self.assertIn("Diário Oficial do Estado de Roraima - www.imprensaoficial.rr.gov.br", texto)
        self.assertIn("para os fins que especifica", texto)
        self.assertEqual(re.findall(r"(?i)\w*of[c]ial\w*|\bfns\b|especif[c]a\w*", texto), [])

    def test_selo_do_rodape_nao_se_mistura_com_a_tabela(self):
        with pymupdf.open(RAIZ / "tests/amostras/DOE_29-12-2026_p11.pdf") as doc:
            texto = texto_pagina(doc[0])
        self.assertIn("Fortalecimento da Proteção Social Básica - Estado S 33504100 1.500 0000 ECI NO 837.335,00", texto)
        self.assertNotRegex(texto, "IMPRENSA|1944|O E S T A D O")

    def test_letra_colada_e_separada(self):
        self.assertEqual(compactar("Diário Oﬁcial,  conﬂito e eﬁciência"), "Diário Oficial, conflito e eficiência")


if __name__ == "__main__":
    unittest.main()
