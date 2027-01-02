"""Monta a pasta 'publicar/' com o site de busca + bancos divididos em pedaços.

O navegador lê só os trechos do banco que a busca precisa (alguns KB por consulta),
por isso o site funciona mesmo com vários GB de diários. Quem lê é site/motor.js, com a ajuda dos
arquivos auxiliares de scripts/indices_site.py.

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
import indices_site  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
# Tamanho de cada pedaço do banco. Na primeira vez que alguém pede um trecho, o Cloudflare devolve o pedaço INTEIRO
# (medido em 31/12/2026), então pedaço menor = menos dados baixados. Mas o Cloudflare Pages aceita no máximo 20.000
# arquivos por site: com 512 KB, os 4,4 GB do acervo dão uns 8.500 arquivos.
PEDACO = 512 * 1024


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


def montar_motor(lib: Path, saida: Path):
    """Junta site/motor.js com a biblioteca sql.js-httpvfs num arquivo só (lib/motor-<versão>.js).

    A biblioteca continua fazendo o que sabe (rodar o SQLite no navegador). O motor assume a leitura do banco pela
    internet, por três ganchos trocados no texto dela. Se a biblioteca mudar de versão, a montagem para aqui.
    Os nomes levam a versão do conteúdo: o navegador pode guardar o arquivo para sempre."""
    js = (lib / "sqlite.worker.js").read_text(encoding="utf-8")
    trocas = [
        # arquivo virtual criado: o motor recebe a configuração e entrega as páginas que já baixou
        ("this._chunkSize=e.requestChunkSize", "this._chunkSize=e.requestChunkSize,self.MOTOR.nova(this,e)"),
        ("{rangeMapper:a,requestChunkSize:e.requestChunkSize,",
         "{prefixo:e.urlPrefix,pedaco:e.serverChunkSize,digitos:e.suffixLength,bytes:e.databaseLengthBytes,"
         "rangeMapper:a,requestChunkSize:e.requestChunkSize,"),
        # leitura de uma página: passa a ser a do motor
        ("t.LazyUint8Array=r,", "t.LazyUint8Array=r,self.MOTOR.leitor(r),"),
        # em vez de se oferecer direto à página, a biblioteca se entrega ao motor
        ("Comlink.expose(mod)", "self.MOTOR.biblioteca(mod)"),
    ]
    for antigo, novo in trocas:
        if js.count(antigo) != 1:
            raise SystemExit(f"Biblioteca sql.js-httpvfs mudou: revise montar_motor() ({antigo[:40]}...).")
        js = js.replace(antigo, novo)
    js = js.replace("//# sourceMappingURL=sqlite.worker.js.map", "")
    destino = saida / "lib"
    destino.mkdir(exist_ok=True)
    nomes = {}
    for chave, conteudo, ext in (("motor", ((RAIZ / "site" / "motor.js").read_text(encoding="utf-8") + "\n" + js).encode(), "js"),
                                 ("wasm", (lib / "sql-wasm.wasm").read_bytes(), "wasm")):
        nomes[chave] = f"lib/{chave}-{hashlib.sha256(conteudo).hexdigest()[:10]}.{ext}"
        (saida / nomes[chave]).write_bytes(conteudo)
    return nomes


def publicar_banco(caminho, saida, nome):
    """Divide um banco SQLite em pedaços e grava ao lado os arquivos auxiliares da busca (o navegador lê só o que precisa)."""
    dados = Path(caminho).read_bytes()
    versao = hashlib.sha256(dados).hexdigest()[:10]
    destino = saida / "db" / nome / versao
    destino.mkdir(parents=True)
    n = 0
    for i in range(0, len(dados), PEDACO):
        (destino / f"p.{n:04d}").write_bytes(dados[i:i + PEDACO])
        n += 1
    ordem = indices_site.gravar(dados, caminho, destino)
    return len(dados), n, {"base": f"db/{nome}/{versao}/", "bytes": len(dados), "pedaco": PEDACO, "digitos": 4, "ordem": ordem}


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
    shutil.copytree(RAIZ / "site", saida, ignore=shutil.ignore_patterns("motor.js"))
    motor = montar_motor(Path(a.lib), saida)
    shutil.copy(RAIZ / "config" / "classificacao.json", saida / "classificacao.json")
    (saida / "tipos.json").write_text(json.dumps({"grupos": TAXONOMIA, "rotinas": ROTINAS}, ensure_ascii=False))
    dl = Path(a.bancos) / "downloads.json"
    (saida / "downloads.json").write_text(dl.read_text() if dl.exists() else "[]")

    anos = []
    cfg_bancos = {}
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
    fora_doe = externas.ler()  # leis que a leitura do DOE não trouxe (ex.: as do Diário da ALE), de config/publicacoes_externas.csv
    numeracao = numeracao_mod.calcular(linhas_num + externas.no_acervo(fora_doe), datas_ed, externas=fora_doe)
    alvos = [x for x in numeracao["lacunas"] if x["situacao"] == "nao_localizado" and x["serie"] != "P"]
    normas = []  # ementário (todas as normas, de todos os anos, mesmo os que ficarem fora por limite)
    # do ano mais recente para o mais antigo: se houver limite, ficam os mais recentes
    for banco in bancos:
        ano = banco.stem.split("-")[1]
        con = sqlite3.connect(banco)
        ed, pg, d1, d2, ocr = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(paginas),0), MIN(data), MAX(data), "
            "COALESCE(SUM(ocr NOT IN (0, '')),0) FROM edicoes").fetchone()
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
        tamanho, n, cfg_bancos[ano] = publicar_banco(banco, saida, ano)
        tmp.unlink(missing_ok=True)  # cópia temporária: libera disco
        anos.append({"ano": int(ano), "edicoes": ed, "paginas": pg, "inicio": d1,
                     "fim": d2, "ultima_edicao": ultima_edicao, "com_ocr": ocr, "ordem_por_id": inversoes == 0, "atos": n_atos, "mb": round(tamanho / 1e6, 1),
                     "edicoes_faixa": list(fx) if fx and fx[0] else None})
        print(f"{ano}: {ed} edições, {pg} páginas, {n_atos} atos, {tamanho/1e6:.0f} MB em {n} pedaço(s)")

    # ementário de normas: um banco só, com todas as normas em ordem cronológica
    # leis que a leitura do DOE não trouxe, mas constam de fonte oficial externa: entram no ementário com a publicação
    chaves = {({"Lei ordinária": "lei", "Lei complementar": "lc"}.get(nm["tipo"]), nm["numero_base"], nm["ano"])
              for nm in normas if not nm.get("esfera")}
    externas.anotar(normas, fora_doe)
    normas += externas.como_normas(fora_doe, chaves, datas_ed)
    arq_em = Path(tempfile.mkdtemp()) / "ementario.sqlite"
    catalogo = ementario.catalogo_ale()  # leis da Assembleia: completa ementas ilegíveis e mostra os números que faltam
    n_normas, (n_rel, n_rel_ok) = ementario.gravar(normas, arq_em, catalogo)
    tam_em, _, cfg_bancos["ementario"] = publicar_banco(arq_em, saida, "ementario")
    with sqlite3.connect(arq_em) as c4:
        por_ano, faltam = ementario.por_ano(c4), ementario.faltantes(c4, catalogo)
    arq_em.unlink(missing_ok=True)
    (saida / "ementario.json").write_text(json.dumps(
        {"normas": n_normas, "relacoes": n_rel, "tipos": EMENTARIO,
         "anos": sorted({nm["ano"] for nm in normas}, reverse=True),
         "por_ano": por_ano, "faltam": faltam, "nao_usados": ementario.nao_usados(catalogo)},
        ensure_ascii=False))  # aba Download: normas de cada ano em PDF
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
    (saida / "bancos.json").write_text(json.dumps({**motor, "bancos": cfg_bancos}))  # onde está cada banco (motor.js)
    # hora desta publicação, no horário de Roraima (UTC-4, sem horário de verão): "Última atualização" no topo do site
    agora = datetime.now(timezone(timedelta(hours=-4))).replace(microsecond=0)
    (saida / "atualizacao.json").write_text(json.dumps({"em": agora.isoformat(), "oficial": ultima_edicao_oficial(agora)}))
    # cabeçalhos do Cloudflare Pages: listas nunca em cache; bancos e motor (com a versão no nome) em cache longo.
    # Só pode haver um "*" por endereço: "/db/*/*/*" é ignorado, e os pedaços ficavam sem cache nenhum até 31/12/2026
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
        "/bancos.json\n  Cache-Control: no-cache\n"
        "/db/*\n  Cache-Control: public, max-age=31536000, immutable\n"
        "/lib/*\n  Cache-Control: public, max-age=31536000, immutable\n")
    (saida / ".nojekyll").write_text("")
    print(f"Site pronto em {saida}/ com {len(anos)} ano(s).")


if __name__ == "__main__":
    main()
