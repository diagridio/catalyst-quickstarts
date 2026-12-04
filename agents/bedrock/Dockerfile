FROM python:3.13-slim

# Pinned, so every build installs with the same uv.
COPY --from=ghcr.io/astral-sh/uv:0.12.21 /uv /uvx /bin/

WORKDIR /app

# Install the locked dependencies into /app/.venv.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY main.py chat.html ./

# AgentCore Runtime calls the container on port 8080.
EXPOSE 8080

# Run the agent as a user without root privileges.
RUN useradd --uid 1000 --no-create-home app
USER app

CMD ["/app/.venv/bin/python", "main.py"]
