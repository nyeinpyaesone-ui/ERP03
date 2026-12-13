# GitHub and Deployment Admin Remediation

**Inspection date:** 2026-12-14  
**Repository:** `nyeinpyaesone-ui/ERP03`

This document records controls that cannot safely be repaired by application code alone.

## Verified repository state

- Main ruleset `#26804940` targets `refs/heads/main`, but its enforcement is `disabled`.
- The main ruleset currently lists required status-check contexts that must be reconciled against real successful check runs before enforcement is enabled.
- Duplicate ruleset `#29429960` also targets `main` and is `disabled`. It has no required status checks, requires deployment environments named `copilot` and `Docker01`, and grants the repository-role bypass mode `always`.
- The GitHub integration available to this workflow supports reading rulesets but does not expose ruleset create/update/delete or branch-protection mutation. No ruleset was changed.
- On PR #377, nine Actions workflow runs ended with `startup_failure` and returned zero jobs. The CodeQL analysis check completed successfully. Zero-job startup failures are runner/workflow-service startup failures; they do not provide evidence of a code test failure.
- The Vercel commit status for PR #377 reports `Account is blocked`. This is an account-level Vercel restriction, not a source-code failure.
- Supabase Preview is skipped because preview branches are disabled in the connected Supabase project. This is optional unless preview databases are made a required merge gate.

## Required GitHub administrator actions

1. Review both disabled rulesets. Remove the duplicate `.` ruleset after confirming it is not needed; do not enable it as-is.
2. In the primary `main` ruleset, retain pull-request review, latest-push approval, resolved review threads, and linear history.
3. Remove unrestricted administrator bypass. If emergency bypass is required, use a narrowly scoped, audited bypass mode and named actors.
4. Run the repository's workflows successfully at least once on a test PR. Use the exact emitted check-run names—not guessed job names—to populate required status checks. Do not require checks that are skipped or never emitted.
5. Align required deployment environments with the actual deployment workflow. The current readiness matrix identifies `staging` as the deployment environment; `copilot` and `Docker01` should not remain required unless those environments are deliberately configured and used.
6. Enable enforcement only after required check names and deployment environment names have been verified.
7. Verify a test PR is blocked when a required check fails and is mergeable only after approval, thread resolution, and all required checks pass.

## Required Vercel account-owner actions

1. Open the Vercel dashboard for the team/project connected to this repository.
2. Resolve the account restriction using Vercel's account/usage/billing or support workflow.
3. Re-run the PR deployment check after Vercel reports the account is unblocked.

Repository code cannot remove an account-level Vercel restriction. Do not remove or mark the Vercel check successful to hide the restriction.

## GitHub Actions startup-failure diagnosis

For PR #377, nine workflows completed as `startup_failure` with no jobs created. That points to failure before a runner job began. The repository cannot fix a runner allocation/service-side failure by changing application code.

After GitHub Actions service availability and repository runner availability are confirmed:

- Re-run the affected workflows from the Actions UI or push a new commit to the PR branch to generate fresh runs.
- Inspect the run's annotations and runner diagnostics if the failure recurs.
- If jobs are still not created, provide the run IDs to GitHub Support; do not weaken workflow permissions, skip required checks, or replace failures with success statuses.

## Production release remains blocked

Do not deploy production until all of the following have evidence:

- Required branch rules are actively enforced and validated.
- CI, quality, type, security, container, and policy checks pass on the exact release commit.
- Staging deployment and smoke tests pass.
- Kubernetes production image digests are real immutable digests from trusted successful publication runs; placeholder values are not deployable.
- Cloud provider, region, remote state, network, database, and secret-manager configuration are selected and reviewed.
- PostgreSQL backup storage encryption, scheduled backups, and a live isolated restore drill are verified.
- Rollback and post-deployment health checks are tested.

These are explicit release gates, not documentation-only checkboxes.
