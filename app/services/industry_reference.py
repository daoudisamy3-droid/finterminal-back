"""Références de secteur et de pays recopiées d'Aswath Damodaran (NYU Stern).

Coût du capital et marges du secteur d'une société, prime de risque de son pays.
Décision de Daoudi (`#1095`) : recopier, usage personnel, avec l'auteur, le
millésime, le fichier et le lien. Mesures : `docs/phase0/references-damodaran.md`.

**Rien n'est recalculé.** Le jeu est figé dans `app/data/` par
`scripts/measure_references_damodaran.py`, pour les raisons écrites sur
`dcf.EQUITY_RISK_PREMIUM` : une mise en page de classeur n'est pas un contrat, et
les secteurs ne paraissent qu'une fois par an.

**Le secteur est celui que l'AUTEUR donne à la société**, lu dans sa liste de
48 156 sociétés, jamais déduit de celui de Yahoo. Une société absente de sa
liste rend `null` et sa raison.
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

SOURCE = "damodaran"
AUTHOR = "Aswath Damodaran (NYU Stern)"
DATA_PAGE = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html"
USAGE_PAGE = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datahistory.html"

_PATH = Path(__file__).resolve().parent.parent / "data" / "references_damodaran.json"

# Secteurs : une publication par an, début janvier ; un mois de marge. Pays :
# janvier puis juillet (une mise à jour d'avril en 2026), même marge.
INDUSTRY_STALE_AFTER_DAYS = 400
COUNTRY_STALE_AFTER_DAYS = 215

# Mesuré sur les trois régions : pour les banques, l'auteur imprime une marge
# brute de 99,6 à 100 % et une marge opérationnelle de 0,0 à 0,4 % ; chez les
# courtiers, une opérationnelle de 0,0 à 0,9 % pour 7 à 15 % de nette. Des
# postes sans objet, pas des mesures.
_NO_GROSS = frozenset({"Bank (Money Center)", "Banks (Regional)"})
_NO_OPERATING = _NO_GROSS | {"Brokerage & Investment Banking"}

PERSONAL_ONLY_NOTE = (
    "Usage personnel de Daoudi (#1095). Ce marqueur n'est PAS un verrou : l'API n'a "
    "pas de comptes, et sa clé d'accès est lisible dans le site. À filtrer par "
    "compte le jour où un second compte existe."
)
MEANING = (
    "Moyennes de secteur publiées par l'auteur, en dollars américains : ni le coût du "
    "capital ni les marges de cette société. Le pays est celui que l'auteur donne à la "
    "société, pas ceux où elle fait ses ventes."
)


@lru_cache(maxsize=1)
def _data() -> dict[str, Any]:
    raw = json.loads(_PATH.read_text(encoding="utf-8"))
    by_symbol: dict[str, tuple[str, str, str]] = {}
    for key, symbols in raw["symbols"].items():
        industry, region, country = key.split("|")
        for symbol in symbols.split():
            by_symbol[symbol] = (industry, region, country)
    return {
        "regions": raw["regions"],
        "countries": raw["countries"],
        "companies_file": raw["companies_file"],
        "base_url": raw["base_url"],
        "read_on": raw["read_on"],
        "by_symbol": by_symbol,
        "by_name": frozenset(raw["symbols_by_name"]),
        "reassigned": frozenset(raw["symbols_reassigned"]),
    }


def _source(data: dict[str, Any], file: str, as_of: str, limit: int, today: date) -> dict[str, Any]:
    age = (today - date.fromisoformat(as_of)).days
    return {
        "author": AUTHOR,
        "as_of": as_of,
        "age_days": age,
        "stale": age > limit,
        "file": file,
        "url": data["base_url"] + file,
        "page": DATA_PAGE,
        "read_on": data["read_on"],
    }


def _margin(value: float, meaningful: bool) -> dict[str, Any]:
    if meaningful:
        return {"value": value, "reason": None}
    return {"value": None, "reason": "not_meaningful_for_this_industry"}


def _industry(data: dict[str, Any], name: str, region: str, today: date) -> dict[str, Any]:
    table = data["regions"][region]
    row = table["industries"][name]
    return {
        "name": name,
        "region": region,
        "firms": row["firms"],
        "currency": "USD",
        "cost_of_capital": row["cost_of_capital"],
        "cost_of_equity": row["cost_of_equity"],
        "margins": {
            "gross": _margin(row["gross_margin"], name not in _NO_GROSS),
            "operating": _margin(row["operating_margin"], name not in _NO_OPERATING),
            "net": _margin(row["net_margin"], True),
        },
        "sources": [
            _source(data, file, table["as_of"], INDUSTRY_STALE_AFTER_DAYS, today)
            for file in table["files"]
        ],
    }


def _country(data: dict[str, Any], name: str, today: date) -> dict[str, Any]:
    block = data["countries"]
    row = block["rows"].get(name)
    return {
        "name": name,
        "total_equity_risk_premium": row["total"] if row else None,
        "country_risk_premium": row["country"] if row else None,
        "default_spread": row["spread"] if row else None,
        "moodys_rating": row["rating"] if row else None,
        "mature_market_premium": block["mature_market_premium"],
        "unavailable_reason": None if row else "country_not_published",
        "source": _source(data, block["file"], block["as_of"], COUNTRY_STALE_AFTER_DAYS, today),
    }


def build(symbol: str, today: date) -> dict[str, Any]:
    """Les deux blocs d'un titre, ou `null` avec la raison du refus."""
    data = _data()
    key = symbol.upper()
    found = data["by_symbol"].get(key)
    reason = None
    if found is None:
        reason = (
            "symbol_holder_changed_since_author_list"
            if key in data["reassigned"] else "symbol_not_in_author_list"
        )
    return {
        "personal_only": True,
        "personal_only_enforced": False,
        "personal_only_note": PERSONAL_ONLY_NOTE,
        "meaning": MEANING,
        "usage_page": USAGE_PAGE,
        "industry": _industry(data, found[0], found[1], today) if found else None,
        "country": _country(data, found[2], today) if found else None,
        "matched_by": (
            None if found is None else "company_name" if key in data["by_name"] else "symbol"
        ),
        "classification_url": data["base_url"] + data["companies_file"],
        "unavailable_reason": reason,
    }
