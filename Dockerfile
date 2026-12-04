FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN addgroup --system gateshield && adduser --system --ingroup gateshield gateshield

COPY pyproject.toml README.md alembic.ini ./
COPY alembic ./alembic
COPY src ./src

RUN pip install --upgrade pip && pip install .

USER gateshield

EXPOSE 8000

CMD ["uvicorn", "gateshield.main:app", "--host", "0.0.0.0", "--port", "8000"]
