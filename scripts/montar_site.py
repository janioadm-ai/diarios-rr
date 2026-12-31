"""Monta a pasta 'publicar/' com o site de busca + bancos divididos em pedaços.

O navegador lê só os trechos do banco que a busca precisa (alguns KB por consulta),
por isso o site funciona mesmo com vários GB de diários.

Uso: python scripts/montar_site.py --bancos bancos/ --saida publicar/
(--bancos: pasta com doe-AAAA.sqlite; procura também em subpastas)
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from atos import EMENTARIO, ROTINAS, TAXONOMIA, recriar_atos  # noqa: E402
import ementario  # noqa: E402
import numeracao as numeracao_mod  # noqa: E402
import externas  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
PEDACO = 2 * 1024 * 1024  # 2 MB por arquivo: se o servidor ignorar o Range, o custo é pequeno


def ultima_edicao_oficial(agora):
    """Data da edição mais recente listada no site da Imprensa Oficial (mês atual e anterior), "AAAA-MM-DD".
    Serve para o aviso "há edição publicada que ainda não entrou no acervo". Qualquer falha devolve None:
    a publicação do site nunca depende disso."""
    try:
        import re as _re
        import requests
        from processar_ano import CABECALHOS, listar_pdfs_do_mes
        sessao = requests.Session()
        sessao.headers.update(CABECALHOS)
        ano, mes = agora.year, agora.month
        datas = []
        for a, m in ((ano, mes), (ano - (mes == 1), 12 if mes == 1 else mes - 1)):
            for url in listar_pdfs_do_mes(sessao, a, m):
                d = _re.search(r"(\d{4})(\d{2})(\d{2})", url.rsplit("/", 1)[-1])
                if d:
                    datas.append(f"{d.group(1)}-{d.group(2)}-{d.group(3)}")
            if datas:
                break
        return max(datas) if datas else None
    except Exception as e:  # noqa: BLE001
        print(f"Aviso: não consegui ler a lista do site oficial ({e.__class__.__name__}); sigo sem ela.")
        return None


def corrigir_worker(caminho: Path):
    """Alguns servidores (ex.: GitHub Pages) às vezes ignoram o pedido de trecho (Range)
    e devolvem o arquivo inteiro com status 200. A biblioteca original usaria o arquivo
    inteiro como se fosse o trecho e acusaria 'database disk image is malformed'.
    Aqui, se vier 200 com mais bytes que o pedido, recortamos só o trecho certo."""
    js = caminho.read_text(encoding="utf-8")
    antigo = 'if(void 0!==i.response)return i.response;'
    novo = ('if(void 0!==i.response){if(i.status===200&&this.length!==this.chunkSize'
            '&&i.response.byteLength>n-r+1)return i.response.slice(r,n+1);return i.response}')
    if antigo not in js:
        raise SystemExit("Biblioteca sql.js-httpvfs mudou: revise corrigir_worker().")
    js = js.replace(antigo, novo, 1)
    # A leitura antecipada (read-ahead) pode atravessar a divisa entre dois pedaços do banco;
    # o servidor devolve só até o fim do pedaço e a página pedida fica faltando ("doXHR failed").
    # Plano B: se a página não veio, busca exatamente aquela página.
    antigo2 = 'if(void 0===this.chunks[e])throw new Error("doXHR failed (bug)!");'
    novo2 = ('if(void 0===this.chunks[e]){const s2=this.doXHR(e*this.chunkSize,'
             'Math.min((e+1)*this.chunkSize-1,this.length-1));this.chunks[e]=new Uint8Array(s2,0,s2.byteLength)}'
             + antigo2)
    if antigo2 not in js:
        raise SystemExit("Biblioteca sql.js-httpvfs mudou: revise corrigir_worker().")
    caminho.write_text(js.replace(antigo2, novo2, 1), encoding="utf-8")


def publicar_banco(caminho, saida, nome):
    """Divide um banco SQLite em pedaços de 2 MB + config.json (o navegador lê só o que precisa)."""
    dados = Path(caminho).read_bytes()
    versao = hashlib.sha256(dados).hexdigest()[:10]
    destino = saida / "db" / nome / versao
    destino.mkdir(parents=True)
    n = 0
    for i in range(0, len(dados), PEDACO):
        (destino / f"p.{n:03d}").write_bytes(dados[i:i + PEDACO])
        n += 1
    cfg = {"serverMode": "chunked", "requestChunkSize": 4096,
           "databaseLengthBytes": len(dados), "serverChunkSize": PEDACO,
           "urlPrefix": f"{versao}/p.", "suffixLength": 3}  # relativo ao config.json
    (saida / "db" / nome / "config.json").write_text(json.dumps(cfg))
    return len(dados), n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bancos", default="bancos")
    ap.add_argument("--saida", default="publicar")
    ap.add_argument("--lib", default="node_modules/sql.js-httpvfs/dist")
    ap.add_argument("--atos-prontos", action="store_true",
                    help="os bancos já vêm com a tabela de atos (preparar_bancos.py)")
    ap.add_argument("--limite-mb", type=float, default=0,
                    help="tamanho máximo dos bancos no site (0 = sem limite). GitHub Pages: ~1 GB")
    a = ap.parse_args()

    saida = Path(a.saida)
    if saida.exists():
        shutil.rmtree(saida)
    shutil.copytree(RAIZ / "site", saida)
    (saida / "lib").mkdir(exist_ok=True)
    for f in ("index.js", "sqlite.worker.js", "sql-wasm.wasm"):
        shutil.copy(Path(a.lib) / f, saida / "lib" / f)
    corrigir_worker(saida / "lib" / "sqlite.worker.js")
    shutil.copy(RAIZ / "config" / "classificacao.json", saida / "classificacao.json")
    (saida / "tipos.json").write_text(json.dumps({"grupos": TAXONOMIA, "rotinas": ROTINAS}, ensure_ascii=False))
    dl = Path(a.bancos) / "downloads.json"
    (saida / "downloads.json").write_text(dl.read_text() if dl.exists() else "[]")

    anos = []
    usado_mb = 0.0
    fora = []
    # conferência da numeração (decretos -E/-P, leis, LCs), com o acervo inteiro de uma vez: um decreto de dezembro
    # publicado em janeiro conta no ano certo, e um erro de digitação no diário não cria lacunas falsas
    bancos = sorted(Path(a.bancos).rglob("doe-*.sqlite"), key=lambda b: b.stem, reverse=True)
    linhas_num, datas_ed = [], []
    for b in bancos:
        with sqlite3.connect(b) as c0:
            if c0.execute("SELECT 1 FROM sqlite_master WHERE name='atos'").fetchone():
                ls, ds = numeracao_mod.coletar(c0)
                linhas_num += ls
                datas_ed += ds
    fora_doe = externas.ler()  # leis publicadas fora do DOE (ex.: Diário da ALE), de config/publicacoes_externas.csv
    numeracao = numeracao_mod.calcular(linhas_num, datas_ed, externas=fora_doe)
    alvos = [x for x in numeracao["lacunas"] if x["situacao"] == "nao_localizado" and x["serie"] != "P"]
    normas = []  # ementário (todas as normas, de todos os anos, mesmo os que ficarem fora por limite)
    # do ano mais recente para o mais antigo: se houver limite, ficam os mais recentes
    for banco in bancos:
        ano = banco.stem.split("-")[1]
        con = sqlite3.connect(banco)
        ed, pg, d1, d2, ocr = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(paginas),0), MIN(data), MAX(data), "
            "COALESCE(SUM(ocr),0) FROM edicoes").fetchone()
        # número da edição mais recente (o site mostra "Atualizado até o DOE nº ...")
        ult = con.execute("SELECT edicao FROM edicoes WHERE data = (SELECT MAX(data) FROM edicoes) "
                          "ORDER BY id DESC LIMIT 1").fetchone()
        ultima_edicao = (ult[0] or "").strip() if ult else ""
        # faixa de números das edições do ano: com o filtro "Nº do diário", o site consulta só o ano certo
        # (só a sequência principal: um número digitado errado numa edição, como "5702" em 2016, fica de fora)
        nums = sorted({r[0] for r in con.execute("SELECT CAST(edicao AS INTEGER) FROM edicoes "
                                                  "WHERE TRIM(edicao) GLOB '[0-9]*'") if r[0]})
        fx, bloco = None, nums[:1]
        for x, y in zip(nums, nums[1:]):
            bloco = bloco + [y] if y - x <= 30 else [y]
            if len(bloco) >= 20 and (not fx or len(bloco) > fx[2]):
                fx = (bloco[0], bloco[-1], len(bloco))
        fx = fx[:2] if fx else None
        # Se a numeração interna das páginas segue a ordem das datas, o site ordena por ela (bem mais rápido)
        inversoes = con.execute("SELECT COUNT(*) FROM meta a JOIN meta b ON b.id = a.id + 1 "
                                "WHERE b.data < a.data").fetchone()[0]
        con.close()
        if not ed:
            continue
        # separa os atos (decretos, portarias...) numa cópia do banco, só para o site
        tmp = Path(tempfile.mkdtemp()) / banco.name
        if a.atos_prontos:
            shutil.move(banco, tmp)
            with sqlite3.connect(tmp) as c2:
                n_atos = c2.execute("SELECT COUNT(*) FROM atos").fetchone()[0]
        else:
            shutil.copy(banco, tmp)
            n_atos = recriar_atos(tmp)
        banco = tmp
        normas += ementario.coletar(banco)
        with sqlite3.connect(banco) as c3:
            # citações dos números não localizados (ex.: "alterado pelo Decreto nº 24.705-E"): prova de que o ato
            # existe e pista de data e assunto. Procura no ano do ato e nos dois seguintes.
            numeracao_mod.citacoes(c3, [x for x in alvos if x["ano"] <= int(ano) <= x["ano"] + 2], max_por_ato=2)
            if c3.execute("SELECT 1 FROM sqlite_master WHERE name='lacunas'").fetchone():
                rec = {(r[0], r[1], r[2]) for r in c3.execute(
                    "SELECT familia, sufixo, numero FROM lacunas WHERE situacao='recuperado'")}
                numeracao.setdefault("recuperados", 0)
                numeracao["recuperados"] += len(rec)
        mb = banco.stat().st_size / 1e6
        if a.limite_mb and usado_mb + mb > a.limite_mb:
            fora.append(int(ano))
            tmp.unlink(missing_ok=True)
            print(f"{ano}: fica fora desta publicação (limite de {a.limite_mb:.0f} MB)")
            continue
        usado_mb += mb
        tamanho, n = publicar_banco(banco, saida, ano)
        tmp.unlink(missing_ok=True)  # cópia temporária: libera disco
        anos.append({"ano": int(ano), "edicoes": ed, "paginas": pg, "inicio": d1,
                     "fim": d2, "ultima_edicao": ultima_edicao, "com_ocr": ocr, "ordem_por_id": inversoes == 0, "atos": n_atos, "mb": round(tamanho / 1e6, 1),
                     "edicoes_faixa": list(fx) if fx and fx[0] else None})
        print(f"{ano}: {ed} edições, {pg} páginas, {n_atos} atos, {tamanho/1e6:.0f} MB em {n} pedaço(s)")

    # ementário de normas: um banco só, com todas as normas em ordem cronológica
    # leis que não estão no acervo do DOE, mas constam de fonte oficial externa: entram no ementário com o veículo
    chaves = {({"Lei ordinária": "lei", "Lei complementar": "lc"}.get(nm["tipo"]), nm["numero_base"], nm["ano"])
              for nm in normas}
    normas += externas.como_normas(fora_doe, chaves)
    arq_em = Path(tempfile.mkdtemp()) / "ementario.sqlite"
    n_normas, (n_rel, n_rel_ok) = ementario.gravar(normas, arq_em)
    tam_em, _ = publicar_banco(arq_em, saida, "ementario")
    arq_em.unlink(missing_ok=True)
    (saida / "ementario.json").write_text(json.dumps(
        {"normas": n_normas, "relacoes": n_rel, "tipos": EMENTARIO,
         "anos": sorted({nm["ano"] for nm in normas}, reverse=True)}, ensure_ascii=False))
    print(f"Ementário: {n_normas} normas, {n_rel} relacionamentos ({n_rel_ok or 0} ligados), {tam_em/1e6:.0f} MB")

    # no arquivo público vai só onde a citação está (DOE, data, página), sem o trecho: ele pode ter nomes de pessoas
    for x in numeracao["lacunas"]:
        for ci in x.get("citacoes", []):
            ci.pop("trecho", None)
    (saida / "numeracao.json").write_text(json.dumps(numeracao, ensure_ascii=False))
    from collections import Counter
    cont = Counter((x["serie"], x["situacao"]) for x in numeracao["lacunas"])
    print(f"Numeração: {len(numeracao['faixas'])} faixas; recuperados pela releitura: {numeracao.get('recuperados', 0)}; "
          + "; ".join(f"{s}/{t}: {n}" for (s, t), n in sorted(cont.items())))
    anos.sort(key=lambda x: -x["ano"])
    (saida / "anos.json").write_text(json.dumps(anos, ensure_ascii=False))
    (saida / "fora.json").write_text(json.dumps(sorted(fora)))
    # hora desta publicação, no horário de Roraima (UTC-4, sem horário de verão): "Última atualização" no topo do site
    agora = datetime.now(timezone(timedelta(hours=-4))).replace(microsecond=0)
    (saida / "atualizacao.json").write_text(json.dumps({"em": agora.isoformat(), "oficial": ultima_edicao_oficial(agora)}))
    # cabeçalhos do Cloudflare Pages: configs nunca em cache, pedaços em cache longo
    (saida / "_headers").write_text(
        # segurança: o navegador não "adivinha" tipos de arquivo, não manda o endereço completo a outros sites
        # e só o próprio site e o Portal Márcio Azevedo podem exibi-lo dentro de uma moldura (iframe)
        "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
        "  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()\n"
        "  Content-Security-Policy: frame-ancestors 'self' https://www.marcioazevedo.com.br https://marcioazevedo.com.br"
        " https://*.portal-marcio.pages.dev\n"
        "/anos.json\n  Cache-Control: no-cache\n"
        "/atualizacao.json\n  Cache-Control: no-cache\n"
        "/downloads.json\n  Cache-Control: no-cache\n"
        "/ementario.json\n  Cache-Control: no-cache\n"
        "/db/*/config.json\n  Cache-Control: no-cache\n"
        "/db/*/*/*\n  Cache-Control: public, max-age=31536000, immutable\n")
    (saida / ".nojekyll").write_text("")
    print(f"Site pronto em {saida}/ com {len(anos)} ano(s).")


if __name__ == "__main__":
    main()
