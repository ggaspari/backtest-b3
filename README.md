# Backtest B3

Backtest de carteiras de ações, FIIs e ETFs da B3, com interface web.

## Funcionalidades

- **Carteira** por **pesos (%)**, com valor inicial opcional, ou por **aporte em R$** por ativo
  (os pesos são calculados). Cada ticker é conferido ao ser digitado.
- **Janela automática**: o início é limitado pelo ativo com histórico mais curto, e a tela mostra qual é ele.
- **Rebalanceamento**: comprar e segurar, mensal, trimestral, semestral ou anual, com a opção
  de mostrar também a curva sem rebalanceamento para comparar.
- **Aportes periódicos**: valor fixo mensal, trimestral, semestral ou anual, que entra só nos ativos
  abaixo do peso-alvo. Em % o gráfico mostra a rentabilidade por cotas (a estratégia, sem o efeito
  dos aportes); em R$ mostra o patrimônio e o total aportado. Os comparativos recebem os mesmos aportes,
  e as métricas ganham total aportado, patrimônio final, lucro e TIR.
- **Comparativos**: Ibovespa, CDI, IPCA e os índices oficiais da B3 IFIX, IDIV e SMLL. Se a B3
  não responder, estes três são aproximados pelos ETFs que os replicam (XFIX11, DIVO11, SMAL11).
- **Rentabilidade acumulada** em % ou R$, com escala logarítmica opcional, atalhos de período
  (1A, 3A, 5A, 10A, Máx) e tooltip com todas as séries na data.
- **Drawdown**: painel abaixo do gráfico com a queda desde o último pico em cada data. O zoom vale
  para os dois painéis.
- **Métricas**: retorno total, retorno anualizado, volatilidade, Sharpe e drawdown máximo.
- **Retorno real** (acima do IPCA) e **tempo abaixo do pico**: o maior intervalo entre um pico e a volta a ele.
- **Histórico estendido**: um ativo novo não precisa encurtar o backtest; no ativo que limita a janela, "estender"
  escolhe um substituto (outro ticker ou um índice) para o período em que ele ainda não existia.
- **Janelas móveis**: o retorno de quem ficou 1, 2, 3 ou 5 anos, para cada data de entrada possível: pior,
  mediana e melhor janela, quantas foram negativas e quantas venceram o CDI.
- **Contribuição por ativo**: quanto cada ativo trouxe do retorno total e do risco da carteira, ao lado do peso médio.
- **Retornos mensais**: mapa de calor ano × mês, com o total de cada ano, para a carteira ou
  qualquer comparativo.
- **Correlação entre ativos**: matriz dos retornos diários no período, com a opção de incluir
  os comparativos.
- **Exportação em CSV**: um .zip com séries diárias, drawdown, métricas, retornos mensais,
  correlação, alocação (ou composição, na comparação) e um `sobre.txt` com os parâmetros e avisos.
  Gerado no navegador a partir do resultado na tela, no padrão do Excel em português
  (`;` como separador, vírgula decimal, datas dd/mm/aaaa).
- **Versão para impressão e PDF**: botão "Imprimir" gera um relatório em A4 com cabeçalho, parâmetros,
  aviso de simulação, gráfico, métricas, retornos mensais, correlação e alocação, sempre em tema claro.
  O botão **"Baixar PDF"** gera o mesmo relatório como arquivo, direto no navegador, sem depender da
  impressora instalada (no iPhone, com só uma impressora monocromática, a impressão sairia cinza).
  A opção **P&B** vale para os dois: troca as cores por linhas em preto e cinza, cada uma com um símbolo
  (●, ■, ▲, ◆…), e marca os meses
  negativos com fundo cinza, para impressoras a laser. No iPhone/iPad, a impressão em P&B pode sair em
  branco; nesse caso use o "Baixar PDF", que funciona em qualquer aparelho. No papel e no PDF, os
  retornos mensais aparecem para cada carteira (na comparação, uma tabela por carteira).
- **Comentário por IA (opcional)**: o botão "Comentar com IA" pede ao Claude Haiku 5.5 dois ou três
  parágrafos sobre pontos fortes e fracos do resultado (ou da comparação de carteiras), que entram também
  no PDF, na impressão e no CSV. Funciona com a sua assinatura do Claude (login no Claude Code)
  ou com uma chave da API da Anthropic (veja [Comentário por IA](#comentário-por-ia)).
- **Aviso de dados suspeitos** quando a série de um ativo parece ter defeito
  (veja [Qualidade dos dados](#qualidade-dos-dados)).
- **Importação manual de dados**: quando o Yahoo falha ou tem defeito, envie um CSV ou Excel (.xlsx)
  com datas e preços (por exemplo o histórico baixado no site da gestora do ETF); a série passa a
  ser usada no lugar do Yahoo para aquele ticker (veja [Dados importados](#dados-importados)).
- **Carteiras salvas no servidor**: salvar, abrir, salvar como e excluir, com exportação e
  importação em JSON. O app é monousuário: todos que acessam veem a mesma lista.
- **Comparação de carteiras**: de 2 a 5 carteiras (salvas ou a que está na tela) na mesma janela,
  na base 100, com drawdown, métricas, retornos mensais, correlação entre as carteiras e a composição
  de cada uma. Os comparativos (Ibovespa, CDI…) aparecem em cinza, como contexto, cada um com um símbolo (▲, ■, ◆…).
- Funciona no celular e acompanha o modo claro ou escuro do sistema.

## Fontes e premissas

| Série | Fonte |
|---|---|
| Ações, FIIs, ETFs, Ibovespa | Yahoo Finance (`yfinance`), preço ajustado por proventos e desdobramentos |
| IFIX, IDIV, SMLL | B3, estatísticas históricas dos índices (fechamento diário). Reserva: ETFs XFIX11, DIVO11 e SMAL11 no Yahoo |
| CDI | Banco Central, SGS série 12 |
| IPCA | Banco Central, SGS série 433 |

**Cálculo**

- Proventos são reinvestidos no próprio ativo (via preço ajustado). O JCP entra pelo valor bruto.
- Frações de ação são permitidas, sem custos de corretagem nem impostos.
- Um comparativo que começa depois da carteira não encurta o backtest: a linha dele começa
  na data em que passa a existir, partindo do valor da carteira naquele dia.
- O Sharpe usa o CDI como taxa livre de risco (excesso de retorno ÷ volatilidade, anualizados
  com 252 pregões). Não é calculado para o CDI nem para o IPCA.
- **Janelas móveis:** contam por data de calendário (a janela começa no último pregão até N anos antes) e mostram
  o retorno ao ano. Uma duração só aparece se houver ao menos 126 datas de saída (~6 meses). Janelas vizinhas têm
  quase os mesmos dias, então não são experiências independentes. O gráfico tem um ponto a cada 5 pregões; a
  tabela usa todos.
- **Contribuição:** a cada dia, o ganho de cada ativo sobre o patrimônio da véspera, acumulado pela cota; a soma dos ativos
  é o retorno total da carteira. O ganho em R$ inclui os aportes e soma o lucro. A parte do risco é a covariância do
  ativo com a carteira dividida pela variância da carteira (soma 100%).
- **Substituto:** antes da primeira cotação do ativo entram as variações diárias do substituto, encadeadas no
  primeiro preço do ativo. É uma aproximação (um índice, por exemplo, não tem taxa de administração): o app mostra a
  correlação e a diferença de retorno no período em comum, avisa no resultado e sombreia o trecho no gráfico.
- **Retorno real:** retorno ao ano descontado do IPCA médio ao ano. O IPCA é interpolado por dia dentro do mês, e as
  semanas ainda não publicadas entram com a média do período.
- A correlação usa os retornos diários nas datas em comum de cada par; pares com menos de
  60 pregões em comum ficam sem valor. CDI e IPCA ficam de fora, porque quase não variam.
- Na comparação, a janela é a comum a todas as carteiras (a tela avisa qual carteira a limitou),
  todas começam na base 100 e cada uma mantém o próprio rebalanceamento.
- **Aportes:** entram no primeiro pregão de cada período, a partir do período seguinte ao início, e
  são divididos entre os ativos abaixo do peso-alvo na proporção do que falta a cada um. Exigem valor
  inicial em R$. A TIR é a taxa anual que iguala o que foi aportado (nas datas em que entrou) ao
  patrimônio final, como a XIRR do Excel. Com aportes, retorno, volatilidade, Sharpe, drawdown,
  retornos mensais e correlação usam a cota. Na comparação de carteiras, cada uma aplica os próprios
  aportes e as carteiras são comparadas pela cota.

**Dados e cache**

- As cotações ficam em cache SQLite (`DATA_DIR/cache.sqlite`) por até 12 horas, renovado depois de cada
  fechamento. O pregão do dia só entra depois das 18h30 (Brasília); antes disso o preço é parcial.
- Os índices da B3 são baixados ano a ano: anos fechados ficam em cache para sempre e o ano
  corrente é atualizado a cada 12 horas. Ao iniciar, o servidor já baixa os três em segundo
  plano (desligue com `PRE_AQUECER=0`). O histórico começa em 12/2010 no IFIX, 12/2005 no IDIV
  e 08/2005 no SMLL.
- A página não depende de CDN: Plotly e jsPDF são servidos pelo próprio app (`app/static/vendor`).
  A internet só é usada para baixar cotações e índices (e no comentário por IA, se ligado).
- As carteiras salvas ficam em outro arquivo (`DATA_DIR/carteiras.sqlite`), então dá para apagar
  o cache sem perder as carteiras.
- Uma carteira salva com o período igual à janela máxima não grava datas: ao ser aberta depois,
  ela usa a janela atualizada com os dados novos.

## Exemplo

> ⚠️ **Cálculos apenas simulados**, feitos com dados históricos e as premissas acima
> (sem custos, impostos nem lotes). Não são recomendação de compra ou venda de nenhum
> ativo, e rentabilidade passada não garante rentabilidade futura.

Carteira de exemplo com **60% IB5M11** (ETF de títulos públicos atrelados ao IPCA, índice
IMA-B 5) e **40% IVVB11** (ETF de S&P 500), com rebalanceamento trimestral e R$ 10.000 iniciais.
A curva de comprar e segurar aparece junto, e os comparativos são Ibovespa, CDI e IPCA.
Dados de 23/09/2019 a 15/12/2026.

O exemplo usaria o B5P211, mas no Yahoo Finance o preço dele fica congelado de 03/2022 a
01/2026, o que distorce o resultado (o app avisa quando encontra dados assim). Por isso entrou
o IB5M11, que segue um índice da mesma família.

**1. Montando a carteira.** A janela começa em 23/09/2019, limitada pelo IB5M11, o ativo mais novo.

![Entrada da carteira de exemplo (simulação)](docs/img/entrada.png)

**2. Resultado.** Rentabilidade acumulada, drawdown, métricas, retornos mensais, correlação
entre os ativos e alocação inicial e final (simulação).

![Resultado do backtest da carteira de exemplo (simulação)](docs/img/resultado.png)

**3. Tooltip.** Ao passar o mouse, todas as séries naquela data (simulação).

![Tooltip do gráfico na carteira de exemplo (simulação)](docs/img/tooltip.png)

**4. No celular** (simulação).

<img src="docs/img/celular.png" alt="Resultado da carteira de exemplo no celular (simulação)" width="320">

**5. Comparando carteiras.** A carteira do exemplo ao lado de duas outras carteiras ilustrativas
("Ações BR": VALE3, ITUB4 e PETR4 com rebalanceamento anual; "Dividendos": ITSA4 e TAEE11 sem
rebalanceamento), comparadas com Ibovespa e CDI (simulação).

![Escolha das carteiras para comparar (simulação)](docs/img/comparar-escolha.png)

![Resultado da comparação de carteiras (simulação)](docs/img/comparar-resultado.png)

## Qualidade dos dados

O Yahoo Finance às vezes devolve séries com defeito. Um caso conhecido: alguns ETFs de renda
fixa (B5P211, IMAB11) têm o preço congelado por anos e depois um salto. O app verifica cada
ativo da carteira e avisa quando encontra:

- preço idêntico por **15 pregões ou mais** seguidos;
- **pico desfeito**: salto de mais de 25% seguido, no pregão seguinte, de outro de mais de 25% no
  sentido oposto (a assinatura típica de erro na fonte);
- variação isolada de **mais de 35%** em um único dia.

Os limites foram escolhidos para não marcar crises reais: as quedas de 03/2020 (PETR4 −30% num dia,
os dias de circuit breaker) e a de 26/10/2026 passam sem aviso.

O aviso aparece como "⚠ dados suspeitos" ao lado do ticker (passe o mouse para ver os trechos)
e no topo do resultado do backtest. Nem todo aviso é erro da fonte: ativos pouco negociados
(muitos FIIs por volta de 2011, por exemplo) ficam dias sem negócio, e o preço fica parado
de verdade. O aviso não corrige nada, só indica que o resultado pode estar distorcido. Quando
for erro da fonte, vale trocar por um ativo equivalente; quando for falta de liquidez, vale
começar o período mais tarde.

## Dados importados

Ao lado de um ticker que falhou ou tem "dados suspeitos" aparece o link **importar dados**. Ele
abre uma janela para enviar um arquivo **CSV** (separado por `;`, `,`, tab ou `|`) ou **Excel
(.xlsx)** com uma coluna de datas e pelo menos uma de preços. O app:

- encontra sozinho a coluna de datas (`dd/mm/aaaa`, `mm/dd/aaaa`, `aaaa-mm-dd` e variações) e o cabeçalho, mesmo
  em duas linhas com células mescladas, como no histórico do site It Now;
- aceita números no formato brasileiro (`1.234,56`) ou americano (`1,234.56`);
- sugere a coluna de fechamento (pode trocar) e mostra quantos pregões, o primeiro e o último valor.

A série importada fica salva no servidor (`importados.sqlite` na pasta de dados) e **substitui a do
Yahoo** para aquele ticker em todo o app, até ser removida em "Dados importados" na seção da
carteira. O backtest mostra um aviso informando que o ticker usa dados importados.

**Fora do período do arquivo** (antes do início e depois do fim), o app usa as variações diárias do
Yahoo, encadeadas nos preços importados. Assim o arquivo corrige o trecho com defeito (como o preço congelado do B5P211 de
2022 a 2025) sem que o ticker pare na data em que foi baixado; não é preciso reimportar todo mês.

Cuidados:

- **O app não ajusta os preços importados.** Para ETFs de renda fixa que reinvestem os cupons (como
  o B5P211) o preço de fechamento já é o retorno total. Para ações e FIIs que pagam proventos, use
  uma coluna ajustada, se houver; senão o retorno fica subestimado.
- Datas sem preço são ignoradas; nos pregões que faltam vale o último preço, como acontece com o
  Yahoo. A verificação de qualidade também roda nos dados importados.
- Arquivos de até 20 MB; o antigo formato `.xls` não é aceito (salve como `.xlsx` ou CSV).

## Comentário por IA

O botão **"Comentar com IA"** é opcional e usa a **sua própria conta** da Anthropic: o programa
[`claude`](https://code.claude.com) (Claude Code, original e sem modificações) com a sua assinatura, ou a sua
chave de API. Sem nenhuma das duas, fica desligado e o resto do app funciona igual.

**Com a assinatura**, faça o login uma vez no próprio Claude Code e recarregue a página:

- **Docker/CasaOS:** no terminal do container (no CasaOS, pelo menu do app; ou `docker exec -it backtest-b3
  entrar-claude`), rode `entrar-claude`, abra o endereço mostrado, autorize e, se a página der um código, cole no
  terminal. O login fica na pasta de dados e sobrevive às atualizações. `entrar-claude status` confere e
  `entrar-claude sair` desfaz.
- **Windows:** instale o [Claude Code](https://code.claude.com/docs/en/setup) e rode `claude auth login`. Se você já o
  usa nesse computador, não precisa fazer nada.

**Sem terminal**, use uma destas variáveis no servidor:

| Variável | Como funciona | Custo |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | o servidor roda o próprio [Claude Code](https://code.claude.com) (`claude -p`, sem ferramentas) com a sua assinatura do Claude | entra no limite da assinatura |
| `ANTHROPIC_API_KEY` | chama a API da Anthropic pelo SDK oficial | cobrado por uso (bem menos de US$ 0,01 por comentário) |

A assinatura (login ou token) tem prioridade sobre a chave de API, e o token sobre o login. Para gerar o token, rode `claude setup-token` num
computador com o Claude Code instalado, faça o login e copie o token (começa com `sk-ant-oat01-`). A chave
da API se cria em [platform.claude.com](https://platform.claude.com), onde também dá para definir um
limite de gasto mensal.

- **O token e a chave ficam só no servidor.** No CasaOS, preencha a variável nas configurações do app;
  não coloque nenhum dos dois em arquivos do repositório. O navegador nunca os recebe. O token da
  assinatura é usado só pelo Claude Code, nunca direto na API.
- **O que é enviado:** só números agregados do resultado (composição, período, parâmetros, métricas,
  retornos anuais, correlação e avisos), nada de séries diárias nem dados pessoais. Valem os termos da
  conta usada: os da assinatura ou os da API.
- **Cada instalação usa a credencial de quem a instalou.** O projeto não oferece login, não fornece nem
  intermedeia acesso ao Claude. Use a assinatura só para o seu uso pessoal; para atender outras pessoas, use uma
  chave de API. Veja os [termos do Claude Code](https://code.claude.com/docs/en/legal-and-compliance).
- **Sem vínculo com a Anthropic:** este é um projeto independente, não oficial nem endossado por ela.
- **Cache:** o mesmo resultado reaproveita o comentário salvo (sem novo uso da assinatura nem custo);
  "gerar de novo" força uma nova geração.
- **Conteúdo:** dois ou três parágrafos sobre pontos fortes e fracos; o modelo é instruído a não fazer
  recomendação de compra ou venda nem previsões, e a tela avisa que o texto é gerado por IA e pode
  conter erros.

## Rodando localmente

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest                    # testes
cd app && ../.venv/bin/python server.py       # http://localhost:8000
```

## Docker

```bash
docker build -t backtest-b3 .
docker run --rm -p 8000:8000 -v "$PWD/data:/data" backtest-b3
```

### Docker Compose

Para qualquer host com Docker, usando a imagem pública do GHCR (não precisa de `docker login`):

```yaml
services:
  backtest-b3:
    image: ghcr.io/ggaspari/backtest-b3:latest
    # ou, para construir a partir do código: build: .
    container_name: backtest-b3
    restart: unless-stopped
    ports:
      - "8086:8000"            # host:container
    environment:
      TZ: America/Sao_Paulo
      PUID: "1000"             # dono dos arquivos em ./data
      PGID: "1000"
      # YAHOO_TIMEOUT: "45"    # segundos por download no Yahoo
      # YAHOO_PARALELO: "3"    # downloads simultâneos no Yahoo
      # PRE_AQUECER: "0"       # não baixar os índices da B3 ao iniciar
      # CLAUDE_CODE_OAUTH_TOKEN: "sk-ant-oat01-..."  # opcional: "Comentar com IA" pela assinatura
      # ANTHROPIC_API_KEY: "sk-ant-..."              # ou pela API, cobrada por uso
    volumes:
      - ./data:/data           # cache de cotações e carteiras salvas
    mem_limit: 1g
```

```bash
docker compose up -d                          # sobe em http://localhost:8086
docker compose pull && docker compose up -d   # atualiza para a imagem mais nova
```

| Variável | Padrão | Para que serve |
|---|---|---|
| `PORT` | `8000` | porta interna do servidor |
| `PUID` / `PGID` | `1000` | usuário que roda o servidor e é dono de `/data` |
| `DATA_DIR` | `/data` | pasta do cache de cotações e das carteiras salvas |
| `YAHOO_TIMEOUT` | `45` | limite de tempo, em segundos, de cada download no Yahoo |
| `YAHOO_PARALELO` | `3` | máximo de downloads simultâneos no Yahoo |
| `PRE_AQUECER` | `1` | baixar os índices da B3 em segundo plano ao iniciar (`0` desliga) |
| `CLAUDE_CODE_OAUTH_TOKEN` | — | token da assinatura do Claude (`claude setup-token`) para o "Comentar com IA" |
| `ANTHROPIC_API_KEY` | — | chave da API da Anthropic, alternativa ao token (cobrada por uso) |
| `COMENTARIO_MODELO` | `claude-haiku-5-5` | modelo do comentário pela API |
| `COMENTARIO_MODELO_CLAUDE_CODE` | `haiku` | modelo do comentário pelo Claude Code (alias do Haiku atual) |
| `TZ` | — | fuso horário dos logs |

O container inicia como root só para passar `/data` para `PUID:PGID` e então roda o servidor
sem privilégios.

## Instalando no CasaOS

A cada push na `main`, o GitHub Actions publica `ghcr.io/ggaspari/backtest-b3:latest`
(amd64 e arm64). A imagem é pública, sem necessidade de login para baixar.

1. No CasaOS: **+** → **Install a customized app** → **Import**, cole
   [`casaos/docker-compose.yml`](casaos/docker-compose.yml) e confirme.
2. Acesse `http://<ip-do-casaos>:8086`.
3. Para atualizar, abra as configurações do app e salve sem mudar nada: o container é
   recriado e baixa a imagem nova (`pull_policy: always`). A versão aparece no rodapé da página.

O cache e as carteiras salvas ficam em `/DATA/AppData/backtest-b3/data`. Para backup, copie
`carteiras.sqlite` ou use o botão **Exportar** da tela.

## API

- `GET /healthz`: verificação de saúde e versão.
- `GET /api/opcoes`: comparativos e tipos de rebalanceamento disponíveis.
- `GET /api/validar?ticker=PETR4`: se o ticker tem dados, desde quando e se há dados suspeitos.
- `POST /api/janela` `{"tickers": [...], "substitutos": {"NSDV11": "IDIV"}}`: janela máxima em comum e o ativo que a limita.
- `GET /api/substituto?ticker=NSDV11&substituto=IDIV`: até onde o substituto prolonga o ativo e a semelhança entre os dois.
- `POST /api/backtest`: simulação completa (veja `PedidoBacktest` em `app/server.py`).
- `POST /api/comparar` `{"carteiras": [{"nome": "...", "ativos": [...], "rebalanceamento": "..."}, ...]}`:
  de 2 a 5 carteiras na janela comum (veja `PedidoComparacao` em `app/server.py`).
- `GET /api/carteiras` (lista), `POST /api/carteiras` `{"nome": "...", "dados": {...}}` e
  `GET`/`PUT`/`DELETE /api/carteiras/{id}`: carteiras salvas (veja `DadosCarteira` em
  `app/carteiras.py`).
- `POST /api/comentario` `{"resumo": {...}, "refazer": false}`: comentário por IA sobre um resumo
  numérico do resultado (503 se não houver login no Claude Code, `CLAUDE_CODE_OAUTH_TOKEN` nem `ANTHROPIC_API_KEY`).
- `POST /api/importacao/analisar?nome=arquivo.xlsx` (corpo: o arquivo, bruto): analisa um CSV/XLSX e
  devolve um `token`, a coluna de datas e as colunas numéricas com a sugerida; depois
  `POST /api/importacao/confirmar` `{"token": "...", "ticker": "B5P211", "coluna": 4}` salva a série.
  `GET /api/importados` lista e `DELETE /api/importados/{ticker}` remove.
- `GET /api/carteiras/exportar` e `POST /api/carteiras/importar`: backup em JSON. Na importação,
  um nome repetido ganha o sufixo " (2)" em vez de sobrescrever.

## Licença

[MIT](LICENSE). A licença cobre o código deste projeto. As bibliotecas em `app/static/vendor` têm as próprias
licenças (também MIT, em `LICENCAS.txt`), e o Claude Code, usado no comentário por IA, segue os termos da Anthropic.
Os dados de mercado pertencem às respectivas fontes.
