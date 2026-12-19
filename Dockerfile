FROM node:22.19.0-bookworm-slim AS ui
WORKDIR /app/apps/web
COPY apps/web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/index.html apps/web/tsconfig.json apps/web/vite.config.js ./
COPY apps/web/src/ src/
COPY apps/web/public/ public/
COPY benchmarks/results/ /app/benchmarks/results/
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.6 AS uv
FROM python:3.12-slim-bookworm AS libs
COPY --from=uv /uv /bin/uv
WORKDIR /app
COPY uv.lock pyproject.toml LICENSE ./
# The workstation lock contains CUDA transitive packages. Install the matching CPU wheel on Linux.
RUN uv export --locked --no-dev --no-emit-project --no-hashes --no-annotate > /tmp/all.txt && \
    grep -Ev '^(torch==|nvidia-|triton==|cuda-)' /tmp/all.txt > /tmp/runtime.txt && \
    uv venv /opt/env && \
    uv pip install --python /opt/env/bin/python --no-cache --no-deps -r /tmp/runtime.txt && \
    uv pip install --python /opt/env/bin/python --no-cache --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.8.0+cpu && \
    uv pip check --python /opt/env/bin/python

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates libgomp1 && rm -rf /var/lib/apt/lists/* && \
    useradd -m -u 10001 atlas && mkdir -p /app/data && chown atlas:atlas /app/data
WORKDIR /app
ENV PATH="/opt/env/bin:$PATH" PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/app/data/hf TIKTOKEN_CACHE_DIR=/app/data/tokenizers OMP_NUM_THREADS=2
COPY --from=libs /opt/env /opt/env
COPY --from=ui /app/apps/web/dist /app/apps/web/dist
COPY atlas/ atlas/
USER atlas
CMD ["uvicorn","atlas.api.http:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log","--timeout-graceful-shutdown","45"]
