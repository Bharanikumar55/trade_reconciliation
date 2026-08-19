from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    INFO = "INFO"


class TradeStatus(str, Enum):
    SETTLED = "SETTLED"
    PENDING = "PENDING"
    FAILED = "FAILED"


class Trade(BaseModel):
    trade_id: str
    symbol: str
    quantity: int
    price: float
    trade_date: str
    settlement_date: str
    counterparty: str
    status: TradeStatus


class MismatchOut(BaseModel):
    id: int
    run_id: int
    trade_id: str
    mismatch_type: str
    field: Optional[str] = None
    expected_value: Optional[str] = None
    actual_value: Optional[str] = None
    severity: Severity
    detected_at: datetime

    model_config = {"from_attributes": True}


class AnomalyOut(BaseModel):
    id: int
    run_id: int
    trade_id: Optional[str] = None
    anomaly_type: str
    severity: Severity
    description: str
    detected_at: datetime

    model_config = {"from_attributes": True}


class ReconciliationSummary(BaseModel):
    run_id: int
    run_timestamp: datetime
    total_trades: int
    matched_count: int
    mismatch_count: int
    anomaly_count: int
    duration_seconds: float

    model_config = {"from_attributes": True}


class ReconciliationTriggerResponse(BaseModel):
    message: str
    summary: ReconciliationSummary
