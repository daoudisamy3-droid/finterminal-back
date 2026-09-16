"""Historique des révisions d'estimations — lecture des tables du snapshot quotidien.

`analyst_estimates_snapshot` et `analyst_estimates_capture` sont alimentées
depuis le 2026-09-06 par `scripts/snapshot_estimates.py` et n'étaient servies
par AUCUNE route (AUDIT_DATA §5, n° 10). Ce module met en forme ce qu'elles
contiennent ; la lecture SQL vit dans `app/routes/estimate_revisions.py`.

Logique **pure stdlib** : aucun SQLAlchemy, aucun réseau. Même séparation que
`halal_status`.

Trois règles, toutes héritées de la Phase 0 des estimations
(`docs/phase0/estimates_snapshot_phase0.md`) :

1. **Une série se lit à SOURCE CONSTANTE** (§7.8). La clé d'une série est
   `(symbole stocké, source, type de période, fin de période)` : deux sources ne
   se fondent jamais en une courbe, et l'écart entre elles reste lisible.
2. **Les colonnes servies sont celles de la source**, pas l'union : l'EBITDA
   prévisionnel n'existe que chez FMP, la révision à 7/30/60/90 jours que chez
   yfinance. Servir `null` sur une colonne qui n'a pas de sens pour la source
   ferait lire une absence de concept comme une absence de donnée.
3. **Les captures sont servies à côté des séries**, refus compris : c'est la
   table qui dit « on a regardé et la source a refusé » et qui prouve qu'une
   journée n'a pas été sautée.

**Forme colonnaire, et pourquoi.** Une série porte `snapshot_dates` une fois,
puis une liste de valeurs par champ, alignée sur ces dates : en lignes, chaque
point répéterait vingt noms de champ.

**Poids mesuré en production le 2026-09-16** (lecture seule, 10 jours de
captures) : AAPL, MSFT et BAC chez FMP — 10 exercices, 20 champs — pèsent
39 à 40 Ko pour 100 points, soit **~390 octets par point** ; EOG chez yfinance
8,3 Ko pour 20 points, du même ordre. D'où `DEFAULT_DAYS = 30` : un titre FMP
y pèse ~120 Ko, sous le plafond de 200 Ko du relais MCP, qu'il dépasserait
vers 50 jours. Un titre yfinance (2 exercices) tient ~250 jours.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable

from app.services.ticker_mapping import PORTFOLIO_TICKER_TO_QUOTE

FAMILY = "estimate_revisions"
SOURCE_SNAPSHOT = "estimates_snapshot"

DEFAULT_DAYS = 30
MAX_DAYS = 1095

UNAVAILABLE_STORE = "store_unreachable"
UNAVAILABLE_NO_CAPTURE = "no_capture_in_window"
UNAVAILABLE_NOTHING_WRITTEN = "nothing_written_in_window"

# Champs servis pour TOUTE source : la définition d'« exploitable » de la
# Phase 0 (§7.7) — EPS et chiffre d'affaires prévisionnels, avec un compte
# d'analystes par métrique.
COMMON_FIELDS = (
    "eps_low", "eps_avg", "eps_high",
    "revenue_low", "revenue_avg", "revenue_high",
    "num_analysts_eps", "num_analysts_revenue",
)

SOURCE_FIELDS: dict[str, tuple[str, ...]] = {
    "yfinance": COMMON_FIELDS + (
        "num_analysts_opinions",
        "year_ago_eps", "year_ago_revenue",
        "eps_current", "eps_7d", "eps_30d", "eps_60d", "eps_90d",
        "eps_up_7d", "eps_up_30d", "eps_down_7d", "eps_down_30d",
    ),
    "fmp": COMMON_FIELDS + (
        "ebitda_low", "ebitda_avg", "ebitda_high",
        "ebit_low", "ebit_avg", "ebit_high",
        "net_income_low", "net_income_avg", "net_income_high",
        "sga_low", "sga_avg", "sga_high",
    ),
}

CAPTURE_FIELDS = (
    "source", "symbol", "snapshot_date", "status", "rows_written",
    "http_status", "error_message", "symbol_returned", "fetched_at",
)


def candidate_symbols(symbol: str) -> list[str]:
    """Les symboles sous lesquels ce titre peut être STOCKÉ, dans les deux sens.

    Le snapshot écrit le symbole du portefeuille, et le portefeuille connaît
    une ligne sous sa forme portefeuille (`AIXA`) ET sous sa forme de cotation
    (`AIXA.DE`). **Mesuré en production le 2026-09-16** : `AIXA` est capturé
    depuis le 2026-09-06, `AIXA.DE` en plus depuis le 2026-09-09 — deux
    captures par jour du même instrument. Une lecture par l'une des deux formes
    doit donc trouver les deux.

    Les séries restent SÉPARÉES par `stored_symbol` : on les montre côte à
    côte, on ne les fusionne pas. Seul le mapping explicite de
    `ticker_mapping` est suivi — aucune règle de suffixe devinée.
    """
    upper = symbol.upper()
    out = [upper]
    for portfolio, quote in PORTFOLIO_TICKER_TO_QUOTE.items():
        pair = (portfolio.upper(), quote.upper())
        if upper in pair:
            for candidate in pair:
                if candidate not in out:
                    out.append(candidate)
    return out


def _as_iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _change(dates: list[str], values: list[Any]) -> dict[str, Any]:
    """Première et dernière valeur CONNUES de la fenêtre, et l'écart relatif.

    Arithmétique pure sur deux mesures stockées, aucun verdict. `change_pct`
    est rapporté à `|first|` pour que son signe dise le sens de la révision
    même sur un BPA négatif ; il est `null` quand il n'y a pas deux mesures
    ou quand la première vaut 0 (le quotient n'a pas de sens).
    """
    known = [(d, v) for d, v in zip(dates, values) if isinstance(v, (int, float))]
    if not known:
        return {"first": None, "first_date": None, "last": None, "last_date": None,
                "change_pct": None}
    (first_date, first), (last_date, last) = known[0], known[-1]
    pct = None
    if len(known) >= 2 and first != 0:
        pct = (last - first) / abs(first)
    return {"first": first, "first_date": first_date, "last": last,
            "last_date": last_date, "change_pct": pct}


def build_series(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lignes de `analyst_estimates_snapshot` (via `to_dict`) -> séries colonnaires."""
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for row in rows:
        key = (
            row.get("symbol"),
            row.get("source"),
            row.get("period_type"),
            _as_iso(row.get("period_end")),
        )
        groups.setdefault(key, []).append(row)

    series: list[dict[str, Any]] = []
    for (stored, source, period_type, period_end), items in groups.items():
        items.sort(key=lambda r: str(_as_iso(r.get("snapshot_date"))))
        fields = SOURCE_FIELDS.get(source, COMMON_FIELDS)
        dates = [str(_as_iso(r.get("snapshot_date"))) for r in items]
        values = {field: [r.get(field) for r in items] for field in fields}
        series.append(
            {
                "source": source,
                "stored_symbol": stored,
                "period_type": period_type,
                "period_end": period_end,
                "fiscal_year": items[-1].get("fiscal_year"),
                "points": len(items),
                "snapshot_dates": dates,
                # L'étiquette relative peut CHANGER sur une même période : un
                # exercice est `+1y` avant de devenir `0y`. C'est de la donnée.
                "period_labels": [r.get("period_label") for r in items],
                # Anomalies seulement : `symbol_matches` vaut `true` sur le cas
                # normal, et une liste de `true` noierait le seul signal utile.
                "symbol_mismatch_dates": [
                    d for d, r in zip(dates, items) if r.get("symbol_matches") is False
                ],
                "fields": list(fields),
                "values": values,
                "change": {
                    "eps_avg": _change(dates, values["eps_avg"]),
                    "revenue_avg": _change(dates, values["revenue_avg"]),
                },
            }
        )
    series.sort(key=lambda s: (str(s["source"]), str(s["period_type"]),
                               str(s["period_end"]), str(s["stored_symbol"])))
    return series


def build_captures(captures: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out = [
        {field: _as_iso(c.get(field)) for field in CAPTURE_FIELDS} for c in captures
    ]
    out.sort(key=lambda c: (str(c["snapshot_date"]), str(c["source"]), str(c["symbol"])))
    return out


def build_payload(
    rows: list[dict[str, Any]],
    captures: list[dict[str, Any]],
    *,
    symbol: str,
    days: int,
    since: date,
    source_filter: str | None,
) -> dict[str, Any]:
    """Payload complet. `unavailable_reason` dit pourquoi il est vide, jamais `null` à tort."""
    series = build_series(rows)
    capture_rows = build_captures(captures)
    all_dates = sorted({d for s in series for d in s["snapshot_dates"]})
    reason = None
    if not series:
        reason = UNAVAILABLE_NOTHING_WRITTEN if capture_rows else UNAVAILABLE_NO_CAPTURE
    return {
        "series": series,
        "captures": capture_rows,
        "coverage": {
            "requested_symbol": symbol.upper(),
            "searched_symbols": candidate_symbols(symbol),
            "stored_symbols": sorted({str(s["stored_symbol"]) for s in series}),
            "sources": sorted({str(s["source"]) for s in series}),
            "source_filter": source_filter,
            "days": days,
            "since": since.isoformat(),
            "series": len(series),
            "points": sum(s["points"] for s in series),
            "first_snapshot": all_dates[0] if all_dates else None,
            "last_snapshot": all_dates[-1] if all_dates else None,
        },
        "unavailable_reason": reason,
    }


def store_unreachable_payload(
    *, symbol: str, days: int, since: date, source_filter: str | None
) -> dict[str, Any]:
    """Base injoignable : même forme, `unavailable_reason: store_unreachable`.

    Pas une absence : « je n'ai pas pu regarder » n'est pas « il n'y a rien ».
    Même distinction que `/halal`.
    """
    payload = build_payload(
        [], [], symbol=symbol, days=days, since=since, source_filter=source_filter
    )
    payload["unavailable_reason"] = UNAVAILABLE_STORE
    return payload
