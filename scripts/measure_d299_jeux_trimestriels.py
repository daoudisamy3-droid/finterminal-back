"""D299-1 — les achats hors de portée du plafond sont-ils dans les jeux trimestriels ?

    python -m scripts.measure_d299_jeux_trimestriels [--zips mesures] [--json <f>]

Protocole et critères écrits et poussés avant la lecture :
`docs/phase0/d299-1-jeux-trimestriels-inities.md` §2.

HORS RÉSEAU. Lit le gel de D299-0 (les lignes d'achat de chaque Form 4 lu, avant
les filtres de la route) et les jeux SEC « Insider Transactions Data Sets »
`<zips>/form345-<trimestre>.zip`, de `2024q4` à `2026q3`. Sortie 3, rien
d'écrit, si un jeu manque : il se télécharge par `rdm.fetch_form345`, comme les
sondes précédentes.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta

from app.services import discovery_metrics as dm

FREEZE = "docs/phase0/d299-plafond-depots-inities.json"
OUT = "docs/phase0/d299-1-jeux-trimestriels-inities.json"
QUARTERS = ["2024q4", "2025q1", "2025q2", "2025q3", "2025q4", "2026q1", "2026q2", "2026q3"]
MEASURED_ON = date(2026, 12, 29)  # jour de lecture du gel D299-0
WINDOW_START = MEASURED_ON - timedelta(days=730)
COVERED_END = date(2026, 9, 30)  # fin du dernier trimestre publié
PRICE_TOL = 0.0001
CENT_TOL = 0.005 + 1e-9  # seconde lecture : le jeu arrondit au centime
DEFAULT_WINDOW = 180
STORED_FIELDS = (
    "ACCESSION_NUMBER",
    "TRANS_DATE",
    "TRANS_CODE",
    "TRANS_SHARES",
    "TRANS_PRICEPERSHARE",
    "DIRECT_INDIRECT_OWNERSHIP",
    "NATURE_OF_OWNERSHIP",
)


def quarter_end(quarter: str) -> date:
    year, q = int(quarter[:4]), int(quarter[-1])
    return date(year, 3 * q, 31 if q in (1, 4) else 30)


def _tsv(zf: zipfile.ZipFile, name: str):
    with zf.open(name) as handle:
        yield from csv.DictReader(
            io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
        )


def _num(text: str | None) -> float | None:
    try:
        return float(text) if text not in (None, "") else None
    except ValueError:
        return None


def read_quarter(path: str) -> dict:
    """Le jeu : soumissions, lignes P/S, et la date qu'il se donne."""
    with zipfile.ZipFile(path) as zf:
        stamp = max(datetime(*i.date_time) for i in zf.infolist())
        submissions = {r["ACCESSION_NUMBER"]: r for r in _tsv(zf, "SUBMISSION.tsv")}
        market = [
            r for r in _tsv(zf, "NONDERIV_TRANS.tsv")
            if (r.get("TRANS_CODE") or "").strip() in ("P", "S")
        ]
    return {"stamp": stamp, "submissions": submissions, "market": market}


def same(frozen: dict, row: dict, tol: float = PRICE_TOL) -> bool:
    when = dm.parse_dataset_date(row.get("TRANS_DATE"))
    shares, price = _num(row.get("TRANS_SHARES")), _num(row.get("TRANS_PRICEPERSHARE"))
    if when is None or shares is None or price is None or frozen["price"] is None:
        return False
    return (
        when.isoformat() == frozen["date"]
        and round(shares) == round(float(frozen["shares"]))
        and abs(price - float(frozen["price"])) <= tol
    )


def match(purchases: list[dict], p_rows: dict[str, list[dict]], tol: float):
    """Appariement en multiensemble par dépôt ; rend les trouvés et le reste du jeu."""
    pool = {acc: list(rows) for acc, rows in p_rows.items()}
    hits = []
    for p in purchases:
        if date.fromisoformat(p["filing_date"]) > COVERED_END:
            hits.append(None)
            continue
        candidates = pool.get(p["accession"], [])
        hit = next((r for r in candidates if same(p, r, tol)), None)
        if hit is not None:
            candidates.remove(hit)
        hits.append(hit)
    return hits, pool


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zips", default="mesures")
    parser.add_argument("--json", default=OUT)
    args = parser.parse_args()

    paths = {q: os.path.join(args.zips, f"form345-{q}.zip") for q in QUARTERS}
    missing = [q for q, p in paths.items() if not os.path.exists(p)]
    if missing:
        sys.stdout.write(f"jeux absents : {missing}, rien d'ecrit.\n")
        return 3

    with open(FREEZE, encoding="utf-8") as fh:
        freeze = json.load(fh)

    data = {q: read_quarter(p) for q, p in paths.items()}
    submissions: dict[str, dict] = {}
    p_rows: dict[str, list[dict]] = {}
    for q in QUARTERS:
        submissions.update(data[q]["submissions"])
        for row in data[q]["market"]:
            if row["TRANS_CODE"].strip() == "P":
                p_rows.setdefault(row["ACCESSION_NUMBER"], []).append(row | {"_quarter": q})

    # C3 — retard de publication
    lags = []
    for q in QUARTERS:
        stamp = data[q]["stamp"]
        lags.append(
            {
                "quarter": q,
                "dataset_stamp": stamp.isoformat(),
                "days_after_quarter_end": (stamp.date() - quarter_end(q)).days,
                "stamp_shared_with": [
                    o for o in QUARTERS
                    if o != q and data[o]["stamp"].date() == stamp.date()
                ],
            }
        )

    # Émetteurs du panel
    by_symbol: dict[str, Counter] = {}
    for acc, sub in submissions.items():
        sym = (sub.get("ISSUERTRADINGSYMBOL") or "").strip().upper()
        by_symbol.setdefault(sym, Counter())[(sub.get("ISSUERCIK") or "").strip()] += 1

    tickers = []
    for t in freeze["tickers"]:
        symbol = t["symbol"]
        eff50 = next(
            (w["window_days_effective"] for w in t.get("window_730", []) if w["cap"] == 50),
            None,
        )
        reach_start = MEASURED_ON - timedelta(days=eff50) if eff50 is not None else None
        ciks = Counter(
            (submissions[p["accession"]].get("ISSUERCIK") or "").strip()
            for p in t["purchases_read"]
            if p["accession"] in submissions
        )
        cik_from = "depots_du_gel"
        if not ciks:
            ciks = by_symbol.get(symbol, Counter())
            cik_from = "symbole" if ciks else None
        cik = ciks.most_common(1)[0][0] if ciks else None

        # C1 — chaque achat du gel, apparié en multiensemble par dépôt. Seconde
        # lecture, APRÈS la mesure : prix au demi-centime, le jeu SEC servant
        # ses prix au centime (13 lignes sur 78 à la première lecture).
        hits, pool = match(t["purchases_read"], p_rows, PRICE_TOL)
        cent_hits, cent_pool = match(t["purchases_read"], p_rows, CENT_TOL)
        checked = []
        for p, hit, cent_hit in zip(t["purchases_read"], hits, cent_hits):
            filed = date.fromisoformat(p["filing_date"])
            if reach_start is None or filed > reach_start:
                reach = "dans_la_portee"
            elif filed == reach_start:
                reach = "a_la_borne"
            else:
                reach = "hors_de_portee"
            entry = {
                "accession": p["accession"],
                "filing_date": p["filing_date"],
                "date": p["date"],
                "shares": p["shares"],
                "price": p["price"],
                "reach_at_k50": reach,
            }
            if filed > COVERED_END:
                entry["found"] = None
                entry["found_to_the_cent"] = None
                entry["why"] = "depose_apres_le_dernier_jeu_publie"
            else:
                entry["found"] = hit is not None
                entry["found_to_the_cent"] = cent_hit is not None
                seen = hit or cent_hit
                if seen is not None:
                    entry["quarter"] = seen["_quarter"]
                    entry["document_type"] = submissions[p["accession"]].get("DOCUMENT_TYPE")
                    entry["dataset_price"] = _num(seen.get("TRANS_PRICEPERSHARE"))
                else:
                    entry["accession_in_datasets"] = p["accession"] in submissions
                    entry["p_lines_in_that_filing"] = len(p_rows.get(p["accession"], []))
            checked.append(entry)

        # C2 — lignes P des jeux, fenêtre couverte, absentes du gel
        extras = extra_lines(pool, submissions, cik, t["purchases_read"])
        cent_extras = extra_lines(cent_pool, submissions, cik, t["purchases_read"])
        tickers.append(
            {
                "symbol": symbol,
                "issuer_cik": cik,
                "issuer_cik_from": cik_from,
                "k50_window_days_effective": eff50,
                "k50_reach_starts": reach_start.isoformat() if reach_start else None,
                "filings_in_180": t.get("filings_in_180"),
                "purchases": checked,
                "extra_p_lines": extras,
                "extra_p_lines_to_the_cent": cent_extras,
            }
        )
    return finish(args, data, tickers, lags)


def extra_lines(pool, submissions, cik, purchases) -> list[dict]:
    """Lignes P de l'émetteur, déposées dans la fenêtre couverte, que le gel n'a pas."""
    extras = []
    if not cik:
        return extras
    frozen_accessions = {p["accession"] for p in purchases}
    for acc, rows in pool.items():
        sub = submissions.get(acc) or {}
        if (sub.get("ISSUERCIK") or "").strip() != cik:
            continue
        filed = dm.parse_dataset_date(sub.get("FILING_DATE"))
        if filed is None or not (WINDOW_START <= filed <= COVERED_END):
            continue
        for r in rows:
            extras.append(
                {
                    "accession": acc,
                    "document_type": sub.get("DOCUMENT_TYPE"),
                    "filing_date": filed.isoformat(),
                    "date": str(dm.parse_dataset_date(r.get("TRANS_DATE"))),
                    "shares": _num(r.get("TRANS_SHARES")),
                    "price": _num(r.get("TRANS_PRICEPERSHARE")),
                    "accession_in_freeze": acc in frozen_accessions,
                }
            )
    return extras


def finish(args, data, tickers, lags) -> int:
    # C4 — taille d'un stockage nocturne
    panel_ciks = {t["issuer_cik"] for t in tickers if t["issuer_cik"]}
    sizes = []
    for q in QUARTERS:
        subs = data[q]["submissions"]
        rows = data[q]["market"]
        stored = [
            {k: r.get(k) for k in STORED_FIELDS}
            | {"ISSUERCIK": (subs.get(r["ACCESSION_NUMBER"], {}).get("ISSUERCIK") or "").strip()}
            for r in rows
        ]
        panel = [s for s in stored if s["ISSUERCIK"] in panel_ciks]

        def weight(items: list[dict]) -> int:
            return len(json.dumps(items, separators=(",", ":"), ensure_ascii=False).encode())

        sizes.append(
            {
                "quarter": q,
                "market_p": sum(1 for r in rows if r["TRANS_CODE"].strip() == "P"),
                "market_s": sum(1 for r in rows if r["TRANS_CODE"].strip() == "S"),
                "market_bytes": weight(stored),
                "issuers": len({s["ISSUERCIK"] for s in stored}),
                "panel_rows": len(panel),
                "panel_bytes": weight(panel),
            }
        )

    covered = [p for t in tickers for p in t["purchases"] if p["found"] is not None]
    out_of_reach = [
        p for t in tickers for p in t["purchases"]
        if p["reach_at_k50"] != "dans_la_portee" and p["found"] is not None
    ]
    form4_extras = [
        e for t in tickers for e in t["extra_p_lines"] if (e["document_type"] or "").strip() == "4"
    ]
    fresh = [g for g in lags if not g["stamp_shared_with"]]
    worst_lag = max(g["days_after_quarter_end"] for g in fresh) if fresh else None
    live_span = 92 + worst_lag if worst_lag is not None else None
    verdict = {
        "c1_found": sum(1 for p in covered if p["found"]),
        "c1_checked": len(covered),
        "c1_out_of_reach_found": sum(1 for p in out_of_reach if p["found"]),
        "c1_out_of_reach_checked": len(out_of_reach),
        "c1_passes": all(p["found"] for p in covered),
        "c2_extra_lines": sum(len(t["extra_p_lines"]) for t in tickers),
        "c2_extra_form4_lines": len(form4_extras),
        "c2_passes": not form4_extras,
        "cent_c1_found": sum(1 for p in covered if p["found_to_the_cent"]),
        "cent_c1_out_of_reach_found": sum(1 for p in out_of_reach if p["found_to_the_cent"]),
        "cent_c2_extra_form4_lines": sum(
            1 for t in tickers for e in t["extra_p_lines_to_the_cent"]
            if (e["document_type"] or "").strip() == "4"
        ),
        "cent_c2_extra_lines": sum(len(t["extra_p_lines_to_the_cent"]) for t in tickers),
        "price_differences_max": max(
            (
                abs(p["dataset_price"] - float(p["price"]))
                for t in tickers for p in t["purchases"]
                if p.get("dataset_price") is not None
            ),
            default=None,
        ),
        "c3_worst_lag_days_unshared": worst_lag,
        "c3_worst_live_span_days": live_span,
        "c3_passes": live_span is not None and live_span <= DEFAULT_WINDOW,
        "c4_market_rows": sum(s["market_p"] + s["market_s"] for s in sizes),
        "c4_market_bytes": sum(s["market_bytes"] for s in sizes),
        "c4_panel_rows": sum(s["panel_rows"] for s in sizes),
        "c4_panel_bytes": sum(s["panel_bytes"] for s in sizes),
    }
    with open(args.json, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "freeze": FREEZE,
                "measured_on": MEASURED_ON.isoformat(),
                "window": [WINDOW_START.isoformat(), COVERED_END.isoformat()],
                "verdict": verdict,
                "lags": lags,
                "sizes": sizes,
                "tickers": tickers,
            },
            fh,
            ensure_ascii=False,
            indent=1,
            default=str,
        )
        fh.write("\n")
    for k, v in verdict.items():
        sys.stdout.write(f"{k}={v}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
