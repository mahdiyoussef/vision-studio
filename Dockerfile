# syntax=docker/dockerfile:1
FROM python:3.11-slim-bookworm AS runtime-base

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libsm6 libxext6 libxrender1 libgl1 \
    && rm -rf /var/lib/apt/lists/*

FROM runtime-base AS python-build
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/pip pip install '.[serve]'

FROM python-build AS edge-build
RUN --mount=type=cache,target=/root/.cache/pip pip install '.[serve,cameras,azure,gpu]'

FROM runtime-base AS app-runtime
WORKDIR /app
RUN useradd --create-home --uid 10001 visionstudio \
    && install -d -o visionstudio -g visionstudio /app/data
ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1
USER visionstudio
EXPOSE 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "4", "vision_studio.presentation.api.app:create_app()"]

FROM app-runtime AS release
COPY --from=python-build /opt/venv /opt/venv

# Keep the full runtime available to the existing edge Compose build.
FROM app-runtime AS edge
COPY --from=edge-build /opt/venv /opt/venv
