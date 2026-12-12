# NexaNegotiation

**Multi-Tenant AI Business Communication & Negotiation SaaS Platform**

> Current Status: **Milestone 1 Complete** (Multi-Tenant Foundation, PostgreSQL 16 + Row-Level Security, RBAC, Invitations, Organization Policies, Audit Logs, and React/TypeScript SaaS UI). See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) for the exact roadmap and verification status.

---

## Stack
- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, Argon2id, PyJWT, Fernet encryption, PostgreSQL 16 (with Row-Level Security via `nexa_app` `NOBYPASSRLS`)
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Zustand, React Hook Form, Zod
- **Infrastructure:** Docker Compose, GitHub Actions CI

---

## Local Quick Start (Milestone 1)

### 1. Start PostgreSQL 16 with RLS Roles
```bash
docker compose up -d postgres
```

### 2. Run Backend Migrations & API
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/Mac: source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
OpenAPI docs: `http://localhost:8000/api/v1/docs`

### 3. Run Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`

### 4. Run Tests
```bash
cd backend
pytest -v
```

---

## Legacy Prototype
The earlier Node.js + SQLite Deal Negotiation Simulator prototype and n8n JSON workflows are preserved in `legacy-prototype/`.
