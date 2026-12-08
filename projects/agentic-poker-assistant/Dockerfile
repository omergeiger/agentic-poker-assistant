# Poker study assistant - container image for the iteration-2 cloud plan (docs/DEPLOY_CLOUD_PLAN.md).
# Build (local only, never pushed in iteration 1):  docker build -t poker-assistant:local .
# Run:  docker run --rm -p 8787:8787 -e ANTHROPIC_API_KEY -v psa-data:/data poker-assistant:local
#   (-e ANTHROPIC_API_KEY with no value forwards it from your shell; the key is never baked into the image, D4/D9.)
# Mock mode, no key:  docker run --rm -p 8787:8787 -e PSA_LLM=mock poker-assistant:local

# ---- stage 1: compile the C equity helper and install pinned Python dependencies -------------------------------
FROM python:3.13-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
# pytest is a dev dependency; the runtime image does not need it.
RUN grep -v '^pytest' requirements.txt > requirements.runtime.txt \
    && python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.runtime.txt
COPY src ./src
COPY scripts/build_native.py ./scripts/build_native.py
RUN /opt/venv/bin/python scripts/build_native.py

# ---- stage 2: slim runtime, non-root, no secrets -----------------------------------------------------------------
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    PATH=/opt/venv/bin:$PATH \
    PSA_HOST=0.0.0.0 \
    PSA_PORT=8787 \
    PSA_MEMORY_BACKEND=file \
    PSA_MEMORY_FILE=/data/memory/memory.jsonl \
    PSA_TRACE_DIR=/data/traces \
    PSA_LOG_LEVEL=INFO
# Optional overrides at run time (no defaults baked here, so config/default.yaml stays the single source):
#   PSA_MODEL, PSA_LIVE_PLAY_POLICY (warn|refuse), PSA_LLM (mock|live), PSA_COST_CAP.
# ANTHROPIC_API_KEY is deliberately NOT declared: inject it from the platform secret store at run time only.

RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin psa \
    && mkdir -p /app /data/memory /data/traces \
    && chown -R psa:psa /data
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY --from=build --chown=root:root /app/data/bin ./data/bin
COPY config ./config
COPY src ./src
COPY data/tables ./data/tables
COPY data/concepts ./data/concepts
COPY eval ./eval

USER psa
VOLUME ["/data"]
EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,sys,urllib.request as u; sys.exit(0 if u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PSA_PORT','8787'), timeout=4).status == 200 else 1)"

CMD ["python", "-m", "poker_assistant", "serve"]
