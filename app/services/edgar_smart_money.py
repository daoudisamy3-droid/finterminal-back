"""Logique pure du signal Smart Money (Form 4 SEC).

Fonctions stdlib uniquement : `compute_smart_money_signal` est testée offline
avec des fixtures à la main. L'extraction depuis Form4 (`extract_market_transactions`)
isole l'accès au DataFrame edgartools mais ne devine pas le schéma sans réseau.

Règles invariantes (consigne) :
- Le signal n'agrège QUE les trades open-market (purchase/sale = codes P/S).
- Grants, exercices d'options, gifts, retenues fiscales sont EXCLUS du signal.
- Signal primaire sur les `shares` (toujours présentes), value en corroboration.
- `price` manquant sur une transaction → `value` = None (zéro-défaut interdit).
- Côté sans aucune transaction → `value` = 0 (vrai zéro, distinct du cas "prix inconnu").
- Seuil de matérialité : verdict NEUTRE forcé si moins de MIN_DISTINCT_INSIDERS
  insiders distincts ont tradé dans la fenêtre (anti-bruit "1 director").
- ACCUMULATION si net_shares > 0 ; DISTRIBUTION si < 0 ; NEUTRE sinon.
"""

from __future__ import annotations

import itertools
import logging
from typing import Any

logger = logging.getLogger(__name__)

OPEN_MARKET_TYPES = {"purchase", "sale"}

# Seuil de matérialité : moins de N insiders distincts → NEUTRE forcé.
MIN_DISTINCT_INSIDERS = 2


def _coerce_shares(raw: Any) -> int:
    """Convertit le champ Shares (string ou int) en int positif. 0 si illisible."""
    if raw is None:
        return 0
    if isinstance(raw, (int,)) and not isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, float):
        try:
            return int(raw)
        except (ValueError, OverflowError):
            return 0
    if isinstance(raw, str):
        # edgartools fait : int("0" + "".join(itertools.takewhile(str.isdigit, s)))
        digits = "".join(itertools.takewhile(str.isdigit, raw.strip()))
        return int("0" + digits)
    try:
        return int(raw)
    except (ValueError, TypeError):
        return 0


def _coerce_price(raw: Any) -> float | None:
    """Convertit Price en float, None si NaN/illisible. JAMAIS 0 par défaut."""
    if raw is None:
        return None
    if isinstance(raw, float) and raw != raw:  # NaN
        return None
    try:
        return float(raw)
    except (ValueError, TypeError):
        return None


def extract_market_transactions(form4: Any, insider: str | None) -> list[dict]:
    """Liste de transactions open-market normalisées depuis un Form4 edgartools.

    Lit le DataFrame `market_trades` (filtré P/S côté edgartools) et applique
    la règle price/value : `value = shares * price` si price connu, sinon None.
    """
    out: list[dict] = []
    mt = getattr(form4, "market_trades", None)
    if mt is None:
        return out
    try:
        empty = mt.empty
    except AttributeError:
        return out
    if empty:
        return out

    for _, row in mt.iterrows():
        ad = row.get("AcquiredDisposed") if hasattr(row, "get") else getattr(row, "AcquiredDisposed", None)
        if ad not in ("A", "D"):
            continue
        ttype = "purchase" if ad == "A" else "sale"
        shares = _coerce_shares(row.get("Shares") if hasattr(row, "get") else getattr(row, "Shares", None))
        price = _coerce_price(row.get("Price") if hasattr(row, "get") else getattr(row, "Price", None))
        value = shares * price if price is not None else None

        raw_date = row.get("Date") if hasattr(row, "get") else getattr(row, "Date", None)
        date_str: str | None
        if raw_date is None:
            date_str = None
        elif hasattr(raw_date, "isoformat"):
            try:
                date_str = raw_date.isoformat()[:10]
            except Exception:
                date_str = str(raw_date)[:10]
        else:
            date_str = str(raw_date)[:10] or None

        raw_sec = row.get("Security") if hasattr(row, "get") else getattr(row, "Security", None)
        security_title = str(raw_sec) if raw_sec is not None else None

        out.append(
            {
                "date": date_str,
                "insider": insider,
                "type": ttype,
                "shares": shares,
                "price": price,
                "value": value,
                "security_title": security_title,
            }
        )
    return out


def _aggregate_value(side_transactions: list[dict]) -> float | None:
    """Somme des `value` d'un côté (purchases ou sales).

    Sémantique :
    - Liste vide (aucune transaction de ce côté) → 0.0 (vrai zéro, pas None).
    - Au moins une transaction dont `value` est None (prix manquant) → None.
    - Sinon → somme.
    """
    if not side_transactions:
        return 0.0
    values = [t.get("value") for t in side_transactions]
    if any(v is None for v in values):
        return None
    return float(sum(values))


def compute_smart_money_signal(
    transactions: list[dict],
    filings_count: int,
    filings_failed: int,
    window_truncated: bool = False,
    window_days_requested: int | None = None,
    window_days_effective: int | None = None,
) -> dict:
    """Agrège les transactions open-market en signal {verdict, verdict_reason, agrégats}.

    `transactions` doit déjà être filtré open-market (type ∈ {purchase, sale}).
    - `value_*` = 0 si aucune transaction de ce côté ; None si une transaction a
      `value` manquant ; somme sinon.
    - `net_value` calculable dès que les deux côtés sont non-None.
    - Verdict NEUTRE forcé si `distinct_insiders < MIN_DISTINCT_INSIDERS`
      (seuil de matérialité anti-"1 director").

    `window_days_requested` / `window_days_effective` : la fenêtre demandée par
    l'appelant et celle réellement couverte. Elles divergent quand le cap de
    filings tronque la sélection (`window_truncated`). Le consommateur doit
    lire l'effective — l'annoncer, c'est ne pas faire croire que la fenêtre
    demandée a été honorée.
    """
    open_market = [t for t in transactions if t.get("type") in OPEN_MARKET_TYPES]

    purchases = [t for t in open_market if t.get("type") == "purchase"]
    sales = [t for t in open_market if t.get("type") == "sale"]

    shares_acquired = sum(int(t.get("shares") or 0) for t in purchases)
    shares_disposed = sum(int(t.get("shares") or 0) for t in sales)

    value_acquired = _aggregate_value(purchases)
    value_disposed = _aggregate_value(sales)

    buyers = {t.get("insider") for t in purchases if t.get("insider")}
    sellers = {t.get("insider") for t in sales if t.get("insider")}
    distinct_insiders_set = {
        t.get("insider") for t in open_market if t.get("insider")
    }
    distinct_insiders = len(distinct_insiders_set)

    net_shares = shares_acquired - shares_disposed
    if value_acquired is not None and value_disposed is not None:
        net_value: float | None = value_acquired - value_disposed
    else:
        net_value = None

    if not open_market:
        verdict = "NEUTRE"
        verdict_reason = "no_market_trades"
    elif distinct_insiders < MIN_DISTINCT_INSIDERS:
        verdict = "NEUTRE"
        verdict_reason = "insufficient_breadth"
    elif net_shares > 0:
        verdict = "ACCUMULATION"
        verdict_reason = "net_buying"
    elif net_shares < 0:
        verdict = "DISTRIBUTION"
        verdict_reason = "net_selling"
    else:
        verdict = "NEUTRE"
        verdict_reason = "balanced"

    dates = [t.get("date") for t in open_market if t.get("date")]
    window_start = min(dates) if dates else None
    window_end = max(dates) if dates else None

    return {
        "verdict": verdict,
        "verdict_reason": verdict_reason,
        "net_shares": net_shares,
        "net_value": net_value,
        "shares_acquired": shares_acquired,
        "shares_disposed": shares_disposed,
        "value_acquired": value_acquired,
        "value_disposed": value_disposed,
        "n_buyers": len(buyers),
        "n_sellers": len(sellers),
        "distinct_insiders": distinct_insiders,
        "zero_sells_flag": shares_disposed == 0,
        "window_start": window_start,
        "window_end": window_end,
        "window_truncated": window_truncated,
        "window_days_requested": window_days_requested,
        "window_days_effective": window_days_effective,
        "filings_count": filings_count,
        "filings_failed": filings_failed,
    }
