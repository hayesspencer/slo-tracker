"""Tests for the pure SLO/error-budget math."""

from __future__ import annotations

import math

import pytest

from slo_tracker import budget


def test_error_budget():
    assert budget.error_budget(0.999) == pytest.approx(0.001)
    assert budget.error_budget(0.99) == pytest.approx(0.01)


def test_burn_rate_perfect_sli_is_zero():
    assert budget.burn_rate(1.0, 0.999) == 0.0


def test_burn_rate_at_objective_is_one():
    # SLI exactly at the objective spends budget at exactly 1x.
    assert budget.burn_rate(0.999, 0.999) == pytest.approx(1.0)


def test_burn_rate_double_the_allowed_errors_is_two():
    # objective 0.99 → allowed error 0.01. Observed error 0.02 → burn 2x.
    assert budget.burn_rate(0.98, 0.99) == pytest.approx(2.0)


def test_burn_rate_total_failure():
    # objective 0.999 → allowed 0.001. SLI 0 → error 1.0 → burn 1000x.
    assert budget.burn_rate(0.0, 0.999) == pytest.approx(1000.0)


def test_objective_100pct_has_no_budget():
    # No budget at all: any error is infinite burn, perfection is zero.
    assert budget.burn_rate(1.0, 1.0) == 0.0
    assert budget.burn_rate(0.9999, 1.0) == math.inf


def test_status_consumed_and_remaining():
    st = budget.status(sli=0.9995, objective=0.999)
    # error 0.0005 vs allowed 0.001 → consumed 0.5
    assert st.budget_consumed == pytest.approx(0.5)
    assert st.budget_remaining == pytest.approx(0.5)
    assert st.is_breaching is False


def test_status_breaching_and_overspent():
    st = budget.status(sli=0.99, objective=0.999)
    # error 0.01 vs allowed 0.001 → consumed 10x; remaining clamped to 0
    assert st.budget_consumed == pytest.approx(10.0)
    assert st.budget_remaining == 0.0
    assert st.is_breaching is True


def test_time_to_exhaustion():
    # Burn 2x on a 30d window with a full budget → exhausted in 15 days = 360h.
    hours = budget.time_to_exhaustion_hours(
        burn_rate_value=2.0, window_days=30, budget_remaining=1.0
    )
    assert hours == pytest.approx(360.0)


def test_time_to_exhaustion_none_when_not_burning():
    assert budget.time_to_exhaustion_hours(0.0, 30, 1.0) is None
    assert budget.time_to_exhaustion_hours(-1.0, 30, 1.0) is None


def test_invalid_objective_rejected():
    with pytest.raises(ValueError):
        budget.error_budget(0.0)
    with pytest.raises(ValueError):
        budget.error_budget(1.5)


def test_invalid_sli_rejected():
    with pytest.raises(ValueError):
        budget.burn_rate(1.5, 0.999)
