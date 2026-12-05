FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.10.0 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY README.md ./
COPY src ./src
COPY config ./config
RUN uv sync --frozen --no-dev

RUN useradd --create-home app && mkdir -p call_records tts_cache && chown app call_records tts_cache
USER app

EXPOSE 7860
CMD ["python", "-m", "loba.bot", "--host", "0.0.0.0", "--port", "7860"]
