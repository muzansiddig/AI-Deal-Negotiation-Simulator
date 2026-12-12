# Security Model — NexaNegotiation

## 1. Multi-Tenant Isolation (Defense in Depth)
1. **Application Membership Gate (`deps.py`):** Every authenticated request checks `organization_memberships` under `app.current_user_id` before elevating transaction context to `app.current_org_id`.
2. **Database Fail-Closed RLS:** Runtime role `nexa_app` has `NOSUPERUSER NOBYPASSRLS`. Every tenant table has `ENABLE` + `FORCE ROW LEVEL SECURITY`. Cross-tenant reads/writes return 0 rows or fail at PostgreSQL level even if an ORM query omits a `WHERE organization_id = ...` clause.
3. **Webhook Tenant Resolution (`resolve_webhook_account`):** Unauthenticated Telegram webhooks never bypass RLS on tables directly. Instead, a tightly scoped `SECURITY DEFINER` PostgreSQL function validates `(account_id, sha256(X-Telegram-Bot-Api-Secret-Token))` against `status = 'CONNECTED'` and returns **only** `organization_id` (or `NULL` on any mismatch, preventing account enumeration). All subsequent queries run under standard fail-closed RLS.

## 2. Authentication, Secrets & Cryptography
- **Passwords:** Argon2id (`argon2-cffi`).
- **Tokens:** Short-lived JWT access tokens (`30 min`) + refresh tokens (`7 days`) signed with `JWT_SECRET_KEY`.
- **Channel Secrets at Rest:** Bot tokens are encrypted via Fernet (`CREDENTIALS_ENCRYPTION_KEY`, SHA-256 derived 32-byte key) in `connected_accounts.credentials_encrypted`. Plaintext tokens are never returned by APIs or written to audit logs.
- **Webhook Secrets:** Generated with `secrets.token_urlsafe(24)`, returned once at connection time, and stored exclusively as SHA-256 hashes (`webhook_secret_hash`).

## 3. RBAC Enforcement
- Six explicit roles with a code-defined permission matrix (`backend/app/core/rbac.py`).
- Privilege escalation prevention: `can_assign_role()` blocks non-`OWNER` users from assigning `OWNER` or equal/higher roles.
- Sensitive endpoints (`policy:update`, `approval:decide`, `channel:manage`, `kb:manage`, `audit:read`) enforce explicit permission dependencies.

## 4. AI & Prompt-Injection Security
- Untrusted customer messages and KB chunks are scanned by `sanitizer.py` (English + Arabic override phrases, role-spoofing markers, policy-bypass attempts) and wrapped in XML boundary tags.
- Prompt-injection flags automatically force `REQUIRE_APPROVAL` and set `injection_detected=true` in `ai_usage_logs`.
- All financial calculations, utility scoring, and discount limits run in deterministic Python code outside LLM control.
