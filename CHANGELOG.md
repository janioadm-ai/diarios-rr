# Novidades do Consulte o DOE

O que mudou no site, da mais recente para a mais antiga. Sugestões e erros: botão **Sugestão ou erro** no site
ou o e-mail marcio.janio.campos.azevedo@gmail.com.

> **Como manter este arquivo:** a cada mudança que o usuário perceba, acrescente uma linha na data do dia, no topo,
> em linguagem de usuário (o que ele ganha), não de programador. Ajustes internos vão em "Bastidores".

---

## 31/12/2026
- **Mais 62 leis publicadas no Diário da Assembleia** entraram no Ementário: 26 que aguardavam conferência manual e 36
  que o robô não tinha localizado, em parte porque a ficha do SAPL traz a data de publicação errada ou não informa o
  veículo. Agora são 363, cada uma conferida no PDF do Diário da ALE, e as leis estaduais (ordinárias e complementares)
  sem publicação localizada caíram de 232 para 170.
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
