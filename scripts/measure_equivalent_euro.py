"""Phase 0 de R8 — l'équivalent en euro au cours du jour : source et couverture.

Protocole : `docs/phase0/equivalent-euro.md` (commité avant la lecture, `802cfbf`).
Relit les relevés figés `docs/phase0/equivalent-euro-brut.json` : aucun réseau,
rejouable au bit près.

    python -m scripts.measure_equivalent_euro [--json <f>]
    python -m scripts.measure_equivalent_euro --fetch

`--fetch` lit `.info` des cotations et des paires par yfinance, et le dernier
fixing BCE de chaque devise, depuis le poste ; il réécrit les relevés du
protocole §3, rien d'autre.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "equivalent-euro-brut.json"
OUT = DOCS / "equivalent-euro.json"

#: Protocole §2.
PANEL_A = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "CRWD", "NVO", "VOXR",
           "6525.T", "RS", "MPWR", "KEX", "ARDX")
PANEL_B = ("7203.T", "005930.KS", "2330.TW", "0700.HK", "600519.SS",
           "RELIANCE.NS", "2222.SR", "BHP.AX", "D05.SI", "NESN.SW",
           "VOLV-B.ST", "NOVO-B.CO", "ULVR.L")
#: Protocole §3 : sous-unités ramenées à leur devise.
SUBUNITS = {"GBp": "GBP", "GBX": "GBP", "ZAc": "ZAR", "ILA": "ILS"}
ECB_URL = ("https://data-api.ecb.europa.eu/service/data/EXR/D.{c}.EUR.SP00.A"
           "?lastNObservations=1&format=jsondata")
#: Protocole §4.
YAHOO_MAX_AGE_DAYS = 4
ECB_MAX_AGE_DAYS = 5
PAIR_PRODUCT_GAP = 0.005
SPOT_VS_FIXING_GAP = 0.02


def unit(currency: str | None) -> str | None:
    if currency is None:
        return None
    return SUBUNITS.get(currency, currency)


# --------------------------------------------------------------------- gel


def _yahoo_pair(yf: Any, symbol: str) -> dict[str, Any]:
    try:
        info = yf.Ticker(symbol).info or {}
    except Exception as e:  # noqa: BLE001 — la levée est un relevé, nommée
        return {"price": None, "time": None, "error": type(e).__name__}
    return {"price": info.get("regularMarketPrice"),
            "time": info.get("regularMarketTime"), "error": None}


def _ecb(currency: str) -> dict[str, Any]:
    from curl_cffi import requests as curl_requests

    try:
        r = curl_requests.get(ECB_URL.format(c=currency), timeout=30)
    except Exception as e:  # noqa: BLE001
        return {"value": None, "date": None, "http": None, "error": type(e).__name__}
    if r.status_code != 200:
        return {"value": None, "date": None, "http": r.status_code, "error": None}
    body = r.json()
    series = next(iter(body["dataSets"][0]["series"].values()))
    idx, obs = next(iter(series["observations"].items()))
    dates = body["structure"]["dimensions"]["observation"][0]["values"]
    return {"value": obs[0], "date": dates[int(idx)]["id"], "http": 200, "error": None}


def fetch() -> dict[str, Any]:
    import yfinance as yf

    symbols: dict[str, Any] = {}
    for s in PANEL_A + PANEL_B:
        try:
            info = yf.Ticker(s).info or {}
        except Exception as e:  # noqa: BLE001
            symbols[s] = {"currency": None, "financialCurrency": None,
                          "error": type(e).__name__}
            continue
        symbols[s] = {"currency": info.get("currency"),
                      "financialCurrency": info.get("financialCurrency"), "error": None}
    wanted = sorted({u for row in symbols.values()
                     for u in (unit(row["currency"]), unit(row["financialCurrency"]))
                     if u and u != "EUR"})
    rates = {c: {"Y1": _yahoo_pair(yf, f"{c}EUR=X"),
                 "Y2": _yahoo_pair(yf, f"EUR{c}=X"),
                 "E": _ecb(c)} for c in wanted}
    return {
        "read_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "library": f"yfinance {yf.__version__}",
        "symbols": symbols,
        "rates": rates,
    }


# ------------------------------------------------------------------ mesure


def relative_step(x: float) -> float:
    """Pas du dernier chiffre décimal rapporté au taux (protocole T2)."""
    exp = Decimal(repr(float(x))).normalize().as_tuple().exponent
    step = 10.0 ** min(int(exp), 0)
    return step / x


def _yahoo_ok(pair: dict[str, Any], read_at: dt.datetime) -> bool:
    if not pair["price"] or pair["price"] <= 0 or not pair["time"]:
        return False
    t = dt.datetime.fromtimestamp(int(pair["time"]), tz=dt.timezone.utc)
    return (read_at - t).total_seconds() <= YAHOO_MAX_AGE_DAYS * 86400


def _ecb_ok(e: dict[str, Any], read_at: dt.datetime) -> bool:
    if not e["value"] or e["value"] <= 0 or not e["date"]:
        return False
    d = dt.date.fromisoformat(e["date"])
    return (read_at.date() - d).days <= ECB_MAX_AGE_DAYS


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_at = dt.datetime.strptime(frozen["read_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=dt.timezone.utc)
    rows = frozen["symbols"]

    def currencies(panel: tuple[str, ...]) -> list[str]:
        return sorted({u for s in panel
                       for u in (unit(rows[s]["currency"]), unit(rows[s]["financialCurrency"]))
                       if u and u != "EUR"})

    per_currency: dict[str, Any] = {}
    for c, r in sorted(frozen["rates"].items()):
        y1_ok, y2_ok = _yahoo_ok(r["Y1"], read_at), _yahoo_ok(r["Y2"], read_at)
        candidates: list[tuple[str, float, float]] = []  # (sens, EUR par C, précision)
        if y1_ok:
            candidates.append(("Y1", float(r["Y1"]["price"]), relative_step(r["Y1"]["price"])))
        if y2_ok:
            candidates.append(("Y2", 1.0 / float(r["Y2"]["price"]),
                               relative_step(r["Y2"]["price"])))
        product_gap = (abs(float(r["Y1"]["price"]) * float(r["Y2"]["price"]) - 1.0)
                       if y1_ok and y2_ok else None)
        spot = min(candidates, key=lambda x: x[2]) if candidates else None
        e_ok = _ecb_ok(r["E"], read_at)
        fixing = 1.0 / float(r["E"]["value"]) if e_ok else None  # BCE : C pour 1 EUR
        g = (spot[1] / fixing - 1.0) if spot and fixing else None
        if spot and (g is None or abs(g) <= SPOT_VS_FIXING_GAP):
            source = "yahoo_spot"
        elif e_ok:
            source = "ecb_reference_rate"
        else:
            source = None
        per_currency[c] = {
            "yahoo_covers": bool(spot),
            "yahoo_direction": spot[0] if spot else None,
            "eur_per_unit_spot": round(spot[1], 10) if spot else None,
            "spot_relative_step": spot[2] if spot else None,
            "y1_y2_product_gap": round(product_gap, 6) if product_gap is not None else None,
            "y1_y2_product_gap_named": bool(product_gap and product_gap > PAIR_PRODUCT_GAP),
            "ecb_covers": e_ok,
            "ecb_date": r["E"]["date"],
            "eur_per_unit_fixing": round(fixing, 10) if fixing else None,
            "spot_vs_fixing": round(g, 6) if g is not None else None,
            "source_retained": source,
        }

    panel_a = currencies(PANEL_A)
    d1 = all(per_currency[c]["source_retained"] == "yahoo_spot" for c in panel_a)
    return {
        "protocol": "docs/phase0/equivalent-euro.md",
        "read_at": frozen["read_at"],
        "library": frozen["library"],
        "currencies_panel_a": panel_a,
        "currencies_panel_b": currencies(PANEL_B),
        "symbols_unread": [s for s, r in rows.items() if r.get("error")],
        "per_currency": per_currency,
        "decision": {
            "D1_yahoo_spot_principal": d1,
            "yahoo_spot": [c for c, v in per_currency.items() if v["source_retained"] == "yahoo_spot"],
            "ecb_fallback": [c for c, v in per_currency.items()
                             if v["source_retained"] == "ecb_reference_rate"],
            "unavailable": [c for c, v in per_currency.items() if v["source_retained"] is None],
            "ecb_not_covering": [c for c, v in per_currency.items() if not v["ecb_covers"]],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--json", default=str(OUT))
    args = parser.parse_args(argv)
    if args.fetch:
        frozen = fetch()
        FROZEN.write_text(json.dumps(frozen, indent=1, ensure_ascii=False) + "\n",
                          encoding="utf-8")
        sys.stdout.write(f"fige : {len(frozen['symbols'])} cotations, "
                         f"{len(frozen['rates'])} devises\n")
        return 0
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    Path(args.json).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    sys.stdout.write(f"panel A: {result['currencies_panel_a']}\n")
    sys.stdout.write(f"panel B: {result['currencies_panel_b']}\n")
    for c, v in result["per_currency"].items():
        sys.stdout.write(f"  {c}: {json.dumps(v, ensure_ascii=True)}\n")
    sys.stdout.write(f"decision: {json.dumps(result['decision'], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
