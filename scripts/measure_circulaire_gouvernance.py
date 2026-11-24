"""Phase 0 de R42 - ce que la circulaire dit encore.

Protocole : `docs/phase0/circulaire-gouvernance.md` (ecrit et pousse avant la
sonde, `8af7be6`).

    python -m scripts.measure_circulaire_gouvernance --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_circulaire_gouvernance           # relit le gel, rend C1-C7

Le gel porte, par titre, le dernier DEF 14A et le dernier depot annuel, tous
les faits `ecd:` des familles du protocole (§2), et les formulaires de
contestation deposes depuis le 2023-11-23 avec le CIK de chaque deposant.

Sortie 3 sans rien ecrire si ni `EDGAR_IDENTITY` ni `SEC_EDGAR_USER_AGENT`
n'est pose, ou si aucun titre n'a repondu ; sortie 3 aussi si le gel manque.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "phase0"
RAW = ROOT / "circulaire-gouvernance-brut.json"
OUT = ROOT / "circulaire-gouvernance.json"

FOLLOWED_US = ["EOG", "CRWD", "TMDX", "RS", "MPWR", "KEX", "ARDX"]
FOREIGN = ["TTAM", "RIO", "NVO", "VOXR"]
WITNESSES = ["AAPL", "JNJ", "PSX", "DIS"]
CONTEST_WITNESSES = ["PSX", "DIS"]
PANEL = FOLLOWED_US + FOREIGN + WITNESSES
US = FOLLOWED_US + WITNESSES

ANNUAL_FORMS = ["10-K", "20-F", "40-F"]
CONTEST_FORMS = ["DEFC14A", "DEFC14C", "PREC14A", "PREC14C", "DFAN14A",
                 "DEFN14A", "PREN14A", "DFRN14A", "PRRN14A"]
CONTEST_SINCE = "2023-11-23"
# `AwardGrantDate` couvre la date ET la juste valeur : edgartools rend le NOM du
# dirigeant (`AwardsCloseToMnpiDiscIndName`) dans sa colonne `grant_date`
# (gel du 2026-11-24, TMDX : « Waleed H. Hassanein, M.D. ») ; la date est un
# autre concept, que le premier gel ne retenait pas.
KEEP = ("InsiderTrd", "AwardTmg", "Mnpi", "AwardsCloseTo", "AwardExrcPrice",
        "AwardGrantDate", "AwardUndrlyg", "UndrlygSecurityMktPriceChng", "PeerGroup")
TEXT_CAP = 2000

POLICY = "ecd:InsiderTrdPoliciesProcAdoptedFlag"
TIMING_FLAGS = ("ecd:AwardTmgMnpiCnsdrdFlag", "ecd:AwardTmgPredtrmndFlag",
                "ecd:MnpiDiscTimedForCompValFlag")
CLOSE_NAME = "ecd:AwardsCloseToMnpiDiscIndName"
CLOSE_AMOUNTS = ("ecd:AwardExrcPrice", "ecd:AwardGrantDateFairValue",
                 "ecd:AwardUndrlygSecuritiesAmt", "ecd:UndrlygSecurityMktPriceChngPct")
# Le protocole nommait `PeerGroupIssuersFnNt` : ce concept n'existe dans aucune
# des 22 instances lues. Celui que les emetteurs balisent est le bloc de texte
# ci-dessous. C5 est rendu sous les deux noms (§5 du protocole).
PEERS = "ecd:PeerGroupIssuersFnTextBlock"
PEERS_AS_WRITTEN = "ecd:PeerGroupIssuersFnNt"
DATE_TEXT = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2}|[A-Z][a-z]+\.? \d{1,2}, \d{4}")

C1_MIN = 9
C1_TENK_ONLY_MAX = 3
C2_MIN = 9
C3_COMPLETE_SHARE = 0.90
C5_MIN = 9
C6_MAX_SECONDS = 10.0
C7_MAX_BYTES = 20_000


def _identity() -> str | None:
    return os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")


def _str(v) -> str | None:
    if v is None:
        return None
    try:
        import math
        if isinstance(v, float) and math.isnan(v):
            return None
    except Exception:  # noqa: BLE001
        pass
    s = str(v)
    return None if s in ("nan", "NaT", "None") else s


def _instance(filing) -> dict:
    t0 = time.perf_counter()
    xbrl = filing.xbrl()
    row: dict = {
        "form": filing.form,
        "filing_date": str(filing.filing_date),
        "accession_no": filing.accession_no,
        "has_xbrl": xbrl is not None,
        "facts": [],
    }
    if xbrl is not None:
        df = xbrl.facts.to_dataframe()
        dim_cols = [c for c in df.columns if c.startswith("dim_")]
        mask = df["concept"].astype(str).str.startswith("ecd:") & df["concept"].astype(str).str.contains("|".join(KEEP))
        for _, f in df[mask].iterrows():
            value = _str(f.get("value"))
            row["facts"].append({
                "concept": str(f["concept"]),
                "start": _str(f.get("period_start")),
                "end": _str(f.get("period_end")) or _str(f.get("period_instant")),
                "value": value[:TEXT_CAP] if value else None,
                "value_len": len(value) if value else 0,
                "numeric": _str(f.get("numeric_value")),
                "dims": {c[4:]: _str(f[c]) for c in dim_cols if _str(f.get(c))},
            })
    row["seconds"] = round(time.perf_counter() - t0, 2)
    return row


def _contests(company) -> list[dict]:
    filings = company.get_filings(form=CONTEST_FORMS, amendments=True,
                                  filing_date=f"{CONTEST_SINCE}:")
    out: list[dict] = []
    for f in list(filings) if filings is not None else []:
        filers: list[str | None] = []
        subjects: list[str | None] = []
        try:
            header = f.header
            for party in header.filers or []:
                filers.append(str(party.company_information.cik))
            # Gel du 2026-11-24 : JNJ porte 9 DFAN14A deposes PAR lui-meme, sur
            # une autre societe. L'index d'un emetteur ne dit pas de qui parle
            # le depot : la societe visee se lit dans l'en-tete.
            for party in header.subject_companies or []:
                subjects.append(str(party.company_information.cik))
        except Exception as exc:  # noqa: BLE001 - la cause est figee
            filers = [f"_error {type(exc).__name__}"]
        out.append({"form": f.form, "filing_date": str(f.filing_date),
                    "accession_no": f.accession_no, "filer_ciks": filers,
                    "subject_ciks": subjects})
    return out


def _fetch_one(sym: str) -> dict:
    from edgar import Company

    company = Company(sym)
    row: dict = {"cik": str(company.cik)}
    proxy = company.get_filings(form="DEF 14A", amendments=False).latest()
    row["proxy"] = _instance(proxy) if proxy is not None else None
    annual = company.get_filings(form=ANNUAL_FORMS, amendments=False).latest()
    row["annual"] = _instance(annual) if annual is not None else None
    row["contests"] = _contests(company)
    return row


def fetch() -> dict:
    # edgartools journalise en INFO le contact declare, en clair (releve a R34-1a).
    logging.getLogger("edgar").setLevel(logging.WARNING)
    from edgar import set_identity

    set_identity(_identity())
    rows: dict[str, dict] = {}
    for sym in PANEL:
        try:
            rows[sym] = _fetch_one(sym)
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            rows[sym] = {"_error": f"{type(exc).__name__}: {exc}"}
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "symbols": rows}


def _cik(v) -> int | None:
    """`0001534701` (en-tete) et `1534701` (Company) sont le meme CIK.

    Compares en chaine, l'emetteur passait pour un autre deposant sur chacun de
    ses propres depots (gel du 2026-11-24).
    """
    try:
        return int(str(v))
    except (TypeError, ValueError):
        return None


def _about_issuer(contest: dict, cik: int | None) -> bool:
    """Le depot vise l'emetteur : sa societe visee, ou a defaut son seul deposant."""
    subjects = {_cik(x) for x in contest.get("subject_ciks") or []} - {None}
    if subjects:
        return cik in subjects
    return {_cik(x) for x in contest["filer_ciks"]} == {cik}


def _facts(doc: dict | None, concept: str) -> list[dict]:
    return [f for f in (doc or {}).get("facts", []) if f["concept"] == concept]


def _where(row: dict, concepts: tuple[str, ...]) -> list[str]:
    return [k for k in ("proxy", "annual") if any(_facts(row.get(k), c) for c in concepts)]


def _close_rows(doc: dict | None) -> list[dict]:
    """Lignes 402(x) : une par (dirigeant, type d'attribution), montants rapproches par dimensions."""
    out = []
    for name in _facts(doc, CLOSE_NAME):
        amounts = {}
        for c in CLOSE_AMOUNTS:
            match = [f for f in _facts(doc, c) if f["dims"] == name["dims"]]
            amounts[c.split(":")[1]] = match[0]["numeric"] if match else None
        # Gel du 2026-11-24 : TMDX ecrit le NOM du dirigeant dans ce champ et
        # date le fait au jour de l'attribution ; JNJ y ecrit la DATE en texte
        # (« 2/15/2025 ») et date le fait a la fin d'exercice. Ni le champ ni la
        # periode ne sont la date d'attribution chez les deux : on garde les deux.
        out.append({"published_text": name["value"], "fact_date": name["end"],
                    "text_is_date": bool(name["value"] and DATE_TEXT.fullmatch(name["value"].strip())),
                    "dims": name["dims"], **amounts})
    return out


def _block(row: dict) -> dict:
    """Le bloc que la route ajouterait, pour C7."""
    flags = {}
    for c in (POLICY, *TIMING_FLAGS):
        hit = next((f for k in ("proxy", "annual") for f in _facts(row.get(k), c)), None)
        flags[c.split(":")[1]] = hit["value"] if hit else None
    peers = next((f for k in ("proxy", "annual") for f in _facts(row.get(k), PEERS)), None)
    return {"flags": flags,
            "awards_close_to_mnpi": _close_rows(row.get("proxy")) + _close_rows(row.get("annual")),
            "contests": [c for c in row.get("contests", []) if _about_issuer(c, _cik(row.get("cik")))],
            "peer_group": peers["value"] if peers else None}


def analyse(raw: dict) -> dict:
    rows: dict[str, dict] = {}
    for sym, row in raw["symbols"].items():
        if row.get("_error"):
            rows[sym] = {"error": row["_error"]}
            continue
        cik = _cik(row.get("cik"))
        contests = [c for c in row.get("contests", []) if _about_issuer(c, cik)]
        others = [c for c in contests
                  if any(_cik(x) not in (None, cik) for x in c["filer_ciks"])]
        close = _close_rows(row.get("proxy")) + _close_rows(row.get("annual"))
        rows[sym] = {
            "proxy": (row.get("proxy") or {}).get("filing_date"),
            "annual": None if not row.get("annual") else f"{row['annual']['form']} {row['annual']['filing_date']}",
            "policy_in": _where(row, (POLICY,)),
            "timing_in": _where(row, TIMING_FLAGS),
            "close_rows": len(close),
            "close_complete": sum(1 for r in close if all(r[c.split(':')[1]] is not None for c in CLOSE_AMOUNTS)),
            "close_text_is_date": sum(1 for r in close if r["text_is_date"]),
            "close_fact_dates": sorted({r["fact_date"] for r in close if r["fact_date"]}),
            "peers_in": _where(row, (PEERS,)),
            "peers_len": max((f["value_len"] for k in ("proxy", "annual") for f in _facts(row.get(k), PEERS)), default=0),
            "peers_as_written_in": _where(row, (PEERS_AS_WRITTEN,)),
            "contest_filings": len(contests),
            "contest_about_other_company": len(row.get("contests", [])) - len(contests),
            "contest_by_other_cik": len(others),
            "contest_forms": sorted({c["form"] for c in contests}),
            "annual_seconds": (row.get("annual") or {}).get("seconds"),
            "proxy_seconds": (row.get("proxy") or {}).get("seconds"),
            "block_bytes": len(json.dumps(_block(row), separators=(",", ":"), ensure_ascii=False).encode("utf-8")),
        }

    us = {s: rows[s] for s in US if s in rows and "error" not in rows[s]}
    policy = [s for s, r in us.items() if r["policy_in"]]
    policy_tenk_only = [s for s, r in us.items() if r["policy_in"] == ["annual"]]
    timing = [s for s, r in us.items() if r["timing_in"]]
    timing_tenk_only = [s for s, r in us.items() if r["timing_in"] == ["annual"]]
    close_total = sum(r["close_rows"] for r in us.values())
    close_complete = sum(r["close_complete"] for r in us.values())
    peers = [s for s, r in us.items() if r["peers_in"]]
    control = {s: rows.get(s, {}).get("contest_by_other_cik", 0) for s in CONTEST_WITNESSES}
    needs_tenk = len(policy_tenk_only) > C1_TENK_ONLY_MAX or len(timing_tenk_only) > C1_TENK_ONLY_MAX
    tenk_secs = [r["annual_seconds"] for r in us.values() if r.get("annual_seconds") is not None]
    median_tenk = round(statistics.median(tenk_secs), 2) if tenk_secs else None
    worst = max(rows.items(), key=lambda kv: kv[1].get("block_bytes", 0))
    return {
        "read_at": raw["read_at"],
        "rows": rows,
        "C1_policy": f"{len(policy)}/{len(us)}",
        "C1_pass": len(policy) >= C1_MIN,
        "C1_tenk_only": policy_tenk_only,
        "C2_timing": f"{len(timing)}/{len(us)}",
        "C2_pass": len(timing) >= C2_MIN,
        "C2_tenk_only": timing_tenk_only,
        "C3_titles_with_rows": sorted(s for s, r in us.items() if r["close_rows"]),
        "C3_complete": f"{close_complete}/{close_total}",
        "C3_shapes": {s: {"rows": r["close_rows"], "text_is_date": r["close_text_is_date"],
                          "fact_dates": r["close_fact_dates"]}
                      for s, r in us.items() if r["close_rows"]},
        "C3_nulls_named": bool(close_total) and close_complete / close_total < C3_COMPLETE_SHARE,
        "C4_control": control,
        "C4_detection_holds": all(v > 0 for v in control.values()),
        "C4_followed_touched": sorted(s for s in FOLLOWED_US if rows.get(s, {}).get("contest_filings")),
        "C5_as_written": f"{sum(1 for r in us.values() if r['peers_as_written_in'])}/{len(us)}",
        "C5_peers": f"{len(peers)}/{len(us)}",
        "C5_longest_chars": max((r["peers_len"] for r in us.values()), default=0),
        "C5_pass": len(peers) >= C5_MIN,
        "C6_needs_tenk": needs_tenk,
        "C6_median_tenk_seconds": median_tenk,
        "C6_synchronous": (not needs_tenk) or (median_tenk is not None and median_tenk <= C6_MAX_SECONDS),
        "C7_worst": {"symbol": worst[0], "bytes": worst[1].get("block_bytes", 0)},
        "C7_in_governance": worst[1].get("block_bytes", 0) < C7_MAX_BYTES,
        "foreign": {s: {"proxy": rows.get(s, {}).get("proxy"), "annual": rows.get(s, {}).get("annual")}
                    for s in FOREIGN},
    }


SUMMARY = ("C1_policy", "C1_pass", "C1_tenk_only", "C2_timing", "C2_pass", "C2_tenk_only",
           "C3_titles_with_rows", "C3_complete", "C3_shapes", "C3_nulls_named", "C4_control",
           "C4_detection_holds", "C4_followed_touched", "C5_as_written", "C5_peers",
           "C5_longest_chars", "C5_pass", "C6_needs_tenk",
           "C6_median_tenk_seconds", "C6_synchronous", "C7_worst", "C7_in_governance", "foreign")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    if args.fetch:
        if not _identity():
            sys.stdout.write("ni EDGAR_IDENTITY ni SEC_EDGAR_USER_AGENT : la SEC refuse, rien d'ecrit\n")
            return 3
        raw = fetch()
        if all(r.get("_error") for r in raw["symbols"].values()):
            sys.stdout.write("SEC muette sur tout le panel : rien d'ecrit\n")
            return 3
        RAW.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not RAW.exists():
        sys.stdout.write("gel absent : " + str(RAW) + "\n")
        return 3
    res = analyse(json.loads(RAW.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for k in SUMMARY:
        sys.stdout.write(f"{k}: {json.dumps(res[k], ensure_ascii=True)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
