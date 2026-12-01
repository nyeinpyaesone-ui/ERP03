# syntax=docker/dockerfile:1
# Reproducible development image; production images remain managed separately.
# Official Dev Container Python image supports linux/amd64 and linux/arm64.
FROM mcr.microsoft.com/devcontainers/python:3.12-bookworm

ARG DEBIAN_FRONTEND=noninteractive

USER root

# Install the Node 22 LTS toolchain required by the current Vite 8 frontend.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl; \
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash -; \
    apt-get update; \
    apt-get install -y --no-install-recommends nodejs; \
    node --version; \
    npm --version; \
    rm -rf /var/lib/apt/lists/*

ENV VIRTUAL_ENV=/opt/erp03-venv
ENV VENV_DIR=/opt/erp03-venv
ENV PATH="/opt/erp03-venv/bin:${PATH}"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /workspace

# Keep the virtualenv outside the workspace bind mount.
COPY ERP-BACKEND/requirements.txt /tmp/erp03/requirements.txt
COPY ERP-BACKEND/dev-requirements.txt /tmp/erp03/dev-requirements.txt

RUN set -eux; \
    python -m venv "${VIRTUAL_ENV}"; \
    "${VIRTUAL_ENV}/bin/python" -m pip install --no-cache-dir --upgrade pip; \
    "${VIRTUAL_ENV}/bin/pip" install --no-cache-dir -r /tmp/erp03/requirements.txt; \
    "${VIRTUAL_ENV}/bin/pip" install --no-cache-dir -r /tmp/erp03/dev-requirements.txt; \
    chown -R vscode:vscode "${VIRTUAL_ENV}"; \
    rm -rf /tmp/erp03

USER vscode
