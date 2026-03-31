# syntax=docker/dockerfile:1

FROM python:3.11-slim

# Install curl for the HEALTHCHECK
RUN apt-get update && apt-get install -y --no-install-recommends curl \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies (cached layer)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY blockchain.py will_transaction.py utils.py node.py ./

# Create the data directory and a non-root user, then give that user
# ownership of BOTH /app (so Python can write .pyc) and /app/data.
# This must happen as root BEFORE switching to the non-root user.
RUN adduser --disabled-password --gecos "" willchain \
  && mkdir -p /app/data \
  && chown -R willchain:willchain /app

USER willchain

# Tell blockchain.py to store JSON files in the writable volume
ENV BLOCKCHAIN_DATA_DIR=/app/data

# Blockchain JSON storage lives in a named volume
VOLUME ["/app/data"]

# Default port (overridden by PORT env var in docker-compose)
EXPOSE 5000

# Health check
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD curl -fs http://localhost:${PORT:-5000}/health || exit 1

# Runtime — PORT, NODE_ID and PEERS are injected by docker-compose
ENTRYPOINT ["sh", "-c", \
  "python node.py --port ${PORT:-5000} --node-id ${NODE_ID:-DEFAULT_NODE} ${PEERS:+--peers $PEERS}"]
