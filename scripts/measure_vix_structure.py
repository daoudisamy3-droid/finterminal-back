"""Phase 0 de R23 : courbe des futures VIX, SKEW et indices de volatilite Cboe.

Protocole : `docs/phase0/vix-structure.md` (pousse avant la mesure, `40dbdc2`).

    python -m scripts.measure_vix_structure --fetch --temoin 22.91 yfinance 2026-11-16T22:55Z
    python -m scripts.measure_vix_structure            # relit le gel, rend S1-S7 et C1-C6

Le poste joint `www.cboe.com` et `cdn.cboe.com` (redirige vers `cdn-api.cboe.com`)
sans cle. `--fetch` fige dans `docs/phase0/vix-structure-brut.json` les seules
lignes utiles, puis l'analyse relit ce gel sans reseau. Sortie 3 sans rien ecrire
si le fichier de reglement de la derniere seance ou la cotation `_VIX` ne se lit pas.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "vix-structure-brut.json"
OUT = ROOT / "vix-structure.json"

SETTLEMENT = "https://www.cboe.com/us/futures/market_statistics/settlement/csv?dt={d}"
PRODUCT_LIST = "https://www.cboe.com/us/futures/market_statistics/historical_data/product/list/VX/"
CDN = "https://cdn.cboe.com/"
QUOTE = CDN + "api/global/delayed_quotes/quotes/{s}.json"
HISTORY = CDN + "api/global/us_indices/daily_prices/{s}_History.csv"

LAST_SESSION = "2026-11-16"
PREV_SESSION = "2026-11-13"
# dimanche, Labor Day (Cboe Futures ferme), lendemain pas encore regle a la lecture
NO_SESSION = {"sunday": "2026-11-15", "holiday": "2026-09-07", "next_day": "2026-11-17"}
QUOTES = ["_VIX", "_VIX9D", "_VIX3M", "_VIX6M", "_VVIX", "_SKEW", "_VIX1D"]
MONTHLY = re.compile(r"^VX/[A-Z]\d$")
TAIL = 10
MCP_CAP = 200 * 1024


def _get(session, url: str) -> tuple[int | None, str]:
    try:
        r = session.get(url, timeout=30, allow_redirects=True)
        return r.status_code, r.text
    except Exception as exc:  # noqa: BLE001 - la cause est ecrite dans le gel
        return None, f"{type(exc).__name__}: {exc}"


def _settlement_rows(text: str) -> tuple[list[dict], int]:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("Product,"):
        return [], 0
    vx, others = [], 0
    for ln in lines[1:]:
        product, symbol, expiry, price = ln.split(",")[:4]
        if product == "VX":
            vx.append({"symbol": symbol, "expiry": expiry, "price": price})
        else:
            others += 1
    return vx, others


def fetch(temoin: list[str] | None) -> int:
    from curl_cffi import requests as cr

    s = cr.Session(impersonate="chrome124")
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw: dict = {"read_at": read_at, "settlement": {}, "contracts": {}, "quotes": {}, "history": {}}

    for label, d in {"last": LAST_SESSION, "prev": PREV_SESSION, **NO_SESSION}.items():
        status, text = _get(s, SETTLEMENT.format(d=d))
        vx, others = _settlement_rows(text) if status == 200 else ([], 0)
        raw["settlement"][label] = {
            "date": d, "http_status": status, "bytes": len(text.encode()),
            "vx_rows": vx, "other_rows": others,
            "head": None if vx else text[:200],
        }
    if not raw["settlement"]["last"]["vx_rows"]:
        sys.stderr.write("reglement de la derniere seance illisible\n")
        return 3

    status, text = _get(s, PRODUCT_LIST)
    listing = json.loads(text) if status == 200 else {}
    raw["product_list"] = {"http_status": status, "years": sorted(listing)}
    for year in sorted(listing):
        for c in listing[year]:
            if c.get("duration_type") != "M" or c["expire_date"] < LAST_SESSION:
                continue
            st, body = _get(s, CDN + c["path"])
            lines = body.strip().splitlines() if st == 200 else []
            raw["contracts"][c["expire_date"]] = {
                "product_display": c["product_display"], "http_status": st,
                "header": lines[0] if lines else None, "rows": max(len(lines) - 1, 0),
                "tail": lines[-TAIL:] if len(lines) > 1 else [],
            }

    for q in QUOTES:
        st, body = _get(s, QUOTE.format(s=q))
        raw["quotes"][q] = {"http_status": st, "body": json.loads(body) if st == 200 else body[:200]}
    if raw["quotes"]["_VIX"]["http_status"] != 200:
        sys.stderr.write("cotation _VIX illisible\n")
        return 3

    for h in ("VIX", "SKEW"):
        st, body = _get(s, HISTORY.format(s=h))
        lines = body.strip().splitlines() if st == 200 else []
        raw["history"][h] = {
            "http_status": st, "header": lines[0] if lines else None,
            "rows": max(len(lines) - 1, 0), "first": lines[1] if len(lines) > 1 else None,
            "tail": lines[-260:] if h == "SKEW" else lines[-TAIL:],
        }

    if temoin:
        raw["temoin"] = {"value": float(temoin[0]), "source": temoin[1], "read_at": temoin[2]}
    RAW.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"gel ecrit : {RAW.name}\n")
    return 0


def _us_date(s: str) -> str:
    return datetime.strptime(s, "%m/%d/%Y").date().isoformat()


def analyse() -> int:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    st = raw["settlement"]
    res: dict = {"read_at": raw["read_at"]}

    # S1 - courbe mensuelle
    last = st["last"]["vx_rows"]
    monthly = [r for r in last if MONTHLY.match(r["symbol"]) and r["expiry"] >= LAST_SESSION]
    weekly = [r for r in last if not MONTHLY.match(r["symbol"])]
    res["S1"] = {"monthly": len(monthly), "weekly": len(weekly),
                 "furthest": max((r["expiry"] for r in monthly), default=None),
                 "other_products_rows": st["last"]["other_rows"]}

    # S2 - fichier de reglement contre historique par contrat, seance precedente
    prev = {r["expiry"]: float(r["price"]) for r in st["prev"]["vx_rows"] if MONTHLY.match(r["symbol"])}
    s2 = []
    for expiry, c in sorted(raw["contracts"].items()):
        cols = (c["header"] or "").split(",")
        row = next((ln.split(",") for ln in c["tail"] if ln.startswith(PREV_SESSION)), None)
        if expiry not in prev or row is None or "Settle" not in cols:
            s2.append({"expiry": expiry, "comparable": False, "cdn_rows": c["rows"]})
            continue
        cdn = float(row[cols.index("Settle")])
        s2.append({"expiry": expiry, "comparable": True, "settlement_csv": prev[expiry],
                   "cdn_settle": cdn, "abs_diff": round(abs(prev[expiry] - cdn), 6),
                   "cdn_decimals": len(row[cols.index("Settle")].split(".")[-1]), "cdn_rows": c["rows"]})
    comp = [x for x in s2 if x["comparable"]]
    res["S2"] = {"contracts": s2, "comparable": len(comp),
                 "max_abs_diff": max((x["abs_diff"] for x in comp), default=None)}

    # S3 - hebdomadaires qui recopient une mensuelle
    mprices = [float(r["price"]) for r in monthly]
    copies = [r["symbol"] for r in weekly if any(abs(float(r["price"]) - p) < 1e-9 for p in mprices)]
    res["S3"] = {"weekly": len(weekly), "copies": len(copies),
                 "share": round(len(copies) / len(weekly), 4) if weekly else None, "copied": copies}

    # S4 - jours sans seance
    ref_sets = {k: sorted((r["symbol"], r["price"]) for r in st[k]["vx_rows"]) for k in ("last", "prev")}
    s4 = {}
    for k in NO_SESSION:
        e = st[k]
        mine = sorted((r["symbol"], r["price"]) for r in e["vx_rows"])
        s4[k] = {"date": e["date"], "http_status": e["http_status"], "bytes": e["bytes"],
                 "vx_rows": len(e["vx_rows"]), "other_rows": e["other_rows"],
                 "same_as": [r for r, v in ref_sets.items() if mine and mine == v],
                 "head": e["head"]}
    res["S4"] = s4

    # S5 / S6 - cotations : horodatages et accord avec l'historique
    s5, s6 = {}, {}
    for q, e in raw["quotes"].items():
        if e["http_status"] != 200:
            s5[q] = {"http_status": e["http_status"]}
            continue
        d = e["body"]["data"]
        s5[q] = {"timestamp": e["body"].get("timestamp"), "last_trade_time": d.get("last_trade_time"),
                 "close": d.get("close"), "current_price": d.get("current_price"),
                 "prev_day_close": d.get("prev_day_close"), "change": d.get("price_change")}
    for h, q in (("VIX", "_VIX"), ("SKEW", "_SKEW")):
        hist = raw["history"][h]
        if hist["http_status"] != 200 or q not in s5 or "close" not in s5[q]:
            s6[h] = {"comparable": False}
            continue
        cols = hist["header"].split(",")
        ci = cols.index(h) if h in cols else cols.index("CLOSE")
        lastrow = hist["tail"][-1].split(",")
        hdate, hval = _us_date(lastrow[0]), float(lastrow[ci])
        qdate = (s5[q]["last_trade_time"] or "")[:10]
        target = s5[q]["close"] if hdate == qdate else s5[q]["prev_day_close"]
        s6[h] = {"comparable": True, "history_last_date": hdate, "history_last_value": hval,
                 "quote_date": qdate, "compared_to": "close" if hdate == qdate else "prev_day_close",
                 "abs_diff": round(abs(hval - target), 6), "history_rows": hist["rows"],
                 "history_first": hist["first"]}
    res["S5"] = s5
    res["S6"] = s6

    # S7 - tailles au format servi
    as_of = date.fromisoformat(LAST_SESSION)
    curve = [{"symbol": r["symbol"], "expiry": r["expiry"], "settle": float(r["price"]),
              "days": (date.fromisoformat(r["expiry"]) - as_of).days} for r in monthly]
    snap = [{"symbol": q, "value": v.get("current_price"), "change": v.get("change"),
             "last_trade_time": v.get("last_trade_time")} for q, v in s5.items() if "close" in v]
    sk = raw["history"]["SKEW"]
    skew_year = [{"date": _us_date(ln.split(",")[0]), "value": float(ln.split(",")[1])}
                 for ln in sk["tail"][-252:]] if sk["http_status"] == 200 else []
    compact = lambda o: len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode())  # noqa: E731
    res["S7"] = {"curve_and_snapshot_bytes": compact({"curve": curve, "indices": snap}),
                 "skew_1y_bytes": compact(skew_year), "skew_1y_points": len(skew_year)}

    # Temoin
    tem = raw.get("temoin")
    vix_quote = s5.get("_VIX", {}).get("current_price")
    res["temoin"] = None if not tem else {**tem, "cboe": vix_quote,
                                          "abs_diff": round(abs(tem["value"] - vix_quote), 6)}

    # Criteres
    s4_ok = all(not v["vx_rows"] or v["same_as"] for v in s4.values())
    res["criteres"] = {
        "C1": res["S1"]["monthly"] >= 7,
        "C2": (res["S2"]["comparable"] >= 6 and res["S2"]["max_abs_diff"] is not None
               and res["S2"]["max_abs_diff"] <= 0.0001),
        "C3": None if res["temoin"] is None else res["temoin"]["abs_diff"] <= 0.05,
        "C4": s4_ok,
        "C5": res["S7"]["curve_and_snapshot_bytes"] <= 20 * 1024 and res["S7"]["skew_1y_bytes"] <= MCP_CAP,
        "C6": res["S3"]["share"] == 0 if res["S3"]["share"] is not None else None,
    }
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(res["criteres"]) + "\n")
    return 3 if any(v is None for v in res["criteres"].values()) else 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--temoin", nargs=3, metavar=("VALEUR", "SOURCE", "HEURE"))
    a = p.parse_args()
    if a.fetch:
        code = fetch(a.temoin)
        if code:
            return code
    return analyse()


if __name__ == "__main__":
    sys.exit(main())
