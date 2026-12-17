"""D203-7 : les montants de paie servis sous un autre intitule que celui imprime au-dessus.

    python -m scripts.measure_montants_mal_ranges    # rejoue les grilles gelees (9 min)

Une lecture A PART de la chaine : chaque montant servi est cherche dans sa ligne, puis
replace sous son intitule, par son rang quand la ligne a autant de cases que d'intitules,
par sa position sinon. La position est approximative : une ligne glissee d'une case signale
toutes ses colonnes a la fois, et se relit a la main (KRMD, AMCR). `twice` liste les titres
dont deux intitules tombent dans la meme colonne : un seul des deux est servi.
Resultat commente : docs/phase0/actions-en-prime.md.
"""

from __future__ import annotations

import collections
import json
import re
import sys

from app.services import governance
from scripts import measure_exercices_omis as omis

PARTS = [c for c in governance._COMPENSATION_COLUMNS if c != "total"]
SHARES = re.compile(r"(unit|share|stock)s?\s*(a ?wards?|grants?|\(|shares)", re.I)


def classify(title: str, extractor) -> str | None:
    if re.match(r"(fiscal\s*)?year", title, re.I):
        return "year"
    known = (*governance._AWARD_SYNONYMS, *governance._NEAR_TITLES)
    return (extractor._classify_sct_column(title)
            or next((c for c, p in known if p.match(title)), None)
            or ("stock_awards" if SHARES.search(title) else None))


def _titles(grid: list[list[str]]) -> tuple[int, dict[int, str]] | None:
    head = next((i for i, row in enumerate(grid[:9])
                 if sum(w in " ".join(row).lower() for w in governance._SCT_KEYWORDS) >= 2
                 and not governance._amount_cells(row)), None)
    if head is None:
        return None
    return head, {i: governance._flat_cell(c) for i, c in enumerate(grid[head])
                  if len(re.findall(r"[A-Za-z]", c)) > 2}


def _places(row: list[str], amounts: dict[int, str], titles: dict[int, str], extractor) -> dict:
    """La colonne d'intitule de chaque case qui porte un montant ou un tiret."""
    year = next((i for i, t in titles.items() if classify(t, extractor) == "year"), None)
    after = [i for i in titles if i > (year or 0)]
    if len(after) == len(amounts):
        return dict(zip(amounts, after))
    own = next(i for i, c in enumerate(row) if governance._is_bare_year(c))
    shift = 0 if year is None else year - own
    return {i: max((j for j in after if j <= i + shift + 1), default=None) for i in amounts}


def misplaced(rows: list[dict], grid: list[list[str]], extractor) -> tuple[list, dict]:
    laid = governance._stacked_grid(grid, False) or grid
    if (found := _titles(laid)) is None:
        return [], {}
    head, titles = found
    flags, columns = [], collections.defaultdict(set)
    for title in titles.values():
        columns[classify(title, extractor)].add(title)
    for entry in rows:
        for row in laid[head + 1:]:
            if not any(governance._is_bare_year(c) and str(entry["year"]) in c for c in row):
                continue
            amounts = governance._published_amounts(row) or {}
            values = {i: int(c.replace(",", "")) for i, c in amounts.items() if c[0].isdigit()}
            if entry["total"] not in values.values():
                continue
            places = _places(row, amounts, titles, extractor)
            for column in filter(entry.get, PARTS):
                above = [titles.get(places[i]) for i, v in values.items() if v == entry[column]]
                if above and not any(t and classify(t, extractor) == column for t in above):
                    flags.append([entry["name"], entry["year"], column, entry[column], above])
            break
    return flags, {c: sorted(t) for c, t in columns.items() if c in PARTS and len(t) > 1}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    extractor = omis.base._extractor(governance)
    flags, twice = {}, {}
    for symbol, table, grid in omis.base.cases._seen():
        if table == "executives" and omis.base._is_pay_table(grid):
            rows = omis.base._rows(extractor.extract_summary_compensation(omis._page(grid)))
            found, doubled = misplaced(rows, grid, extractor)
            flags |= {symbol: found} if found else {}
            twice |= {symbol: doubled} if doubled and rows else {}
    sys.stdout.write(json.dumps({"flags": {s: [len(f), *f[:3]] for s, f in flags.items()},
                                 "twice": twice}, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
