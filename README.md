# FlagPilot AI

**Tagline:** *Don't just find the winner. Verify the experiment.*

FlagPilot AI is an evidence-backed experiment investigation agent integrated with **Flagsmith**. Instead of acting like a generic conversion-rate dashboard, it audits whether an A/B or multivariate experiment's results are actually trustworthy before a team ships a decision.

---

## Why FlagPilot AI Is Different

Traditional feature-flag and analytics views often highlight a "winning variant" from raw conversion percentages even when underlying telemetry is broken. FlagPilot AI performs deterministic statistical and configuration integrity checks grounded in **Flagsmith-specific context**:

- **Traffic Distribution Imbalance (SRM):** Chi-square goodness-of-fit test comparing observed variant exposures against Flagsmith multivariate feature weights.
- **Insufficient Sample Size & Early Peeking:** Estimates required sample per arm (80% power) and computes 95% Wilson confidence intervals.
- **Missing or Silent Metrics:** Flags attached Flagsmith metrics recording 0 events despite active exposures.
- **Suspicious Exposure Patterns:** Detects zero-exposure arms and anomalous exposure spikes.
- **Multi-Variant Experiment Cautions:** Computes pairwise comparison counts and Bonferroni-adjusted significance thresholds.
- **Stale or Incomplete Telemetry:** Flags experiments marked `running` whose latest metric events are >72 hours old.
- **Flagsmith Config & Audit Correlation:** Correlates mid-experiment feature overrides, weight edits, and `EF_VERSION` audit events against anomaly timelines without overclaiming causality.
- **Evidence Completeness Metric:** Reports a deterministic `evidence_completeness_score` (`0.0`–`1.0`) reflecting retrieved telemetry and Flagsmith history coverage rather than a heuristic probability that a verdict is correct.
- **Numerically Stable Extreme Tail Formatting:** Evaluates Chi-square and z-test tail probabilities in log-space so severe SRM p-values (e.g., `1.62e-379`) never underflow to `p=0`.

---

## Real vs. Simulated Functionality

FlagPilot AI strictly separates live Flagsmith integration from its offline demonstration sandbox:

- **Live Mode (`mode=live` or `mode=auto` with `FLAGSMITH_API_TOKEN` configured):**
  - Calls the official Flagsmith Management API v1 (`https://api.flagsmith.com/api/v1` or self-hosted URL) using backend-only `Authorization: Api-Key <token>`.
  - Never fabricates missing results, exposures, or audit logs; unavailable endpoints are surfaced explicitly in `unknowns_and_gaps`.
  - Feature proposal approvals are audit-only. Flagsmith catalogue access is read-only and this milestone never performs Flagsmith writes; `ALLOW_FLAGSMITH_WRITES` is constrained to `false`.
- **Demo Sandbox Mode (`mode=demo` or `mode=auto` without a live token when `DEMO_MODE_ENABLED=true`):**
  - Uses 5 clearly-labeled simulated Flagsmith scenarios (`source_mode="demo"`) demonstrating SRM + config correlation, silent metric instrumentation gaps, underpowered early peeking, 4-arm stale tests, and a healthy trustworthy winner.
  - Approvals in Demo Sandbox simulate the Flagsmith state transition locally (`simulated: true`) without touching any external workspace.

---

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full module breakdown.

- **Backend:** Python, FastAPI, SQLAlchemy + SQLite, Pydantic Settings (`SecretStr`), `httpx`, Pytest.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS v4, Framer Motion, Lucide icons.

---

## Setup & Installation

### 1. Configure Environment

Copy `.env.example` to `.env` in the repository root (or `backend/.env`):

```bash
cp .env.example .env
```

Key variables (all secrets remain backend-only):
- `FLAGSMITH_API_TOKEN`: Flagsmith Organisation API Token (`Organisation -> API Access`). Leave empty to run in Demo Sandbox mode.
- `FLAGSMITH_ENVIRONMENT_API_KEY`: Optional default Flagsmith environment key.
- `FLAGSMITH_PROJECT_ID`: Optional Flagsmith project ID.
- `AI_PROVIDER`: `gemini`, `openai`, or `none`.
- `AI_MODEL`: Primary model (e.g., `gemini-2.5-flash`).
- `AI_AUTO_FALLBACK`: `true` (default) to automatically discover and fall back across compatible Gemini text models.
- `GEMINI_CATALOGUE_CACHE_TTL_SECONDS`: Catalogue cache TTL in seconds (default `1800` = 30 minutes).
- `GEMINI_API_KEY` / `OPENAI_API_KEY`: Optional runtime AI key (backend-only). If omitted, deterministic narratives still run cleanly.
- `ALLOW_FLAGSMITH_WRITES`: Must remain `false`; approval decisions do not execute Flagsmith changes.

### Gemini Model Discovery, Selection & Fallback

When `AI_PROVIDER=gemini` and `GEMINI_API_KEY` is configured:
1. **Discovery & Filtering:** Queries `GET https://generativelanguage.googleapis.com/v1beta/models`, keeps only Gemini models supporting `generateContent` for text, and excludes image-only, audio-only, TTS-only, and embedding models. The catalogue is cached on the backend for 30 minutes (`GEMINI_CATALOGUE_CACHE_TTL_SECONDS=1800`).
2. **Selection Priority:** (1) Configured `AI_MODEL` if compatible, (2) stable Flash models, (3) Flash Lite models, (4) other text-generation models (preferring stable over preview/experimental).
3. **Retry & Rate-Limit Handling:** On transient HTTP `429`/`500`/`502`/`503`/`504`, timeouts, network errors, or model-specific `404`s, FlagPilot applies bounded backoff and moves to the next compatible model (up to `AI_MAX_FALLBACK_MODELS`, never retrying the same failing model repeatedly). Credential failures (`401`, `403`, or non-model `400`) stop immediately.
4. **Deterministic Fallback & Verification:** If the catalogue fails, FlagPilot attempts `AI_MODEL` once; if all models fail, the investigation still completes using the deterministic narrative. Inspect `ai_explanation.requested_model`, `ai_explanation.actual_model`, `ai_explanation.fallback_used`, and `ai_explanation.attempts_count` (or the **AI Explanation Provider** card in Settings) to verify which model actually generated the narrative.

### 2. Backend Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Frontend Setup

```bash
cd frontend
npm install
```

---

## Running the Application

Start the backend API (port `8017`, matching the Vite proxy):

```bash
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8017
```

Before the first start, apply the schema with Alembic. For a new database, run `alembic upgrade head` from `backend/`. For an existing pre-Alembic database, follow the verified backup and explicit baseline instructions in [docs/database_migration_strategy.md](docs/database_migration_strategy.md); startup never stamps or migrates the database automatically. Persistence endpoints return a clear 503 until the database is at the required revision.

Start the frontend dev server (port `5173`, proxies `/api` to `127.0.0.1:8017`):

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173`.

Auth0 must be configured before protected application routes are available. Follow [docs/auth0_phase4b.md](docs/auth0_phase4b.md) for Auth0 Dashboard setup, runtime configuration, and the explicit initial Owner bootstrap procedure. The app fails closed when Auth0 is not configured.

---

## Running Tests & Production Build

Backend tests:

```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Frontend TypeScript check & production build:

```bash
cd frontend
npm test
npm run typecheck
npm run build
```

---

## Known Limitations

- Flagsmith's native Experimentation API (`/environments/{key}/experiments/`) requires Flagsmith Experimentation (Beta) and a connected data warehouse on your Flagsmith plan; if your environment returns 404 for experimentation endpoints, FlagPilot surfaces those gaps honestly.
- The feature catalogue (`GET /api/features`) follows Flagsmith `next` pagination links (capped at 100 pages per endpoint as a loop safeguard and restricted to the configured Flagsmith API origin); other list endpoints such as `/experiments/` and `/environments/` still read only the first page.
- Audit log correlation establishes temporal sequence rather than SDK-level causal proof unless client exposure logs are also correlated.
- No live Flagsmith or Gemini/OpenAI credentials are included in the repository; live external API calls require your own `.env` tokens.
- Authentication and tenant authorization use Auth0 plus local organization memberships. A production rollout still requires Auth0 dashboard setup, initial Owner bootstrap, HTTPS, and production-grade database/operations configuration.
