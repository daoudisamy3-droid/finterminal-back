"""Import des transactions depuis un fichier Excel.

Lit UNIQUEMENT la feuille "Transactions" (positions/clôturées sont recalculées).
Pour les transactions USD, le taux EUR/USD à la date est récupéré automatiquement.
Idempotence via le paramètre `replace`.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from typing import Any

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Transaction
from app.services.fx import FXService

logger = logging.getLogger(__name__)

_SHEET = "Transactions"

_SENS_MAP = {
    "achat": "BUY",
    "buy": "BUY",
    "vente": "SELL",
    "sell": "SELL",
    "dividende": "DIVIDEND",
    "dividend": "DIVIDEND",
}

# En-têtes français -> clé interne. Normalisés (lower, strip).
_COLUMN_MAP = {
    "date": "date",
    "heure": "heure",
    "sens": "sens",
    "ticker": "ticker",
    "entreprise": "company",
    "isin": "isin",
    "quantité": "quantity",
    "quantite": "quantity",
    "prix unitaire": "unit_price",
    "devise": "currency",
    "valeur négociée": "traded_value",
    "valeur negociee": "traded_value",
    "frais": "fees",
    "flux net (cash)": "net_cash_flow",
    "flux net": "net_cash_flow",
    "id trading": "trading_id",
}


def _norm_header(h: Any) -> str:
    return str(h).strip().lower()


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip().replace(" ", "").replace(" ", "").replace(",", ".")
        if s == "" or s == "-":
            return None
        try:
            return float(s)
        except ValueError:
            return None
    if pd.isna(value):
        return None
    return float(value)


def _to_date(value: Any) -> date | None:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return pd.to_datetime(s, dayfirst=True).date()
    except Exception:
        return None


def _clean_str(value: Any) -> str | None:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    s = str(value).strip()
    return s or None


async def import_from_excel(
    file_bytes: bytes, db: AsyncSession, fx: FXService, replace: bool = False
) -> dict[str, Any]:
    """Importe la feuille Transactions. Retourne un rapport d'import."""
    try:
        df = pd.read_excel(BytesIO(file_bytes), sheet_name=_SHEET)
    except ValueError as e:
        return {"imported": 0, "skipped": 0, "errors": [f"Feuille '{_SHEET}' introuvable : {e}"]}
    except Exception as e:
        return {"imported": 0, "skipped": 0, "errors": [f"Lecture Excel échouée : {e}"]}

    rename = {col: _COLUMN_MAP[_norm_header(col)] for col in df.columns if _norm_header(col) in _COLUMN_MAP}
    df = df.rename(columns=rename)

    existing = await db.scalar(select(func.count()).select_from(Transaction))
    if existing and not replace:
        return {
            "imported": 0,
            "skipped": int(existing),
            "errors": [],
            "warning": (
                f"{existing} transactions déjà présentes. "
                "Relancer avec replace=true pour écraser."
            ),
        }

    if replace and existing:
        await db.execute(delete(Transaction))
        logger.info("Table transactions vidée avant import (replace=true)")

    imported = 0
    errors: list[str] = []
    fx_cache: dict[date, float | None] = {}

    for idx, row in df.iterrows():
        try:
            sens_raw = _clean_str(row.get("sens"))
            ticker = _clean_str(row.get("ticker"))
            if sens_raw is None or ticker is None:
                continue
            ttype = _SENS_MAP.get(sens_raw.lower())
            if ttype is None:
                errors.append(f"Ligne {idx}: sens inconnu '{sens_raw}'")
                continue

            tx_date = _to_date(row.get("date"))
            if tx_date is None:
                errors.append(f"Ligne {idx}: date invalide")
                continue

            currency = (_clean_str(row.get("currency")) or "EUR").upper()
            quantity = _to_float(row.get("quantity"))
            unit_price = _to_float(row.get("unit_price"))
            fees = _to_float(row.get("fees")) or 0.0
            net_cash_flow = _to_float(row.get("net_cash_flow"))

            dividend_amount = None
            if ttype == "DIVIDEND":
                dividend_amount = net_cash_flow

            if currency == "EUR":
                fx_rate = 1.0
            else:
                if tx_date not in fx_cache:
                    eurusd = await fx.get_eurusd_rate_at_date(tx_date)
                    fx_cache[tx_date] = FXService.usd_to_eur_rate(eurusd)
                fx_rate = fx_cache[tx_date]

            db.add(
                Transaction(
                    date=tx_date,
                    transaction_type=ttype,
                    ticker=ticker.upper(),
                    company=_clean_str(row.get("company")),
                    isin=_clean_str(row.get("isin")),
                    quantity=quantity,
                    unit_price=unit_price,
                    currency=currency,
                    fees=fees,
                    net_cash_flow=net_cash_flow,
                    fx_rate_to_eur=fx_rate,
                    fx_rate_source="auto",
                    dividend_amount=dividend_amount,
                )
            )
            imported += 1
        except Exception as e:
            errors.append(f"Ligne {idx}: {e}")

    await db.commit()
    logger.info("Import terminé : %d transactions, %d erreurs", imported, len(errors))
    return {"imported": imported, "skipped": 0, "errors": errors}
