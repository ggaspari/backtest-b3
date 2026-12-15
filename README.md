# Backtest B3

Backtest de carteiras de ações e FIIs da B3 com interface web.

- Carteira por **pesos (%)**, com valor inicial opcional, ou por **aporte em R$** por ativo (os pesos são calculados).
- **Janela automática**: o início é limitado pelo ativo com histórico mais curto, e a tela mostra qual é ele.
- **Rebalanceamento**: comprar e segurar, mensal, trimestral, semestral ou anual (dá para ver as duas curvas juntas).
- **Comparativos**: Ibovespa, CDI, IPCA e os índices oficiais da B3 IFIX, IDIV e SMLL. Se a B3 não
  responder, estes três são aproximados pelos ETFs que os replicam (XFIX11, DIVO11, SMAL11).
- **Métricas**: retorno total, ao ano, volatilidade, Sharpe (sobre o CDI) e drawdown máximo.
- **Drawdown**: painel abaixo do gráfico com a queda desde o último pico em cada data (o zoom vale para os dois).
- **Retornos mensais**: mapa de calor ano × mês, com o total de cada ano, para a carteira ou qualquer comparativo.
- **Correlação entre ativos**: matriz dos retornos diários no período, opcionalmente com os comparativos.
- **Carteiras salvas no servidor**: salvar, abrir, renomear (salvar como) e excluir, com exportação e
  importação em JSON. O app é monousuário: todos que acessam veem a mesma lista.

## Fontes e premissas

| Série | Fonte |
|---|---|
| Ações, FIIs, ETFs, Ibovespa | Yahoo Finance (`yfinance`), preço ajustado por proventos e desdobramentos |
| IFIX, IDIV, SMLL | B3, estatísticas históricas dos índices (fechamento diário). Reserva: ETFs XFIX11, DIVO11, SMAL11 no Yahoo |
| CDI | Banco Central, SGS série 12 |
| IPCA | Banco Central, SGS série 433 |

- Proventos reinvestidos no próprio ativo (via preço ajustado). O JCP entra pelo valor bruto.
- Frações de ação permitidas, sem custos de corretagem nem impostos.
- Um comparativo que começa depois da carteira não encurta o backtest: a linha dele começa
  na data em que passa a existir, partindo do valor da carteira naquele dia.
- Os índices da B3 são baixados ano a ano: anos fechados ficam em cache para sempre e o ano
  corrente é atualizado a cada 12 horas. Ao subir, o servidor já baixa os três em segundo plano
  (desligue com `PRE_AQUECER=0`). O IFIX começa em 12/2010, o IDIV em 12/2005 e o SMLL em 08/2005.
- As séries ficam em cache SQLite (`DATA_DIR/cache.sqlite`) por 12 horas. As carteiras salvas ficam
  em outro arquivo (`DATA_DIR/carteiras.sqlite`), então dá para apagar o cache sem perder as carteiras.
- Carteira salva com o período igual à janela máxima não grava datas: ao abrir depois, ela usa
  a janela atualizada com os dados novos.

## Exemplo

> ⚠️ **Cálculos apenas simulados**, feitos com dados históricos e as premissas acima
> (sem custos, impostos nem lotes). Não são recomendação de compra ou venda de nenhum
> ativo, e rentabilidade passada não garante rentabilidade futura.

Carteira de exemplo com **60% IB5M11** (ETF de títulos públicos atrelados ao IPCA, índice
IMA-B 5) e **40% IVVB11** (ETF de S&P 500), rebalanceamento trimestral, R$ 10.000 iniciais,
comparada com Ibovespa, CDI e IPCA. Dados de 23/09/2019 a 15/12/2026.

O exemplo usaria o B5P211, mas no Yahoo Finance o preço dele fica congelado de 03/2022 a
01/2026, o que distorce o resultado (o app agora avisa quando encontra dados assim, veja
[Qualidade dos dados](#qualidade-dos-dados)). Por isso entrou o IB5M11, da mesma família de índice.

**1. Montando a carteira.** A janela começa em 23/09/2019, limitada pelo IB5M11, o ativo mais novo.

![Entrada da carteira de exemplo (simulação)](docs/img/entrada.png)

**2. Resultado.** Rentabilidade acumulada, drawdown, métricas, retornos mensais, correlação entre os ativos e alocação inicial e final (simulação).

![Resultado do backtest da carteira de exemplo (simulação)](docs/img/resultado.png)

**3. Tooltip.** Ao passar o mouse, todas as séries naquela data (simulação).

![Tooltip do gráfico na carteira de exemplo (simulação)](docs/img/tooltip.png)

**4. No celular** (simulação).

<img src="docs/img/celular.png" alt="Resultado da carteira de exemplo no celular (simulação)" width="320">

## Qualidade dos dados

O Yahoo Finance às vezes devolve séries com defeito. Um caso conhecido: alguns ETFs de renda
fixa (B5P211, IMAB11) têm o preço congelado por anos e depois um salto. O app verifica cada
ativo e avisa quando encontra:

- preço idêntico por **15 pregões ou mais** seguidos;
- variação de **mais de 25%** em um único dia.

O aviso aparece como "⚠ dados suspeitos" ao lado do ticker (passe o mouse para ver os trechos)
e no topo do resultado do backtest. Nem todo aviso é erro da fonte: ativos pouco negociados
(muitos FIIs por volta de 2011, por exemplo) ficam dias sem negócio, e o preço fica parado de verdade.
O aviso não corrige nada: indica que o resultado pode estar distorcido. Quando for erro da fonte,
vale trocar por um ativo equivalente; quando for falta de liquidez, vale começar o período mais tarde.

## Rodando localmente

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cd app && ../.venv/bin/python server.py      # http://localhost:8000
../.venv/bin/python -m pytest ..             # testes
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
      PUID: "1000"             # dono dos arquivos de cache no host
      PGID: "1000"
      # YAHOO_TIMEOUT: "45"    # segundos por download no Yahoo
      # YAHOO_PARALELO: "3"    # downloads simultâneos
    volumes:
      - ./data:/data           # cache SQLite das cotações
    mem_limit: 512m
```

```bash
docker compose up -d                          # sobe em http://localhost:8086
docker compose pull && docker compose up -d   # atualiza para a imagem mais nova
```

| Variável | Padrão | Para que serve |
|---|---|---|
| `PORT` | `8000` | porta interna do servidor |
| `PUID` / `PGID` | `1000` | usuário que roda o servidor e é dono de `/data` |
| `DATA_DIR` | `/data` | pasta do cache |
| `YAHOO_TIMEOUT` | `45` | limite de tempo, em segundos, de cada download no Yahoo |
| `YAHOO_PARALELO` | `3` | máximo de downloads simultâneos |
| `PRE_AQUECER` | `1` | baixar os índices da B3 em segundo plano ao iniciar (`0` desliga) |
| `TZ` | — | fuso horário dos logs |

## Instalando no CasaOS

A cada push na `main`, o GitHub Actions publica `ghcr.io/ggaspari/backtest-b3:latest`
(amd64 e arm64). A imagem é pública, mas o código continua privado.

1. No CasaOS: **+** → **Install a customized app** → **Import**, cole
   [`casaos/docker-compose.yml`](casaos/docker-compose.yml) e confirme.
2. Acesse `http://<ip-do-casaos>:8086`.
3. Para atualizar, abra as configurações do app e salve sem mudar nada: o container é
   recriado e baixa a imagem nova (`pull_policy: always`).

O cache e as carteiras salvas ficam em `/DATA/AppData/backtest-b3/data` (para backup, basta copiar `carteiras.sqlite` ou usar o botão Exportar). O container inicia como root só para
passar essa pasta para `PUID:PGID` (padrão 1000:1000) e então roda o servidor sem privilégios.

## API

- `GET /api/validar?ticker=PETR4`: o ticker existe? Desde quando tem dados?
- `POST /api/janela` `{"tickers": [...]}`: janela máxima em comum e o ativo que a limita.
- `POST /api/backtest`: simulação completa (veja `PedidoBacktest` em `app/server.py`).
- `GET /api/carteiras` (lista), `GET/PUT/DELETE /api/carteiras/{id}`, `POST /api/carteiras`
  `{"nome": "...", "dados": {...}}`: carteiras salvas (veja `DadosCarteira` em `app/carteiras.py`).
- `GET /api/carteiras/exportar` e `POST /api/carteiras/importar`: backup em JSON. Na importação,
  nome repetido ganha sufixo " (2)" em vez de sobrescrever.
