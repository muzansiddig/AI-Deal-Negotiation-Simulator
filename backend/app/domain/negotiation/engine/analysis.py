"""Post-session debrief: where value was left on the table, and why."""
from __future__ import annotations

from typing import Any

from .domain import Bid, Scenario, nash_point, pareto_distance, pareto_frontier

_T = {
    "ar": {
        "nodeal_zopa": "لم يحدث اتفاق رغم وجود صفقات تُفيد الطرفين. ضيّعتما قيمة كان يمكن اقتسامها.",
        "nodeal": "لم يحدث اتفاق، ولم تكن هناك صفقة تُفيد الطرفين أصلاً.",
        "left": "كان بإمكانك تحسين نتيجتك بمقدار {x:.0%} دون الإضرار بالطرف الآخر، بتغيير: {issues}.",
        "pareto": "الصفقة على الحدّ الأمثل (باريتو): لا توجد صفقة أفضل للطرفين معاً.",
        "nash": "أعدل صفقة ممكنة (Nash) كانت ستعطيك {mine:.0%} مقابل {theirs:.0%} للطرف الآخر.",
        "first": "أول عرض لك كان بقيمة {x:.0%} من أقصى منفعتك، و{y:.0%} في آخر عرض.",
    },
    "en": {
        "nodeal_zopa": "No deal, although mutually beneficial deals existed. Shareable value was lost.",
        "nodeal": "No deal, and no mutually beneficial deal existed.",
        "left": "You could have improved your outcome by {x:.0%} without hurting the other side by changing: {issues}.",
        "pareto": "The deal is Pareto-optimal: no deal is better for both sides.",
        "nash": "The fairest feasible deal (Nash) would have given you {mine:.0%} vs {theirs:.0%} for them.",
        "first": "Your first offer was worth {x:.0%} of your max utility, your last {y:.0%}.",
    },
}


def debrief(
    scn: Scenario,
    history: list[tuple[int, Bid]],
    deal: Bid | None,
    me: str = "a",
    lang: str = "ar",
) -> dict[str, Any]:
    """Provide history as [(0|1, bid)]; me='a' -> player index 0, me='b' -> index 1."""
    mine, theirs = (scn.profile_a, scn.profile_b) if me == "a" else (scn.profile_b, scn.profile_a)
    idx = 0 if me == "a" else 1
    pts = [(mine.utility(b), theirs.utility(b), b) for b in scn.domain.all_bids()]
    front = pareto_frontier(pts)
    tr = _T["ar" if lang == "ar" else "en"]
    out: dict[str, Any] = {"agreed": deal is not None, "insights": []}
    my_offers = [mine.utility(b) for w, b in history if w == idx]
    out["my_offer_utilities"] = my_offers
    if my_offers:
        out["insights"].append(
            tr["first"].format(x=my_offers[0] / sum(mine.weights), y=my_offers[-1] / sum(mine.weights))
        )
    zopa = any(a >= mine.reservation and b >= theirs.reservation for a, b, _ in pts)
    if deal is None:
        out["insights"].append(tr["nodeal_zopa"] if zopa else tr["nodeal"])
        out["missed_deal"] = zopa
        return out
    um, uo = mine.utility(deal), theirs.utility(deal)
    out.update(my_utility=um, their_utility=uo, pareto_distance=pareto_distance(um, uo, front))
    better = [p for p in pts if p[1] >= uo - 1e-9 and p[0] > um + 1e-9]
    out["value_left_on_table"] = max((p[0] for p in better), default=um) - um
    if better and out["value_left_on_table"] > 0.01:
        best = max(better, key=lambda p: p[0])
        diff = [
            f"{i.name}: {i.values[d]} → {i.values[bv]}"
            for i, d, bv in zip(scn.domain.issues, deal, best[2], strict=True)
            if d != bv
        ]
        out["improving_bid"] = best[2]
        out["insights"].append(
            tr["left"].format(x=out["value_left_on_table"], issues="، ".join(diff) if lang == "ar" else ", ".join(diff))
        )
    else:
        out["insights"].append(tr["pareto"])
    ns = nash_point(scn)
    if ns is not None:
        a, b, _ = ns
        out["nash_reference"] = (a, b) if me == "a" else (b, a)
        out["insights"].append(tr["nash"].format(mine=out["nash_reference"][0], theirs=out["nash_reference"][1]))
    return out
