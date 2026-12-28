FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM docker.io/library/python:3.12-slim-bookworm
COPY --from=build /app/.venv /app/.venv
# A number, because Kubernetes can't check runAsNonRoot against a name.
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
WORKDIR /data
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["/app/.venv/bin/gh-digest"]
CMD ["--config", "/etc/gh-digest/config.toml", "--state", "/data/state.json"]
