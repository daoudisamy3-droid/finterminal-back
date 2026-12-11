"""D150, Phase 0 : en séance, le portefeuille du jour comparé à l'indice de la veille.

    python -m scripts.measure_benchmark_en_seance    # rejoue sur le gel, hors réseau

Gel : `docs/phase0/benchmark-en-seance.json`, champs recopiés du MCP. Critères
fixés avant la lecture jugée (`docs/phase0/benchmark-en-seance.md`) ; code de
sortie 1 si l'un tombe, 3 si le gel manque.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd

FREEZE = Path("docs/phase0/benchmark-en-seance.json")
MAX_GAP_MINUTES = 30
MIN_EUR = 1.0


def stamp(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def main() -> int:
    if not FREEZE.exists():
        print("gel absent")
        return 3
    gel = json.loads(FREEZE.read_text(encoding="utf-8"))
    served, quote = gel["benchmark"], gel["quote_isdw"]
    day = date.fromisoformat(served["valuation_date"])
    close = xcals.get_calendar("XLON").session_close(pd.Timestamp(day)).to_pydatetime()
    read_at, priced_at = stamp(gel["read_at"]), stamp(quote["priced_at"])

    ok1 = read_at < close and date.fromisoformat(served["last_price_date"]) < day
    print(f"C1  lu a {read_at:%H:%M} UTC, cloche XLON {close:%H:%M} ;"
          f" cours servi du {served['last_price_date']} pour le {day}")

    oldest = min(
        at for at in map(stamp, gel["summary_lines_priced_at"].values()) if at.date() == day
    )
    gap = abs((oldest - priced_at).total_seconds()) / 60
    ok2 = (
        quote["price_source"] == "regularMarketPrice"
        and priced_at.date() == day
        and gap <= MAX_GAP_MINUTES
    )
    print(f"C2  cotation {quote['price']} a {priced_at:%H:%M} ; plus ancienne ligne"
          f" {oldest:%H:%M} ; ecart {gap:.1f} min")

    # Le change de la valeur terminale est relu dans le payload : parts x cours / valeur.
    rate = served["units"] * served["last_price_native"] / served["final_value_eur"]
    value = served["units"] * quote["price"] / rate
    delta = served["portfolio_final_value_eur"] - value
    ok3 = abs(delta - served["delta_value_eur"]) >= MIN_EUR
    print(f"C3  ecart servi {served['delta_value_eur']:.2f} EUR ; au cours du jour {delta:.2f} EUR"
          f" (indice {value:.2f} EUR)")

    verdicts = {"C1": ok1, "C2": ok2, "C3": ok3}
    print(" ; ".join(f"{k} {'tient' if v else 'tombe'}" for k, v in verdicts.items()))
    return 0 if all(verdicts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
