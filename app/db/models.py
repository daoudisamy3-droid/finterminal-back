"""Modèles de données Postgres.

- `transactions` : source de vérité unique du module Portfolio. Positions, PRU,
  P&L, clôturées sont TOUJOURS recalculés, jamais stockés.
- `universe` : univers d'actions FinanceDatabase, couche de DÉCOUVERTE.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
)

from app.db.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Transaction(Base):
    """Une transaction : achat, vente ou dividende (devise native)."""

    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date, nullable=False)
    transaction_type = Column(String, nullable=False)  # BUY | SELL | DIVIDEND
    ticker = Column(String, nullable=False, index=True)
    company = Column(String, nullable=True)
    isin = Column(String, nullable=True)
    quantity = Column(Float, nullable=True)  # null pour DIVIDEND
    unit_price = Column(Float, nullable=True)  # prix par action (devise native), null pour DIVIDEND
    currency = Column(String, nullable=False)  # USD | EUR
    fees = Column(Float, nullable=False, default=0.0)  # frais (devise native)
    net_cash_flow = Column(Float, nullable=True)  # flux net (négatif achat, positif vente/div)
    fx_rate_to_eur = Column(Float, nullable=True)  # 1 unité native -> EUR (EUR=1.0)
    fx_rate_source = Column(String, default="auto")  # auto | manual
    dividend_amount = Column(Float, nullable=True)  # montant du dividende (devise native)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    def to_dict(self) -> dict:
        """Sérialise la transaction (dates en ISO) pour le moteur et l'API."""
        return {
            "id": self.id,
            "date": self.date.isoformat() if self.date else None,
            "transaction_type": self.transaction_type,
            "ticker": self.ticker,
            "company": self.company,
            "isin": self.isin,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "currency": self.currency,
            "fees": self.fees,
            "net_cash_flow": self.net_cash_flow,
            "fx_rate_to_eur": self.fx_rate_to_eur,
            "fx_rate_source": self.fx_rate_source,
            "dividend_amount": self.dividend_amount,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Universe(Base):
    """Une ligne de l'univers d'actions FinanceDatabase.

    Couche de DÉCOUVERTE : aucun champ ne doit alimenter un calcul financier ou
    un signal. Le GICS de FinanceDatabase est approximé par la communauté, et
    `market_cap` est une CATÉGORIE textuelle (« Large Cap »…), pas un montant.

    Alimentée exclusivement par `scripts/refresh_universe.py`, en manuel.
    """

    __tablename__ = "universe"

    symbol = Column(String, primary_key=True)
    name = Column(String, nullable=True)
    sector = Column(String, nullable=True, index=True)
    industry = Column(String, nullable=True, index=True)
    country = Column(String, nullable=True, index=True)
    market_cap = Column(String, nullable=True, index=True)  # catégorie, pas un montant
    exchange = Column(String, nullable=True, index=True)  # code place (NYQ, NMS…)
    mic = Column(String, nullable=True, index=True)  # MIC ISO 10383 (XNYS, XNAS…)
    summary = Column(Text, nullable=True)
    delisted = Column(Boolean, nullable=False, default=False, index=True)
    snapshot_date = Column(Date, nullable=False)
    snapshot_date_source = Column(String, nullable=False)

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO) pour l'API."""
        return {
            "symbol": self.symbol,
            "name": self.name,
            "sector": self.sector,
            "industry": self.industry,
            "country": self.country,
            "market_cap": self.market_cap,
            "exchange": self.exchange,
            "mic": self.mic,
            "summary": self.summary,
            "delisted": self.delisted,
            "snapshot_date": (
                self.snapshot_date.isoformat() if self.snapshot_date else None
            ),
            "snapshot_date_source": self.snapshot_date_source,
        }
