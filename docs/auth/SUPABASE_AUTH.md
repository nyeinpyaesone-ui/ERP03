# ERP03 Supabase Auth

## Identity and authorization boundary

Supabase Auth is the identity provider. FastAPI remains the authority for ERP user status, tenant membership, branch scope, RBAC permissions, and business transactions. Do not authorize using Supabase `user_metadata`; the API resolves the verified Supabase subject to the ERP `users` record and then uses ERP database permissions.

## Configuration

Set these values in the frontend build environment:

- `VITE_SUPABASE_URL`: the ERP03 Supabase project URL.
- `VITE_SUPABASE_PUBLISHABLE_KEY`: the project's publishable key. Never use a Supabase secret or service-role key in browser code.
- `VITE_API_BASE_URL`: normally `/api`.

Set these values in `ERP-BACKEND/.env` or the backend runtime secret manager:

- `SUPABASE_URL`: the same project URL.
- `SUPABASE_PUBLISHABLE_KEY`: the same publishable key, used only for the Auth user verification endpoint.

Do not commit populated environment files or credentials.

## Database migration and first login

Apply the ERP database migration with the normal release migration process: `alembic upgrade head`. It adds a nullable unique `users.supabase_user_id` mapping. This migration changes the ERP database only; it does not create ERP business tables in Supabase.

On first login, the API validates the Supabase JWT against the project's JWKS, confirms the email with Supabase Auth, and links the subject only when exactly one active ERP user has that confirmed email. Missing or ambiguous matches fail closed and require an administrator to resolve the mapping. Subsequent requests resolve by the immutable Supabase subject. Existing ERP RBAC and tenant checks remain in force.

Supabase email confirmation must be enabled for first-time account linking. The API currently verifies asymmetric JWT signing keys (ES256, RS256, or EdDSA) through the project's JWKS endpoint. Confirm the project's active signing algorithm before enabling these environment variables; do not rotate signing keys as part of an application deployment without a separate approved change.

## Supabase Auth dashboard

Configure the Supabase Auth Site URL and allowed redirect URLs for the actual ERP frontend origins (development and production). Keep production origins HTTPS. These dashboard settings have not been changed by this code change.

## Registration behavior

Registration creates the Supabase identity and then creates the ERP business/user record. These are two separate systems and cannot share one database transaction. If ERP registration fails after Supabase signup succeeds, the Supabase identity may remain and requires administrator reconciliation before retrying. Existing ERP users must have a Supabase identity created with the same verified email before their first sign-in.

## Cutover

When `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` are configured on the API, the legacy `/auth/login` JWT exchange is disabled. Do not enable the backend variables until the Supabase project settings, environment values, migration, and existing-user onboarding are ready. No production secrets, database migrations, or deployments are changed by this PR.
