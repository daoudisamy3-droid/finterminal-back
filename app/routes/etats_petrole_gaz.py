"""Réserves de pétrole et de gaz des États — la photo de 2021 (R149-5d, lot P25).

- `GET /api/v1/macro/states/petroleum-gas/{country}` : un pays du panel (ISO3) ;
- `GET /api/v1/macro/states/petroleum-gas` : les 40 pays, de la plus grande
  réserve de pétrole à la plus petite (les pays sans valeur en fin de liste).

**Un jeu figé, pas un jeu qui vieillit.** Le Factbook de la CIA, seule source
libre joignable, est fermé depuis février 2026 : toutes les valeurs datent de
2021 (40 sur 40 portent « 2021 est. »). Chaque réponse porte donc `as_of: 2021`,
`frozen_at_source: true` et la mention de la fermeture ; il n'y a ni `stale`
ni `checked_on`, puisque rien ne se vérifie jamais. Un champ absent de la fiche
est `null` avec sa raison, jamais 0 ; `0` resterait une valeur publiée.

Aucun verdict : des réserves, leur année et leur source.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path

from app.services import etats_petrole_gaz

router = APIRouter(prefix="/api/v1/macro/states", tags=["macro"])

RULE = (
    "Photo de 2021 : le Factbook de la CIA est fermé depuis février 2026, aucune "
    "valeur ne sera plus jamais mise à jour. Pétrole en barils (champ « crude oil "
    "estimated reserves », estimations de tiers reprises par le Factbook), gaz en "
    "mètres cubes (champ « proven reserves »). Aucun recoupement par une seconde "
    "source. Un champ absent de la fiche est `null` : la Suisse n'a « rien » dans "
    "la fiche, ce qui ne dit pas qu'elle n'a pas de réserves. Additionner des pays "
    "est additionner des photos de 2021, pas une mesure du monde d'aujourd'hui."
)


def _frozen() -> dict[str, Any]:
    d = etats_petrole_gaz.dataset()
    return {
        "served_from": "static_file",
        "attribution": etats_petrole_gaz.ATTRIBUTION,
        "as_of": d["as_of"],
        "frozen_at_source": True,
        "frequency": "none",
        "units": d["units"],
        "source_closed": d["source"]["closed"],
        "source_closed_since": d["source"]["closed_since"],
        "licence": d["source"]["licence"],
        "copy": {
            "repo": d["source"]["repo"],
            "commit": d["source"]["commit"],
            "last_data_commit": d["source"]["last_data_commit"],
            "read_on": d["source"]["read_on"],
        },
        "rule": RULE,
    }


@router.get("/petroleum-gas/{country}")
async def state_petroleum_gas_country(
    country: Annotated[str, Path(pattern=r"^[A-Za-z]{3}$", description="ISO3 d'un pays du panel de 40.")],
) -> dict[str, Any]:
    """Réserves de pétrole et de gaz d'un pays (photo de 2021)."""
    code = country.upper()
    entry = etats_petrole_gaz.dataset()["countries"].get(code)
    if entry is None:
        raise HTTPException(404, f"{code} : pays hors du panel de 40 du Factbook figé.")
    return {"source": etats_petrole_gaz.SOURCE, "data": {**entry, **_frozen()}}


@router.get("/petroleum-gas")
async def state_petroleum_gas_compare() -> dict[str, Any]:
    """Les 40 pays, du plus grand au plus petit stock de pétrole."""
    countries = list(etats_petrole_gaz.dataset()["countries"].values())
    countries.sort(key=lambda c: (c["oil"]["value"] is None, -(c["oil"]["value"] or 0), c["iso3"]))
    return {
        "source": etats_petrole_gaz.SOURCE,
        "data": {
            **_frozen(),
            "countries_with_oil": sum(1 for c in countries if c["oil"]["value"] is not None),
            "countries_with_gas": sum(1 for c in countries if c["gas"]["value"] is not None),
            "countries": countries,
        },
    }
