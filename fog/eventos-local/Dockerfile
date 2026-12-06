FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 --create-home appuser

COPY main.py outbox.py panel.py alarma.py config.py mqtt_listener.py ./
COPY static/ ./static/

RUN mkdir -p /app/data \
    && chown appuser:appuser /app/data


# Etapa de pruebas
FROM base AS pruebas

COPY requirements-dev.txt .

RUN pip install --no-cache-dir -r requirements-dev.txt

COPY tests/ ./tests/

USER appuser

RUN python -m unittest discover -s tests -v


# Etapa de ejecución
FROM base AS runtime

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).close()"

CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
