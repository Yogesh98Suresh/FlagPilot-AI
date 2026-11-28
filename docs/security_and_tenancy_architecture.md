# Authentication, authorization, and organization isolation

## Current Phase 4B status

All `/api/*` routes that access workspace or persistent data require an Auth0 API access token and an active local organization membership. `/api/health` is the only public route. Missing Auth0 configuration fails closed. No Auth0 live login was verified because this repository intentionally contains no tenant credentials.

The frontend uses Auth0 React Universal Login with Authorization Code + PKCE and in-memory access-token storage. It requests a token for the configured FlagPilot API audience. FastAPI independently verifies RS256 signature, JWKS `kid` (with refresh for key rotation), issuer, audience, expiry, issued-at, and subject. The backend obtains profile identity only from verified claims and reads application roles/membership only from its database.

## Authorization and tenant boundary

`get_tenant_context` validates the verified subject against an active local user, resolves active memberships, validates the optional `X-Organization-Id` selector against those memberships, and binds the authorized organization in an async-safe `ContextVar` for the request lifetime. Context is reset in a `finally` path. The selector is not proof of access. No membership fails closed; an unowned organization returns 404.

Persistent records use organization-filtered list and direct-ID queries. Analytics, history, overview, proposals, investigations, decisions, and audit access use the selected organization. Members see their own proposal/investigation history and cannot decide or read audit history. Admin and Owner can decide proposals, but neither can decide their own. Only Admin/Owner can view audit logs. Organization membership management is server-authorized and prevents Admin access to Owner roles and prevents removal/demotion of the last active Owner.

Legacy investigations predate verified requester attribution. Their historical rows and pending approvals are retained, but decision endpoints refuse to decide those pending approvals because the creator cannot be established. Legacy feature proposals retain their original requester values and are marked `requester_verified=false`; authenticated decision endpoints likewise fail closed for any legacy proposal still pending.

The local `users` and `organization_memberships` tables are the source of truth. Auth0 metadata and client inputs do not grant roles. An initial Owner is assigned only by the explicit `python -m app.cli bootstrap-owner` procedure after the person has signed in and the operator confirms the existing Auth0 subject. No invitation email is sent.

## Role matrix

| Action | Member | Admin | Owner |
| --- | --- | --- | --- |
| View organization data | Yes, creator-limited history | Yes | Yes |
| Create investigations/proposals | Yes | Yes | Yes |
| Approve/reject another user's pending item | No | Yes | Yes |
| Approve/reject own pending item | No | No | No |
| View audit history | No | Yes | Yes |
| Manage Member memberships | No | Yes | Yes |
| Assign Admin or Owner | No | No | Yes |
| Change organization settings | No | No | Yes |
| Remove/demote last active Owner | No | No | Blocked |

API checks are authoritative; frontend controls only reflect the current role for usability.

## Flagsmith boundary

Flagsmith catalogue and snapshot operations remain GET-only. All feature approvals and investigation approvals are audit records and never invoke a Flagsmith mutation. The configuration rejects enabling `ALLOW_FLAGSMITH_WRITES`. Because the existing Flagsmith credentials are process-wide, external catalogue/proposal operations are restricted to the current `local-development` organization. Other organizations fail closed until organization-specific integrations are implemented.

## Remaining production requirements

- Configure the Auth0 Single Page Application, API audience, email/password database connection, and Google social connection in the Auth0 Dashboard.
- Configure exact local callback/logout/web origins for development and exact production origins only after choosing a deployment domain. Google sign-in is unavailable until its social connection is enabled/configured.
- Sign in once and perform the explicit local Owner bootstrap using the verified subject.
- Deploy behind HTTPS with a reviewed CORS allowlist, production database, secrets management, monitoring, backup/restore drills, and operational access controls. SQLite remains a local/single-process default; `production_ready` intentionally remains false.
- Add organization-specific Flagsmith credentials and integration configuration before enabling integrations for additional organizations.

See [Auth0 setup and bootstrap](auth0_phase4b.md) and [database migrations](database_migration_strategy.md).
