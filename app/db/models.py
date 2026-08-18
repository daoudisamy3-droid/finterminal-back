"""Modèles de données Postgres.

- `transactions` : source de vérité unique du module Portfolio. Positions, PRU,
  P&L, clôturées sont TOUJOURS recalculés, jamais stockés.
- `universe` : univers d'actions FinanceDatabase, couche de DÉCOUVERTE.
- `thirteenf_breadth` : breadth institutionnelle 13F pré-calculée depuis les
  jeux de données structurés SEC.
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


class ThirteenFBreadth(Base):
    """Breadth institutionnelle d'un titre sur un trimestre 13F.

    Une ligne = (symbole, trimestre). Alimentée exclusivement par
    `scripts/refresh_13f.py`, en manuel, depuis les jeux de données structurés
    13F de la SEC. Aucun calcul n'est fait à la lecture : le script écrit le
    signal déjà arbitré (variation, médiane du trimestre, excès), pour que
    l'endpoint tienne en une requête et que le seuil reste auditable.

    `quarter_median_pct_change` est volontairement dupliqué sur chaque ligne du
    trimestre : la ligne doit se suffire à elle-même pour l'affichage
    ExpandableCalc, sans jointure ni second aller-retour.
    """

    __tablename__ = "thirteenf_breadth"

    symbol = Column(String, primary_key=True)
    period = Column(Date, primary_key=True)  # fin du trimestre de rapport

    investors_holding = Column(Integer, nullable=False)
    previous_period = Column(Date, nullable=True)
    previous_investors_holding = Column(Integer, nullable=True)

    # Variation brute, dérive transversale du trimestre, et l'écart entre les
    # deux — c'est `excess_vs_median` qui porte le verdict, pas la variation.
    pct_change = Column(Float, nullable=True)
    quarter_median_pct_change = Column(Float, nullable=True)
    excess_vs_median = Column(Float, nullable=True)

    cusips = Column(String, nullable=True)  # CUSIP agrégés, séparés par virgule
    source_dataset = Column(String, nullable=False)  # fenêtre de dépôt SEC
    snapshot_date = Column(Date, nullable=False)  # date d'ingestion

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO) pour l'API."""
        return {
            "symbol": self.symbol,
            "period": self.period.isoformat() if self.period else None,
            "investors_holding": self.investors_holding,
            "previous_period": (
                self.previous_period.isoformat() if self.previous_period else None
            ),
            "previous_investors_holding": self.previous_investors_holding,
            "pct_change": self.pct_change,
            "quarter_median_pct_change": self.quarter_median_pct_change,
            "excess_vs_median": self.excess_vs_median,
            "cusips": self.cusips.split(",") if self.cusips else [],
            "source_dataset": self.source_dataset,
            "snapshot_date": (
                self.snapshot_date.isoformat() if self.snapshot_date else None
            ),
        }
