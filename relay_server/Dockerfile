FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RELAY_HOST=0.0.0.0 \
    RELAY_PORT=8765 \
    RELAY_LEASE_TTL=15.0

WORKDIR /app

COPY relay.py /app/relay.py

EXPOSE 8765

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request; p = os.environ.get('PORT') or os.environ.get('RELAY_PORT', '8765'); urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=2)"

CMD ["sh", "-c", "exec python -u /app/relay.py --host ${RELAY_HOST} --port ${PORT:-${RELAY_PORT}} --lease-ttl ${RELAY_LEASE_TTL}"]
