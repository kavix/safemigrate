FROM python:3.12-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY scripts/railway-start.sh ./scripts/railway-start.sh

RUN uv sync --frozen --no-dev && chmod +x ./scripts/railway-start.sh

EXPOSE 8000 8001 8002 8003

CMD ["sh", "/app/scripts/railway-start.sh"]
