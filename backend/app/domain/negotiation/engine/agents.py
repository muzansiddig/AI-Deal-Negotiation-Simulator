"""Agents. NexaAgent (v2) = what survived held-out testing (see README):
  * time-dependent Boulware curve whose toughness adapts to the deadline length (e = e_k / sqrt(max_steps))
  * frequency opponent model (HardHeaded-style) + Bayesian opponent-reservation estimate
  * Pareto-seeking bid choice: among bids at my target utility pick the one best for the opponent (logrolling)
  * acceptance: AC_next (opponent offer >= my current target) + AC_time (last step, if above BATNA)
Tried and REMOVED from defaults because they lowered held-out surplus: Tit-for-Tat blend (w_time<1),
early 'safety' acceptance before the deadline, opponent-exploitation, endgame ultimatum, count decay.
They remain available as constructor options for experiments.
The LLM is NOT in the decision loop: it only verbalises the Action produced here."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import random

from .domain import Bid, Domain, Profile
from .opponent import OpponentModel


@dataclass
class Action:
    kind: str  # "offer" | "accept" | "walk"
    bid: Bid | None = None
    tags: tuple[str, ...] = ()


@dataclass
class Ctx:
    step: int
    max_steps: int
    last_offer: Bid | None

    @property
    def t(self) -> float:
        return min(1.0, self.step / max(1, self.max_steps - 1))

    @property
    def is_last(self) -> bool:
        return self.step >= self.max_steps - 1

    @property
    def steps_left(self) -> int:
        return self.max_steps - 1 - self.step


class BaseAgent:
    name = "base"

    def __init__(self, domain: Domain, profile: Profile, seed: int = 0) -> None:
        self.domain, self.p = domain, profile
        self.rng = random.Random(seed)
        self.bids = domain.all_bids()
        self.u = {b: profile.utility(b) for b in self.bids}
        self.sorted = sorted(self.bids, key=lambda b: self.u[b])
        self.sorted_u = [self.u[b] for b in self.sorted]
        self.umax = self.sorted_u[-1]
        self.res = profile.reservation

    def near(self, target: float, eps: float = 0.03) -> list[Bid]:
        """Bids whose utility is the smallest value >= target, up to +eps."""
        i = min(bisect_left(self.sorted_u, target - 1e-12), len(self.sorted) - 1)
        j = bisect_right(self.sorted_u, self.sorted_u[i] + eps)
        return self.sorted[i:j]

    def curve(self, t: float, e: float, floor: float) -> float:
        return self.umax - (self.umax - floor) * (t ** (1.0 / e))

    def act(self, ctx: Ctx) -> Action:  # pragma: no cover
        raise NotImplementedError


class RandomAgent(BaseAgent):
    name = "Random"

    def act(self, ctx: Ctx) -> Action:
        if ctx.last_offer is not None:
            ul = self.u[ctx.last_offer]
            if ul >= self.res and (ctx.is_last or self.rng.random() < 0.25):
                return Action("accept")
        if ctx.is_last:
            return Action("walk")
        ok = [b for b in self.bids if self.u[b] >= self.res]
        return Action("offer", self.rng.choice(ok))


class TimeAgent(BaseAgent):
    name = "Time"
    e = 1.0

    def act(self, ctx: Ctx) -> Action:
        target = self.curve(ctx.t, self.e, self.res)
        if ctx.last_offer is not None:
            ul = self.u[ctx.last_offer]
            if ul >= self.res and (ctx.is_last or ul >= target):
                return Action("accept")
        if ctx.is_last:
            return Action("walk")
        return Action("offer", self.rng.choice(self.near(target)))


class BoulwareAgent(TimeAgent):
    name, e = "Boulware", 0.2


class ConcederAgent(TimeAgent):
    name, e = "Conceder", 2.5


class LinearAgent(TimeAgent):
    name, e = "Linear", 1.0


class HardlinerAgent(BaseAgent):
    name = "Hardliner"

    def act(self, ctx: Ctx) -> Action:
        target = max(self.res, 0.85)
        if ctx.last_offer is not None and self.u[ctx.last_offer] >= target:
            return Action("accept")
        if ctx.is_last:
            return Action("walk")
        return Action("offer", self.rng.choice(self.near(target)))


class TitForTatAgent(BaseAgent):
    name = "TitForTat"

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.last_own, self.prev_opp = self.umax, None

    def act(self, ctx: Ctx) -> Action:
        conc = 0.0
        if ctx.last_offer is not None:
            ul = self.u[ctx.last_offer]
            if self.prev_opp is not None:
                conc = max(0.0, ul - self.prev_opp)
            self.prev_opp = ul
        target = max(self.res, self.last_own - conc - 0.01)
        if ctx.last_offer is not None:
            ul = self.u[ctx.last_offer]
            if ul >= self.res and (ctx.is_last or ul >= target):
                return Action("accept")
        if ctx.is_last:
            return Action("walk")
        b = self.rng.choice(self.near(target))
        self.last_own = self.u[b]
        return Action("offer", b)


class NexaAgent(BaseAgent):
    name = "Nexa"

    def __init__(
        self,
        domain: Domain,
        profile: Profile,
        seed: int = 0,
        e0: float | None = None,
        w_time: float = 1.0,
        mirror: float = 1.0,
        eps: float = 0.03,
        safety_margin: float = 0.02,
        safety_steps: int = 0,
        e_k: float = 1.0,
        decay: float = 1.0,
        near_w: float = 0.0,
        endgame: bool = False,
        endgame_slack: float = 0.0,
        exploit_k: float = 0.0,
    ) -> None:
        super().__init__(domain, profile, seed)
        self.e0, self.w_time, self.mirror, self.eps, self.e_k = e0, w_time, mirror, eps, e_k
        self.margin, self.safety_steps = safety_margin, safety_steps
        self.near_w, self.endgame, self.slack, self.exploit_k = near_w, endgame, endgame_slack, exploit_k
        self.floor = self.res + 0.01
        self.model = OpponentModel([len(i.values) for i in domain.issues], decay=decay)
        self.last_own, self.prev_opp, self.ema = self.umax, None, 0.0
        self.opp_est_levels: list[float] = []
        self.n = len(domain.issues)

    @property
    def opponent_reservation_estimate(self) -> float:
        return self.model.reservation_estimate()

    def _target(self, t: float, max_steps: int = 40) -> float:
        # horizon-aware toughness: longer deadline -> tougher curve (found empirically, see README)
        base = self.e0 if self.e0 is not None else self.e_k / (max_steps**0.5)
        e = base / (1.0 + self.exploit_k * min(1.0, max(0.0, self.ema) / 0.02))
        time_t = self.curve(t, e, self.floor)
        behav_t = self.last_own - self.mirror * max(0.0, self.ema)  # reciprocate real concessions
        tgt = self.w_time * time_t + (1 - self.w_time) * behav_t
        return max(self.floor, min(self.last_own, tgt))

    def act(self, ctx: Ctx) -> Action:
        if ctx.last_offer is not None:
            lo, ul = ctx.last_offer, self.u[ctx.last_offer]
            self.model.update(lo, ctx.t)
            self.opp_est_levels.append(self.model.est(lo))
            conc = 0.0 if self.prev_opp is None else ul - self.prev_opp
            self.ema = 0.5 * self.ema + 0.5 * conc
            self.prev_opp = ul
        target = self._target(ctx.t, ctx.max_steps)
        if ctx.last_offer is not None:
            ul = self.u[ctx.last_offer]
            if ul >= self.res and (
                ul >= target  # AC_next
                or ctx.is_last  # AC_time (deadline)
                or (ctx.steps_left <= self.safety_steps and ul >= self.res + self.margin)
            ):
                return Action("accept", tags=("ac_next" if ul >= target else "ac_time",))
        if ctx.is_last:
            return Action("walk")
        # Endgame ultimatum: my last proposal -> best bid for me that is at least as good (for the opponent)
        # as the worst offer the opponent itself has made.
        if self.endgame and ctx.steps_left == 1 and len(self.opp_est_levels) >= 3:
            lvl = min(self.opp_est_levels[-3:]) + self.slack
            ok = [b for b in self.bids if self.u[b] >= self.floor and self.model.est(b) >= lvl]
            if ok:
                best = max(ok, key=lambda b: (self.u[b], self.model.est(b)))
                self.last_own = self.u[best]
                return Action("offer", best, ("endgame_ultimatum", "opp_model"))
        cands = self.near(target, self.eps)
        last = ctx.last_offer

        def score(b: Bid) -> float:
            sc = self.model.est(b) + 0.01 * self.rng.random()
            if self.near_w and last is not None:
                sc -= self.near_w * sum(x != y for x, y in zip(b, last, strict=True)) / self.n
            return sc

        best = max(cands, key=score)
        self.last_own = self.u[best]
        return Action("offer", best, ("time_curve", "opp_model", "pareto_seek"))


ALL_AGENTS = [NexaAgent, BoulwareAgent, ConcederAgent, LinearAgent, TitForTatAgent, HardlinerAgent, RandomAgent]
AGENTS_BY_NAME = {cls.__name__: cls for cls in ALL_AGENTS}
