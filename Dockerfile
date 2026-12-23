# Node vem da imagem oficial (o nodejs/npm do Debian puxa centenas de dependências)
FROM node:22-slim AS node

FROM python:3.12-slim

# Node + Claude Code: o comentário por IA pode rodar `claude -p` com a assinatura do
# usuário (login com `entrar-claude` ou CLAUDE_CODE_OAUTH_TOKEN). Sem isso, nada disso é usado.
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && npm install -g @anthropic-ai/claude-code \
    && npm cache clean --force

ARG APP_VERSION=dev
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PORT=8000 DATA_DIR=/data PUID=1000 PGID=1000 APP_VERSION=${APP_VERSION} \
    DISABLE_AUTOUPDATER=1

WORKDIR /app
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY app/ /app/
COPY --chmod=755 docker/entrar-claude /usr/local/bin/entrar-claude

# o container inicia como root só para ajustar o dono de /data (pasta montada pelo
# CasaOS costuma nascer como root); o servidor troca para PUID:PGID antes de subir
RUN useradd --no-create-home --uid 1000 appuser && mkdir -p /data
VOLUME /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz',timeout=4)" || exit 1
CMD ["python", "server.py"]
