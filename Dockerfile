# One container: builds the web version of the app, then runs the Python server that serves it.
FROM node:22-slim AS web
WORKDIR /mobile
COPY mobile/package.json mobile/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY mobile/ ./
RUN npx expo export --platform web --output-dir /web

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# dependencies first, so a code-only push reuses this cached layer instead of reinstalling everything
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
# do the slow start-up work now, once, instead of every time the free server wakes up:
# pre-compile the Python files and pre-compute the rules' backtest record
RUN python -m compileall -q app && python -m app.warm
COPY --from=web /web ./web
ENV PORT=8000
# one worker (the free plan has a fraction of one CPU and 512 MB), no per-request access log lines
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --no-access-log --timeout-keep-alive 30"]
