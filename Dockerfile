FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund && npm cache clean --force
COPY frontend/ ./
RUN npm test && npm run build

FROM python:3.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/constraints.txt ./
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt -c constraints.txt && pip check
COPY backend/ ./backend/
COPY --from=frontend /build/dist ./dist/
EXPOSE 3000
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "3000", "--ws-max-size", "2400000", "--ws-max-queue", "2", "--no-access-log"]
