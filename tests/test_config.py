"""Tests for the YAML config loader."""

from __future__ import annotations

import pytest

from slo_tracker.config import load_config


def _write(tmp_path, text):
    p = tmp_path / "slo.yaml"
    p.write_text(text)
    return p


def test_load_minimal_config(tmp_path):
    cfg = load_config(_write(tmp_path, """
prometheus_url: http://localhost:9090
slos:
  - name: availability
    objective: 0.999
    window_days: 30
    good_query: 'sum(rate(http_requests_total{status!="5xx"}[{window}]))'
    total_query: 'sum(rate(http_requests_total[{window}]))'
"""))
    assert cfg.prometheus_url == "http://localhost:9090"
    assert len(cfg.slos) == 1
    slo = cfg.slos[0]
    assert slo.name == "availability"
    assert slo.objective == 0.999
    assert slo.window_days == 30
    # default burn alerts applied when none specified
    assert {a.name for a in slo.burn_alerts} == {"fast-burn", "slow-burn"}


def test_custom_burn_alerts(tmp_path):
    cfg = load_config(_write(tmp_path, """
prometheus_url: http://p:9090
slos:
  - name: latency
    objective: 0.99
    window_days: 7
    good_query: 'a'
    total_query: 'b'
    burn_alerts:
      - { name: page, window: 1h, threshold: 10 }
"""))
    alerts = cfg.slos[0].burn_alerts
    assert len(alerts) == 1
    assert alerts[0].name == "page"
    assert alerts[0].threshold == 10.0


def test_missing_prometheus_url_rejected(tmp_path):
    with pytest.raises(ValueError, match="prometheus_url"):
        load_config(_write(tmp_path, "slos: []\n"))


def test_no_slos_rejected(tmp_path):
    with pytest.raises(ValueError, match="at least one SLO"):
        load_config(_write(tmp_path, "prometheus_url: http://p:9090\nslos: []\n"))


def test_bad_objective_rejected(tmp_path):
    with pytest.raises(ValueError, match="objective"):
        load_config(_write(tmp_path, """
prometheus_url: http://p:9090
slos:
  - name: x
    objective: 1.5
    window_days: 30
    good_query: 'a'
    total_query: 'b'
"""))
