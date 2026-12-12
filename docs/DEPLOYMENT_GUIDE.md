# Deployment Guide — NexaNegotiation

## 1. Local / Single-Host Docker Compose Deployment
```bash
cp .env.example .env
# Edit .env and replace all dev secrets (JWT_SECRET_KEY, CREDENTIALS_ENCRYPTION_KEY, Postgres passwords)
docker compose up -d --build
```

Services started by `docker-compose.yml`:
- `postgres`: PostgreSQL 16 initialized via `infra/postgres/init-roles.sql` (`nexa_admin` owner + `nexa_app` `NOBYPASSRLS` runtime role).
- `backend`: FastAPI + Uvicorn (Python 3.12 slim image) listening on port `8000` (health check: `GET /api/v1/health`).
- `frontend`: Multi-stage Vite build served by Nginx on port `5173`.

## 2. Running Database Migrations
Always run Alembic using `MIGRATION_DATABASE_URL` (`nexa_admin`):
```bash
docker compose exec backend alembic upgrade head
```

## 3. Connecting a Live Telegram Bot Webhook
1. Create a bot with `@BotFather` and obtain `bot_token`.
2. In NexaNegotiation **Social Channels**, connect the bot and copy the one-time `webhook_secret_once` and `webhook_endpoint_path` (`/api/v1/webhooks/telegram/{account_id}`).
3. Register the webhook over HTTPS:
```bash
curl -X POST "https://api.telegram.org/bot<BOT_TOKEN>/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://<YOUR_PUBLIC_HTTPS_DOMAIN>/api/v1/webhooks/telegram/<ACCOUNT_ID>",
    "secret_token": "<WEBHOOK_SECRET_ONCE>"
  }'
```
4. Set `TELEGRAM_LIVE_DELIVERY=true` in `.env` when deploying with outbound internet access to `api.telegram.org`.

## 4. Production Hardening Checklist
- Replace all default passwords and cryptographic keys in `.env` (`>= 32` random bytes for `JWT_SECRET_KEY` and `CREDENTIALS_ENCRYPTION_KEY`).
- Terminate TLS at a reverse proxy (Caddy / Nginx / Cloud Load Balancer) before exposing `/api/v1/webhooks/telegram/*`.
- Restrict `CORS_ORIGINS` strictly to the production frontend origin.
- Verify `nexa_app` role has `rolsuper = false` and `rolbypassrls = false`.
- Configure automated PostgreSQL backups and monitor `/api/v1/health` + `ai_usage_logs`.
