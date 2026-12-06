
# Etapa base
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 --create-home appuser

COPY config.py cliente_local.py cliente_cloud.py \
     cliente_detector.py sincronizacion.py reintentos.py \
     heartbeat.py main.py ./

# Etapa de pruebas
FROM base AS pruebas

COPY tests/ ./tests/

USER appuser

RUN python -m unittest discover -s tests -v

# Etapa de ejecucion
FROM base AS runtime

USER appuser

CMD ["python", "main.py"]
