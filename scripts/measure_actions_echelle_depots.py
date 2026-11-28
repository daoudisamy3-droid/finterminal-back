"""D72-0 (suite) : tous les depots qui portent les periodes hors d'echelle.

    python -m scripts.measure_actions_echelle_depots --fetch   # fige (reseau SEC)
    python -m scripts.measure_actions_echelle_depots           # relit le gel

Pour chaque point juge hors d'echelle par `measure_actions_echelle`, les faits
XBRL bruts de la meme date de fin : quel depot dit quoi, et lequel est retenu.
"""
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

from scripts.measure_actions_echelle import OUT as PANEL_GEL, judge

OUT = PANEL_GEL.with_name("actions-echelle-depots.json")


def flagged():
    rows = json.loads(PANEL_GEL.read_text(encoding="utf-8"))["rows"]
    for symbol, row in rows.items():
        if "error" in row:
            continue
        for point in judge(row["series"]):
            if point["verdict"] != "hors_echelle":
                continue
            served = next(p for p in row["series"][point["concept"]] if p["year"] == point["year"])
            yield symbol, point["concept"], served


async def _fetch():
    from app.cache import Cache
    from app.services.edgar import EDGARService

    edgar = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], Cache())
    out, facts = [], {}
    for symbol, concept, served in flagged():
        if symbol not in facts:
            facts[symbol] = await edgar.get_company_facts(symbol)
        node = facts[symbol]["facts"]["us-gaap"][served["tag_used"]]["units"]["shares"]
        filings = [
            {k: r.get(k) for k in ("start", "end", "val", "filed", "form", "accn", "fy", "fp")}
            for r in node
            if r.get("end") == served["end"]
        ]
        out.append({
            "symbol": symbol, "concept": concept, "year": served["year"], "tag": served["tag_used"],
            "served": served["value"], "end": served["end"],
            "filings": sorted(filings, key=lambda r: (r["filed"], r.get("start") or "")),
        })
    return out


def main():
    if "--fetch" in sys.argv:
        points = asyncio.run(_fetch())
        if not points:
            print("aucun point lu : rien d'ecrit")
            sys.exit(3)
        OUT.write_text(
            json.dumps({"fetched": date.today().isoformat(), "points": points}, indent=1) + "\n",
            encoding="utf-8",
        )
    for point in json.loads(OUT.read_text(encoding="utf-8"))["points"]:
        print(f"{point['symbol']} {point['concept']} {point['year']} fin={point['end']} servi={point['served']:.0f}")
        for r in point["filings"]:
            print(f"    {r['filed']} {r['form']:6} debut={r['start']} val={r['val']} fy={r['fy']} fp={r['fp']}")


if __name__ == "__main__":
    main()
