"""Fige les états annuels yfinance d'un panel hors US en fixtures de test.

    python -m scripts.extract_yf_fundamentals_fixtures

Écrit un fichier par cotation dans `tests/fixtures/yf_fundamentals/`, sous la
forme exacte que `YFinanceService.get_financials` / `get_balance_sheet` /
`get_cashflow` servent (`{libellé de ligne: {date: valeur}}`) plus l'extrait de
`.info` que le normalizer lit. Aucun test ne touche le réseau : ces fichiers
sont la SEULE entrée de `tests/test_yf_fundamentals.py`.

Le panel est choisi pour couvrir les quatre relations de devise mesurées et les
deux formes de bilan :

| cotation    | cotation / publication | pourquoi elle est là                  |
|-------------|------------------------|---------------------------------------|
| `AIXA.DE`   | EUR / EUR (`same`)     | le cas simple, bilan classé           |
| `RIO.L`     | GBp / USD (`fx_needed`)| deux devises distinctes               |
| `TSCO.L`    | GBp / GBP (`minor_unit`)| même devise, autre unité — facteur 100 |
| `8306.T`    | JPY / JPY (`same`)     | banque, bilan NON classé              |
| `7203.T`    | JPY / JPY (`same`)     | exercice clos au 31 mars              |
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import yfinance as yf

logger = logging.getLogger("extract_yf_fundamentals_fixtures")

SYMBOLS = ("AIXA.DE", "RIO.L", "TSCO.L", "8306.T", "7203.T")

#: Les seules clés de `.info` que `yf_fundamentals` lit. On n'en fige pas une
#: de plus : une fixture qui porte 170 clés invite à en consommer une nouvelle
#: sans mesure.
INFO_KEYS = ("currency", "financialCurrency", "longName", "shortName")

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "yf_fundamentals"


def _frame(df: Any) -> dict[str, dict[str, Any]]:
    """DataFrame → `{ligne: {date: valeur}}`, `NaN` retirés, dates tronquées.

    Même forme que `yfinance_service._df_to_dict`, aux `NaN` près : un `NaN`
    ne survit pas à JSON, et le normalizer les traite déjà comme des trous.
    """
    if df is None or getattr(df, "empty", True):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for label in df.index:
        row: dict[str, Any] = {}
        for column in df.columns:
            value = df.loc[label, column]
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            if value != value:  # NaN
                continue
            row[str(column)[:10]] = value
        if row:
            out[str(label)] = row
    return out


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    for symbol in SYMBOLS:
        ticker = yf.Ticker(symbol)
        payload = {
            "symbol": symbol,
            "info": {k: ticker.get_info().get(k) for k in INFO_KEYS},
            "income": _frame(ticker.income_stmt),
            "balance": _frame(ticker.balance_sheet),
            "cashflow": _frame(ticker.cashflow),
        }
        path = OUT / f"{symbol}.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True),
            encoding="utf-8",
        )
        logger.info(
            "%s : %d lignes de résultat, %d de bilan, %d de flux -> %s",
            symbol,
            len(payload["income"]),
            len(payload["balance"]),
            len(payload["cashflow"]),
            path.name,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
