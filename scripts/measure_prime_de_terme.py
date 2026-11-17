"""Phase 0 de R58 — la prime de terme à 10 ans (Kim-Wright, FRED `THREEFYTP10`).

    .venv/Scripts/python -m scripts.measure_prime_de_terme --fetch   # lit le réseau, fige le brut
    .venv/Scripts/python -m scripts.measure_prime_de_terme           # relit le brut, écrit les résultats

**LECTURE SEULE.** Aucune base, aucune écriture dans `app/`. Protocole et
critères dans `docs/phase0/prime-de-terme.md`, commité avant toute lecture.

Trois exports publics de FRED, sans clé : la prime (`THREEFYTP10`), le
rendement ajusté du même modèle (`THREEFY10`) et le rendement observé du
Trésor (`DGS10`) ; plus la fiche publique de la prime, qui porte « Updated »
et les unités que l'export ne porte pas.

Lu par `curl_cffi` : `urllib` reste pendu sur `fred.stlouisfed.org` (mesuré au
lot 6b-2, `docs/doctrine-agent.md`). Depuis une session cloud, l'hôte sort en
`CONNECT 403` (mesuré le 2026-11-17 à 23:05 UTC) : la lecture se fait sur le
poste.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BRUT = Path("docs/phase0/prime-de-terme-brut.json")
OUT = Path("docs/phase0/prime-de-terme.json")

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
FRED_PAGE = "https://fred.stlouisfed.org/series/THREEFYTP10"
SERIES = {"premium": "THREEFYTP10", "fitted": "THREEFY10", "observed": "DGS10"}
#: Début de la fenêtre des critères C3 et C4 (§3).
SINCE = "2000-01-03"

# Seuils du §3, recopiés tels quels.
C1_POINTS_MIN = 1000
C2_AGE_DAYS_MAX = 30
C3_GAP_SHARE_MAX = 0.05
C4_TOL_PT = 0.25
C4_SHARE_MIN = 0.95
C6_BYTES_MAX = 20 * 1024
C6_POINTS = 120

EXIT_OK = 0
EXIT_NO_DATA = 3


# --------------------------------------------------------------------------- lecture


def _get(url: str) -> tuple[int, bytes, float]:
    from curl_cffi import requests

    t0 = time.perf_counter()
    resp = requests.get(url, impersonate="chrome124", timeout=120)
    return resp.status_code, resp.content, round(time.perf_counter() - t0, 2)


def parse_csv(text: str) -> list[list[Any]]:
    """Lignes `[date, valeur]` ; un `.` ou une case vide est une ABSENCE, pas un 0."""
    rows: list[list[Any]] = []
    for line in text.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2 or parts[1].strip() in ("", "."):
            continue
        rows.append([parts[0].strip(), float(parts[1])])
    return rows


def parse_page(html: str) -> dict[str, str | None]:
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    updated = re.search(r"Updated: ([A-Z][a-z]{2} \d{1,2}, \d{4}(?: [\d:]+ [AP]M [A-Z]{3})?)", text)
    units = re.search(r"Units: ([A-Za-z ,]+?)(?: Frequency|,? Not Seasonally| Seasonal)", text)
    return {
        "updated": updated.group(1) if updated else None,
        "units": units.group(1).strip() if units else None,
    }


def fetch() -> dict[str, Any]:
    brut: dict[str, Any] = {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    for key, series_id in SERIES.items():
        url = FRED_CSV.format(series_id=series_id)
        status, body, secs = _get(url)
        brut[key] = {
            "url": url,
            "status": status,
            "seconds": secs,
            "rows": parse_csv(body.decode("utf-8")) if status == 200 else None,
        }
    status, body, secs = _get(FRED_PAGE)
    brut["page"] = {"url": FRED_PAGE, "status": status, "seconds": secs}
    if status == 200:
        brut["page"].update(parse_page(body.decode("utf-8", "replace")))
    return brut


# --------------------------------------------------------------------------- analyse


def weekday_gap_share(rows: list[list[Any]], since: str, until: str) -> dict[str, Any]:
    """Part des jours du lundi au vendredi sans valeur, de `since` à `until` inclus."""
    have = {d for d, _ in rows}
    d, end = date.fromisoformat(since), date.fromisoformat(until)
    expected = missing = 0
    while d <= end:
        if d.weekday() < 5:
            expected += 1
            missing += d.isoformat() not in have
        d += timedelta(days=1)
    return {
        "weekdays": expected,
        "missing": missing,
        "share": round(missing / expected, 4) if expected else None,
    }


def fit_gap(fitted: list[list[Any]], observed: list[list[Any]], since: str) -> dict[str, Any]:
    """Écart |ajusté − observé| sur les jours communs depuis `since`."""
    obs = {d: v for d, v in observed if d >= since}
    gaps = [abs(v - obs[d]) for d, v in fitted if d >= since and d in obs]
    if not gaps:
        return {"days": 0, "share_within": None, "max": None}
    return {
        "days": len(gaps),
        "share_within": round(sum(g <= C4_TOL_PT for g in gaps) / len(gaps), 4),
        "max": round(max(gaps), 4),
    }


def payload_bytes(rows: list[list[Any]], n: int = C6_POINTS) -> int:
    """Poids au format SERVI : JSON compact, les plus récents d'abord (doctrine, lot 10a-3)."""
    last = [{"date": d, "value": v} for d, v in reversed(rows[-n:])]
    return len(json.dumps(last, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def analyse(brut: dict[str, Any]) -> dict[str, Any]:
    prem = brut["premium"]
    rows = prem.get("rows") or []
    read_day = brut["read_at"][:10]
    out: dict[str, Any] = {"read_at": brut["read_at"], "page": brut.get("page")}

    c1 = prem["status"] == 200 and len(rows) >= C1_POINTS_MIN
    out["C1"] = {"status": prem["status"], "points": len(rows), "first": rows[0][0] if rows else None, "ok": c1}

    last = rows[-1] if rows else None
    age = (date.fromisoformat(read_day) - date.fromisoformat(last[0])).days if last else None
    out["C2"] = {"last": last, "age_days": age, "ok": age is not None and age <= C2_AGE_DAYS_MAX}

    gap = weekday_gap_share(rows, SINCE, last[0]) if last else None
    out["C3"] = {**(gap or {}), "ok": bool(gap) and gap["share"] is not None and gap["share"] <= C3_GAP_SHARE_MAX}

    fitted, observed = brut["fitted"].get("rows"), brut["observed"].get("rows")
    if fitted and observed:
        fg = fit_gap(fitted, observed, SINCE)
        out["C4"] = {**fg, "ok": fg["share_within"] is not None and fg["share_within"] >= C4_SHARE_MIN}
    else:
        # §3 : C4 informe la note servie, il ne bloque pas ; son absence se nomme.
        out["C4"] = {"ok": None, "reason": "fitted_or_observed_unavailable",
                     "fitted_status": brut["fitted"]["status"], "observed_status": brut["observed"]["status"]}

    out["C5"] = {"seconds": prem.get("seconds"), "ok": prem.get("seconds") is not None and prem["seconds"] <= 5}
    size = payload_bytes(rows) if rows else None
    out["C6"] = {"bytes": size, "points": min(len(rows), C6_POINTS), "ok": size is not None and size <= C6_BYTES_MAX}

    if fitted:
        by_day = dict(fitted)
        exp = [[d, round(by_day[d] - v, 4)] for d, v in rows if d in by_day]
        out["S_expected_path"] = {"days": len(exp), "last": exp[-1] if exp else None}

    blocking = ("C1", "C2", "C3", "C5", "C6")
    out["verdict"] = "servir" if all(out[k]["ok"] for k in blocking) else "ne_pas_servir"
    out["failed"] = [k for k in blocking if not out[k]["ok"]]
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true", help="lit FRED et fige le brut")
    args = p.parse_args(argv)

    if args.fetch:
        brut = fetch()
        if brut["premium"]["status"] != 200:
            sys.stdout.write(f"FRED repond {brut['premium']['status']} : rien de fige\n")
            return EXIT_NO_DATA
        BRUT.write_text(json.dumps(brut, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    if not BRUT.exists():
        sys.stdout.write(f"{BRUT} absent : lancer --fetch sur le poste\n")
        return EXIT_NO_DATA
    out = analyse(json.loads(BRUT.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"verdict {out['verdict']} ; criteres tombes {out['failed']}\n")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
