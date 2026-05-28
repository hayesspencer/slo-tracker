"""SLO configuration model and YAML loader.

An SLO is defined by two PromQL expressions — one counting "good" events and one
counting "total" events — plus an objective and a window. Keeping the SLI as a
good/total pair (rather than a single ratio query) matches how Prometheus
recording rules are usually written and makes the ratio explicit.

Multi-window burn-rate alerting follows the Google SRE workbook: a fast-burn
window (catch sudden outages) and a slow-burn window (catch slow leaks), each
with its own burn-rate threshold.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class BurnAlert:
    name: str
    window: str  # PromQL duration, e.g. "1h", "6h"
    threshold: float  # burn-rate threshold that trips this alert


@dataclass(frozen=True)
class SLO:
    name: str
    objective: float
    window_days: float
    good_query: str
    total_query: str
    description: str = ""
    burn_alerts: list[BurnAlert] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not (0.0 < self.objective <= 1.0):
            raise ValueError(f"SLO {self.name!r}: objective must be in (0, 1], got {self.objective}")
        if self.window_days <= 0:
            raise ValueError(f"SLO {self.name!r}: window_days must be positive")
        if not self.good_query or not self.total_query:
            raise ValueError(f"SLO {self.name!r}: good_query and total_query are required")


@dataclass(frozen=True)
class Config:
    prometheus_url: str
    slos: list[SLO]


_DEFAULT_BURN_ALERTS = [
    # Fast burn: 14.4x over 1h spends a 30d budget in ~50m → page.
    BurnAlert(name="fast-burn", window="1h", threshold=14.4),
    # Slow burn: 3x over 6h → ticket / investigate.
    BurnAlert(name="slow-burn", window="6h", threshold=3.0),
]


def load_config(path: str | Path) -> Config:
    """Parse a YAML config file into a Config.

    Expected shape:

        prometheus_url: http://localhost:9090
        slos:
          - name: availability
            objective: 0.999
            window_days: 30
            description: "..."
            good_query: 'sum(rate(http_requests_total{status!="5xx"}[{window}]))'
            total_query: 'sum(rate(http_requests_total[{window}]))'
            burn_alerts:
              - { name: fast-burn, window: 1h, threshold: 14.4 }
              - { name: slow-burn, window: 6h, threshold: 3.0 }
    """
    raw = yaml.safe_load(Path(path).read_text())
    if not isinstance(raw, dict):
        raise ValueError("config root must be a mapping")

    prometheus_url = raw.get("prometheus_url")
    if not prometheus_url:
        raise ValueError("config must set prometheus_url")

    slos_raw = raw.get("slos") or []
    if not slos_raw:
        raise ValueError("config must define at least one SLO under `slos`")

    slos: list[SLO] = []
    for entry in slos_raw:
        burn_alerts = [
            BurnAlert(name=b["name"], window=b["window"], threshold=float(b["threshold"]))
            for b in entry.get("burn_alerts", [])
        ] or list(_DEFAULT_BURN_ALERTS)
        slos.append(
            SLO(
                name=entry["name"],
                objective=float(entry["objective"]),
                window_days=float(entry["window_days"]),
                good_query=entry["good_query"],
                total_query=entry["total_query"],
                description=entry.get("description", ""),
                burn_alerts=burn_alerts,
            )
        )

    return Config(prometheus_url=prometheus_url, slos=slos)
