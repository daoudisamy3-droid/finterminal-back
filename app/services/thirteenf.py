"""Logique pure du signal breadth 13F — stdlib uniquement, aucun réseau.

Sépare ce qui est calculable hors ligne (résolution de trimestre, URL du jeu de
données, verdict) de l'ingestion (`scripts/refresh_13f.py`) et du service
(`app/services/holders.py`). Tout est testable offline avec des fixtures.

Pourquoi ce module existe
-------------------------
Les 13F sont déposés PAR les gérants, pas par l'émetteur : aucune API ne répond
« qui détient ce titre ». `edgar.thirteenf` d'edgartools est entièrement
manager-centric, et inverser l'index par l'API coûterait ~8 900 requêtes par
trimestre. Les jeux de données structurés de la SEC donnent la même information
en **une requête par trimestre**, d'où le passage par un pré-calcul.
"""

from __future__ import annotations

import calendar
import statistics
from datetime import date
from typing import Any

# ---------------------------------------------------------------------------
# Seuils du signal — calibrés sur données réelles, cf. PR
# ---------------------------------------------------------------------------

# Sous ce nombre d'institutions au trimestre précédent, la variation relative
# est du bruit : un titre suivi par 12 fonds bouge de 8 % quand un seul entre.
# Verdict null (« je ne sais pas »), jamais un STABLE trompeur.
MIN_INVESTORS_FOR_SIGNAL = 50

# Seuil sur l'EXCÈS (variation - dérive du trimestre), en points de %.
# Mesuré sur Q4-2025 -> Q1-2026, 5 830 titres au-dessus du plancher :
# ±5 % découpe l'univers en 26,7 % UP / 24,3 % DOWN / 49,0 % STABLE.
BREADTH_EXCESS_THRESHOLD_PCT = 5.0

BREADTH_UP = "BREADTH_UP"
BREADTH_DOWN = "BREADTH_DOWN"
BREADTH_STABLE = "BREADTH_STABLE"

_BASIS_VALID = (
    "variation QoQ du nombre d'institutions détentrices (13F), corrigée de la "
    "dérive médiane du trimestre — breadth, pas un net flow en actions"
)
_BASIS_NO_DATA = "breadth QoQ 13F indisponible pour ce titre"
_BASIS_TOO_FEW = (
    f"couverture institutionnelle insuffisante "
    f"(< {MIN_INVESTORS_FOR_SIGNAL} institutions au trimestre précédent)"
)

SOURCE_SEC_BULK = "sec_bulk"

# ---------------------------------------------------------------------------
# Jeux de données structurés 13F de la SEC
# ---------------------------------------------------------------------------

# Chaque jeu vit à UNE de ces deux adresses (mesuré le 2026-11-27, D56 :
# jusqu'à `01mar2026-31may2026` sous `structureddata`, ensuite sous
# `datastandardsinnovation`, 404 à l'autre). La plus récente d'abord.
DATASET_BASE_URLS = (
    "https://www.sec.gov/files/datastandardsinnovation/data/form-13f-data-sets",
    "https://www.sec.gov/files/structureddata/data/form-13f-data-sets",
)

# Délai mesuré entre la fin d'un trimestre et la publication du jeu qui le
# contient : 62 à 65 jours sur les quatre derniers (Q2-2025 → 64 j, Q3-2025 →
# 64 j, Q4-2025 → 62 j, Q1-2026 → 65 j). 70 laisse une marge sans jamais
# désigner un trimestre plus ancien que nécessaire.
#
# À ne pas confondre avec l'échéance de dépôt (45 j) : un 13F déposé le
# 15 mai n'apparaît dans un jeu téléchargeable que début juin.
DATASET_PUBLICATION_LAG_DAYS = 70

_MONTH_ABBR = [
    "jan", "feb", "mar", "apr", "may", "jun",
    "jul", "aug", "sep", "oct", "nov", "dec",
]


def quarter_end(year: int, quarter: int) -> date:
    """Dernier jour du trimestre."""
    if quarter not in (1, 2, 3, 4):
        raise ValueError(f"Quarter invalide : {quarter}")
    month = quarter * 3
    return date(year, month, calendar.monthrange(year, month)[1])


def previous_quarter(year: int, quarter: int) -> tuple[int, int]:
    """Trimestre précédent."""
    if quarter == 1:
        return year - 1, 4
    return year, quarter - 1


def quarter_of(day: date) -> tuple[int, int]:
    """Trimestre calendaire contenant `day`."""
    return day.year, (day.month - 1) // 3 + 1


def dataset_name(year: int, quarter: int) -> str:
    """Nom du jeu SEC contenant les dépôts d'un trimestre de rapport.

    Les jeux sont groupés par **fenêtre de dépôt**, pas par trimestre de
    rapport : la fenêtre démarre le 1er du dernier mois du trimestre et court
    sur trois mois. Q1-2026 (clos le 31 mars, échéance 15 mai) est donc dans
    `01mar2026-31may2026`.

    Le schéma `YYYYqQ_form13f.zip` a été abandonné par la SEC début 2024 ; cette
    règle vaut à partir de Q1-2024. Pour les trimestres antérieurs, la SEC a
    aussi publié une fenêtre de transition `01jan2024-29feb2024`. On ne remonte
    jamais aussi loin (deux trimestres suffisent), et l'ingestion retombe de
    toute façon sur le trimestre précédent si l'URL renvoie 404.
    """
    start = date(year, quarter * 3, 1)
    end_month = start.month + 2
    end_year = year + (1 if end_month > 12 else 0)
    end_month = end_month - 12 if end_month > 12 else end_month
    end_day = calendar.monthrange(end_year, end_month)[1]
    return (
        f"01{_MONTH_ABBR[start.month - 1]}{start.year}"
        f"-{end_day}{_MONTH_ABBR[end_month - 1]}{end_year}_form13f"
    )


def dataset_urls(year: int, quarter: int) -> tuple[str, ...]:
    """URL possibles du ZIP du jeu 13F de ce trimestre, dans l'ordre d'essai."""
    name = dataset_name(year, quarter)
    return tuple(f"{base}/{name}.zip" for base in DATASET_BASE_URLS)


def latest_available_quarter(today: date) -> tuple[int, int]:
    """Trimestre le plus récent dont le jeu structuré est censé être publié.

    Part du trimestre en cours et remonte tant que le délai de publication
    n'est pas écoulé. Le trimestre en cours n'est jamais candidat : il n'est
    même pas clos.
    """
    year, quarter = quarter_of(today)
    for _ in range(8):  # 2 ans de garde-fou, jamais atteint en pratique
        year, quarter = previous_quarter(year, quarter)
        if (today - quarter_end(year, quarter)).days >= DATASET_PUBLICATION_LAG_DAYS:
            return year, quarter
    raise ValueError(f"Aucun trimestre 13F publié résolu pour {today.isoformat()}")


def format_quarter(year: int, quarter: int) -> str:
    """Libellé exposé dans l'API : `2026-Q1`."""
    return f"{year}-Q{quarter}"


def period_to_label(period: date) -> str:
    """Fin de trimestre (date) → libellé `2026-Q1`."""
    return format_quarter(period.year, (period.month - 1) // 3 + 1)


# ---------------------------------------------------------------------------
# Signal
# ---------------------------------------------------------------------------


def pct_change(current: int, previous: int) -> float | None:
    """Variation relative en %, None si la base est nulle ou absente."""
    if not previous:
        return None
    return (current - previous) / previous * 100.0


def quarter_median_pct_change(changes: list[float]) -> float | None:
    """Dérive transversale du trimestre : médiane des variations.

    Cette dérive n'est PAS nulle. Sur Q4-2025 → Q1-2026 elle vaut +3,37 %,
    portée par la croissance du nombre de déposants (8 738 → 8 868) et par
    l'élargissement des portefeuilles. Un seuil centré sur zéro classerait donc
    61 % de l'univers en hausse contre 29 % en baisse. On juge l'écart à cette
    dérive, pas la variation brute.
    """
    values = [c for c in changes if c is not None]
    if not values:
        return None
    return float(statistics.median(values))


def compute_breadth_signal(
    investors_holding: int | None,
    previous_investors_holding: int | None,
    quarter_median: float | None,
    excess: float | None = None,
    source: str = SOURCE_SEC_BULK,
) -> dict[str, Any]:
    """Verdict breadth {BREADTH_UP | BREADTH_DOWN | BREADTH_STABLE | None}.

    Vocabulaire volontairement distinct de celui du flux insiders
    (ACCUMULATION / DISTRIBUTION) : ce signal compte des détenteurs, pas des
    actions échangées. Les croiser induirait en erreur.

    `null ≠ 0` : sans données QoQ exploitables le verdict est `None`, jamais un
    `BREADTH_STABLE` qui ferait passer une absence de mesure pour une mesure.

    `excess` peut être fourni (valeur pré-calculée en base) ; sinon il est
    recalculé depuis les comptes et la médiane.
    """
    change = (
        pct_change(investors_holding, previous_investors_holding)
        if investors_holding is not None and previous_investors_holding
        else None
    )

    def _null(basis: str) -> dict[str, Any]:
        return {
            "verdict": None,
            "basis": basis,
            "value": change,
            "investors_holding": investors_holding,
            "previous_investors_holding": previous_investors_holding,
            "quarter_median_pct_change": quarter_median,
            "excess_vs_median": None,
            "materiality_threshold": None,
            "source": source,
        }

    if change is None or quarter_median is None:
        return _null(_BASIS_NO_DATA)
    if (previous_investors_holding or 0) < MIN_INVESTORS_FOR_SIGNAL:
        return _null(_BASIS_TOO_FEW)

    if excess is None:
        excess = change - quarter_median

    if excess > BREADTH_EXCESS_THRESHOLD_PCT:
        verdict = BREADTH_UP
    elif excess < -BREADTH_EXCESS_THRESHOLD_PCT:
        verdict = BREADTH_DOWN
    else:
        # 0 inclus : variation mesurée mais conforme à la dérive → STABLE, et
        # surtout PAS null.
        verdict = BREADTH_STABLE

    return {
        "verdict": verdict,
        "basis": _BASIS_VALID,
        "value": change,
        "investors_holding": investors_holding,
        "previous_investors_holding": previous_investors_holding,
        "quarter_median_pct_change": quarter_median,
        "excess_vs_median": excess,
        "materiality_threshold": BREADTH_EXCESS_THRESHOLD_PCT,
        "source": source,
    }
