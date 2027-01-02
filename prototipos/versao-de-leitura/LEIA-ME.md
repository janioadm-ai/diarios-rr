# Versão de leitura dos diários antigos (protótipo)

Amostra feita em 02/01/2027 com uma edição: DOE nº 180, de 27/09/1999. O resultado é `amostra-1999-09-27.html`.
Ainda não faz parte do site: está guardado aqui para continuar, se o Márcio aprovar a amostra.

## Caminho

1. `amostra_ler.py`: leituras rápidas da página (Tesseract, PP-OCR e o texto escondido no PDF), com a posição de cada palavra.
2. `amostra_ped.py` e `ped2.py`: cortam a página em pedaços (colunas; nas tabelas, a coluna vai até o valor).
3. `leituras/prova-leitores.yml` e `leituras/ler4.py`: três leitores gratuitos de IA leem cada pedaço no GitHub (LightOnOCR-2, LightOnOCR-3 e
   GLM-OCR, com llama.cpp). Uns 8 minutos e meio de máquina por página, somando os três. As respostas desta edição estão em `leituras/res4` e `res5`.
4. `montagem.py`, `montagem2.py` e `ia.py`: alinham as leituras, escolhem cada palavra por votação e marcam as duvidosas.
5. `pagina_leitura.py`: refaz parágrafos e tabelas pela posição no papel, confere os quadros de crédito pela soma e troca por recorte
   o que não deu para ler. `html_leitura.py` e `modelo_leitura.html` escrevem a página.

`frases.py`, `comuns.py`, `acentos.py` e `acento2.py` geram, a partir dos bancos, os arquivos de apoio (.pkl): frases que se repetem nos
diários, palavras comuns e grafia com acento.

## Medida

`am_mede.py` e `marcas.py` comparam com `transcricao/` (sete trechos sorteados, 1.255 palavras, transcritos a olho antes de ver a leitura da IA;
três números borrados foram acertados depois, porque outros atos do acervo provam o valor).

| Texto | Palavras iguais ao papel |
|---|---|
| Escondido no PDF | 50,0% |
| Site em 02/01/2027 | 80,7% |
| Versão de leitura | 98,6% |

Das 14 palavras erradas, 13 saem marcadas. As regras foram ajustadas nesta mesma edição: em outra, o número pode ser menor. Em três páginas
de 1999, 2000 e 2002 usadas no desenvolvimento, deu 89%, 98% e 98%.

## Para virar rotina, falta

- Trocar os caminhos fixos desta máquina por parâmetros e juntar tudo em `scripts/`.
- Rodar por lotes pequenos, começando pelas edições com pior leitura (`ruins.py` lista).
- Medir em outras edições, com transcrição a olho.
