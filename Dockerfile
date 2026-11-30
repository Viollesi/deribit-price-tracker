FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends redis-server supervisor \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home tracker
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-test.txt
COPY tracker/ tracker/
COPY migrations/ migrations/
COPY tests/ tests/
COPY alembic.ini supervisord.conf ./
USER tracker
CMD ["sh", "-ec", "alembic upgrade head && echo 'Миграции применены' && exec supervisord -c /app/supervisord.conf"]
