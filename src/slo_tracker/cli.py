"""slo-tracker CLI.

  slo-tracker report --config slo.yaml [--output report.md]
      Query Prometheus, render a markdown SLO report.

  slo-tracker check --config slo.yaml
      Same evaluation, but exit non-zero if any SLO is breaching or a burn alert
      is firing — drop into CI or a cron job to gate/alert.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from rich.console import Console

from slo_tracker.config import load_config
from slo_tracker.evaluate import evaluate_all
from slo_tracker.prometheus import PrometheusClient
from slo_tracker.report import render_markdown

app = typer.Typer(
    name="slo-tracker",
    help="Compute SLO compliance, error budgets, and burn rate from Prometheus.",
    no_args_is_help=True,
    add_completion=False,
)
_console = Console()
_err = Console(stderr=True)


async def _evaluate(config_path: Path):
    cfg = load_config(config_path)
    client = PrometheusClient(cfg.prometheus_url)
    return await evaluate_all(client, cfg.slos)


@app.command()
def report(
    config: Path = typer.Option(..., "--config", "-c", exists=True, help="Path to SLO YAML."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write markdown here instead of stdout."),
) -> None:
    """Generate a markdown SLO report."""
    results = asyncio.run(_evaluate(config))
    md = render_markdown(results)
    if output:
        output.write_text(md)
        _err.print(f"[green]✓[/green] wrote report to {output}")
    else:
        print(md)


@app.command()
def check(
    config: Path = typer.Option(..., "--config", "-c", exists=True, help="Path to SLO YAML."),
) -> None:
    """Exit non-zero if any SLO is breaching or a burn alert is firing."""
    results = asyncio.run(_evaluate(config))
    bad = []
    for res in results:
        if res.ok:
            _console.print(f"[green]✓[/green] {res.slo.name}")
        else:
            reason = res.error
            if not reason and res.status is not None:
                if res.status.is_breaching:
                    reason = f"breaching: SLI {res.status.sli * 100:.3f}% < {res.slo.objective * 100:.3f}%"
                else:
                    firing = [b.alert.name for b in res.burns if b.firing]
                    reason = f"burn alert firing: {', '.join(firing)}"
            _err.print(f"[red]✗[/red] {res.slo.name} — {reason}")
            bad.append(res.slo.name)

    if bad:
        _err.print(f"\n[red]{len(bad)} SLO(s) need attention:[/red] {', '.join(bad)}")
        raise typer.Exit(code=1)
    _console.print(f"\n[green]all {len(results)} SLO(s) healthy[/green]")


if __name__ == "__main__":
    app()
