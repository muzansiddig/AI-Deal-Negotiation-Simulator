# Data Validation & Boundary Testing Report — NexaNegotiation

All 20 API boundary/validation cases plus UI form validation checks were executed live against FastAPI Pydantic v2 schemas, PostgreSQL 16 constraints, and React Hook Form + Zod v4 schemas.

## 1. Executed Input Boundary Matrix

| Case ID | Endpoint | Input Condition Tested | Expected | Initial Run | Post-Fix Run | Status |
|---|---|---|---|---|---|---|
| `CUST-IN-EMPTY` | `POST /api/v1/customers` | Empty `display_name: ""` | `422` | `422` | `422` | **PASS** |
| `CUST-IN-WHITESPACE` | `POST /api/v1/customers` | Whitespace-only `"   "` | `422` | **`201` (DEF-003)** | `422` | **FIXED & PASS** |
| `CUST-IN-NULL` | `POST /api/v1/customers` | `display_name: null` | `422` | `422` | `422` | **PASS** |
| `CUST-IN-LONG-5000` | `POST /api/v1/customers` | 5,000-character string | `422` | `422` | `422` | **PASS** |
| `CUST-IN-XSS` | `POST /api/v1/customers` | `<script>alert(1)</script>` | `201` (escaped by React) | `201` | `201` | **PASS** |
| `CUST-IN-SQLI` | `POST /api/v1/customers` | `'; DROP TABLE customers; --` | `201` (parameterized, table intact) | `201` | `201` | **PASS** |
| `CUST-IN-UNICODE` | `POST /api/v1/customers` | `شركة 🏢 日本語 — Ümlaut` | `201` UTF-8 preserved | `201` | `201` | **PASS** |
| `CUST-IN-BAD-EMAIL` | `POST /api/v1/customers` | `invalid@@email` | `422` | `422` | `422` | **PASS** |
| `CUST-IN-WRONGTYPE` | `POST /api/v1/customers` | `["array", "not", "str"]` | `422` | `422` | `422` | **PASS** |
| `LEAD-IN-NEG-VAL` | `POST /api/v1/leads` | `estimated_value: -500` | `422` | `422` | `422` | **PASS** |
| `LEAD-IN-ZERO-VAL` | `POST /api/v1/leads` | `estimated_value: 0` | `201` | `201` | `201` | **PASS** |
| `LEAD-IN-DEC-VAL` | `POST /api/v1/leads` | `estimated_value: 12345.67` | `201` | `201` | `201` | **PASS** |
| `LEAD-IN-HUGE-VAL` | `POST /api/v1/leads` | `estimated_value: 999999999999999999999` | `422` | **`500` (DEF-002)** | `422` | **FIXED & PASS** |
| `LEAD-IN-BAD-UUID` | `POST /api/v1/leads` | `customer_id: "not-a-uuid"` | `422` | `422` | `422` | **PASS** |
| `LEAD-IN-BAD-DATE` | `POST /api/v1/leads` | `expected_close_date: "2026-99-99"` | `422` | `422` | `422` | **PASS** |
| `POL-IN-NEG-DISC` | `PUT /api/v1/organizations/current/policy` | `max_discount_pct: -5` | `422` | `422` | `422` | **PASS** |
| `POL-IN-OVER100-DISC` | `PUT /api/v1/organizations/current/policy` | `max_discount_pct: 105` | `422` | `422` | `422` | **PASS** |
| `POL-IN-APPR-GT-MAX` | `PUT /api/v1/organizations/current/policy` | `approval_threshold (25) > max_discount (10)` | `422` | `422` | `422` | **PASS** |
| `POL-IN-BAD-MODE` | `PUT /api/v1/organizations/current/policy` | `autonomy_mode: "FULL_YOLO"` | `422` | `422` | `422` | **PASS** |
| `MCP-IN-BAD-BATNA` | `POST /api/v1/mcp` | `batna_utility: 1.5` (> 1.0) | JSON-RPC err `422` | `422` | `422` | **PASS** |

## 2. Frontend vs Backend Validation Parity
- `/auth` Register form (Zod v4) rejects empty submission, invalid email (`"Enter a valid email address"`), and password `< 8` chars (`"Password must be at least 8 characters"`) before sending HTTP requests; backend independently enforces identical constraints (`HTTP 422`).
- `/customers` rejects blank submission on both client and server (after `DEF-003` `@field_validator` fix).
- `test_qa_defect_regressions.py` permanently guards `DEF-002` (`MAX_LEAD_ESTIMATED_VALUE = Decimal("999999999999.99")`) and `DEF-003` (whitespace-only `Customer`, `Message`, `Deal` strings) in CI.
