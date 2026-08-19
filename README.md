# Trade Reconciliation & Anomaly Detection System

A simulated back-office trade reconciliation pipeline. It ingests trade records from two
independent sources (a broker feed and an internal system), reconciles them, flags
anomalies with a rule-based engine, generates structured reports, and exposes everything
through a Prometheus-monitored REST API.

## Business problem

In any trading operation, the same trade is recorded independently in at least two
places: the broker/exchange confirms what actually executed, and the firm's internal
books record what the firm believes happened. These two records should agree, but in
practice they drift apart because of:

- **Timing differences** — one side updates before the other (a trade shows `PENDING`
  on one side and `SETTLED` on the other).
- **Data entry or feed errors** — a price or quantity gets mistyped or truncated in
  transmission.
- **Missed trades** — a trade lands in one system but never makes it into the other
  (dropped messages, failed imports, manual bookings that were never confirmed).
- **Settlement failures** — a trade fails to settle and stays in a `FAILED` state past
  its expected settlement date (T+2), which is a direct financial and counterparty risk.
- **Bad counterparties** — a specific counterparty consistently produces mismatched
  trades, which points to an integration problem or a process failure on their side.

Left undetected, these discrepancies become financial risk: mispriced positions,
failed settlements, regulatory reporting errors, and reconciliation breaks that are far
more expensive to unwind days later than they are to catch same-day. Back-office and
operations teams run **reconciliation** as a daily (or more frequent) control: compare
every trade_id across both systems, classify every discrepancy by how serious it is,
and route the critical ones to a human before they become real losses.

This project simulates that control loop end-to-end: two independent trade feeds,
a matching/reconciliation engine, a rule-based anomaly detector layered on top (price
outliers, duplicate trade IDs, stale failed trades, counterparties with abnormally high
break rates), automatic report generation, a REST API for ops tooling to query results,
and a Grafana dashboard so the health of the process is visible at a glance.

## Project structure

```
trade-reconciliation/
├── app/
│   ├── main.py               # FastAPI app entry point
│   ├── reconciler.py         # Core reconciliation logic
│   ├── anomaly_detector.py   # Anomaly detection rules engine
│   ├── report_generator.py   # CSV + JSON report generation
│   ├── scheduler.py          # APScheduler cron jobs
│   ├── models.py             # Pydantic models
│   ├── database.py           # SQLite with SQLAlchemy
│   └── metrics.py            # Prometheus metrics setup
├── data/
│   ├── broker_feed.csv       # Simulated broker trade data
│   └── internal_records.csv  # Simulated internal trade data
├── reports/                  # Auto-generated reconciliation reports
├── logs/                     # Structured JSON logs
├── scripts/
│   ├── generate_sample_data.py  # Script to generate test trade data
│   ├── run_reconciliation.sh    # Shell script to trigger reconciliation
│   └── cleanup_old_reports.sh   # Cron-friendly cleanup script
├── grafana/
│   ├── dashboard.json        # Grafana dashboard export
│   ├── dashboards.yml        # Grafana dashboard provisioning config
│   └── datasource.yml        # Grafana Prometheus datasource config
├── prometheus.yml            # Prometheus scrape config
├── docker-compose.yml        # Runs app + Prometheus + Grafana
├── Dockerfile
├── requirements.txt
└── .env                      # Local configuration (placeholders, no secrets)
```

## How reconciliation works

1. Both CSVs are loaded and matched on `trade_id`.
2. For every matched pair, the engine compares `price` (>0.01% difference),
   `quantity`, `status`, and `settlement_date`. Trades present in only one source are
   flagged as `MISSING_IN_BROKER` / `MISSING_IN_INTERNAL`.
3. Every discrepancy is classified as `CRITICAL`, `WARNING`, or `INFO` based on how
   large the deviation is (e.g. a >5% price gap or any `FAILED` status conflict is
   `CRITICAL`; a settlement-date-only mismatch is `INFO`).
4. The rule-based anomaly detector then runs independently:
   - Price deviates >2% from the daily average for that symbol
   - Duplicate `trade_id`s within a feed
   - `FAILED` trades still unresolved more than T+2 days past settlement
   - Counterparties with a >10% mismatch rate against the broker feed
5. Results are persisted to SQLite, a JSON + CSV report is written to `reports/`, and
   Prometheus gauges/histograms are updated.

## Setup

### 1. Local (no Docker)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# generate simulated trade data (~15% mismatch rate)
python scripts/generate_sample_data.py 500

# run the API (also starts the 5-minute reconciliation scheduler)
uvicorn app.main:app --reload --port 8000
```

Then visit:
- API docs: http://localhost:8000/docs
- Metrics: http://localhost:8000/metrics

### 2. Docker Compose (app + Prometheus + Grafana)

```bash
# generate sample data first so the app has something to reconcile
python scripts/generate_sample_data.py 500

docker-compose up --build
```

- App: http://localhost:8000
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (login `admin` / `admin`; the "Trade Reconciliation &
  Anomaly Detection" dashboard and Prometheus datasource are pre-provisioned)

### 3. Shell scripts

```bash
chmod +x scripts/*.sh   # already executable in this repo, needed after a fresh checkout

# trigger a run against a running API and log the result
API_HOST=http://localhost:8000 MISMATCH_ALERT_THRESHOLD=50 ./scripts/run_reconciliation.sh

# purge old report files (cron-friendly)
REPORT_RETENTION_DAYS=30 ./scripts/cleanup_old_reports.sh
```

`run_reconciliation.sh` exits `1` if the mismatch count from the run exceeds
`MISMATCH_ALERT_THRESHOLD`, so it can be wired directly into a monitoring/alerting cron
job. `cleanup_old_reports.sh` is safe to run daily via cron/Task Scheduler.

## API endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/reconciliation/run` | Trigger a reconciliation run manually |
| GET | `/reconciliation/status` | Latest reconciliation summary |
| GET | `/reconciliation/mismatches?severity=CRITICAL` | List mismatches, optionally filtered |
| GET | `/reconciliation/anomalies` | List detected anomalies |
| GET | `/reports/latest` | Latest report (JSON) |
| GET | `/trades/search?symbol=AAPL` | Search trades by symbol/status/date |
| POST | `/trades/upload` | Upload a replacement broker feed CSV |
| GET | `/metrics` | Prometheus metrics |

## Configuration

All configuration lives in `.env` (placeholders only, no secrets):

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./trades.db` | SQLAlchemy connection string |
| `MISMATCH_ALERT_THRESHOLD` | `50` | Alert threshold used by `run_reconciliation.sh` |
| `REPORT_RETENTION_DAYS` | `30` | Report retention used by `cleanup_old_reports.sh` |
| `SCHEDULER_INTERVAL_MINUTES` | `5` | How often the background scheduler reconciles |
| `BROKER_FEED_PATH` | `data/broker_feed.csv` | Broker feed CSV path |
| `INTERNAL_RECORDS_PATH` | `data/internal_records.csv` | Internal records CSV path |
| `LOG_LEVEL` | `INFO` | Application log level |

## Notes

- No authentication, no frontend UI, no ML models, and no external API calls — this is
  an intentionally self-contained simulation (rule-based anomaly detection is the norm
  in real reconciliation ops, not a limitation).
- SQLite is sufficient here since the volumes are simulated; swap `DATABASE_URL` for a
  Postgres/MySQL DSN to point this at a real database without code changes.
