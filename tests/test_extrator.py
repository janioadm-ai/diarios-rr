"""Testes do extrator. Rodar da raiz do projeto:  python -m unittest discover -s tests -v

Dois grupos:
1. Regressão: edições reais de tests/amostras/ precisam produzir o mesmo que tests/esperado/.
2. Casos pontuais: funções pequenas com entradas que já deram problema (fáceis de ler e de ampliar).
"""
import json
import unittest

import regressao
from atos import _data_ato, _numero
import atos
import ementario


class Regressao(unittest.TestCase):
    """Compara a saída atual com a conferida. Em caso de diferença, mostra ato por ato o que mudou."""

    maxDiff = None

    def test_amostras_existem(self):
        self.assertTrue(regressao.amostras(), "nenhuma amostra em tests/amostras/")

    def test_edicoes(self):
        for arq in regressao.amostras():
            with self.subTest(edicao=arq.name):
                esperado_arq = regressao.caminho_esperado(arq)
                self.assertTrue(esperado_arq.exists(),
                                f"falta {esperado_arq.name}: rode python tests/atualizar_esperado.py")
                esperado = json.loads(esperado_arq.read_text(encoding="utf-8"))
                atual = regressao.extrair(regressao.ler_amostra(arq))
                self.assertEqual(len(atual["atos"]), len(esperado["atos"]),
                                 f"{arq.name}: número de atos mudou")
                for i, (a, e) in enumerate(zip(atual["atos"], esperado["atos"])):
                    self.assertEqual(a, e, f"{arq.name}: ato {i + 1} (pág. {e['pagina']}, {e['cabecalho'][:60]})")
                self.assertEqual(atual["relacoes"], esperado["relacoes"], f"{arq.name}: relacionamentos")


class RegrasDeDescarte(unittest.TestCase):
    """Mini-edições sintéticas para regras que as amostras reais não cobrem."""

    PAGINA = """GOVERNADORIA DO ESTADO DE RORAIMA
DECRETO Nº 40.100-E, DE 10 DE MARÇO DE 2026
Dispõe sobre o horário de expediente nas repartições públicas estaduais e dá outras providências.
O GOVERNADOR DO ESTADO DE RORAIMA, no uso das atribuições que lhe confere o art. 62 da Constituição Estadual,
DECRETA:
Art. 1º Fica alterado o horário de expediente, conforme o
DECRETO Nº 26.695-E DE 15 DE ABRIL DE 2019
e a
RESOLUÇÃO Nº 17, DE 20 DE JUNHO DE 2011
Art. 2º Este Decreto entra em vigor na data de sua publicação.
Palácio Senador Hélio Campos, 10 de março de 2026.
"""

    def test_citacoes_antigas_nao_viram_atos(self):
        atos = regressao.extrator().extrair_edicao([(1, 1, self.PAGINA)], "2026-03-11")
        self.assertEqual([a["numero"] for a in atos], ["40.100-E"],
                         "decreto de 2019 e resolução de 2011 citados no texto não podem virar atos da edição")
        a = atos[0]
        self.assertEqual(a["data_ato"], "2026-03-10")
        self.assertEqual(a["orgao"], "|Governadoria / Casa Civil|")
        self.assertTrue(a["ementa"].startswith("Dispõe sobre o horário de expediente"))


class CasosPontuais(unittest.TestCase):
    def test_data_do_ato(self):
        casos = {
            "DECRETO Nº 39.120-E, DE 12 DE JANEIRO DE 2026": "2026-01-12",
            "LEI Nº 2.180 DE 1º DE JULHO DE 2026": "2026-07-01",
            "PORTARIA Nº 15, DE 03/02/2026": "2026-02-03",
            "PORTARIA Nº 15": None,
        }
        for cab, esperado in casos.items():
            with self.subTest(cab=cab):
                self.assertEqual(_data_ato(cab), esperado)

    def test_numero(self):
        self.assertEqual(_numero("DECRETO Nº 39.120-E, DE 12 DE JANEIRO DE 2026")[1], 39120)
        self.assertEqual(_numero("LEI COMPLEMENTAR Nº 345, DE 5 DE MARÇO DE 2026")[1], 345)

    def test_ano_da_referencia(self):
        self.assertEqual(ementario._ano_ref("15 de abril de 2019"), 2019)
        self.assertEqual(ementario._ano_ref("10/02/98"), 1998)
        self.assertEqual(ementario._ano_ref("10/02/08"), 2008)
        self.assertIsNone(ementario._ano_ref(None))

    def test_referencia_na_ementa(self):
        m = ementario.RX_REF.search("Altera a Lei nº 1.234, de 15 de abril de 2019, e dá outras providências.")
        self.assertEqual(ementario._familia_ref(m.group("esp")), "lei")
        self.assertEqual(m.group("num").strip(), "1.234")
        self.assertEqual(ementario._ano_ref(m.group("data")), 2019)
        m = ementario.RX_REF.search("Regulamenta a Lei Complementar nº 100/2005")
        self.assertEqual(ementario._familia_ref(m.group("esp")), "lc")


class AtosSobreMilitares(unittest.TestCase):
    """Reserva, reforma, promoção e convocação de militar determinado são atos de pessoal, mesmo começando com "Dispõe sobre"."""

    def tipo(self, ementa):
        return atos.classificar("DECRETO", "DECRETO Nº 1.000-E DE 2 DE MAIO DE 2020", ementa, ementa + " Art. 1º ... Art. 2º ... Art. 3º ...", True)[0]

    def test_ato_de_pessoal(self):
        for e in ("Dispõe sobre a transferência, a pedido, de Praça integrante da carreira policial militar para a Reserva Remunerada",
                  "Dispõe sobre a convocação de Oficial Superior, da Reserva Remunerada para o Serviço Ativo da Polícia Militar",
                  "Dispõe sobre a Promoção ao posto de 1º Tenente do Quadro Complementar de Oficiais da Polícia Militar",
                  "Convoca e inclui concursado no quadro do serviço ativo do Corpo de Bombeiros Militar de Roraima",
                  "Licencia soldado de 2ª classe do serviço ativo do Corpo de Bombeiros Militar de Roraima"):
            self.assertEqual(self.tipo(e), "Decreto de pessoal", e)

    def test_regra_geral_continua_normativa(self):
        for e in ("Dispõe sobre a redução das condições de interstício e de serviço arregimentado, para as promoções de oficiais e praças do Corpo de Bombeiros Militar de Roraima",
                  "Aprova o Regulamento de Uniformes e Insígnias da Polícia Militar do Estado de Roraima",
                  "Dispõe sobre o pagamento de diárias aos militares estaduais de Roraima e dá outras providências",
                  "Regulamenta a promoção de oficiais e praças da Polícia Militar do Estado de Roraima",
                  "Dispõe sobre a realização do Censo Cadastral dos segurados, aposentados e militares da reserva remunerada"):
            self.assertEqual(self.tipo(e), "Decreto regulamentar / normativo", e)

    def test_lei_achada_no_acervo_conta_como_encontrada(self):
        import externas
        import numeracao
        ext = [{"serie": "lei", "numero": n, "ano": 2001, "data_ato": "2001-07-06", "data_publicacao": "2001-07-10", "edicao": "",
                "pagina": 2, "veiculo": "DOE", "situacao": s, "link": "u", "ficha": "f", "observacao": ""}
               for n, s in ((291, "no_doe"), (292, "publicacao_nao_informada"))]
        linhas = [("lei", n, f"2001-07-{n - 280:02d}", f"2001-07-{n - 280:02d}", "1", 1) for n in range(286, 300) if n not in (291, 292)]
        datas = [f"2001-07-{d:02d}" for d in range(1, 31)]
        r = numeracao.calcular(linhas + externas.no_acervo(ext), datas, externas=ext)
        self.assertEqual([x["numero"] for x in r["lacunas"]], [292])

    def test_lei_nao_localizada_avisa_quando_falta_o_diario(self):
        import externas
        base = {"serie": "lei", "tipo": "Lei ordinária", "ano": 2010, "data_ato": "2010-01-15", "ementa": "Institui", "edicao": "",
                "pagina": None, "link": "", "ficha": "f", "observacao": "", "veiculo": "DOE", "situacao": "publicacao_nao_informada"}
        ext = [{**base, "numero": 1, "data_publicacao": "2010-01-15"}, {**base, "numero": 2, "data_publicacao": "2010-01-18"},
               {**base, "numero": 3, "data_publicacao": ""}, {**base, "numero": 4, "data_publicacao": "2010-01-15", "veiculo": "Diário da ALE"},
               {**base, "numero": 5, "data_publicacao": "2010-01-15", "observacao": "Com errata"}, {**base, "numero": 6, "data_publicacao": ""}]
        ns = {n["numero_base"]: n for n in externas.como_normas(ext, {("lei", 6, 2010)}, ["2010-01-18"])}
        self.assertEqual({k: n["observacao"] for k, n in ns.items()},
                         {1: externas.SEM_DIARIO, 2: "", 3: "", 4: "", 5: f"Com errata. {externas.SEM_DIARIO}"})
        self.assertEqual((ns[1]["url_original"], ns[1]["url_copia"]), ("f", "f"))  # sem o texto integral, sobra a ficha


if __name__ == "__main__":
    unittest.main()


class Gabarito(unittest.TestCase):
    """Atos que o Consulte o DOE PRECISA achar (tests/gabarito.json), conferidos nas amostras reais das edições."""

    def test_gabarito_nas_amostras(self):
        import json as _json
        import regressao as _r
        casos = _json.loads((_r.RAIZ / "tests" / "gabarito.json").read_text(encoding="utf-8"))["casos"]
        achados = {}
        forcar = [tuple(c["forcar"]) for c in casos if "forcar" in c]  # recuperados pela conferência da numeração
        for arq in _r.amostras():
            am = _r.ler_amostra(arq)
            for a in _r.extrator().extrair_edicao([tuple(p) for p in am["paginas"]], am["data"], forcar=forcar):
                achados.setdefault((int(am["data"][:4]), a["numero_norm"]), a)
        conferidos = 0
        for c in casos:
            a = achados.get((c["ano"], c["numero"]))
            if a is None and not any(k[0] == c["ano"] for k in achados):
                continue  # sem amostra daquele ano
            conferidos += 1
            with self.subTest(numero=c["numero"]):
                self.assertIsNotNone(a, f"{c['numero']} não encontrado: {c.get('motivo')}")
                if "tipo" in c:
                    self.assertEqual(a["tipo"], c["tipo"])
                if "rotina" in c:
                    self.assertEqual(a["rotina"], c["rotina"])
        self.assertGreaterEqual(conferidos, 6)

    def test_numero_normalizado(self):
        from atos import numero_norm
        for n, esperado in [("23.267-E", "23267E"), ("39.960-e", "39960E"), ("41610-E", "41610E"),
                            ("274/DETRAN/PRESI", "274"), ("637-P", "637P"), ("2.327", "2327")]:
            self.assertEqual(numero_norm(n), esperado)


class PublicacoesExternas(unittest.TestCase):
    """Leis que a leitura do DOE não trouxe (config/publicacoes_externas.csv): o arquivo abre e a conferência as reconhece."""

    def test_arquivo_e_numeracao(self):
        import externas
        import numeracao
        ext = externas.ler()
        self.assertTrue(any(e["numero"] == 2171 and e["veiculo"] == "Diário da ALE" and e["edicao"] == "4408" for e in ext))
        for e in ext:  # cada link leva aonde a situação diz: à página do diário ou ao SAPL
            lei = f"{e['tipo']} {e['numero']}/{e['ano']}"
            if e["situacao"] == "no_doe":
                self.assertEqual(e["veiculo"], "DOE", lei)
                self.assertRegex(e["link"], rf"^https://www\.imprensaoficial\.rr\.gov\.br/_edicoes/\S+\.pdf#page={e['pagina']}$", lei)
                self.assertGreaterEqual(e["data_publicacao"], e["data_ato"], lei)
            elif e["situacao"] == "fora_do_doe":
                self.assertRegex(e["link"], rf"/pdf#page={e['pagina']}$", lei)
            else:
                self.assertRegex(e["link"] or e["ficha"], r"^https://sapl\.al\.rr\.leg\.br/", lei)
        chaves = [(e["serie"], e["numero"]) for e in ext]
        self.assertEqual(len(chaves), len(set(chaves)), "lei repetida na planilha de publicações externas")
        # sequência sintética de leis de 2025 com a 2.171 faltando no DOE
        linhas = [("lei", n, f"2025-04-{n - 2150:02d}", f"2025-04-{n - 2150:02d}", "1", 1)
                  for n in range(2160, 2180) if n not in (2171, 2164)]
        datas = [f"2025-04-{d:02d}" for d in range(1, 31)]
        r = numeracao.calcular(linhas, datas, externas=ext)
        sit = {x["numero"]: x["situacao"] for x in r["lacunas"]}
        self.assertEqual(sit[2171], "fora_do_doe")
        self.assertEqual(sit[2164], "nao_localizado")  # não consta da planilha
