# Perchas Colombia AI — imagen para el modo servidor (Etapa 3, ADR-028).
# Panel y API en el MISMO origen (la cookie de sesión es SameSite=Strict y el CSRF exige Origin).
#
#   docker build -t perchas .
#   docker run -p 8080:8080 -v perchas-datos:/data \
#     -e PERCHAS_URL_PUBLICA=https://panel.ejemplo.co -e PERCHAS_CLAVE_MAESTRA=... perchas
#
# Guía completa: docs/entrega/Despliegue en servidor.md

# ---------------------------------------------------------------- panel (React)
FROM node:22-bookworm-slim AS panel
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------- backend (FastAPI)
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PERCHAS_MODO=servidor \
    PERCHAS_DATA_DIR=/data \
    PERCHAS_PANEL_DIR=/app/panel

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 perchas \
    && mkdir -p /data \
    && chown perchas:perchas /data \
    && chmod 700 /data

WORKDIR /app/backend
COPY backend/requirements.txt ./
# --no-deps: requirements.txt se generó en Windows y ya fija TODAS las dependencias con hash;
# keyring pide SecretStorage solo en Linux y el modo servidor no usa keyring (secretos.bin).
RUN pip install --no-cache-dir --require-hashes --no-deps -r requirements.txt
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini backend/pyproject.toml ./
COPY --from=panel /src/frontend/dist /app/panel
COPY deploy/entrypoint.sh /app/entrypoint.sh
RUN chmod 755 /app/entrypoint.sh

# /data es el disco persistente: en Railway se monta con un Railway Volume (la instrucción
# VOLUME de Docker no se admite allí); con docker run se monta con -v perchas-datos:/data.
EXPOSE 8080
# Arranca como root solo para ajustar el volumen; entrypoint.sh baja a «perchas» (uid 10001).
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.parse,urllib.request as u; h=urllib.parse.urlsplit(os.environ['PERCHAS_URL_PUBLICA']).netloc; u.urlopen(u.Request('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/api/health', headers={'Host': h}), timeout=4)" || exit 1
ENTRYPOINT ["/app/entrypoint.sh"]
