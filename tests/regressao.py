"""Testes de regressão do extrator de atos e do ementário.

Ideia: algumas edições REAIS do Diário Oficial ficam guardadas em tests/amostras/ (texto das páginas).
Para cada uma, tests/esperado/ guarda o que o extrator devolvia quando estava conferido: tipo, número,
data, órgão, ementa, rotina... e os relacionamentos do ementário ("Altera a Lei nº ...").

Ao mudar o extrator (scripts/atos.py, scripts/ementario.py, config/classificacao.json), os testes
mostram exatamente o que mudou nessas edições. Se a mudança for a desejada, atualize o esperado:

    python tests/atualizar_esperado.py

e confira o "git diff tests/esperado" antes do commit: ele é a prova do que melhorou (ou piorou).
"""
import gzip
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AMOSTRAS = RAIZ / "tests" / "amostras"
ESPERADO = RAIZ / "tests" / "esperado"
sys.path.insert(0, str(RAIZ / "scripts"))

from atos import EMENTARIO, Extrator  # noqa: E402
import ementario  # noqa: E402

# campos comparados (o texto integral fica de fora: muda com qualquer ajuste de limpeza e polui o diff)
CAMPOS = ["pagina", "especie", "tipo", "rotina", "numero", "numero_base", "data_ato", "orgao", "cabecalho", "ementa"]

_extrator = None


def extrator():
    global _extrator
    if _extrator is None:
        _extrator = Extrator()
    return _extrator


def amostras():
    return sorted(AMOSTRAS.glob("*.json.gz"))


def ler_amostra(caminho):
    with gzip.open(caminho, "rt", encoding="utf-8") as f:
        return json.load(f)


def extrair(amostra):
    """Roda o extrator atual na amostra e devolve {atos: [...], relacoes: [...]}."""
    paginas = [tuple(p) for p in amostra["paginas"]]
    brutos = extrator().extrair_edicao(paginas, amostra["data"])
    atos = [{k: a[k] for k in CAMPOS} for a in brutos]
    return {"atos": atos, "relacoes": relacoes(amostra, brutos)}


def relacoes(amostra, brutos):
    """Monta o ementário só com as normas desta edição (mesmo caminho de scripts/ementario.py)."""
    linhas = []
    for i, a in enumerate(brutos):
        if a["tipo"] not in EMENTARIO or a["rotina"]:
            continue
        data_pub = amostra["data"]
        data_ref = a["data_ato"] if a["data_ato"] and a["data_ato"] <= data_pub else data_pub
        linhas.append({"ordem": (data_ref, 0, i), "ano": int(data_ref[:4]), "tipo": a["tipo"],
                       "titulo": ementario._titulo(a["tipo"], a["numero"], a["data_ato"], a["cabecalho"]),
                       "numero": a["numero"], "numero_base": a["numero_base"], "data_ato": a["data_ato"],
                       "data_pub": data_pub, "ementa": a["ementa"], "orgao": a["orgao"],
                       "edicao": amostra["edicao"], "pagina": a["pagina"], "url_original": None,
                       "url_copia": None, "texto": a["texto"] or ""})
    if not linhas:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        destino = Path(tmp) / "ementario.sqlite"
        ementario.gravar(linhas, destino)
        con = sqlite3.connect(destino)
        out = [{"norma": o, "verbo": v, "referencia": r, "destino": d}
               for o, v, r, d in con.execute(
                   "SELECT n.titulo, r.verbo, r.referencia, d.titulo FROM relacoes r "
                   "JOIN normas n ON n.id = r.origem LEFT JOIN normas d ON d.id = r.destino "
                   "ORDER BY r.origem, r.rowid")]
        con.close()
    return out


def caminho_esperado(amostra_arq):
    return ESPERADO / amostra_arq.name.replace(".json.gz", ".json")


def gravar_esperado(amostra_arq, resultado):
    ESPERADO.mkdir(exist_ok=True)
    caminho_esperado(amostra_arq).write_text(
        json.dumps(resultado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
