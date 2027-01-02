# Consulte o DOE · Consulta rápida de atos oficiais (Diário Oficial de Roraima)

> **Autoria:** criado por Márcio Jânio Campos de Azevedo, servidor público do Estado de Roraima desde 2002 e Administrador desde 2008 ([site](https://sites.google.com/view/marcioazevedo/in%C3%ADcio)).
> Estruturação técnica e desenvolvimento com apoio do Claude (IA da Anthropic), a partir das especificações do autor.
> **Fonte oficial:** [Imprensa Oficial do Estado de Roraima](https://www.imprensaoficial.rr.gov.br/). Ferramenta independente, sem vínculo com a Imprensa Oficial.

### Classificação dos atos
Baseada no *Manual de Redação da Presidência da República* (3ª ed., 2018, Parte II, itens 19 a 25), adaptada ao DOE/RR
(`scripts/atos.py`): leis (ordinária/complementar); decretos (regulamentar, orçamentário, tributário, calamidade,
ponto facultativo, imóveis, pessoal, legislativo, municipal); portarias (normativa, comissão/fiscalização, pessoal,
conjunta); normas de colegiados; licitações e contratos; editais; erratas e avisos. Cada ato recebe também a
**natureza**: relevante ou rotina de pessoal (férias; viagens, afastamentos e diárias; licenças; frequência e jornada;
substituições; vida funcional).

Sistema gratuito que **baixa todos os Diários Oficiais de Roraima (1998 em diante)**, **lê o texto até das páginas escaneadas (OCR em português)**, guarda tudo num banco de dados e oferece um **site de busca com filtros**, que fica no ar 24h e se atualiza sozinho todo dia.

---

## 1. Entendendo as peças (comparando com o Excel)

| Peça | O que faz | Comparação com o Excel |
|---|---|---|
| **GitHub** (conta grátis) | Guarda os arquivos e roda os "robôs" todo dia, sem você ligar o computador | Uma pasta na nuvem com macros agendadas |
| **Robô diário** | Às 6h17 confere o site oficial, baixa o diário novo, lê o texto e atualiza o banco | A macro que você rodaria à mão |
| **Banco de dados** (1 arquivo por ano: `doe-2019.sqlite`) | Cada linha é **uma página** de um diário: data, edição, nº da página, texto, órgãos citados etc. | Uma planilha gigante, mas com um "índice remissivo" que acha qualquer palavra em milissegundos |
| **Acervo de PDFs** (aba *Releases* do GitHub) | Cópia de cada diário (`DOE_27-03-2019.pdf`) e o PDF anual (`Diarios-2019.pdf`) | Uma pasta de arquivos organizada por ano |
| **Site de busca** (Cloudflare Pages) | A tela de pesquisa com os filtros | Um formulário que consulta a planilha |
| **Login Google** (Cloudflare Access) | Só entra quem estiver na sua lista de e-mails | A senha de proteção da pasta |

Custo: **R$ 0**. O Cloudflare grátis aceita até 50 usuários com login.

---

## 2. Passo a passo da instalação (cerca de 40 minutos, uma vez só)

### Etapa A: GitHub (coleta e acervo)

1. Crie uma conta em **github.com** (pode usar seu Gmail).
2. Clique em **New repository**:
   - Nome: `diarios-rr`
   - Marque **Public**. Em repositório público os robôs rodam **sem limite de tempo grátis**. O conteúdo já é público (são diários oficiais).
   - Clique em **Create repository**.
3. Na página do repositório, clique em **uploading an existing file**. Arraste **todo o conteúdo** desta pasta, incluindo a pasta `.github`, e clique em **Commit changes**.
   > A pasta `.github` começa com ponto e às vezes fica oculta no Windows. Se a aba **Actions** não mostrar os fluxos depois do envio, use **Add file > Create new file**, digite `.github/workflows/diario.yml` como nome, cole o conteúdo e salve. Repita para cada arquivo da pasta `workflows`.
4. Vá em **Settings > Actions > General > Workflow permissions** e marque **Read and write permissions**. Salve.
5. Vá em **Settings > Pages > Source** e escolha **GitHub Actions**. Isso serve para o teste inicial, antes do Cloudflare.

### Etapa B: primeiro teste (só 2026)

1. Aba **Actions > Montar acervo (anos anteriores) > Run workflow**.
2. Em *Anos*, digite `2026` e clique em **Run workflow**.
3. Abra a execução e veja o registro (log). Devem aparecer linhas como:
   `2026-03: 22 PDF(s) listados` e depois `[1/250] 02/01/2026 doe-20260102.pdf -> DOE_02-01-2026.pdf`
4. Ao final, em **Settings > Pages** aparece o link do site (algo como `https://SEU-USUARIO.github.io/diarios-rr/`). Faça uma busca.

> **Se aparecer `0 PDF(s) listados` em todos os meses**, o site oficial provavelmente está bloqueando acessos de fora do Brasil (os robôs do GitHub ficam nos EUA). Me avise: o plano B é a coleta rodar no seu computador, que é brasileiro, e enviar os arquivos para o GitHub.

### Etapa C: montar o acervo completo

Rode **Montar acervo** de novo, em lotes:

| Lote | Anos | Observação |
|---|---|---|
| 1 | `2022-2025` | Arquivos com texto: rápido |
| 2 | `2010-2021` | |
| 3 | `2006-2009` | |
| 4 | `1998-2005` | Muitos escaneados: OCR mais lento |

- Cada ano tem até ~5h por execução. Se um ano não terminar, **rode o mesmo ano de novo**: ele continua de onde parou.
- Mantenha *paralelo* em 2, para não sobrecarregar o site oficial.
- Depois disso, o **robô diário** mantém tudo atualizado sozinho.

### Etapa D: login com Google (Cloudflare)

1. Crie uma conta grátis em **dash.cloudflare.com**.
2. Copie o **Account ID**: ele aparece na página inicial da conta, no menu dos três pontinhos ao lado do nome da conta, ou em *Workers & Pages*, na coluna da direita.
3. Crie um token: **My Profile > API Tokens > Create Token > Create Custom Token**
   - Permissão: **Account > Cloudflare Pages > Edit**
   - Clique em **Continue > Create Token** e copie o código.
4. No GitHub: **Settings > Secrets and variables > Actions > New repository secret**:
   - `CLOUDFLARE_API_TOKEN` = o token
   - `CLOUDFLARE_ACCOUNT_ID` = o Account ID
5. Rode **Actions > Publicar site de busca > Run workflow**. O site passa a ficar em `https://diarios-rr.pages.dev`.
6. Proteja com login: no Cloudflare, abra **Zero Trust**. Escolha o plano **Free**; ele pode pedir um cartão mesmo sendo R$ 0. Depois:
   - **Access > Applications > Add an application > Self-hosted**
   - Domínio: `diarios-rr.pages.dev`
   - **Policy**: *Allow*, regra **Emails**, e liste os e-mails autorizados (o seu, os da equipe).
   - **Métodos de login**: o padrão é *One-time PIN*: a pessoa digita o e-mail e recebe um código. Funciona com Gmail sem configurar nada. Para o botão **"Entrar com Google"**, adicione **Settings > Authentication > Login methods > Google**. Isso exige criar uma credencial OAuth no Google Cloud, num passo a passo guiado pelo próprio Cloudflare.
7. Com o Cloudflare funcionando, **desligue o GitHub Pages** (Settings > Pages > Unpublish), para não deixar uma cópia aberta.

---

## 3. Como usar a busca

- **Acentos e maiúsculas são ignorados**: `credito` acha "Crédito".
- **Todas as palavras** (padrão): a página precisa ter todas. **Qualquer palavra**: basta uma. **Frase exata**: a sequência literal.
- `-palavra` exclui páginas com aquele termo: `contrato -aditivo`.
- `nomea*` acha nomeação, nomear, nomeado…
- Filtros sem termo também funcionam: por exemplo, *Órgão = IDJUV* e *Tipo = Portaria* em 2025.
- **Abrir o original na página N** abre o PDF oficial já na página certa. **Cópia de segurança** abre a cópia guardada no GitHub.
- A etiqueta **OCR** indica texto lido de imagem: confira no PDF antes de citar.

## 4. Ajustar os filtros (órgãos, áreas, categorias, tipos)

Edite `config/classificacao.json` direto no GitHub (ícone de lápis). Cada rótulo tem a lista de termos que o identificam. Depois rode **Actions > Reclassificar filtros**. Os PDFs não são baixados de novo.

## 5. Onde fica cada coisa

- **Aba Releases** do repositório: um "release" por ano (`acervo-2019`) com:
  - `DOE_dd-mm-aaaa.pdf`: cada edição. Se houver duas no mesmo dia: `DOE_dd-mm-aaaa_2.pdf`.
  - `Diarios-AAAA.pdf`: o ano inteiro num PDF, com o sumário lateral "DOE dd/mm/aaaa - Ed. nº". Anos acima de ~1,8 GB são divididos em `vol1`, `vol2`, porque o GitHub aceita até 2 GB por arquivo.
  - `doe-AAAA.sqlite`: o banco de dados do ano. Abre no programa gratuito *DB Browser for SQLite*, se quiser explorar.
  - `textos-relidos-AAAA.jsonl.xz`: o texto lido de imagem em janeiro de 2027. De 1998 a 2007, o das páginas escaneadas; de 2008
    a 2026, o das tabelas, listas e anexos que o diário publica como figura. Já está dentro do banco; a cópia serve para
    refazê-lo sem ler tudo de novo.
- O PDF anual é gerado todo dia 2 de cada mês. Também dá para gerar na hora: **Actions > Consolidar PDF anual**.

> Nomes de arquivo não aceitam `/`, por isso a data no nome usa hífen (`27-03-2019`). Dentro do PDF anual, o sumário usa `27/03/2019`.

### Como a busca funciona por dentro

O site não tem servidor de banco de dados. O navegador de quem pesquisa lê, pela internet, só os trechos necessários do
banco de cada ano. Três peças cuidam disso:

- `scripts/montar_site.py` divide cada banco em pedaços de 512 KB e publica no Cloudflare Pages (limite: 20.000 arquivos
  por site; hoje são uns 8.900).
- `scripts/indices_site.py` grava, ao lado de cada banco, os arquivos `quente-*` (o "sumário" do banco) e `fichas-*`
  (data, órgão, tipo etc. de cada página e ato), que evitam centenas de idas e voltas ao servidor.
- `site/motor.js` usa esses arquivos para pedir de uma vez tudo o que a pesquisa precisa.

## 6. Limitações conhecidas

- Os filtros de órgão, área, categoria e tipo são **estimativas por menção**: a página cita o termo. Não substituem a leitura.
- "Mais relevantes" ordena **dentro de cada ano**, do mais recente para o mais antigo.
- Se o site oficial mudar o endereço dos arquivos, o coletor tenta um plano B automático (testa `doe-AAAAMMDD.pdf` dia a dia). Mesmo assim, pode precisar de ajuste.
- Meses sem diário no site oficial simplesmente ficam vazios no acervo.
- Até 2005, quase todo o diário é página escaneada. O texto vem da combinação de cinco leituras de cada página
  (`scripts/releitura.py`). De 1998 a 2002, os anos piores, 80 de cada 100 palavras saem iguais às do papel; no texto que vem
  no PDF oficial, são 52 (conferência a olho de 1,7 mil palavras de 1999, 2000 e 2002). Quando o número do ato não dá para
  ler, o título mostra "(ilegível)".
- De 2008 em diante, parte do diário é figura colada na página: tabelas, listas, anexos, emendas. O robô lê essas figuras
  (`scripts/paginas_imagem.py`), e a etiqueta **OCR** aparece só nas páginas em que isso aconteceu. Nomes e números podem sair
  errados, e figura de pouca nitidez pode ficar sem texto.

## Testes do extrator

Edições reais de 2008 e 2026 ficam em `tests/amostras/`, com a saída conferida em `tests/esperado/`.
Os testes rodam sozinhos no GitHub (aba **Actions**, "Testes do extrator") a cada mudança no extrator.
Para rodar no computador: `python -m unittest discover -s tests -v`.

Mudou o extrator de propósito? Rode `python tests/atualizar_esperado.py` e confira o `git diff tests/esperado`:
ele mostra, ato por ato, o que mudou nas edições de amostra.

## Novidades

As mudanças visíveis para o usuário ficam em [CHANGELOG.md](CHANGELOG.md), com link no rodapé do site.
