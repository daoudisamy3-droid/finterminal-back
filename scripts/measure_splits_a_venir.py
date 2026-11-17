"""Phase 0 de R57-0 — les splits à venir, monde, lus sur Yahoo visualization.

Protocole : `docs/phase0/splits-a-venir.md` (commité avant ce script). Trois temps :

    python -m scripts.measure_splits_a_venir --fetch   # réseau Yahoo, fige
    python -m scripts.measure_splits_a_venir --panel   # symboles du témoin
    python -m scripts.measure_splits_a_venir           # relit gel et témoin

`--fetch` sort en 3 sans rien écrire si Yahoo ne rend pas son `crumb` ou ne
répond pas en 200 : un refus réseau ne doit jamais se lire « aucun split ».
Sans gel, ou sans témoin MCP transcrit, la mesure sort en 3 aussi.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "splits-a-venir-brut.json"
WITNESS = DOCS / "splits-a-venir-temoin.json"
OUT = DOCS / "splits-a-venir.json"

#: Protocole §1.
URL = "https://query1.finance.yahoo.com/v1/finance/visualization"
COOKIE_URL = "https://fc.yahoo.com"
CRUMB_URL = "https://query1.finance.yahoo.com/v1/test/getcrumb"
WINDOWS = {"past": ("2026-10-19", "2026-11-16"), "future": ("2026-11-17", "2026-12-17")}
FIELDS = ("ticker", "companyshortname", "startdatetime", "optionable", "old_share_worth", "share_worth")
PAGE = 100
MAX_PAGES = 20
NEW_YORK = ZoneInfo("America/New_York")
PANEL_FIRST = 10
PANEL_NON_US = 5
DAYS_TOLERANCE = 3
RATIO_TOLERANCE = 0.005
#: Protocole §3.
C2_MIN_PLACES = 5
C3_MIN_SHARE = 0.80
C3_MAX_MUTE_SHARE = 1 / 3
C4_MIN_SHARE = 0.95
C5_AFTER = "2026-12-01"
C6_MAX_BYTES = 204_800


# ------------------------------------------------------------------ lecture des lignes


def ny_date(value: Any) -> str | None:
    """Date de `startdatetime` à l'heure de New York ; `None` si illisible.

    Millisecondes depuis l'époque, ou chaîne ISO avec fuseau. Une forme
    inconnue reste `None`, elle n'est jamais devinée."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        moment = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if moment.tzinfo is None:
            return None
    else:
        return None
    return moment.astimezone(NEW_YORK).date().isoformat()


def place(symbol: Any) -> str | None:
    """Suffixe après le dernier point, `US` sans point (§1). Jamais devinée."""
    if not isinstance(symbol, str) or not symbol.strip():
        return None
    return symbol.rsplit(".", 1)[1] if "." in symbol else "US"


def ratio(row: dict[str, Any]) -> float | None:
    """`share_worth / old_share_worth`, ou `None` si l'un n'est pas un nombre > 0."""
    new, old = row.get("share_worth"), row.get("old_share_worth")
    for v in (new, old):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            return None
    return new / old


def records(window: dict[str, Any]) -> list[dict[str, Any]]:
    ids = [c["id"] for c in window["columns"]]
    return [dict(zip(ids, row)) for row in window["rows"]]


def dedupe(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    seen: set[tuple[Any, Any]] = set()
    kept = []
    for r in rows:
        key = (r.get("ticker"), ny_date(r.get("startdatetime")))
        if key in seen:
            continue
        seen.add(key)
        kept.append(r)
    return kept, len(rows) - len(kept)


def panel(past: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les 10 premiers symboles distincts, puis 5 hors US de plus (§1)."""
    ordered = sorted(past, key=lambda r: (ny_date(r.get("startdatetime")) or "9999", str(r.get("ticker"))))
    first: list[dict[str, Any]] = []
    for r in ordered:
        if r.get("ticker") and all(p["ticker"] != r["ticker"] for p in first):
            first.append(r)
        if len(first) == PANEL_FIRST:
            break
    extra: list[dict[str, Any]] = []
    for r in ordered:
        if len(extra) == PANEL_NON_US:
            break
        if place(r.get("ticker")) not in (None, "US") and all(p["ticker"] != r["ticker"] for p in first + extra):
            extra.append(r)
    return first + extra


def witness_splits(entry: dict[str, Any]) -> list[tuple[str, float]]:
    """(date, rapport) des splits du témoin, transcrits du MCP.

    La forme dépend de la source (description de `ticker_dividends_splits`) :
    FMP sert `numerator`/`denominator`, yfinance un rapport seul, transcrit en
    `ratio` (§5.0 : tout le panel est sorti en yfinance)."""
    out = []
    for s in entry.get("splits") or []:
        num, den, r = s.get("numerator"), s.get("denominator"), s.get("ratio")
        if not s.get("date"):
            continue
        if isinstance(num, (int, float)) and isinstance(den, (int, float)) and num > 0 and den > 0:
            out.append((str(s["date"])[:10], num / den))
        elif isinstance(r, (int, float)) and not isinstance(r, bool) and r > 0:
            out.append((str(s["date"])[:10], float(r)))
    return out


def check(row: dict[str, Any], entry: dict[str, Any] | None) -> str:
    """`recoupé`, `désaccord` ou `muet` (§1)."""
    splits = witness_splits(entry or {})
    if not splits:
        return "muet"
    day, r = ny_date(row.get("startdatetime")), ratio(row)
    if day is None or r is None:
        return "désaccord"
    d0 = date.fromisoformat(day)
    for wd, wr in splits:
        if abs((date.fromisoformat(wd) - d0).days) <= DAYS_TOLERANCE and abs(wr / r - 1) <= RATIO_TOLERANCE:
            return "recoupé"
    return "désaccord"


def _share(hits: int, n: int) -> float | None:
    return round(hits / n, 3) if n else None


# ------------------------------------------------------------------ mesure


def measure(frozen: dict[str, Any], witness: dict[str, Any]) -> dict[str, Any]:
    win = frozen["windows"]
    raw = {name: records(w) for name, w in win.items()}
    rows, dupes = {}, {}
    for name, rs in raw.items():
        rows[name], dupes[name] = dedupe(rs)
    every = rows["past"] + rows["future"]

    c1 = all(set(FIELDS) <= {c["id"] for c in w["columns"]} and w["rows"] for w in win.values())
    places: dict[str, int] = {}
    for r in every:
        p = place(r.get("ticker"))
        if p:
            places[p] = places.get(p, 0) + 1

    by_symbol = {e["symbol"]: e for e in witness["symbols"]}
    checks = []
    for r in panel(rows["past"]):
        verdict = check(r, by_symbol.get(r["ticker"]))
        checks.append({
            "ticker": r["ticker"], "place": place(r["ticker"]), "date": ny_date(r.get("startdatetime")),
            "ratio": ratio(r), "verdict": verdict,
            "witness_source": (by_symbol.get(r["ticker"]) or {}).get("source"),
            "witness_near": [s for s in witness_splits(by_symbol.get(r["ticker"]) or {})
                             if ny_date(r.get("startdatetime")) and abs((date.fromisoformat(s[0]) - date.fromisoformat(ny_date(r.get("startdatetime")))).days) <= 30],
        })
    mute = sum(1 for c in checks if c["verdict"] == "muet")
    spoken = len(checks) - mute
    agreed = sum(1 for c in checks if c["verdict"] == "recoupé")
    c3_share = _share(agreed, spoken)
    mute_share = _share(mute, len(checks))

    readable = sum(1 for r in every if ratio(r) is not None)
    c4_share = _share(readable, len(every))
    unreadable_examples = [{f: r.get(f) for f in ("ticker", "old_share_worth", "share_worth")}
                           for r in every if ratio(r) is None][:20]

    future_dates = sorted(d for d in (ny_date(r.get("startdatetime")) for r in rows["future"]) if d)
    future_bytes = len(json.dumps(win["future"]["rows"], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    complete = {name: (w["total"] is not None and w["total"] == len(w["rows"])) for name, w in win.items()}
    reverse = sum(1 for r in every if (ratio(r) or 1) < 1)

    return {
        "rows_read": {n: len(r) for n, r in raw.items()},
        "duplicates": dupes,
        "rows": {n: len(r) for n, r in rows.items()},
        "C1": c1,
        "places": dict(sorted(places.items(), key=lambda kv: -kv[1])),
        "C2": len(places) >= C2_MIN_PLACES,
        "panel": checks, "panel_size": len(checks), "agreed": agreed, "mute": mute,
        "C3_share": c3_share, "mute_share": mute_share,
        "C3": c3_share is not None and c3_share >= C3_MIN_SHARE and mute_share is not None and mute_share <= C3_MAX_MUTE_SHARE,
        "C4_share": c4_share, "unreadable_examples": unreadable_examples,
        "C4": c4_share is not None and c4_share >= C4_MIN_SHARE,
        "reverse_splits": reverse,
        "future_first": future_dates[0] if future_dates else None,
        "future_last": future_dates[-1] if future_dates else None,
        "C5": bool(future_dates) and future_dates[-1] > C5_AFTER,
        "future_bytes_compact": future_bytes, "C6": future_bytes <= C6_MAX_BYTES,
        "complete": complete, "C7": all(complete.values()),
    }


# ------------------------------------------------------------------ réseau


def body_for(start: str, end: str, offset: int) -> dict[str, Any]:
    # R26-0 §5.0 : une date nue vaut minuit à New York ; fin incluse → `lt` le lendemain.
    after_end = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    return {
        "sortType": "ASC", "sortField": "startdatetime", "entityIdType": "splits",
        "includeFields": list(FIELDS), "size": PAGE, "offset": offset,
        "query": {"operator": "and", "operands": [
            {"operator": "gte", "operands": ["startdatetime", start]},
            {"operator": "lt", "operands": ["startdatetime", after_end]},
        ]},
    }


def result_of(payload: dict[str, Any]) -> dict[str, Any] | None:
    # Le total est porté par le résultat, à côté de `documents` (R26-0 §5.0).
    try:
        result = payload["finance"]["result"][0]
        result["documents"][0]
        return result
    except (KeyError, IndexError, TypeError):
        return None


def fetch() -> tuple[int, dict[str, Any] | None]:
    from curl_cffi import requests

    session = requests.Session(impersonate="chrome124")
    try:
        session.get(COOKIE_URL, timeout=30)  # pose le cookie ; le code rendu est sans objet
        crumb = session.get(CRUMB_URL, timeout=30)
    except Exception as exc:  # noqa: BLE001 — tout échec réseau sort en 3, nommé
        sys.stdout.write(f"Yahoo injoignable : {type(exc).__name__}\n")
        return 3, None
    if crumb.status_code != 200 or not crumb.text.strip() or "<" in crumb.text:
        sys.stdout.write(f"crumb refuse ({crumb.status_code}) : rien n'est ecrit\n")
        return 3, None
    out: dict[str, Any] = {}
    for name, (start, end) in WINDOWS.items():
        columns, rows, total = None, [], None
        for n in range(MAX_PAGES):
            try:
                resp = session.post(URL, params={"lang": "en-US", "region": "US", "crumb": crumb.text.strip()},
                                    json=body_for(start, end, n * PAGE), timeout=60)
            except Exception as exc:  # noqa: BLE001
                sys.stdout.write(f"Yahoo injoignable : {type(exc).__name__}\n")
                return 3, None
            if resp.status_code != 200:
                sys.stdout.write(f"Yahoo en {resp.status_code} : rien n'est ecrit ({resp.text[:300]!r})\n")
                return 3, None
            result = result_of(resp.json())
            if result is None:
                sys.stdout.write("reponse Yahoo sans document : rien n'est ecrit\n")
                return 3, None
            doc = result["documents"][0]
            columns = columns or doc.get("columns") or []
            page = doc.get("rows") or []
            rows.extend(page)
            total = result.get("total", total)
            if not page or len(page) < PAGE or (total is not None and len(rows) >= total):
                break
        out[name] = {"start": start, "end": end, "columns": columns, "rows": rows, "total": total, "pages": n + 1}
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return 0, {"read_at": read_at, "url": URL, "fields": list(FIELDS), "windows": out}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit Yahoo et fige")
    ap.add_argument("--panel", action="store_true", help="symboles du temoin a lire au MCP")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        code, frozen = fetch()
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("pas de gel : lancer --fetch depuis le poste\n")
        return 3
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    if args.panel or args.fetch:
        past, _ = dedupe(records(frozen["windows"]["past"]))
        sys.stdout.write(" ".join(r["ticker"] for r in panel(past)) + "\n")
        return 0
    if not WITNESS.exists():
        sys.stdout.write("pas de temoin : lire --panel au MCP et le transcrire\n")
        return 3
    result = measure(frozen, json.loads(WITNESS.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C3", "C4", "C5", "C6", "C7")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
