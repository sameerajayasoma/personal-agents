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
USER 10001:10001
ENV PYTHONUNBUFFERED=1
EXPOSE 7999
ENTRYPOINT ["/app/.venv/bin/comfyui-image-mcp"]
# Inside a container, the default of 127.0.0.1 can't be reached from outside.
CMD ["--host", "0.0.0.0"]
