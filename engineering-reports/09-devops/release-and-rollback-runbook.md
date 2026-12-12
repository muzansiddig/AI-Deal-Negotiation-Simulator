# Phase Nine — CI/CD, Release Policy & Rollback Runbook

## 1. CI Pipeline Architecture (`.github/workflows/ci.yml`)
Every pull request and push to `main` executes three gated jobs:
1. **`backend-quality-and-tests` (Postgres 16 service container):**
   - Initialize `nexa_app` (`NOBYPASSRLS`) via `infra/postgres/init-roles.sql`
   - `ruff check app tests`
   - `alembic upgrade head && alembic downgrade -1 && alembic upgrade head` (`0001`–`0007`)
   - `pytest -v --cov=app.domain --cov=app.core --cov-fail-under=85`
   - `python tests/ai_eval/evaluate_benchmark.py` (1,000-case AI extraction regression gate)
2. **`frontend-quality-and-build`:**
   - `npm ci` (strict lockfile install)
   - `npm audit --audit-level=high` (fails on HIGH/CRITICAL CVEs)
   - `npm test` (Vitest)
   - `npm run typecheck && npm run build`
3. **`container-build-verification`:**
   - `docker compose build backend frontend` (verifies multi-stage runtime Dockerfiles)

## 2. Migration & Rollback Procedure
- **Forward Release:**
  1. Run `bash infra/postgres/backup-restore-drill.sh` (or take snapshot backup) BEFORE schema migration.
  2. Deploy new backend image (`backend/Dockerfile` `target: runtime` runs `alembic upgrade head` via `MIGRATION_DATABASE_URL` before launching Uvicorn).
  3. Probe `GET /api/v1/health` → confirm `{"status": "ok", "database": "connected"}`.
- **Rollback Procedure:**
  1. Stop application container (`docker compose stop backend`).
  2. Roll back schema cleanly one revision at a time: `alembic downgrade <previous_revision>` (e.g., `0007` → `0006` → `0005`; all revisions have tested `downgrade()` blocks).
  3. Redeploy previous pinned container image tag and re-verify `GET /api/v1/health`.

## 3. Remaining DevSecOps Additions
- Add dedicated GitHub Actions jobs for `gitleaks`, `semgrep`, `trivy` (container CVE scan), and `pip-audit` against `backend/requirements.lock`.
- Provision a dedicated Staging environment with TLS termination and protected deployment approvals before any production rollout.
