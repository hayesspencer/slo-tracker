"""Tests for the Prometheus client and the evaluator, with HTTP mocked via respx."""

from __future__ import annotations

import httpx
import pytest
import respx

from slo_tracker.config import SLO, BurnAlert
from slo_tracker.evaluate import evaluate_slo
from slo_tracker.prometheus import (
    PrometheusClient,
    PrometheusError,
    render_query,
    window_for_slo,
)

PROM = "http://prom.test"
QURL = f"{PROM}/api/v1/query"


def _vector(value: float):
    return {
        "status": "success",
        "data": {"resultType": "vector", "result": [{"metric": {}, "value": [0, str(value)]}]},
    }


def _empty():
    return {"status": "success", "data": {"resultType": "vector", "result": []}}


def test_render_query_substitutes_window():
    assert render_query("rate(x[{window}])", "1h") == "rate(x[1h])"


def test_window_for_slo():
    assert window_for_slo(30) == "30d"
    assert window_for_slo(7) == "7d"
    assert window_for_slo(0.5) == "12h"


@respx.mock
async def test_query_scalar_vector():
    respx.get(QURL).mock(return_value=httpx.Response(200, json=_vector(42.0)))
    assert await PrometheusClient(PROM).query_scalar("x") == 42.0


@respx.mock
async def test_query_scalar_empty_returns_none():
    respx.get(QURL).mock(return_value=httpx.Response(200, json=_empty()))
    assert await PrometheusClient(PROM).query_scalar("x") is None


@respx.mock
async def test_query_scalar_http_error():
    respx.get(QURL).mock(return_value=httpx.Response(500, text="boom"))
    with pytest.raises(PrometheusError, match="HTTP 500"):
        await PrometheusClient(PROM).query_scalar("x")


@respx.mock
async def test_query_scalar_api_error():
    respx.get(QURL).mock(
        return_value=httpx.Response(200, json={"status": "error", "error": "bad query"})
    )
    with pytest.raises(PrometheusError, match="bad query"):
        await PrometheusClient(PROM).query_scalar("x")


def _slo(**kw):
    defaults = dict(
        name="availability",
        objective=0.99,
        window_days=30,
        good_query="good[{window}]",
        total_query="total[{window}]",
        burn_alerts=[BurnAlert(name="fast", window="1h", threshold=14.4)],
    )
    defaults.update(kw)
    return SLO(**defaults)


@respx.mock
async def test_evaluate_healthy_slo():
    # 1000 total, 1 bad → SLI 0.999, objective 0.99 → comfortably ok.
    def handler(request):
        q = request.url.params["query"]
        if q.startswith("good"):
            return httpx.Response(200, json=_vector(999.0))
        return httpx.Response(200, json=_vector(1000.0))

    respx.get(QURL).mock(side_effect=handler)
    res = await evaluate_slo(PrometheusClient(PROM), _slo())
    assert res.sli == pytest.approx(0.999)
    assert res.status.is_breaching is False
    assert res.ok is True
    assert res.burns[0].firing is False


@respx.mock
async def test_evaluate_breaching_and_burning():
    # 1000 total, 100 bad → SLI 0.90, objective 0.99 → error 0.10 vs allowed 0.01
    # burn 10x. fast-burn threshold 14.4 not tripped, but breaching the objective.
    def handler(request):
        q = request.url.params["query"]
        if q.startswith("good"):
            return httpx.Response(200, json=_vector(900.0))
        return httpx.Response(200, json=_vector(1000.0))

    respx.get(QURL).mock(side_effect=handler)
    res = await evaluate_slo(PrometheusClient(PROM), _slo())
    assert res.sli == pytest.approx(0.90)
    assert res.status.is_breaching is True
    assert res.status.budget_consumed == pytest.approx(10.0)
    assert res.ok is False


@respx.mock
async def test_evaluate_fast_burn_fires():
    # Total failure in the 1h window → burn 100x ≥ 14.4 threshold → firing.
    def handler(request):
        q = request.url.params["query"]
        if q.startswith("good"):
            return httpx.Response(200, json=_vector(0.0))
        return httpx.Response(200, json=_vector(500.0))

    respx.get(QURL).mock(side_effect=handler)
    res = await evaluate_slo(PrometheusClient(PROM), _slo())
    assert res.burns[0].firing is True
    assert res.ok is False


@respx.mock
async def test_evaluate_no_data():
    respx.get(QURL).mock(return_value=httpx.Response(200, json=_empty()))
    res = await evaluate_slo(PrometheusClient(PROM), _slo())
    assert res.sli is None
    assert res.error == "no data in window"
    assert res.ok is False
