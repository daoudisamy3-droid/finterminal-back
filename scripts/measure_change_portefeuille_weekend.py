"""D119 — le change du portefeuille lu pendant la fermeture du week-end.

    python -m scripts.measure_change_portefeuille_weekend --fetch   # lit Yahoo et la BCE, fige le JSON
    python -m scripts.measure_change_portefeuille_weekend           # relit le gel, rend le verdict

`FXService.get_eurusd_snapshot` (portefeuille) et `get_eur_cross_quote`
(équivalent en euro) prennent `regularMarketPrice` de `.info` sans regarder si
le marché est ouvert. Lu ici : `.info` de `EURUSD=X` en QUATRE passages espacés
de dix minutes ; au premier, `.info` des treize autres paires `EUR<C>=X` du
panel de R8 ; les barres d'une heure sur cinq jours et le dernier fixing BCE des
quatorze devises.

Critères fixés AVANT la lecture. Fenêtre fermée et T' (dernière barre d'une
heure commencée le vendredi avant 17:00 à New York) : les fonctions du service,
`weekend_quote_day` et `last_bar_before_weekly_close`. S = 0,02 %, comme D115.
Deux lectures sont déjà connues et ne comptent pas : -0,0108 % (vendredi
22:29 UTC, D115) et -0,108 % (dimanche 19:12 UTC, qui a ouvert la ligne).

- F (champs) : `.info` porte `exchangeTimezoneName` et `quoteType: CURRENCY`
  sur les 14 paires, sans quoi la règle du service ne s'applique pas telle
  quelle.
- P (portefeuille) : passe si la médiane de |écart à T'| des quatre passages
  de `EURUSD=X` est >= S, tous dans la fenêtre fermée. Le nombre de cotations
  DISTINCTES est rendu : quatre passages sur une cotation figée n'en sont
  qu'une, et le document le dira.
- T (remplaçant sain) : T' est lisible et à moins de 2 % du dernier fixing BCE
  (seuil de R8) sur chaque devise que la BCE publie. Exigé de l'USD pour P ; de
  toutes pour C.
- C (équivalent en euro) : parmi les treize autres paires dont la cotation est
  dans la fenêtre fermée, passe si au moins la moitié ont |écart| >= S, et T.
- Retenu : F, P et T(USD) -> le relevé du portefeuille prend T' et son heure
  pendant la fermeture. F, C et T -> `get_eur_cross_quote` suit la même règle.
  Un critère qui échoue laisse son chemin tel quel, et c'est écrit.

Sortie 3, rien d'écrit : hors de la fenêtre fermée, ou une lecture illisible
au premier essai ET à la reprise.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone

from app.services.markets_enrichment import last_bar_before_weekly_close, weekend_quote_day

OUT = "docs/phase0/change-portefeuille-weekend.json"
CURRENCIES = (
    "USD", "GBP", "JPY", "KRW", "TWD", "HKD", "CNY", "INR", "SAR", "AUD", "SGD", "CHF", "SEK", "DKK",
)
ROUNDS = 4
PAUSE_S = 600
S = 0.02
ECB_GAP = 2.0
ECB_MAX_AGE_DAYS = 5
FIELDS = ("regularMarketPrice", "regularMarketTime", "exchangeTimezoneName", "quoteType")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _twice(read, label: str):
    for attempt in range(2):
        try:
            return read()
        except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
            sys.stdout.write(f"{label} essai {attempt + 1} : {type(e).__name__}\n")
            time.sleep(5)
    raise RuntimeError(label)


def _read_info(session, currency: str) -> dict:
    import yfinance as yf

    info = yf.Ticker(f"EUR{currency}=X", session=session).info or {}
    if not info.get("regularMarketPrice"):
        raise RuntimeError(".info sans regularMarketPrice")
    return {"read_at": _now(), **{k: info.get(k) for k in FIELDS}}


def _read_hourly(session, currency: str) -> list:
    import yfinance as yf

    df = yf.Ticker(f"EUR{currency}=X", session=session).history(period="5d", interval="1h")
    if df is None or df.empty:
        raise RuntimeError("barres d'une heure vides")
    return [[ts.isoformat(), float(c)] for ts, c in zip(df.index, df["Close"]) if c == c]


def _read_ecb(currency: str) -> dict:
    from scripts.measure_equivalent_euro import _ecb

    out = _ecb(currency)
    if out["error"]:
        raise RuntimeError(out["error"])
    return out


def _as_quote(info: dict) -> dict:
    return {
        "price": info["regularMarketPrice"],
        "time": info["regularMarketTime"],
        "timezone": info["exchangeTimezoneName"],
        "instrument_type": info["quoteType"],
    }


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    out: dict = {"measured_at": _now(), "eurusd_rounds": [], "pairs": {}}
    try:
        for n in range(ROUNDS):
            if n:
                time.sleep(PAUSE_S)
            out["eurusd_rounds"].append(_twice(lambda: _read_info(session, "USD"), "EURUSD=X"))
            if n == 0:
                if weekend_quote_day(_as_quote(out["eurusd_rounds"][0])) is None:
                    sys.stdout.write("marche ouvert -- rien d'ecrit\n")
                    return 3
                for c in CURRENCIES:
                    out["pairs"][c] = {
                        "info": out["eurusd_rounds"][0]
                        if c == "USD"
                        else _twice(lambda c=c: _read_info(session, c), f"EUR{c}=X"),
                        "hourly": _twice(lambda c=c: _read_hourly(session, c), f"EUR{c}=X 1h"),
                        "ecb": _twice(lambda c=c: _read_ecb(c), f"BCE {c}"),
                    }
    except RuntimeError as e:
        sys.stdout.write(f"illisible : {e} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def _judge(info: dict, bars: list) -> dict:
    """Écart de la cotation à T', par les fonctions mêmes du service."""
    day = weekend_quote_day(_as_quote(info))
    bar = last_bar_before_weekly_close(bars, day) if day else None
    price = info["regularMarketPrice"]
    return {
        "utc": datetime.fromtimestamp(info["regularMarketTime"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "price": price,
        "closed": day is not None,
        "t_prime": bar and [bar[0].astimezone(timezone.utc).isoformat(), bar[1]],
        "gap_pct": round((price - bar[1]) / bar[1] * 100.0, 4) if bar else None,
    }


def analyse(frozen: dict) -> dict:
    measured = datetime.fromisoformat(frozen["measured_at"].replace("Z", "+00:00"))
    rows, bars_of = {}, {}
    for c, rec in frozen["pairs"].items():
        bars_of[c] = [(datetime.fromisoformat(t), v) for t, v in rec["hourly"]]
        row = _judge(rec["info"], bars_of[c])
        ecb = rec["ecb"]
        fresh = ecb["value"] and (measured.date() - datetime.fromisoformat(ecb["date"]).date()).days <= ECB_MAX_AGE_DAYS
        row["t_prime_vs_ecb_pct"] = (
            round((row["t_prime"][1] - ecb["value"]) / ecb["value"] * 100.0, 4) if fresh and row["t_prime"] else None
        )
        row["ecb_published"] = bool(fresh)
        row["fields_ok"] = bool(rec["info"]["exchangeTimezoneName"]) and rec["info"]["quoteType"] == "CURRENCY"
        row["t_ok"] = not row["closed"] or (
            row["t_prime"] is not None and (not fresh or abs(row["t_prime_vs_ecb_pct"]) < ECB_GAP)
        )
        rows[c] = row
    rounds = [_judge(i, bars_of["USD"]) for i in frozen["eurusd_rounds"]]
    gaps = [abs(r["gap_pct"]) for r in rounds if r["gap_pct"] is not None]
    p_ok = len(gaps) == len(rounds) == ROUNDS and statistics.median(gaps) >= S
    others = [c for c, r in rows.items() if c != "USD" and r["closed"]]
    wide = [c for c in others if rows[c]["gap_pct"] is not None and abs(rows[c]["gap_pct"]) >= S]
    f_ok = all(r["fields_ok"] for r in rows.values())
    t_all = all(r["t_ok"] for r in rows.values())
    return {
        "measured_at": frozen["measured_at"],
        "f_pass": f_ok,
        "p_distinct_quotes": len({r["utc"] for r in rounds}),
        "p_median_abs_gap": statistics.median(gaps) if gaps else None,
        "p_pass": p_ok,
        "t_usd": rows["USD"]["t_ok"],
        "t_all": t_all,
        "c_closed": others,
        "c_ge_S": wide,
        "c_pass": bool(others) and len(wide) * 2 >= len(others) and t_all,
        "portfolio_rule": f_ok and p_ok and rows["USD"]["t_ok"],
        "cross_rule": f_ok and bool(others) and len(wide) * 2 >= len(others) and t_all,
        "rounds": rounds,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        result = analyse(json.load(fh))
    for r in result.pop("rounds"):
        sys.stdout.write(f"passage {json.dumps(r)}\n")
    for c, r in result.pop("rows").items():
        sys.stdout.write(f"{c} {json.dumps(r)}\n")
    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
