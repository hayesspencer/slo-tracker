"""Minimal Prometheus HTTP API client.

Only the instant-query endpoint (`/api/v1/query`) is needed: each SLI is a
good/total ratio evaluated over a range-vector window baked into the PromQL via
`[{window}]` substitution, so a single scalar query per window suffices.
"""

from __future__ import annotations

import httpx


class PrometheusError(RuntimeError):
    pass


class PrometheusClient:
    def __init__(self, base_url: str, *, timeout: float = 10.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    async def query_scalar(self, promql: str) -> float | None:
        """Run an instant query expected to return a single scalar/vector value.

        Returns the float value, or None if the query yielded no data (an empty
        result vector — e.g. no traffic in the window). Raises PrometheusError on
        transport failures or a non-success API status.
        """
        url = f"{self._base_url}/api/v1/query"
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params={"query": promql})
        except httpx.HTTPError as exc:
            raise PrometheusError(f"request failed: {exc}") from exc

        if resp.status_code != 200:
            raise PrometheusError(f"HTTP {resp.status_code}: {resp.text[:200]}")

        payload = resp.json()
        if payload.get("status") != "success":
            raise PrometheusError(f"query error: {payload.get('error', 'unknown')}")

        result = payload["data"]["result"]
        if not result:
            return None

        # Both "scalar" and single-series "vector" results carry [ts, "value"].
        result_type = payload["data"]["resultType"]
        if result_type == "scalar":
            return float(result[1])
        if result_type == "vector":
            return float(result[0]["value"][1])
        raise PrometheusError(f"unsupported resultType: {result_type}")


def render_query(template: str, window: str) -> str:
    """Substitute the `{window}` placeholder in a PromQL template."""
    return template.replace("{window}", window)


def window_for_slo(window_days: float) -> str:
    """PromQL range-vector duration for an SLO window (e.g. 30 → '30d')."""
    if window_days == int(window_days):
        return f"{int(window_days)}d"
    # Prometheus accepts fractional via hours; convert to whole hours.
    return f"{int(window_days * 24)}h"
