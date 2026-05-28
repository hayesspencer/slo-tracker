"""Render evaluation results as a markdown report.

Kept separate from the CLI so it's unit-testable and reusable (e.g. posting to a
GitHub issue or Slack from a scheduled job).
"""

from __future__ import annotations

from datetime import datetime, timezone

from slo_tracker import budget
from slo_tracker.evaluate import SLOResult


def _pct(x: float) -> str:
    return f"{x * 100:.3f}%"


def _status_emoji(res: SLOResult) -> str:
    if res.error or res.status is None:
        return "❓"
    if res.status.is_breaching:
        return "🔴"
    if any(b.firing for b in res.burns):
        return "🟠"
    if res.status.budget_remaining < 0.25:
        return "🟡"
    return "🟢"


def render_markdown(results: list[SLOResult], *, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    lines: list[str] = []
    lines.append("# SLO Report")
    lines.append("")
    lines.append(f"_Generated {now.strftime('%Y-%m-%d %H:%M UTC')}_")
    lines.append("")

    healthy = sum(1 for r in results if r.ok)
    lines.append(f"**{healthy}/{len(results)} SLOs healthy**")
    lines.append("")

    # Summary table.
    lines.append("| | SLO | Objective | SLI (window) | Budget remaining | Burn alerts |")
    lines.append("|---|---|---|---|---|---|")
    for res in results:
        emoji = _status_emoji(res)
        if res.error or res.status is None:
            lines.append(f"| {emoji} | {res.slo.name} | {_pct(res.slo.objective)} | — | — | {res.error or 'n/a'} |")
            continue
        firing = [b.alert.name for b in res.burns if b.firing]
        firing_str = ", ".join(firing) if firing else "none"
        lines.append(
            f"| {emoji} | {res.slo.name} | {_pct(res.slo.objective)} | "
            f"{_pct(res.status.sli)} | {_pct(res.status.budget_remaining)} | {firing_str} |"
        )
    lines.append("")

    # Per-SLO detail.
    for res in results:
        lines.append(f"## {_status_emoji(res)} {res.slo.name}")
        if res.slo.description:
            lines.append("")
            lines.append(f"_{res.slo.description}_")
        lines.append("")
        if res.error or res.status is None:
            lines.append(f"⚠️ {res.error or 'no status'}")
            lines.append("")
            continue

        st = res.status
        ttx = budget.time_to_exhaustion_hours(
            st.burn_rate, res.slo.window_days, st.budget_remaining
        )
        lines.append(f"- **Window:** {res.slo.window_days:g} days")
        lines.append(f"- **SLI:** {_pct(st.sli)} (objective {_pct(res.slo.objective)})")
        lines.append(f"- **Error budget consumed:** {st.budget_consumed * 100:.1f}%")
        lines.append(f"- **Error budget remaining:** {_pct(st.budget_remaining)}")
        lines.append(f"- **Burn rate (window):** {st.burn_rate:.2f}x")
        if ttx is not None and st.budget_remaining > 0:
            if ttx < 48:
                lines.append(f"- **Time to exhaustion at this rate:** {ttx:.1f}h ⚠️")
            else:
                lines.append(f"- **Time to exhaustion at this rate:** {ttx / 24:.1f} days")
        lines.append("")
        lines.append("| Burn alert | Window | Threshold | Observed | Firing |")
        lines.append("|---|---|---|---|---|")
        for b in res.burns:
            observed = f"{b.burn_rate:.2f}x" if b.burn_rate is not None else "no data"
            fired = "🔥 yes" if b.firing else "no"
            lines.append(
                f"| {b.alert.name} | {b.alert.window} | {b.alert.threshold:g}x | {observed} | {fired} |"
            )
        lines.append("")

    return "\n".join(lines)
