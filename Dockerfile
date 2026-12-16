# VizIntel for WizarD: one container serves the React UI and the Python API on port 8000.
# Stage 1 builds the UI; stage 2 runs the server as a non-root user. GET /health returns 200.

FROM node:22-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 PORT=8000
WORKDIR /app
COPY requirements.txt requirements-foundry.txt ./
RUN python -m pip install -r requirements-foundry.txt
COPY tri ./tri
COPY --from=ui /ui/dist ./frontend/dist
RUN useradd --create-home --uid 10001 vizintel && mkdir -p /app/data && chown vizintel:vizintel /app/data
USER vizintel
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health', timeout=4)"
CMD ["python", "-m", "tri.web", "--reports", "/app/data"]
