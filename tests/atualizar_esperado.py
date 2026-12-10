"""Regrava tests/esperado/ com a saída atual do extrator.

Use SÓ depois de conferir que a mudança no extrator é a desejada. Depois rode
"git diff tests/esperado" para ver, ato por ato, o que mudou nas edições de amostra.

Uso: python tests/atualizar_esperado.py
"""
import regressao

for arq in regressao.amostras():
    res = regressao.extrair(regressao.ler_amostra(arq))
    regressao.gravar_esperado(arq, res)
    print(f"{arq.name}: {len(res['atos'])} atos, {len(res['relacoes'])} relacionamentos")
