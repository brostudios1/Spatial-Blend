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
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:' + __import__('os').environ.get('RELAY_PORT', '8765') + '/health', timeout=2)"

CMD ["sh", "-c", "python /app/relay.py --host ${RELAY_HOST} --port ${RELAY_PORT} --lease-ttl ${RELAY_LEASE_TTL}"]
