"""D223 : les coupons de Yahoo sont-ils DÉJÀ ajustés des divisions ? Rejouable.

    python -m scripts.measure_dividende_ajuste PIPR BKNG KLAC

Pour chaque titre : ses divisions, ses six derniers coupons tels que Yahoo les
sert, et le rapport entre le dernier coupon d'avant la dernière division et le
premier d'après. Un rapport proche de 1 (et non du facteur de division) dit que
Yahoo a déjà ramené l'historique dans la base d'aujourd'hui.

Sort en 3 sans rien écrire si Yahoo ne répond pas pour un titre.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "dividende-ajuste.json"


def probe(symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    splits = ticker.splits
    coupons = ticker.dividends
    if coupons is None or len(coupons) == 0:
        raise RuntimeError(f"{symbol}: aucun coupon servi")
    last_split = splits.index[-1] if len(splits) else None
    ratio = None
    if last_split is not None:
        before = coupons[coupons.index < last_split]
        after = coupons[coupons.index >= last_split]
        if len(before) and len(after):
            ratio = round(float(after.iloc[0] / before.iloc[-1]), 4)
    return {
        "splits": [(str(i.date()), float(v)) for i, v in splits.tail(2).items()],
        "coupons": [(str(i.date()), round(float(v), 4)) for i, v in coupons.tail(6).items()],
        "rapport_apres_sur_avant": ratio,
    }


def main(symbols: list[str]) -> int:
    result = {}
    for symbol in symbols:
        try:
            result[symbol] = probe(symbol)
        except Exception as exc:  # noqa: BLE001 - le réseau du poste peut tomber
            sys.stdout.write(f"{symbol}: illisible ({type(exc).__name__})\n")
            return 3
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for symbol, row in result.items():
        sys.stdout.write(f"{symbol}: rapport apres/avant = {row['rapport_apres_sur_avant']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["PIPR", "BKNG"]))
