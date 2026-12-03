# Railway-ready Dockerfile. Build context is the repository ROOT.
# The application code lives in jatayu/src and requirements in jatayu/requirements.txt.
FROM python:3.11-slim

# git is needed to clone repositories; nodejs/npm are needed by the host-side
# fallback sandbox when Docker is unavailable (e.g. Railway).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git nodejs npm \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first for layer caching.
COPY jatayu/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy the FastAPI application (module path: src.main:app).
COPY jatayu/src ./src

# Non-root user; /data is where Railway's persistent volume is mounted.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin jatayu \
    && mkdir -p /data/artifacts && chown -R jatayu:jatayu /data

USER jatayu

ENV JATAYU_DATABASE_URL=sqlite+aiosqlite:////data/jatayu.db \
    JATAYU_ARTIFACTS_PATH=/data/artifacts \
    PYTHONUNBUFFERED=1

# Railway injects PORT=8080 by default. Bind to it explicitly.
EXPOSE 8080
ENV PORT=8080
CMD ["sh", "-c", "uvicorn src.main:app --host 0.0.0.0 --port ${PORT}"]
