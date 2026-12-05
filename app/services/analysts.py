"""Logique pure des familles analystes à forme propre : notes datées et croissance.

Aucun réseau, aucune base, aucun pandas. Les payloads bruts arrivent déjà
aplatis par `YFinanceService` ; ce module les borne et les met en forme, et se
teste hors ligne sur des fixtures réelles (`tests/fixtures/analysts/`).

Mesures et arbitrages : `docs/phase0/analysts-yfinance.md` (sonde du
2026-09-16) et `docs/analysts-yfinance.md` (décisions).

Deux familles, deux formes propres, et pourquoi pas la forme FMP :

- `analyst_actions` — FMP publie un historique de notes, mais il n'a pas été
  mesuré (cf. `normalize.yfinance_upgrades_downgrades_to_actions`). On
  n'imite pas un contrat qu'on n'a pas vu.
- `growth_estimates` — aucun équivalent FMP : des croissances RELATIVES
  (`0q`, `+1q`, `0y`, `+1y`, `LTG`) du titre ET de sa référence. Les ranger
  dans `/analyst-estimates` casserait la forme FMP de cette famille.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

FAMILY_ACTIONS = "analyst_actions"
FAMILY_GROWTH = "growth_estimates"

# Fenêtre par défaut de l'historique des notes. Mesuré le 2026-09-16 :
# AAPL 250 lignes sur 24 mois (969 depuis 2012, ~190 Ko bruts), EOG 131, RIO
# 12. 24 mois couvrent deux cycles de résultats annuels complets — assez pour
# lire une révision de sentiment, pas au point de dépasser le plafond MCP.
ACTIONS_DEFAULT_MONTHS = 24
ACTIONS_MAX_MONTHS = 180

# Plafond de lignes. Une ligne sérialisée pèse ~230 octets : 200 lignes font
# ~46 Ko, 500 en font ~115 Ko, sous les 200 Ko du relais MCP. Au-delà, le
# relais refuserait une réponse que la route aurait servie — le plafond de la
# route s'arrête donc avant celui du transport.
ACTIONS_DEFAULT_LIMIT = 200
ACTIONS_MAX_LIMIT = 500

# Les quatre comparaisons que Yahoo peut publier. Mesuré sur 5 titres :
# `indexTrend` seul est rempli ; `industryTrend` et `sectorTrend` rendent une
# liste d'estimations VIDE partout. Les clés restent dans la forme — une
# colonne qui apparaît selon le titre obligerait le lecteur à renifler.
_GROWTH_COLUMNS = (
    ("stockTrend", "stock_trend"),
    ("indexTrend", "index_trend"),
    ("industryTrend", "industry_trend"),
    ("sectorTrend", "sector_trend"),
)


def months_before(moment: datetime, months: int) -> datetime:
    """Même jour, `months` mois plus tôt. Un jour inexistant recule au dernier du mois."""
    year = moment.year
    month = moment.month - months
    while month <= 0:
        month += 12
        year -= 1
    day = moment.day
    while True:
        try:
            return moment.replace(year=year, month=month, day=day)
        except ValueError:
            day -= 1


def _parse_stamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def window_actions(
    items: list[dict], *, months: int, limit: int, now: datetime
) -> dict[str, Any]:
    """Borne l'historique normalisé : `months` mois, puis `limit` lignes au plus.

    **Le bornage est DIT, jamais tu.** `window` porte le nombre de lignes de
    la fenêtre, le nombre servi et `truncated` : un extrait qui se lirait comme
    un historique complet serait le défaut que le plafond MCP refuse de
    commettre. `oldest_available` date la ligne la plus ancienne que la source
    connaît, pour qu'un lecteur sache s'il vaut la peine d'élargir.

    `items` est supposé trié du plus récent au plus ancien (ce que rend
    `normalize.yfinance_upgrades_downgrades_to_actions`) ; une ligne à date
    illisible est écartée plutôt que placée au hasard.
    """
    since = months_before(now, months)
    dated = [(item, _parse_stamp(item.get("date"))) for item in items]
    in_window = [item for item, stamp in dated if stamp is not None and stamp >= since]
    served = in_window[:limit]
    oldest = min((stamp for _, stamp in dated if stamp is not None), default=None)
    return {
        "items": served,
        "window": {
            "months": months,
            "since": since.date().isoformat(),
            "limit": limit,
            "rows_in_window": len(in_window),
            "rows_served": len(served),
            "truncated": len(in_window) > len(served),
            "rows_available": len(items),
            "oldest_available": oldest.date().isoformat() if oldest else None,
        },
    }


def empty_actions_payload(*, months: int, limit: int, now: datetime) -> dict[str, Any]:
    """Forme complète d'un échec de source : même clés, contenu vide.

    Un échec ne doit changer que le CONTENU, jamais la forme — même règle que
    le `empty` de `/short-interest`.
    """
    payload = window_actions([], months=months, limit=limit, now=now)
    payload["window"]["rows_available"] = None
    return payload


def growth_payload(raw: dict | None) -> dict[str, Any] | None:
    """Payload brut `get_growth_estimates` -> contrat de la famille. `None` si vide.

    Chaque période : `period` (étiquette RELATIVE de la source),
    `source_period_end` (l'`endDate` que Yahoo lui attache, arrondi au mois,
    `null` pour `LTG` et quand la source ne le donne pas), puis les quatre
    croissances, **en fraction** (0,1831 = +18,31 %), telles que publiées.

    À côté de `stock_trend`, la base dont il part (`_base_fields`) : sur une
    perte, le pourcentage publié n'est pas une croissance (D100, `NAVN` `0y`
    +7 812 % sur −0,0034 $).

    Rien n'est ancré ni recalculé :

    - les trimestres ne sont pas datés au jour — leur ancrage n'est pas mesuré ;
    - `stock_trend` est la croissance PUBLIÉE par Yahoo. Elle peut différer de
      celle qu'on recalculerait depuis `earnings_estimate` : mesuré sur AAPL
      `0y`, 18,31 % publié contre 18,16 % pour `avg / yearAgoEps − 1`. On
      relaie la source, on ne la corrige pas ;
    - `LTG` (croissance long terme, ~5 ans) du titre est `null` sur les 5
      titres sondés : absence de donnée, pas zéro.

    Une période dont les quatre valeurs sont nulles reste servie si la source
    l'a publiée : c'est la trace qu'aucun analyste ne la couvre (RIO `0q`).
    """
    if not raw or not isinstance(raw, dict):
        return None
    periods_raw = raw.get("periods") or {}
    if not isinstance(periods_raw, dict) or not periods_raw:
        return None
    end_dates = raw.get("period_end_dates") or {}
    periods: list[dict[str, Any]] = []
    for label, values in periods_raw.items():
        values = values if isinstance(values, dict) else {}
        row: dict[str, Any] = {
            "period": str(label),
            "source_period_end": end_dates.get(label),
        }
        for source_key, key in _GROWTH_COLUMNS:
            row[key] = _fraction(values.get(source_key))
        row.update(_base_fields(raw.get("eps_bases"), label))
        periods.append(row)
    comparisons = [
        key.removesuffix("_trend")
        for _, key in _GROWTH_COLUMNS[1:]
        if any(p[key] is not None for p in periods)
    ]
    return {
        "periods": periods,
        "index_symbol": raw.get("index_symbol"),
        "comparisons_available": comparisons,
    }


def _base_fields(bases: Any, label: str) -> dict[str, Any]:
    """Base, prévision et devise du BPA d'une période, telles que publiées.

    Aucun seuil sur une base « petite » : seul le signe est dit. Base non lue :
    `base_not_positive` reste `None`, jamais `False`.
    """
    line = bases.get(label) if isinstance(bases, dict) else None
    base = _fraction((line or {}).get("base"))
    if not isinstance(bases, dict):
        reason = "eps_table_unreadable"
    elif not line:
        reason = "period_without_eps_line"
    elif base is None:
        reason = "base_not_published"
    else:
        reason = None
    return {
        "stock_base_eps": base,
        "stock_estimate_eps": _fraction((line or {}).get("estimate")),
        "eps_currency": (line or {}).get("currency"),
        "base_not_positive": None if base is None else base <= 0,
        "base_unavailable_reason": reason,
    }


def empty_growth_payload() -> dict[str, Any]:
    return {"periods": [], "index_symbol": None, "comparisons_available": []}


def _fraction(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def now_utc() -> datetime:
    """Instant UTC de référence des familles analystes.

    Même raison que `today_utc`, et c'est la même horloge : la FENÊTRE de
    `/analyst-actions` se compte depuis cet instant, et elle est jugée contre
    des fixtures GELÉES. La route lisait `datetime.now()` en ligne, donc
    aucun test ne pouvait la figer — et le 2026-10-17 la dernière ligne en
    fenêtre de `actions_rio` (2024-10-16) est sortie des 24 mois, faisant
    tomber `rows_in_window` de 12 à 11 sur `main` NU, arbre propre.

    Une bougie en cours, une fenêtre glissante, un ancrage d'exercice : dès
    qu'un verdict se compte depuis une horloge, celle-ci passe par une
    fonction. Sinon le test ne casse pas quand le code casse, il casse quand
    la DATE change.
    """
    return datetime.now(tz=timezone.utc)


def today_utc() -> date:
    """Jour UTC de référence de l'ancrage des exercices yfinance.

    Une fonction et pas `date.today()` en ligne : la garde des 400 jours de
    l'ancrage dépend du jour, et les tests figent celui de leurs fixtures
    réelles plutôt que de casser un an plus tard.

    Dérivée de `now_utc` : UNE seule horloge par module, sinon figer l'une
    laisse l'autre lire le temps réel.
    """
    return now_utc().date()
