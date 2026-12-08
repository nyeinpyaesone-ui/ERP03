# Runtime Secrets Management for ERP03 Production

## Overview

Production secret files are intentionally not committed to version control.
This directory contains templates and documentation for secure secret management.

## Quick Start - Generate Production Secrets

Run the secure generation script on your production deployment host:

```bash
./scripts/generate-secrets.sh
```

This script will:
1. Generate cryptographically secure passwords and secrets using OpenSSL
2. Create the required secret files in this directory with proper permissions (600)
3. Output the generated values for you to store in a secure vault
4. Create a template `.env.production` file content

**IMPORTANT**: Save the output immediately to a secure vault (AWS Secrets Manager, HashiCorp Vault, etc.)

## Required Secret Files

After running the script, these files may be created:
- `secrets/postgres_password.txt` — PostgreSQL password only
- `secrets/database_url.txt` — Complete SQLAlchemy PostgreSQL URL with credentials
- `secrets/secret_key.txt` — Application signing key

## Dedicated Prometheus scrape token

The optional local observability profile uses a separate token for Prometheus to scrape
the protected backend `/metrics` endpoint. Do not reuse an ERP user JWT or database
credential.

Create the token on the operator workstation or secret-management host:

```bash
openssl rand -hex 32 > secrets/metrics_bearer_token.txt
chmod 600 secrets/metrics_bearer_token.txt
```

Set `ERP03_METRICS_TOKEN_FILE` in the Compose environment file if the token is stored
at a different path. The Compose profile mounts the same read-only file into the backend
and Prometheus containers. The token is not stored in Git.

## Manual Creation (Alternative)

If you prefer to create database secrets manually:

```bash
mkdir -p secrets
openssl rand -base64 24 | tr -d '\n' > secrets/postgres_password.txt
chmod 600 secrets/postgres_password.txt
openssl rand -hex 32 | tr -d '\n' > secrets/secret_key.txt
chmod 600 secrets/secret_key.txt
```

## Docker Compose Production Usage

Start production services with secrets:

```bash
docker compose -f docker-compose.yml -f compose.production.yml up -d --build
```

The production overlay injects runtime secrets through Docker secrets. Never commit the
secret files or their generated values.

## Kubernetes Secret Management

For Kubernetes deployments, use External Secrets Operator or sealed secrets. Do not
store live credentials in the checked-in example Secret manifest.

## Security Best Practices

1. **Never commit** real credentials, `.env` files, or files under `secrets/`
2. Use different secrets for each environment (dev, staging, production)
3. Store backups of secrets in a secure vault
4. Restrict access to secret files (chmod 600)
5. Audit access to production secrets regularly
