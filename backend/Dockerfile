# syntax=docker/dockerfile:1.7
#
# Backend image: FastAPI + Docling.
#
# Docling brings PyTorch with it, so this image is large (several GB). The
# dependency layer is cached separately from the source, so editing app code
# rebuilds in seconds.

# --- build: resolve and install dependencies into /app/.venv --------------
FROM python:3.12-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.11.14 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first — this layer only changes when the lockfile does.
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


# --- runtime -------------------------------------------------------------
FROM python:3.12-slim AS runtime

# libgl/glib: OpenCV, used by Docling's layout model. curl: the healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 1000 app \
    && mkdir -p /data/reports /cache \
    && chown -R app:app /data /cache

WORKDIR /app
COPY --from=build --chown=app:app /app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    # Settings resolve data paths from the repo root, which is / in here.
    DATA_DIR=/data \
    REPORTS_DIR=/data/reports \
    # Docling downloads its layout models on first use; keep them in a volume.
    HF_HOME=/cache/huggingface \
    # Docling's layout model calls torch.compile, which on Linux JIT-compiles
    # C++ and fails without g++ ("InvalidCxxCompiler"). Eager mode is fine for
    # inference and keeps a compiler toolchain out of the image.
    TORCHDYNAMO_DISABLE=1

USER app
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
    CMD curl -fsS http://localhost:8000/api/health/live || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
