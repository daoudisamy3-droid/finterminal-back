"""Les clôtures qui valorisent le portefeuille, recoupées par TwelveData — 20-2.

Le portefeuille se valorise avec les clôtures de yfinance seul
(`PortfolioService._load_close_series`, la série de `/portfolio/history`).
Ce module les confronte à un second fournisseur, ligne ouverte par ligne
ouverte. **Il signale, il ne corrige jamais** : laquelle des deux clôtures
est la bonne ne se déduit pas de leur écart.

La décision est celle que la mesure 20-0 a tranchée, écrite AVANT la lecture
(`docs/phase0/controle-clotures.md` §2 et §4) :

- seuil de signalement = le plus grand de 0,1 % et du p99 mesuré (5,7e-8),
  soit **10 points de base** ;
- une ligne que TwelveData refuse (AIXA.DE au plan gratuit) est servie
  `checked: false` avec `second_source_not_covered`, jamais recoupée par une
  troisième source.

Le calcul de chaque séance est celui du fonds (`close_verification`, S10-1) :
une seule implémentation, deux appelants.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any, Awaitable, Callable, Mapping, Sequence

from app.services.close_verification import (
    REASON_NO_REFERENCE,
    REASON_NOT_COVERED,
    REASON_SECOND_SILENT,
    REASON_UNCONFIGURED,
    check_series,
    parse_twelvedata_closes,
    second_source_params,
    summarise,
)
from app.services.ticker_mapping import resolve_quote_ticker

SHAPE_VERSION = "v1"
SECOND_SOURCE = "twelvedata"
REFERENCE_SOURCE = "yfinance"

#: §2 : le plus grand de 0,1 % et du p99 mesuré (5,7e-8 au pire, NAVN).
TOLERANCE_BPS = 10.0
#: Les 60 dernières séances de la série servie, comme la mesure 20-0.
WINDOW = 60
#: Marge pour les jours fériés propres à une source ; un crédit par appel
#: quelle que soit la profondeur.
OUTPUTSIZE = 90
#: Assez pour couvrir 60 séances avec les fériés.
REFERENCE_PERIOD = "6mo"

NOTE = (
    "Contrôle, pas correction : les clôtures qui valorisent le portefeuille "
    "(yfinance, ajustées des splits et pas des dividendes) confrontées à "
    "TwelveData sur les 60 dernières séances. Une séance est signalée au-delà "
    "de 10 points de base (0,1 %), seuil fixé avant la mesure ; l'écart est "
    "servi brut quel que soit le verdict. Une ligne refusée par TwelveData "
    "n'est pas vérifiée et le dit (second_source_not_covered)."
)

#: Ce que l'appelant fournit : la série de référence d'un ticker, et une
#: tentative auprès du second fournisseur (payload, statut HTTP du refus).
LoadReference = Callable[[str, str], Awaitable[Mapping[date, float] | None]]
TryTimeSeries = Callable[[dict[str, str], int], Awaitable[tuple[dict | None, int | None]]]


def refusal_reason(payload: dict | None, http_status: int | None) -> str | None:
    """Pourquoi le second avis manque, ou `None` s'il est là.

    404 = le fournisseur ne connaît pas ou ne sert pas le symbole (mesuré) ;
    toute autre absence est une source muette, qui peut revenir demain.
    """
    if payload is not None and parse_twelvedata_closes(payload):
        return None
    if http_status == 404:
        return REASON_NOT_COVERED
    return REASON_SECOND_SILENT


def line_report(
    ticker: str,
    reference: Mapping[date, float] | None,
    second: Mapping[date, float] | None,
    *,
    until: date,
    params: Mapping[str, str] | None,
    refusal: str | None,
) -> dict[str, Any]:
    """Une ligne ouverte : ses séances comparées, ou la raison de ne pas l'être."""
    quote = resolve_quote_ticker(ticker)
    days = sorted(d for d in (reference or {}) if d <= until)[-WINDOW:]
    base: dict[str, Any] = {
        "ticker": ticker,
        "quote_symbol": quote,
        "second_source_params": dict(params) if params else None,
        "window": [days[0].isoformat(), days[-1].isoformat()] if days else None,
    }
    reason = refusal if refusal is not None else (None if days else REASON_NO_REFERENCE)
    if reason is not None:
        return {
            **base,
            "checked": False,
            "unavailable_reason": reason,
            "sessions": 0,
            "compared": 0,
            "agreements": 0,
            "disagreements": [],
            # `null` et non `0` : rien n'a été comparé.
            "max_abs_bps": None,
            "only_reference": [],
            "only_second": [],
        }
    lo = days[0]
    ref = {d: reference[d] for d in days}
    sec = {d: v for d, v in (second or {}).items() if lo <= d <= until}
    checks = check_series(quote, ref, sec, tolerance_bps=TOLERANCE_BPS)
    summary = summarise(checks, tolerance_bps=TOLERANCE_BPS)
    return {
        **base,
        "checked": True,
        "unavailable_reason": None,
        "sessions": summary["sessions"],
        "compared": summary["compared"],
        "agreements": summary["agreements"],
        "disagreements": summary["disagreements"],
        "max_abs_bps": summary["max_abs_bps"],
        # Les séances d'un seul côté, nommées (critère C3 de 20-0).
        "only_reference": [c.session_date.isoformat() for c in checks if c.second_close is None],
        "only_second": [c.session_date.isoformat() for c in checks if c.reference_close is None],
        "frozen_reference_sessions": summary["frozen_reference_sessions"],
    }


def build_payload(lines: Sequence[dict[str, Any]], until: date) -> dict[str, Any]:
    """Le compte-rendu. Aucun verdict d'ensemble : chaque ligne dit le sien."""
    return {
        "shape_version": SHAPE_VERSION,
        "as_of": until.isoformat(),
        "reference_source": REFERENCE_SOURCE,
        "second_source": SECOND_SOURCE,
        "price_series": "close_split_adjusted_only",
        "window_sessions": WINDOW,
        "tolerance_bps": TOLERANCE_BPS,
        "tolerance_rule": "max(0,1 %, p99 mesuré) — docs/phase0/controle-clotures.md §2",
        "lines": list(lines),
        "lines_checked": sum(1 for line in lines if line["checked"]),
        "lines_not_checked": [
            {"ticker": line["ticker"], "unavailable_reason": line["unavailable_reason"]}
            for line in lines
            if not line["checked"]
        ],
        "disagreements": sum(len(line["disagreements"]) for line in lines),
        "unavailable_reason": None if lines else "no_open_position",
        "note": NOTE,
    }


def cache_key(tickers: Sequence[str], until: date) -> str:
    """La date et les lignes ouvertes : une ligne de plus change la réponse."""
    empreinte = hashlib.sha256(
        json.dumps([until.isoformat(), sorted(tickers)]).encode("utf-8")
    ).hexdigest()
    return f"portfolio:close_check:{SHAPE_VERSION}:{empreinte}"


def cacheable(payload: Mapping[str, Any]) -> bool:
    """Jamais une réponse où une source s'est tue : demain elle peut parler."""
    return not any(
        line["unavailable_reason"] in (REASON_SECOND_SILENT, REASON_NO_REFERENCE)
        for line in payload["lines"]
    )


async def collect(
    tickers: Sequence[str],
    *,
    load_reference: LoadReference,
    try_time_series: TryTimeSeries | None,
    until: date,
) -> dict[str, Any]:
    """Lit les deux sources ligne par ligne, puis compose le compte-rendu.

    En série et non en salve : le second fournisseur est borné à quelques
    appels par minute (`TD_LIMITER`), une salve n'irait pas plus vite.
    """
    lines: list[dict[str, Any]] = []
    for ticker in sorted(set(tickers)):
        quote = resolve_quote_ticker(ticker)
        reference = await load_reference(ticker, REFERENCE_PERIOD)
        params = second_source_params(quote)
        if try_time_series is None:
            lines.append(
                line_report(
                    ticker, reference, None, until=until, params=params,
                    refusal=REASON_UNCONFIGURED,
                )
            )
            continue
        payload, http_status = await try_time_series(params, OUTPUTSIZE)
        refusal = refusal_reason(payload, http_status)
        second = (
            {date.fromisoformat(d): v for d, v in parse_twelvedata_closes(payload).items()}
            if refusal is None
            else None
        )
        lines.append(
            line_report(ticker, reference, second, until=until, params=params, refusal=refusal)
        )
    return build_payload(lines, until)
