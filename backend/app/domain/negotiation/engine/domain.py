"""Negotiation domain: issues, preference profiles (utility + BATNA), scenarios, Pareto/Nash analysis."""
from __future__ import annotations

from dataclasses import dataclass
import itertools
import math
import random

Bid = tuple[int, ...]  # index of the chosen value for each issue


@dataclass(frozen=True)
class Issue:
    name: str
    values: tuple[str, ...]


@dataclass(frozen=True)
class Profile:
    """Additive utility: U(bid) = sum_i w_i * eval_i[v_i]. `reservation` is the BATNA expressed as utility."""

    weights: tuple[float, ...]
    evals: tuple[tuple[float, ...], ...]
    reservation: float

    def utility(self, bid: Bid) -> float:
        return sum(w * self.evals[i][v] for i, (w, v) in enumerate(zip(self.weights, bid, strict=True)))


@dataclass(frozen=True)
class Domain:
    issues: tuple[Issue, ...]

    def all_bids(self) -> list[Bid]:
        return list(itertools.product(*[range(len(i.values)) for i in self.issues]))

    def describe(self, bid: Bid) -> dict[str, str]:
        return {iss.name: iss.values[v] for iss, v in zip(self.issues, bid, strict=True)}


@dataclass(frozen=True)
class Scenario:
    name: str
    domain: Domain
    profile_a: Profile
    profile_b: Profile


ISSUE_LIBRARY = (
    Issue("price", ("80", "90", "100", "110", "120")),
    Issue("delivery", ("7d", "14d", "21d", "30d", "45d")),
    Issue("payment", ("prepay", "net15", "net30", "net45", "net60")),
    Issue("warranty", ("none", "6m", "12m", "24m", "36m")),
)


def _norm(vals: list[float]) -> tuple[float, ...]:
    lo, hi = min(vals), max(vals)
    return tuple((v - lo) / (hi - lo) for v in vals)


def pareto_frontier(points: list[tuple[float, float, Bid]]) -> list[tuple[float, float, Bid]]:
    """points: list of (ua, ub, bid). Returns the non-dominated subset."""
    out: list[tuple[float, float, Bid]] = []
    best = -1.0
    for p in sorted(points, key=lambda p: (-p[0], -p[1])):
        if p[1] > best + 1e-12:
            out.append(p)
            best = p[1]
    return out


def joint_points(scn: Scenario) -> list[tuple[float, float, Bid]]:
    return [(scn.profile_a.utility(b), scn.profile_b.utility(b), b) for b in scn.domain.all_bids()]


def nash_point(scn: Scenario) -> tuple[float, float, Bid] | None:
    """Bid maximizing (ua-ra)(ub-rb) over bids that beat both BATNAs. None if no ZOPA."""
    ra, rb = scn.profile_a.reservation, scn.profile_b.reservation
    feas = [p for p in joint_points(scn) if p[0] >= ra and p[1] >= rb]
    if not feas:
        return None
    return max(feas, key=lambda p: (p[0] - ra) * (p[1] - rb))


def pareto_distance(ua: float, ub: float, front: list[tuple[float, float, Bid]]) -> float:
    return min(math.hypot(ua - f[0], ub - f[1]) for f in front)


def make_scenario(seed: int, n_issues: int = 4, n_values: int = 5) -> Scenario:
    """Random multi-issue scenario with a guaranteed ZOPA. Each issue is either opposed (distributive)
    or independent (integrative) between the sides, so logrolling gains exist."""
    base = random.Random(seed)
    issues = ISSUE_LIBRARY[:n_issues]
    for _ in range(500):
        rng = random.Random(base.random())

        def weights(r: random.Random = rng) -> tuple[float, ...]:
            exp_vals = [r.expovariate(1.0) for _ in range(n_issues)]
            total = sum(exp_vals)
            return tuple(x / total for x in exp_vals)

        ea = [_norm([rng.random() for _ in range(n_values)]) for _ in range(n_issues)]
        eb = [
            tuple(1 - x for x in ea[i]) if rng.random() < 0.5 else _norm([rng.random() for _ in range(n_values)])
            for i in range(n_issues)
        ]
        pa = Profile(weights(), tuple(ea), round(rng.uniform(0.25, 0.55), 3))
        pb = Profile(weights(), tuple(eb), round(rng.uniform(0.25, 0.55), 3))
        scn = Scenario(f"scn-{seed}", Domain(tuple(issues)), pa, pb)
        if any(a >= pa.reservation and b >= pb.reservation for a, b, _ in joint_points(scn)):
            return scn
    raise RuntimeError("could not generate scenario with ZOPA")
