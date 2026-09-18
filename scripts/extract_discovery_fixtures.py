"""Fige les fixtures RÉELLES du chantier découverte — secteurs, recherche, multpl.

Dixième famille de `scripts/extract_*_fixtures.py`, même doctrine : **les
fixtures sont réelles et figées par un script, jamais synthétiques ni
mockées.** Les ré-extraire fait bouger les nombres attendus de
`tests/test_sectors_discovery.py`, et c'est voulu — un nombre attendu qui ne
bouge pas quand la donnée bouge ne teste rien.

Chaque fixture protège une DÉCISION nommée, et c'est le critère d'entrée :

| fixture | décision protégée |
|---|---|
| `sector_technology.json` | trois poids homonymes ; `rating` et `research_reports` retirés ; somme des poids d'industries à 1 |
| `industry_semiconductors.json` | colonnes à espace initiale (`' last price'`) ; ratios et non pourcentages |
| `search_*.json` | l'ADR passe avant la cotation principale ; le groupement par société ; `AIXA.DE` trouvé alors qu'il est absent d'`universe` |
| `lookup_rio.json` | les cinq champs de prix retirés ; `RIOT` au deuxième rang d'un classement par PRÉFIXE |
| `multpl_*.html` | `&#x2002;` lu comme `2002` ; la première ligne hors série ; deux conventions de date ; `<abbr title="Estimate">` |

Usage : `python -m scripts.extract_discovery_fixtures`
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import yfinance as yf
from curl_cffi import requests as curl_requests

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "discovery"


def _df(df):
    if df is None:
        return None
    try:
        if hasattr(df, "empty") and df.empty:
            return []
        return json.loads(df.reset_index().to_json(orient="records"))
    except Exception:
        return None


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    session = curl_requests.Session(impersonate="chrome")

    sector = yf.Sector("technology", session=session)
    (FIXTURES / "sector_technology.json").write_text(
        json.dumps(
            {
                "key": "technology",
                "name": sector.name,
                "symbol": sector.symbol,
                "overview": sector.overview,
                "top_companies": _df(sector.top_companies),
                "industries": _df(sector.industries),
                "top_etfs": sector.top_etfs,
                "top_mutual_funds": sector.top_mutual_funds,
            },
            indent=1, ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    industry = yf.Industry("semiconductors", session=session)
    (FIXTURES / "industry_semiconductors.json").write_text(
        json.dumps(
            {
                "key": "semiconductors",
                "name": industry.name,
                "sector_key": industry.sector_key,
                "sector_name": industry.sector_name,
                "symbol": industry.symbol,
                "overview": industry.overview,
                "top_companies": _df(industry.top_companies),
                "top_performing_companies": _df(industry.top_performing_companies),
                "top_growth_companies": _df(industry.top_growth_companies),
            },
            indent=1, ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # Panel de recherche : un titre absent d'`universe` (AIXTRON), deux cas
    # d'ADR devant la cotation principale (Rio Tinto, Sanofi), un contrôle
    # négatif.
    for name, query in [
        ("aixtron", "AIXTRON"),
        ("rio_tinto", "Rio Tinto"),
        ("sanofi", "Sanofi"),
        ("santander", "Banco Santander"),
        ("apple", "Apple"),
        ("empty", "zzzzzz-not-a-company"),
    ]:
        search = yf.Search(
            query, max_results=8, news_count=0, lists_count=0,
            enable_fuzzy_query=False, session=session, raise_errors=False,
        )
        (FIXTURES / f"search_{name}.json").write_text(
            json.dumps({"query": query, "quotes": search.quotes}, indent=1,
                       ensure_ascii=False),
            encoding="utf-8",
        )

    (FIXTURES / "lookup_rio.json").write_text(
        json.dumps(
            {
                "query": "RIO",
                "rows": _df(
                    yf.Lookup("RIO", session=session, raise_errors=False).get_all(count=10)
                ),
            },
            indent=1, ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # multpl : le HTML BRUT, pas un extrait. Un extrait ne contiendrait plus le
    # `&#x2002;`, la ligne courante ni le `<abbr>` — c'est-à-dire exactement ce
    # que le parseur doit savoir traiter.
    with httpx.Client(timeout=30, follow_redirects=True,
                      headers={"User-Agent": "FinTerminal/1.0"}) as client:
        for name, path in [
            ("shiller_pe", "shiller-pe"),
            ("sp500_pe", "s-p-500-pe-ratio"),
            ("sp500_dividend_yield", "s-p-500-dividend-yield"),
        ]:
            r = client.get(f"https://www.multpl.com/{path}/table/by-month")
            (FIXTURES / f"multpl_{name}.html").write_text(r.text, encoding="utf-8")

    print(f"Fixtures écrites dans {FIXTURES}")


if __name__ == "__main__":
    main()
