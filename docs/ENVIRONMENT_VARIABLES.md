# Environment Variables Reference — NexaNegotiation

| Variable | Required | Default (Dev Only) | Description |
|---|---|---|---|
| `APP_ENV` | No | `development` | Environment label (`development`, `staging`, `production`). |
| `DATABASE_URL` | **Yes** | `postgresql+psycopg://nexa_app:...@localhost:5433/nexanegotiation` | Runtime DB URL using non-superuser `nexa_app` (`NOBYPASSRLS`). |
| `MIGRATION_DATABASE_URL` | **Yes** | `postgresql+psycopg://nexa_admin:...@localhost:5433/nexanegotiation` | Alembic DDL migration URL using table-owner `nexa_admin`. |
| `JWT_SECRET_KEY` | **Yes** | dev placeholder | HS256 signing key (`>= 32` cryptographically random bytes in production). |
| `CREDENTIALS_ENCRYPTION_KEY` | **Yes** | dev placeholder | Secret used to derive Fernet key for `connected_accounts.credentials_encrypted`. |
| `CORS_ORIGINS` | No | `http://localhost:5173,http://localhost:3000` | Comma-separated list of allowed frontend origins. |
| `LLM_PROVIDER` | Optional | `deterministic` | Active LLM provider: `deterministic`, `gemini`, `openai`, `anthropic`, or `local` (Ollama/vLLM). Falls back automatically to `deterministic` on missing credentials or runtime failure. |
| `LLM_TIMEOUT_SECONDS` | Optional | `20.0` | HTTP timeout per upstream LLM request. |
| `LLM_MAX_RETRIES` | Optional | `2` | Bounded retries with exponential backoff + jitter on transient 429/5xx/network errors. |
| `GEMINI_API_KEY` | Optional | unset | Enables `GeminiProvider` calls via `x-goog-api-key` header (never query string) when `LLM_PROVIDER=gemini` (or auto-detected if `OPENAI_API_KEY` is unset). |
| `GEMINI_MODEL` | Optional | `gemini-2.5-flash` | Model ID passed to `GeminiProvider`. |
| `GEMINI_BASE_URL` | Optional | `https://generativelanguage.googleapis.com/v1beta` | Base URL for Google Gemini REST API. |
| `OPENAI_API_KEY` | Optional | unset | Enables `OpenAIProvider` Chat Completions calls when `LLM_PROVIDER=openai`. |
| `OPENAI_MODEL` | Optional | `gpt-4o-mini` | Model ID passed to `OpenAIProvider`. |
| `OPENAI_BASE_URL` | Optional | `https://api.openai.com/v1` | Base URL for OpenAI API. |
| `ANTHROPIC_API_KEY` | Optional | unset | Enables `AnthropicProvider` Messages API calls when `LLM_PROVIDER=anthropic`. |
| `ANTHROPIC_MODEL` | Optional | `claude-3-5-haiku-latest` | Model ID passed to `AnthropicProvider`. |
| `LOCAL_LLM_BASE_URL` | Optional | unset | OpenAI-compatible local endpoint (e.g., `http://localhost:11434/v1` for Ollama or vLLM) when `LLM_PROVIDER=local`. |
| `LOCAL_LLM_MODEL` | Optional | `llama3.1:8b` | Local model name for Ollama/vLLM. |
| `LOCAL_LLM_API_KEY` | Optional | `local` | Optional bearer token for local OpenAI-compatible servers. |
| `REDIS_URL` | Optional | empty (`redis://redis:6379/0` in Compose) | Redis connection URL for distributed sliding-window rate limiting. Automatically falls back to in-memory rate limiting when unset or unreachable. |
| `WORKER_POLL_INTERVAL_SECONDS` | Optional | `2.0` | Poll interval in seconds for the standalone `nexa-worker` outbox processor (`python -m app.worker_main`). |
| `OTEL_SERVICE_NAME` | Optional | `nexanegotiation-api` | Service name attached to OpenTelemetry spans. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Optional | empty | Optional OTLP/HTTP trace collector endpoint (e.g., `http://otel-collector:4318/v1/traces`); when unset, OTel API operates cleanly in no-op mode. |
| `METRICS_AUTH_TOKEN` | Recommended (Prod) | empty | Bearer token protecting `GET /metrics`. In production/Vercel when unset, `/metrics` returns `404` and is not publicly routed. |
| `ENABLE_API_DOCS` | Optional | `false` in prod/Vercel, `true` locally | Explicitly enable/disable `/api/v1/docs` and `/api/v1/openapi.json`. Disabled automatically in staging/production/Vercel. |
| `DEMO_LOGIN_ENABLED` | Optional | `true` | Enables `POST /api/v1/auth/demo-login` for one-click sign-in into the isolated demo procurement workspace (`demo@nukhba-procurement.sa`). Set `false` to disable demo login in private enterprise deployments. |
| `TELEGRAM_LIVE_DELIVERY` | Optional | `false` | Set `true` to dispatch outbound Telegram/WhatsApp/Email messages live. When `false`, outbound messages are persisted with mode `OFFLINE_RECORDED`. |
| `PUBLIC_WEBHOOK_BASE_URL` | Optional | empty | Public HTTPS origin used to auto-populate `connected_accounts.webhook_url`. |
| `VITE_API_BASE_URL` | Frontend | `http://localhost:8001` | Backend API base URL consumed by the React SPA. |
