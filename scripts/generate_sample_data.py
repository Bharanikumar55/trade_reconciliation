"""Generates simulated broker_feed.csv and internal_records.csv with injected mismatches."""
import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

SYMBOLS = {
    "AAPL": (150, 220),
    "MSFT": (300, 430),
    "GOOGL": (120, 180),
    "AMZN": (140, 200),
    "TSLA": (180, 300),
    "RELIANCE": (2400, 3100),
    "TCS": (3400, 4200),
    "INFY": (1400, 1900),
    "HDFCBANK": (1400, 1700),
    "NVDA": (400, 950),
}

COUNTERPARTIES = [
    "GOLDMAN_SACHS", "MORGAN_STANLEY", "JPMORGAN", "CITI", "BARCLAYS",
    "HSBC", "ICICI_SEC", "KOTAK", "NOMURA", "UBS",
]

STATUSES = ["SETTLED", "PENDING", "FAILED"]
STATUS_WEIGHTS = [0.75, 0.15, 0.10]

MISMATCH_RATE = 0.15


def random_date(days_back_min: int, days_back_max: int) -> datetime:
    days_back = random.randint(days_back_min, days_back_max)
    return datetime.utcnow() - timedelta(days=days_back)


_daily_base_price_cache: dict[tuple[str, str], float] = {}


def _daily_base_price(symbol: str, date_str: str) -> float:
    """A stable 'true' price for a symbol on a given day, so intra-day trades cluster
    tightly around it (real market prices don't roam the full 52-week range trade to
    trade). Anomaly injection later adds a minority of genuine outliers on top."""
    key = (symbol, date_str)
    if key not in _daily_base_price_cache:
        low, high = SYMBOLS[symbol]
        _daily_base_price_cache[key] = random.uniform(low, high)
    return _daily_base_price_cache[key]


def generate_trade(trade_num: int, force_price_outlier: bool = False) -> dict:
    symbol = random.choice(list(SYMBOLS.keys()))
    trade_date = random_date(1, 10)
    date_str = trade_date.strftime("%Y-%m-%d")
    base_price = _daily_base_price(symbol, date_str)

    if force_price_outlier:
        # genuine anomaly: far outside normal intra-day noise
        noise_pct = random.uniform(0.03, 0.08) * random.choice([-1, 1])
    else:
        # normal intra-day noise, well under the 2% anomaly threshold
        noise_pct = random.uniform(-0.008, 0.008)
    price = round(base_price * (1 + noise_pct), 2)

    quantity = random.choice([10, 25, 50, 100, 250, 500, 1000])
    settlement_date = trade_date + timedelta(days=2)
    status = random.choices(STATUSES, weights=STATUS_WEIGHTS, k=1)[0]

    return {
        "trade_id": f"TRD{trade_num:06d}",
        "symbol": symbol,
        "quantity": quantity,
        "price": price,
        "trade_date": date_str,
        "settlement_date": settlement_date.strftime("%Y-%m-%d"),
        "counterparty": random.choice(COUNTERPARTIES),
        "status": status,
    }


def apply_mismatch(trade: dict) -> dict:
    """Return a mutated copy simulating what the *internal* system recorded differently."""
    mutated = dict(trade)
    mismatch_kind = random.choice(["price", "quantity", "status", "settlement_date", "missing"])

    if mismatch_kind == "price":
        drift_pct = random.uniform(0.005, 0.05) * random.choice([-1, 1])
        mutated["price"] = round(trade["price"] * (1 + drift_pct), 2)
    elif mismatch_kind == "quantity":
        mutated["quantity"] = trade["quantity"] + random.choice([-50, -10, 10, 50, 100])
        mutated["quantity"] = max(1, mutated["quantity"])
    elif mismatch_kind == "status":
        other_statuses = [s for s in STATUSES if s != trade["status"]]
        mutated["status"] = random.choice(other_statuses)
    elif mismatch_kind == "settlement_date":
        base = datetime.strptime(trade["settlement_date"], "%Y-%m-%d")
        shifted = base + timedelta(days=random.choice([-2, -1, 1, 2]))
        mutated["settlement_date"] = shifted.strftime("%Y-%m-%d")
    elif mismatch_kind == "missing":
        mutated["__drop__"] = True

    return mutated


def write_csv(path: Path, rows: list[dict]):
    fieldnames = ["trade_id", "symbol", "quantity", "price", "trade_date",
                  "settlement_date", "counterparty", "status"]
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in fieldnames})


PRICE_OUTLIER_RATE = 0.03


def generate(num_trades: int = 500, seed: int | None = None):
    if seed is not None:
        random.seed(seed)
    _daily_base_price_cache.clear()

    broker_rows = []
    internal_rows = []

    for i in range(1, num_trades + 1):
        trade = generate_trade(i, force_price_outlier=random.random() < PRICE_OUTLIER_RATE)
        broker_rows.append(trade)

        if random.random() < MISMATCH_RATE:
            mutated = apply_mismatch(trade)
            if mutated.get("__drop__"):
                # Trade exists in broker feed but missing from internal records
                continue
            internal_rows.append(mutated)
        else:
            internal_rows.append(dict(trade))

    # Also inject a few trades that exist only in internal records (missing from broker)
    extra_count = max(1, num_trades // 100)
    for j in range(extra_count):
        trade = generate_trade(num_trades + 1000 + j)
        internal_rows.append(trade)

    # Inject a couple of duplicate trade_ids into the broker feed for anomaly detection
    if broker_rows:
        for _ in range(max(1, num_trades // 150)):
            dup = dict(random.choice(broker_rows))
            broker_rows.append(dup)

    DATA_DIR.mkdir(exist_ok=True)
    write_csv(DATA_DIR / "broker_feed.csv", broker_rows)
    write_csv(DATA_DIR / "internal_records.csv", internal_rows)

    print(f"Generated {len(broker_rows)} broker rows -> {DATA_DIR / 'broker_feed.csv'}")
    print(f"Generated {len(internal_rows)} internal rows -> {DATA_DIR / 'internal_records.csv'}")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    generate(n)
