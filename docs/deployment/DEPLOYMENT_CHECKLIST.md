# Deployment Checklist

Use this checklist as a quick preflight. The detailed build, staging, production and rollback procedure is maintained in [the deployment runbook](../DEPLOY_RUNBOOK.md).

## Preconditions

1. CI, Quality, Security, Container and Qualification checks are green for the exact commit.
2. The approved source commit SHA and immutable backend/frontend image digests are recorded.
3. A database backup has completed and its verification evidence is available.
4. Staging smoke verification has been approved.

## Deployment sequence

1. Promote the immutable build for the approved commit.
2. Apply database migrations before application rollout.
3. Roll out backend and frontend workloads.
4. Verify `/api/v1/healthz`, `/api/v1/readyz` and protected `/metrics`.
5. Verify authentication and critical sales/transaction paths.
6. Monitor error rate, latency, saturation and database health.

## Stop conditions

- Migration failure.
- Readiness failure.
- Elevated 5xx responses.
- Security gate failure.
- Unexpected transaction behavior.

## Evidence

Record the source commit SHA, both image digests, migration revision, deployment time, operator and smoke-test result.
