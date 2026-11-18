"""Phase 0 de R61 — les valeurs telles que publiées à l'époque (ALFRED).

    .venv/Scripts/python -m scripts.measure_alfred_revisions --fetch   # lit le réseau, fige le brut
    .venv/Scripts/python -m scripts.measure_alfred_revisions           # relit le brut, écrit les résultats

**LECTURE SEULE.** Aucune base, aucune écriture dans `app/`. Protocole et
critères dans `docs/phase0/alfred-revisions.md`, commité avant toute lecture.

Sans clé : la liste des millésimes vient du formulaire de la page de
téléchargement d'ALFRED, les millésimes de `alfredgraph.csv` (plusieurs
colonnes par requête), la série actuelle de `fredgraph.csv`. Lu par
`curl_cffi` : `urllib` reste pendu sur les hôtes de la Fed de Saint-Louis
(mesuré au lot 6b-2, `docs/doctrine-agent.md`).
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BRUT = Path("docs/phase0/alfred-revisions-brut.json")
OUT = Path("docs/phase0/alfred-revisions.json")

PAGE = "https://alfred.stlouisfed.org/series/downloaddata?seid={sid}"
ALFRED_CSV = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"

#: Panel du §2 : clé servie -> (série, grandeur comparée).
#: `diff` variation d'un mois en unités, `pct` en %, `level` la valeur publiée.
PANEL: dict[str, tuple[str, str]] = {
    "NONFARM_PAYROLLS": ("PAYEMS", "diff"),
    "GDP": ("A191RL1Q225SBEA", "level"),
    "UNEMPLOYMENT": ("UNRATE", "level"),
    "CPI": ("CPIAUCSL", "pct"),
    "RETAIL_SALES": ("RSAFS", "pct"),
    "INDUSTRIAL_PRODUCTION": ("INDPRO", "pct"),
}
#: Séries dont la grandeur est toujours positive : pas de changement de signe.
UNSIGNED = {"UNRATE"}

# Bornes du §1-§3, recopiées telles quelles.
VINTAGES_FROM = "2016-01-01"
COLUMNS_FROM = "2015-10-01"
WINDOW_FROM = "2016-01-01"
MIN_AGE_DAYS = 90
#: Mesuré le 2026-11-18 à 02:37 UTC : `alfredgraph.csv` ne rend que les 12
#: PREMIÈRES colonnes demandées (18 demandées, 12 rendues, HTTP 200, aucune
#: erreur). Le premier passage, par 40, a ainsi perdu 28 millésimes sur 40 sans
#: le voir ; chaque requête vérifie désormais ses colonnes (C1).
BATCH = 10
EPS_NONZERO = 1e-6
C2_SHARE_MIN = 0.95
C3_TOL = 1e-9
C4_BYTES_MAX = 20 * 1024
C4_POINTS = 120

EXIT_OK = 0
EXIT_NO_DATA = 3


# --------------------------------------------------------------------------- lecture


def _get(url: str) -> tuple[int, bytes, float]:
    from curl_cffi import requests

    t0 = time.perf_counter()
    resp = requests.get(url, impersonate="chrome124", timeout=120)
    return resp.status_code, resp.content, round(time.perf_counter() - t0, 2)


def parse_vintage_options(html: str) -> list[str]:
    """Millésimes du formulaire `form[selected_vintage_dates][]`, triés."""
    m = re.search(r'name="form\[selected_vintage_dates\]\[\]"[^>]*>(.*?)</select>', html, re.S)
    if not m:
        return []
    return sorted(set(re.findall(r'<option value="(\d{4}-\d{2}-\d{2})"', m.group(1))))


def parse_multi_csv(text: str) -> dict[str, dict[str, float]]:
    """`{millésime: {date: valeur}}` ; colonne `S_AAAAMMJJ`, case vide = absence."""
    lines = text.splitlines()
    if not lines:
        return {}
    heads = lines[0].split(",")[1:]
    vintages = []
    for h in heads:
        tag = h.rsplit("_", 1)[-1]
        vintages.append(f"{tag[:4]}-{tag[4:6]}-{tag[6:8]}")
    out: dict[str, dict[str, float]] = {v: {} for v in vintages}
    for line in lines[1:]:
        parts = line.split(",")
        for v, cell in zip(vintages, parts[1:]):
            cell = cell.strip()
            if cell not in ("", "."):
                out[v][parts[0].strip()] = float(cell)
    return out


def parse_csv(text: str) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for line in text.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2 or parts[1].strip() in ("", "."):
            continue
        rows.append([parts[0].strip(), float(parts[1])])
    return rows


def compress(columns: dict[str, dict[str, float]]) -> dict[str, list[list[Any]]]:
    """Par date d'observation, les seuls `[millésime, valeur]` où la valeur change."""
    hist: dict[str, list[list[Any]]] = {}
    for v in sorted(columns):
        for d, x in columns[v].items():
            h = hist.setdefault(d, [])
            if not h or h[-1][1] != x:
                h.append([v, x])
    return {d: hist[d] for d in sorted(hist)}


def fetch_series(sid: str) -> dict[str, Any]:
    status, body, secs = _get(PAGE.format(sid=sid))
    rec: dict[str, Any] = {"page": {"status": status, "seconds": secs, "bytes": len(body)}, "requests": []}
    vintages = parse_vintage_options(body.decode("utf-8", "replace")) if status == 200 else []
    rec["vintages_all"] = len(vintages)
    rec["vintages_first"] = vintages[0] if vintages else None
    used = [v for v in vintages if v >= VINTAGES_FROM]
    rec["vintages_used"] = used
    columns: dict[str, dict[str, float]] = {}
    for i in range(0, len(used), BATCH):
        part = used[i:i + BATCH]
        url = (f"{ALFRED_CSV}?id={','.join([sid] * len(part))}"
               f"&vintage_date={','.join(part)}&cosd={','.join([COLUMNS_FROM] * len(part))}")
        st, b, s = _get(url)
        got = parse_multi_csv(b.decode("utf-8")) if st == 200 else {}
        rec["requests"].append({"status": st, "seconds": s, "bytes": len(b), "columns": len(part),
                                "columns_returned": sorted(got) == sorted(part)})
        columns.update(got)
    rec["history"] = compress(columns)
    st, b, s = _get(FRED_CSV.format(sid=sid))
    rec["current"] = {"status": st, "seconds": s, "rows": parse_csv(b.decode("utf-8")) if st == 200 else None}
    return rec


def fetch() -> dict[str, Any]:
    brut: dict[str, Any] = {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "series": {}}
    for key, (sid, _) in PANEL.items():
        brut["series"][key] = {"series_id": sid, **fetch_series(sid)}
    return brut


# --------------------------------------------------------------------------- analyse


def value_at(history: list[list[Any]], vintage: str) -> float | None:
    """Valeur connue au millésime `vintage` : la dernière entrée qui ne le dépasse pas."""
    val = None
    for v, x in history:
        if v > vintage:
            break
        val = x
    return val


def quantity(hist: dict[str, list[list[Any]]], dates: list[str], i: int, vintage: str, kind: str) -> float | None:
    """La grandeur du §2 pour `dates[i]`, toute entière lue dans le même millésime."""
    x = value_at(hist[dates[i]], vintage)
    if kind == "level" or x is None:
        return x
    if i == 0:
        return None
    prev = value_at(hist[dates[i - 1]], vintage)
    if prev is None:
        return None
    if kind == "diff":
        return round(x - prev, 6)
    return round(100 * (x / prev - 1), 6) if prev else None


def _stats(revs: list[tuple[str, float, float, float]], signed: bool) -> dict[str, Any]:
    """`revs` : (date, première, dernière, révision)."""
    if not revs:
        return {"n": 0}
    absr = sorted(abs(r) for *_, r in revs)
    top = max(revs, key=lambda t: abs(t[3]))
    scale = statistics.fmean(abs(t[2]) for t in revs)
    mean_abs = statistics.fmean(absr)
    out = {
        "n": len(revs),
        "mean_abs": round(mean_abs, 4),
        "median_abs": round(statistics.median(absr), 4),
        "p90_abs": round(absr[min(len(absr) - 1, int(0.9 * len(absr)))], 4),
        "max_abs": round(abs(top[3]), 4),
        "max_date": top[0],
        "mean_signed": round(statistics.fmean(t[3] for t in revs), 4),
        "share_nonzero": round(sum(a > EPS_NONZERO for a in absr) / len(absr), 4),
        "scale_mean_abs_latest": round(scale, 4),
        "ratio_to_scale": round(mean_abs / scale, 4) if scale else None,
    }
    # §2 : un changement de signe n'a de sens que sur une variation ou une
    # croissance ; un taux de chômage est toujours positif.
    out["sign_flips"] = sum(1 for _, f, l, _ in revs if f * l < 0) if signed else None
    return out


def analyse_series(rec: dict[str, Any], kind: str, read_day: str) -> dict[str, Any]:
    reqs = rec.get("requests") or []
    # Une requête en 200 qui rend moins de colonnes que demandé est une lecture
    # incomplète (plafond de 12, voir `BATCH`) : elle fait tomber C1.
    short = sum(r["status"] == 200 and not r.get("columns_returned") for r in reqs)
    c1 = (rec["page"]["status"] == 200 and rec["vintages_all"] > 0
          and all(r["status"] == 200 for r in reqs) and not short)
    out: dict[str, Any] = {
        "series_id": rec["series_id"],
        "S1": {"vintages_all": rec["vintages_all"], "vintages_first": rec["vintages_first"],
               "vintages_since_2016": len(rec["vintages_used"]),
               "vintages_last": rec["vintages_used"][-1] if rec["vintages_used"] else None},
        "C1": {"page_status": rec["page"]["status"], "requests": len(reqs),
               "requests_not_200": sum(r["status"] != 200 for r in reqs),
               "requests_short": short, "ok": c1},
        "S6": {"requests": len(reqs) + 2,
               "seconds": round(rec["page"]["seconds"] + sum(r["seconds"] for r in reqs) + (rec["current"].get("seconds") or 0), 2),
               "bytes": rec["page"]["bytes"] + sum(r["bytes"] for r in reqs)},
    }
    hist = rec["history"]
    dates = sorted(hist)
    latest_v = rec["vintages_used"][-1] if rec["vintages_used"] else None
    cutoff = (date.fromisoformat(read_day) - timedelta(days=MIN_AGE_DAYS)).isoformat()
    rows, missing = [], []
    for i, d in enumerate(dates):
        if d < WINDOW_FROM:
            continue
        v0 = hist[d][0][0]
        if v0 > cutoff:
            continue
        first = quantity(hist, dates, i, v0, kind)
        last = quantity(hist, dates, i, latest_v, kind) if latest_v else None
        if first is None or last is None:
            missing.append(d)
            continue
        rows.append((d, v0, first, last))
    n_win = len(rows) + len(missing)
    share = round(len(rows) / n_win, 4) if n_win else None
    out["C2"] = {"window": n_win, "complete": len(rows), "missing": missing, "share": share,
                 "ok": share is not None and share >= C2_SHARE_MIN}

    cur = rec["current"].get("rows")
    if cur and latest_v:
        now = dict(cur)
        common = [d for d in dates if d >= WINDOW_FROM and d in now and value_at(hist[d], latest_v) is not None]
        diff = [d for d in common if abs(value_at(hist[d], latest_v) - now[d]) > C3_TOL]
        out["C3"] = {"common": len(common), "differ": len(diff), "first_differ": diff[:5],
                     "ok": bool(common) and not diff}
    else:
        out["C3"] = {"ok": False, "reason": "current_unavailable", "status": rec["current"]["status"]}

    revs = [(d, f, l, round(l - f, 6)) for d, _, f, l in rows]
    signed = rec["series_id"] not in UNSIGNED
    out["S3"] = _stats(revs, signed)
    out["S5_without_2020"] = _stats([t for t in revs if not t[0].startswith("2020")], signed)
    served = [{"date": d, "first_release_date": v0, "first": f, "latest": l, "revision": round(l - f, 6)}
              for d, v0, f, l in reversed(rows[-C4_POINTS:])]
    size = len(json.dumps(served, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    out["C4"] = {"points": len(served), "bytes": size, "ok": bool(served) and size <= C4_BYTES_MAX}
    out["window"] = {"from": rows[0][0] if rows else None, "to": rows[-1][0] if rows else None, "cutoff": cutoff}
    blocking = ("C1", "C2", "C3", "C4")
    out["failed"] = [k for k in blocking if not out[k]["ok"]]
    out["verdict"] = "servir" if not out["failed"] else "ne_pas_servir"
    return out


def analyse(brut: dict[str, Any]) -> dict[str, Any]:
    read_day = brut["read_at"][:10]
    per = {key: analyse_series(brut["series"][key], PANEL[key][1], read_day)
           for key in PANEL if key in brut["series"]}
    servable = [k for k, v in per.items() if v["verdict"] == "servir"]
    return {"read_at": brut["read_at"], "series": per, "servable": servable,
            "verdict": "servir" if servable else "bloque"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true", help="lit ALFRED et fige le brut")
    args = p.parse_args(argv)

    if args.fetch:
        brut = fetch()
        if not any(s["vintages_all"] for s in brut["series"].values()):
            sys.stdout.write("aucune liste de millesimes lue : rien de fige\n")
            return EXIT_NO_DATA
        BRUT.write_text(json.dumps(brut, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    if not BRUT.exists():
        sys.stdout.write(f"{BRUT} absent : lancer --fetch sur le poste\n")
        return EXIT_NO_DATA
    out = analyse(json.loads(BRUT.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"verdict {out['verdict']} ; servables {out['servable']}\n")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
