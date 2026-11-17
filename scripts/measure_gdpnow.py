"""Phase 0 de R24 — GDPNow : est-ce une bonne idée de servir une estimation de modèle ?

    .venv/Scripts/python -m scripts.measure_gdpnow --fetch   # lit le réseau, fige le brut
    .venv/Scripts/python -m scripts.measure_gdpnow           # relit le brut, écrit les résultats

**LECTURE SEULE.** Aucune base, aucune écriture dans `app/`. Protocole et
critères dans `docs/phase0/gdpnow.md`, commité avant la mesure (`22a047c`).

Deux sources, sans clé :

- l'export public de FRED (`fredgraph.csv`) et la fiche publique de la série,
  qui porte la date « Updated » que l'export ne porte pas ;
- le classeur du modèle publié par l'Atlanta Fed, qui DATE chaque estimation
  lui-même et tient le palmarès du modèle contre l'estimation avancée du BEA.
  Il remplace ici les millésimes d'ALFRED, qui exigent la clé FRED absente du
  poste.

Lu par `curl_cffi` : `urllib` reste pendu sur `fred.stlouisfed.org` (mesuré au
lot 6b-2, `docs/doctrine-agent.md`).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

BRUT = Path("docs/phase0/gdpnow-brut.json")
OUT = Path("docs/phase0/gdpnow.json")

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
FRED_PAGE = "https://fred.stlouisfed.org/series/GDPNOW"
ATLANTA_XLSX = (
    "https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/"
    "research-and-data/data/gdpnow/GDPTrackingModelDataAndForecasts.xlsx"
)
#: Croissance du PIB réel, taux annualisé, au millésime courant (BEA via FRED).
BEA_GROWTH = "A191RL1Q225SBEA"
#: Premier trimestre du palmarès de l'Atlanta Fed (onglet `ReadMe`).
SINCE = "2011-07-01"

# Seuils du §3, recopiés tels quels.
C1_MAE_MAX = 1.0
C1_SIGN_MIN = 0.90
C2_GAIN_MIN = 0.25
C3_DAYS_MAX = 1
C4_DAYS_MAX = 3
C5_AGREE_MIN = 0.95
C6_BYTES_MAX = 20 * 1024
MATCH_TOL = 1e-3

EXIT_OK = 0
EXIT_NO_DATA = 3


# --------------------------------------------------------------------------- lecture


def _get(url: str) -> tuple[int, bytes, float]:
    from curl_cffi import requests

    t0 = time.perf_counter()
    resp = requests.get(url, impersonate="chrome124", timeout=180)
    return resp.status_code, resp.content, round(time.perf_counter() - t0, 2)


def _csv(text: str, since: str | None = None) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for line in text.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2 or parts[1].strip() in ("", "."):
            continue
        if since and parts[0] < since:
            continue
        rows.append([parts[0].strip(), float(parts[1])])
    return rows


def _iso(v: Any) -> str | None:
    return v.date().isoformat() if isinstance(v, datetime) else None


def fetch() -> dict[str, Any]:
    import openpyxl

    brut: dict[str, Any] = {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    for key, series_id, since in (("fred_gdpnow", "GDPNOW", None), ("fred_bea", BEA_GROWTH, SINCE)):
        status, body, secs = _get(FRED_CSV.format(series_id=series_id))
        brut[key] = {
            "url": FRED_CSV.format(series_id=series_id),
            "status": status,
            "seconds": secs,
            "rows": _csv(body.decode("utf-8"), since) if status == 200 else None,
        }

    status, body, secs = _get(FRED_PAGE)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body.decode("utf-8", "replace")))
    updated = re.search(r"Updated: ([A-Z][a-z]{2} \d{1,2}, \d{4} [\d:]+ [AP]M [A-Z]{3})", text)
    nxt = re.search(r"Next Release Date: ([A-Z][a-z]{2} \d{1,2}, \d{4})", text)
    brut["fred_page"] = {
        "url": FRED_PAGE,
        "status": status,
        "updated": updated.group(1) if updated else None,
        "next_release": nxt.group(1) if nxt else None,
    }

    status, body, secs = _get(ATLANTA_XLSX)
    atl: dict[str, Any] = {
        "url": ATLANTA_XLSX,
        "status": status,
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "download_seconds": secs,
    }
    brut["atlanta"] = atl
    if status != 200:
        return brut

    t0 = time.perf_counter()
    wb = openpyxl.load_workbook(io.BytesIO(body), read_only=True, data_only=True)

    track: list[dict[str, Any]] = []
    for row in list(wb["TrackRecord"].iter_rows(values_only=True))[1:]:
        if not isinstance(row[0], datetime) or row[1] is None:
            continue
        track.append(
            {"quarter_end": _iso(row[0]), "model": row[1], "advance": row[2], "release": _iso(row[3])}
        )
    atl["track_record"] = track

    evolution: list[dict[str, Any]] = []
    rows = list(wb["CurrentQtrEvolution"].iter_rows(values_only=True))
    atl["current_header"] = [c for c in rows[0][:3]]
    for row in rows[1:]:
        if isinstance(row[0], datetime) and row[2] is not None:
            evolution.append({"date": _iso(row[0]), "releases": row[1], "gdp": row[2]})
    atl["current_evolution"] = evolution

    rows = list(wb["TrackingArchives"].iter_rows(values_only=True))
    head = list(rows[0])
    i_gdp = head.index("GDP Nowcast")
    i_pub = head.index("Publication Date of Advance Estimate")
    archives = [
        [_iso(r[0]), _iso(r[1]), r[i_gdp], _iso(r[i_pub])]
        for r in rows[1:]
        if isinstance(r[0], datetime) and r[i_gdp] is not None
    ]
    atl["archives_columns"] = ["forecast_date", "quarter_end", "gdp_nowcast", "advance_publication"]
    atl["archives"] = archives
    atl["parse_seconds"] = round(time.perf_counter() - t0, 2)
    return brut


# --------------------------------------------------------------------------- analyse


def _quarter_start(quarter_end: str) -> str:
    d = date.fromisoformat(quarter_end)
    return date(d.year, d.month - 2, 1).isoformat()


def _accuracy(rows: list[dict[str, Any]]) -> dict[str, Any]:
    errors = [r["advance"] - r["model"] for r in rows]
    n = len(errors)
    return {
        "n": n,
        "mae": round(statistics.fmean(abs(e) for e in errors), 3),
        "rmse": round(statistics.fmean(e * e for e in errors) ** 0.5, 3),
        "bias": round(statistics.fmean(errors), 3),
        "share_within_1pt": round(sum(abs(e) < 1 for e in errors) / n, 3),
        "share_sign_right": round(sum((r["model"] > 0) == (r["advance"] > 0) for r in rows) / n, 3),
        "worst": sorted(
            ({"quarter_end": r["quarter_end"], "error": round(r["advance"] - r["model"], 2)} for r in rows),
            key=lambda x: -abs(x["error"]),
        )[:5],
    }


def _naive_mae(track: list[dict[str, Any]], keep: set[str]) -> dict[str, Any]:
    by_q = sorted(track, key=lambda r: r["quarter_end"])
    errs = [
        abs(cur["advance"] - prev["advance"])
        for prev, cur in zip(by_q, by_q[1:])
        if cur["quarter_end"] in keep
    ]
    return {"n": len(errs), "mae": round(statistics.fmean(errs), 3)}


def _fred_updated_date(text: str | None) -> str | None:
    if not text:
        return None
    return datetime.strptime(" ".join(text.split()[:3]), "%b %d, %Y").date().isoformat()


def analyse(brut: dict[str, Any]) -> dict[str, Any]:
    atl = brut.get("atlanta") or {}
    track = atl.get("track_record")
    evolution = atl.get("current_evolution")
    fred = (brut.get("fred_gdpnow") or {}).get("rows")
    bea = (brut.get("fred_bea") or {}).get("rows")
    res: dict[str, Any] = {"read_at": brut.get("read_at"), "criteria": {}}
    crit = res["criteria"]
    if not (track and evolution and fred):
        res["missing"] = "classeur Atlanta Fed ou export FRED muet"
        return res

    fred_map = {d: v for d, v in fred}
    cur_start, cur_value = fred[-1]

    # S1, S2, C3, C4
    updated = _fred_updated_date((brut.get("fred_page") or {}).get("updated"))
    matches = [e for e in evolution if abs(e["gdp"] - cur_value) <= MATCH_TOL]
    matched = matches[-1] if matches else None
    last = evolution[-1]
    s1 = {
        "fred_quarter_start": cur_start,
        "fred_value": cur_value,
        "fred_updated": updated,
        "fred_next_release": (brut.get("fred_page") or {}).get("next_release"),
        "matched_estimate": matched,
        "atlanta_last": last,
        "estimates_this_quarter": len(evolution),
    }
    res["S1_current"] = s1
    if matched and updated:
        gap = abs((date.fromisoformat(matched["date"]) - date.fromisoformat(updated)).days)
        crit["C3_datable"] = {"days": gap, "pass": gap <= C3_DAYS_MAX}
    else:
        crit["C3_datable"] = {"days": None, "pass": None, "reason": "aucune estimation datée égale à la valeur FRED"}
    if matched:
        lag = (date.fromisoformat(last["date"]) - date.fromisoformat(matched["date"])).days
        res["S2_fred_lag_days"] = lag
        crit["C4_fresh"] = {"days": lag, "pass": lag <= C4_DAYS_MAX}
    else:
        res["S2_fred_lag_days"] = None
        crit["C4_fresh"] = {"days": None, "pass": None, "reason": "valeur FRED introuvable dans le classeur"}

    # S3, C5
    disagree = []
    compared = 0
    for r in track:
        fv = fred_map.get(_quarter_start(r["quarter_end"]))
        if fv is None:
            disagree.append({"quarter_end": r["quarter_end"], "fred": None, "atlanta": r["model"]})
            continue
        compared += 1
        if abs(fv - r["model"]) > MATCH_TOL:
            disagree.append({"quarter_end": r["quarter_end"], "fred": fv, "atlanta": round(r["model"], 4)})
    agree = (len(track) - len(disagree)) / len(track)
    res["S3_history"] = {"quarters": len(track), "fred_found": compared, "disagree": disagree, "share_agree": round(agree, 3)}
    crit["C5_history"] = {"share_agree": round(agree, 3), "pass": agree >= C5_AGREE_MIN}

    # Dates de publication du palmarès contre celles des archives (vu au §0).
    arch_pub: dict[str, str] = {}
    for _, q, _, pub in atl.get("archives") or []:
        if q and pub:
            arch_pub[q] = pub
    res["S3b_release_dates"] = [
        {"quarter_end": r["quarter_end"], "track_record": r["release"], "archives": arch_pub.get(r["quarter_end"])}
        for r in track
        if r["release"] and (r["release"] <= r["quarter_end"] or (arch_pub.get(r["quarter_end"]) not in (None, r["release"])))
    ]
    # La dernière estimation archivée d'un trimestre égale-t-elle l'estimation finale du palmarès ?
    last_arch: dict[str, float] = {}
    for _, q, v, _ in atl.get("archives") or []:
        last_arch[q] = v
    res["S3c_archive_vs_track"] = [
        {"quarter_end": r["quarter_end"], "track_record": round(r["model"], 4), "last_archive": round(last_arch[r["quarter_end"]], 4)}
        for r in track
        if r["quarter_end"] in last_arch and abs(last_arch[r["quarter_end"]] - r["model"]) > MATCH_TOL
    ]

    # S4, S5, C1, C2
    ex2020 = [r for r in track if not r["quarter_end"].startswith("2020-")]
    res["S4_accuracy_all"] = _accuracy(track)
    res["S4_accuracy_ex2020"] = _accuracy(ex2020)
    keep = {r["quarter_end"] for r in ex2020}
    naive = _naive_mae(track, keep)
    # Le modèle mesuré sur les MÊMES trimestres que la prévision naïve (le premier n'a pas de précédent).
    first = min(r["quarter_end"] for r in track)
    model_same = _accuracy([r for r in ex2020 if r["quarter_end"] != first])
    res["S5_naive_ex2020"] = {"naive": naive, "model_same_quarters": {"n": model_same["n"], "mae": model_same["mae"]}}
    acc = res["S4_accuracy_ex2020"]
    crit["C1_useful"] = {
        "mae": acc["mae"],
        "share_sign_right": acc["share_sign_right"],
        "pass": acc["mae"] <= C1_MAE_MAX and acc["share_sign_right"] >= C1_SIGN_MIN,
    }
    gain = 1 - model_same["mae"] / naive["mae"]
    crit["C2_beats_naive"] = {"gain": round(gain, 3), "pass": gain >= C2_GAIN_MIN}

    # S6
    by_q: dict[str, list[tuple[str, float]]] = {}
    for d, q, v, _ in atl.get("archives") or []:
        by_q.setdefault(q, []).append((d, v))
    s6 = []
    for q in sorted(by_q)[-4:]:
        pts = by_q[q]
        vals = [v for _, v in pts]
        s6.append({"quarter_end": q, "n": len(pts), "first": [pts[0][0], round(pts[0][1], 2)], "last": [pts[-1][0], round(pts[-1][1], 2)], "min": round(min(vals), 2), "max": round(max(vals), 2)})
    vals = [e["gdp"] for e in evolution]
    s6.append({"quarter_end": "en cours", "n": len(evolution), "first": [evolution[0]["date"], round(vals[0], 2)], "last": [last["date"], round(vals[-1], 2)], "min": round(min(vals), 2), "max": round(max(vals), 2)})
    res["S6_revisions"] = s6

    # S7
    bea_map = {d: v for d, v in (bea or [])}
    rev = [abs(bea_map[_quarter_start(r["quarter_end"])] - r["advance"]) for r in track if _quarter_start(r["quarter_end"]) in bea_map]
    res["S7_bea_revision"] = {"n": len(rev), "mae_advance_vs_current_vintage": round(statistics.fmean(rev), 3) if rev else None}

    # S8, C6
    payload = {
        "source": "fred",
        "data": {
            "series_id": "GDPNOW",
            "label": "Estimation en temps réel du PIB réel américain (GDPNow, Atlanta Fed)",
            "kind": "model_estimate",
            "unit": "percent_saar",
            "quarter": cur_start,
            "value": round(cur_value, 4),
            "estimated_at": matched["date"] if matched else None,
            "fred_updated": updated,
            "evolution": [{"date": e["date"], "value": round(e["gdp"], 4), "releases": e["releases"]} for e in evolution],
            "track_record": [
                {"quarter": _quarter_start(r["quarter_end"]), "model": round(r["model"], 4), "advance": round(r["advance"], 4), "error": round(r["advance"] - r["model"], 4)}
                for r in track
            ],
            "accuracy": {k: acc[k] for k in ("n", "mae", "rmse", "bias", "share_within_1pt", "share_sign_right")},
        },
    }
    size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    res["S8_payload_bytes"] = size
    crit["C6_size"] = {"bytes": size, "pass": size <= C6_BYTES_MAX}

    # S3d — HORS PROTOCOLE, ajouté après lecture de S3 : à quelle date du
    # classeur correspond la valeur FRED des trimestres en désaccord ?
    s3d = []
    for dq in disagree:
        hits = [d for d, q, v, _ in atl.get("archives") or [] if q == dq["quarter_end"] and dq["fred"] is not None and abs(v - dq["fred"]) <= MATCH_TOL]
        s3d.append({"quarter_end": dq["quarter_end"], "fred": dq["fred"], "archive_dates_equal": hits})
    res["S3d_disagree_dated"] = s3d

    # S9 — HORS PROTOCOLE, ajouté après lecture de S6 : le palmarès (S4) juge
    # la DERNIÈRE estimation avant le BEA, or la valeur affichée en cours de
    # trimestre est une estimation plus précoce. Erreur selon le délai restant
    # avant l'estimation avancée, hors 2020, sur les trimestres archivés.
    advance = {r["quarter_end"]: r["advance"] for r in track}
    pub = {r["quarter_end"]: arch_pub.get(r["quarter_end"]) or r["release"] for r in track}
    buckets = {"plus_de_60_j": [], "30_a_60_j": [], "moins_de_30_j": []}
    for d, q, v, _ in atl.get("archives") or []:
        if q not in advance or q.startswith("2020-") or not pub.get(q):
            continue
        days = (date.fromisoformat(pub[q]) - date.fromisoformat(d)).days
        if days < 0:
            continue
        key = "plus_de_60_j" if days > 60 else "30_a_60_j" if days >= 30 else "moins_de_30_j"
        buckets[key].append(abs(advance[q] - v))
    res["S9_error_by_horizon_ex2020"] = {
        k: {"n_estimates": len(v), "mae": round(statistics.fmean(v), 3) if v else None,
            "share_within_1pt": round(sum(e < 1 for e in v) / len(v), 3) if v else None}
        for k, v in buckets.items()
    }
    res["S9_quarters_covered"] = sorted({q for _, q, _, _ in atl.get("archives") or [] if q in advance and not q.startswith("2020-")})[:1] + ["…"] + sorted({q for _, q, _, _ in atl.get("archives") or [] if q in advance})[-1:]

    res["atlanta_workbook"] = {k: atl.get(k) for k in ("bytes", "sha256", "download_seconds", "parse_seconds")}
    return res


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fetch", action="store_true", help="lire le réseau et figer le brut")
    args = parser.parse_args(argv)

    if args.fetch:
        brut = fetch()
        BRUT.write_text(json.dumps(brut, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    brut = json.loads(BRUT.read_text(encoding="utf-8"))
    res = analyse(brut)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    crit = res.get("criteria") or {}
    for name, c in crit.items():
        sys.stdout.write(f"{name}: {c.get('pass')}\n")
    if "missing" in res or any(c.get("pass") is None for c in crit.values()):
        sys.stdout.write("critere illisible : sortie 3\n")
        return EXIT_NO_DATA
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
