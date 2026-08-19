import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool_env(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes")


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./trades.db")
MISMATCH_ALERT_THRESHOLD = int(os.getenv("MISMATCH_ALERT_THRESHOLD", "50"))
REPORT_RETENTION_DAYS = int(os.getenv("REPORT_RETENTION_DAYS", "30"))
SCHEDULER_INTERVAL_MINUTES = int(os.getenv("SCHEDULER_INTERVAL_MINUTES", "5"))

BROKER_FEED_PATH = str(BASE_DIR / os.getenv("BROKER_FEED_PATH", "data/broker_feed.csv"))
INTERNAL_RECORDS_PATH = str(BASE_DIR / os.getenv("INTERNAL_RECORDS_PATH", "data/internal_records.csv"))

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

REPORTS_DIR = BASE_DIR / "reports"
LOGS_DIR = BASE_DIR / "logs"
DATA_DIR = BASE_DIR / "data"

REPORTS_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)
DATA_DIR.mkdir(exist_ok=True)

PRICE_MISMATCH_PCT_THRESHOLD = 0.0001  # 0.01%
PRICE_ANOMALY_DEVIATION_PCT = 0.02  # 2% from daily symbol average
COUNTERPARTY_MISMATCH_RATE_THRESHOLD = 0.10  # 10%
FAILED_STATUS_GRACE_DAYS = 2  # T+2
