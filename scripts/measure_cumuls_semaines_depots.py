"""D234, troisième protocole : d'autres émetteurs, et un témoin pris dans les dépôts.

    python -m scripts.measure_cumuls_semaines_depots

Aucun réseau, toute l'archive SEC, deux balises. Le témoin est la somme de quatre
trimestres isolés PUBLIÉS (le quatrième l'était dans le 10-K jusqu'en 2020).
Protocole et critères : `docs/phase0/cumuls-douze-semaines.md` §8.
"""

from __future__ import annotations

import json
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts as xf  # noqa: E402
from app.services import xbrl_quarters as xq  # noqa: E402
from app.services import xbrl_ttm  # noqa: E402
from scripts.measure_cumuls_semaines import ARCHIVE, NEW, OLD, WORKERS, reader  # noqa: E402

OUT = Path("docs/phase0/cumuls-douze-semaines-depots.json")
#: Les émetteurs déjà lus par les deux premiers protocoles n'y jugent plus rien.
READ_ALREADY = (
    Path("docs/phase0/cumuls-douze-semaines.json"),
    Path("docs/phase0/cumuls-douze-semaines-rejeu.json"),
)
TAGS = ("NetIncomeLoss", "OperatingIncomeLoss")
SINGLE = (75, 125)
TWELVE_MONTHS = (355, 378)


def rows_of(body: bytes, tag: str) -> list[dict[str, Any]]:
    """Les faits USD d'une balise, sans décoder le reste du fichier."""
    at = body.find(b'"%s":{' % tag.encode())
    if at < 0:
        return []
    node, _ = json.JSONDecoder().raw_decode(
        body[at + len(tag) + 3:at + 4_000_000].decode("utf-8", "ignore"))
    return xq._usd_rows({"facts": {xf.USGAAP: {tag: node}}}, tag)


def four_published(rows: list[dict[str, Any]], end: str) -> float | None:
    """Quatre trimestres isolés contigus, publiés, qui finissent à `end`."""
    singles = [r for r in rows if xq._in(xq._days(r), SINGLE)]
    chain: list[dict[str, Any]] = []
    for _ in range(4):
        if chain:
            start = chain[-1]["start"]
            found = [r for r in singles if xq._follows(r["end"], start)]
        else:
            found = [r for r in singles if xq._near(r["end"], end)]
        if not found:
            return None
        chain.append(xbrl_ttm._latest(found))
    span = (xq._d(chain[0]["end"]) - xq._d(chain[-1]["start"])).days
    return sum(float(r["val"]) for r in chain) if xq._in(span, TWELVE_MONTHS) else None


def read_tag(cik: int, tag: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out, done = [], set()
    annual = [r for r in rows if xf._is_annual_duration(r)
              and xq._form(r) in xf.ANNUAL_REPORT_FORMS]
    for close in sorted({str(r["end"])[:10] for r in annual}):
        known = {id(r) for r in reader(OLD)(rows, close)}
        for r in reader(NEW)(rows, close):
            end, filed = str(r["end"])[:10], str(r["filed"])
            own = max(str(x["end"])[:10] for x in rows if x["accn"] == r["accn"])
            if id(r) in known or end != own or (close, end) in done:
                continue
            past = [x for x in rows if str(x["filed"]) <= filed]
            years = [x for x in annual if str(x["filed"]) <= filed and xq._near(x["end"], close)]
            total = four_published(past, end)
            if not years or total is None:
                continue
            done.add((close, end))
            year = xbrl_ttm._latest(years)
            facts = {"facts": {xf.USGAAP: {tag: {"units": {"USD": past}}}}}
            cell = xbrl_ttm.trailing_concept(
                facts, {"tag_used": tag, "end": year["end"], "value": float(year["val"]),
                        "filed": year["filed"]}, end)
            out.append({"cik": cik, "tag": tag, "end": end, "days": xq._days(r),
                        "ours": cell["value"], "reason": cell["reason"], "published": total})
    return out


def read_slice(part: int) -> list[dict[str, Any]]:
    xbrl_ttm._year_to_date = reader(NEW)
    skip = {r["cik"] for path in READ_ALREADY
            for r in (lambda d: d["issuers"] if isinstance(d, dict) else d)(
                json.loads(path.read_text(encoding="utf-8")))}
    out = []
    with zipfile.ZipFile(ARCHIVE) as zf:
        names = sorted(n for n in zf.namelist() if n.startswith("CIK"))
        for name in names[part::WORKERS]:
            cik = int(Path(name).stem[3:13])
            if cik in skip:
                continue
            body = zf.read(name)
            if b'"10-Q"' not in body:
                continue
            for tag in TAGS:
                out += read_tag(cik, tag, rows_of(body, tag))
    return out


def main() -> int:
    started = time.time()
    with ProcessPoolExecutor(WORKERS) as pool:
        cells = [c for part in pool.map(read_slice, range(WORKERS)) for c in part]
    cells.sort(key=lambda c: (c["cik"], c["tag"], c["end"]))
    for c in cells:
        c["agree"] = None if c["ours"] is None else xq.concordant(c["ours"], c["published"])
    judged = [c for c in cells if c["agree"] is not None]
    per: dict[int, list[bool]] = {}
    for c in judged:
        per.setdefault(c["cik"], []).append(c["agree"])
    out = {
        "F1_agree_pct": round(100 * sum(c["agree"] for c in judged) / len(judged), 2)
        if judged else None,
        "F2_compared": len(judged), "F3_issuers": len(per),
        "refused": dict(Counter(c["reason"] for c in cells if c["agree"] is None)),
        "lengths": dict(sorted(Counter(c["days"] for c in judged).items())),
        "per_issuer": {k: [sum(v), len(v)] for k, v in per.items()},
        "disagreements": [c for c in judged if not c["agree"]],
    }
    OUT.write_text(json.dumps({**out, "cells": cells}, indent=1), encoding="utf-8")
    sys.stdout.write(json.dumps(out) + f"\n{time.time() - started:.0f}s\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
