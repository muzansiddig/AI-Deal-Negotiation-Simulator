"""Opponent modelling: frequency model (issue weights + value preferences) and a Bayesian
estimate of the opponent's reservation level. Lightweight, online, no training data needed."""
from __future__ import annotations

from collections.abc import Sequence
import math

from .domain import Bid


class OpponentModel:
    def __init__(
        self,
        sizes: Sequence[int],
        delta: float = 0.1,
        alpha: float = 2.0,
        k: float = 8.0,
        decay: float = 1.0,
    ) -> None:
        self.n = len(sizes)
        self.counts: list[list[float]] = [[0.0] * s for s in sizes]
        self.w = [1.0 / self.n] * self.n
        self.prev: Bid | None = None
        self.delta, self.alpha, self.k, self.decay = delta, alpha, k, decay
        self.grid = [i * 0.05 for i in range(20)]
        self.logp = [0.0] * len(self.grid)

    def est(self, bid: Bid) -> float:
        """Estimated opponent utility in [0,1] (relative scale)."""
        s = 0.0
        for i, v in enumerate(bid):
            m = max(self.counts[i])
            s += self.w[i] * ((self.counts[i][v] + 1) / (m + 1))
        return s

    def update(self, bid: Bid, t: float) -> None:
        if self.decay < 1.0:  # recent offers matter more (opponents drift)
            self.counts = [[c * self.decay for c in row] for row in self.counts]
        for i, v in enumerate(bid):
            self.counts[i][v] += 1
        if self.prev is not None:
            # issues the opponent does not change are probably important to it (HardHeaded-style)
            for i in range(self.n):
                if self.prev[i] == bid[i]:
                    self.w[i] += self.delta * (1.0 - t**self.alpha)
            s = sum(self.w)
            self.w = [x / s for x in self.w]
        self.prev = bid
        u = self.est(bid)
        # an opponent never offers below its own reservation -> penalise hypotheses r > u(offer)
        for j, r in enumerate(self.grid):
            self.logp[j] -= self.k * max(0.0, r - u)

    def reservation_estimate(self) -> float:
        m = max(self.logp)
        ws = [math.exp(x - m) for x in self.logp]
        return sum(w * r for w, r in zip(ws, self.grid, strict=True)) / sum(ws)
