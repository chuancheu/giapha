# Máy chủ relay giapha: chỉ cần Python, không phụ thuộc thư viện ngoài.
FROM python:3.12-slim
WORKDIR /app
COPY src/giapha /app/giapha
ENV PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8787
# Đặt sau Caddy/nginx để có HTTPS, nên bật --trust-proxy.
CMD ["python", "-m", "giapha.server", "--host", "0.0.0.0", "--port", "8787", "--db", "/data/relay.db", "--trust-proxy"]
