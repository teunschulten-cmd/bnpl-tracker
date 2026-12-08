FROM ghcr.io/astral-sh/uv:0.12.9-python3.14-trixie-slim

WORKDIR /app

# Dependencies first, so Docker reuses this layer when only the code changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Then the code.
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev

# Don't run as root.
RUN useradd --create-home bnpl
USER bnpl

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "bnpl.api:app", "--host", "0.0.0.0", "--port", "8000"]