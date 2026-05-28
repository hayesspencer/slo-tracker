"""Tests for the markdown report renderer and the Typer CLI."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import respx
from typer.testing import CliRunner

from slo_tracker import budget
from slo_tracker.cli import app
from slo_tracker.config import SLO, BurnAlert
from slo_tracker.evaluate import BurnResult, SLOResult
from slo_tracker.report import render_markdown

runner = CliRunner()


def _slo(name="availability", **kw):
    defaults = dict(
        name=name,
        objective=0.99,
        window_days=30,
        good_query="good[{window}]",
        total_query="total[{window}]",
        burn_alerts=[BurnAlert(name="fast", window="1h", threshold=14.4)],
    )
    defaults.update(kw)
    return SLO(**defaults)


def _healthy_result():
    slo = _slo()
    st = budget.status(sli=0.999, objective=0.99)
    return SLOResult(
        slo=slo,
        sli=0.999,
        status=st,
        burns=[BurnResult(alert=slo.burn_alerts[0], burn_rate=0.1, firing=False)],
    )


def _breaching_result():
    slo = _slo(name="latency")
    st = budget.status(sli=0.90, objective=0.99)
    return SLOResult(
        slo=slo,
        sli=0.90,
        status=st,
        burns=[BurnResult(alert=slo.burn_alerts[0], burn_rate=10.0, firing=False)],
    )


# ---- report renderer ----

def test_render_healthy_report():
    md = render_markdown([_healthy_result()], now=datetime(2026, 5, 28, tzinfo=timezone.utc))
    assert "# SLO Report" in md
    assert "1/1 SLOs healthy" in md
    assert "availability" in md
    assert "99.900%" in md  # the SLI
    assert "🟢" in md


def test_render_breaching_report():
    md = render_markdown([_breaching_result()])
    assert "0/1 SLOs healthy" in md
    assert "🔴" in md
    assert "Error budget remaining:** 0.000%" in md


def test_render_mixed():
    md = render_markdown([_healthy_result(), _breaching_result()])
    assert "1/2 SLOs healthy" in md


def test_render_no_data():
    res = SLOResult(slo=_slo(), sli=None, status=None, burns=[], error="no data in window")
    md = render_markdown([res])
    assert "❓" in md
    assert "no data in window" in md


# ---- CLI ----

_CONFIG = """
prometheus_url: http://prom.test
slos:
  - name: availability
    objective: 0.99
    window_days: 30
    good_query: 'good[{window}]'
    total_query: 'total[{window}]'
    burn_alerts:
      - { name: fast, window: 1h, threshold: 14.4 }
"""


def _write_config(tmp_path):
    p = tmp_path / "slo.yaml"
    p.write_text(_CONFIG)
    return p


def _mock_prom(good: float, total: float):
    def handler(request):
        q = request.url.params["query"]
        val = good if q.startswith("good") else total
        return httpx.Response(
            200,
            json={"status": "success", "data": {"resultType": "vector", "result": [{"metric": {}, "value": [0, str(val)]}]}},
        )
    return handler


@respx.mock
def test_cli_report_to_stdout(tmp_path):
    respx.get("http://prom.test/api/v1/query").mock(side_effect=_mock_prom(999, 1000))
    result = runner.invoke(app, ["report", "--config", str(_write_config(tmp_path))])
    assert result.exit_code == 0
    assert "# SLO Report" in result.stdout
    assert "availability" in result.stdout


@respx.mock
def test_cli_report_to_file(tmp_path):
    respx.get("http://prom.test/api/v1/query").mock(side_effect=_mock_prom(999, 1000))
    out = tmp_path / "report.md"
    result = runner.invoke(app, ["report", "--config", str(_write_config(tmp_path)), "--output", str(out)])
    assert result.exit_code == 0
    assert out.exists()
    assert "# SLO Report" in out.read_text()


@respx.mock
def test_cli_check_passes_when_healthy(tmp_path):
    respx.get("http://prom.test/api/v1/query").mock(side_effect=_mock_prom(999, 1000))
    result = runner.invoke(app, ["check", "--config", str(_write_config(tmp_path))])
    assert result.exit_code == 0
    assert "healthy" in result.stdout


@respx.mock
def test_cli_check_fails_when_breaching(tmp_path):
    # 900/1000 → SLI 0.90 < objective 0.99 → breaching → exit 1
    respx.get("http://prom.test/api/v1/query").mock(side_effect=_mock_prom(900, 1000))
    result = runner.invoke(app, ["check", "--config", str(_write_config(tmp_path))])
    assert result.exit_code == 1
