# Knowledge assistant service image.
# Build: docker build -t meridian-knowledge .
FROM python:3.12-slim

# uv binary copied from its official image (pinned, so builds are repeatable)
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# 1) Dependencies first: this layer is cached until pyproject.toml/uv.lock change,
#    so editing code doesn't reinstall everything.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# 2) Then only the code and prompts the service needs (no tests, docs, data).
COPY services/ services/
COPY agents/prompts/ agents/prompts/

# Don't run as root: if the app is ever compromised, the attacker isn't root.
RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8000
CMD ["uvicorn", "services.knowledge.app:app", "--host", "0.0.0.0", "--port", "8000"]
