"""Phase 0 de D217 - montants de paie et rendements balises a la mauvaise echelle.

Protocole et criteres : `docs/phase0/echelle-des-balises.md`.

    python -m scripts.measure_echelle_balises --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_echelle_balises           # relit le gel avec la regle servie

Panel : toute societe des cadres `ecd` de la SEC dont un rendement depasse 1 000
ou un montant de paie 300 millions de dollars, plus 60 temoins repartis
regulierement. Sortie 3 sans rien ecrire si `EDGAR_IDENTITY` manque, si NuScale
ne repond pas, ou si plus d'un document sur vingt est en erreur.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from lxml import html

from app.services import governance

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "echelle-des-balises-brut.json"
YEARS = range(2021, 2027)
CONTROLS = 60
TSR_FLOOR, PAY_FLOOR = 1_000, 3e8
WITNESS = "1822966"  # NuScale
RATE = 0.125  # 8 requetes par seconde, sous le plafond de 10 de la SEC
_lock = threading.Lock()
_next = [0.0]


def _get(url: str) -> bytes:
    for attempt in range(4):
        with _lock:
            wait = _next[0] - time.monotonic()
            _next[0] = max(_next[0], time.monotonic()) + RATE
        time.sleep(max(0.0, wait))
        try:
            request = urllib.request.Request(url, headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404 or attempt == 3:
                raise
        except OSError:
            if attempt == 3:
                raise
        time.sleep(3 * (attempt + 1))
    raise AssertionError("inatteignable")


def _frames() -> dict[str, dict]:
    """Par societe : nom, dernier depot, et les six montants par fin d'exercice."""
    urls = {
        (column, year): f"https://data.sec.gov/api/xbrl/frames/ecd/{concept[4:]}/USD/CY{year}.json"
        for concept, column in governance._SCALED_CONCEPTS.items() for year in YEARS
    }
    with ThreadPoolExecutor(6) as pool:
        bodies = dict(zip(urls, pool.map(_get, urls.values())))
    firms: dict[str, dict] = {}
    for (column, _), body in bodies.items():
        for fact in json.loads(body)["data"]:
            firm = firms.setdefault(str(fact["cik"]), {"name": fact["entityName"], "accn": "", "years": {}})
            firm["years"].setdefault(fact["end"], {})[column] = fact["val"]
            # L'annee est au milieu du numero : le prefixe est celui du deposant.
            firm["accn"] = max(firm["accn"], fact["accn"], key=lambda a: a.split("-")[1:])
    return firms


def _extreme(firm: dict) -> bool:
    return any(
        abs(value) > (TSR_FLOOR if column in governance._TSR_COLUMNS else PAY_FLOOR)
        for year in firm["years"].values() for column, value in year.items()
    )


def _read(cik: str, firm: dict) -> dict:
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{firm['accn'].replace('-', '')}"
    items = json.loads(_get(f"{folder}/index.json"))["directory"]["item"]
    pages = [i for i in items if i["name"].endswith(".htm") and "index" not in i["name"]]
    main = max(pages, key=lambda i: int(i["size"] or 0))
    tree = html.fromstring(_get(f"{folder}/{main['name']}"))
    return {column: sorted(values.items()) for column, values in governance.tagged_scales(tree).items()}


def fetch() -> dict | None:
    firms = _frames()
    extreme = [c for c in sorted(firms, key=int) if _extreme(firms[c])]
    others = [c for c in sorted(firms, key=int) if c not in set(extreme)]
    chosen = extreme + [others[int(i * len(others) / CONTROLS)] for i in range(CONTROLS)]

    def one(cik: str) -> dict:
        try:
            return {**firms[cik], "extreme": cik in extreme, "scales": _read(cik, firms[cik])}
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            return {**firms[cik], "extreme": cik in extreme, "_error": f"{type(exc).__name__}: {exc}"[:200]}

    with ThreadPoolExecutor(8) as pool:
        rows = dict(zip(chosen, pool.map(one, chosen)))
    failed = sum("_error" in r for r in rows.values())
    if not rows[WITNESS].get("scales") or failed > len(rows) / 20:
        return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "population": len(firms), "firms": rows}


def analyse(raw: dict) -> dict:
    """La regle servie, sans le tableau de paie : rendements et unites d'une meme ligne."""
    hit, kept, controls_hit = {}, {}, []
    for cik, firm in raw["firms"].items():
        if "_error" in firm:
            continue
        scales = {c: {v: s for v, s in pairs} for c, pairs in firm["scales"].items()}
        years = [{"fiscal_year_end": end, "peos": None,
                  **dict.fromkeys(governance._SCALED_CONCEPTS.values()), **values}
                 for end, values in sorted(firm["years"].items())]
        for before, after in zip(years, governance.withhold_misscaled(years, scales, [], False)):
            for column in after["scale_errors"]:
                hit.setdefault(firm["name"], []).append(
                    [after["fiscal_year_end"], column, before[column],
                     scales.get(column, {}).get(abs(before[column]))])
            for column in governance._TSR_COLUMNS:
                if (after[column] or 0) > TSR_FLOOR:
                    kept.setdefault(firm["name"], []).append([after["fiscal_year_end"], column, after[column]])
        if not firm["extreme"] and firm["name"] in hit:
            controls_hit.append(firm["name"])
    pay = {f["name"]: sorted({s for c, p in f.get("scales", {}).items()
                              if c not in governance._TSR_COLUMNS for _, s in p})
           for f in raw["firms"].values()
           if any(abs(v) > PAY_FLOOR for y in f["years"].values() for c, v in y.items()
                  if c not in governance._TSR_COLUMNS)}
    return {"read_at": raw["read_at"], "population": raw["population"], "read": len(raw["firms"]),
            "errors": {f["name"]: f["_error"] for f in raw["firms"].values() if "_error" in f},
            "withheld_firms": len(hit), "withheld": hit, "kept_above_1000": kept,
            "controls_withheld": controls_hit, "pay_above_300M_scales": pay}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch() if os.environ.get("EDGAR_IDENTITY") else None
        if raw is None:
            sys.stdout.write("identite absente, temoin muet ou trop d'erreurs : rien d'ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    result = analyse(json.loads(FROZEN.read_text(encoding="utf-8")))
    sys.stdout.write("\n".join(f"{k}: {json.dumps(v, ensure_ascii=True)}" if not isinstance(v, dict) else
                               f"{k}:\n" + "\n".join(f"   {n}: {json.dumps(x)}" for n, x in v.items())
                               for k, v in result.items()).encode("ascii", "replace").decode() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
