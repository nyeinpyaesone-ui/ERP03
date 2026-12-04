# Secret Handling — ERP03

This directory must contain documentation only. Real credentials, tokens, private keys, certificates, database URLs and environment files must never be committed.

## Required handling

- Keep secrets in the deployment platform's encrypted secret store or an approved external secret manager.
- Use separate credentials per environment and least-privilege access.
- Never print secret values in logs, CI output, issue descriptions or chat.
- Do not generate production secrets into the repository working tree.
- Rotate credentials only through an explicitly approved operational change and verify dependent services afterward.
- Keep `.env.example` files limited to placeholder values.

## Runtime contract

Read the required environment variable names from the current application settings, deployment workflow and [Configuration Setup](../CONFIGURATION_SETUP.md). Do not assume historical filenames, Compose overlays or Kubernetes paths are still valid.

## Repository policy

Only this README is intended to be tracked in `secrets/`. See the root `.gitignore` for deny-by-default secret patterns.
