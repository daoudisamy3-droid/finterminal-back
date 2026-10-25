"""Assemblage de la courbe euro — le réseau, pas la logique.

Même partage que `quality.py` / `quality_scores.py` : `euro_curve.py` est de la
logique pure et testée sans réseau, ce module charge les séries et les lui
passe. Il existe parce que **deux fournisseurs** sont en jeu — la BCE pour le
composite zone euro, la Bundesbank pour le Bund — et qu'aucun des deux clients
n'a de raison de connaître l'autre.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any, Protocol

from app.services import euro_curve as ec

logger = logging.getLogger(__name__)

# Fenêtre chargée : 13 mois plus une marge de séances.
#
# `1y_ago` est servi, donc la fenêtre doit contenir la séance d'il y a un an
# **et** de quoi reculer jusqu'à la dernière séance antérieure si cette date
# tombe un week-end ou une fête TARGET (13 jours ouvrés manquants mesurés sur
# deux ans). Une fenêtre de 12 mois juste rendrait `1y_ago` en
# `no_observation_before_target` par construction, ce qui est le genre de trou
# qui se lit comme une panne de source.
_WINDOW_DAYS = 400


class CurveSeriesSource(Protocol):
    async def get_curve_series_history(
        self, full_key: str, start: date, end: date
    ) -> list[tuple[date, float]] | None: ...


class BundSource(Protocol):
    async def get_bund_10y_history(
        self, start: date, end: date
    ) -> list[tuple[date, float]] | None: ...


async def fetch_euro_curve(
    ecb: CurveSeriesSource,
    bundesbank: BundSource | None,
    requested: date | None = None,
) -> dict[str, Any] | None:
    """Charge les 22 séries de courbe et le Bund, puis assemble.

    **Un Bund muet n'emporte pas la courbe** : c'est un objet de plus dans le
    payload, pas une dépendance du composite. Il sort alors à `null` avec sa
    raison, comme toute donnée absente du dépôt.
    """
    end = requested or date.today()
    start = end - timedelta(days=_WINDOW_DAYS)

    keys = ec.curve_series_keys()
    ordered = list(keys.items())
    tasks = [
        ecb.get_curve_series_history(full_key, start, end)
        for _, full_key in ordered
    ]
    if bundesbank is not None:
        tasks.append(bundesbank.get_bund_10y_history(start, end))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    histories: dict[str, dict[str, list[tuple[date, float]]]] = {
        variant: {} for variant in ec.RATING_VARIANTS
    }
    for ((variant, tenor), _), result in zip(ordered, results):
        if isinstance(result, BaseException) or not result:
            if isinstance(result, BaseException):
                logger.warning(
                    "courbe euro %s/%s : %s", variant, tenor, result
                )
            continue
        histories[variant][tenor] = result

    bund: list[tuple[date, float]] | None = None
    if bundesbank is not None:
        tail = results[-1]
        if isinstance(tail, BaseException):
            logger.warning("bund 10 ans indisponible : %s", tail)
        elif tail:
            bund = tail  # type: ignore[assignment]

    return ec.build_euro_curve(histories, bund=bund, requested=requested)
