"""Fit score, computed in code from per-requirement verdicts. The LLM never produces a number.

    score = 100 * sum(weight[priority] * credit[verdict]) / sum(weight[priority])

Why these numbers:
- must = 3, nice = 1: missing a required skill should hurt far more than missing a bonus one,
  but a long list of nice-to-haves should still move the score.
- strong = 1, partial = 0.5, missing = 0: "partial" means related or weaker evidence (similar
  tool, fewer years). Half credit is a simple, explainable midpoint.
They are constants, shown in the UI, so anyone can recompute a score by hand.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

Priority = Literal["must", "nice"]
Verdict = Literal["strong", "partial", "missing"]

WEIGHTS: dict[Priority, int] = {"must": 3, "nice": 1}
CREDIT: dict[Verdict, float] = {"strong": 1.0, "partial": 0.5, "missing": 0.0}


@dataclass(frozen=True)
class Fit:
    score: int | None  # 0..100; None when there is nothing to score
    breakdown: dict[str, dict[str, int]] = field(default_factory=dict)
    must_have_gaps: int = 0


def compute_fit(items: list[tuple[Priority, Verdict]]) -> Fit:
    breakdown: dict[str, dict[str, int]] = {p: {v: 0 for v in CREDIT} for p in WEIGHTS}
    earned = total = 0.0
    for priority, verdict in items:
        weight, credit = WEIGHTS[priority], CREDIT[verdict]  # KeyError on unknown values
        earned += weight * credit
        total += weight
        breakdown[priority][verdict] += 1
    if total == 0:
        return Fit(score=None, breakdown=breakdown)
    # Round half up (62.5 -> 63), not Python's banker's rounding (62.5 -> 62).
    score = int(Decimal(100 * earned / total).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return Fit(score=score, breakdown=breakdown, must_have_gaps=breakdown["must"]["missing"])
