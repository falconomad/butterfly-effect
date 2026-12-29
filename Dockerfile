# The read-only API. Needs a TLS proxy in front of it and two mounts. See docs/api/authentication.md
# and docs/operations.md.
FROM python:3.12-slim AS build
RUN pip install --no-cache-dir uv==0.11.32
ENV UV_PROJECT_ENVIRONMENT=/app/.venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra api --no-install-project
COPY src ./src

FROM python:3.12-slim
# The same id can own the state folder on the host.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin api \
    && install -d -o api -g api -m 700 /state && install -d /data
WORKDIR /app
COPY --from=build /app /app
# The program looks for these beside src.
COPY schemas ./schemas
COPY data ./data
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    KAIBO_INTEL_STATE=/state KAIBO_INTEL_ENVIRONMENT=production
USER 10001
VOLUME ["/state"]
EXPOSE 8321
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", \
    "import urllib.request as u; u.urlopen('http://127.0.0.1:8321/api/v1/health/live', timeout=4)"]
# --behind-tls-proxy is a promise: only a proxy that ends TLS may reach this port.
CMD ["python", "-m", "globalintel.webapi", "serve", "--data", "/data", "--host", "0.0.0.0", \
     "--port", "8321", "--behind-tls-proxy"]
