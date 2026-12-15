# Backtest B3

Backtest de carteiras de ações e FIIs da B3 com interface web.

- Carteira por **pesos (%)**, com valor inicial opcional, ou por **aporte em R$** por ativo (os pesos são calculados).
- **Janela automática**: o início é limitado pelo ativo com histórico mais curto, e a tela mostra qual é ele.
- **Rebalanceamento**: comprar e segurar, mensal, trimestral, semestral ou anual (dá para ver as duas curvas juntas).
- **Comparativos**: Ibovespa, CDI, IPCA e, de forma aproximada pelos ETFs, IFIX (XFIX11), IDIV (DIVO11) e SMLL (SMAL11).
- **Métricas**: retorno total, ao ano, volatilidade, Sharpe (sobre o CDI) e queda máxima.

## Fontes e premissas

| Série | Fonte |
|---|---|
| Ações, FIIs, ETFs, Ibovespa | Yahoo Finance (`yfinance`), preço ajustado por proventos e desdobramentos |
| CDI | Banco Central, SGS série 12 |
| IPCA | Banco Central, SGS série 433 |

- Proventos reinvestidos no próprio ativo (via preço ajustado). O JCP entra pelo valor bruto.
- Frações de ação permitidas, sem custos de corretagem nem impostos.
- Um comparativo que começa depois da carteira não encurta o backtest: a linha dele começa
  na data em que passa a existir, partindo do valor da carteira naquele dia.
- As séries ficam em cache SQLite (`DATA_DIR`) por 12 horas.

## Exemplo

> ⚠️ **Cálculos apenas simulados**, feitos com dados históricos e as premissas acima
> (sem custos, impostos nem lotes). Não são recomendação de investimento, e rentabilidade
> passada não garante rentabilidade futura.

Carteira de exemplo com 25% em cada ativo: **VALE3**, **KLBN11**, **IVVB11** e **LFTS11**,
rebalanceamento trimestral, R$ 10.000 iniciais, comparada com Ibovespa, CDI e IPCA.
Dados até 15/12/2026. O exemplo original pedia VALE5, mas as preferenciais da Vale foram
convertidas em ordinárias em 2017, então entrou a VALE3.

**1. Montando a carteira.** A janela começa em 08/11/2022, limitada pelo LFTS11, o ativo mais novo.

![Entrada da carteira de exemplo (simulação)](docs/img/entrada.png)

**2. Resultado.** Rentabilidade acumulada, métricas e alocação inicial e final (simulação).

![Resultado do backtest da carteira de exemplo (simulação)](docs/img/resultado.png)

**3. Tooltip.** Ao passar o mouse, todas as séries naquela data (simulação).

![Tooltip do gráfico na carteira de exemplo (simulação)](docs/img/tooltip.png)

**4. No celular** (simulação).

<img src="docs/img/celular.png" alt="Resultado da carteira de exemplo no celular (simulação)" width="320">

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
| `TZ` | — | fuso horário dos logs |

## Instalando no CasaOS

A cada push na `main`, o GitHub Actions publica `ghcr.io/ggaspari/backtest-b3:latest`
(amd64 e arm64). A imagem é pública, mas o código continua privado.

1. No CasaOS: **+** → **Install a customized app** → **Import**, cole
   [`casaos/docker-compose.yml`](casaos/docker-compose.yml) e confirme.
2. Acesse `http://<ip-do-casaos>:8086`.
3. Para atualizar, abra as configurações do app e salve sem mudar nada: o container é
   recriado e baixa a imagem nova (`pull_policy: always`).

O cache fica em `/DATA/AppData/backtest-b3/data`. O container inicia como root só para
passar essa pasta para `PUID:PGID` (padrão 1000:1000) e então roda o servidor sem privilégios.

## API

- `GET /api/validar?ticker=PETR4`: o ticker existe? Desde quando tem dados?
- `POST /api/janela` `{"tickers": [...]}`: janela máxima em comum e o ativo que a limita.
- `POST /api/backtest`: simulação completa (veja `PedidoBacktest` em `app/server.py`).
