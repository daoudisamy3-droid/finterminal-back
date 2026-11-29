"""Phase 0 de D76 - une valeur d'etat qui n'est pas un fait sans dimension.

Protocole : `docs/phase0/etats-presentes-faits.md` (ecrit et pousse avant la
lecture du panel, `72fc0a3`).

    python -m scripts.measure_etats_presentes_faits --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_etats_presentes_faits           # relit le gel, rend F1-F4

Le gel porte, par depot, les lignes de chaque etat lues par le chemin du job
(`XBRL.from_filing`, `get_statement`, `_rows` de
`scripts.refresh_presented_statements`) et, pour chaque concept d'une ligne non
ventilee, les valeurs des faits SANS dimension du depot par periode. Les
criteres se rejouent sans reseau.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose, ou si aucun titre n'a repondu ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "etats-presentes-faits-brut.json"
OUT = ROOT / "etats-presentes-faits.json"

PANEL = ["EOG", "TMDX", "TTAM", "RS", "MPWR", "KEX", "ARDX", "CRWD", "RIO", "NVO", "VOXR", "AAPL", "XOM"]
# Amendement §6 : le panel neuf qui juge la regle amendee.
PANEL_NEW = ["MSFT", "JNJ", "PG", "NEE", "VZ", "NUE", "PLD", "SHEL"]
RAW_NEW = ROOT / "etats-presentes-faits-neuf-brut.json"
OUT_NEW = ROOT / "etats-presentes-faits-neuf.json"

# Protocole §3 et §4.
SAME_TOL = 1e-9
F1 = ("CRWD", "0001535527-26-000010", "BalanceSheet", "us-gaap_AdditionalPaidInCapital", "instant_2023-01-31")
F3_CRWD = ("CRWD", "BalanceSheet", "us-gaap_AdditionalPaidInCapital", "2023-01-31", 2_612_705_000.0)


def _fact_concept(name: str) -> str:
    """`us-gaap:X` (faits) -> `us-gaap_X` (lignes d'etat)."""
    return name.replace(":", "_", 1)


def _plain_facts(x, concepts: set[str]) -> dict[str, dict[str, list[float]]]:
    """Valeurs des faits sans dimension, par concept puis par periode."""
    df = x.facts.query().to_dataframe()
    out: dict[str, dict[str, list[float]]] = {}
    if df is None or df.empty:
        return out
    for rec in df.to_dict("records"):
        if rec.get("is_dimensioned"):
            continue
        concept = _fact_concept(str(rec.get("concept") or ""))
        if concept not in concepts:
            continue
        v = rec.get("numeric_value")
        if v is None or v != v:
            continue
        per = out.setdefault(concept, {}).setdefault(str(rec.get("period_key")), [])
        if float(v) not in per:
            per.append(float(v))
    return out


def _fetch_one(sym: str) -> dict:
    from edgar.xbrl import XBRL

    from scripts.refresh_presented_statements import STATEMENTS, _annual_filings, _rows

    same = _annual_filings(sym)
    row: dict = {"form": same[0].form, "filings": []}
    for f in same:
        rec: dict = {"accession_no": f.accession_no, "filing_date": str(f.filing_date)}
        try:
            x = XBRL.from_filing(f)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rec["_error"] = f"{type(exc).__name__}: {exc}"
            row["filings"].append(rec)
            continue
        if x is None:
            rec["_error"] = "depot sans XBRL"
            row["filings"].append(rec)
            continue
        rec["period_of_report"] = x.period_of_report
        rec["statements"] = {}
        for st in STATEMENTS:
            try:
                rec["statements"][st] = _rows(x.get_statement(st))
            except Exception as exc:  # noqa: BLE001
                rec["statements"][st] = {"_error": f"{type(exc).__name__}: {exc}"}
        concepts = {
            r["concept"] for rows in rec["statements"].values() if isinstance(rows, list)
            for r in rows if r.get("concept") and not r.get("dimension")
        }
        rec["plain"] = _plain_facts(x, concepts)
        row["filings"].append(rec)
    return trim(row)


def trim(row: dict) -> dict:
    """Ne fige pas les lignes ventilees : ni la classification, ni les colonnes,
    ni l'assemblage ne les lisent (gel de 4,7 Mo sinon)."""
    for f in row.get("filings", []):
        for st, rows in (f.get("statements") or {}).items():
            if isinstance(rows, list):
                f["statements"][st] = [r for r in rows if not r.get("dimension")]
    return row


def fetch(panel: list[str]) -> dict:
    from edgar import set_identity

    from scripts.refresh_presented_statements import _identity

    set_identity(_identity())
    rows: dict[str, dict] = {}
    for sym in panel:
        try:
            rows[sym] = _fetch_one(sym)
        except Exception as exc:  # noqa: BLE001
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"}
        n = len([f for f in rows[sym].get("filings", []) if "statements" in f])
        sys.stdout.write(f"{sym} {n} depots lus {rows[sym].get('_error', '')}\n")
        sys.stdout.flush()
    return {"read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "titles": rows}


# --- analyse (sans reseau) ---------------------------------------------------


def _same(a: float, b: float) -> bool:
    base = max(abs(a), abs(b))
    return a == b or (base > 0 and abs(a - b) / base <= SAME_TOL)


def classify(value: float, plain_values: list[float] | None) -> str:
    if not plain_values:
        return "no_plain_fact"
    return "plain" if any(_same(value, p) for p in plain_values) else "plain_differs"


def keep_plain(rows: list[dict], plain: dict[str, dict[str, list[float]]]) -> list[dict]:
    """La regle candidate : une ligne non ventilee ne garde que ses valeurs `plain`."""
    out = []
    for r in rows:
        if r.get("dimension") or not r.get("concept"):
            out.append(r)
            continue
        per = plain.get(r["concept"], {})
        values = {k: v for k, v in (r.get("values") or {}).items() if classify(v, per.get(k)) == "plain"}
        out.append({**r, "values": values,
                    "preferred_signs": {k: s for k, s in (r.get("preferred_signs") or {}).items() if k in values}})
    return out


#: Amendement §6 : une periode est une colonne de l'etat si au moins cette part
#: du nombre de lignes de la periode la plus portee la porte aussi.
COLUMN_SHARE = 0.5


def statement_columns(rows: list[dict]) -> set[str]:
    """Les periodes que l'etat presente en colonne (lignes non ventilees)."""
    counts: dict[str, int] = {}
    for r in rows:
        if r.get("dimension") or not r.get("concept"):
            continue
        for k in r.get("values") or {}:
            counts[k] = counts.get(k, 0) + 1
    if not counts:
        return set()
    top = max(counts.values())
    return {k for k, n in counts.items() if n >= COLUMN_SHARE * top}


def keep_columns(rows: list[dict], plain: dict[str, dict[str, list[float]]]) -> list[dict]:
    """Regle amendee (§6) : hors des colonnes de l'etat, une valeur n'est gardee
    que si un fait sans dimension la porte ; dans une colonne, rien ne change."""
    cols = statement_columns(rows)
    out = []
    for r in rows:
        if r.get("dimension") or not r.get("concept"):
            out.append(r)
            continue
        per = plain.get(r["concept"], {})
        values = {k: v for k, v in (r.get("values") or {}).items()
                  if k in cols or classify(v, per.get(k)) == "plain"}
        out.append({**r, "values": values,
                    "preferred_signs": {k: s for k, s in (r.get("preferred_signs") or {}).items() if k in values}})
    return out


BALANCE = (("us-gaap_Assets", "us-gaap_LiabilitiesAndStockholdersEquity"),
           ("ifrs-full_Assets", "ifrs-full_EquityAndLiabilities"))


def balance_breaks(assembled: dict) -> list[str]:
    """Colonnes du bilan servi ou l'actif ne vaut pas le passif (les deux servis)."""
    rows = {r["concept"]: r for r in assembled["BalanceSheet"]["rows"] if not r["abstract"]}
    cols = [c["fiscal_year_end"] for c in assembled["BalanceSheet"]["columns"]]
    out = []
    for a, le in BALANCE:
        if a in rows and le in rows:
            for i, (va, vl) in enumerate(zip(rows[a]["values"], rows[le]["values"])):
                if va is not None and vl is not None and not _same(va, vl):
                    out.append(cols[i])
    return out


def served_not_plain(assembled: dict, filings: list[dict]) -> set[tuple[str, str, str]]:
    """Cellules servies dont la valeur n'est pas un fait sans dimension de son depot d'origine."""
    by_acc = {f["accession_no"]: f for f in filings}
    out = set()
    for st, table in assembled.items():
        for r in table["rows"]:
            if r["abstract"]:
                continue
            for col, v, acc in zip(table["columns"], r["values"], r["origin"]):
                if v is None:
                    continue
                if classify(v, by_acc[acc]["plain"].get(r["concept"], {}).get(col["period"])) != "plain":
                    out.add((st, r["concept"], col["fiscal_year_end"]))
    return out


def _readable(filings: list[dict]) -> list[dict]:
    return [f for f in filings if "statements" in f]


def _as_read(filings: list[dict]) -> list[dict]:
    return [{**f, "statements": {k: v for k, v in f["statements"].items() if isinstance(v, list)}}
            for f in filings]


def _filtered(filings: list[dict], rule) -> list[dict]:
    out = copy.deepcopy(filings)
    for f in out:
        for st, rows in f["statements"].items():
            if isinstance(rows, list):
                f["statements"][st] = rule(rows, f["plain"])
    return out


def _compare(before: dict, after: dict) -> dict:
    """Ce qu'une regle change au tableau servi."""
    changed, to_null, restated_lost, restated_new = [], 0, 0, 0
    for st in before:
        b_rows = {r["concept"]: r for r in before[st]["rows"] if not r["abstract"]}
        a_rows = {r["concept"]: r for r in after[st]["rows"] if not r["abstract"]}
        cols = [c["fiscal_year_end"] for c in before[st]["columns"]]
        for concept, br in b_rows.items():
            ar = a_rows.get(concept)
            a_vals = ar["values"] if ar else [None] * len(br["values"])
            for i, (bv, av) in enumerate(zip(br["values"], a_vals)):
                if bv != av:
                    changed.append({"statement": st, "concept": concept, "fiscal_year_end": cols[i],
                                    "before": bv, "after": av})
                    if av is None:
                        to_null += 1
            b_res = {x["column"] for x in br["restated"]}
            a_res = {x["column"] for x in (ar["restated"] if ar else [])}
            restated_lost += len(b_res - a_res)
            restated_new += len(a_res - b_res)
    return {"served_changed": changed, "served_to_null": to_null,
            "restated_lost": restated_lost, "restated_new": restated_new}


def analyse(raw: dict, panel: list[str]) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.services.presented_statements import STATEMENTS, _primary_period, assemble

    titles = raw["titles"]
    res: dict = {"read_at": raw.get("read_at"), "titles": {}, "cases": []}
    f1 = None
    for sym in panel:
        t = titles.get(sym) or {}
        filings = _readable(t.get("filings", []))
        counts = {"plain": 0, "no_plain_fact": 0, "plain_differs": 0}
        primary_bad = []
        for f in filings:
            for st in STATEMENTS:
                rows = f["statements"].get(st)
                if not isinstance(rows, list):
                    continue
                primary = _primary_period(rows, f.get("period_of_report"))
                for r in rows:
                    if r.get("dimension") or not r.get("concept"):
                        continue
                    for k, v in (r.get("values") or {}).items():
                        c = classify(v, f["plain"].get(r["concept"], {}).get(k))
                        counts[c] += 1
                        if (sym, f["accession_no"], st, r["concept"], k) == F1:
                            f1 = c
                        if c != "plain":
                            case = {"symbol": sym, "accession_no": f["accession_no"], "statement": st,
                                    "concept": r["concept"], "period": k, "value": v, "class": c,
                                    "plain_values": f["plain"].get(r["concept"], {}).get(k),
                                    "primary_column": k == primary}
                            res["cases"].append(case)
                            if k == primary:
                                primary_bad.append(case)
        # F3 : assemblage de production sans regle, avec la regle stricte (§4),
        # avec la regle amendee (§6).
        before = assemble(_as_read(filings))
        res["titles"][sym] = {
            "filings_read": len(filings), "counts": counts,
            "primary_column_not_plain": len(primary_bad),
            **_compare(before, assemble(_as_read(_filtered(filings, keep_plain)))),
            "balance_breaks_before": balance_breaks(before),
        }
        amended = assemble(_as_read(_filtered(filings, keep_columns)))
        cmp = _compare(before, amended)
        left = served_not_plain(amended, filings)
        res["titles"][sym]["amended"] = {
            **cmp, "balance_breaks": balance_breaks(amended),
            # G1 : une cellule changee qui finit sur une valeur sans fait propre.
            "changed_not_plain": [c for c in cmp["served_changed"] if c["after"] is not None
                                  and (c["statement"], c["concept"], c["fiscal_year_end"]) in left],
            # G3 : ce qui reste servi sans fait propre (dans les colonnes).
            "served_not_plain": sorted(left),
        }
    am = {s: t["amended"] for s, t in res["titles"].items()}
    n_g1 = sum(len(a["changed_not_plain"]) for a in am.values())
    res["G1"] = {"changed_not_plain": n_g1, "passes": n_g1 == 0}
    new_breaks, fixed = {}, {}
    for s, t in res["titles"].items():
        b, a = set(t["balance_breaks_before"]), set(t["amended"]["balance_breaks"])
        if a - b:
            new_breaks[s] = sorted(a - b)
        if b - a:
            fixed[s] = sorted(b - a)
    res["G2"] = {"new_breaks": new_breaks, "fixed": fixed, "passes": not new_breaks}
    res["G3"] = {s: len(a["served_not_plain"]) for s, a in am.items()}
    crwd = next((c for c in res["titles"].get("CRWD", {}).get("served_changed", [])
                 if (c["statement"], c["concept"], c["fiscal_year_end"]) == F3_CRWD[1:4]), None)
    res["F1"] = {"class": f1, "passes": f1 == "no_plain_fact"}
    n_primary = sum(t["primary_column_not_plain"] for t in res["titles"].values())
    res["F2"] = {"primary_column_not_plain": n_primary, "passes": n_primary == 0}
    res["F3"] = {"crwd_2023": crwd, "crwd_restored": bool(crwd) and crwd["after"] == F3_CRWD[4]}
    voxr = res["titles"].get("VOXR", {})
    res["F4"] = {"voxr_served_changed": voxr.get("served_changed", [])}
    return res


def report(res: dict) -> None:
    w = sys.stdout.write
    w(f"lu le {res['read_at']}\n")
    w(f"F1 {res['F1']}\nF2 {res['F2']}\nF3 CRWD {res['F3']}\n")
    w(f"G1 {res['G1']}\nG2 {res['G2']}\nG3 {res['G3']}\n")
    for sym, t in res["titles"].items():
        w(f"{sym:5} depots={t['filings_read']} {t['counts']} principale_non_plain={t['primary_column_not_plain']} "
          f"servies_changees={len(t['served_changed'])} vers_null={t['served_to_null']} "
          f"retraite -{t['restated_lost']} +{t['restated_new']}\n")
        for c in t["served_changed"]:
            w(f"    {c['statement']} {c['concept']} {c['fiscal_year_end']} : {c['before']} -> {c['after']}\n")
        am = t["amended"]
        w(f"  AMENDEE servies_changees={len(am['served_changed'])} vers_null={am['served_to_null']} "
          f"retraite -{am['restated_lost']} +{am['restated_new']} bilan_rompu avant={t['balance_breaks_before']} "
          f"apres={am['balance_breaks']}\n")
        for c in am["served_changed"]:
            w(f"    A {c['statement']} {c['concept']} {c['fiscal_year_end']} : {c['before']} -> {c['after']}\n")
    for c in res["cases"]:
        if c["primary_column"]:
            w(f"  PRINCIPALE {c}\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--panel", choices=("r34", "neuf"), default="r34")
    args = p.parse_args(argv)
    panel, raw_path, out_path = (PANEL, RAW, OUT) if args.panel == "r34" else (PANEL_NEW, RAW_NEW, OUT_NEW)
    if args.fetch:
        from scripts.refresh_presented_statements import _identity

        if not _identity():
            sys.stderr.write("EDGAR_IDENTITY ou SEC_EDGAR_USER_AGENT requis\n")
            return 3
        raw = fetch(panel)
        if not any(_readable(t.get("filings", [])) for t in raw["titles"].values()):
            sys.stderr.write("aucun titre n'a repondu : rien d'ecrit\n")
            return 3
        raw_path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if not raw_path.exists():
        sys.stderr.write(f"gel absent : {raw_path}\n")
        return 3
    res = analyse(json.loads(raw_path.read_text(encoding="utf-8")), panel)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    report(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
