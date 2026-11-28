# FlagPilot AI Architecture

## Overview

FlagPilot AI separates **deterministic statistical verification** from **LLM narrative synthesis** and **human review decisions**. Approved decisions are audit-only; Flagsmith remains read-only:

1. **Flagsmith Management API Connector (`backend/app/connectors/flagsmith.py`)**
   - Authenticates strictly on the backend using `Authorization: Api-Key <FLAGSMITH_API_TOKEN>`.
   - Queries official Flagsmith Management API v1 endpoints:
     - `/organisations/`, `/projects/`, `/environments/{api_key}/`
     - `/environments/{api_key}/experiments/` and `/experiments/{id}/`
     - `/experiments/{id}/results/` and `/experiments/{id}/exposures/`
     - `/projects/{project_id}/features/{feature_id}/` and `/environments/{api_key}/featurestates/`
     - `/environments/{env_id}/features/{feature_id}/versions/`
     - `/audit/`
   - Gracefully records unavailable/404/403 endpoints into `unavailable_sources` rather than fabricating data.
   - Provides clearly-labeled simulated scenarios in `backend/app/connectors/demo_fixtures.py` (`source_mode="demo"`) when Demo Sandbox mode is selected.

2. **Deterministic Statistical & Trustworthiness Engine (`backend/app/engine/statistics.py`, `analyzer.py`)**
   - **Sample Ratio Mismatch (SRM):** Chi-square goodness-of-fit test comparing observed variant exposures against Flagsmith multivariate percentage weights. Tail probabilities are evaluated in log-space (`chi2_survival_with_log`, `format_p_value_from_log10`) so extreme $\chi^2$ values never display as `p=0` (e.g., `1.62e-379`).
   - **Confidence Intervals & Significance:** 95% Wilson score intervals for binomial rates, two-proportion pooled z-tests with asymptotic tail bounds, and MDE/80%-power minimum sample size estimation. Non-overlapping Wilson intervals are never treated as sufficient proof of a winner, especially under active SRM.
   - **Evidence Completeness Score (`evidence_completeness_score`):** Deterministic `[0.0, 1.0]` coverage metric computed strictly from retrieved data sources (variants `+0.20`, expected weights `+0.15`, exposures `+0.20`, metrics/results `+0.20`, audit/version history `+0.15`, freshness timestamps `+0.10`). It measures evidence coverage—never a calibrated probability that a verdict is correct.
   - **Telemetry & Design Checks:** Silent/zero-event metrics, missing exposures/results, zero-exposure arms, multi-variant Bonferroni false-positive caution, and stale telemetry (>72h inactive while `running`).
   - **Config & Audit Correlation:** Matches Flagsmith feature version and audit log timestamps against experiment start and anomaly windows without overclaiming causality (`is_causal_proven=False` when observational).
   - **Demo vs Live Provenance:** Every `EvidenceItem` records `source_kind` (`simulated_fixture`, `live_flagsmith_api`, or `local_computation`), and Demo mode uses `demo-fixture://` / `local-engine://` origins without ever claiming live Flagsmith endpoints were queried.

3. **Grounded AI Explanation Layer (`backend/app/engine/ai_agent.py`, `gemini_models.py`)**
   - Supports dynamic Gemini model discovery via `GET https://generativelanguage.googleapis.com/v1beta/models` (filtered for text `generateContent`, excluding image/audio/TTS/embedding models, and cached in-memory for 30 minutes by default via `GEMINI_CATALOGUE_CACHE_TTL_SECONDS=1800`).
   - Prioritizes models automatically: (1) configured `AI_MODEL`, (2) compatible stable Flash models, (3) compatible Flash Lite models, (4) other suitable text-generation models (preferring stable over preview/experimental).
   - Implements bounded single-pass retries across distinct compatible candidates on transient errors (`429`, `500`, `502`, `503`, `504`, network errors, timeouts) and model-specific `404`s, while stopping immediately on credential/auth failures (`401`, `403`, non-model `400`).
   - Records `requested_model`, `actual_model`, `fallback_used`, `attempts_count`, `error_category`, and `generated_at` on `AIExplanation`.
   - Receives only verified deterministic findings, statistical summaries, and unknowns; cannot alter `trust_verdict`, invent Flagsmith data, or trigger Flagsmith writes.
   - Automatically degrades to a deterministic narrative (`fallback_deterministic` or `unavailable`) when credentials are omitted or all models fail.

4. **Versioned Persistence, Auth0 & Human-Review Workflow (`backend/app/services/approval_service.py`)**
   - Persists investigations, approvals, feature proposals, and audit logs in SQLite. Alembic revisions define the legacy baseline and organization ownership foundation; migrations are explicit and are never run during application startup.
   - The default `DATABASE_URL` resolves to `backend/flagpilot.db`, with SQLite WAL, foreign keys, and lock timeout settings.
  - Revisions `0003_auth0_memberships` and `0004_verified_proposal_requesters` add local Auth0-subject users/memberships and preserve an explicit distinction between verified creators and legacy request strings. All persistent API routes require a verified Auth0 API access token and active organization membership; organization selectors are server-validated.
  - `Owner`, `Admin`, and `Member` permissions are enforced in the backend. Member history is creator-limited; audit and decision controls require Owner/Admin.
  - Owner bootstrap is an explicit CLI action requiring an existing signed-in user and interactive confirmation. Invitations are not sent.
  - Flagsmith is read-only. Approval/rejection records the decision and audit event in the same database transaction and never executes a lifecycle write. `ALLOW_FLAGSMITH_WRITES` rejects attempts to enable writes.

5. **Frontend (`frontend/src/`)**
   - Built with React 18, TypeScript, Tailwind CSS v4, and Framer Motion (`reducedMotion="user"`).
   - Horizontal top navigation bar (no left sidebar), midnight-black `#050606` surfaces, electric lime `#B7FF3C` highlights, coral `#FF786E` alerts, layered 3D glass depth cards, and pixel-inspired telemetry indicators.

## Known Limitations

- Auth0 tenant, SPA, API audience, database connection, and Google social connection require manual Dashboard configuration; no real login was verified. Production-ready status remains false until operations and deployment requirements are reviewed.
- Flagsmith credentials remain process-wide and are permitted only for the existing `local-development` organization; other organizations fail closed until per-organization integration credentials exist.

- `FlagsmithConnector.list_features()` follows Flagsmith `next` pagination links up to a 100-page safety cap per endpoint and restricts links to the configured Flagsmith API origin; other Flagsmith list endpoints (`list_experiments()`, `discover_environments()`, `audit_logs`) still read only the first page.
