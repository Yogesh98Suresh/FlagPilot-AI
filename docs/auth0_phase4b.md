# Auth0, roles, and organization access

## Auth0 setup

The browser app uses the official `@auth0/auth0-react` SDK. The SDK uses Authorization Code Flow with PKCE and an in-memory token cache. The API client requests an access token for the FlagPilot API audience and sends it only as a Bearer header. The API independently verifies RS256 signature, JWKS key ID, issuer, audience, expiry, issued-at, and subject. ID tokens are not accepted as API credentials.

Set these values in frontend runtime configuration (never in source control):

- `VITE_AUTH0_DOMAIN` — Auth0 tenant domain.
- `VITE_AUTH0_CLIENT_ID` — SPA client ID; no client secret.
- `VITE_AUTH0_AUDIENCE` — exact API identifier configured in Auth0.
- Optional `VITE_AUTH0_DATABASE_CONNECTION` and `VITE_AUTH0_GOOGLE_CONNECTION` — connection names to select directly. If omitted, Universal Login presents enabled connections.

Set backend runtime configuration: `AUTH0_DOMAIN`, `AUTH0_AUDIENCE`, and optional `AUTH0_ISSUER` (otherwise `https://{AUTH0_DOMAIN}/`). Missing required values cause frontend setup guidance and protected API failure with `503 auth0_setup_required`.

In the Auth0 Dashboard:

1. Create an **Applications → Applications → Single Page Application** entry and use its domain and client ID above.
2. Create an **Applications → APIs** entry. Copy its Identifier exactly to both audience values.
3. In the SPA's **Connections** settings, enable an Auth0 **Database** connection for email/password. Credentials remain entirely with Auth0.
4. Enable the **Google** social connection for the SPA and configure Google's OAuth credentials through Auth0. FlagPilot does not assume Google is enabled until this is done.
5. For local development, add `http://localhost:5173` to Allowed Callback URLs, Allowed Logout URLs, and Allowed Web Origins. Add `http://127.0.0.1:5173` only if using that hostname consistently.
6. Configure production origins only when the deployment domain is known. No production domain is configured here.
7. Configure backend CORS for the exact frontend origin and set the API runtime audience/domain to the same API and tenant.

Login buttons enter Universal Login. A configured connection name directs the corresponding button to that connection; Auth0 may reject login if it is not enabled. No live login was verified without actual Auth0 configuration.

## Organization membership and initial Owner

The local database is authoritative for users, memberships, and roles. Auth0 profile metadata never assigns an organization or role. After the user signs in once, `/api/auth/me` creates/refreshes the local profile from verified claims. An account without active membership sees an empty access state and cannot call organization-scoped endpoints.

An operator may assign the initial Owner only after the intended person has completed Auth0 login and their verified subject is present in `users`:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli bootstrap-owner --subject "<exact Auth0 sub from the signed-in no-membership screen>" --organization local-development
```

The command requires typing `ASSIGN OWNER`, verifies the existing user and organization, refuses if an active Owner already exists, prevents duplicate membership, and does not create users from arbitrary subjects. Do not substitute an email for the Auth0 subject.

Membership administration operates on existing authenticated local users. Email invitations are not sent; no delivery provider is configured.

## Roles

| Capability | Owner | Admin | Member |
| --- | --- | --- | --- |
| Read organization data | Yes | Yes | Yes; proposal/investigation history is creator-limited |
| Create proposals and investigations | Yes | Yes | Yes |
| Approve/reject | Yes, not own | Yes, not own | No |
| View audit history | Yes | Yes | No |
| List/manage memberships | Yes | Yes, Members only | No |
| Assign Owner / manage organization settings | Yes | No | No |
| Prevent removal/demotion of last active Owner | Enforced | Enforced | Enforced |

Both approval and rejection are blocked for the verified creator's own pending item. This policy is enforced for feature proposals and investigation approvals. API authorization is authoritative; browser controls are only a convenience.

## Current integration boundary

Tenant context comes from a verified subject, active local membership, and a requested organization selector checked server-side. Protected routes bind an async-safe `ContextVar` for the authorized organization, and persistent query helpers filter by that context. Unknown organization IDs return not found. The global Flagsmith integration is available only to the existing `local-development` organization; other organizations fail closed because per-organization credentials are not implemented. Catalogue access remains read-only. Approval decisions are audit-only and never execute Flagsmith writes.

Auth and authorization require correctly configured Auth0 and database memberships. Shared SQLite is not a production multi-tenant deployment. Before public deployment, use HTTPS, a production database with reviewed backup/restore, secrets management, exact CORS/origin configuration, and operational monitoring.
