"""Evaluate SLOs against Prometheus: SLI, budget status, and per-window burn.

This is the orchestration layer — it issues the queries and applies budget.py.
The result objects are what the report and the `check` command consume.
"""

from __future__ import annotations

from dataclasses import dataclass

from slo_tracker import budget
from slo_tracker.config import SLO, BurnAlert
from slo_tracker.prometheus import PrometheusClient, render_query, window_for_slo


@dataclass(frozen=True)
class BurnResult:
    alert: BurnAlert
    burn_rate: float | None  # None when there was no data in the window
    firing: bool


@dataclass(frozen=True)
class SLOResult:
    slo: SLO
    sli: float | None  # None when no data over the SLO window
    status: budget.BudgetStatus | None
    burns: list[BurnResult]
    error: str | None = None

    @property
    def ok(self) -> bool:
        """True when we have data, aren't breaching, and no burn alert is firing."""
        if self.error or self.status is None:
            return False
        if self.status.is_breaching:
            return False
        return not any(b.firing for b in self.burns)


async def _sli_over_window(client: PrometheusClient, slo: SLO, window: str) -> float | None:
    good = await client.query_scalar(render_query(slo.good_query, window))
    total = await client.query_scalar(render_query(slo.total_query, window))
    if total is None or total == 0:
        return None
    if good is None:
        good = 0.0
    return max(0.0, min(1.0, good / total))


async def evaluate_slo(client: PrometheusClient, slo: SLO) -> SLOResult:
    try:
        window = window_for_slo(slo.window_days)
        sli = await _sli_over_window(client, slo, window)
        if sli is None:
            return SLOResult(slo=slo, sli=None, status=None, burns=[], error="no data in window")

        st = budget.status(sli=sli, objective=slo.objective)

        burns: list[BurnResult] = []
        for alert in slo.burn_alerts:
            window_sli = await _sli_over_window(client, slo, alert.window)
            if window_sli is None:
                burns.append(BurnResult(alert=alert, burn_rate=None, firing=False))
                continue
            br = budget.burn_rate(window_sli, slo.objective)
            burns.append(BurnResult(alert=alert, burn_rate=br, firing=br >= alert.threshold))

        return SLOResult(slo=slo, sli=sli, status=st, burns=burns)
    except Exception as exc:  # surface, don't crash the whole report
        return SLOResult(slo=slo, sli=None, status=None, burns=[], error=f"{type(exc).__name__}: {exc}")


async def evaluate_all(client: PrometheusClient, slos: list[SLO]) -> list[SLOResult]:
    return [await evaluate_slo(client, slo) for slo in slos]
