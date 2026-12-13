"""Alternating-offers protocol + Session wrapper (the integration point for the web app)."""
from __future__ import annotations

from dataclasses import dataclass

from .agents import Action, Ctx, NexaAgent
from .domain import Bid, Domain, Profile, Scenario
from .guardrails import check_action


@dataclass
class Result:
    agreed: bool
    bid: Bid | None
    steps: int
    history: list[tuple[int, Bid]]  # (0=A / 1=B, bid)


def negotiate(scn: Scenario, make_a, make_b, max_steps: int = 40, seed: int = 0) -> Result:
    agents = [make_a(scn.domain, scn.profile_a, seed * 2 + 1), make_b(scn.domain, scn.profile_b, seed * 2 + 2)]
    profiles = [scn.profile_a, scn.profile_b]
    last: Bid | None = None
    history: list[tuple[int, Bid]] = []
    for step in range(max_steps):
        i = step % 2
        act = agents[i].act(Ctx(step, max_steps, last))
        if act.kind == "accept" and last is not None:
            return Result(True, last, step, history)
        if act.kind != "offer" or step == max_steps - 1:
            return Result(False, None, step, history)
        check_action(profiles[i], act)  # guardrail: never propose below own BATNA
        last = act.bid
        assert last is not None
        history.append((i, last))
    return Result(False, None, max_steps, history)


class Session:
    """Use in the app: the human (or another agent) sends a bid, the engine answers with an Action.
    The LLM only phrases the returned Action; it never chooses numbers."""

    def __init__(
        self,
        domain: Domain,
        my_profile: Profile,
        agent_cls=NexaAgent,
        max_steps: int = 40,
        seed: int = 0,
        agent_first: bool = True,
    ) -> None:
        self.agent = agent_cls(domain, my_profile, seed)
        self.profile, self.max_steps = my_profile, max_steps
        self.step = 0 if agent_first else 1
        self.last_offer: Bid | None = None
        self.history: list[tuple[str, Bid]] = []
        self.done, self.deal = False, None

    def respond(self, human_bid: Bid | None = None) -> Action:
        if self.done:
            raise RuntimeError("session finished")
        if human_bid is not None:
            self.last_offer = human_bid
            self.history.append(("human", human_bid))
        act = self.agent.act(Ctx(self.step, self.max_steps, self.last_offer))
        if act.kind == "accept":
            self.done, self.deal = True, self.last_offer
        elif act.kind == "walk" or self.step + 1 >= self.max_steps:
            self.done = True
        else:
            check_action(self.profile, act)
            assert act.bid is not None
            self.history.append(("agent", act.bid))
        self.step += 2
        return act
