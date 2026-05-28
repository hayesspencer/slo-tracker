"""slo-tracker — SLO compliance, error budgets, and burn rate from Prometheus."""

from slo_tracker.budget import BudgetStatus, burn_rate, error_budget, status
from slo_tracker.config import SLO, BurnAlert, Config, load_config

__version__ = "0.1.0"

__all__ = [
    "SLO",
    "BudgetStatus",
    "BurnAlert",
    "Config",
    "burn_rate",
    "error_budget",
    "load_config",
    "status",
]
