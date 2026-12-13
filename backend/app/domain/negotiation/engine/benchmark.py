"""Round-robin tournament on fixed seeded scenarios, with dev/test split.
No-deal payoff = BATNA (reservation), so 'surplus' = payoff - reservation >= 0 for any sane agent."""
from __future__ import annotations

from collections import defaultdict
import statistics
import sys
import time

from .agents import ALL_AGENTS
from .domain import joint_points, make_scenario, nash_point, pareto_distance, pareto_frontier
from .protocol import negotiate

DEV_SEEDS = list(range(100, 130))
TEST_SEEDS = list(range(900, 960))


def run(seeds, agent_classes=ALL_AGENTS, max_steps: int = 40):
    stats: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for s in seeds:
        scn = make_scenario(s)
        pts = joint_points(scn)
        front = pareto_frontier(pts)
        ns = nash_point(scn)
        assert ns is not None
        ns_prod = (ns[0] - scn.profile_a.reservation) * (ns[1] - scn.profile_b.reservation)
        for ca in agent_classes:
            for cb in agent_classes:
                if ca is cb:
                    continue
                r = negotiate(scn, ca, cb, max_steps, seed=s)
                ua = scn.profile_a.utility(r.bid) if (r.agreed and r.bid is not None) else scn.profile_a.reservation
                ub = scn.profile_b.utility(r.bid) if (r.agreed and r.bid is not None) else scn.profile_b.reservation
                for cls, u, res in ((ca, ua, scn.profile_a.reservation), (cb, ub, scn.profile_b.reservation)):
                    d = stats[cls.__name__]
                    d["surplus"].append(u - res)
                    d["agree"].append(1.0 if r.agreed else 0.0)
                    if r.agreed:
                        d["pareto_dist"].append(pareto_distance(ua, ub, front))
                        if ns_prod > 0:
                            d["nash_ratio"].append(
                                ((ua - scn.profile_a.reservation) * (ub - scn.profile_b.reservation)) / ns_prod
                            )
                        d["steps"].append(float(r.steps))
    return stats


def table(stats) -> str:
    rows = []
    for name, d in stats.items():
        def mean_of(k: str, data=d) -> float:
            return statistics.mean(data[k]) if data[k] else float("nan")

        rows.append((name, mean_of("surplus"), mean_of("agree"), mean_of("pareto_dist"), mean_of("nash_ratio"), mean_of("steps")))
    rows.sort(key=lambda r: -r[1])
    out = f"{'agent':<12}{'surplus':>9}{'agree%':>8}{'pareto_d':>10}{'nash_ratio':>12}{'steps':>7}\n"
    for r in rows:
        out += f"{r[0]:<12}{r[1]:>9.3f}{r[2]*100:>7.0f}%{r[3]:>10.3f}{r[4]:>12.3f}{r[5]:>7.1f}\n"
    return out


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "test"
    seeds = DEV_SEEDS if which == "dev" else TEST_SEEDS
    t0 = time.time()
    print(f"[{which}] {len(seeds)} scenarios")
    print(table(run(seeds)))
    print(f"{time.time() - t0:.1f}s")
