# NexaNegotiation — Multi-Issue Negotiation Intelligence Engine

## 1. Domain Design (`backend/app/domain/negotiation/`)
All negotiation math runs in pure Python with zero database, HTTP, or LLM dependencies.

### Weighted Multi-Issue Utility
$$U(x) = \sum_{i=1}^{n} w_i \cdot u_i(x_i), \quad \sum w_i = 1,\; w_i \in (0, 1]$$

Supported per-issue utility functions (`utility.py`):
- `LINEAR`: Normalized interpolation between reservation (0.0) and target (1.0).
- `PIECEWISE_LINEAR`: Interpolated across arbitrary sorted `(x, u)` breakpoints.
- `THRESHOLD`: Step/cliff function for hard deadlines or SLA floors.
- `NONLINEAR`: Power curve $u_{\text{linear}}^{\alpha}$ for diminishing/accelerating marginal utility.
- `CATEGORICAL`: Explicit option-to-utility mapping (e.g., `ANNUAL_UPFRONT: 1.0`, `NET_30: 0.7`, `NET_60: 0.3`).

### Honest ZOPA (`zopa.py`)
- In `LIVE` mode, counterparty reservation bounds are unknown unless explicitly supplied; the engine returns `status: "INSUFFICIENT_DATA"` and `zopa_exists: null` rather than fabricating private data.
- In `SIMULATION` mode, ZOPA is calculated transparently from the simulation opponent's configured bounds (`source_basis: "KNOWN_SIMULATION"`).

### Explicit State Machine (`state_machine.py`)
`CREATED` → `INITIALIZED` → `NEGOTIATING` → `ACCEPTED` | `REJECTED` | `DEADLOCK` | `EXPIRED` | `CANCELLED`.
Terminal states reject all further transitions; concurrent modifications are guarded via optimistic `version` checks (HTTP `409 Conflict`).

### Simulation Segregation
`mode = SIMULATION` sessions run against an independent mirrored `OpponentConfig` model (`opponent.py`) and **never** mutate live `deals.status` (`WON`/`LOST`).
