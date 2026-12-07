# Keepsakes IQ web app: FastAPI BFF (api/) + static frontend (static/). Build context: agents/web.
#   docker build -t keepsakes-web agents/web
# Runs as id-keepsakes-app via managed identity (set AZURE_CLIENT_ID); no secrets in the image.
FROM python:3.13-slim

# mssql-python needs these at runtime on Debian (Microsoft Learn: Install mssql-python, Linux prerequisites)
RUN apt-get update \
 && apt-get install -y --no-install-recommends libltdl7 libkrb5-3 libgssapi-krb5-2 \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY api/ ./api/
COPY static/ ./static/

RUN useradd --system --uid 10001 --no-create-home app
USER 10001

EXPOSE 8000
# One worker: Ask turns in flight live in process memory (finished turns are in pilot.ask_turns). Keep max replicas at 1.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips '*' --timeout-keep-alive 75"]
