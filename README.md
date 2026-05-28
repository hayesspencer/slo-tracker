# slo-tracker

[![CI](https://github.com/hayesspencer/slo-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/hayesspencer/slo-tracker/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Compute **SLO compliance, error budgets, and multi-window burn rate** from Prometheus. Define your SLOs in YAML; get a markdown report or a CI-friendly exit code.

## What it does

Point it at Prometheus and a YAML file of SLOs. For each SLO it:

- queries the **good/total event ratio** (the SLI) over the SLO window,
- computes **error budget consumed / remaining**,
- computes the **burn rate** over each configured alert window,
- fires a burn alert when the rate crosses a threshold (Google SRE multi-window method),
- renders a **markdown report** (`report`) or **exits non-zero** when something needs attention (`check`).

```text
$ slo-tracker check -c slo.yaml
✗ availability — breaching: SLI 97.058% < 99.000%
✓ latency

1 SLO(s) need attention: availability      # exit code 1
```

## Why error budgets (the interview answer)

An SLO of 99.9% availability means you're *allowed* to fail 0.1% of requests — that 0.1% is your **error budget**. The **burn rate** is how fast you're spending it: a burn rate of 1.0 spends the whole budget exactly over the window; 14.4 spends a 30-day budget in ~50 minutes.

You don't alert the instant the SLI dips — that flaps. You alert on **burn rate over multiple windows**: a fast window (e.g. 5m/1h at 14.4×) to catch sudden outages, and a slow window (e.g. 6h at 3×) to catch slow leaks. This catches real budget threats without paging on every blip. `slo-tracker` implements exactly this.

## Install

```bash
pip install slo-tracker
```

## Configure

```yaml
# slo.yaml
prometheus_url: http://localhost:9090

slos:
  - name: availability
    description: "fraction of requests that are not 5xx"
    objective: 0.99           # 99%
    window_days: 30
    good_query:  'sum(rate(http_requests_total{status!="5xx"}[{window}]))'
    total_query: 'sum(rate(http_requests_total[{window}]))'
    burn_alerts:
      - { name: fast-burn, window: 5m, threshold: 14.4 }
      - { name: slow-burn, window: 1h, threshold: 3.0 }
```

`{window}` is substituted with the SLO window for the headline SLI, and with each
alert's window for burn-rate evaluation. The SLI is expressed as a **good/total
pair** — the way Prometheus recording rules usually define it — so the ratio is
explicit. If `burn_alerts` is omitted, sensible defaults (fast-burn 1h@14.4×,
slow-burn 6h@3×) are applied.

## Use

```bash
# Markdown report to stdout (or --output report.md)
slo-tracker report -c slo.yaml

# CI / cron gate — exit 1 if any SLO is breaching or a burn alert is firing
slo-tracker check -c slo.yaml
```

### In CI

```yaml
- run: slo-tracker check -c slo.yaml   # fail the pipeline on budget burn
```

### Weekly report to a GitHub issue (cron)

```bash
slo-tracker report -c slo.yaml -o report.md
gh issue create --title "Weekly SLO report" --body-file report.md
```

## Try it against the observability stack

This repo pairs with [observability-stack-demo](https://github.com/hayesspencer/observability-stack-demo). [`examples/slo.yaml`](examples/slo.yaml) defines availability + latency SLOs over that stack's metrics:

```bash
# bring up the demo stack (in the sibling repo)
docker compose -f ../observability-stack-demo/docker-compose.yml up -d
sleep 30   # let traffic accumulate

slo-tracker report -c examples/slo.yaml
```

You'll see the availability SLO breaching (the demo app injects ~10% errors on one endpoint) and the latency SLO healthy — a realistic mixed report.

## Report anatomy

The markdown report has a summary table (status emoji, objective, SLI, budget remaining, firing alerts) followed by per-SLO detail: budget consumed/remaining, window burn rate, **estimated time-to-exhaustion at the current rate**, and a per-alert-window burn table.

| Emoji | Meaning |
|---|---|
| 🟢 | healthy, >25% budget remaining |
| 🟡 | healthy but <25% budget remaining |
| 🟠 | a burn alert is firing |
| 🔴 | breaching the objective |
| ❓ | no data in the window |

## Design notes

- **Pure budget math** in [`budget.py`](src/slo_tracker/budget.py) — no I/O, so the definitions of burn rate and budget are unit-tested in isolation.
- **The evaluator never crashes the report.** A failed query or missing data becomes a `❓` row with the error, not a stack trace.
- **Instant queries only.** Each SLI is a scalar good/total ratio over a range-vector window baked into the PromQL, so one `/api/v1/query` per window suffices — no range-query pagination.

## Development

```bash
pip install -e ".[dev]"
pytest          # 35 tests, all hermetic (HTTP mocked with respx)
ruff check .
```

## License

MIT
