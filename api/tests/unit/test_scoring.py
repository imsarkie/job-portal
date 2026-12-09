import pytest

from app.analysis.scoring import CREDIT, WEIGHTS, compute_fit


def test_all_strong_is_100_and_all_missing_is_0() -> None:
    assert compute_fit([("must", "strong"), ("nice", "strong")]).score == 100
    assert compute_fit([("must", "missing"), ("nice", "missing")]).score == 0


def test_must_have_weighs_three_times_nice_to_have() -> None:
    # must strong (3*1) + nice missing (1*0) = 3 / 4
    assert compute_fit([("must", "strong"), ("nice", "missing")]).score == 75
    # must missing (0) + nice strong (1) = 1 / 4
    assert compute_fit([("must", "missing"), ("nice", "strong")]).score == 25


def test_partial_counts_half() -> None:
    assert compute_fit([("must", "partial")]).score == 50
    # 3*0.5 + 1*1 = 2.5 / 4
    assert compute_fit([("must", "partial"), ("nice", "strong")]).score == 63  # 62.5 rounds half-up


def test_breakdown_counts_verdicts_per_priority() -> None:
    fit = compute_fit([("must", "strong"), ("must", "missing"), ("must", "partial"), ("nice", "strong")])
    assert fit.breakdown == {
        "must": {"strong": 1, "partial": 1, "missing": 1},
        "nice": {"strong": 1, "partial": 0, "missing": 0},
    }
    assert fit.must_have_gaps == 1


def test_no_requirements_means_no_score_not_zero() -> None:
    fit = compute_fit([])
    assert fit.score is None and fit.must_have_gaps == 0


def test_weights_are_explicit_constants() -> None:
    assert WEIGHTS == {"must": 3, "nice": 1}
    assert CREDIT == {"strong": 1.0, "partial": 0.5, "missing": 0.0}


def test_unknown_values_are_rejected() -> None:
    with pytest.raises(KeyError):
        compute_fit([("optional", "strong")])  # type: ignore[list-item]
