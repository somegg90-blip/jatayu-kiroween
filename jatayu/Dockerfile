FROM python:3.11-slim

# git is required to clone repositories. The Docker CLI is deliberately not installed:
# sandbox runs belong on a host worker, never behind a mounted Docker socket.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin jatayu \
    && mkdir -p /data && chown jatayu:jatayu /data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src

USER jatayu
ENV JATAYU_DATABASE_URL=sqlite+aiosqlite:////data/jatayu.db \
    JATAYU_ARTIFACTS_PATH=/data/artifacts
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
