"""D110 — une capitalisation calculée sur un cours ou des actions périmés.

    python -m scripts.measure_capitalisation_perimee --freeze PAGE.txt ...   # fige
    python -m scripts.measure_capitalisation_perimee                         # relit le gel

Protocole, règles Rp et Rs, critères C0 à C3 :
`docs/phase0/capitalisation-perimee.md` §2, poussé avant la lecture
(`198fa29`).

`--freeze` lit les pages `screener` (`min_market_cap=1`) enregistrées par le
client MCP — l'API de production n'est pas joignable depuis un script —,
`company_tickers.json` du jour (contact SEC lu dans l'environnement, jamais
imprimé) et les jeux SEC « Financial Statement and Notes » 2026_08 à 2026_11
déjà téléchargés par D109-0 dans `mesures/fsn/`. Sortie 3, rien d'écrit, si
une source manque.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.measure_capitalisation_intitule import classify  # noqa: E402

GEL = Path("docs/phase0/capitalisation-perimee-gel.json")
OUT = Path("docs/phase0/capitalisation-perimee.json")
FSN = Path("mesures/fsn")
MONTHS = ("2026_08", "2026_09", "2026_10", "2026_11")
TICKERS = "https://www.sec.gov/files/company_tickers.json"
WITNESS = "SWKHL"
# Titres du portefeuille (fiche FinTerminal) et de la liste suivie (MCP
# `watchlist`, 2026-12-06) : C3 les liste s'ils sont touchés.
FOLLOWED = (
    "RIO", "AIXA", "EOG", "VOXR", "CRWD", "NVO",
    "NAVN", "RS", "MPWR", "KEX", "ARDX", "TTAN",
)

RP_DAYS = 7
RS_DAYS = 200
C1_MAX = 0.05
C2_MAX = 0.02
KEEP = (
    "symbol", "name", "price", "price_date", "shares_outstanding",
    "shares_as_of", "shares_basis", "market_cap_usd", "market_cap_status",
)


class SourceMissing(RuntimeError):
    """Une source manque : on n'écrit rien."""


def read_pages(paths: list[Path]) -> tuple[list[dict], dict]:
    rows: dict[str, dict] = {}
    meta: dict = {}
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        body = payload["body"]
        snap = body["market_snapshot_date"]
        if meta.setdefault("market_snapshot_date", snap) != snap:
            raise SourceMissing(f"deux passages market dans les pages : {snap}")
        meta["total"] = body["total"]
        for item in body["items"]:
            rows[item["symbol"]] = {k: item.get(k) for k in KEEP}
    return sorted(rows.values(), key=lambda r: r["symbol"]), meta


def fetch_tickers() -> dict[str, int]:
    agent = os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")
    if not agent:
        raise SourceMissing("aucun contact SEC dans l'environnement")
    for attempt in range(3):
        try:
            req = urllib.request.Request(TICKERS, headers={"User-Agent": agent})
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read())
            return {str(r["ticker"]).upper(): int(r["cik_str"]) for r in data.values()}
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(2 * (attempt + 1))
    raise SourceMissing("company_tickers.json illisible")


def read_fsn() -> tuple[dict[int, str], dict[int, str]]:
    """`{cik: dernier dépôt 10-K/10-Q}` et `{cik: dernière date d'actions de page de garde}`."""
    periodic: dict[int, str] = {}
    cover: dict[int, str] = {}
    for month in MONTHS:
        path = FSN / f"{month}_notes.zip"
        if not path.exists():
            raise SourceMissing(f"{path} absent (D109-0 --fetch)")
        with zipfile.ZipFile(path) as zf:
            owners: dict[str, set[int]] = {}
            reader = csv.DictReader(
                io.TextIOWrapper(zf.open("sub.tsv"), encoding="utf-8", errors="replace"),
                delimiter="\t", quoting=csv.QUOTE_NONE,
            )
            for row in reader:
                ciks = {int(row["cik"])} | {
                    int(c) for c in re.findall(r"\d+", row.get("aciks") or "")
                }
                owners[row["adsh"]] = ciks
                if row["form"].startswith(("10-K", "10-Q")):
                    for cik in ciks:
                        if row["filed"] > periodic.get(cik, ""):
                            periodic[cik] = row["filed"]
            with zf.open("num.tsv") as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
                header = text.readline().rstrip("\r\n").split("\t")
                idx = {name: i for i, name in enumerate(header)}
                for line in text:
                    if "EntityCommonStockSharesOutstanding" not in line:
                        continue
                    cells = line.rstrip("\r\n").split("\t")
                    if cells[idx["tag"]] != "EntityCommonStockSharesOutstanding":
                        continue
                    when = cells[idx["ddate"]]
                    for cik in owners.get(cells[idx["adsh"]], ()):
                        if when > cover.get(cik, ""):
                            cover[cik] = when
    return periodic, cover


def _day(value: str | None) -> date | None:
    if not value:
        return None
    value = value.replace("-", "")
    return date(int(value[:4]), int(value[4:6]), int(value[6:8]))


def freeze(pages: list[Path]) -> dict:
    rows, meta = read_pages(pages)
    if len(rows) != meta["total"]:
        raise SourceMissing(f"{len(rows)} lignes lues pour {meta['total']} servies")
    tickers = fetch_tickers()
    periodic, cover = read_fsn()
    for r in rows:
        cik = tickers.get(r["symbol"])
        r["cik"] = cik
        r["last_periodic_filed"] = periodic.get(cik) if cik else None
        r["fsn_cover_shares_date"] = cover.get(cik) if cik else None
    return {
        "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "market_snapshot_date": meta["market_snapshot_date"],
        "served_total": meta["total"],
        "fsn_months": list(MONTHS),
        "rows": rows,
    }


def analyse(gel: dict) -> dict:
    ref = _day(gel["market_snapshot_date"])
    rows = [r for r in gel["rows"] if r["market_cap_status"] == "computed"]
    for r in rows:
        r["a_p"] = (ref - _day(r["price_date"])).days if r["price_date"] else None
        r["a_s"] = (ref - _day(r["shares_as_of"])).days if r["shares_as_of"] else None
        r["filer"] = None if r["cik"] is None else r["last_periodic_filed"] is not None
        r["other_paper"] = classify(r["name"]) == "other"
        r["Rp"] = r["a_p"] is not None and r["a_p"] > RP_DAYS
        r["Rs"] = r["a_s"] is not None and r["a_s"] > RS_DAYS
        fresher = _day(r["fsn_cover_shares_date"])
        r["fresher_cover_in_fsn"] = (
            fresher is not None and r["shares_as_of"] is not None
            and fresher > _day(r["shares_as_of"])
        )

    def brief(r: dict) -> dict:
        return {
            k: r[k] for k in (
                "symbol", "name", "market_cap_usd", "price_date", "a_p",
                "shares_as_of", "shares_basis", "a_s", "cik", "filer",
                "last_periodic_filed", "fsn_cover_shares_date", "other_paper",
            )
        }

    def histogram(key: str, bounds: tuple[int, ...]) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in rows:
            v = r[key]
            label = "null" if v is None else next(
                (f"<={b}" for b in bounds if v <= b), f">{bounds[-1]}"
            )
            out[label] = out.get(label, 0) + 1
        return out

    hit_p = [r for r in rows if r["Rp"]]
    hit_s = [r for r in rows if r["Rs"]]
    filers = [r for r in rows if r["filer"]]
    filers_hit = [r for r in filers if r["Rs"]]
    witness = next((r for r in rows if r["symbol"] == WITNESS), None)
    c1 = len(hit_p) / len(rows) if rows else 0.0
    c2 = len(filers_hit) / len(filers) if filers else 0.0
    criteria = {
        "C0": {"witness_in_P": witness is not None,
               "pass": bool(witness and (witness["Rp"] or witness["Rs"]))},
        "C1": {"value": round(c1, 4), "threshold": C1_MAX, "hits": len(hit_p),
               "pass": c1 <= C1_MAX},
        "C2": {"value": round(c2, 4), "threshold": C2_MAX, "filers": len(filers),
               "filers_hit": len(filers_hit), "pass": c2 <= C2_MAX},
    }
    retained = []
    if criteria["C0"]["pass"]:
        if criteria["C1"]["pass"]:
            retained.append("Rp")
        if criteria["C2"]["pass"]:
            retained.append("Rs")
    return {
        "read_at": gel["read_at"],
        "market_snapshot_date": gel["market_snapshot_date"],
        "P": len(rows),
        "without_cik": sum(1 for r in rows if r["cik"] is None),
        "filers": len(filers),
        "non_filers": sum(1 for r in rows if r["filer"] is False),
        "a_p_histogram": histogram("a_p", (0, 1, 3, 7, 30, 90, 365)),
        "a_s_histogram": histogram("a_s", (60, 100, 150, 200, 300, 400)),
        "basis": {b: sum(1 for r in rows if r["shares_basis"] == b)
                  for b in sorted({r["shares_basis"] for r in rows if r["shares_basis"]})},
        "criteria": criteria,
        "retained": retained,
        "Rp_hits": [brief(r) for r in hit_p],
        "Rs_hits_non_filers": [brief(r) for r in hit_s if not r["filer"]],
        "Rs_hits_filers_count": len(filers_hit),
        "Rs_hits_filers_with_fresher_cover_in_fsn": sum(
            1 for r in filers_hit if r["fresher_cover_in_fsn"]
        ),
        "Rs_hits_filers_sample": [brief(r) for r in filers_hit[:25]],
        "other_paper_hit": [brief(r) for r in rows if r["other_paper"] and (r["Rp"] or r["Rs"])],
        "followed_hit": [brief(r) for r in rows
                         if r["symbol"] in FOLLOWED and (r["Rp"] or r["Rs"])],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", nargs="*", type=Path)
    args = parser.parse_args()
    if args.freeze:
        try:
            gel = freeze(args.freeze)
        except SourceMissing as exc:
            print(f"source manquante : {exc}", file=sys.stderr)
            return 3
        rows = gel.pop("rows")
        head = json.dumps(gel, ensure_ascii=False, indent=1)[:-2]
        body = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
        GEL.write_text(f'{head},\n "rows": [\n{body}\n]\n}}\n', encoding="utf-8")
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    result = analyse(gel)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    crit = result["criteria"]
    print(f"P={result['P']} sans_cik={result['without_cik']} deposants={result['filers']}")
    print(f"C0={crit['C0']} C1={crit['C1']} C2={crit['C2']} retenues={result['retained']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
