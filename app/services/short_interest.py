"""Logique pure du short interest FINRA — aucun réseau, aucune I/O.

Transforme les lignes brutes du dataset `consolidatedShortInterest` en la
forme servie par `/ticker/{symbol}/short-interest`. Testable offline sur les
fixtures réelles de `tests/fixtures/finra_short_interest.json`.

Trois retraitements, tous justifiés par des mesures de la phase 0
(`phase0_finra_short.md`) :

1. **`daysToCoverQuantity` est recalculé.** FINRA ne sert pas un quotient mais
   un `clamp(SI / ADV, 1.0, 999.99)`. Mesuré sur le snapshot 2026-07-31 :
   **40,1 % des lignes de marchés listés** sont écrasées au plancher de 1,
   alors que leur vrai ratio médian vaut 0,33 — AMC affiche « 1 » pour 0,79.
   On sert donc le vrai quotient dans `days_to_cover`, la valeur d'origine
   dans `days_to_cover_finra`, et `days_to_cover_is_clamped` explique l'écart.

2. **La variation est neutralisée quand elle ne veut rien dire.** FINRA met
   `changePercent = 100` par convention quand le cycle précédent est absent
   (515 lignes sur 22 341), et calcule la variation contre un « previous
   **unadjusted** » lors d'un split. Dans ces cas `change_percent` sort à
   `null` avec sa raison, jamais un chiffre faux.

3. **Les ruptures de série sont détectées et signalées.** Un ticker peut
   changer d'émetteur entre deux cycles — mesuré sur `GORO`, passé de « Gold
   Resource Corporation » à « Goldgroup Mining Inc. » entre le 2026-07-15 et
   le 2026-07-31, avec un `changePercent` de +1 031 % parfaitement faux.

Invariants non négociables, hérités de `edgar_smart_money` / `thirteenf` :

- **`null` n'est pas `0`.** Une date de settlement absente est un trou, pas
  une position nulle. FINRA ne publie **jamais** `currentShortPosition == 0`
  (0 ligne sur 22 341) : une absence signifie « aucune position déclarée »,
  ce qui n'est pas « position à zéro ». La série se troue, elle ne se comble
  pas — pas d'interpolation, pas de report de la valeur précédente.
- **On ne flagge que des contradictions vérifiables entre champs**, jamais
  une impression d'invraisemblance. Chaque rupture nomme le signal qui l'a
  déclenchée, pour rester auditable côté appelant.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

__all__ = [
    "DAYS_TO_COVER_CEILING",
    "DAYS_TO_COVER_FLOOR",
    "HOLIDAY_CALENDAR_FIRST_YEAR",
    "HOLIDAY_CALENDAR_LAST_YEAR",
    "build_short_interest",
    "days_to_cover",
    "previous_settlement_date",
    "publication_date",
    "settlement_dates_between",
    "to_finra_symbol",
]

# Bornes appliquées par FINRA à `daysToCoverQuantity`. Reconstituées sur les
# 22 341 lignes du snapshot 2026-07-31 : 7 807 lignes ont un vrai ratio < 1 et
# 7 807 affichent exactement 1 ; aucune ligne n'affiche 0, contrairement à ce
# qu'annonce la métadonnée FINRA (« Default value is 0 »).
DAYS_TO_COVER_FLOOR = 1.0
DAYS_TO_COVER_CEILING = 999.99

# Nombre de jours ouvrés entre la date de settlement et la diffusion publique.
# Vérifié contre le calendrier officiel FINRA 2026 : 24 dates sur 24.
PUBLICATION_BUSINESS_DAYS = 7

# Jours de fermeture des marchés US (NYSE/Nasdaq). Sert à deux calculs :
# le report d'une date de settlement tombant un jour non ouvré, et le 7ᵉ jour
# ouvré de diffusion.
#
# Cette table est le SEUL point d'entretien du module : elle doit être
# prolongée chaque année. Hors de sa couverture, `publication_date` rend
# `None` plutôt qu'une date fausse — une maintenance oubliée doit se voir
# comme un trou, pas se propager en date erronée.
_MARKET_HOLIDAYS: frozenset[str] = frozenset(
    {
        # 2017
        "2017-01-02", "2017-01-16", "2017-02-20", "2017-04-14", "2017-05-29",
        "2017-07-04", "2017-09-04", "2017-11-23", "2017-12-25",
        # 2018
        "2018-01-01", "2018-01-15", "2018-02-19", "2018-03-30", "2018-05-28",
        "2018-07-04", "2018-09-03", "2018-11-22", "2018-12-05", "2018-12-25",
        # 2019
        "2019-01-01", "2019-01-21", "2019-02-18", "2019-04-19", "2019-05-27",
        "2019-07-04", "2019-09-02", "2019-11-28", "2019-12-25",
        # 2020
        "2020-01-01", "2020-01-20", "2020-02-17", "2020-04-10", "2020-05-25",
        "2020-07-03", "2020-09-07", "2020-11-26", "2020-12-25",
        # 2021
        "2021-01-01", "2021-01-18", "2021-02-15", "2021-04-02", "2021-05-31",
        "2021-07-05", "2021-09-06", "2021-11-25", "2021-12-24",
        # 2022
        "2022-01-17", "2022-02-21", "2022-04-15", "2022-05-30", "2022-06-20",
        "2022-07-04", "2022-09-05", "2022-11-24", "2022-12-26",
        # 2023
        "2023-01-02", "2023-01-16", "2023-02-20", "2023-04-07", "2023-05-29",
        "2023-06-19", "2023-07-04", "2023-09-04", "2023-11-23", "2023-12-25",
        # 2024
        "2024-01-01", "2024-01-15", "2024-02-19", "2024-03-29", "2024-05-27",
        "2024-06-19", "2024-07-04", "2024-09-02", "2024-11-28", "2024-12-25",
        # 2025 — le 9 janvier est la fermeture exceptionnelle pour les
        # funérailles nationales de Jimmy Carter.
        "2025-01-01", "2025-01-09", "2025-01-20", "2025-02-17", "2025-04-18",
        "2025-05-26", "2025-06-19", "2025-07-04", "2025-09-01", "2025-11-27",
        "2025-12-25",
        # 2026
        "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
        "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
        # 2027
        "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
        "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
    }
)

HOLIDAY_CALENDAR_FIRST_YEAR = 2017
HOLIDAY_CALENDAR_LAST_YEAR = 2027

# Raisons de neutralisation d'une variation.
CHANGE_NO_PREVIOUS_CYCLE = "no_previous_cycle"
CHANGE_SPLIT_IN_CYCLE = "split_in_cycle"
CHANGE_SERIES_BREAK = "series_break"

# Signaux de rupture de série.
BREAK_ISSUER_CHANGED = "issuer_changed"
BREAK_CHAIN_MISMATCH = "chain_mismatch"


# ---------------------------------------------------------------------------
# Symboles
# ---------------------------------------------------------------------------


def to_finra_symbol(symbol: str) -> str:
    """Normalise un symbole de notre univers vers la forme FINRA.

    FINRA n'utilise **aucun séparateur** : mesuré sur les 22 341 symboles du
    snapshot 2026-07-31, zéro contient `.` ou `-`. Les classes d'actions sont
    concaténées (`BRK-B` → `BRKB`, `BF-A` → `BFA`).

    **La conversion est volontairement à SENS UNIQUE.** L'inverse n'est pas
    décidable : `BRKB` peut désigner `BRK-B` comme un ticker réellement nommé
    `BRKB`. Une collision existe déjà dans notre univers — `BCPC` (Balchem) et
    `BC-PC` (préférentielle Brunswick) se réduisent au même symbole FINRA. On
    part donc toujours de NOTRE symbole, jamais de celui de FINRA.
    """
    return symbol.upper().replace(".", "").replace("-", "")


# ---------------------------------------------------------------------------
# Calendrier
# ---------------------------------------------------------------------------


def _is_business_day(day: date) -> bool:
    return day.weekday() < 5 and day.isoformat() not in _MARKET_HOLIDAYS


def _previous_business_day(day: date) -> date:
    while not _is_business_day(day):
        day -= timedelta(days=1)
    return day


def _covered(day: date) -> bool:
    """La table des fériés couvre-t-elle cette date ?"""
    return HOLIDAY_CALENDAR_FIRST_YEAR <= day.year <= HOLIDAY_CALENDAR_LAST_YEAR


def settlement_dates_for_year(year: int) -> list[date]:
    """Les 24 dates de settlement d'une année, dans l'ordre.

    Règle FINRA : le 15 et le dernier jour du mois, reportés au jour ouvré
    PRÉCÉDENT s'ils tombent un week-end ou un férié.

    Vérifié contre les 207 dates réellement servies par l'API entre le
    2017-12-29 et le 2026-07-31 : **207 reproduites sur 207**, aucune date
    produite en trop (cf. `test_short_interest.py`).
    """
    out: list[date] = []
    for month in range(1, 13):
        out.append(_previous_business_day(date(year, month, 15)))
        first_next = (
            date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        )
        out.append(_previous_business_day(first_next - timedelta(days=1)))
    return out


def settlement_dates_between(start: date, end: date) -> list[date]:
    """Dates de settlement de l'intervalle [start, end], bornes incluses."""
    out: list[date] = []
    for year in range(start.year, end.year + 1):
        out.extend(d for d in settlement_dates_for_year(year) if start <= d <= end)
    return sorted(out)


def previous_settlement_date(day: date) -> date | None:
    """Date de settlement précédant immédiatement `day`. `None` si inconnue.

    Sert à distinguer un **trou** d'une **rupture** : le chaînage
    `previous(T) == current(T-1)` n'a de sens qu'entre deux cycles réellement
    consécutifs. Sauter le contrôle sur une série trouée évite de crier à la
    rupture là où il n'y a qu'une absence — le cas `APRT`, absent du cycle
    2026-07-15 et dont le `previous` du 2026-07-31 vaut donc 0.
    """
    candidates = [
        d
        for d in settlement_dates_for_year(day.year) + settlement_dates_for_year(day.year - 1)
        if d < day
    ]
    return max(candidates) if candidates else None


def publication_date(settlement: date) -> date | None:
    """Date de diffusion publique : 7ᵉ jour ouvré après le settlement.

    Rend `None` si le calcul sortirait de la couverture de `_MARKET_HOLIDAYS`
    — mieux vaut un trou visible qu'une date décalée en silence.

    Vérifié contre le calendrier officiel FINRA 2026 : 24 dates sur 24, y
    compris les mois portant un férié (Good Friday, Juneteenth, Memorial Day).
    """
    if not _covered(settlement):
        return None
    day = settlement
    counted = 0
    while counted < PUBLICATION_BUSINESS_DAYS:
        day += timedelta(days=1)
        if not _covered(day):
            return None
        if _is_business_day(day):
            counted += 1
    return day


# ---------------------------------------------------------------------------
# Days to cover
# ---------------------------------------------------------------------------


def days_to_cover(
    short_interest: int | None, average_daily_volume: int | None
) -> float | None:
    """Vrai quotient `SI / ADV`, arrondi à 2 décimales. `None` si indéfini.

    **Toujours avec l'ADV de FINRA, jamais un volume moyen d'une autre
    source.** La fenêtre de `averageDailyVolumeQuantity` a été identifiée par
    mesure : c'est le CYCLE lui-même, du lendemain du settlement précédent au
    settlement courant inclus (~11-12 séances). Recoupement contre les volumes
    quotidiens réels du cycle 2026-07-16 → 2026-07-31 : **100,0 %** sur JPM,
    KO et XOM, 101,4-101,8 % sur AAPL et MSFT (l'écart s'explique par
    l'exclusion des *non-media trades*). Une fenêtre « 30 séances » donnait
    105-122 %, un « mois calendaire » 93-117 %.

    Substituer un ADV maison — 30 jours, 3 mois, peu importe — produirait un
    ratio dont le numérateur et le dénominateur ne portent plus sur la même
    période. C'est exactement l'« amélioration » à ne pas faire.
    """
    if not short_interest or not average_daily_volume:
        return None
    return round(short_interest / average_daily_volume, 2)


def _is_clamped(
    finra_value: float | None, true_ratio: float | None, adv: int | None
) -> bool:
    """La valeur FINRA a-t-elle été écrasée par une borne ?

    `BRKA` sert de contre-exemple utile : `SI == ADV == 161`, donc un vrai
    ratio de 1,00 et un `daysToCoverQuantity` de 1 qui n'est PAS un plancher.
    """
    if not adv:
        return True
    if true_ratio is None or finra_value is None:
        return False
    if finra_value == DAYS_TO_COVER_FLOOR and true_ratio < DAYS_TO_COVER_FLOOR:
        return True
    return finra_value == DAYS_TO_COVER_CEILING and true_ratio > DAYS_TO_COVER_CEILING


# ---------------------------------------------------------------------------
# Construction du payload
# ---------------------------------------------------------------------------


def _normalise_name(name: str | None) -> str:
    """Forme comparable d'un nom d'émetteur.

    FINRA tronque `issueName` à 30 caractères ; les deux côtés de la
    comparaison subissent la même troncature, donc l'égalité stricte reste
    valide. On ne fait qu'aplatir casse et espaces — **aucun rapprochement
    approximatif** : une similarité floue relèverait de l'impression, pas de
    la contradiction vérifiable entre champs.
    """
    return " ".join((name or "").split()).upper()


def _int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _detect_break(row: dict[str, Any], previous: dict[str, Any] | None) -> list[str]:
    """Signaux de rupture entre `previous` et `row`. Liste vide si continuité.

    Deux signaux indépendants, tous deux tirés du seul payload FINRA :

    - **`issuer_changed`** — `issueName` a changé. Peut être une réattribution
      de ticker (`GORO` : Gold Resource → Goldgroup Mining) comme un simple
      renommage (`APRT` : AllianzIM Buffer10 → Large Cap Buffer). Les deux
      méritent un marqueur ; seul l'appelant peut décider s'il coupe la courbe.
    - **`chain_mismatch`** — `previousShortPositionQuantity` du cycle courant
      contredit le `currentShortPositionQuantity` du cycle précédent, **sans**
      `revisionFlag` ni `stockSplitFlag` pour l'expliquer. Mesuré : le
      chaînage tient sur 21 783 des 21 793 symboles communs à deux snapshots
      consécutifs (99,95 %), et 8 des 10 écarts portent bien un `R`.

    Les deux raisons peuvent tomber ensemble — c'est le cas de `GORO`, et
    c'est ce qui distingue une réattribution d'un renommage.
    """
    if previous is None:
        return []

    reasons: list[str] = []

    if _normalise_name(row.get("issueName")) != _normalise_name(
        previous.get("issueName")
    ):
        reasons.append(BREAK_ISSUER_CHANGED)

    current_date = date.fromisoformat(row["settlementDate"])
    previous_date = date.fromisoformat(previous["settlementDate"])
    # Le chaînage ne se contrôle qu'entre deux cycles CONSÉCUTIFS : après un
    # trou, FINRA compare au cycle absent (donc à 0), et l'écart est attendu.
    if previous_settlement_date(current_date) != previous_date:
        return reasons

    revised = bool(row.get("revisionFlag"))
    split = bool(row.get("stockSplitFlag"))
    if revised or split:
        return reasons

    if _int_or_none(row.get("previousShortPositionQuantity")) != _int_or_none(
        previous.get("currentShortPositionQuantity")
    ):
        reasons.append(BREAK_CHAIN_MISMATCH)

    return reasons


def _build_point(
    row: dict[str, Any], previous: dict[str, Any] | None
) -> dict[str, Any]:
    short = _int_or_none(row.get("currentShortPositionQuantity"))
    previous_short = _int_or_none(row.get("previousShortPositionQuantity"))
    adv = _int_or_none(row.get("averageDailyVolumeQuantity")) or None
    finra_dtc = _float_or_none(row.get("daysToCoverQuantity"))
    true_dtc = days_to_cover(short, adv)

    split = bool(row.get("stockSplitFlag"))
    breaks = _detect_break(row, previous)

    change_shares = _int_or_none(row.get("changePreviousNumber"))
    change_percent = _float_or_none(row.get("changePercent"))
    reason: str | None = None

    # Ordre délibéré : la cause la plus grave gagne. Une rupture de série rend
    # la variation dénuée de sens même si un cycle précédent existe.
    if breaks:
        reason = CHANGE_SERIES_BREAK
    elif split:
        # FINRA calcule la variation contre le « previous UNADJUSTED » : sur un
        # cycle avec split, le pourcentage affiché mesure le split, pas le
        # comportement des vendeurs à découvert. Aucun rétro-ajustement n'est
        # tenté — FINRA ne fournit pas le ratio du split.
        reason = CHANGE_SPLIT_IN_CYCLE
    elif not previous_short:
        # `previousShortPositionQuantity == 0` signifie « pas de cycle
        # précédent » : FINRA ne publie jamais de position courante nulle. La
        # convention maison est alors `changePercent = 100`, qui n'est PAS une
        # hausse de 100 % — 515 lignes sur 22 341 dans ce cas.
        reason = CHANGE_NO_PREVIOUS_CYCLE

    if reason is not None:
        change_shares = None
        change_percent = None

    return {
        "settlement_date": row["settlementDate"],
        "short_interest": short,
        "previous_short_interest": previous_short or None,
        "change_shares": change_shares,
        "change_percent": change_percent,
        "change_unavailable_reason": reason,
        "average_daily_volume": adv,
        "days_to_cover": true_dtc,
        "days_to_cover_finra": finra_dtc,
        "days_to_cover_is_clamped": _is_clamped(finra_dtc, true_dtc, adv),
        "market_class": row.get("marketClassCode") or None,
        "issue_name": row.get("issueName") or None,
        "split_in_cycle": split,
        "previous_cycle_revised": bool(row.get("revisionFlag")),
        "series_break": bool(breaks),
        "series_break_reasons": breaks,
    }


def build_short_interest(
    rows: Iterable[dict[str, Any]],
    *,
    symbol: str,
    finra_symbol: str,
    today: date,
) -> dict[str, Any]:
    """Assemble le payload servi par l'endpoint. Ne lève jamais.

    `rows` sont les lignes brutes du dataset, dans n'importe quel ordre. Une
    liste vide est un cas NORMAL — le ticker n'a simplement aucune position
    courte déclarée sur la fenêtre demandée (l'API rend alors HTTP 204). Le
    résultat porte `latest: None` et `series: []`, jamais une erreur.
    """
    ordered = sorted(
        (r for r in rows if r.get("settlementDate")),
        key=lambda r: r["settlementDate"],
    )

    series: list[dict[str, Any]] = []
    previous: dict[str, Any] | None = None
    for row in ordered:
        series.append(_build_point(row, previous))
        previous = row

    coverage: dict[str, Any] = {
        "points": len(series),
        "range": None,
        "finra_symbol": finra_symbol,
        "expected_points": 0,
        "gaps": [],
        "series_breaks": [],
    }

    if not series:
        return {"latest": None, "series": [], "coverage": coverage}

    first = date.fromisoformat(series[0]["settlement_date"])
    last = date.fromisoformat(series[-1]["settlement_date"])
    expected = settlement_dates_between(first, last)
    present = {p["settlement_date"] for p in series}

    coverage["range"] = [series[0]["settlement_date"], series[-1]["settlement_date"]]
    coverage["expected_points"] = len(expected)
    # Un trou reste un trou : on le NOMME, on ne le comble pas. Le front doit
    # interrompre la courbe, jamais tracer une droite entre deux points
    # distants d'un mois.
    coverage["gaps"] = [d.isoformat() for d in expected if d.isoformat() not in present]
    coverage["series_breaks"] = [
        {
            "settlement_date": p["settlement_date"],
            "reasons": p["series_break_reasons"],
            "issue_name": p["issue_name"],
        }
        for p in series
        if p["series_break"]
    ]

    latest = dict(series[-1])
    published = publication_date(last)
    latest["published_date"] = published.isoformat() if published else None
    # Âge de la POSITION, pas de la publication : c'est ce que l'utilisateur
    # regarde. Entre 11 et 25 jours selon l'endroit du cycle où l'on se trouve.
    latest["data_age_days"] = (today - last).days

    return {"latest": latest, "series": series, "coverage": coverage}
