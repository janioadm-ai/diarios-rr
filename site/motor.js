/* Motor da busca do Consulte o DOE. Roda dentro de um Web Worker, separado da tela, para não travar a página.

   O acervo é um banco SQLite por ano, publicado em pedaços. A biblioteca sql.js-httpvfs lê esse banco pela internet,
   mas uma página de 4 KB por vez, cada pedido esperando o anterior (cerca de 0,1 s cada). Uma busca rara, nos 29 anos,
   fazia mais de 500 pedidos em fila: 45 a 57 segundos e 300 MB. Este arquivo muda COMO os dados chegam, não O QUE se
   procura (o SQL de busca e o resultado são os mesmos):

   1. quente-*.gz (por ano): as páginas do banco que toda consulta usa. Um pedido só, em vez de dezenas.
   2. fichas-*.gz (por ano): data, edição, página, órgão, área, categoria e tipo de cada página e de cada ato. Os filtros
      são resolvidos na memória, sem ler tabelas inteiras.
   3. "Aquecer": antes de cada consulta, calcula quais páginas do banco ela vai ler e pede todas ao mesmo tempo.
   4. Se algo escapar, a leitura antiga (um pedido por vez) continua funcionando como plano B.

   Os arquivos dos itens 1 e 2 são gerados por scripts/indices_site.py. Na montagem, scripts/montar_site.py junta este
   arquivo com a biblioteca (que chama os três ganchos: MOTOR.nova, MOTOR.leitor e MOTOR.biblioteca). */
"use strict";
self.MOTOR = (() => {
  const PAG = 4096;                 // página do SQLite, em bytes
  const BLOCO = 16;                 // leitura avulsa: 16 páginas (64 KB) por pedido
  const JUNTAR = 12;                // páginas pedidas com até 48 KB de distância vão no mesmo pedido
  const PARALELO = 24;              // pedidos ao mesmo tempo, por motor
  const TERMO_CURTO = 32;           // lista de uma palavra com até 128 KB: baixa inteira
  const TETO_TERMOS = 640;          // até 2,5 MB de listas por ano numa consulta; acima disso, lê conforme a necessidade
  const TETO_MEMORIA = 150e6;       // acima disso, uma nova pesquisa começa limpando o que não é "quente"

  let lib = null;                   // biblioteca sql.js-httpvfs (gancho MOTOR.biblioteca)
  let CFG = {}, WASM = "";          // configuração dos bancos, vinda da página
  let vez = 0;                      // número da pesquisa atual: tarefas de pesquisas antigas param sozinhas
  const bancos = new Map();         // ano -> banco aberto
  const leitores = new Map();       // endereço do banco -> leitor (preenchido enquanto a biblioteca abre o banco)
  const uso = {pedidos: 0, bytes: 0, espera: 0, avulsos: 0};

  const u16 = (d, o) => (d[o] << 8) | d[o + 1];
  const u32 = (d, o) => ((d[o] << 24) | (d[o + 1] << 16) | (d[o + 2] << 8) | d[o + 3]) >>> 0;
  function varint(d, o){            // número de tamanho variável do SQLite: [valor, posição seguinte]
    let v = 0;
    for(let i = 0; i < 8; i++){ const c = d[o + i]; v = v * 128 + (c & 127); if(c < 128) return [v, o + i + 1]; }
    return [v * 256 + d[o + 8], o + 9];
  }
  class Cancelada extends Error { constructor(){ super("cancelada"); this.cancelada = true; } }
  class Desatualizado extends Error { constructor(){ super("acervo atualizado"); this.desatualizado = true; } }
  const vivo = v => { if(v && v !== vez) throw new Cancelada(); };

  async function emParalelo(itens, limite, fazer){
    let i = 0;
    const um = async () => { while(i < itens.length) await fazer(itens[i++]); };
    await Promise.all(Array.from({length: Math.min(limite, itens.length)}, um));
  }

  // ---------------------------------------------------------------- leitura do banco pela internet
  class Leitor {
    constructor(arquivo, cfg){      // arquivo: objeto da biblioteca que guarda as páginas já lidas (arquivo.chunks)
      this.a = arquivo; this.pags = arquivo.chunks; this.prefixo = cfg.prefixo; this.digitos = cfg.digitos;
      this.total = cfg.bytes; this.nPags = Math.ceil(cfg.bytes / PAG); this.porPedaco = cfg.pedaco / PAG;
      this.cabecas = []; this.quentes = []; this.guardado = 0; this.inteiros = new Map();
    }
    url(n){ return this.prefixo + String(n).padStart(this.digitos, "0"); }
    tamanhoPedaco(n){ return Math.min(this.porPedaco * PAG, this.total - n * this.porPedaco * PAG); }
    guardar(primeira, buf){
      for(let o = 0, p = primeira; o < buf.byteLength; o += PAG, p++)
        if(this.pags[p] === undefined) this.pags[p] = new Uint8Array(buf, o, Math.min(PAG, buf.byteLength - o));
      this.guardado += buf.byteLength;
    }
    // Resposta do servidor: 206 = só a faixa pedida; 200 = o pedaço inteiro (o Cloudflare faz isso na 1ª vez que alguém
    // pede aquele pedaço) e então aproveitamos tudo. Tamanho diferente do esperado = o site foi publicado de novo.
    receber(n, de, status, buf, faixa){
      const inicio = n * this.porPedaco, total = +(faixa || "").split("/")[1] || 0;  // faixa: "bytes 0-4095/524288"
      if(status === 206 && total && total !== this.tamanhoPedaco(n)) throw new Desatualizado();
      if(status === 206) this.guardar(de, buf);
      else if(status === 200 && buf.byteLength === this.tamanhoPedaco(n)) this.guardar(inicio, buf);
      else if(status === 200 || status === 404) throw new Desatualizado();
      else throw new Error("o servidor respondeu " + status);
      uso.pedidos++; uso.bytes += buf.byteLength;
      return status === 200;
    }
    // Plano B, usado pela biblioteca quando falta uma página: pede na hora e espera. Se a leitura está seguindo em
    // sequência (para frente ou para trás), cada pedido vem com o dobro do anterior.
    agora(p){
      const b = (p / BLOCO) | 0, n = (p / this.porPedaco) | 0;
      let c = this.cabecas.find(x => (b > x.fim && b <= x.fim + 2) || (b < x.ini && b >= x.ini - 2)), ini = b, fim = b;
      if(c){ c.n = Math.min(c.n * 2, 64); if(b > c.fim) fim = b + c.n - 1; else ini = b - c.n + 1; }
      else { c = {n: 1}; this.cabecas.unshift(c); if(this.cabecas.length > 12) this.cabecas.pop(); }
      let de = Math.max(ini * BLOCO, n * this.porPedaco), ate = Math.min((fim + 1) * BLOCO, (n + 1) * this.porPedaco, this.nPags) - 1;
      while(de < p && this.pags[de] !== undefined) de++;
      while(ate > p && this.pags[ate] !== undefined) ate--;
      c.ini = (de / BLOCO) | 0; c.fim = (ate / BLOCO) | 0;
      const base = n * this.porPedaco * PAG, x = new XMLHttpRequest(), t = performance.now();
      x.open("GET", this.url(n), false);
      x.setRequestHeader("Range", `bytes=${de * PAG - base}-${Math.min((ate + 1) * PAG, this.total) - 1 - base}`);
      x.responseType = "arraybuffer";
      x.send(null);
      this.receber(n, de, x.status, x.response, x.getResponseHeader("Content-Range"));
      uso.avulsos++; uso.espera += performance.now() - t;
    }
    pagina(p){                      // p: 0 = primeira
      let d = this.pags[p];
      if(d === undefined){ this.agora(p); d = this.pags[p]; }
      if(d === undefined) throw new Error("leitura incompleta do banco (página " + p + ")");
      return d;
    }
    async inteiro(n){               // o pedaço inteiro, uma vez só mesmo que várias consultas o peçam juntas
      if(!this.inteiros.has(n)) this.inteiros.set(n, (async () => {
        const r = await fetch(this.url(n));
        this.receber(n, n * this.porPedaco, r.status, await r.arrayBuffer());
      })().finally(() => this.inteiros.delete(n)));
      return this.inteiros.get(n);
    }
    async faixa(n, de, ate){
      const base = n * this.porPedaco * PAG;
      const r = await fetch(this.url(n), {headers: {Range: `bytes=${de * PAG - base}-${Math.min((ate + 1) * PAG, this.total) - 1 - base}`}});
      this.receber(n, de, r.status, await r.arrayBuffer(), r.headers.get("Content-Range"));
    }
    // Pede de uma vez todas as páginas da lista que ainda não estão na memória
    async aquecer(lista){
      const falta = [...new Set(lista)].filter(p => p >= 0 && p < this.nPags && this.pags[p] === undefined).sort((a, b) => a - b);
      if(!falta.length) return;
      const pedacos = new Map();
      for(const p of falta){
        const n = (p / this.porPedaco) | 0;
        if(!pedacos.has(n)) pedacos.set(n, []);
        const fs = pedacos.get(n), u = fs[fs.length - 1];
        if(u && p - u[1] <= JUNTAR) u[1] = p; else fs.push([p, p]);
      }
      const tarefas = [];
      for(const [n, fs] of pedacos){
        const soma = fs.reduce((s, [a, z]) => s + z - a + 1, 0);
        if(fs.length > 3 || soma > this.porPedaco / 3) tarefas.push(() => this.inteiro(n));
        else for(const [a, z] of fs) tarefas.push(() => this.faixa(n, a, z));
      }
      // uma falha aqui não derruba a busca: a página que faltar é lida pelo plano B
      await emParalelo(tarefas, PARALELO, t => t().catch(e => { if(e.desatualizado) throw e; }));
    }
    limpar(){                       // devolve a memória, menos as páginas quentes
      const q = new Set(this.quentes);
      for(const p of Object.keys(this.pags)) if(!q.has(+p)) delete this.pags[p];
      this.cabecas = []; this.guardado = q.size * PAG;
    }
    // ---- navegação nas árvores do SQLite (https://www.sqlite.org/fileformat2.html), só com páginas já na memória
    folha(raiz, id){                // página (1 = primeira) que guarda o registro "id" da tabela
      let n = raiz;
      for(let i = 0; i < 12; i++){
        const d = this.pags[n - 1];
        if(d === undefined) return n;           // os níveis internos são "quentes": o que não está na memória é folha
        const h = n === 1 ? 100 : 0;
        if(d[h] !== 5) return n;
        let lo = 0, hi = u16(d, h + 3);
        while(lo < hi){ const m = (lo + hi) >> 1; if(varint(d, u16(d, h + 12 + 2 * m) + 4)[0] >= id) hi = m; else lo = m + 1; }
        n = lo < u16(d, h + 3) ? u32(d, u16(d, h + 12 + 2 * lo)) : u32(d, h + 8);
      }
      return n;
    }
    folhas(raiz){                   // todas as folhas de uma tabela ou índice pequeno (0 = primeira página)
      const out = [], pilha = [raiz];
      while(pilha.length){
        const n = pilha.pop(), d = this.pags[n - 1], h = n === 1 ? 100 : 0;
        if(d === undefined || (d[h] !== 5 && d[h] !== 2)){ out.push(n - 1); continue; }
        for(let i = 0; i < u16(d, h + 3); i++) pilha.push(u32(d, u16(d, h + 12 + 2 * i)));
        pilha.push(u32(d, h + 8));
      }
      return out;
    }
    transbordo(folha, id){          // páginas extras de um registro grande (o texto de uma página do diário tem ~17 KB)
      const d = this.pags[folha - 1];
      if(d === undefined || d[0] !== 13) return [];
      let lo = 0, hi = u16(d, 3);
      const nc = hi;
      while(lo < hi){ const m = (lo + hi) >> 1; const o = u16(d, 8 + 2 * m); if(varint(d, varint(d, o)[1])[0] >= id) hi = m; else lo = m + 1; }
      if(lo >= nc) return [];
      const [tam, o1] = varint(d, u16(d, 8 + 2 * lo)), [quem, o2] = varint(d, o1);
      if(quem !== id || tam <= PAG - 35) return [];
      const min = (((PAG - 12) * 32 / 255) | 0) - 23, k = min + (tam - min) % (PAG - 4), local = k <= PAG - 35 ? k : min;
      const prim = u32(d, o2 + local), qtd = Math.ceil((tam - local) / (PAG - 4));
      return Array.from({length: qtd}, (_, i) => prim - 1 + i);
    }
  }

  // ---------------------------------------------------------------- arquivos auxiliares
  const abreGz = typeof DecompressionStream === "function";
  async function baixar(url){
    const r = await fetch(url + (abreGz ? ".gz" : ".bin"));
    if(!r.ok) throw r.status === 404 ? new Desatualizado() : new Error("o servidor respondeu " + r.status);
    if((r.headers.get("content-type") || "").includes("text/html")) throw new Desatualizado();
    uso.pedidos++;
    const bruto = await r.arrayBuffer();
    uso.bytes += bruto.byteLength;
    return abreGz ? new Response(new Blob([bruto]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer() : bruto;
  }
  function lerFichas(buf){
    const cab = new DataView(buf).getUint32(0, true), f = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, cab)));
    const tipos = {1: Uint8Array, 2: Uint16Array, 4: Uint32Array};
    for(const [nome, tam, n, pos] of f.colunas) f[nome] = new tipos[tam](buf, 4 + cab + pos, n);
    f.edicoes = f.edicoes.map(([id, data, edicao, paginas, url_original, url_copia, ocr]) => ({id, data, edicao, paginas, url_original, url_copia, ocr}));
    return f;
  }

  // ---------------------------------------------------------------- abertura dos bancos
  // Consulta que devolve objetos {coluna: valor}. Não use o "query" da biblioteca: com vários bancos abertos no mesmo
  // motor, ele consulta sempre o último que foi aberto, e não o banco pedido.
  function consulta(db, sql, par){
    const st = db.prepare(sql), out = [];
    try{
      if(par) st.bind(par);
      const cols = st.getColumnNames();
      while(st.step()){ const v = st.get(); out.push(Object.fromEntries(cols.map((c, i) => [c, v[i]]))); }
    } finally { st.free(); }
    return out;
  }
  let filaAbrir = Promise.resolve(), abertos = 0;  // a biblioteca abre um banco por vez
  function banco(nome){
    let b = bancos.get(nome);
    if(!b){
      const c = CFG[nome];
      if(!c) throw new Error("ano sem banco: " + nome);
      b = {nome, c, quente: {}, fichas: {}, pre: [], leitor: null, abrindo: null, db: null};
      bancos.set(nome, b);
    }
    return b;
  }
  function quente(b, grupo){        // grupo: "paginas" ou "atos"
    return b.quente[grupo] ||= baixar(`${b.c.base}quente-${grupo}`).then(buf => {
      const v = new DataView(buf), n = v.getUint32(0, true), ini = 4 + 4 * n;
      for(let i = 0; i < n; i++){
        const p = v.getUint32(4 + 4 * i, true), d = new Uint8Array(buf, ini + i * PAG, PAG);
        if(b.leitor){ b.leitor.pags[p] = d; b.leitor.quentes.push(p); } else b.pre.push([p, d]);
      }
    }).catch(e => { delete b.quente[grupo]; if(e.desatualizado) throw e; console.warn("sem páginas quentes de", b.nome, e); });
  }
  async function abrir(nome, grupo, v){
    const b = banco(nome);
    await quente(b, grupo);
    vivo(v);
    b.abrindo ||= (filaAbrir = filaAbrir.catch(() => {}).then(async () => {
      const prefixo = b.c.base + "p.";
      leitores.set(prefixo, b);
      lib.inited = false;
      b.db = await lib.SplitFileHttpDatabase(WASM, [{from: "inline", virtualFilename: `${nome}-${++abertos}`, config: {serverMode: "chunked",
        requestChunkSize: PAG, databaseLengthBytes: b.c.bytes, serverChunkSize: b.c.pedaco, urlPrefix: prefixo, suffixLength: b.c.digitos}}]);
      b.db.query = (sql, par) => consulta(b.db, sql, par);
      b.raiz = Object.fromEntries(b.db.exec("SELECT name, rootpage FROM sqlite_master WHERE rootpage > 0")[0].values);
      b.seg = {};
    })).catch(e => { b.abrindo = null; throw e; });
    await b.abrindo;
    vivo(v);
    return b;
  }
  const fichas = (b, grupo) => b.fichas[grupo] ||= baixar(`${b.c.base}fichas-${grupo}`).then(lerFichas).catch(e => { delete b.fichas[grupo]; throw e; });

  // ---------------------------------------------------------------- índice de palavras (FTS5)
  const semAcento = t => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  function termos(expr){            // palavras de uma expressão de busca; "termo*" mantém o asterisco
    const out = new Set();
    for(const m of expr.matchAll(/"((?:[^"]|"")*)"(\s*\*)?/g)){
      const ps = semAcento(m[1]).match(/[\p{L}\p{N}]+/gu) || [];
      ps.forEach((w, i) => out.add(w + (m[2] && i === ps.length - 1 ? "*" : "")));
    }
    return [...out];
  }
  const bytes = t => new TextEncoder().encode(t);
  function valor(db, sql, par){
    const st = db.prepare(sql);
    try{ st.bind(par); return st.step() ? st.get()[0] : null; } finally { st.free(); }
  }
  // Separa a expressão em palavras obrigatórias e as demais (alternativas entre parênteses e as excluídas com "-").
  // Se a expressão aceita qualquer das palavras (OR), nenhuma é obrigatória.
  function separar(expr){
    const pos = expr.split(" NOT ")[0], semGrupos = pos.replace(/\((?=[^()]* OR )[^()]*\)/g, " ");
    const obrig = semGrupos.includes(" OR ") ? [] : termos(semGrupos);
    return {obrig, outras: termos(expr).filter(t => !obrig.includes(t))};
  }
  // Atalhos do próprio índice (doclist-index do FTS5) para uma lista longa: em que página cada registro está.
  // Formato: [marca][página][1º registro][para cada página seguinte: diferença até o 1º registro dela, ou 0 se não tem]
  function atalhos(b, tab, seg, pag){
    const d = b.db.exec(`SELECT block FROM ${tab}_data WHERE id = ${seg * 2 ** 37 + 2 ** 36 + pag}`)[0]?.values[0][0];
    if(!d || d[0] & 1) return null;
    const pags = [pag], prim = [-1];
    let [p, o] = varint(d, 1), [id, o2] = varint(d, o);
    pags.push(p); prim.push(id);
    for(o = o2; o < d.length;){
      if(d[o] === 0){ p++; o++; continue; }
      const [dif, seguinte] = varint(d, o);
      p++; id += dif; o = seguinte; pags.push(p); prim.push(id);
    }
    return {pags, prim};
  }
  // Baixa, de uma vez, os trechos do índice que as palavras da expressão vão usar.
  // - Listas curtas: inteiras.
  // - Listas longas, quando há uma palavra obrigatória rara: só as páginas onde estão os registros da rara.
  // - Senão: inteiras, se "tudo" e couber no teto; ou só a ponta por onde a leitura começa.
  async function aquecerTermos(b, tab, expr, {desc, tudo, menor, maior}){
    const idx = `${tab}_idx`, raiz = b.raiz[`${tab}_data`];
    const segs = b.seg[tab] ||= b.db.query(`SELECT segid, MAX(pgno) >> 1 AS ultimo FROM ${idx} GROUP BY segid`);
    const {obrig, outras} = separar(expr), listas = [];
    for(const {segid: seg, ultimo} of segs) for(const t of [...obrig, ...outras]){
      const pref = t.endsWith("*"), k = bytes("0" + (pref ? t.slice(0, -1) : t));
      const de = (valor(b.db, `SELECT pgno FROM ${idx} WHERE segid = ? AND term <= ? ORDER BY term DESC LIMIT 1`, [seg, k]) ?? 2) >> 1;
      const prox = valor(b.db, `SELECT pgno FROM ${idx} WHERE segid = ? AND term > ? ORDER BY term LIMIT 1`, [seg, pref ? new Uint8Array([...k, 255]) : k]);
      const ate = Math.max(de, prox == null ? ultimo : prox >> 1);
      listas.push({t, seg, de, ate, n: ate - de + 1, pref, obrig: obrig.includes(t)});
    }
    const folha = (l, g) => b.leitor.folha(raiz, l.seg * 2 ** 37 + g) - 1;
    const faixa = (l, a, z) => Array.from({length: z - a + 1}, (_, i) => folha(l, a + i));
    const inteiras = ls => b.leitor.aquecer(ls.flatMap(l => faixa(l, l.de, l.ate)));
    const longas = listas.filter(l => l.n > TERMO_CURTO);
    if(!longas.length) return inteiras(listas);
    const rara = segs.length === 1 && listas.filter(l => l.obrig && !l.pref).sort((x, y) => x.n - y.n)[0];
    if(rara && listas.length > 1 && rara.n <= 4 * TERMO_CURTO){
      const juntas = listas.filter(l => l === rara || l.n <= TERMO_CURTO);
      await inteiras(juntas);
      const ids = buscar(b, tab, `"${rara.t}"`, {ordem: desc ? "recentes" : "antigos", menor, maior, offset: 0, limite: tudo ? Infinity : 400});
      const pags = [];
      for(const l of longas){
        if(l === rara) continue;
        const at = !l.pref && atalhos(b, tab, l.seg, l.de);
        if(!at){ if(l.n <= TETO_TERMOS) pags.push(...faixa(l, l.de, l.ate)); continue; }
        const ult = at.pags.length - 1, por = i => { if(i >= 0 && i <= ult) for(let g = at.pags[i]; g <= (at.pags[i + 1] ?? l.ate); g++) pags.push(folha(l, g)); };
        por(0); if(desc) por(ult);  // por onde a leitura começa
        for(const id of ids){
          let lo = 0, hi = ult;
          while(lo < hi){ const m = (lo + hi + 1) >> 1; if(at.prim[m] <= id) lo = m; else hi = m - 1; }
          por(lo); por(desc ? lo - 1 : lo + 1);  // e a vizinha: o índice às vezes para um pouco antes do registro
        }
      }
      return b.leitor.aquecer(pags);
    }
    if(tudo && listas.reduce((s, l) => s + l.n, 0) <= TETO_TERMOS) return inteiras(listas);
    return b.leitor.aquecer(listas.flatMap(l => l.n <= TERMO_CURTO ? faixa(l, l.de, l.ate)
      : desc ? [folha(l, l.de), ...faixa(l, l.ate - TERMO_CURTO + 1, l.ate)] : faixa(l, l.de, l.de + TERMO_CURTO - 1)));
  }
  // Números dos registros que atendem à expressão, na ordem pedida, passando pelo filtro "aceita"
  function buscar(b, tab, expr, {ordem, aceita, menor, maior, offset, limite}){
    const faixa = menor != null ? ` AND rowid BETWEEN ${menor} AND ${maior}` : "";
    const st = b.db.prepare(`SELECT rowid FROM ${tab} WHERE ${tab} MATCH ?${faixa} ORDER BY ${ordem === "relevancia" ? `bm25(${tab})` : ordem === "antigos" ? "rowid ASC" : "rowid DESC"}`);
    const out = [];
    try{
      st.bind([expr]);
      while(out.length < limite && st.step()){
        const id = st.get()[0];
        if(aceita && !aceita(id)) continue;
        if(offset > 0) offset--; else out.push(id);
      }
    } finally { st.free(); }
    return out;
  }

  // ---------------------------------------------------------------- filtros, resolvidos na memória
  function codigos(dic, val){       // códigos do dicionário que contêm |val|
    const alvo = `|${val}|`, s = new Uint8Array(dic.length);
    dic.forEach((t, i) => { if(t.includes(alvo)) s[i] = 1; });
    return s;
  }
  // Devolve a função que diz se o registro da posição i passa nos filtros (ou null, se não há filtro). A faixa [de, ate]
  // são as posições possíveis quando os registros estão em ordem de data.
  function montarFiltro(ficha, f, atos){
    const testes = [], x = atos ? "a_" : "p_", ed = ficha[x + "ed"], n = ed.length;
    let de = 0, ate = n - 1;
    const porEdicao = f.edicao || f.de > "1900-01-01" || f.ate < "2999-12-31";
    if(porEdicao){
      const ok = new Uint8Array(ficha.edicoes.length);
      ficha.edicoes.forEach((e, i) => { ok[i] = e.data >= f.de && e.data <= f.ate && (!f.edicao || parseInt(e.edicao, 10) === +f.edicao) ? 1 : 0; });
      while(de < n && !ok[ed[de]]) de++;
      while(ate >= de && !ok[ed[ate]]) ate--;
      testes.push(i => ok[ed[i]]);
    }
    const lista = (col, val) => { const s = codigos(ficha.dic[col], val), c = ficha[col]; testes.push(i => s[c[i]]); };
    const igual = (col, val) => { const k = ficha.dic[col].indexOf(val), c = ficha[col]; testes.push(k < 0 ? () => 0 : i => c[i] === k); };
    if(f.orgao) lista(atos ? "a_orgao" : "p_orgaos", f.orgao);
    if(f.area) lista(x + "areas", f.area);
    if(f.categoria) lista(x + "categorias", f.categoria);
    if(atos){
      if((f.tipo || "").startsWith("g:")) igual("a_especie", f.tipo.slice(2)); else if(f.tipo) igual("a_tipo", f.tipo);
      if(f.especies){ const s = new Uint8Array(ficha.dic.a_especie.length); ficha.dic.a_especie.forEach((t, i) => { s[i] = f.especies.includes(t) ? 1 : 0; }); const c = ficha.a_especie; testes.push(i => s[c[i]]); }
      const nat = f.natureza || "todos", rot = ficha.a_rotina, vazia = ficha.dic.a_rotina.indexOf("");
      if(nat === "rel") testes.push(i => rot[i] === vazia);
      else if(nat === "rot") testes.push(i => rot[i] !== vazia);
      else if(nat.startsWith("r:")) igual("a_rotina", nat.slice(2));
    }
    return {testa: testes.length ? i => testes.every(t => t(i)) : null, de, ate, porEdicao};
  }
  function posicao(ids){            // número do registro -> posição na coluna
    const n = ids.length;
    if(n && ids[n - 1] - ids[0] === n - 1){ const p = ids[0]; return id => id - p; }
    return id => { let lo = 0, hi = n - 1; while(lo < hi){ const m = (lo + hi) >> 1; if(ids[m] < id) lo = m + 1; else hi = m; } return ids[lo] === id ? lo : -1; };
  }
  const temFiltro = (f, atos) => !!(f.edicao || f.orgao || f.area || f.categoria || f.especies || f.de > "1900-01-01" || f.ate < "2999-12-31"
    || (atos && (f.tipo || (f.natureza || "todos") !== "todos")));
  // Consulta comum às páginas e aos atos. Devolve o banco, a ficha e as posições (na ficha) dos registros da vez, na
  // ordem pedida. "tudo": busca rara, com muitos anos ao mesmo tempo; a ficha de cada ano só vem se for mesmo precisa.
  async function localizar(ano, grupo, f, offset, limite, tudo, v){
    const atos = grupo === "atos", tab = atos ? "atos_busca" : "busca", colId = atos ? "a_id" : "p_id";
    if(f.de <= `${ano}-01-01` && f.ate >= `${ano}-12-31`) f = {...f, de: "1900-01-01", ate: "2999-12-31"};  // o ano todo
    const b = banco(ano), filtra = temFiltro(f, atos), desc = f.ordem !== "antigos", emOrdem = b.c.ordem[grupo];
    // o que se sabe que vai ser preciso já sai na mesma rodada de pedidos
    const pBanco = f.expr || (atos && !tudo) ? abrir(ano, grupo, v) : null;
    const pFicha = filtra || !f.expr || !tudo || !emOrdem ? fichas(b, grupo) : null;
    pBanco?.catch(() => {}); pFicha?.catch(() => {});
    if(f.expr) await pBanco;
    let k = null, fil = {testa: null};
    if(filtra || !f.expr || !emOrdem){
      k = await pFicha;
      vivo(v);
      fil = montarFiltro(k, f, atos);
      if(fil.ate < fil.de) return {b, k, achados: []};
    }
    const porData = (i, j) => {     // para os anos com registros fora da ordem de data
      const ed = k[atos ? "a_ed" : "p_ed"], a = k.edicoes[ed[i]].data, z = k.edicoes[ed[j]].data;
      return (a < z ? -1 : a > z ? 1 : i - j) * (desc ? -1 : 1);
    };
    if(!f.expr){                    // só filtros: nem consulta o banco
      let achados = [], pulo = offset;
      if(!emOrdem){
        for(let i = fil.de; i <= fil.ate; i++) if(!fil.testa || fil.testa(i)) achados.push(i);
        achados = achados.sort(porData).slice(offset, offset + limite);
      } else for(let i = desc ? fil.ate : fil.de; i >= fil.de && i <= fil.ate && achados.length < limite; i += desc ? -1 : 1)
        if(!fil.testa || fil.testa(i)){ if(pulo > 0) pulo--; else achados.push(i); }
      return {b, k, achados};
    }
    const relev = f.ordem === "relevancia", todas = relev || !emOrdem;
    const pos = k && posicao(k[colId]), op = {ordem: f.ordem, offset, limite};
    if(fil.testa) op.aceita = id => { const i = pos(id); return i >= 0 && fil.testa(i); };
    if(emOrdem && fil.porEdicao){ op.menor = k[colId][fil.de]; op.maior = k[colId][fil.ate]; }
    await Promise.all([aquecerTermos(b, tab, f.expr, {desc, tudo: tudo || filtra || todas || separar(f.expr).obrig.length > 1, menor: op.menor, maior: op.maior}),
      relev ? b.leitor.aquecer(b.leitor.folhas(b.raiz[`${tab}_docsize`])) : null]);
    vivo(v);
    if(todas && !relev){            // acha todos e ordena aqui
      const todos = buscar(b, tab, f.expr, {...op, ordem: "antigos", offset: 0, limite: Infinity}).map(pos);
      return {b, k, achados: todos.sort(porData).slice(offset, offset + limite)};
    }
    const ids = buscar(b, tab, f.expr, op);
    if(!ids.length) return {b, k, achados: []};
    k ||= await fichas(b, grupo);
    vivo(v);
    return {b, k, achados: ids.map(posicao(k[colId]))};
  }
  async function aquecerRegistros(b, tab, ids, comTransbordo){
    const folhas = ids.map(id => b.leitor.folha(b.raiz[tab], id));
    await b.leitor.aquecer(folhas.map(n => n - 1));
    if(comTransbordo) await b.leitor.aquecer(ids.flatMap((id, i) => b.leitor.transbordo(folhas[i], id)));
  }
  // 1 = edição toda escaneada; "p12,115-243" = só nessas páginas há texto lido de imagem
  const lidaDeImagem = (ocr, pagina) => ocr === 1 || typeof ocr === "string" && ocr.slice(1).split(",").some(f => {
    const [a, z] = f.split("-").map(Number);
    return pagina >= a && pagina <= (z || a);
  });
  const cartaoEdicao = (e, pagina) => ({data: e.data, edicao: e.edicao, total: e.paginas, url_original: e.url_original, url_copia: e.url_copia,
    ocr: lidaDeImagem(e.ocr, pagina)});

  // ---------------------------------------------------------------- comandos que a página pode pedir
  const COMANDOS = {
    configurar({cfg, wasm}){ for(const [n, c] of Object.entries(cfg)){ const b = bancos.get(n); if(b && b.c.base !== c.base) bancos.delete(n); } CFG = cfg; WASM = wasm; },
    vez(n){
      vez = n;
      let soma = 0;
      for(const b of bancos.values()) if(b.leitor) soma += b.leitor.guardado;
      if(soma > TETO_MEMORIA) for(const b of bancos.values()) if(b.leitor) b.leitor.limpar();
    },
    // abre o ano antes da hora (quando a pessoa clica no campo de busca), para a primeira pesquisa já sair rápida
    async preparar({ano, grupo}){ await Promise.all([abrir(ano, grupo), fichas(banco(ano), grupo)]); },
    async paginas({ano, f, offset, limite, tudo, v}){
      const {k, achados} = await localizar(ano, "paginas", f, offset, limite, tudo, v);
      return achados.map(i => ({id: k.p_id[i], pagina: k.p_pag[i], orgaos: k.dic.p_orgaos[k.p_orgaos[i]], areas: k.dic.p_areas[k.p_areas[i]],
        categorias: k.dic.p_categorias[k.p_categorias[i]], tipos: k.dic.p_tipos[k.p_tipos[i]], trecho: null, ...cartaoEdicao(k.edicoes[k.p_ed[i]], k.p_pag[i])}));
    },
    async atos({ano, f, offset, limite, tudo, v}){
      const {k, achados} = await localizar(ano, "atos", f, offset, limite, tudo, v);
      if(!achados.length) return [];
      const b = await abrir(ano, "atos", v), ids = achados.map(i => k.a_id[i]);
      await aquecerRegistros(b, "atos", ids, false);
      vivo(v);
      const extra = new Map(b.db.query(`SELECT id, data_ato, cabecalho, ementa FROM atos WHERE id IN (${ids.join(",")})`).map(r => [r.id, r]));
      return achados.map(i => ({...extra.get(k.a_id[i]), especie: k.dic.a_especie[k.a_especie[i]], tipo: k.dic.a_tipo[k.a_tipo[i]],
        rotina: k.dic.a_rotina[k.a_rotina[i]], orgao: k.dic.a_orgao[k.a_orgao[i]], pagina: k.a_pag[i], meta_id: k.a_meta[i],
        ...cartaoEdicao(k.edicoes[k.a_ed[i]], k.a_pag[i])}));
    },
    // trechos destacados das páginas já mostradas na tela
    async trechos({ano, expr, ids, a, z, v}){
      const b = await abrir(ano, "paginas", v);
      await Promise.all([aquecerRegistros(b, "conteudo", ids, true), aquecerRegistros(b, "busca_docsize", ids)]);
      vivo(v);
      return b.db.query(`SELECT busca.rowid AS id, snippet(busca, 0, ?, ?, ' … ', 30) AS trecho FROM busca
        WHERE busca MATCH ? AND busca.rowid IN (${ids.map(Number).join(",")})`, [a, z, expr]);
    },
    async textos({ano, ids, corte, v}){  // texto das páginas do diário (corte: só os primeiros caracteres)
      if(!ids.length) return [];
      const b = await abrir(ano, "paginas", v);
      await aquecerRegistros(b, "conteudo", ids, true);
      vivo(v);
      return b.db.query(`SELECT id, ${corte ? `substr(texto, 1, ${+corte})` : "texto"} AS texto FROM conteudo WHERE id IN (${ids.map(Number).join(",")}) ORDER BY id`);
    },
    async amostra({ano, expr, limite, v}){  // pedaços de texto em volta das palavras (para sugerir nomes parecidos)
      const b = await abrir(ano, "paginas", v);
      await aquecerTermos(b, "busca", expr, {desc: false, tudo: false});
      vivo(v);
      const ids = buscar(b, "busca", expr, {ordem: "antigos", offset: 0, limite});
      if(!ids.length) return [];
      await Promise.all([aquecerRegistros(b, "conteudo", ids, true), aquecerRegistros(b, "busca_docsize", ids)]);
      vivo(v);
      return b.db.query("SELECT snippet(busca, 0, '', '', ' ', 24) AS t FROM busca WHERE busca MATCH ? ORDER BY rowid LIMIT ?", [expr, limite]);
    },
    async conta({ano, expr, limite, v}){  // quantos atos têm a expressão, até o limite
      const b = await abrir(ano, "atos", v);
      await aquecerTermos(b, "atos_busca", expr, {desc: false, tudo: true});
      vivo(v);
      return buscar(b, "atos_busca", expr, {ordem: "antigos", offset: 0, limite}).length;
    },
    // Consultas prontas das abas Ementário e Créditos. Para adiantar a leitura: "expr" são as palavras procuradas (em
    // normas_busca) e "indice" é um índice que a consulta vai percorrer inteiro.
    async sql({ano, sql, par, expr, indice, v}){
      const b = await abrir(ano, "paginas", v);
      if(expr){
        await aquecerTermos(b, "normas_busca", expr, {desc: true, tudo: true});
        await aquecerRegistros(b, "normas", buscar(b, "normas_busca", expr, {ordem: "recentes", offset: 0, limite: 600}), false);
      } else if(indice) await b.leitor.aquecer(b.leitor.folhas(b.raiz[indice]));
      vivo(v);
      return b.db.query(sql, par);
    },
    uso(){ return {...uso, bancos: [...bancos.values()].filter(b => b.db).length}; },
    termos(expr){ return termos(expr); },
  };

  self.addEventListener("message", async ev => {
    const {id, cmd, arg} = ev.data || {};
    if(!id || !COMANDOS[cmd]) return;
    try{ self.postMessage({id, r: await COMANDOS[cmd](arg)}); }
    catch(e){
      if(!e.cancelada && !e.desatualizado) console.error(cmd, arg, e);
      self.postMessage({id, erro: String(e && e.message || e), cancelada: !!(e && e.cancelada), desatualizado: !!(e && e.desatualizado)});
    }
  });

  return {
    // ---- ganchos chamados pela biblioteca (ver corrigir_worker, em scripts/montar_site.py)
    nova(arquivo, cfg){             // a biblioteca criou o arquivo virtual de um banco: entrega as páginas quentes
      const b = leitores.get(cfg.prefixo);
      arquivo.serverChecked = true; // dispensa o pedido extra que só perguntava o tamanho
      b.leitor = arquivo.leitor = new Leitor(arquivo, cfg);
      for(const [p, d] of b.pre){ b.leitor.pags[p] = d; b.leitor.quentes.push(p); }
      b.pre = [];
    },
    leitor(Classe){ Classe.prototype.getChunk = function(p){ return this.leitor.pagina(p); }; },
    biblioteca(mod){ lib = mod; },
  };
})();
