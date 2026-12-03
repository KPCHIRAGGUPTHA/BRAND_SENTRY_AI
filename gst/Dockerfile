# Notice Shield — production image (one service: API + built web app, same origin).
# Build from the repo root:  docker build -f gst/Dockerfile -t notice-shield .

# --- 1. build the web app ---------------------------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY gst/web/package.json gst/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY gst/web/ ./
RUN npm run build

# --- 2. runtime -------------------------------------------------------------------------------------------------
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app GST_ENV=production PORT=8000
# DejaVu has the rupee sign (₹) for the PDF summary.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY gst/requirements.txt gst/requirements.txt
RUN pip install --no-cache-dir -r gst/requirements.txt
COPY gst/ gst/
COPY rules_corpus/ rules_corpus/
COPY --from=web /web/dist gst/web/dist
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS "http://localhost:${PORT}/api/v1/health" || exit 1
# Migrations run inside the app at startup (single instance). Render terminates TLS and forwards to $PORT.
CMD ["sh", "-c", "exec uvicorn gst.api.app:app_factory --factory --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
