FROM node:24-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.15-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/README.md backend/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --frozen --no-dev
COPY --from=frontend /app/frontend/dist /app/frontend/dist
ENV DOWNLOAD_ROOT=/downloads DATA_DIR=/data STATIC_DIR=/app/frontend/dist HOST=0.0.0.0 PORT=8000 UV_PYTHON_DOWNLOADS=never XDG_CACHE_HOME=/tmp/cache
VOLUME ["/downloads", "/data"]
EXPOSE 8000
CMD ["/app/backend/.venv/bin/webytdlp"]
