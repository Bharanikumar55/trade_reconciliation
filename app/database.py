from datetime import datetime

from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

from app.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    total_trades = Column(Integer, default=0)
    matched_count = Column(Integer, default=0)
    mismatch_count = Column(Integer, default=0)
    anomaly_count = Column(Integer, default=0)
    duration_seconds = Column(Float, default=0.0)

    mismatches = relationship("Mismatch", back_populates="run", cascade="all, delete-orphan")
    anomalies = relationship("Anomaly", back_populates="run", cascade="all, delete-orphan")


class Mismatch(Base):
    __tablename__ = "mismatches"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("reconciliation_runs.id"), index=True)
    trade_id = Column(String, index=True)
    mismatch_type = Column(String, index=True)  # MISSING_IN_BROKER, MISSING_IN_INTERNAL, PRICE, QUANTITY, STATUS, SETTLEMENT_DATE
    field = Column(String, nullable=True)
    expected_value = Column(String, nullable=True)
    actual_value = Column(String, nullable=True)
    severity = Column(String, index=True)  # CRITICAL, WARNING, INFO
    detected_at = Column(DateTime, default=datetime.utcnow)

    run = relationship("ReconciliationRun", back_populates="mismatches")


class Anomaly(Base):
    __tablename__ = "anomalies"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("reconciliation_runs.id"), index=True)
    trade_id = Column(String, index=True, nullable=True)
    anomaly_type = Column(String, index=True)  # PRICE_DEVIATION, DUPLICATE_TRADE_ID, STALE_FAILED, COUNTERPARTY_MISMATCH_RATE
    severity = Column(String, index=True)
    description = Column(String)
    detected_at = Column(DateTime, default=datetime.utcnow)

    run = relationship("ReconciliationRun", back_populates="anomalies")


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
