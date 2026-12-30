# One service: builds the React page, then serves it together with the FastAPI backend.
# Railway finds this file by itself. No secret is needed, or accepted, at build time.
FROM node:24-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm test && npm run build

FROM python:3.14-slim
# DEMO_MODE is on by default here: the app has no login, so it must not be public without those limits.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DEMO_MODE=1
WORKDIR /app
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY backend/ backend/
COPY --from=frontend /app/frontend/dist frontend/dist
# One worker only: live streams, rate limits and running investigations are kept in memory.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-server-header --timeout-graceful-shutdown 20"]
