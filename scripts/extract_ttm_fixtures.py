"""Fige les cadres TTM, intermédiaires et annuels de yfinance en fixtures de test.

    python -m scripts.extract_ttm_fixtures

Écrit un fichier par cotation dans `tests/fixtures/yf_ttm/`, sous la forme exacte
que `YFinanceService` sert (`{libellé de ligne: {date: valeur}}`) plus l'extrait
de `.info` que le normalizer lit. Aucun test ne touche le réseau : ces fichiers
sont la SEULE entrée de `tests/test_yf_ttm.py`.

Le panel est choisi pour couvrir **les six états de fenêtre** que
`scripts/measure_ttm_non_us.py` a mesurés le 2026-10-04, **les deux refus**, et
**trois des quatre relations de devise** — pas pour faire nombre :

| cotation    | devise cotation / publication | ce qu'elle couvre                    |
|-------------|-------------------------------|--------------------------------------|
| `RIO.L`     | GBp / USD (`fx_needed`)       | aucun intérim : la fenêtre est INVÉRIFIABLE — et c'est la cotation qui JUSTIFIAIT la case |
| `AAPL`      | USD / USD (`same`)            | fenêtre PROUVÉE sur les quatre postes, contrôle US |
| `TSCO.L`    | GBp / GBP (`minor_unit`)      | aucun intérim ET TTM égal à l'exercice clos |
| `AIXA.DE`   | EUR / EUR (`same`)            | trou dans la grille (le trimestre au 2025-09-30 manque) |
| `EOG`       | USD / USD (`same`)            | intérims en retard : le TTM est plus frais qu'eux |
| `ASML.AS`   | EUR / EUR (`same`)            | la SEULE somme divergente du panel mesuré (résultat net) |
| `IBE.MC`    | EUR / EUR (`same`)            | cadre `ttm_cashflow` VIDE alors que le résultat répond |
| `VOXR.DE`   | — / —                         | la source ne sert RIEN : le refus 404 |
| `SPY`       | USD / —                       | un ETF : aucun état, le même refus par un autre chemin |

**Les fixtures ne sont pas rafraîchies à chaque exécution de la suite.** Elles
datent du jour de leur extraction et les tests raisonnent sur ce jour-là : un
arrêté TTM au 2026-06-30 n'est pas une vérité éternelle, c'est une mesure datée.
"""

from __future__ import annotations

import json
import logging
import warnings
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore")

import yfinance as yf  # noqa: E402
from curl_cffi import requests as curl_requests  # noqa: E402

logger = logging.getLogger("extract_ttm_fixtures")

SYMBOLS = (
    "RIO.L",
    "AAPL",
    "TSCO.L",
    "AIXA.DE",
    "EOG",
    "ASML.AS",
    "IBE.MC",
    "VOXR.DE",
    "SPY",
)

#: Les seules clés de `.info` que `yf_ttm` lit. On n'en fige pas une de plus :
#: une fixture qui porte 170 clés invite à en consommer une nouvelle sans mesure.
INFO_KEYS = ("currency", "financialCurrency", "longName", "shortName")

#: Les six cadres dont le normalizer a besoin, et le nom sous lequel la fixture
#: les porte. Les quatre derniers ne servent qu'à VÉRIFIER la fenêtre de douze
#: mois : sans eux, le TTM serait servi sans sa preuve.
FRAMES: dict[str, str] = {
    "ttm_income": "ttm_income_stmt",
    "ttm_cashflow": "ttm_cashflow",
    "quarterly_income": "quarterly_income_stmt",
    "quarterly_cashflow": "quarterly_cashflow",
    "annual_income": "income_stmt",
    "annual_cashflow": "cashflow",
}

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "yf_ttm"


def _frame(df: Any) -> dict[str, dict[str, Any]]:
    """DataFrame -> `{ligne: {date: valeur}}`, `NaN` retirés, dates tronquées.

    Même frontière pandas que `_df_to_dict` du service : un `NaN` est un TROU,
    et un trou ne se fige pas en `null` — il n'entre pas dans la fixture.
    """
    out: dict[str, dict[str, Any]] = {}
    if df is None or getattr(df, "empty", True):
        return out
    for label in df.index:
        cells: dict[str, Any] = {}
        for column in df.columns:
            raw = df.loc[label, column]
            try:
                value = float(raw)
            except (TypeError, ValueError):
                continue
            if value != value:  # NaN
                continue
            cells[str(column)[:10]] = value
        if cells:
            out[str(label)] = cells
    return out


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    session = curl_requests.Session(impersonate="chrome124")
    try:
        for symbol in SYMBOLS:
            ticker = yf.Ticker(symbol, session=session)
            payload: dict[str, Any] = {"symbol": symbol}
            for key, attr in FRAMES.items():
                try:
                    payload[key] = _frame(getattr(ticker, attr))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("%s / %s : %s", symbol, attr, exc)
                    payload[key] = {}
            try:
                info = ticker.info or {}
            except Exception as exc:  # noqa: BLE001
                logger.warning("%s / info : %s", symbol, exc)
                info = {}
            payload["info"] = {k: info.get(k) for k in INFO_KEYS}
            target = OUT / f"{symbol}.json"
            target.write_text(
                json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True),
                encoding="utf-8",
            )
            logger.info(
                "%s : %d lignes TTM résultat, %d lignes TTM flux -> %s",
                symbol,
                len(payload["ttm_income"]),
                len(payload["ttm_cashflow"]),
                target.name,
            )
    finally:
        try:
            session.close()
        except Exception:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
