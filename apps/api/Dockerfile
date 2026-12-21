# syntax=docker/dockerfile:1.7
# API (FastAPI) – rovnaký obraz pre ľubovoľný server: Oracle Cloud, Hetzner, vlastný server, Fly.io, Render …
# Obsahuje Tesseract so slovenčinou a češtinou (OCR skenov) a voliteľne LibreDWG (DWG → DXF).
# Funguje na x86_64 aj ARM64 (Oracle Cloud Always Free = Ampere A1, ARM64).
#
#   docker build -t acm-api apps/api
#   docker build -t acm-api --build-arg WITH_LIBREDWG=1 apps/api     # aj čítanie DWG (LibreDWG, GPL)
#
# Voliteľné pri zostavení za firemnou proxy: --build-arg APT_MIRROR=https://... a --secret id=ca_bundle,src=<ca.crt>.

ARG UBUNTU=ubuntu:24.04

# ------------------------------------------------------------ LibreDWG (voliteľné)
FROM ${UBUNTU} AS libredwg
ARG WITH_LIBREDWG=0
ARG LIBREDWG_VERSION=0.13.3
ARG APT_MIRROR=
RUN --mount=type=secret,id=ca_bundle,required=false,mode=0444 set -eu; mkdir -p /opt/libredwg; \
    if [ "$WITH_LIBREDWG" = "1" ]; then \
      CA=/run/secrets/ca_bundle; APTCA=""; [ -f "$CA" ] && APTCA="-o Acquire::https::CAInfo=$CA"; \
      [ -n "$APT_MIRROR" ] && sed -i "s#http://[a-z.]*ubuntu.com/ubuntu#$APT_MIRROR#g" /etc/apt/sources.list.d/ubuntu.sources; \
      apt-get $APTCA update && DEBIAN_FRONTEND=noninteractive apt-get $APTCA install -y --no-install-recommends \
        build-essential curl ca-certificates xz-utils pkg-config; \
      [ -f "$CA" ] && export CURL_CA_BUNDLE="$CA"; \
      curl -fsSL -o /tmp/libredwg.tar.xz \
        "https://github.com/LibreDWG/libredwg/releases/download/${LIBREDWG_VERSION}/libredwg-${LIBREDWG_VERSION}.tar.xz"; \
      tar -xf /tmp/libredwg.tar.xz -C /tmp; cd /tmp/libredwg-${LIBREDWG_VERSION}; \
      ./configure --prefix=/opt/libredwg --disable-bindings --disable-docs --disable-static; \
      make -j"$(nproc)"; make install; \
    fi

# ------------------------------------------------------------ Python závislosti
FROM ${UBUNTU} AS build
ARG APT_MIRROR=
ARG UV_VERSION=0.11.32
RUN --mount=type=secret,id=ca_bundle,required=false,mode=0444 set -eu; \
    CA=/run/secrets/ca_bundle; APTCA=""; [ -f "$CA" ] && APTCA="-o Acquire::https::CAInfo=$CA"; \
    [ -n "$APT_MIRROR" ] && sed -i "s#http://[a-z.]*ubuntu.com/ubuntu#$APT_MIRROR#g" /etc/apt/sources.list.d/ubuntu.sources; \
    apt-get $APTCA update && DEBIAN_FRONTEND=noninteractive apt-get $APTCA install -y --no-install-recommends \
      python3.12 python3.12-venv ca-certificates && rm -rf /var/lib/apt/lists/*
# uv (správca balíkov) z PyPI – rovnaká verzia ako pri vývoji, zámok uv.lock zaručí rovnaké verzie knižníc.
RUN --mount=type=secret,id=ca_bundle,required=false,mode=0444 set -eu; \
    [ -f /run/secrets/ca_bundle ] && export PIP_CERT=/run/secrets/ca_bundle; \
    python3.12 -m venv /opt/uv && /opt/uv/bin/pip install --no-cache-dir "uv==${UV_VERSION}" && ln -s /opt/uv/bin/uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON=/usr/bin/python3.12 UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=ca_bundle,required=false,mode=0444 set -eu; \
    [ -f /run/secrets/ca_bundle ] && export SSL_CERT_FILE=/run/secrets/ca_bundle; \
    uv sync --frozen --no-dev --no-install-project

# ------------------------------------------------------------ výsledný obraz
FROM ${UBUNTU}
ARG APT_MIRROR=
RUN --mount=type=secret,id=ca_bundle,required=false,mode=0444 set -eu; \
    CA=/run/secrets/ca_bundle; APTCA=""; [ -f "$CA" ] && APTCA="-o Acquire::https::CAInfo=$CA"; \
    [ -n "$APT_MIRROR" ] && sed -i "s#http://[a-z.]*ubuntu.com/ubuntu#$APT_MIRROR#g" /etc/apt/sources.list.d/ubuntu.sources; \
    apt-get $APTCA update && DEBIAN_FRONTEND=noninteractive apt-get $APTCA install -y --no-install-recommends \
      python3.12 ca-certificates tesseract-ocr tesseract-ocr-slk tesseract-ocr-ces \
    && rm -rf /var/lib/apt/lists/* \
    && sed -i "s#https://[^ ]*/ubuntu#http://archive.ubuntu.com/ubuntu#g" /etc/apt/sources.list.d/ubuntu.sources \
    && useradd --system --uid 10001 --home /app app
COPY --from=libredwg /opt/libredwg /opt/libredwg
COPY --from=build /app/.venv /app/.venv
WORKDIR /app
COPY app ./app
ENV PATH="/app/.venv/bin:/opt/libredwg/bin:$PATH" LD_LIBRARY_PATH=/opt/libredwg/lib \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    ACM_DWG_CONVERTER=/opt/libredwg/bin/dwg2dxf PORT=8000 WEB_CONCURRENCY=2
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python3.12 -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=4)"
# Za reverznou proxy (Caddy) – adresa klienta z hlavičky X-Forwarded-For iba zo súkromnej siete kontajnerov.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WEB_CONCURRENCY} --proxy-headers --forwarded-allow-ips='127.0.0.1,172.16.0.0/12,10.0.0.0/8,192.168.0.0/16'"]
