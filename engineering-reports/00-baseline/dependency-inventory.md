# Dependency Inventory — Phase Zero Baseline Audit

- **Audit Date:** 2026-12-12

---

## 1. Backend Dependencies (`backend/pyproject.toml`)
- **Runtime:** Python `>=3.11` (verified on `3.12.10` host / `3.12-slim` Docker)
- **Lockfile Status:** **MISSING** (P1 risk — unpinned `>=` ranges cause non-deterministic installs across CI and production builds).

### Production Dependencies
| Package | Specifier | Purpose | Risk / Notes |
|---|---|---|---|
| `fastapi` | `>=0.115.0` | REST API framework & OpenAPI generation | Core framework; unpinned upper bound. |
| `uvicorn[standard]` | `>=0.32.0` | ASGI server (`uvloop`, `httptools`) | Core server. |
| `sqlalchemy` | `>=2.0.36` | ORM & SQL Core | Unpinned; Docker pulled `2.1.x`. |
| `psycopg[binary]` | `>=3.2.0` | PostgreSQL 16 DBAPI driver | Binary wheel blocked by Windows Smart App Control in host `.venv`; works cleanly in Linux Docker. |
| `alembic` | `>=1.14.0` | Schema migrations | Core migration tool. |
| `pydantic` | `>=2.10.0` | Request/response & AI schema validation | Core validation. |
| `pydantic-settings` | `>=2.6.0` | Environment-based configuration | Core config. |
| `email-validator` | `>=2.2.0` | RFC email validation | Rejects `.local` TLDs (expected). |
| `pyjwt` | `>=2.10.0` | HS256 JWT signing/verification | Stateless; needs DB-backed revocation for refresh tokens. |
| `argon2-cffi` | `>=23.1.0` | Password hashing (Argon2id) | Strong cryptographic choice. |
| `cryptography` | `>=44.0.0` | Fernet symmetric encryption at rest | Strong cryptographic choice. |
| `httpx` | `>=0.28.0` | HTTP client for OpenAI & Telegram APIs | Also used by Starlette `TestClient` (emits deprecation warning suggesting `httpx2`). |

### Development Dependencies (`[project.optional-dependencies].dev`)
| Package | Specifier | Purpose |
|---|---|---|
| `pytest` | `>=8.3.0` | Test runner |
| `pytest-cov` | `>=6.0.0` | Statement/branch coverage |
| `ruff` | `>=0.8.0` | Linter (currently NOT executed in `.github/workflows/ci.yml`) |

### Missing Recommended Backend Quality / Security Tools
- `hypothesis` (property-based testing)
- `pip-audit` / `safety` (Python CVE scanning)
- `mutmut` (mutation testing on critical domain math)
- `slowapi` or custom Redis/in-memory rate limiter
- `opentelemetry-sdk` + `opentelemetry-instrumentation-fastapi` + `opentelemetry-instrumentation-sqlalchemy`
- Lockfile (`uv.lock` or `pip-compile` `requirements.lock`)

---

## 2. Frontend Dependencies (`frontend/package.json`)
- **Runtime:** Node.js `v24.20.0` (Docker uses `node:22-alpine`), npm `11.19.0`
- **Lockfile Status:** **PRESENT** (`frontend/package-lock.json`)
- **`npm audit` Result (2026-12-12):** **1 HIGH severity vulnerability (`zod <4.6.6`, `GHSA-mrhx-c7xc-m3w5`)**.

### Production Dependencies
| Package | Specifier | Purpose | Security / Audit Status |
|---|---|---|---|
| `react` / `react-dom` | `^18.3.1` | UI runtime | Clean |
| `react-router-dom` | `^7.0.2` | Client routing | Clean |
| `@tanstack/react-query` | `^5.62.7` | Server state & caching | Clean |
| `zustand` | `^5.0.2` | Auth/session client state | Clean |
| `react-hook-form` | `^7.54.1` | Form handling | Clean (underutilized in some pages that use raw `useState`) |
| `@hookform/resolvers` | `^3.9.1` | Zod resolver bridge | Check compatibility if upgrading `zod` to v4 |
| `zod` | `^3.24.1` | Runtime validation | **HIGH VULNERABILITY (`GHSA-mrhx-c7xc-m3w5`)** — memory exhaustion on oversized constrained collections |
| `lucide-react` | `^0.468.0` | Icons | Clean |
| `clsx` / `tailwind-merge` | `^2.1.1` / `^2.5.5` | CSS class utilities | Clean |

### Dev Dependencies
| Package | Specifier | Purpose |
|---|---|---|
| `typescript` | `^5.7.2` | Type checking (`strict: true`) |
| `vite` | `^6.0.3` | Bundler & dev server |
| `@vitejs/plugin-react` | `^4.3.4` | React Fast Refresh |
| `tailwindcss` / `postcss` / `autoprefixer` | `^3.4.16` / `^8.4.49` / `^10.4.20` | Styling |

### Missing Recommended Frontend Quality Tools
- `vitest` + `@testing-library/react` + `jsdom`
- `@playwright/test` + `@axe-core/playwright` (E2E + WCAG 2.2 AA accessibility)
- `eslint` + `eslint-plugin-jsx-a11y`

---

## 3. Infrastructure & Legacy Dependencies
- **PostgreSQL:** `postgres:16-alpine` (Docker image)
- **Legacy Prototype (`legacy-prototype/package.json`):** Zero external npm packages (uses Node.js built-in `node:http`, `node:sqlite`, `node:crypto`, `node:test`). Verified 23/23 passing.
