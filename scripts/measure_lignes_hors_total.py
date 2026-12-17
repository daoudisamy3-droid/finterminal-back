"""D210-7 : combien de lignes de paie servies ne tombent pas sur le total publié.

    python -m scripts.measure_lignes_hors_total --fetch   # lit la SEC par la chaine de l'application, fige
    python -m scripts.measure_lignes_hors_total           # analyse le gel

Chaque circulaire passe par `_fetch_governance_sync`, la lecture que sert l'API : les lignes gelees sont
celles du payload (en dollars, `equity_awards` comprise). Le compte est refait ici, sans le code de
l'application, et compare a ce qu'elle sert quand elle le sert. Protocole : docs/phase0/lignes-hors-total.md.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone

from scripts.measure_actions_administrateurs import ROOT

RAW = ROOT / "lignes-hors-total-brut.json"
OUT = ROOT / "lignes-hors-total.json"
TOLERANCE = 2  # dollars de l'unite publiee : celle de D210-5, D210-6 et `add_unsettled_awards`
ATTEMPTS = 3
BLOCKS = {
    "executive_compensation": ("salary", "bonus", "stock_awards", "option_awards", "non_equity_incentive",
                               "pension_change", "other_compensation", "equity_awards"),
    "director_compensation": ("fees_earned", "stock_awards", "option_awards", "non_equity_incentive",
                              "pension_change", "other_compensation", "equity_awards"),
}
# Fixes AVANT lecture (docs/phase0/lignes-hors-total.md).
PANELS = {
    # D210-6 : treize emetteurs publient un total d'administrateur que leurs cases ne font pas.
    "admin_total_faux": ["PODD", "AMN", "RPRX", "AR", "BLK", "MRSH", "SO", "WOLF", "FLZH", "LQDT", "MDT", "SDOT"],
    # D210-6 : remis sur leur total, plus aucune ligne hors total attendue chez les administrateurs.
    "admin_repares": ["SCHW", "MSEX", "CRH", "EPAC", "GEF", "CTGO", "REPX", "GETY", "SOTK", "MGNI"],
    # D208-4 : une case a `null` sans raison, la ligne sous son total.
    "dirigeants_sous_total": ["PRK", "KLC", "GRML", "FEMY", "ARCT", "NAII", "IMUX", "OIS", "QURE", "CPTP",
                              "RGR", "WOR", "ALLO", "POCI"],
    # Regle de choix : portefeuille et watchlist, emetteurs americains.
    "suivis": ["EOG", "CRWD", "BSX", "ADBE", "NAVN", "RS", "MPWR"],
}


def _juste() -> list[str]:
    """Le panel `juste` de D210-6 : administrateurs tous sur leur total a la lecture de D210-6."""
    raw = json.loads((ROOT / "administrateurs-sous-total-brut.json").read_text(encoding="utf-8"))
    return sorted(raw["panels"]["juste"])[::3]


def off_total(row: dict, columns: tuple[str, ...], unit: int) -> float | None:
    """L'ecart entre la somme des cases et le total publie, `None` sans total ou dans la tolerance."""
    if row.get("total") is None:
        return None
    gap = sum(row.get(c) or 0 for c in columns) - row["total"]
    return gap if abs(gap) > TOLERANCE * unit else None


def fetch() -> int:
    from app.services import edgar as service

    panels = {**PANELS, "juste": _juste()}
    out: dict = {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "panels": {}}
    for panel, symbols in panels.items():
        read = out["panels"].setdefault(panel, {})
        for symbol in symbols:
            for attempt in range(ATTEMPTS):
                started = time.perf_counter()
                try:
                    payload = service._fetch_governance_sync(symbol, None, service.SEC_LIMITER)
                except Exception as e:  # noqa: BLE001 -- une circulaire illisible est une ligne nommee
                    read[symbol] = {"error": f"{type(e).__name__}: {e}"[:200]}
                    time.sleep(5 * (attempt + 1))
                    continue
                read[symbol] = {
                    "filed": (payload.get("proxy") or {}).get("filed_date"),
                    "seconds": round(time.perf_counter() - started, 1),
                    **{block: payload[block] for block in BLOCKS},
                }
                break
            sys.stdout.write(f"{panel} {symbol} {'erreur' if 'error' in read[symbol] else 'lu'}\n")
            sys.stdout.flush()
    RAW.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 0


def analyse() -> int:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    result: dict = {"read_at": raw["read_at"], "tolerance_published_units": TOLERANCE, "panels": {}}
    from app.services import governance

    near = rows_with_total = disagree = 0
    for panel, symbols in raw["panels"].items():
        rows_out = result["panels"].setdefault(panel, {})
        for symbol, read in symbols.items():
            if "error" in read:
                rows_out[symbol] = {"error": read["error"]}
                continue
            entry: dict = {"filed": read["filed"]}
            for block, columns in BLOCKS.items():
                served = read[block]
                unit = 1000 if served.get("published_in_thousands") else 1
                off = []
                for row in served["rows"]:
                    if row.get("total") is not None:
                        rows_with_total += 1
                        gap = sum(row.get(c) or 0 for c in columns) - row["total"]
                        if TOLERANCE * unit < abs(gap) <= 10 * unit:
                            near += 1
                    gap = off_total(row, columns, unit)
                    if gap is not None:
                        off.append({"name": row["name"], "year": row.get("year"), "total": row["total"],
                                    "gap": round(gap)})
                key = "executives" if block.startswith("exec") else "directors"
                # Le gel precede le code : le compte de l'application est rejoue sur les memes lignes.
                app_columns = governance._COMPENSATION_COLUMNS if key == "executives" else governance._DIRECTOR_COLUMNS
                entry[key] = {"rows": len(served["rows"]), "off_total": len(off), "off": off,
                              "served": served.get("rows_off_total"),
                              "app": governance.rows_off_total(served["rows"], app_columns, unit)}
                if entry[key]["app"] != len(off):
                    disagree += 1
            rows_out[symbol] = entry
    result["rows_with_total"] = rows_with_total
    result["gaps_between_2_and_10_units"] = near
    result["tables_where_app_disagrees"] = disagree
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for panel, symbols in result["panels"].items():
        for symbol, entry in symbols.items():
            if "error" in entry:
                sys.stdout.write(f"{panel:22} {symbol:6} ERREUR {entry['error'][:80]}\n")
                continue
            e, d = entry["executives"], entry["directors"]
            sys.stdout.write(f"{panel:22} {symbol:6} dirigeants {e['off_total']}/{e['rows']}"
                             f" administrateurs {d['off_total']}/{d['rows']}"
                             f" servi {e['served']}/{d['served']}\n")
    sys.stdout.write(f"lignes avec total {rows_with_total}, ecart entre 2 et 10 unites {near},"
                     f" tableaux ou l'application compte autrement {disagree}\n")
    return 0


if __name__ == "__main__":
    sys.exit(fetch() if "--fetch" in sys.argv else analyse())
