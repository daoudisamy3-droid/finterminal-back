"""Logique pure de la part vendue à découvert hors bourse, S&P 500, pondérée en dollars.

R72-2a. Aucun réseau, aucune I/O : le passage du soir vit dans
`scripts/refresh_offexchange_short_share.py`, la mesure qui a tranché dans
`docs/phase0/indice-achats-hors-bourse.md`.

    part = Σ (ShortVolume × clôture) / Σ (TotalVolume × clôture)   sur la composition du jour

- **La formule est celle du livre blanc de SqueezeMetrics** (*Short is Long*,
  p. 5 et 7), fixée AVANT lecture et jamais ajustée : sur 250 séances, écart
  médian de 0,04 point avec le chiffre publié, corrélation 0,9989 (R72, C3 à
  C5). Le chiffre est le NÔTRE, recalculé sur les fichiers gratuits de FINRA ;
  rien ne vient de chez eux et rien ne porte leur marque.
- **Aucun « achat » n'est lu ici.** FINRA publie un volume DÉCLARÉ vendu à
  découvert ; y lire des achats de teneurs de marché est l'interprétation du
  livre blanc, pas une mesure.
- **Sous 98 % de couverture, la part sort `null` avec sa raison.** C'est le
  seuil de C2, tenu à chacune des dix séances neuves de R72-1 (503 titres sur
  503) ; un chiffre calculé sur une composition trouée n'a pas été mesuré, et
  les titres manquants sont toujours NOMMÉS, jamais tus.
- **Clôture du jour, non ajustée** : le volume FINRA ne l'est pas non plus.
  Yahoo divise une clôture passée par les divisions POSTÉRIEURES, d'où
  `unadjusted`.
"""

from __future__ import annotations

import io
import re
from datetime import date, timedelta
from typing import Any, Iterable, Mapping

__all__ = [
    "CHANGES_URL",
    "COMPOSITION_URL",
    "COVERAGE_THRESHOLD",
    "FINRA_URL",
    "FIRST_SESSION",
    "LABEL",
    "LOOKBACK_WEEKDAYS",
    "NULL_LOW_COVERAGE",
    "NULL_NO_DOLLAR_VOLUME",
    "compute_session",
    "finra_key",
    "members_on",
    "parse_changes",
    "parse_composition",
    "parse_finra",
    "unadjusted",
    "weekdays",
    "yahoo_symbol",
]

LABEL = (
    "Part du volume hors bourse déclarée vendue à découvert, "
    "S&P 500, pondérée en dollars"
)

# Le fichier consolidé des trois places de déclaration FINRA. Mesuré : un 403
# sur une séance fériée (le fichier n'existe pas), jamais un refus d'accès.
FINRA_URL = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{day}.txt"
COMPOSITION_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
# Les entrées et sorties datées ont quitté la page de la liste le 2026-08-11.
CHANGES_URL = "https://en.wikipedia.org/wiki/Historical_components_of_the_S%26P_500"

# Seuil de C2 (R72), tenu à chacune des dix séances de R72-1.
COVERAGE_THRESHOLD = 0.98
NULL_LOW_COVERAGE = "coverage_below_98_percent"
NULL_NO_DOLLAR_VOLUME = "no_dollar_volume"

# La première séance de la fenêtre mesurée par R72-1. Avant, R72 a vu 98
# séances sur 250 sous le seuil : neuf titres sortis de cote dont Yahoo ne rend
# plus aucun cours, cinq changements de symbole. Le jeu ne remonte donc pas
# plus loin que ce que la mesure a couvert.
FIRST_SESSION = date(2026, 12, 14)

# Chaque passage recalcule les séances de deux semaines qui manquent ou sont
# restées `null` : un soir manqué, ou une clôture pas encore servie à 23:00
# UTC, se rattrapent au passage suivant sans rien réécrire de ce qui est tenu.
LOOKBACK_WEEKDAYS = 10


def finra_key(symbol: str) -> str:
    """``BF.B``, ``BF-B`` et ``BF/B`` (forme FINRA) ont la même clé ``BFB``."""
    return re.sub(r"[^A-Z0-9]", "", symbol.upper())


def yahoo_symbol(symbol: str) -> str:
    """La liste écrit ``BRK.B``, Yahoo lit ``BRK-B``."""
    return symbol.replace(".", "-")


def weekdays(today: date, count: int = LOOKBACK_WEEKDAYS) -> list[date]:
    """Les ``count`` derniers jours de semaine jusqu'à ``today``, bornés à ``FIRST_SESSION``.

    Un jour férié y figure : c'est le fichier FINRA absent qui le dit, pas un
    calendrier tenu à la main.
    """
    out: list[date] = []
    day = today
    while len(out) < count and day >= FIRST_SESSION:
        if day.weekday() < 5:
            out.append(day)
        day -= timedelta(days=1)
    return sorted(out)


def parse_finra(text: str) -> dict[str, tuple[float, float]]:
    """``{clé: (ShortVolume, TotalVolume)}``, les lignes d'un même titre sommées.

    Colonnes ``Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market`` ;
    le volume exempté est ignoré (livre blanc, p. 7). Les volumes sont
    fractionnaires depuis le 2026-02-23 (R101) : lus en flottants.
    """
    rows: dict[str, tuple[float, float]] = {}
    for line in text.splitlines()[1:]:
        parts = line.split("|")
        if len(parts) < 6:
            continue
        key = finra_key(parts[1])
        short, total = rows.get(key, (0.0, 0.0))
        rows[key] = (short + float(parts[2]), total + float(parts[4]))
    return rows


def parse_composition(html: str) -> set[str]:
    """Les symboles du premier tableau de la page de la liste."""
    import pandas as pd

    table = pd.read_html(io.StringIO(html))[0]
    return {str(s).strip() for s in table["Symbol"]}


def parse_changes(html: str) -> list[dict[str, str | None]]:
    """Les entrées et sorties datées : ``{"date", "added", "removed"}``."""
    import pandas as pd

    table = next(
        t for t in pd.read_html(io.StringIO(html))
        if isinstance(t.columns, pd.MultiIndex) and "Added" in t.columns.get_level_values(0)
    )

    def cell(row: Any, *key: str) -> str | None:
        value = row[key]
        return None if pd.isna(value) else str(value).strip()

    stamp = next(c for c in table.columns if "Date" in c[0])
    return [
        {
            "date": pd.to_datetime(row[stamp]).date().isoformat(),
            "added": cell(row, "Added", "Ticker"),
            "removed": cell(row, "Removed", "Ticker"),
        }
        for _, row in table.iterrows()
    ]


def members_on(day: str, current: Iterable[str], changes: Iterable[Mapping[str, Any]]) -> set[str]:
    """La composition d'une séance : celle de la page, changements postérieurs défaits.

    Un changement daté du jour même est APPLIQUÉ (il prend effet à
    l'ouverture) : mesuré au rééquilibrage du 21/12/2026, `LNG` et `ROIV` ont
    leur ligne FINRA et leur clôture ce jour-là.
    """
    members = set(current)
    for change in sorted(changes, key=lambda c: c["date"], reverse=True):
        if change["date"] <= day:
            break
        if change["added"]:
            members.discard(change["added"])
        if change["removed"]:
            members.add(change["removed"])
    return members


def unadjusted(closes: Any, splits: Any) -> Any:
    """Défait les divisions postérieures à chaque séance (séries pandas indexées par date)."""
    import pandas as pd

    factor = pd.Series(1.0, index=closes.index)
    for stamp, ratio in splits[splits > 0].items():
        factor[factor.index < stamp] *= ratio
    return closes * factor


def compute_session(
    rows: Mapping[str, tuple[float, float]],
    closes: Mapping[str, float],
    members: Iterable[str],
) -> dict[str, Any]:
    """La part d'une séance, sa couverture, et les titres manquants NOMMÉS.

    ``rows`` est indexé par ``finra_key``, ``closes`` par le symbole de la
    liste. Un titre sans ligne FINRA et un titre sans clôture sont tenus à
    part : les deux pannes n'ont ni la même cause ni le même remède.
    """
    members = sorted(set(members))
    short = total = 0.0
    missing_finra: list[str] = []
    missing_close: list[str] = []
    for symbol in members:
        row = rows.get(finra_key(symbol))
        close = closes.get(symbol)
        if row is None:
            missing_finra.append(symbol)
        if close is None:
            missing_close.append(symbol)
        if row is None or close is None:
            continue
        short += row[0] * close
        total += row[1] * close
    missing = set(missing_finra) | set(missing_close)
    covered = len(members) - len(missing)
    coverage = covered / len(members) if members else 0.0
    value: float | None = short / total if total > 0 else None
    reason: str | None = None if value is not None else NULL_NO_DOLLAR_VOLUME
    if coverage < COVERAGE_THRESHOLD:
        value, reason = None, NULL_LOW_COVERAGE
    return {
        "value": value,
        "null_reason": reason,
        "members": len(members),
        "covered": covered,
        "coverage": coverage,
        "missing_finra": missing_finra,
        "missing_close": missing_close,
        "short_dollar_volume": short if total > 0 else None,
        "total_dollar_volume": total if total > 0 else None,
    }
