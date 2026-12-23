FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ backend/
COPY templates/ templates/
COPY --from=web /web/dist frontend/dist
RUN useradd -m app && mkdir data && chown app data
USER app
VOLUME /app/data
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn --app-dir backend --factory campus.api.app:server --host 0.0.0.0 --port ${PORT:-8000} --log-level warning"]
