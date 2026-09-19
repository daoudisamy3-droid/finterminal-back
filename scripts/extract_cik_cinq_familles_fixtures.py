"""Extraction des fixtures RÉELLES des familles `submissions` (CIK déclarant).

Chaque fixture protège une décision nommée — c'est la règle du dépôt : une
fixture qui ne protège pas une décision n'ajoute que du poids.

| fixture | décision protégée |
|---|---|
| `submissions_XOM_table.json` | 29 dépôts, **0** rapport annuel, **0** DEF 14A : le pré-filtre DOIT se déclencher, et `no_proxy_filed` est faux |
| `submissions_XOM_reporting.json` | 3 554 dépôts, 7 10-K, 6 DEF 14A : ce que la fusion apporte, et les **2 accessions communes** qu'il faut dédupliquer |
| `submissions_CLBK_table.json` | le dépôt le plus RÉCENT des deux côtés (2026-09-09) est ici : servir le seul CIK déclarant rendrait `/filings` plus ancien |
| `submissions_CLBK_reporting.json` | la fusion qui **dépasse** le plafond MCP de 200 Ko — le refus de transport est une propriété, pas un accident |
| `submissions_DMRC_table.json` | 3 blocs 13D/G courants : une SUBSTITUTION les perdrait, une FUSION les garde |
| `submissions_DMRC_reporting.json` | 16 DEF 14A et 14 10-K, 1 accession commune |
| `submissions_EOG_witness.json` | témoin : un émetteur normal, pré-filtre muet, **aucune** fusion, **aucun** appel de plus |
| `prefilter_census.json` | les 97 tickers du §7 : **0 faux positif** sur 82 émetteurs normaux, `JPM`/`BAC`/`GS` compris |

Les index sont figés **entiers**, volontairement. Les réduire ferait bouger
chacun des nombres que `tests/test_cik_cinq_familles.py` vérifie — lignes
fusionnées, alertes extraites, accessions dupliquées, octets servis — et un
nombre attendu qui ne bouge pas quand la donnée bouge ne teste rien.

Le recensement du pré-filtre ne garde que ce qui le décide (hauteur de
`recent`, pages supplémentaires, nombre de rapports annuels) : c'est la
mesure elle-même, pas un échantillon de dépôts.

Tout appel sortant passe par `SEC_LIMITER`.

Usage :

    python -m scripts.extract_cik_cinq_familles_fixtures

Ré-extraire fait bouger les nombres attendus de
`tests/test_cik_cinq_familles.py`. C'est voulu.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.config import SEC_EDGAR_DATA_URL, SEC_RATE_LIMIT_PER_SEC
from app.services import cik_resolution
from app.services.rate_limiter import RateLimiter

FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "cik_cinq_familles"
)

# (ticker, CIK de company_tickers.json, CIK déclarant retenu par la PR #124)
PAIRS: list[tuple[str, str, str]] = [
    ("XOM", "0002115436", "0000034088"),
    ("CLBK", "0002115119", "0001723596"),
    ("DMRC", "0002119322", "0001438231"),
]

# Témoin : un émetteur que la table résout bien. Il vérifie le coût nul.
WITNESS = ("EOG", "0000821189")

# Population du §7 de la Phase 0. Méga-capitalisations, gros déposants, 20-F et
# 40-F, la population B/C de la PR #124, deux véhicules sans 10-K.
CENSUS: list[str] = [
    "AAPL", "MSFT", "JPM", "BAC", "GS", "KO", "XOM", "CVX", "WMT", "T",
    "EOG", "NVDA", "TSLA", "META", "AMZN", "GOOGL", "BRK-B", "UNH", "JNJ", "PG",
    "HD", "MA", "V", "PFE", "MRK", "ABBV", "LLY", "CRM", "ORCL", "ADBE",
    "NFLX", "INTC", "AMD", "QCOM", "CSCO", "TXN", "AVGO", "MU", "AMAT", "LRCX",
    "RIO", "BHP", "TM", "SAP", "DEO", "SHOP", "SPOT", "SE", "BABA", "NIO",
    "F", "GM", "DAL", "UAL", "LUV", "BA", "LMT", "RTX", "GE", "HON",
    "CAT", "DE", "MMM", "UPS", "FDX", "NKE", "SBUX", "MCD", "TGT", "COST",
    "CLBK", "DMRC", "PLTR", "RDDT", "CRWD", "SMCI", "RIVN", "MNKD", "AKTS", "GORO",
    "NVRI", "RNA", "OP", "HYAC", "MTAL", "ELEV", "CBAT", "XPRO", "REAX", "DTSS",
    "TMDX", "VOXR", "ALKT", "PLD", "SPY", "AMC", "GME",
]


async def _submissions(
    client: httpx.AsyncClient, limiter: RateLimiter, cik: str
) -> dict[str, Any]:
    await limiter.acquire()
    response = await client.get(
        f"{SEC_EDGAR_DATA_URL}/submissions/CIK{str(cik).zfill(10)}.json"
    )
    response.raise_for_status()
    return response.json()


def _write(name: str, payload: dict[str, Any]) -> None:
    path = FIXTURES_DIR / name
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"  {name}  {path.stat().st_size:>9,} octets")


async def main() -> None:
    user_agent = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not user_agent:
        raise SystemExit("SEC_EDGAR_USER_AGENT est obligatoire (politique SEC).")

    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    limiter = RateLimiter(SEC_RATE_LIMIT_PER_SEC)
    captured = datetime.now(timezone.utc).date().isoformat()

    async with httpx.AsyncClient(
        headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
        timeout=60.0,
    ) as client:
        print("Index `submissions` des trois paires :")
        for ticker, mapped_cik, reporting_cik in PAIRS:
            mapped = await _submissions(client, limiter, mapped_cik)
            reporting = await _submissions(client, limiter, reporting_cik)

            # Contrôle : la fixture ne vaut que si elle porte bien la propriété
            # qu'elle prétend protéger.
            assert not cik_resolution.index_carries_annual_report(mapped), (
                f"{ticker}: le CIK de la table porte un rapport annuel — "
                "la paire n'est plus un cas de ce chantier"
            )
            assert cik_resolution.index_carries_annual_report(reporting), (
                f"{ticker}: le CIK déclarant n'en porte aucun"
            )
            _write(f"submissions_{ticker}_table.json", mapped)
            _write(f"submissions_{ticker}_reporting.json", reporting)

        print("Témoin (émetteur normal) :")
        witness_ticker, witness_cik = WITNESS
        witness = await _submissions(client, limiter, witness_cik)
        assert cik_resolution.index_carries_annual_report(witness), (
            f"{witness_ticker} doit rester un témoin : son index porte un "
            "rapport annuel, donc le pré-filtre reste muet"
        )
        _write(f"submissions_{witness_ticker}_witness.json", witness)

        print("Recensement du pré-filtre :")
        await limiter.acquire()
        table_response = await client.get(
            "https://www.sec.gov/files/company_tickers.json"
        )
        table_response.raise_for_status()
        table = {
            str(row["ticker"]).upper(): str(row["cik_str"]).zfill(10)
            for row in table_response.json().values()
        }

        rows: list[dict[str, Any]] = []
        for ticker in CENSUS:
            cik = table.get(ticker) or table.get(ticker.replace("-", "."))
            if cik is None:
                print(f"  {ticker}: absent de company_tickers.json, ignoré")
                continue
            index = await _submissions(client, limiter, cik)
            recent = ((index.get("filings") or {}).get("recent") or {})
            forms = list(recent.get("form") or [])
            rows.append(
                {
                    "ticker": ticker,
                    "cik": cik,
                    "name": index.get("name"),
                    "recent_rows": len(forms),
                    "extra_pages": len((index.get("filings") or {}).get("files") or []),
                    "annual_reports_in_recent": sum(
                        1
                        for form in forms
                        if str(form).strip().upper()
                        in cik_resolution.ANNUAL_REPORT_FORMS_IN_INDEX
                    ),
                    "prefilter_fires": not cik_resolution.index_carries_annual_report(
                        index
                    ),
                }
            )

        _write(
            "prefilter_census.json",
            {
                "captured": captured,
                "criterion": (
                    "aucune forme de rapport annuel (10-K, 10-KT, 20-F, 40-F, "
                    "/A compris) dans submissions.filings.recent"
                ),
                "rows": rows,
            },
        )


if __name__ == "__main__":
    asyncio.run(main())
