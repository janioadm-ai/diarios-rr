"""Coleta os Diários Oficiais de um ano, lê o texto (inclusive o que foi publicado como imagem dentro
da página: ver scripts/paginas_imagem.py) e grava tudo no banco doe-AAAA.sqlite.

Uso:  python scripts/processar_ano.py 2019 [--pasta trabalho] [--limite-minutos 320] [--enviar]

--enviar  publica PDFs + banco no "release" acervo-AAAA do GitHub (usado nos robôs).
O script pode ser interrompido e rodado de novo: ele pula o que já foi processado.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import pymupdf as fitz  # PyMuPDF
import requests

sys.path.insert(0, str(Path(__file__).parent))
import paginas_imagem  # noqa: E402
import releitura  # noqa: E402
from comum import BASE_URL, Classificador, abrir_banco, achar_edicao, texto_pagina  # noqa: E402

CABECALHOS = {"User-Agent": "Mozilla/5.0 (pesquisa-doe-rr; coleta educada, 1 req/s)"}
PAUSA = float(os.environ.get("DOE_PAUSA", "1.2"))
RX_PDF = re.compile(r"""["'(]?([^"'()<>\s]*_edicoes/[^"'()<>\s]+?\.pdf)""", re.I)
# Formato atual do site (2026): cada edição é um formulário com <input name="doe" value="AAAA/MM/doe-AAAAMMDD.pdf">
RX_DOE_FORM = re.compile(r"""name=["']doe["'][^>]*?value=["']([^"']+?\.pdf)["']|value=["']([^"']+?\.pdf)["'][^>]*?name=["']doe["']""", re.I)
RX_DATA_ARQ = re.compile(r"(\d{4})(\d{2})(\d{2})")
# Só arquivos no padrão das edições (doe-AAAAMMDD.pdf, com sufixo opcional para edições extras).
# Em 2025/01 o site oficial listou "test.pdf", "1.pdf" e um "1.php....pdf" com código malicioso: nada disso é baixado.
RX_NOME_EDICAO = re.compile(r"^doe-\d{8}(?:[-_][a-z0-9]{1,12})?\.pdf$", re.I)
RX_PASTA = re.compile(r"/_edicoes/(\d{4})/(\d{2})/")
# Ações que uma edição do Diário nunca precisa ter: código que roda ao abrir, envio de formulário, abrir programas.
RX_PERIGO = re.compile(r"/S\s*/(?:JavaScript|Launch|SubmitForm|ImportData)\b|/JS\s*[(<]")


DIAS_RECENTES = 10  # dias recentes conferidos pelo endereço padrão, além da lista do mês
MUITAS_IMAGENS = 40           # páginas; acima disto a edição entra já, só com o texto digital, e as imagens ficam para a execução seguinte
ROBO_NOVO_DESDE = "2026-12-31"  # edição a partir deste dia que entrou pelo robô antigo (sem "imagens" no manifesto) é lida de novo


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def baixar(sessao, url, destino=None, tentativas=4):
    for n in range(tentativas):
        try:
            r = sessao.get(url, timeout=120, stream=bool(destino))
            if r.status_code == 404:
                return None
            r.raise_for_status()
            if destino:
                tmp = Path(str(destino) + ".part")
                with open(tmp, "wb") as f:
                    for bloco in r.iter_content(1 << 16):
                        f.write(bloco)
                tmp.rename(destino)
                return destino
            r.encoding = r.encoding or "utf-8"
            return r.text
        except requests.RequestException as e:
            espera = 5 * (n + 1)
            log(f"  falha ({e.__class__.__name__}), nova tentativa em {espera}s")
            time.sleep(espera)
    raise RuntimeError(f"Não consegui baixar {url}")


def listar_pdfs_do_mes(sessao, ano, mes):
    url = f"{BASE_URL}/_visualizar-mes/?ano={ano}&mes={mes:02d}"
    html = baixar(sessao, url)
    if html is None:
        log(f"  página do mês não encontrada (404): {url}")
        html = ""
    time.sleep(PAUSA)
    achados = []
    for m in RX_DOE_FORM.finditer(html):
        caminho = (m.group(1) or m.group(2)).lstrip("/")
        absoluta = f"{BASE_URL}/_edicoes/{caminho}"
        if absoluta not in achados:
            achados.append(absoluta)
    for m in RX_PDF.finditer(html):
        absoluta = urljoin(url, m.group(1).replace("\\/", "/"))
        if absoluta not in achados:
            achados.append(absoluta)
    return achados


def adivinhar_pdfs_do_mes(sessao, ano, mes, desde=None):
    """Plano B, se a página do mês não listar nada: testa doe-AAAAMMDD.pdf dia a dia.
    Com `desde`, testa só a partir dessa data (usado para completar os dias recentes)."""
    achados = []
    dia = max(dt.date(ano, mes, 1), desde) if desde else dt.date(ano, mes, 1)
    while dia.month == mes and dia <= dt.date.today():
        url = f"{BASE_URL}/_edicoes/{ano}/{mes:02d}/doe-{dia:%Y%m%d}.pdf"
        r = sessao.head(url, timeout=60, allow_redirects=True)
        if r.status_code == 200 and "pdf" in r.headers.get("content-type", "").lower():
            achados.append(url)
        time.sleep(PAUSA / 2)
        dia += dt.timedelta(days=1)
    return achados


def nome_valido(url):
    """Só edições hospedadas no próprio portal oficial, na pasta de edições, com nome no padrão."""
    return url.startswith(f"{BASE_URL}/_edicoes/") and bool(RX_NOME_EDICAO.match(url.rsplit("/", 1)[-1]))


def data_do_link(url, ano, mes):
    """Data da edição: o dia vem do nome do arquivo; o ano e o mês, da pasta em que o site o guardou.
    Ex.: 2024/01/doe-20230103.pdf é a edição de 03/01/2024 (nº 4591) com o ano errado no nome."""
    p = RX_PASTA.search(url)
    if p:
        ano, mes = int(p.group(1)), int(p.group(2))
    nome = url.rsplit("/", 1)[-1]
    for m in RX_DATA_ARQ.finditer(nome):
        a, me, d = map(int, m.groups())
        try:
            data = dt.date(a, me, d)
        except ValueError:
            continue
        if (a, me) != (ano, mes):
            try:
                certa = dt.date(ano, mes, d)
            except ValueError:
                return data
            log(f"  {nome}: a data do nome ({data:%d/%m/%Y}) não bate com a pasta {ano}/{mes:02d}; usando {certa:%d/%m/%Y}")
            return certa
        return data
    return dt.date(ano, mes, 1)  # sem dia no nome: usa o 1º dia do mês


def acoes_perigosas(doc):
    """Procura no PDF ações que rodam código ou enviam dados (o que um diário oficial não tem)."""
    achados = set()
    for x in range(1, doc.xref_length()):
        try:
            obj = doc.xref_object(x, compressed=True)
        except Exception:
            continue
        for m in RX_PERIGO.finditer(obj):
            achados.add(re.sub(r"\s+", "", m.group(0)).rstrip("(<"))
    return sorted(achados)


def nome_copia(data: dt.date, usados: set) -> str:
    base = f"DOE_{data:%d-%m-%Y}"
    nome, n = f"{base}.pdf", 2
    while nome in usados:
        nome, n = f"{base}_{n}.pdf", n + 1
    usados.add(nome)
    return nome


def enviar_release(ano, arquivos):
    """Publica arquivos no release acervo-AAAA (precisa do gh e GH_TOKEN)."""
    if not arquivos:
        return
    tag = f"acervo-{ano}"
    if subprocess.run(["gh", "release", "view", tag], capture_output=True).returncode != 0:
        subprocess.run(["gh", "release", "create", tag, "--title", f"Diários {ano}",
                        "--notes", f"Acervo do Diário Oficial de Roraima - {ano}"], check=True)
    for i in range(0, len(arquivos), 20):
        subprocess.run(["gh", "release", "upload", tag, "--clobber",
                        *map(str, arquivos[i:i + 20])], check=True)


def ler_imagens(pdf, textos):
    """Emendas, tabelas e listas que a Imprensa Oficial cola na página como imagem: o cabeçalho é texto, o resto não.
    Devolve (textos, páginas que mudaram, o que anotar no manifesto: quantas mudaram ou "faltam")."""
    try:
        tarefas = paginas_imagem.procurar(pdf)
        if len(tarefas) > MUITAS_IMAGENS:
            log(f"  {len(tarefas)} páginas com imagem: a edição entra já, só com o texto digital; as imagens, na próxima execução")
            return textos, [], "faltam"
        textos, lidas = paginas_imagem.completar(pdf, textos, tarefas)
    except Exception as e:  # a edição entra assim mesmo, só com o texto digital
        log(f"  ATENÇÃO: a leitura das imagens falhou ({type(e).__name__}: {e})")
        return textos, [], "faltam"
    if lidas:
        log(f"  {len(lidas)} página(s) com texto lido de imagem: {paginas_imagem.faixas(lidas)[1:]}")
    return textos, lidas, len(lidas)


def completar_imagens(con, classif, sessao, manifesto, pasta, ate):
    """Edições que entraram sem a leitura das imagens (eram muitas, ou o leitor não instalou naquele dia): lê agora.
    O texto que já está no banco não muda; entra só o que estava na imagem. ate: hora em que não se começa mais nenhuma."""
    mudou = 0
    for url, v in sorted(manifesto.items(), key=lambda kv: str(kv[1].get("data", ""))):
        if v.get("status") != "ok" or v.get("imagens") != "faltam" or v.get("tentativas", 0) >= 5:
            continue
        if time.time() > ate:
            log("  ainda há edição com imagens por ler: fica para a próxima execução")
            break
        ed = con.execute("SELECT id, ocr FROM edicoes WHERE url_original=?", (url,)).fetchone()
        destino = pasta / "pdfs" / f"rever-{v['arquivo']}"
        if not ed or not baixar(sessao, url, destino):
            continue
        ids = dict(con.execute("SELECT pagina, id FROM meta WHERE edicao_id=?", (ed[0],)))
        with fitz.open(destino) as doc:
            digitais = [texto_pagina(p) for p in doc]
        try:
            textos, lidas = paginas_imagem.completar(destino, digitais)
        except Exception as e:
            log(f"  {v['arquivo']}: a leitura das imagens falhou de novo ({type(e).__name__}: {e})")
            v["tentativas"] = v.get("tentativas", 0) + 1
            continue
        finally:
            destino.unlink(missing_ok=True)
        entraram = []
        for n in lidas:
            (atual,) = con.execute("SELECT texto FROM conteudo WHERE id=?", (ids[n],)).fetchone()
            novo = releitura.texto_final("imagem", atual or "", textos[n - 1])
            if novo != atual:
                con.execute("INSERT INTO busca(busca, rowid, texto) VALUES('delete', ?, ?)", (ids[n], atual))
                con.execute("UPDATE conteudo SET texto=? WHERE id=?", (novo, ids[n]))
                con.execute("INSERT INTO busca(rowid, texto) VALUES(?,?)", (ids[n], novo))
                t = classif.classificar(novo)
                con.execute("UPDATE meta SET orgaos=?, areas=?, categorias=?, tipos=? WHERE id=?",
                            (t["orgaos"], t["areas"], t["categorias"], t["tipos"], ids[n]))
                entraram.append(n)
        if entraram:
            con.execute("UPDATE edicoes SET ocr=? WHERE id=?",
                        (paginas_imagem.faixas(set(entraram) | paginas_imagem.paginas_de(ed[1])), ed[0]))
            log(f"  {v['arquivo']}: {len(entraram)} página(s) completada(s) com o texto das imagens")
        v["imagens"] = len(lidas)
        mudou += len(entraram)
    return mudou


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ano", type=int)
    ap.add_argument("--pasta", default="trabalho")
    ap.add_argument("--limite-minutos", type=float, default=320)
    ap.add_argument("--enviar", action="store_true")
    ap.add_argument("--meses", default="1-12", help="ex.: 3-5 ou 11")
    ap.add_argument("--manter-pdfs", action="store_true")
    args = ap.parse_args()

    inicio = time.time()
    ano = args.ano
    pasta = Path(args.pasta) / str(ano)
    (pasta / "pdfs").mkdir(parents=True, exist_ok=True)
    banco = pasta / f"doe-{ano}.sqlite"
    manifesto_arq = pasta / f"manifesto-{ano}.json"
    manifesto = json.loads(manifesto_arq.read_text()) if manifesto_arq.exists() else {}

    repo = os.environ.get("GITHUB_REPOSITORY", "")
    con = abrir_banco(banco)
    classif = Classificador()
    sessao = requests.Session()
    sessao.headers.update(CABECALHOS)

    # 1) Descobrir os PDFs do ano
    m1, m2 = (args.meses.split("-") + [None])[:2]
    meses = range(int(m1), int(m2 or m1) + 1)
    hoje = dt.date.today()
    links = []
    for mes in meses:
        if (ano, mes) > (hoje.year, hoje.month):
            break
        achados = listar_pdfs_do_mes(sessao, ano, mes)
        if not achados:
            achados = adivinhar_pdfs_do_mes(sessao, ano, mes)
        else:
            # A página do mês às vezes demora dias para listar as edições novas.
            # Por isso, nos últimos dias, também testa o endereço padrão de cada dia.
            recente = hoje - dt.timedelta(days=DIAS_RECENTES)
            if (ano, mes) >= (recente.year, recente.month):
                extras = [u for u in adivinhar_pdfs_do_mes(sessao, ano, mes, desde=recente) if u not in achados]
                if extras:
                    log(f"  {len(extras)} edição(ões) ainda fora da lista do mês: " + ", ".join(u.rsplit('/', 1)[-1] for u in extras))
                    achados += extras
        fora = [u for u in achados if not nome_valido(u)]
        if fora:
            achados = [u for u in achados if nome_valido(u)]
            log(f"  {len(fora)} arquivo(s) fora do padrão doe-AAAAMMDD, ignorados sem baixar: "
                + ", ".join(u.rsplit('/', 1)[-1] for u in fora))
            for u in fora:
                if manifesto.get(u, {}).get("status") != "ok":
                    manifesto[u] = {"status": "ignorado", "motivo": "nome fora do padrão doe-AAAAMMDD"}
        log(f"{ano}-{mes:02d}: {len(achados)} PDF(s) listados")
        links += [(data_do_link(u, ano, mes), u) for u in achados]
    links = sorted(set(links))

    lida = lambda d, m: m.get("status") == "ok" and ("imagens" in m or str(d) < ROBO_NOVO_DESDE)
    novos = [(d, u) for d, u in links if not lida(d, manifesto.get(u, {}))]
    log(f"Total no ano: {len(links)} | novos para processar: {len(novos)}")

    usados = {v.get("arquivo") for v in manifesto.values()}
    pendentes_envio = []

    def salvar_e_enviar(final=False):
        con.commit()
        manifesto_arq.write_text(json.dumps(manifesto, ensure_ascii=False, indent=1))
        if args.enviar:
            enviar_release(ano, pendentes_envio + [banco, manifesto_arq])
            if not args.manter_pdfs:
                for p in pendentes_envio:
                    Path(p).unlink(missing_ok=True)
            pendentes_envio.clear()

    # 2) Baixar, ler e indexar cada edição
    interrompido = faltam = False
    for i, (data, url) in enumerate(novos, 1):
        if (time.time() - inicio) / 60 > args.limite_minutos:
            log("Tempo-limite atingido: salvando progresso. Rode de novo para continuar.")
            interrompido = True
            break
        arquivo = manifesto.get(url, {}).get("arquivo") or nome_copia(data, usados)
        destino = pasta / "pdfs" / arquivo
        log(f"[{i}/{len(novos)}] {data:%d/%m/%Y} {url.rsplit('/', 1)[-1]} -> {arquivo}")
        if not baixar(sessao, url, destino):
            if manifesto.get(url, {}).get("status") != "ok":  # a que já está no acervo continua nele, e a próxima execução tenta de novo
                manifesto[url] = {"status": "404", "data": str(data)}
            continue
        time.sleep(PAUSA)

        try:
            doc = fitz.open(destino)
        except Exception as e:  # PDF corrompido
            log(f"  PDF ilegível: {e}")
            manifesto[url] = {"status": "erro", "data": str(data), "arquivo": arquivo}
            continue
        perigo = acoes_perigosas(doc)
        if perigo:
            doc.close()
            destino.unlink(missing_ok=True)
            log(f"  ATENÇÃO: PDF com ações suspeitas ({', '.join(perigo)}): não entra no acervo nem na cópia de segurança.")
            manifesto[url] = {"status": "suspeito", "data": str(data), "acoes": perigo}
            continue
        textos = [texto_pagina(p) for p in doc]  # ordem de leitura (trata diários em duas colunas)
        doc.close()
        textos, lidas, imagens = ler_imagens(destino, textos)
        faltam = faltam or imagens == "faltam"
        usou_ocr = paginas_imagem.faixas(lidas)
        ja = con.execute("SELECT id FROM edicoes WHERE url_original=?", (url,)).fetchone()
        if ja:  # lida pelo robô antigo, ou ficou pela metade numa execução anterior: a leitura nova entra no lugar
            con.execute("DELETE FROM busca WHERE rowid IN (SELECT id FROM meta WHERE edicao_id=?)", (ja[0],))
            con.execute("DELETE FROM conteudo WHERE id IN (SELECT id FROM meta WHERE edicao_id=?)", (ja[0],))
            con.execute("DELETE FROM meta WHERE edicao_id=?", (ja[0],))
            con.execute("DELETE FROM edicoes WHERE id=?", (ja[0],))
        sha = hashlib.sha256(destino.read_bytes()).hexdigest()
        url_copia = (f"https://github.com/{repo}/releases/download/acervo-{ano}/{arquivo}"
                     if repo else "")
        cur = con.execute(
            "INSERT INTO edicoes(data,edicao,arquivo,nome_original,url_original,url_copia,"
            "paginas,ocr,bytes,sha256) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (str(data), achar_edicao(textos[0] if textos else ""), arquivo,
             url.rsplit("/", 1)[-1], url, url_copia, len(textos), usou_ocr,
             destino.stat().st_size, sha))
        ed_id = cur.lastrowid
        for n, texto in enumerate(textos, 1):
            tags = classif.classificar(texto)
            c = con.execute(
                "INSERT INTO meta(edicao_id,pagina,data,orgaos,areas,categorias,tipos)"
                " VALUES(?,?,?,?,?,?,?)",
                (ed_id, n, str(data), tags["orgaos"], tags["areas"],
                 tags["categorias"], tags["tipos"]))
            con.execute("INSERT INTO conteudo(id,texto) VALUES(?,?)", (c.lastrowid, texto))
            con.execute("INSERT INTO busca(rowid,texto) VALUES(?,?)", (c.lastrowid, texto))

        manifesto[url] = {"status": "ok", "data": str(data), "arquivo": arquivo,
                          "paginas": len(textos), "ocr": usou_ocr, "imagens": imagens}
        pendentes_envio.append(destino)
        if len(pendentes_envio) >= 15:
            salvar_e_enviar()

    if not interrompido and not faltam:  # se faltam as de uma edição nova, primeiro ela vai para o site
        completar_imagens(con, classif, sessao, manifesto, pasta, ate=inicio + 2 * 3600)
    con.execute("INSERT INTO busca(busca) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
    # Ano encerrado e totalmente processado: marca como completo (o robô não volta nele)
    if not interrompido and ano < hoje.year and links:
        marca = pasta / f"completo-{ano}.txt"
        marca.write_text(f"{len(links)} edições processadas em {dt.datetime.now():%d/%m/%Y %H:%M}\n")
        pendentes_envio.append(marca)
    salvar_e_enviar(final=True)
    con.close()
    ok = sum(1 for v in manifesto.values() if v.get("status") == "ok")
    log(f"Concluído {ano}: {ok} edições no banco.")


if __name__ == "__main__":
    main()
