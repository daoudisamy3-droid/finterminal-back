"""DDM (Gordon, deux étapes) et residual income — logique PURE, aucun réseau.

Le fetch et le cache vivent dans `app/services/valuation.py`, comme pour le
DCF. Chaque règle de ce module a été tranchée par la Phase 0 de R36
(`docs/phase0/ddm-residual-income.md` §5, 13 titres lus au MCP le
2026-11-17), et le commentaire qui la porte cite la mesure.

Trois règles, dans cet ordre
----------------------------

1. **Le Gordon inversé passe devant** (C2). Un point de croissance en plus ou
   en moins déplace la valeur de Gordon de **34,6 %** en médiane (21,0 % MPWR
   à 42,3 % KO) : la valeur directe ne se sert donc jamais seule, toujours
   avec sa grille à 1, 2 et 3 %. Le Gordon inversé ne pose aucune croissance :
   il rend celle que le cours suppose.
2. **Le coût des fonds propres est servi AUSSI sur un bilan non classé** (C1).
   `/cost-of-capital` retire tout le bloc chez une banque, MEDAF compris ; or
   le MEDAF (taux sans risque, bêta, prime) ne lit pas le bilan, seul le WACC
   en a besoin. JPM — la banque du panel, le cas que la feuille vise — était
   le seul distributeur US sans r.
3. **Aucun chiffre n'est un prix à atteindre.** Vocabulaire descriptif, même
   doctrine que `/dcf` ; une valeur négative du residual income est servie
   AVEC son signe (ARDX : −2,01 $ pour un cours de 3,07 $), jamais bornée.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.services import dcf
from app.services import quality_scores as qs
from app.services.quality_scores import (
    COMPUTED,
    DOMESTIC_ANNUAL_FORMS,
    MISSING_INPUTS,
    UNDEFINED,
)
from app.services.xbrl_facts import fiscal_year_of

# Forme du payload, dans la clé de cache (`valuation.build_cache_key`).
# v2 (R38-1) : bloc `justified_multiples`.
# v3 (D226) : `book_fiscal_year` d'une clôture du 1er au 7 janvier est l'année d'avant.
SHAPE_VERSION = "v3"

PHASE0_DOC = "docs/phase0/ddm-residual-income.md"

# Fenêtres du dividende de référence, en jours (protocole §2) : D₀ TTM sur
# ]J − 365 ; J], fréquence comptée sur ]J − 730 ; J] puis divisée par deux.
TTM_WINDOW_DAYS = 365
FREQUENCY_WINDOW_DAYS = 730

# Deux bases de D₀, servies TOUTES DEUX (C3) : 6525.T s'écarte de −20,3 % entre
# les deux (19 ¥ puis 32 ¥), RIO de +10,2 % (semestriels inégaux).
D0_TTM = "ttm"
D0_REGULAR = "regular"
D0_BASES: tuple[str, ...] = (D0_TTM, D0_REGULAR)

# Contrôle du rendement : le `dividendYield` de Yahoo est le DERNIER VERSEMENT
# ANNUALISÉ, pas le TTM — mesuré sur 6525.T (1,21 % servi = 64 / 5 294, le TTM
# donne 0,96 %). Il se compare donc au rendement de la base `regular`. Un
# écart de plus de 20 % nomme une devise ou une base en cause ; sous ce seuil,
# les neuf distributeurs de la Phase 0 restaient sous 8 %.
YIELD_CHECK_MAX = 0.20

# Grille de Gordon (C2) : jamais une valeur seule.
GORDON_GRID: tuple[float, ...] = (0.01, 0.02, 0.03)

# Étape 1 du modèle à deux étapes (C4) : la croissance du dividende sur 5 ans
# est le défaut, servie sur 7 distributeurs sur 9 (la croissance durable de
# R10 sur 5, le LTG du titre sur 0). Durée de l'étape 1 : 5 ou 10 ans, les
# deux horizons de `/dcf`.
DPS_GROWTH_YEARS = 5
STAGE_ONE_YEARS_ALLOWED: tuple[int, ...] = (5, 10)
STAGE_ONE_YEARS_DEFAULT = 5

PAYER = "payer"
NO_DIVIDEND_ROWS = "no_dividend_rows"
NO_PAYMENT_IN_WINDOW = "no_payment_in_window"

REASON_NO_DIVIDEND_ROWS = NO_DIVIDEND_ROWS
REASON_NO_PAYMENT = NO_PAYMENT_IN_WINDOW
REASON_DIVIDEND_SOURCE = "dividend_source_unavailable"
REASON_NO_COE = "cost_of_equity_unavailable"
REASON_YIELD_CHECK = "dividend_yield_check_failed"
REASON_GRID_ABOVE_R = "cost_of_equity_at_or_below_grid"
REASON_NO_STAGE_ONE = "stage_one_growth_unavailable"
REASON_G2_OVER_R = "terminal_growth_at_or_above_cost_of_equity"
REASON_NO_BOOK = "stockholders_equity_not_reported"
REASON_NO_SHARES = dcf.REASON_NO_SHARES
REASON_NO_EPS = "no_eps_forecast_after_book_year"
REASON_ESTIMATE_SOURCE = "analyst_estimates_unavailable"
REASON_NON_POSITIVE_BOOK = "non_positive_book_value"
REASON_CURRENCY_MISMATCH = "currency_mismatch"

NOTICE = (
    "Modèles de fonds propres sous hypothèses SERVIES. Le Gordon inversé "
    "n'affirme aucune valeur : il dit quelle croissance perpétuelle du "
    "dividende le cours suppose. Le Gordon direct ne se lit qu'avec sa grille "
    "(à ±1 point de croissance, la valeur bouge d'un tiers en médiane sur le "
    "panel de la Phase 0). Le residual income à croissance nulle suppose le "
    "résultat résiduel du prochain exercice constant. Les multiples justifiés "
    "se lisent après leur croissance implicite et toujours avec leur grille ; "
    "aucune croissance n'est posée par défaut. Aucune conclusion "
    "d'investissement n'en est tirée ici."
)


def _f(value: Any) -> float | None:
    return dcf._f(value)


def _round(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


# ---------------------------------------------------------------------------
# Les versements
# ---------------------------------------------------------------------------


def parse_dividend_rows(source: str, raw: Any) -> list[tuple[date, float]]:
    """Versements `(date de détachement, montant)`, triés, quelle que soit la source.

    FMP sert une liste de lignes (`date`, `adjDividend` ajusté des splits,
    `dividend` en repli) ; yfinance un dictionnaire date → montant. Une ligne
    illisible est sautée, jamais remplacée par zéro.
    """
    out: list[tuple[date, float]] = []
    if source == "fmp":
        items = raw if isinstance(raw, list) else []
        pairs = [
            (row.get("date"), row.get("adjDividend", row.get("dividend")))
            for row in items
            if isinstance(row, dict)
        ]
    else:
        pairs = list((raw or {}).items()) if isinstance(raw, dict) else []
    for when, amount in pairs:
        value = _f(amount)
        try:
            day = date.fromisoformat(str(when)[:10])
        except ValueError:
            continue
        if value is None:
            continue
        out.append((day, value))
    return sorted(out)


def dividends_block(
    rows: list[tuple[date, float]], today: date, *, source: str | None
) -> dict[str, Any]:
    """D₀ sur ses deux bases, fréquence, croissance sur 5 ans (protocole §2).

    **Une histoire vide n'est PAS un dividende nul** : `no_dividend_rows`
    (TMDX, TTAN, ARDX), distinct de `no_payment_in_window` (KEX : deux
    versements en 1988-1989, aucun dans l'année). Un versement ANNONCÉ et non
    encore détaché est exclu et compté : FMP servait le 0,53 $ de KO au
    2026-12-01 dès le 17 novembre.
    """
    future = [d for d, _ in rows if d > today]
    past = [(d, a) for d, a in rows if d <= today]
    out: dict[str, Any] = {
        "source": source,
        "rows_served": len(rows),
        "future_rows_excluded": len(future),
        "window_days": TTM_WINDOW_DAYS,
    }
    if not rows:
        return {**out, "status": NO_DIVIDEND_ROWS, "d0_ttm": None, "d0_regular": None,
                "n_ttm": None, "frequency": None, "last_amount": None,
                "last_ex_date": None, "ttm_over_regular_minus_1": None,
                "dps_growth_5y": None, "dps_growth_5y_years": None}
    start_ttm = today - timedelta(days=TTM_WINDOW_DAYS)
    start_freq = today - timedelta(days=FREQUENCY_WINDOW_DAYS)
    ttm = [a for d, a in past if d > start_ttm]
    frequency = round(len([1 for d, _ in past if d > start_freq]) / 2)
    d0_ttm = sum(ttm) if ttm else 0.0
    last_day, last = (past[-1] if past else (None, None))
    d0_regular = last * frequency if (last is not None and frequency) else None
    by_year: dict[int, float] = {}
    for d, a in past:
        by_year[d.year] = by_year.get(d.year, 0.0) + a
    # Dernière année CIVILE close contre cinq ans plus tôt : 2025 contre 2020
    # au 2026-11-17. L'année en cours est incomplète et n'entre jamais.
    end_year = today.year - 1
    first_year = end_year - DPS_GROWTH_YEARS
    growth = dcf.cagr(by_year.get(first_year), by_year.get(end_year), DPS_GROWTH_YEARS)
    return {
        **out,
        "status": PAYER if d0_ttm > 0 else NO_PAYMENT_IN_WINDOW,
        "d0_ttm": _round(d0_ttm),
        "n_ttm": len(ttm),
        "frequency": frequency,
        "last_amount": last,
        "last_ex_date": last_day.isoformat() if last_day else None,
        "d0_regular": _round(d0_regular),
        "d0_regular_rule": "dernier montant détaché × fréquence (versements sur 2 ans / 2)",
        "ttm_over_regular_minus_1": (
            _round(d0_ttm / d0_regular - 1.0) if d0_regular and d0_ttm else None
        ),
        "dps_growth_5y": _round(growth),
        "dps_growth_5y_years": [first_year, end_year],
        "dps_growth_5y_note": (
            "sommes par année civile ; elles comprennent les dividendes "
            "extraordinaires que la source ne sépare pas (EOG : 22,8 % sur "
            "2020-2025 avec ses versements exceptionnels de 2021-2022)"
        ),
    }


def yield_check(
    dividends: dict[str, Any], price: float | None, served_yield_percent: float | None
) -> dict[str, Any]:
    """Rendement calculé contre rendement servi par Yahoo, base contre base."""
    d0_regular = dividends.get("d0_regular")
    d0_ttm = dividends.get("d0_ttm")
    computed_regular = d0_regular / price if (d0_regular and price) else None
    computed_ttm = d0_ttm / price if (d0_ttm is not None and price) else None
    served = None if served_yield_percent is None else served_yield_percent / 100.0
    gap = (computed_regular / served - 1.0) if (computed_regular and served) else None
    check = (
        "no_served_yield" if gap is None
        else "passes" if abs(gap) <= YIELD_CHECK_MAX
        else "failed"
    )
    return {
        "computed_regular": _round(computed_regular),
        "computed_ttm": _round(computed_ttm),
        "served": _round(served),
        "served_field": "dividendYield (yfinance, dernier versement annualisé)",
        "relative_gap": _round(gap, 4),
        "max_relative_gap": YIELD_CHECK_MAX,
        "check": check,
        "rule": (
            "le rendement servi par Yahoo est le dernier versement annualisé : il "
            "se compare à la base `regular`. Un écart au-delà du seuil nomme une "
            "devise ou une base en cause ; il n'est jamais corrigé"
        ),
    }


# ---------------------------------------------------------------------------
# Le coût des fonds propres — sur tout bilan
# ---------------------------------------------------------------------------


def cost_of_equity_block(
    currency: str | None,
    rates: dict[str, Any] | None,
    beta_block: dict[str, Any] | None,
    equity_risk_premium: float | None,
    *,
    classified: bool,
) -> dict[str, Any]:
    """MEDAF `ke = rf + β × prime`, servi AUSSI sur un bilan non classé.

    Mêmes trois termes que `/cost-of-capital` (`dcf.risk_free_block`,
    `dcf.premium_block`, le bêta de `valuation.load_beta`) : deux r du même
    titre qui divergeraient sans qu'aucun test ne casse est ce que le module
    unique interdit. La prime héritée a 77 jours au 2026-11-17 (`stale`) :
    chaque r en hérite, et le Gordon inversé aussi.
    """
    rf = dcf.risk_free_block(currency, rates)
    erp = dcf.premium_block(equity_risk_premium)
    beta = dict(beta_block or dcf.term(None, reason=dcf.REASON_NO_BETA))
    ke = dcf.cost_of_equity(rf["value"], beta.get("value"), erp["value"])
    return {
        **ke,
        "risk_free_rate": rf,
        "equity_risk_premium": erp,
        "beta": beta,
        "balance_sheet": "classified" if classified else "unclassified",
        "balance_sheet_note": (
            None if classified else
            "Bilan non classé : `/cost-of-capital` ne sert ni WACC ni MEDAF. Le "
            "MEDAF ne lit pas le bilan (taux sans risque, bêta, prime), il est "
            "donc servi ici ; seul le WACC exige un bilan classé."
        ),
    }


# ---------------------------------------------------------------------------
# Gordon et deux étapes
# ---------------------------------------------------------------------------


def implied_growth(price: float, d0: float, r: float) -> float:
    """Gordon inversé : à V₀ = P, `g* = (r·P − D₀) / (P + D₀)`."""
    return (r * price - d0) / (price + d0)


def gordon_value(d0: float, r: float, g: float) -> float | None:
    """`V₀ = D₀ (1 + g) / (r − g)`, `None` si g ≥ r (formule non définie)."""
    if g >= r:
        return None
    return d0 * (1.0 + g) / (r - g)


def gordon_grid(d0: float, r: float, price: float) -> dict[str, Any]:
    """La grille à 1, 2 et 3 %, rapportée au cours, et sa sensibilité S.

    `S = (V(3 %) − V(1 %)) / V(2 %)` : ce qu'un point de croissance de part et
    d'autre de 2 % fait à la valeur. Non calculée si r ≤ 3 %.
    """
    if r <= GORDON_GRID[-1]:
        return dcf.term(None, status=UNDEFINED, reason=REASON_GRID_ABOVE_R,
                        growth_rates=list(GORDON_GRID), values=None,
                        value_over_price=None, swing=None)
    values = {f"{g:.2f}": gordon_value(d0, r, g) for g in GORDON_GRID}
    swing = (values["0.03"] - values["0.01"]) / values["0.02"]
    return dcf.term(
        _round(values["0.02"], 4),
        growth_rates=list(GORDON_GRID),
        values={k: _round(v, 4) for k, v in values.items()},
        value_over_price={k: _round(v / price, 4) for k, v in values.items()},
        swing=_round(swing, 4),
        swing_rule="(V(3 %) − V(1 %)) / V(2 %)",
        note=(
            "valeur de Gordon à trois croissances ; `value` est la colonne 2 %, "
            "jamais à lire sans les deux autres"
        ),
    )


def two_stage(
    d0: float, r: float, g1: float, years: int, g2: float
) -> dict[str, Any]:
    """`V₀ = Σ D₀(1+g₁)ᵗ/(1+r)ᵗ + [D₀(1+g₁)ⁿ(1+g₂)/(r−g₂)]/(1+r)ⁿ`.

    g₁ peut dépasser r sur n années finies (EOG 22,8 %, MPWR 25,6 % sur la
    Phase 0) ; g₂, jamais.
    """
    if g2 >= r:
        return dcf.term(None, status=UNDEFINED, reason=REASON_G2_OVER_R)
    explicit = sum(
        d0 * (1.0 + g1) ** t / (1.0 + r) ** t for t in range(1, years + 1)
    )
    d_n = d0 * (1.0 + g1) ** years
    terminal = d_n * (1.0 + g2) / (r - g2) / (1.0 + r) ** years
    value = explicit + terminal
    return dcf.term(
        _round(value, 4),
        present_value_stage_one=_round(explicit, 4),
        present_value_terminal=_round(terminal, 4),
        terminal_share=_round(terminal / value, 4) if value else None,
        dividend_at_end_of_stage_one=_round(d_n, 4),
    )


def ddm_block(
    dividends: dict[str, Any],
    yield_block: dict[str, Any] | None,
    price: float | None,
    r: float | None,
    *,
    currency_reason: str | None,
    d0_basis: str,
    stage_one_growth: float | None,
    stage_one_years: int,
    terminal_growth: dict[str, Any],
) -> dict[str, Any]:
    """Gordon inversé d'abord, puis la grille, puis le modèle à deux étapes."""
    status = dividends.get("status")
    base = {"d0_basis": d0_basis, "d0": None}
    if status != PAYER:
        reason = {NO_DIVIDEND_ROWS: REASON_NO_DIVIDEND_ROWS,
                  NO_PAYMENT_IN_WINDOW: REASON_NO_PAYMENT}.get(status, REASON_DIVIDEND_SOURCE)
        return {"status": MISSING_INPUTS if reason == REASON_DIVIDEND_SOURCE else UNDEFINED,
                "reason": reason, **base}
    d0 = dividends["d0_ttm"] if d0_basis == D0_TTM else dividends.get("d0_regular")
    base["d0"] = d0
    missing = [n for n, v in (("price", price), ("cost_of_equity", r), ("d0", d0)) if v is None]
    if missing:
        return {"status": MISSING_INPUTS, "reason": None, "missing_inputs": missing, **base}
    if currency_reason is not None:
        return {"status": UNDEFINED, "reason": currency_reason, **base}
    if yield_block is not None and yield_block["check"] == "failed":
        return {"status": UNDEFINED, "reason": REASON_YIELD_CHECK, **base}

    g_star = implied_growth(price, d0, r)
    history = dividends.get("dps_growth_5y")
    reverse = {
        "value": _round(g_star),
        "status": COMPUTED,
        "formula": "g* = (r·P − D₀) / (P + D₀)",
        "minus_cost_of_equity_pp": _round((g_star - r) * 100.0, 3),
        "dps_growth_5y": history,
        "minus_dps_growth_5y_pp": (
            None if history is None else _round((g_star - history) * 100.0, 3)
        ),
    }
    requested_g1 = stage_one_growth
    g1 = history if requested_g1 is None else requested_g1
    g2 = terminal_growth["value"]
    if g1 is None:
        stage = dcf.term(None, reason=REASON_NO_STAGE_ONE)
    else:
        stage = two_stage(d0, r, g1, stage_one_years, g2)
    stage.update(
        value_over_price=(
            None if stage.get("value") is None else _round(stage["value"] / price, 4)
        ),
        stage_one_growth=g1,
        stage_one_growth_source=(
            "caller" if requested_g1 is not None
            else ("dps_growth_5y" if g1 is not None else None)
        ),
        stage_one_years=stage_one_years,
        terminal_growth=terminal_growth,
    )
    return {
        "status": COMPUTED,
        "reason": None,
        **base,
        # L'ordre des clés est l'ordre de lecture (C2) : l'inversé d'abord.
        "reverse_gordon": reverse,
        "gordon_grid": gordon_grid(d0, r, price),
        "two_stage": stage,
    }


# ---------------------------------------------------------------------------
# Residual income
# ---------------------------------------------------------------------------


def residual_income_block(
    fundamentals: dict[str, Any],
    estimates: dict[str, Any],
    r: float | None,
    price: float | None,
    quote_currency: str | None,
    splits: list[tuple[date, Decimal]] | None,
) -> dict[str, Any]:
    """`V = B₀ + (BPA₁ − r·B₀) / r`, à croissance nulle du résultat résiduel.

    B₀ : fonds propres du dernier exercice publié / actions de fin
    d'exercice (moyenne diluée en repli), RAMENÉES dans la base d'aujourd'hui
    par les splits postérieurs au dépôt — le BPA prévu l'est déjà. BPA₁ : la
    première prévision d'un exercice postérieur, DATÉE (au 17 novembre, la
    ligne 2026 d'EOG porte déjà trois trimestres publiés).
    """
    series = qs._Series(fundamentals or {})
    accounts_ccy = (fundamentals or {}).get("currency")
    years = sorted(series.values.get("stockholders_equity", {}))
    out: dict[str, Any] = {
        "formula": "B0 + (EPS1 - r * B0) / r",
        "growth_of_residual_income": 0.0,
        "missing_inputs": [],
    }
    if not years:
        return dcf.term(None, reason=REASON_NO_BOOK, **out)
    t = years[-1]
    equity_point = series.point("stockholders_equity", t) or {}
    equity = _f(series.value("stockholders_equity", t))
    form = str(equity_point.get("form") or "")
    shares = basis = filed = None
    factor = 1.0
    for concept in ("shares_outstanding_end", "shares_outstanding_diluted"):
        point = series.point(concept, t)
        value = _f((point or {}).get("value"))
        if value is not None and value > 0:
            shares, basis = value, concept
            filed = str(point.get("filed") or "") or None
            if filed:
                factor = float(qs._split_factor(splits or [], filed, None))
            break
    b0 = None if (equity is None or shares is None) else equity / (shares * factor)

    rows = sorted(
        (row for row in (estimates.get("rows") or []) if row.get("date")),
        key=lambda row: str(row["date"]),
    )
    eps_row = next(
        (row for row in rows
         if (fiscal_year_of(row["date"]) or t) > t
         and _f(row.get("eps_avg")) is not None),
        None,
    )
    eps1 = None if eps_row is None else _f(eps_row.get("eps_avg"))
    eps_ccy = None if eps_row is None else eps_row.get("currency")
    out.update(
        book_fiscal_year=t,
        stockholders_equity=equity,
        equity_tag=equity_point.get("tag_used"),
        form=form or None,
        shares=shares,
        shares_basis=basis,
        split_factor_since_filing=factor,
        book_value_per_share=_round(b0, 4),
        eps_next=eps1,
        eps_next_period_end=None if eps_row is None else str(eps_row["date"])[:10],
        eps_source=estimates.get("source"),
        eps_analysts=None if eps_row is None else eps_row.get("analysts"),
        currencies={"accounts": accounts_ccy, "estimate": eps_ccy, "quote": quote_currency},
        currency_unverified=eps_row is not None and eps_ccy is None,
    )
    missing = [n for n, v in (("book_value_per_share", b0), ("eps_next", eps1),
                              ("cost_of_equity", r), ("price", price)) if v is None]
    if missing:
        reason = (
            REASON_ESTIMATE_SOURCE if eps1 is None and estimates.get("status") == "unavailable"
            else REASON_NO_EPS if eps1 is None
            else REASON_NO_SHARES if shares is None
            else None
        )
        out["missing_inputs"] = missing
        return dcf.term(None, reason=reason, **out)
    if form and form not in DOMESTIC_ANNUAL_FORMS:
        return dcf.term(None, status=UNDEFINED, reason=dcf.REASON_ADR, **out)
    currencies = {accounts_ccy, quote_currency} | ({eps_ccy} if eps_ccy else set())
    if None in currencies or len(currencies) != 1:
        return dcf.term(None, status=UNDEFINED, reason=REASON_CURRENCY_MISMATCH, **out)
    if b0 <= 0:
        return dcf.term(None, status=UNDEFINED, reason=REASON_NON_POSITIVE_BOOK, **out)
    value = b0 + (eps1 - r * b0) / r
    return dcf.term(
        _round(value, 4),
        **out,
        value_over_price=_round(value / price, 4),
        negative_value=value < 0,
        book_weight=_round(b0 / value, 4) if value else None,
        roe_next=_round(eps1 / b0, 4),
        roe_next_minus_cost_of_equity_pp=_round((eps1 / b0 - r) * 100.0, 3),
        note=(
            "valeur servie avec son signe : un résultat résiduel négatif (BPA prévu "
            "sous r × B0) donne une valeur sous les fonds propres, et sous zéro "
            "si le BPA prévu est une perte"
        ),
    )


# ---------------------------------------------------------------------------
# Multiples justifiés (R38-1)
# ---------------------------------------------------------------------------

JUSTIFIED_DOC = "docs/phase0/multiples-justifies.md"
# P/B à g = 0 : c'est V_RI / B₀ du residual income servi (C4, écart 4,3e-6).
PB_GRID: tuple[float, ...] = (0.0,) + GORDON_GRID
REASON_EPS_NOT_POSITIVE = "eps_next_not_positive"
REASON_PRICE_AT_BOOK = "price_equals_book"


def _grid(fn: Any, rates: tuple[float, ...], r: float) -> tuple[dict[str, Any], Any]:
    """Une grille de multiples, `null` à g ≥ r, et sa sensibilité S."""
    values = {f"{g:.2f}": (None if g >= r else fn(g)) for g in rates}
    lo, mid, hi = values["0.01"], values["0.02"], values["0.03"]
    swing = None if None in (lo, mid, hi) or mid == 0 else (hi - lo) / mid
    return {k: _round(v, 4) for k, v in values.items()}, _round(swing, 4)


def justified_multiples_block(
    price: float | None,
    r: float | None,
    b0: float | None,
    eps1: float | None,
    d0: float | None,
    *,
    book_reason: str | None,
    book_status: str | None,
    dividend_reason: str | None,
    dividend_status: str | None,
    g_star: float | None,
) -> dict[str, Any]:
    """P/B justifié et P/E justifié en avant, sur les termes déjà servis.

    Règles de `docs/phase0/multiples-justifies.md` §5 (13 titres, 2026-11-17) :
    les croissances implicites d'abord (C2 : S_PE médiane 34,6 %), aucune
    croissance par défaut (C3 : la croissance durable dépassait r sur les six
    distributeurs sur six, de 13,8 % à 33,8 %), multiples observés sur la base
    MÊME du justifié (P / B₀, P / BPA₁ — le P/E courant valait le double du
    P/E en avant sur EOG et XOM).
    """
    out: dict[str, Any] = {
        "status": COMPUTED, "reason": None,
        "growth_by_default": None,
        "implied_growth": None, "price_to_book": None, "forward_pe": None,
        "sustainable_growth": None,
        "measurement_doc": JUSTIFIED_DOC,
    }
    # Le P/B justifié tient sur le residual income : même garde (20-F, devise,
    # B₀ ≤ 0, prévision absente), et la raison est la sienne.
    if book_reason is not None or book_status != COMPUTED or None in (price, r, b0, eps1):
        return {**out, "status": book_status if book_status != COMPUTED else MISSING_INPUTS,
                "reason": book_reason}
    roe = eps1 / b0
    pb_obs = price / b0
    pb_grid, pb_swing = _grid(lambda g: (roe - g) / (r - g), PB_GRID, r)
    g_pb = None if pb_obs == 1.0 else (r * pb_obs - roe) / (pb_obs - 1.0)

    pe_status, pe_reason = COMPUTED, None
    if dividend_reason is not None or dividend_status != COMPUTED or d0 is None:
        pe_status, pe_reason = dividend_status or MISSING_INPUTS, dividend_reason
    elif eps1 <= 0:
        pe_status, pe_reason = UNDEFINED, REASON_EPS_NOT_POSITIVE
    pe = sg = None
    if pe_status == COMPUTED:
        payout = d0 / eps1
        pe_grid, pe_swing = _grid(lambda g: d0 * (1.0 + g) / eps1 / (r - g), GORDON_GRID, r)
        pe = {"observed": _round(price / eps1, 4), "payout_forward": _round(payout, 4),
              "grid": pe_grid, "swing": pe_swing}
        g_s = roe * (1.0 - payout)
        sg = {"value": _round(g_s), "status": COMPUTED, "reason": None,
              "above_cost_of_equity": g_s >= r}
    return {
        **out,
        # L'ordre des clés est l'ordre de lecture (C2) : les croissances
        # implicites, puis les grilles.
        "implied_growth": {
            "price_to_book": {
                "value": _round(g_pb),
                "status": COMPUTED if g_pb is not None else UNDEFINED,
                "reason": None if g_pb is not None else REASON_PRICE_AT_BOOK,
                "formula": "(r·PB − ROE1) / (PB − 1)",
            },
            "forward_pe": {"value": g_star if pe_status == COMPUTED else None,
                           "same_as": "ddm.reverse_gordon"},
        },
        "price_to_book": {
            "observed": _round(pb_obs, 4), "observed_basis": "price / B0",
            "roe_next": _round(roe), "formula": "(ROE1 − g) / (r − g)",
            "grid": pb_grid, "swing": pb_swing,
        },
        "forward_pe": {
            "status": pe_status, "reason": pe_reason,
            "observed": None, "observed_basis": "price / EPS1",
            "payout_forward": None, "payout_basis": "D0 / EPS1",
            "formula": "D0(1+g) / EPS1 / (r − g)", "grid": None, "swing": None,
            **(pe or {}),
        },
        "sustainable_growth": {
            **(sg or {"value": None, "status": pe_status, "reason": pe_reason,
                      "above_cost_of_equity": None}),
            "formula": "ROE1 × (1 − D0 / EPS1)",
            "role": "constat, jamais la croissance d'un multiple (C3)",
        },
    }


# ---------------------------------------------------------------------------
# Le payload
# ---------------------------------------------------------------------------


def build_equity_valuation(
    symbol: str,
    fundamentals: dict[str, Any],
    market: dict[str, Any],
    rates: dict[str, Any],
    beta_block: dict[str, Any],
    dividends_raw: dict[str, Any],
    estimates: dict[str, Any],
    served_yield_percent: float | None,
    *,
    today: date,
    d0_basis: str = D0_TTM,
    stage_one_growth: float | None = None,
    stage_one_years: int = STAGE_ONE_YEARS_DEFAULT,
    terminal_growth: float | None = None,
    equity_risk_premium: float | None = None,
) -> dict[str, Any]:
    """Payload `/equity-valuation`.

    `dividends_raw` : `{"status": "loaded"|"empty"|"unavailable", "source",
    "rows": [(date, montant)]}`. `estimates` : `{"status", "source", "rows":
    [{"date", "eps_avg", "currency", "analysts"}]}`.
    """
    fundamentals = fundamentals or {}
    series = qs._Series(fundamentals)
    currency = fundamentals.get("currency")
    classified = series.has_any("assets_current") or series.has_any("liabilities_current")
    loaded = (market or {}).get("status") == "loaded"
    price = market.get("price") if loaded else None
    quote_ccy = market.get("quote_currency") if loaded else None

    ke = cost_of_equity_block(currency, rates, beta_block, equity_risk_premium,
                              classified=classified)
    r = ke["value"]

    if dividends_raw.get("status") == "unavailable":
        dividends = {"status": "source_unavailable", "source": None,
                     "d0_ttm": None, "d0_regular": None, "dps_growth_5y": None}
    else:
        dividends = dividends_block(dividends_raw.get("rows") or [], today,
                                    source=dividends_raw.get("source"))
    ylds = (
        yield_check(dividends, price, served_yield_percent)
        if dividends.get("status") == PAYER else None
    )
    # r suit la devise des COMPTES, le dividende celle de la COTATION : la
    # même garde que la marge de sécurité de `/dcf`.
    currency_reason = dcf.currency_refusal(quote_ccy, currency) if loaded else None
    g2 = dcf.terminal_growth_block(terminal_growth, ke["risk_free_rate"]["value"])
    ddm = ddm_block(
        dividends, ylds, price, r,
        currency_reason=currency_reason,
        d0_basis=d0_basis,
        stage_one_growth=stage_one_growth,
        stage_one_years=stage_one_years,
        terminal_growth=g2,
    )
    ri = residual_income_block(
        fundamentals, estimates, r, price, quote_ccy,
        qs._parse_splits(market.get("splits")) if loaded else [],
    )
    # B₀ NON arrondi, recomposé des termes servis : `book_value_per_share`
    # est arrondi à 1e-4, ce qui pèserait jusqu'à 7e-5 en relatif sur ARDX
    # (0,68 $), au-delà de l'écart de 4,3e-6 que C4 a mesuré.
    b0 = (
        ri["stockholders_equity"] / (ri["shares"] * ri["split_factor_since_filing"])
        if ri.get("status") == COMPUTED else None
    )
    justified = justified_multiples_block(
        price, r, b0, ri.get("eps_next"), ddm.get("d0"),
        book_reason=ri.get("reason"), book_status=ri.get("status"),
        dividend_reason=ddm.get("reason"), dividend_status=ddm.get("status"),
        g_star=(ddm.get("reverse_gordon") or {}).get("value"),
    )
    limits = [
        "La prime de risque est une hypothèse datée ; `cost_of_equity."
        "equity_risk_premium.stale` dit si elle a dépassé 45 jours, et chaque "
        "chiffre de cette réponse en hérite.",
        "Le dividende de référence comprend les versements extraordinaires que "
        "la source ne sépare pas.",
    ]
    if ri.get("currency_unverified"):
        limits.append(
            "La prévision de BPA ne porte pas de devise (FMP) : admise parce que "
            "comptes et cours sont dans la même devise, non vérifiée."
        )
    if not classified:
        limits.append(
            "Bilan non classé : les fonds propres servis peuvent comprendre les "
            "actions de préférence, qu'aucun concept servi ne permet de "
            "retrancher (JPM) ; B0 par action ordinaire est alors surestimé."
        )
    return {
        "symbol": symbol.upper(),
        "entity_name": fundamentals.get("entity_name"),
        "cik": fundamentals.get("cik"),
        "currency": currency,
        "quote_currency": quote_ccy,
        "price": price,
        "price_date": market.get("price_date") if loaded else None,
        "price_unavailable_reason": None if loaded else (market or {}).get("reason"),
        "balance_sheet": "classified" if classified else "unclassified",
        "shape_version": SHAPE_VERSION,
        "notice": NOTICE,
        "measurement_doc": PHASE0_DOC,
        "params": {
            "d0_basis": d0_basis,
            "stage_one_growth": stage_one_growth,
            "stage_one_years": stage_one_years,
            "terminal_growth": terminal_growth,
            "equity_risk_premium": equity_risk_premium,
        },
        "cost_of_equity": ke,
        "dividends": {**dividends, "yield_check": ylds},
        "ddm": ddm,
        "residual_income": ri,
        "justified_multiples": justified,
        "limits": limits,
    }


__all__ = [
    "D0_BASES",
    "SHAPE_VERSION",
    "STAGE_ONE_YEARS_ALLOWED",
    "build_equity_valuation",
    "dividends_block",
    "gordon_grid",
    "implied_growth",
    "justified_multiples_block",
    "parse_dividend_rows",
    "residual_income_block",
    "two_stage",
]
