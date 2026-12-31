# The interface is the same for every kind of processor, so it is built only once.
FROM --platform=$BUILDPLATFORM node:26-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /src
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY backend/pyproject.toml ./
COPY backend/moneander ./moneander
COPY --from=web /src/backend/moneander/static ./moneander/static
RUN pip install --no-cache-dir --disable-pip-version-check --no-deps . \
 && rm -rf /src/* \
 && useradd --uid 1000 --no-create-home moneander \
 && install -d -o moneander -g moneander -m 700 /data /config /backups
ENV MONEANDER_DATA_DIR=/data MONEANDER_CONFIG_DIR=/config PYTHONUNBUFFERED=1
WORKDIR /data
USER moneander
VOLUME ["/data", "/config"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/api/status', timeout=4)"]
# Exactly one worker: running fetches and logins live in memory.
CMD ["uvicorn", "moneander.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
