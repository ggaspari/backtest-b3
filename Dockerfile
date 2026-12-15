FROM python:3.12-slim

ARG APP_VERSION=dev
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PORT=8000 DATA_DIR=/data PUID=1000 PGID=1000 APP_VERSION=${APP_VERSION}

WORKDIR /app
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY app/ /app/

# o container inicia como root só para ajustar o dono de /data (pasta montada pelo
# CasaOS costuma nascer como root); o servidor troca para PUID:PGID antes de subir
RUN useradd --no-create-home --uid 1000 appuser && mkdir -p /data
VOLUME /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz',timeout=4)" || exit 1
CMD ["python", "server.py"]
