"""Lot 3-1a — les ratios financiers de MSCI et de S&P, côte à côte, jamais mêlés.

Logique pure : ni réseau, ni base. On lui donne le bilan et le compte de
résultat du dernier exercice (lignes Yahoo, celles que sert
`ticker_fundamentals`), les clôtures mensuelles non ajustées des dividendes,
les nombres d'actions datés et les divisions ; il rend les deux lectures
publiées, chaque seuil cité avec sa page.

Décision : `docs/filtre-sectoriel-charia.md`.

## Ce que la Phase 0 a tranché (`docs/phase0/filtre-sectoriel.md`)

- **Deux dénominateurs, donc deux lectures.** MSCI Islamic Index Series divise
  par l'actif total (p. 6), S&P par la capitalisation moyenne sur 36 mois
  (p. 7). Sur `TMDX`, détenu, la même dette pèse 48,60 % de l'actif et 14,84 %
  de la capitalisation : l'une est au-delà de la sortie MSCI (35 %), l'autre
  sous le maximum S&P (30 %). Aucune des deux n'est « la bonne ».
- **La capitalisation se dérive ici** : clôture de fin de mois × dernier nombre
  d'actions connu, les deux à la même échelle de division (les clôtures Yahoo
  sont ajustées des divisions, pas les nombres d'actions datés).
- **Les pointes de `get_shares_full` s'écartent** : RIO sert 1 996 M d'actions
  les 22/01 et 04/02/2026 entre deux paliers à ~1 626 M, ce qui gonflait la
  moyenne de 0,78 %. Règle de la sonde reprise telle quelle (`spikes`).
- **Moins de 36 mois de cotation = dénominateur S&P `null`** (TTAN 24 mois,
  NAVN 14). Le texte S&P relu le 2026-12-28 n'en dit rien ; MSCI M-Series
  moyenne les mois disponibles (p. 6) mais c'est une autre série que celle
  servie ici. Jamais la capitalisation du jour à la place.
- **La ligne « cash » lue est la large** (`Cash Cash Equivalents And Short Term
  Investments`) : les deux textes visent le cash ET les titres porteurs
  d'intérêts. Elle diffère de la stricte sur 5 titres sur 11 ; elle est nommée.
- **`Total Debt` de Yahoo compte les loyers capitalisés** (EOG : 7 819 M de
  dette + 589 M de loyers). Ni MSCI (p. 6) ni S&P (p. 7) ne disent s'ils les
  incluent : c'est écrit dans la réponse, pas tranché.

## Ce qui n'est PAS servi, et pourquoi

Aucun statut d'ensemble « conforme » : il exige l'état à la revue précédente
et trois revues consécutives au-delà du seuil (MSCI p. 7, S&P p. 7), la
moyenne des quatre derniers rapports (MSCI p. 7), et le filtre d'activité
(lot 3-2). La tolérance de 5 % du revenu ne se calcule pas : aucune source ne
donne le revenu des activités interdites ; seule la part des produits
d'intérêts, qui en est un minorant, est servie, sous ce nom. Une information
manquante est `null` avec la ligne nommée — MSCI (p. 4 §2) la compte comme
une exclusion, ce que la réponse dit sans l'appliquer.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Mapping

__all__ = [
    "SHAPE_VERSION",
    "from_sources",
    "last_closed_month",
    "latest_period",
    "month_window",
    "shariah_ratios",
    "spikes",
]

SHAPE_VERSION = 1

MSCI_SOURCE = {
    "document": "docs/sources/msci-islamic-index-series-methodology-2025-12.md",
    "title": "MSCI Islamic Index Series Methodology",
    "version": "December 2025",
    "sha256": "c2fb7c764e5964ebd8f4534f385d18373c376733bf83610402bb6b3746d4eefb",
}
SP_SOURCE = {
    "document": "docs/sources/sp-shariah-indices-methodology-2026-12.md",
    "title": "S&P Shariah Indices Methodology",
    "version": "December 2026",
    "sha256": "7526913493c74e19a158f871da3f8815e1391b3ac7c0688a760038a232f74b1a",
}

# MSCI p. 7, §2.2.1 (Islamic Index Series, dénominateur actif total).
MSCI_THRESHOLDS: dict[str, dict[str, Any]] = {
    "total_debt": {"entry_buffer_pct": 30.00, "threshold_pct": 33.33, "exit_buffer_pct": 35.00, "page": 7},
    "cash_and_interest_bearing_securities": {
        "entry_buffer_pct": 30.00, "threshold_pct": 33.33, "exit_buffer_pct": 35.00, "page": 7,
    },
    "receivables_and_cash": {"entry_buffer_pct": 46.00, "threshold_pct": 70.00, "exit_buffer_pct": None, "page": 7},
}
# S&P p. 7, « Accounting-Based Screens » : « < 30 % », tampon de deux points.
SP_THRESHOLDS: dict[str, dict[str, Any]] = {
    "leverage": {"maximum_pct": 30.0, "buffer_points": 2.0, "page": 7},
    "cash": {"maximum_pct": 30.0, "buffer_points": 2.0, "page": 7},
}

LINE_DEBT = "Total Debt"
LINE_CASH = "Cash Cash Equivalents And Short Term Investments"
LINE_RECEIVABLES = ("Accounts Receivable", "Receivables")
LINE_ASSETS = "Total Assets"
LINE_INTEREST = ("Interest Income", "Interest Income Non Operating")
LINE_REVENUE = "Operating Revenue"  # `Total Revenue` n'est servi sur aucun titre depuis D236

MONTHS = 36
SPIKE_TOLERANCE = 0.10  # à plus de 10 % de SES DEUX voisines (Phase 0 §2.2 point 3)
SAME_STEP = 0.001  # relevés à moins de 0,1 % l'un de l'autre : une même marche

# Lectures MSCI (p. 7 : « do not exceed », la borne est du côté conforme).
AT_OR_BELOW_ENTRY_BUFFER = "at_or_below_entry_buffer"
BETWEEN_ENTRY_BUFFER_AND_THRESHOLD = "between_entry_buffer_and_threshold"
BETWEEN_THRESHOLD_AND_EXIT_BUFFER = "between_threshold_and_exit_buffer"
ABOVE_EXIT_BUFFER = "above_exit_buffer"
ABOVE_THRESHOLD = "above_threshold"  # créances + cash : pas de zone de sortie
# Lectures S&P (p. 7 : « < 30 % », « within two percentage points »).
BELOW_MAXIMUM = "below_maximum"
WITHIN_TWO_POINT_BUFFER = "within_two_point_buffer"
ABOVE_TWO_POINT_BUFFER = "above_two_point_buffer"

# Raisons d'un `null`.
INPUT_NOT_SERVED = "input_not_served"
NON_POSITIVE_DENOMINATOR = "non_positive_denominator"
FEWER_THAN_36_MONTHS = "fewer_than_36_months_listed"
MONTHLY_CLOSE_MISSING = "monthly_close_missing"
SHARES_COUNT_UNKNOWN = "shares_count_unknown"
CURRENCY_UNKNOWN = "currency_unknown"
CURRENCY_MISMATCH = "statement_and_quote_currency_differ"
INTEREST_INCOME_NOT_SERVED = "interest_income_not_served"
OPERATING_REVENUE_NOT_SERVED = "operating_revenue_not_served"

READINGS = {
    AT_OR_BELOW_ENTRY_BUFFER: "MSCI : sous la marge d'entrée, ou égal",
    BETWEEN_ENTRY_BUFFER_AND_THRESHOLD: "MSCI : au-dessus de la marge d'entrée, sous le seuil ou égal",
    BETWEEN_THRESHOLD_AND_EXIT_BUFFER: "MSCI : au-dessus du seuil, dans la zone de sortie",
    ABOVE_EXIT_BUFFER: "MSCI : au-delà de la zone de sortie",
    ABOVE_THRESHOLD: "MSCI : au-dessus du seuil, ratio sans zone de sortie",
    BELOW_MAXIMUM: "S&P : sous le maximum",
    WITHIN_TWO_POINT_BUFFER: "S&P : au maximum ou au-dessus, à deux points au plus",
    ABOVE_TWO_POINT_BUFFER: "S&P : plus de deux points au-dessus du maximum",
}

NOT_SERVED = [
    "statut d'ensemble : il exige l'état à la revue précédente et trois revues consécutives "
    "(MSCI p. 7, S&P p. 7), plus le filtre d'activité (lot 3-2)",
    "moyenne des quatre derniers rapports (MSCI p. 7) : seul le dernier exercice annuel est lu",
    "tolérance de 5 % du revenu (MSCI p. 4, S&P p. 7) : le revenu des activités interdites "
    "n'est servi par aucune source",
    "série MSCI M-Series (capitalisation moyenne, MSCI p. 6 et 8)",
]
MSCI_MISSING_DATA_RULE = (
    "MSCI (p. 4 §2) compte une information financière manquante comme une exclusion ; "
    "elle est servie ici `null`, inconnue, avec la ligne nommée"
)
DEBT_LINE_NOTE = (
    "`Total Debt` de Yahoo compte les loyers capitalisés (EOG : 589 M sur 8 408 M) ; "
    "ni MSCI (p. 6) ni S&P (p. 7) ne disent s'ils entrent dans la dette"
)
SP_NO_RECEIVABLES_NOTE = (
    "S&P n'a plus de ratio sur les créances dans le texte en vigueur (p. 7) ; "
    "ses versions antérieures en avaient un (historique des changements, p. 32-35)"
)
SP_YOUNG_LISTING_NOTE = (
    "le texte S&P ne dit pas comment il traite moins de 36 mois de cotation : "
    "le dénominateur est alors `null`, jamais la capitalisation du jour"
)


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN


def month_window(last_closed_month: str, n: int = MONTHS) -> list[str]:
    """Les `n` mois `AAAA-MM` qui finissent au dernier mois clos, le plus ancien d'abord."""
    year, month = (int(x) for x in last_closed_month.split("-"))
    out = []
    for _ in range(n):
        out.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return out[::-1]


def spikes(shares: Mapping[str, float], tolerance: float = SPIKE_TOLERANCE) -> list[str]:
    """Les relevés d'une marche à plus de `tolerance` de SES DEUX marches voisines.

    Des relevés à moins de 0,1 % l'un de l'autre forment une même marche : deux
    relevés hauts de suite (RIO, 22/01 et 04/02/2026) sont UNE pointe.
    Repris de la sonde 3-0, qui l'importe désormais.
    """
    days = sorted(shares)
    runs: list[list[str]] = []
    for d in days:
        if runs and abs(shares[d] / shares[runs[-1][-1]] - 1) < SAME_STEP:
            runs[-1].append(d)
        else:
            runs.append([d])
    out: list[str] = []
    for i in range(1, len(runs) - 1):
        v = shares[runs[i][0]]
        if all(abs(v / shares[runs[j][0]] - 1) > tolerance for j in (i - 1, i + 1)):
            out.extend(runs[i])
    return out


def split_factor_after(splits: Mapping[str, float], day: str) -> float:
    f = 1.0
    for d, ratio in splits.items():
        if d > day:
            f *= ratio
    return f


def shares_at(shares: Mapping[str, float], splits: Mapping[str, float], month: str) -> float | None:
    """Dernier nombre d'actions connu au plus tard le dernier jour du mois, à l'échelle des cours."""
    end = f"{month}-31"
    known = [d for d in shares if d <= end]
    if not known:
        return None
    d = max(known)
    return shares[d] * split_factor_after(splits, d)


def average_market_cap(
    monthly_close: Mapping[str, float],
    shares: Mapping[str, float],
    splits: Mapping[str, float],
    last_closed_month: str,
) -> dict[str, Any]:
    window = month_window(last_closed_month)
    removed = spikes(shares)
    clean = {d: v for d, v in shares.items() if d not in set(removed)}
    closes = {m: v for m, v in monthly_close.items() if _num(v) is not None}
    first = min(closes) if closes else None
    caps: dict[str, float | None] = {}
    for m in window:
        c, s = closes.get(m), shares_at(clean, splits, m)
        caps[m] = c * s if c is not None and s is not None else None
    with_value = sum(v is not None for v in caps.values())
    out: dict[str, Any] = {
        "value": None,
        "reason": None,
        "window_start": window[0],
        "window_end": window[-1],
        "months_with_value": with_value,
        "first_monthly_close": first,
        "spikes_removed": removed,
        "method": "clôture de fin de mois non ajustée des dividendes × dernier nombre d'actions "
        "connu, à l'échelle des divisions ; moyenne simple des 36 mois",
    }
    if first is None or first > window[0]:
        out["reason"] = FEWER_THAN_36_MONTHS
    elif any(m not in closes for m in window):
        out["reason"] = MONTHLY_CLOSE_MISSING
        out["months_missing"] = [m for m in window if m not in closes]
    elif with_value < MONTHS:
        out["reason"] = SHARES_COUNT_UNKNOWN
        out["months_missing"] = [m for m, v in caps.items() if v is None]
    else:
        out["value"] = sum(v for v in caps.values() if v is not None) / MONTHS
    return out


def _ratio(numerator: float | None, denominator: float | None) -> tuple[float | None, str | None]:
    if numerator is None or denominator is None:
        return None, INPUT_NOT_SERVED
    if denominator <= 0:
        return None, NON_POSITIVE_DENOMINATOR
    # Arrondi à 9 décimales avant toute comparaison : 3 333 / 10 000 doit valoir
    # 33,33 et non 33,330000000000005, sinon la borne publiée change de côté.
    return round(numerator / denominator * 100, 9), None


def _msci_reading(pct: float, t: Mapping[str, Any]) -> str:
    if pct <= t["entry_buffer_pct"]:
        return AT_OR_BELOW_ENTRY_BUFFER
    if pct <= t["threshold_pct"]:
        return BETWEEN_ENTRY_BUFFER_AND_THRESHOLD
    if t["exit_buffer_pct"] is None:
        return ABOVE_THRESHOLD
    if pct <= t["exit_buffer_pct"]:
        return BETWEEN_THRESHOLD_AND_EXIT_BUFFER
    return ABOVE_EXIT_BUFFER


def _sp_reading(pct: float, t: Mapping[str, Any]) -> str:
    if pct < t["maximum_pct"]:
        return BELOW_MAXIMUM
    if pct <= t["maximum_pct"] + t["buffer_points"]:
        return WITHIN_TWO_POINT_BUFFER
    return ABOVE_TWO_POINT_BUFFER


def _first_line(statement: Mapping[str, Any], lines: tuple[str, ...]) -> dict[str, Any]:
    for line in lines:
        v = _num(statement.get(line))
        if v is not None:
            return {"line": line, "value": v}
    return {"line": None, "value": None, "lines_tried": list(lines)}


def _served(pct: float | None) -> float | None:
    return None if pct is None else round(pct, 4)


def shariah_ratios(
    *,
    balance: Mapping[str, Any],
    fiscal_period: str | None,
    income: Mapping[str, Any],
    income_period: str | None,
    monthly_close: Mapping[str, float],
    shares: Mapping[str, float],
    splits: Mapping[str, float],
    quote_currency: str | None,
    financial_currency: str | None,
    last_closed_month: str,
) -> dict[str, Any]:
    """Les ratios MSCI (actif total) et S&P (capitalisation 36 mois), côte à côte."""
    debt = _first_line(balance, (LINE_DEBT,))
    cash = _first_line(balance, (LINE_CASH,))
    recv = _first_line(balance, LINE_RECEIVABLES)
    assets = _first_line(balance, (LINE_ASSETS,))
    recv_cash = None if recv["value"] is None or cash["value"] is None else recv["value"] + cash["value"]

    # La première ligne essayée nomme le manque (`Accounts Receivable` avant son repli).
    missing = [inp["lines_tried"][0] for inp in (debt, cash, recv, assets) if inp["value"] is None]

    msci_ratios: dict[str, Any] = {}
    for key, numerator in (
        ("total_debt", debt["value"]),
        ("cash_and_interest_bearing_securities", cash["value"]),
        ("receivables_and_cash", recv_cash),
    ):
        pct, reason = _ratio(numerator, assets["value"])
        t = MSCI_THRESHOLDS[key]
        msci_ratios[key] = {
            "value_pct": _served(pct),
            "reason": reason,
            "reading": None if pct is None else _msci_reading(pct, t),
            **t,
        }

    den = average_market_cap(monthly_close, shares, splits, last_closed_month)
    den["currency"] = quote_currency
    if not quote_currency or not financial_currency:
        sp_block_reason: str | None = CURRENCY_UNKNOWN
    elif quote_currency != financial_currency:
        sp_block_reason = CURRENCY_MISMATCH
    else:
        sp_block_reason = den["reason"]  # `None` quand la moyenne est servie
    sp_ratios: dict[str, Any] = {}
    for key, numerator in (("leverage", debt["value"]), ("cash", cash["value"])):
        t = SP_THRESHOLDS[key]
        if sp_block_reason is not None:
            pct, reason = None, sp_block_reason
        else:
            pct, reason = _ratio(numerator, den["value"])
        sp_ratios[key] = {
            "value_pct": _served(pct),
            "reason": reason,
            "reading": None if pct is None else _sp_reading(pct, t),
            **t,
        }

    interest = _first_line(income, LINE_INTEREST)
    revenue = _first_line(income, (LINE_REVENUE,))
    if interest["value"] is None:
        share, share_reason = None, INTEREST_INCOME_NOT_SERVED
    elif revenue["value"] is None:
        share, share_reason = None, OPERATING_REVENUE_NOT_SERVED
    else:
        share, share_reason = _ratio(interest["value"], revenue["value"] + interest["value"])

    return {
        "shape_version": SHAPE_VERSION,
        "fiscal_period": fiscal_period,
        "financial_currency": financial_currency,
        "inputs": {
            "total_debt": {k: v for k, v in debt.items() if k != "lines_tried"},
            "cash_and_interest_bearing_securities": {k: v for k, v in cash.items() if k != "lines_tried"},
            "receivables": {k: v for k, v in recv.items() if k != "lines_tried"},
            "total_assets": {k: v for k, v in assets.items() if k != "lines_tried"},
            "debt_line_note": DEBT_LINE_NOTE,
        },
        "msci": {
            "source": MSCI_SOURCE,
            "series": "MSCI Islamic Index Series",
            "denominator": "total_assets",
            "ratios": msci_ratios,
            "missing_inputs": missing,
            "missing_data_rule": MSCI_MISSING_DATA_RULE,
        },
        "sp": {
            "source": SP_SOURCE,
            "denominator": den,
            "ratios": sp_ratios,
            "receivables_note": SP_NO_RECEIVABLES_NOTE,
            "young_listing_note": SP_YOUNG_LISTING_NOTE,
        },
        "interest_income_share": {
            "value_pct": _served(share),
            "reason": share_reason,
            "interest_line": interest["line"],
            "revenue_line": revenue["line"],
            "income_period": income_period,
            "definition": "produits d'intérêts / (chiffre d'affaires + produits d'intérêts)",
            "note": "minorant de la part non permise du revenu (MSCI p. 4 note 4, S&P p. 7 note 1), "
            "pas la tolérance de 5 % elle-même",
        },
        "readings": READINGS,
        "not_served": NOT_SERVED,
    }


# --------------------------------------------- lot 3-1b : depuis les lectures Yahoo


def last_closed_month(today: date) -> str:
    """Le mois précédent : celui du jour n'a pas encore sa clôture de fin de mois."""
    year, month = today.year, today.month - 1
    if month == 0:
        year, month = year - 1, 12
    return f"{year:04d}-{month:02d}"


def latest_period(statement: Mapping[str, Any]) -> str | None:
    """Le dernier exercice qui porte au moins une valeur (règle de la sonde 3-0).

    `statement` a la forme de `YFinanceService.get_balance_sheet` : lignes en
    index, `{ligne: {période: valeur}}`. Yahoo sert parfois une colonne vide en
    tête ; elle n'est pas un exercice.
    """
    periods = {
        p
        for values in statement.values()
        if isinstance(values, Mapping)
        for p, v in values.items()
        if _num(v) is not None
    }
    return max(periods) if periods else None


def _column(statement: Mapping[str, Any], period: str | None) -> dict[str, Any]:
    if period is None:
        return {}
    return {line: values.get(period) for line, values in statement.items() if isinstance(values, Mapping)}


def _has_period(statement: Mapping[str, Any], period: str | None) -> bool:
    return period is not None and any(
        isinstance(values, Mapping) and period in values for values in statement.values()
    )


def _day(period: str | None) -> str | None:
    return None if period is None else str(period)[:10]


def _monthly_closes(records: Iterable[Mapping[str, Any]]) -> dict[str, float]:
    """`AAAA-MM` → clôture. La bougie mensuelle est datée du 1er : sa clôture est celle de fin de mois."""
    out: dict[str, float] = {}
    for rec in records:
        v, d = _num(rec.get("Close")), rec.get("Date")
        if v is not None and d:
            out[str(d)[:7]] = v
    return out


def from_sources(
    *,
    balance: Mapping[str, Any],
    income: Mapping[str, Any],
    history: Iterable[Mapping[str, Any]],
    splits: Mapping[str, float],
    shares: Mapping[str, float],
    info: Mapping[str, Any],
    today: date,
) -> dict[str, Any]:
    """Les lectures de `YFinanceService`, remises dans la forme de la sonde 3-0.

    Le compte de résultat est lu au même exercice que le bilan quand il le
    porte, sinon à son propre dernier exercice (règle de la sonde). Les
    divisions sont datées à minuit à la place (`get_splits`) : on n'en garde que
    le jour, comme les relevés d'actions, pour que les deux se comparent.
    """
    period = latest_period(balance)
    income_period = period if _has_period(income, period) else latest_period(income)
    return shariah_ratios(
        balance=_column(balance, period),
        fiscal_period=_day(period),
        income=_column(income, income_period),
        income_period=_day(income_period),
        monthly_close=_monthly_closes(history),
        shares=shares,
        splits={str(d)[:10]: r for d, r in splits.items()},
        quote_currency=info.get("currency") or None,
        financial_currency=info.get("financialCurrency") or None,
        last_closed_month=last_closed_month(today),
    )
