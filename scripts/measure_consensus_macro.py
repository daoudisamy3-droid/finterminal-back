"""Phase 0 de R26-0 — consensus, réel et précédent des publications macro.

Protocole : `docs/phase0/consensus-macro.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_consensus_macro --fetch   # réseau Yahoo, fige
    python -m scripts.measure_consensus_macro           # relit le figé

`--fetch` sort en 3 sans rien écrire si Yahoo ne rend pas son `crumb` ou ne
répond pas en 200 : un refus réseau ne doit jamais se lire « Yahoo n'a pas ces
publications ». Sans gel, la mesure sort en 3 aussi. Le témoin FRED
(`consensus-macro-fred.json`) est déjà figé, par le MCP, et ne se relit pas.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FRED = DOCS / "consensus-macro-fred.json"
FROZEN = DOCS / "consensus-macro-brut.json"
OUT = DOCS / "consensus-macro.json"

#: Protocole §1.
URL = "https://query1.finance.yahoo.com/v1/finance/visualization"
COOKIE_URL = "https://fc.yahoo.com"
CRUMB_URL = "https://query1.finance.yahoo.com/v1/test/getcrumb"
WINDOWS = {"past": ("2026-11-02", "2026-11-16"), "future": ("2026-11-17", "2026-12-17")}
FIELDS = (
    "econ_release", "country_code", "startdatetime", "period",
    "after_release_actual", "consensus_estimate", "prior_release_actual",
    "originally_reported_actual",
)
PAGE = 100
MAX_PAGES = 20
NEW_YORK = ZoneInfo("America/New_York")
PATTERNS = {
    "CPI": r"\bcpi\b",
    "PPI": r"\bppi\b",
    "EMPLOYMENT": r"non-?farm payrolls|unemployment rate",
    "GDP": r"\bgdp\b",
    "PCE": r"\bpce\b|personal (income|consumption|spending)",
    "RETAIL_SALES": r"retail sales",
    "JOLTS": r"jolts",
    "JOBLESS_CLAIMS": r"jobless|initial claims|continuing claims",
    "INDUSTRIAL_PRODUCTION": r"industrial production|capacity util",
    "CONSUMER_SENTIMENT": r"mich|consumer sentiment",
    "HOUSING_STARTS": r"housing starts|building permits",
}
#: Protocole §3.
C2_MIN_COUNTRIES = 10
C3_MIN_SHARE = 0.80
C4_MIN_SHARE = 0.70
C5_MIN_SHARE = 0.90
C7_MAX_BYTES = 204_800
VALUES = ("after_release_actual", "consensus_estimate", "prior_release_actual")


# ------------------------------------------------------------------ lecture des lignes


def ny_date(value: Any) -> str | None:
    """Date de `startdatetime` à l'heure de New York ; `None` si illisible.

    Yahoo n'écrit pas la forme : millisecondes depuis l'époque, ou chaîne ISO.
    Une forme inconnue reste `None`, elle n'est jamais devinée."""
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


def records(window: dict[str, Any]) -> list[dict[str, Any]]:
    ids = [c["id"] for c in window["columns"]]
    return [dict(zip(ids, row)) for row in window["rows"]]


def matches(key: str, name: Any) -> bool:
    return isinstance(name, str) and re.search(PATTERNS[key], name, re.IGNORECASE) is not None


def _filled(value: Any) -> bool:
    # `null ≠ 0` : un 0 est une mesure, une chaîne vide est une absence.
    return value is not None and value != ""


def _share(hits: int, n: int) -> float | None:
    return round(hits / n, 3) if n else None


# ------------------------------------------------------------------ mesure


def measure(frozen: dict[str, Any], fred: dict[str, Any]) -> dict[str, Any]:
    win = frozen["windows"]
    rows = {name: records(w) for name, w in win.items()}
    every = rows["past"] + rows["future"]

    c1 = all(set(FIELDS) <= {c["id"] for c in w["columns"]} and w["rows"] for w in win.values())
    countries = sorted({r.get("country_code") for r in every if r.get("country_code")})

    us_by_date: dict[str, list[dict[str, Any]]] = {}
    for r in every:
        if r.get("country_code") == "US":
            day = ny_date(r.get("startdatetime"))
            if day:
                us_by_date.setdefault(day, []).append(r)
    matched: list[dict[str, Any]] = []
    per_release = []
    for rel in fred["releases"]:
        hits = [r for r in us_by_date.get(rel["date"], []) if matches(rel["key"], r.get("econ_release"))]
        per_release.append({
            "date": rel["date"], "key": rel["key"], "matched": [h.get("econ_release") for h in hits],
            "us_names_that_day": None if hits else sorted({str(r.get("econ_release")) for r in us_by_date.get(rel["date"], [])}),
        })
        matched.extend(hits)
    n_matched_releases = sum(1 for p in per_release if p["matched"])

    consensus = sum(1 for r in matched if _filled(r.get("consensus_estimate")))
    past = rows["past"]
    actual = sum(1 for r in past if _filled(r.get("after_release_actual")))
    prior = sum(1 for r in past if _filled(r.get("prior_release_actual")))

    types: dict[str, dict[str, int]] = {f: {} for f in VALUES}
    text_examples: list[Any] = []
    for r in every:
        for f in VALUES:
            v = r.get(f)
            t = "null" if v is None else type(v).__name__
            types[f][t] = types[f].get(t, 0) + 1
            if isinstance(v, str) and len(text_examples) < 20:
                text_examples.append({"field": f, "value": v, "release": r.get("econ_release")})
    c6 = all(set(t) <= {"null", "int", "float"} for t in types.values())

    future_bytes = len(json.dumps(win["future"]["rows"], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    complete = {name: (w["total"] is not None and w["total"] == len(w["rows"])) for name, w in win.items()}

    c3_share = _share(n_matched_releases, len(fred["releases"]))
    c4_share = _share(consensus, len(matched))
    actual_share, prior_share = _share(actual, len(past)), _share(prior, len(past))
    return {
        "rows": {name: len(r) for name, r in rows.items()},
        "C1": c1,
        "countries": countries, "C2": len(countries) >= C2_MIN_COUNTRIES,
        "releases": per_release, "releases_matched": n_matched_releases, "releases_total": len(fred["releases"]),
        "C3_share": c3_share, "C3": c3_share is not None and c3_share >= C3_MIN_SHARE,
        "matched_rows": len(matched), "consensus_filled": consensus,
        "C4_share": c4_share, "C4": c4_share is not None and c4_share >= C4_MIN_SHARE,
        "past_actual_share": actual_share, "past_prior_share": prior_share,
        "C5": None not in (actual_share, prior_share) and min(actual_share, prior_share) >= C5_MIN_SHARE,
        "value_types": types, "text_examples": text_examples, "C6": c6,
        "future_bytes_compact": future_bytes, "C7": future_bytes <= C7_MAX_BYTES,
        "complete": complete, "C8": all(complete.values()),
    }


# ------------------------------------------------------------------ réseau


def body_for(start: str, end: str, offset: int) -> dict[str, Any]:
    # Mesuré au premier `--fetch`, le 2026-11-17 à 21:35 UTC (§5.0) :
    # `startDateTime` sort en 400 « sort field is not a field », seul
    # `startdatetime` est admis. Et une date nue vaut MINUIT À NEW YORK :
    # `lte 2026-11-16` arrête la fenêtre au début du 16 (260 lignes contre 299
    # avec `lt 2026-11-17`). La fin des fenêtres du §1 est un jour inclus, donc
    # `lt` le lendemain.
    after_end = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    return {
        "sortType": "ASC", "sortField": "startdatetime", "entityIdType": "economic_event",
        "includeFields": list(FIELDS), "size": PAGE, "offset": offset,
        "query": {"operator": "and", "operands": [
            {"operator": "gte", "operands": ["startdatetime", start]},
            {"operator": "lt", "operands": ["startdatetime", after_end]},
        ]},
    }


def result_of(payload: dict[str, Any]) -> dict[str, Any] | None:
    # Le total déclaré est porté par le résultat, à côté de `documents`, et non
    # par le document (mesuré le 2026-11-17 : `total` 260, document sans total).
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
                sys.stdout.write(f"Yahoo en {resp.status_code} : rien n'est ecrit\n")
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
    fred = json.loads(FRED.read_text(encoding="utf-8"))
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")), fred)
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(" | ".join(f"{c} {result[c]}" for c in ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
