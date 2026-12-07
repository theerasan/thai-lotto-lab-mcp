# Hosted, read-only MCP server (streamable HTTP at /mcp) for Cloud Run.
# Data is read from the GitHub repo (LOTTO_DATA_URL), so each new draw and
# guess the scheduled job commits is served without a redeploy.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOTTO_DATA_URL=https://raw.githubusercontent.com/theerasan/thai-lotto-lab-mcp/main/data \
    LOTTO_DATA_TTL=900

WORKDIR /app
COPY pyproject.toml README.md ./
COPY lotto_lab ./lotto_lab
RUN pip install --no-cache-dir . && useradd --uid 10001 app
USER app

# Cloud Run sets PORT; the server switches to HTTP when it is present.
CMD ["thai-lotto-lab-mcp"]
