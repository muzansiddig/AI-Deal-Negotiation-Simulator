# Environment Variables Reference — NexaNegotiation

| Variable | Required | Default (Dev Only) | Description |
|---|---|---|---|
| `APP_ENV` | No | `development` | Environment label (`development`, `staging`, `production`). |
| `DATABASE_URL` | **Yes** | `postgresql+psycopg://nexa_app:...@localhost:5433/nexanegotiation` | Runtime DB URL using non-superuser `nexa_app` (`NOBYPASSRLS`). |
| `MIGRATION_DATABASE_URL` | **Yes** | `postgresql+psycopg://nexa_admin:...@localhost:5433/nexanegotiation` | Alembic DDL migration URL using table-owner `nexa_admin`. |
| `JWT_SECRET_KEY` | **Yes** | dev placeholder | HS256 signing key (`>= 32` cryptographically random bytes in production). |
| `CREDENTIALS_ENCRYPTION_KEY` | **Yes** | dev placeholder | Secret used to derive Fernet key for `connected_accounts.credentials_encrypted`. |
| `CORS_ORIGINS` | No | `http://localhost:5173,http://localhost:3000` | Comma-separated list of allowed frontend origins. |
| `OPENAI_API_KEY` | Optional | unset | Enables live OpenAI Chat Completions calls. When unset, uses transparent `deterministic-grounded-fallback`. |
| `OPENAI_MODEL` | Optional | `gpt-4o-mini` | Model ID passed to OpenAI API when `OPENAI_API_KEY` is set. |
| `TELEGRAM_LIVE_DELIVERY` | Optional | `false` | Set `true` to dispatch outbound Telegram messages to `api.telegram.org`. When `false`, outbound messages are persisted with mode `OFFLINE_RECORDED`. |
| `PUBLIC_WEBHOOK_BASE_URL` | Optional | empty | Public HTTPS origin used to auto-populate `connected_accounts.webhook_url`. |
| `VITE_API_BASE_URL` | Frontend | `http://localhost:8000/api/v1` | Backend API base URL consumed by the React SPA. |
