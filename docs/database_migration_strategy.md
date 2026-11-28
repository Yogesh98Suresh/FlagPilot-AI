# FlagPilot AI — Database Reliability & Tenant Schema Foundation

## Current runtime behavior

- SQLite remains the default backend at `backend/flagpilot.db`. `DATABASE_URL` can select another SQLite path or SQLAlchemy-supported database URL; relative SQLite paths are anchored to `backend/`.
- SQLite connections enable foreign keys, WAL journaling, normal synchronous mode, and a five-second busy timeout.
- Application startup does not create, stamp, or migrate database tables. Persistence requests fail with `503 database_migration_required` until Alembic head `0004_verified_proposal_requesters` is installed.
- The local tenant bootstrap ID is `org_local_development` (`local-development` slug). It is a data ownership label, not an authenticated organization or an access-control boundary.
- Existing HTTP routes do not accept organization IDs. Organization filtering is only activated by trusted server code using `organization_context`; authentication and membership resolution must be added in Phase 4B before binding request identity to that context.

## Alembic layout and revisions

- `backend/alembic.ini` and `backend/alembic/env.py` configure migration discovery, model metadata, and the configured database URL.
- `0001_initial_schema` describes the schema that predates Alembic: investigations, approvals, audit logs, and feature proposals.
- `0002_organization_foundations` creates `organizations`, adds a non-null organization foreign key and index to each persistent record table, assigns all legacy records to the local-development organization, and adds pending proposal fingerprints with a partial unique index.
- `0003_auth0_memberships` adds Auth0-subject users, organization memberships, actor-subject audit attribution, and investigation requester attribution. It never assigns a role or membership automatically.
- `0004_verified_proposal_requesters` adds an explicit verified-creator marker. Existing requester strings are preserved but marked unverified; authenticated decisions fail closed for those legacy proposals.
- The migration refuses to create the uniqueness index if existing pending rows collide. Resolve those records explicitly before retrying; it never deletes or rewrites proposal statuses.
- SQLite migration operations preserve the original investigation/approval foreign key and run a foreign-key check. Downgrading the tenant revision is refused if non-local organizations exist.

## New database setup

From `backend/` with the project's virtual environment active:

```powershell
python -m pip install -r requirements.txt
alembic upgrade head
```

On Windows, use `\.venv\Scripts\python.exe -m alembic upgrade head` if the environment is not activated. Run `alembic current` to verify the revision. Then start the backend.

## Existing pre-Alembic database

Do not stamp until the database schema is confirmed to match `0001_initial_schema`. First stop the backend and any other process writing to the database. Create a unique timestamped backup using SQLite's online backup API (this incorporates WAL content), then verify the backup with `PRAGMA quick_check`, table names, row counts, and the proposal ID/status pairs.

After backup verification, from `backend/`:

```powershell
alembic stamp 0001_initial_schema
alembic upgrade head
alembic current
```

`stamp` only records the baseline revision; it does not create or alter the legacy tables. The following `upgrade` applies the organization backfill and ownership schema. These commands are deliberately manual; the application never runs them at startup. For a non-default database URL, set `DATABASE_URL` in the process environment before invoking Alembic.

### Safe backup example

Run from the repository root after stopping writers. Choose a new destination for every backup; this example uses a UTC timestamp and refuses to overwrite one:

```python
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

source = Path("backend/flagpilot.db").resolve()
backup = Path("backend") / ("backup_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")) / "flagpilot.db"
backup.parent.mkdir(parents=True, exist_ok=False)
with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as src:
    with sqlite3.connect(backup) as dst:
        src.backup(dst)
with sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True) as check:
    assert check.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    print(check.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall())
```

Compare counts and proposal IDs/statuses before proceeding. The repository ignores `backend/backup_*` directories.

## Phase 4B migration from revision 0002

For a database already at `0002_organization_foundations`, stop all writers and take a new timestamped SQLite online backup with Python `sqlite3.Connection.backup()` (which includes committed WAL content). Verify `PRAGMA quick_check`, table names, record counts, original proposal IDs/statuses, organization ownership, and `PRAGMA foreign_key_check` for source and backup. Then explicitly run from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

Confirm revision `0004_verified_proposal_requesters` and recheck counts and IDs. Startup never runs these commands. Do not stamp an already versioned database again.

## Verification and rollback

After migration, verify `alembic current`, `PRAGMA quick_check`, `PRAGMA foreign_key_check`, table counts, the local organization row, and all `organization_id` values. For the current local dataset, retain the verified original counts and both feature proposal IDs/statuses as the comparison baseline.

The identity revisions can be rolled back on disposable/test databases only when no user, membership, verified actor, or verified creator attribution would be discarded; the migrations refuse when identity data exists. The tenant revision can be rolled back on a disposable/test database with `alembic downgrade 0001_initial_schema`; this removes tenant columns/indexes and the bootstrap organization while preserving legacy record tables and contents. Do not use downgrade as a substitute for restoring a production backup. To restore, stop writers, restore the verified backup into a separate SQLite file using SQLite's backup API, verify it, archive the current database and WAL sidecars, then point `DATABASE_URL` to the verified restore. Never copy only the main database file while WAL writers are active.

## Existing persistence constraints

SQLite WAL is appropriate for this single-process local deployment. Before multi-instance production use, plan a reviewed PostgreSQL cutover, connection-pool settings, managed backups, and restore drills. Alembic now provides schema versioning; it does not itself migrate existing data between database engines.
