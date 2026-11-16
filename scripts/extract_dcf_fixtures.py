"""Fige les entrées RÉELLES du chantier coût du capital / DCF.

    python -m scripts.extract_dcf_fixtures

Écrit `tests/fixtures/dcf/inputs.json` : pour chaque titre du panel, le cours
courant, la devise de cotation, le plan de splits et le bloc de régression du
bêta ; plus les taux FRED du jour. Les rejouer **fait bouger les nombres
attendus** de `tests/test_dcf.py`, et c'est voulu : un nombre attendu qui ne
bouge pas quand la donnée bouge ne teste rien.

Ce que ce script NE capture PAS, et pourquoi
--------------------------------------------
Les companyfacts. Le panel réutilise ceux qui sont déjà figés —
`tests/fixtures/xbrl/{AAPL,EOG,RIO,SAP}.json` et
`tests/fixtures/quality/JPM.json` — parce que ce sont les MÊMES séries que
lisent `/fundamentals/long` et `/quality`, et qu'en garder deux copies les
ferait diverger un jour sans qu'aucun test ne casse. Aucun appel SEC ici,
donc, et aucune consommation de `SEC_LIMITER`.

Chaque émetteur du panel protège une décision nommée
----------------------------------------------------
| titre | ce qu'il protège |
|---|---|
| AAPL | le cas complet : us-gaap, USD, 10-K domestique, WACC et DCF servis de bout en bout |
| EOG  | second cas complet, capex lourd — le scénario bas doit rester calculable |
| RIO  | DEUX refus distincts chez un même émetteur : pas de charge d'intérêts (IFRS `FinanceCosts` écarté à la source) et un nombre d'actions d'ADR 20-F |
| SAP  | la branche EURO du taux sans risque (Bund, Bundesbank quotidien depuis R11-1b) ET la devise de cotation ≠ devise de présentation |
| JPM  | bilan non classé : `not_applicable`, jamais un chiffre |

Le taux FRED passe par l'EXPORT PUBLIC
--------------------------------------
`https://fred.stlouisfed.org/graph/fredgraph.csv?id=...`, qui ne demande pas de
clé. Une fixture qui exigerait `FRED_API_KEY` se périmerait le jour où la clé
manque — c'est la même règle que l'extraction XBRL sans réseau.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import logging
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.cache import Cache
from app.config import SEC_EDGAR_USER_AGENT
from app.services import dcf, valuation
from app.services.bundesbank import BundesbankClient
from app.services.edgar import EDGARService
from app.services.risk import RiskService
from app.services.yfinance_service import YFinanceService
from scripts.extract_xbrl_fixtures import reduce_facts

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("extract_dcf_fixtures")

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "dcf"
PANEL: tuple[str, ...] = ("AAPL", "EOG", "RIO", "SAP", "JPM")
EOG_CIK = 821189
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"


def fred_latest(series_id: str) -> dict[str, Any] | None:
    """Dernière observation VALIDE de l'export public FRED (les '.' sont des trous)."""
    response = httpx.get(FRED_CSV.format(series_id=series_id), timeout=60.0)
    response.raise_for_status()
    rows = list(csv.reader(io.StringIO(response.text)))
    for row in reversed(rows[1:]):
        if len(row) < 2:
            continue
        try:
            value = float(row[1])
        except ValueError:
            continue
        return {"value": value, "date": row[0]}
    return None


async def collect() -> dict[str, Any]:
    # `Cache()` non connecté est déjà un no-op : une extraction lit la source,
    # jamais un reste de cache.
    cache = Cache()
    yfsvc = YFinanceService(cache)
    risk = RiskService(cache, yfsvc, None)
    out: dict[str, Any] = {
        "_fixture": {
            "source": "yfinance + export public FRED",
            "extracted_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
            "script": "python -m scripts.extract_dcf_fixtures",
            "companyfacts": "réutilisés depuis tests/fixtures/{xbrl,quality}/",
        },
        "rates": {},
        "symbols": {},
    }

    series_ids = [spec["series_id"] for spec in dcf.RISK_FREE_BY_CURRENCY.values()
                  if spec["provider"] == "fred"]
    series_ids += [ref["series_id"] for ref in dcf.COST_OF_DEBT_REFERENCES.values()]
    for series_id in series_ids:
        observed = fred_latest(series_id)
        logger.info("FRED %s -> %s", series_id, observed)
        if observed:
            out["rates"][series_id] = observed
    # R11-1b : la série EUR vient de la Bundesbank, par le chemin de la route.
    bundesbank = BundesbankClient(cache)
    try:
        eur = await valuation.load_rates("EUR", None, bundesbank)
    finally:
        await bundesbank.close()
    logger.info("Bundesbank EUR -> %s", eur)
    out["rates"].update(eur)

    for symbol in PANEL:
        entry: dict[str, Any] = {}
        try:
            quote = await yfsvc.get_quote_snapshot(symbol)
            splits = await yfsvc.get_splits(symbol)
            entry["quote"] = {
                k: (quote or {}).get(k)
                for k in ("regularMarketPrice", "currency", "regularMarketTime",
                          "exchangeTimezoneName", "marketState")
            }
            entry["splits"] = {str(k)[:10]: float(v) for k, v in (splits or {}).items()}
        except Exception as e:  # noqa: BLE001
            logger.warning("%s : cours indisponible (%s)", symbol, e)
            entry["quote"] = None
            entry["splits"] = {}
        try:
            metrics = await risk.compute_ticker_risk_metrics(symbol)
            regression = (metrics or {}).get("regression") or {}
            entry["regression"] = {
                "daily": regression.get("daily"),
                "weekly_beta": ((regression.get("weekly") or {}).get("beta") or {}).get("value"),
                "unavailable_reason": regression.get("unavailable_reason"),
            }
            entry["benchmark"] = metrics.get("benchmark")
        except Exception as e:  # noqa: BLE001
            logger.warning("%s : bêta indisponible (%s)", symbol, e)
            entry["regression"] = None
            entry["benchmark"] = None
        logger.info(
            "%s : cours %s %s, bêta %s",
            symbol,
            (entry.get("quote") or {}).get("regularMarketPrice"),
            (entry.get("quote") or {}).get("currency"),
            (((entry.get("regression") or {}).get("daily") or {}).get("beta") or {}).get("value"),
        )
        out["symbols"][symbol] = entry

    await yfsvc.close()
    return out


async def capture_eog_companyfacts(archive: Path | None = None) -> None:
    """Les companyfacts complets d'EOG — depuis l'archive locale si elle est là.

    `--archive companyfacts.zip` lit le bulk déjà téléchargé, comme
    `scripts/extract_xbrl_fixtures`, et ne touche PAS au réseau : c'est le
    chemin à prendre quand seul le XBRL change (une chaîne de concepts), parce
    que rafraîchir le cours et les taux du même coup mélangerait deux causes
    dans un seul diff de fixture. Sans `--archive`, une requête SEC.

    `tests/fixtures/xbrl/EOG.json` existe déjà mais il est réduit au seul
    concept `interest_expense` (son `FOCUS` dans `extract_xbrl_fixtures`), ce
    qui suffit à la décision qu'il protège là-bas et pas à un DCF, qui a besoin
    du résultat opérationnel, du capex, de la dette et de la trésorerie.
    L'élargir chez lui ferait grossir une fixture pour un besoin qui n'est pas
    le sien ; on en prend donc une seconde, complète, ici.

    Une requête, via `SEC_LIMITER` comme tout appel sortant vers la SEC.
    `SEC_EDGAR_USER_AGENT` absent → on saute, et la fixture existante reste.
    """
    if archive is not None:
        with zipfile.ZipFile(archive) as zf:
            facts = json.loads(zf.read(f"CIK{EOG_CIK:010d}.json"))
        origin = "SEC companyfacts.zip (réduit aux tags des concepts)"
    else:
        if not SEC_EDGAR_USER_AGENT:
            logger.warning(
                "SEC_EDGAR_USER_AGENT absent : companyfacts EOG non rafraîchis"
            )
            return
        edgar = EDGARService(SEC_EDGAR_USER_AGENT, Cache())
        try:
            facts = await edgar.get_company_facts("EOG")
        finally:
            await edgar.close()
        origin = "SEC companyfacts (réduit aux tags des concepts)"
    payload = reduce_facts(facts)
    payload["_fixture"] = {
        "symbol": "EOG",
        "concepts": "all",
        "source": origin,
        "extracted_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
        "script": "python -m scripts.extract_dcf_fixtures",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / "EOG.json"
    target.write_text(
        json.dumps(payload, separators=(",", ":")), encoding="utf-8"
    )
    logger.info("écrit : %s (%d octets)", target, target.stat().st_size)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fixtures du DCF inversé")
    parser.add_argument(
        "--archive", type=Path, default=None,
        help="bulk companyfacts.zip local : évite l'appel SEC",
    )
    parser.add_argument(
        "--facts-only", action="store_true",
        help="ne rafraîchit que les companyfacts (aucun appel cours/taux)",
    )
    args = parser.parse_args()
    asyncio.run(capture_eog_companyfacts(args.archive))
    if args.facts_only:
        return 0
    payload = asyncio.run(collect())
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / "inputs.json"
    target.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    logger.info("écrit : %s (%d octets, %s)", target, target.stat().st_size, date.today())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
