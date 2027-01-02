# Novidades do Consulte o DOE

O que mudou no site, da mais recente para a mais antiga. Sugestões e erros: botão **Sugestão ou erro** no site
ou o e-mail marcio.janio.campos.azevedo@gmail.com.

> **Como manter este arquivo:** a cada mudança que o usuário perceba, acrescente uma linha na data do dia, no topo,
> em linguagem de usuário (o que ele ganha), não de programador. Ajustes internos vão em "Bastidores".

---

## 02/01/2027
- **O texto de 2026 voltou a ter todas as letras.** "Gratificação" aparecia como "gratifcação", "fins" como "fns", "Jefferson"
  como "Jeferson", e a busca não achava. Agora "gratificação" aparece em 192 páginas de 2026 (eram 23) e "certificado", em 600
  (eram 123).
- **O selo da Imprensa Oficial não entra mais no meio das frases.** Nos diários de 2024 em diante, ele cai por cima das últimas
  linhas da página, e o texto saía assim: "Delegacia OFICIAL Geral de Homicídios". Nomes partidos pelo selo voltaram a ser
  achados, e cerca de 200 atos que ficavam escondidos dentro do ato anterior ganharam linha própria.
- **A busca acha o que foi publicado como imagem.** De 2008 em diante, muita tabela, lista, anexo e emenda entra no diário como
  figura colada na página, e a busca não via nada ali. Agora vê: são 5,5 mil páginas de 1,5 mil edições, entre elas as emendas
  à LOA de 2027 (diário de 29/12/2026). Cerca de 200 atos publicados só como imagem entraram na lista de atos e no Extrato.
  Essas páginas levam a etiqueta **OCR**, porque o texto lido de imagem pode ter erros: numa conferência a olho, 92 de cada 100
  palavras estavam certas.
- **Edição nova já entra com as imagens lidas.** Se forem mais de 40 páginas de imagem, a edição entra na hora e o texto das
  imagens chega na atualização seguinte.
- **O nome do autor, no rodapé, abre o portal novo** (www.marcioazevedo.com.br). Ainda levava ao site antigo.
- **Diários de 1998 a 2007 lidos de novo, página por página.** São as páginas guardadas como imagem, em que o texto saía
  cheio de erros. Nos anos piores (1998 a 2002), de cada 100 palavras, 80 agora saem iguais às do papel; no texto que vem no
  PDF oficial, são 52. Cada página só trocou de texto quando a leitura nova ficou melhor que a antiga. *(Corrigido: aqui estava
  escrito 94 e 84, que era a parte das palavras que existem no dicionário, e não a das que estão certas.)*
- **A busca acha mais nesses anos.** Num teste com o nome de vinte autoridades da época, o site passou de 22,9 mil para
  28,4 mil páginas. Os CPFs e CNPJs que dá para reconhecer, de 1998 a 2005, passaram de 34 mil para 39 mil.
- **Cada ato antigo separado do vizinho.** Muitas portarias e decretos ficavam grudados no ato anterior, e o Extrato mostrava
  o ato errado. De 1998 a 2007 eram 61 mil atos e agora são 140 mil. Quando o número não dá para ler, o título traz
  "(ilegível)".
- **As 230 leis com a marca "texto só no diário" ganharam o texto**, e a marca deixou de existir. Outras duas que não tinham
  sido achadas apareceram: a Lei nº 186/1997 e a Lei Complementar nº 33/1999.
- **Ementário com quase 1.600 normas a mais**, a maior parte de 1998 a 2007: decretos normativos, créditos orçamentários,
  portarias normativas e resoluções.
- **Lei não fica mais escondida atrás de outra de mesmo número.** O diário às vezes repete o número por engano, como na Lei
  Complementar nº 265/2018, que são duas. O site tratava a segunda como republicação. Agora mostra as duas, cada uma com o
  seu endereço.
- **Número do diário em mais 3,7 mil edições**, de 1998 a 2016, que apareciam só com a data.
- **Diário repetido conta uma vez só.** Em 21 casos, a Imprensa Oficial guarda o mesmo diário, inteiro ou em parte, em duas
  datas. Os atos ficam na data impressa na capa.
- **Bastidores:** o texto de cada página escaneada vem da combinação de cinco leituras, palavra por palavra
  (`scripts/releitura.py`), e fica guardado no acervo em `textos-relidos-AAAA.jsonl.xz`. As imagens coladas nos diários digitais
  são lidas por `scripts/paginas_imagem.py`. As letras que sumiam em 2026 vinham de uma biblioteca que se atualizou sozinha: a
  versão agora está travada, e um teste avisa se o defeito voltar. São 110 testes automáticos.

## 01/01/2027
- **Mais 461 leis estaduais** no Ementário e nos PDFs por ano. São as que o site ainda não mostrava, a maior parte de 1998
  a 2005 e de 2009 a 2012. Faltavam 483 números de lei e agora faltam 20 (17 de leis ordinárias e 3 de complementares),
  cinco deles de dezembro de 2026. As Leis Complementares nº 65/2003 e 170/2010 saíram da conta: segundo o SAPL, esses
  números não foram usados.
- **253 dessas leis estavam no Diário Oficial**, a maioria em páginas antigas, escaneadas, que a leitura automática não
  reconheceu. Cada uma foi conferida na imagem da página, e o link abre o diário nela. Elas têm a marca "texto só no
  diário". Quando o diário traz número ou data diferente da ficha da Assembleia, a observação avisa.
- **208 não foram localizadas nos diários do Executivo** e aparecem com essa marca, com os dados da ficha do SAPL e o link
  do texto integral. Em 127 casos o motivo é conhecido: o site não tem o Diário Oficial da data que a ficha informa.
- **Cerca de 600 ligações novas entre normas:** citações que não abriam nada agora levam à lei citada, como a Lei
  Complementar nº 53/2001, do regime jurídico dos servidores.
- **Lei municipal não se confunde mais com a estadual** de mesmo número, nem nas republicações nem nas ligações.

## 31/12/2026
- **Leis e decretos do ano em PDF:** a aba Download ganhou três linhas: leis ordinárias, leis complementares e decretos
  normativos. Escolha o ano e baixe um arquivo no padrão do Extrato, com número, data e ementa de cada norma e botões
  para ler o texto e abrir a publicação original (Diário Oficial, Diário da Assembleia ou SAPL). No fim, o arquivo lista
  os números do ano que o site ainda não localizou, com link para a ficha na Assembleia.
- **Links de normas que não mudam:** o endereço de cada norma agora traz o número e o ano, como `#norma-lei-2455-2026`.
  O anterior usava um número interno que mudava quando entrava no site uma norma mais antiga, e um link guardado podia
  abrir outra norma.
- **Ementas mais fáceis de ler:** saíram pedaços da página que grudavam nelas (cabeçalho do diário, assinatura, texto da
  outra coluna), as palavras partidas ("provi- dências") foram refeitas e ementas longas, antes cortadas, aparecem
  inteiras. Vale para o Ementário, os Créditos e os novos arquivos.
- **Ementário sem atos de pessoal militar:** cerca de 280 decretos sobre um militar determinado (reserva, reforma,
  promoção, convocação) estavam como "normativos" e passaram a "Decreto de pessoal". Continuam na Pesquisa geral.
- **Leis de municípios identificadas:** 31 leis municipais publicadas no Diário do Estado aparecem com a marca "lei
  municipal" e ficam separadas das estaduais nos novos arquivos.
- **Três leis de 2003 corrigidas:** as de nº 377 e 380 apareciam com os números 2 e 11, e a nº 378 estava escondida como
  se fosse uma republicação.
- **Aviso nos textos longos:** de normas muito extensas, como as leis orçamentárias, o site guarda só o começo do texto.
  Agora ele avisa e dá o link para a íntegra no diário.
- **Mais 62 leis publicadas no Diário da Assembleia** entraram no Ementário: 26 que aguardavam conferência manual e 36
  que o robô não tinha localizado, em parte porque a ficha do SAPL traz a data de publicação errada ou não informa o
  veículo. Agora são 363, cada uma conferida no PDF do Diário da ALE, e as leis estaduais (ordinárias e complementares)
  sem publicação localizada caíram de 232 para 170. Essa conta só olha de 2003 em diante e os períodos com diários no
  acervo. Somando o resto, principalmente 1998 a 2002, faltam 483 números: 382 de leis ordinárias e 101 de complementares.
- **Correção na Lei nº 1.644/2022:** a observação dizia que ela foi promulgada pelo 1º Vice-Presidente da Assembleia.
  No Diário da ALE, quem assina é o Presidente.
- **Pesquisa muito mais rápida:** o site passou a pedir ao servidor, de uma vez, só o que cada busca precisa. Antes eram
  centenas de pedidos em fila: uma busca rara, em todos os anos, levava de 45 a 57 segundos e baixava cerca de 300 MB.
  Vale para a Pesquisa geral, o Extrato, o Ementário e os Créditos orçamentários.
- **Filtros imediatos:** órgão, área, categoria, tipo, natureza e nº do diário são resolvidos na memória do navegador.
- **Período por ano:** "De" e "Até" agora são escolhidos em anos (aaaa), como no Extrato.
- **Correção no período dos atos:** com "De" e "Até" preenchidos, a lista de atos podia trazer atos de fora do período,
  e alguns atos recuperados apareciam fora da ordem de data. O problema existia só desde 31/12/2026.
- **Textos cortados:** cerca de 900 páginas (de 2013 em diante) apareciam pela metade em "Ver texto completo da página",
  por causa de um caractere inválido do PDF. Agora o texto aparece inteiro.
- **301 leis publicadas no Diário da Assembleia** entraram no Ementário, com a edição e a página do Diário da ALE (link
  direto para a página do PDF), a ementa oficial e a ficha no SAPL. Cada uma foi conferida no PDF: cabeçalho, número,
  data e corpo da lei. Leis com menção a veto ficaram de fora até conferência manual.
- **Leis de 1991 a 1997** (204), anteriores ao acervo do Diário Oficial, entram no Ementário com os dados da ficha da
  Assembleia (data, publicação, texto integral e observações como revogação).
- **Números de atos corrigidos:** 4.266 decretos e leis apareciam com o número errado porque o PDF partia o número
  ("Nº 14. 392-E" virava o decreto nº 14) ou separava o sufixo ("Nº 39.278- E"). Agora saem certos e são achados na
  busca por número.
- **Mais atos lidos no DOE:** cerca de 250 decretos e 110 leis a mais, entre eles leis promulgadas pela Assembleia e
  publicadas no DOE, cabeçalhos com a data colada ("Nº279DE17DEJULHO"), cabeçalhos colados à coluna vizinha e
  decretos com o ano digitado errado no cabeçalho.
- **Busca pelo número do diário muito mais rápida:** com "Nº do diário" preenchido, o site consulta só o ano daquela
  edição. No teste com Órgão = IDJUV e diário nº 5315, o tempo caiu de mais de 2 minutos (313 MB baixados, 29 anos
  consultados) para menos de 1 segundo (1,8 MB, 1 ano).
- **Órgão citado, sem ato próprio:** no modo automático, quando não há ato do órgão escolhido, o site mostra as páginas
  que o citam (ex.: o IDJUV no QDD de 2027), em vez de "Nada encontrado".
- **Leis publicadas no Diário da Assembleia:** leis promulgadas pela Assembleia Legislativa (veto rejeitado ou sanção
  tácita) aparecem no Ementário com o veículo e a data de publicação e o link da ficha no SAPL, marcadas como "fora do
  Diário Oficial do Executivo". A lista fica em uma planilha (config/publicacoes_externas.csv) que abre no Excel.
- **Nova aba "Créditos orçamentários":** os decretos que abrem créditos, remanejam dotações ou aprovam o QDD saíram
  do Ementário de normas, que ficou mais enxuto. As normas sobre a execução do orçamento (programação financeira,
  limitação de empenho, encerramento do exercício) continuam no Ementário.
- **Mais atos encontrados:** cerca de 1.000 decretos de 2006 a 2010 e leis de 2025 que não apareciam na busca agora
  aparecem (cabeçalho logo abaixo de uma assinatura, espaços invisíveis na data, cabeçalho colado a outro texto).
- **Remanejamento de cargos** entre órgãos tem tipo próprio ("Decreto de cargos / estrutura") e não se mistura mais
  aos créditos.
- **Abas no celular** quebram em linhas, sem esconder a aba aberta.
- **Barra de carregamento** nas cores do site: azul, verde, amarelo e branco.
- **Bastidores:** conferência da numeração com o acervo inteiro (decretos -E e -P, leis e leis complementares):
  sem as lacunas falsas causadas por erros de digitação nos diários; cada número não localizado traz a data provável
  e onde foi citado. Gabarito de normas ampliado para 10 casos reais. Teste de leitura do sistema da Assembleia
  Legislativa (SAPL) para conferir as leis. A leitura dos bancos passou para `site/motor.js`, com os arquivos auxiliares
  de `scripts/indices_site.py`; os pedaços dos bancos caíram de 2 MB para 512 KB e agora ficam guardados no navegador
  (a regra de cache anterior era inválida e o Cloudflare a ignorava). A pesquisa diária de normas não consulta mais o
  SAPL até a Assembleia autorizar o acesso automatizado: usa a cópia das fichas de 31/12/2026.

## 30/12/2026
- **Ementário de normas** completo: o Decreto nº 23.267-E/2017 (diárias) e outras normas que eram tratadas como
  atos de pessoal voltaram ao ementário. Decretos com espaço invisível antes do número passaram a ser encontrados.

## 10/12/2026
- **Barra de carregamento** colorida durante a pesquisa: listras enquanto procura e enchendo enquanto os trechos chegam.
- **Última atualização** do site (data e hora) logo abaixo do título.
- **Busca mais rápida:** os resultados aparecem antes dos trechos destacados, que chegam em seguida.
  O primeiro resultado passou de 15 a 25 segundos para 3 a 7 segundos.
- **Aviso de atualização** sob a busca: "Atualizado até o DOE nº …, de …". Se passar de 10 dias sem edição nova,
  o aviso fica amarelo e sugere conferir na Imprensa Oficial.
- **Como pesquisar:** botão ao lado de "Busca avançada" com exemplos clicáveis (frase exata entre aspas,
  excluir termo com menos, buscar pelo começo da palavra com asterisco).
- **Bastidores:** testes automáticos do leitor de atos, com edições reais de 2008 e 2026 como referência.
  Qualquer mudança no leitor passa a mostrar, antes de ir ao ar, o que mudou no ementário e nos atos.

## 09/12/2026
- **Cartão de prévia** ao compartilhar o link no WhatsApp e nas redes sociais.
- **Botão "Sugestão ou erro"**: abre o e-mail já com o endereço da página em que você estava.
- **Ementário com link compartilhável:** os filtros (tipo, ano, órgão, termos) ficam no endereço da página.
- Nota sobre **dados e privacidade (LGPD)** no rodapé.

## 05/12/2026
- **Busca por nome** mostra todas as ocorrências por padrão, mais rápida e sem cortar o texto dos atos.
- Nova organização em **abas** (Pesquisa geral, Ementário de normas, Download), com busca simples e avançada.

## 04/12/2026
- **Ementário de normas** (aba nova, no formato do SAPL): leis, decretos normativos, portarias normativas,
  resoluções e instruções normativas, com os **relacionamentos** lidos da ementa ("Altera", "Revoga", "Regulamenta"...).
- Ementário só com normas confirmadas (data, ementa e fórmula de promulgação); republicações unificadas.
- **Tipos de ato** refinados conforme o Manual de Redação e filtro **Natureza** (separa as rotinas de pessoal).
- Busca no **texto inteiro** dos atos; leitura correta de páginas em duas colunas.
- Nova identidade visual.

## 03/12/2026
- Cada decreto, portaria, lei ou extrato vira um **item próprio**, com cabeçalho, ementa, órgão, edição e página.
- **Busca muito mais rápida.**
- **Download do ano completo em PDF**, com sumário por data.
- Montagem automática do acervo de **1998 em diante** e atualização automática com as novas edições.
- Lançamento do site.
