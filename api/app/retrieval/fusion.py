"""Reciprocal Rank Fusion: merge ranked lists using ranks only, never raw scores.

Why RRF: cosine similarity (0..1) and ts_rank (unbounded, length-dependent) live on different
scales; normalising them is fragile. RRF only needs each method's order:

    score(item) = sum over lists of 1 / (k + rank)      (rank starts at 1)

An item found by both methods outranks one found by only one, which is exactly the behaviour
we want from hybrid search. k=60 is the value from the original paper (Cormack et al., 2009).
"""

from collections.abc import Hashable, Sequence


def reciprocal_rank_fusion[T: Hashable](
    ranked_lists: Sequence[Sequence[T]], *, k: int
) -> list[tuple[T, float]]:
    if k <= 0:
        raise ValueError("k must be positive")
    scores: dict[T, float] = {}
    for ranked in ranked_lists:
        seen: set[T] = set()
        for rank, item in enumerate(ranked, start=1):
            if item in seen:
                continue  # a duplicate keeps only its best rank
            seen.add(item)
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    # sorted() is stable, so ties keep first-seen order
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
