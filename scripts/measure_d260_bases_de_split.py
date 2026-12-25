"""D260 — les exercices dont les deux dépôts encadrent une division d'actions.

Rejouable. **Lit la SEC (par `SEC_LIMITER`) et les splits chez yfinance**, puis
fait tourner le calcul SERVI sur ces données réelles : on ne compare pas un
correctif à une idée du correctif.

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d260_bases_de_split
"""

from __future__ import annotations

import asyncio
from typing import Any

TITRES = ("AAPL", "NVDA", "AMZN", "GOOGL")


async def mesure(symbole: str) -> None:
    from app import config
    from app.cache import Cache
    from app.services.edgar import EDGARService
    from app.services.relative_valuation import (
        normalise_market,
        shares_concept_served,
        shareholder_year,
    )
    from app.services.quality_scores import _Series
    from app.services import relative_value
    from app.services.yfinance_service import YFinanceService

    cache = Cache()
    edgar = EDGARService(config.SEC_EDGAR_USER_AGENT, cache)
    yf = YFinanceService(cache)
    try:
        # Le MÊME chargeur que la route : un second finirait par diverger.
        payload, marche = await relative_value._load_inputs(symbole, edgar, yf)
    finally:
        await edgar.close()
        await yf.close()

    data = payload.get("data") or payload
    series = _Series(data)
    # Le concept de la DILUTION (`shares_concept` du payload), pas celui de la
    # capitalisation : les deux séries portent le défaut, à des exercices
    # DIFFÉRENTS, parce que leurs dépôts ne sont pas les mêmes.
    concept, _ = shares_concept_served(series)
    marche = normalise_market(marche)
    splits = marche.get("splits")

    annees = sorted(
        {p["year"] for p in (data.get("concepts", {}).get(concept, {}).get("series") or [])}
    )
    print(f"=== {symbole} — concept {concept}, {len(splits or [])} division(s) connue(s) ===")
    print(f"{'exercice':>9}{'facteur':>9}{'variation %':>14}  sens")
    touches = []
    for an in annees:
        if an - 1 not in annees:
            continue
        actions = shareholder_year(
            series, an, concept, None, None, splits=splits
        )["shares"]
        facteur = actions["split_factor_between_filings"]
        if facteur not in (None, 1.0):
            touches.append((an, facteur))
        variation = actions["change_pct"]
        print(
            "%9d%9s%14s  %s"
            % (
                an,
                "—" if facteur is None else f"{facteur:g}",
                "—" if variation is None else f"{variation:+.2f}",
                actions["direction"] or (actions["change_unavailable_reason"] or "—"),
            )
        )
    print(f"  exercices redressés : {touches or 'aucun'}")
    print()


async def main() -> None:
    # Un titre à la fois : deux lecteurs SEC en parallèle sortiraient du budget
    # de débit, et la règle du dépôt l'interdit.
    for symbole in TITRES:
        await mesure(symbole)


if __name__ == "__main__":
    asyncio.run(main())
