"""D228-2 : la comparaison aux pairs sur douze mois, à côté de celle sur l'exercice.

    python -m scripts.measure_pairs_douze_mois --fetch   # archive SEC + Yahoo, gèle
    python -m scripts.measure_pairs_douze_mois           # relit le gel et juge

Passe par le VRAI `load_peer_block` ; seuls les comptes viennent de l'archive
(`mesures/companyfacts.zip`). Protocole : `docs/phase0/pairs-douze-mois.md`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import zipfile
from pathlib import Path
from typing import Any

ARCHIVE = Path("mesures/companyfacts.zip")
TICKERS = Path("mesures/company_tickers_exchange.json")
OUT = Path("docs/phase0/pairs-douze-mois.json")
SIGNS = "non_positive_"
LOADERS = 6

#: Pairs servis par la production le 2026-12-20 (`peers.peers_requested`).
PANEL = {
    "BSX": "BDX MMM SYK RMD DXCM WST GKOS SOLV BAX PEN",
    "ADBE": "NOW INTU CDNS SNPS SNOW CRM ADSK VEEV TWLO CRWD",
    "PODD": "GMED PEN BAX TFX SOLV HAE GKOS MMED MMSI ICUI",
    "NAVN": "ACIW AGYS ALRM AMPL APPF APPN ASAN AUR AVPT BILL",
    "RS": "RGLD CRS ATI STLD CDE AA HL NUE CLF CMC",
    "MPWR": "ADI ALAB CBRS CRDO ENTG FSLR GFS KLAC LSCC MCHP",
    "EOG": "OXY FANG DVN EQT EXE PR OVV APA RRC AR",
    "CRWD": "ORCL CRM SNOW SNPS CDNS NOW ADBE INTU ADSK VEEV",
    "GOOGL": "META ANGI CARG DASH DJT EVER GRND GRPN MAX MTCH",
    "NVDA": "AVGO MU AMD",
    "PFE": "VRTX ABT BMY MRK ABBV INSM JNJ ZTS UTHR ALNY",
    "KO": "PEP MNST KDP",
}


async def fetch() -> int:
    from app.cache import Cache
    from app.exceptions import OutOfCoverageError
    from app.services import relative_value, xbrl_facts, xbrl_ttm
    from app.services.yfinance_service import YFinanceService

    table = json.loads(TICKERS.read_text(encoding="utf-8"))
    cik_at, ticker_at = table["fields"].index("cik"), table["fields"].index("ticker")
    ciks = {row[ticker_at]: int(row[cik_at]) for row in table["data"]}

    class Memory(Cache):
        def __init__(self) -> None:
            super().__init__()
            self.store: dict[str, Any] = {}

        async def get(self, key: str) -> Any:
            return self.store.get(key)

        async def set(self, key: str, value: Any, ttl: int) -> None:
            self.store[key] = value

    symbols = sorted({*PANEL, *(p for peers in PANEL.values() for p in peers.split())})
    books: dict[str, Any] = {}
    with zipfile.ZipFile(ARCHIVE) as zf:
        names = set(zf.namelist())
        for symbol in symbols:
            name = f"CIK{ciks.get(symbol, 0):010d}.json"
            if name not in names:
                continue
            raw = json.loads(zf.read(name))
            data = xbrl_facts.extract_fundamentals(raw)
            data["trailing_twelve_months"] = xbrl_ttm.extract_trailing(
                raw, data["taxonomy"], data["currency"], data["concepts"])
            books[symbol] = data

    class Archive:
        cache = Memory()

        async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
            if symbol not in books:
                raise OutOfCoverageError(symbol)
            return books[symbol]

    edgar = Archive()
    yfsvc = YFinanceService(Memory())
    # Les cours d'abord, une fois par titre : les pairs se répètent d'un sujet à l'autre.
    gate = asyncio.Semaphore(LOADERS)
    markets: dict[str, Any] = {}

    async def price(symbol: str) -> None:
        async with gate:
            markets[symbol] = await relative_value._load_market(symbol, books[symbol], yfsvc)

    await asyncio.gather(*(price(s) for s in books))
    unpriced = sorted(s for s, m in markets.items() if m["status"] == "unavailable")
    if len(unpriced) > len(books) // 10:
        sys.stdout.write(f"Yahoo muet sur {len(unpriced)} titres, rien ecrit\n")
        return 3

    async def ready(symbol: str, _edgar: Any, _yf: Any) -> tuple[dict, dict]:
        return await edgar.get_fundamentals_long(symbol), markets[symbol]

    relative_value._load_inputs = ready
    out = {s: await relative_value.load_peer_block(s, p.split(), edgar, yfsvc)
           for s, p in PANEL.items()}
    OUT.write_text(json.dumps({"unpriced": unpriced, "absent": sorted(set(symbols) - set(books)),
                               "blocks": out}, indent=1, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(f"{len(books)} titres, sans cours : {unpriced}\n")
    return 0


def judge() -> int:
    blocks = json.loads(OUT.read_text(encoding="utf-8"))["blocks"]
    medians = kept = with_year = with_ttm = 0
    shifts, flips = [], []
    for symbol, block in blocks.items():
        for name, rolled in block["ttm"]["multiples"].items():
            year = block["multiples"][name]
            left = rolled["peers_left_out"]
            with_year += len(year["peers_used"])
            with_ttm += len(year["peers_used"]) - sum(
                1 for r in left.values() if not str(r).startswith(SIGNS))
            if year["peer_median"] is None:
                continue
            medians += 1
            kept += rolled["peer_median"] is not None
            a, b = year["premium_pct"], rolled["premium_pct"]
            sys.stdout.write(f"{symbol:6}{name:10} exercice {a!s:>7}  douze mois {b!s:>7}"
                             f"  pairs {len(year['peers_used'])}/{len(rolled['peers_used'])}"
                             f"  {rolled['target_reason'] or rolled['reason'] or ''} {left or ''}\n")
            if a is not None and b is not None:
                shifts.append(abs(a - b))
                if a * b < 0:
                    flips.append(f"{symbol} {name}")
    c1, c2 = 100 * kept / medians, 100 * with_ttm / with_year
    sys.stdout.write(
        f"C1 {kept}/{medians} = {c1:.1f} %  C2 {with_ttm}/{with_year} = {c2:.1f} %\n"
        f"ecart de prime : median {statistics.median(shifts):.1f} points sur {len(shifts)} ; "
        f"signe inverse : {flips}\n")
    return 0 if c1 >= 80 and c2 >= 80 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    raise SystemExit(asyncio.run(fetch()) if parser.parse_args().fetch else judge())
