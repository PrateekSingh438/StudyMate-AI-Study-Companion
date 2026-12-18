FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
WORKDIR /app
ENV PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=6 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-linux.lock .
RUN --mount=type=cache,target=/root/.cache/pip pip install --require-hashes -r requirements-linux.lock && pip check
ENV HF_HUB_CACHE=/opt/models TIKTOKEN_CACHE_DIR=/opt/tokenizers HF_HUB_OFFLINE=1 \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
COPY model-sha256.txt cache_models.py ./
RUN --mount=type=bind,target=/context python cache_models.py
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .
ENV PORT=8000 HOME=/tmp UPLOAD_DIR=/tmp/uploads
RUN mkdir -p /app/uploads && chown 10001:10001 /app/uploads
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --workers 1 --timeout-graceful-shutdown 25 --no-access-log --host 0.0.0.0 --port ${PORT:-8000}"]
