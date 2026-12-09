import pytest

from app.retrieval.fusion import reciprocal_rank_fusion


def test_item_found_by_both_methods_beats_single_method_winners() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["c", "d"]], k=60)
    assert fused[0][0] == "c"  # 1/63 + 1/61 > 1/61


def test_score_is_sum_of_reciprocal_ranks() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "b"], ["b"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)


def test_ties_keep_first_seen_order() -> None:
    fused = reciprocal_rank_fusion([["a"], ["b"]], k=60)
    assert [item for item, _ in fused] == ["a", "b"]


def test_empty_lists() -> None:
    assert reciprocal_rank_fusion([], k=60) == []
    assert reciprocal_rank_fusion([[], []], k=60) == []
    assert reciprocal_rank_fusion([["a"], []], k=60) == [("a", pytest.approx(1 / 61))]


def test_duplicates_within_a_list_count_once_at_best_rank() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "a", "b"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 63)


def test_smaller_k_rewards_top_ranks_more() -> None:
    top_heavy = dict(reciprocal_rank_fusion([["a", "b"]], k=1))
    flat = dict(reciprocal_rank_fusion([["a", "b"]], k=1000))
    assert top_heavy["a"] / top_heavy["b"] > flat["a"] / flat["b"]


def test_rejects_non_positive_k() -> None:
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([["a"]], k=0)
