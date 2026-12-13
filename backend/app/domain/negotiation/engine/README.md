# Nexa Negotiation Engine v2 (`app.domain.negotiation.engine`)

Deterministic multi-issue negotiation core (zero external dependencies; LLM never sits inside the decision loop).

## Architecture Boundary
- **Engine (`app.domain.negotiation.engine`)**: Decides (`offer` / `accept` / `walk`), updates HardHeaded frequency opponent weights + Bayesian reservation estimate, searches Pareto-optimal logrolling bids, and enforces BATNA guardrails.
- **LLM (`render.build_llm_prompt` / `TemplateRenderer`)**: Verbalizes the already-decided `Action` only.

| Module | Responsibility |
|---|---|
| `domain.py` | Issues, additive utility profiles, BATNA, ZOPA, Pareto frontier, Nash bargaining point, seeded scenario generator |
| `opponent.py` | Online frequency opponent model + Bayesian reservation-level estimator |
| `agents.py` | `NexaAgent` (v2) + 6 baselines (`Boulware`, `Conceder`, `Linear`, `TitForTat`, `Hardliner`, `Random`) |
| `protocol.py` | Alternating-offers `negotiate()` + `Session` integration entrypoint |
| `guardrails.py` | BATNA floor check (`check_action`), EN/AR prompt-injection heuristic (`detect_injection`), private-leak check (`leaks_private`) |
| `render.py` | `build_llm_prompt` + Arabic/English `TemplateRenderer` |
| `analysis.py` | Post-session `debrief()` (value left on table, Pareto distance, Nash reference, AR/EN insights) |
| `benchmark.py` | Round-robin tournament with held-out `DEV_SEEDS` / `TEST_SEEDS` split |

## CLI Usage
```bash
cd backend
python -m app.domain.negotiation.engine.benchmark test
pytest tests/unit/test_nexa_engine.py -v
```

## Known Scope Limits
- Against a pure `Hardliner`, agreement rate is structurally capped (~57–68%) because some scenarios have no bid satisfying a 0.85 hardliner floor.
- Scenarios use additive linear utilities across 3–4 discrete issues (5 values each); larger domains (>6 issues) or nonlinear curves remain outside this discrete module (covered by `app.domain.negotiation.utility`).
