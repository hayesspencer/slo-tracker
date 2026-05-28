"""Error-budget and burn-rate math.

All pure functions — no I/O — so the arithmetic is trivially testable and the
definitions are unambiguous (interviewers love asking you to derive these).

Definitions
-----------
SLI            : the ratio of good events to total events, in [0, 1].
SLO objective  : the target SLI, e.g. 0.999 ("three nines").
error budget   : 1 - objective. The fraction of events you're *allowed* to fail.
budget consumed: how much of that budget the observed error rate has used, as a
                 fraction in [0, ∞). 1.0 means the budget is exactly exhausted.
burn rate      : observed error rate ÷ budget. A burn rate of 1.0 over the whole
                 window spends exactly 100% of the budget. A burn rate of 14.4
                 spends a 30-day budget in ~50 minutes — hence multi-window alerts.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BudgetStatus:
    objective: float
    """Target SLI, e.g. 0.999."""

    sli: float
    """Observed SLI over the window, in [0, 1]."""

    budget_consumed: float
    """Fraction of the error budget used. 1.0 == exhausted."""

    burn_rate: float
    """Observed error rate ÷ allowed error rate."""

    @property
    def budget_remaining(self) -> float:
        """Fraction of error budget left, clamped at 0 (can't go negative)."""
        return max(0.0, 1.0 - self.budget_consumed)

    @property
    def is_breaching(self) -> bool:
        """True when the observed SLI has dropped below the objective."""
        return self.sli < self.objective


def error_budget(objective: float) -> float:
    """The allowed error fraction for an objective. 0.999 → 0.001."""
    _validate_objective(objective)
    return 1.0 - objective


def burn_rate(sli: float, objective: float) -> float:
    """Observed error rate divided by the allowed error rate.

    burn_rate = (1 - sli) / (1 - objective)

    A perfect SLI gives 0.0; an SLI equal to the objective gives 1.0; total
    failure gives 1 / (1 - objective).
    """
    _validate_ratio(sli, "sli")
    budget = error_budget(objective)
    if budget == 0:
        # objective == 1.0 (100%) leaves no budget; any error is infinite burn.
        return 0.0 if sli >= 1.0 else float("inf")
    return (1.0 - sli) / budget


def budget_consumed(sli: float, objective: float) -> float:
    """Fraction of the error budget that the observed errors have used.

    Over a full SLO window this equals the burn rate; we keep it as a named
    concept because reports talk about "budget consumed" and "burn rate"
    separately even though the formula coincides for the window length.
    """
    return burn_rate(sli, objective)


def status(sli: float, objective: float) -> BudgetStatus:
    """Bundle the derived numbers for one SLI/objective pair."""
    consumed = budget_consumed(sli, objective)
    return BudgetStatus(
        objective=objective,
        sli=sli,
        budget_consumed=consumed,
        burn_rate=burn_rate(sli, objective),
    )


def time_to_exhaustion_hours(
    burn_rate_value: float, window_days: float, budget_remaining: float
) -> float | None:
    """How long until the budget is fully spent at the current burn rate.

    Returns None when the burn rate is ≤ 0 (budget is not being consumed, so it
    never exhausts). The window length sets the timescale: at burn rate 1.0 a
    fresh budget lasts exactly `window_days`.
    """
    if burn_rate_value <= 0:
        return None
    window_hours = window_days * 24.0
    return (budget_remaining * window_hours) / burn_rate_value


def _validate_objective(objective: float) -> None:
    if not (0.0 < objective <= 1.0):
        raise ValueError(f"objective must be in (0, 1], got {objective}")


def _validate_ratio(value: float, name: str) -> None:
    if not (0.0 <= value <= 1.0):
        raise ValueError(f"{name} must be in [0, 1], got {value}")
