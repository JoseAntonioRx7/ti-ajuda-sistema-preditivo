# Imagem da API (FastAPI + Alembic). Usada pelos serviços "migrate" e "api" de deploy/compose.yml.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app

WORKDIR /app

# Dependências primeiro (camada reaproveitada enquanto o lock não muda), nas versões exatas.
COPY requirements.lock ./
RUN pip install -r requirements.lock

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

# Nunca como root.
RUN useradd --system --uid 10001 --no-create-home tiajuda
USER tiajuda

EXPOSE 8000
# Atrás do Caddy (única porta pública): confia nos cabeçalhos X-Forwarded-* dele.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]
