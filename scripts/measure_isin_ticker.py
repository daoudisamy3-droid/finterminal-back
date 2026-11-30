"""Lot 22-2b — Phase 0 : un ISIN peut-il dire, seul, quel ticker saisir ?

Daoudi a demandé au ticket `#736` que le ticker soit « résolu à partir de
l'ISIN, pas tapé à la main ». Aucune source servie ne le fait : `symbol_search`
ne sert aucun ISIN, et `yfinance.Ticker.isin` a été mesuré faux (`ASML.AS`,
`MC.PA`). Deux pistes restent, et ce script mesure les deux :

1. **Règle interne** — un ISIN déjà saisi impose son ticker. Après 22-2, la
   base garantit qu'un ISIN ne porte qu'un ticker, donc la réponse est unique.
   Rejouée dans l'ordre de saisie (`id`) sur les 46 lignes du gel de 22-0,
   APRÈS le renommage AIXA → AIXA.DE tranché au ticket `#736`.
2. **L'univers** — la table `universe` porte l'ISIN publié par
   FinanceDatabase (lot 2 bis, `docs/phase0/universe-isin.md`), avec la place
   (`exchange`) et `delisted`. Un ISIN y désigne PLUSIEURS cotations (Atlas
   Copco : trois) ; la question est de savoir si une règle fixe choisit LA
   cotation que Daoudi saisit.

**Critères fixés AVANT la lecture des données** (ce docstring est committé
avant le premier `--freeze`) :

- **C1 couverture** : l'ISIN est dans l'amont pour au moins 90 % des ISIN
  distincts du portefeuille (panel A).
- **C2 présence** : le ticker saisi figure parmi les cotations de son ISIN pour
  100 % des ISIN couverts du panel A, et au moins 90 % du panel B.
- **C3 choix** : la règle R ci-dessous rend EXACTEMENT le ticker saisi pour
  100 % des ISIN couverts du panel A et au moins 90 % du panel B, et **ne rend
  jamais un autre ticker** (zéro faux choix : une absence de choix se rattrape
  à l'écran, un faux choix se saisit sans être vu).
- **C4 règle interne** : sur le rejeu, aucun ticker imposé ne diffère du ticker
  saisi (descriptif sinon : part des lignes titres couvertes).

**Règle R** (fixée d'avance, n'utilise que des colonnes de `universe`) :
cotations de l'ISIN, non radiées, dont la place appartient aux places
principales de la devise de l'opération (`MAIN_PLACES`) ; s'il en reste
exactement une, c'est elle ; sinon aucun choix.

**Panels.** A : les ISIN des 46 lignes (gel MCP de 22-0), devise de
l'opération. B : la watchlist servie au MCP le 2026-11-30 (règle : toute la
liste, sans tri) ; l'ISIN est celui que l'amont donne au symbole suivi, la
devise celle de sa place.

Usage :

    python -m scripts.measure_isin_ticker --freeze <dossier des CSV amont>
    python -m scripts.measure_isin_ticker

`--freeze` lit les CSV FinanceDatabase déjà téléchargés (ceux de
`scripts.measure_universe_isin`) et ne garde que les lignes des ISIN des
panels, dans `docs/phase0/isin-ticker-gel.json`. Sans argument, le script
rejoue le gel et écrit `docs/phase0/isin-ticker.json`.

Codes de sortie : 0 mesuré ; 2 gel absent ou incomplet (rien d'écrit) ;
3 dossier amont illisible au `--freeze` (rien d'écrit).
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
SERVED = PHASE0 / "contrat-transactions-served.json"
GEL = PHASE0 / "isin-ticker-gel.json"
RESULTS = PHASE0 / "isin-ticker.json"

EXPECTED_ROWS = 46

# Ticket `#736`, option 1 : les quatre lignes AIXA prennent la forme AIXA.DE.
RENAMES = {("AIXA", "DE000A0WMPJ6"): "AIXA.DE"}

# Panel B : la watchlist servie au MCP le 2026-11-30 vers 09:40 UTC.
WATCHLIST = ("NAVN", "6525.T", "RS", "MPWR", "KEX", "ARDX", "TTAN")

# Places principales par devise, codes de place de FinanceDatabase (ceux de
# `universe.exchange`). Les places régionales allemandes (BER, DUS, FRA, HAM,
# HAN, MUN, STU) et le gré à gré américain (PNK, OQB, OQX, OEM) en sont
# exclus : ce sont des cotations secondaires d'un titre coté ailleurs.
MAIN_PLACES = {
    "USD": frozenset({"NYQ", "NMS", "NGM", "NCM", "ASE", "PCX", "BTS"}),
    "EUR": frozenset(
        {"GER", "PAR", "AMS", "MIL", "MCE", "BRU", "LIS", "VIE", "HEL", "ISE"}
    ),
    "JPY": frozenset({"JPX"}),
}

C1_MIN = 0.90
C2_MIN_B = 0.90
C3_MIN_B = 0.90


def _write(text: str) -> None:
    sys.stdout.buffer.write((text + "\n").encode("ascii", "replace"))


def currency_of_place(exchange: str | None) -> str | None:
    for currency, places in MAIN_PLACES.items():
        if exchange in places:
            return currency
    return None


def rule_r(candidates: list[dict[str, Any]], currency: str) -> str | None:
    """La règle R : une seule cotation vivante sur une place principale."""
    places = MAIN_PLACES.get(currency, frozenset())
    kept = [
        c["symbol"]
        for c in candidates
        if not c["delisted"] and c["exchange"] in places
    ]
    return kept[0] if len(kept) == 1 else None


def _panel_a(transactions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for tx in transactions:
        if not tx.get("isin"):
            continue
        ticker = RENAMES.get((tx["ticker"], tx["isin"]), tx["ticker"])
        out.setdefault(tx["isin"], {"ticker": ticker, "currency": tx["currency"]})
    return out


def internal_rule(transactions: list[dict[str, Any]]) -> dict[str, Any]:
    """Rejeu dans l'ordre de saisie : l'ISIN déjà vu impose-t-il le bon ticker ?"""
    seen: dict[str, str] = {}
    titled = imposed = mismatches = 0
    mismatch_ids: list[int] = []
    for tx in sorted(transactions, key=lambda t: t["id"]):
        isin = tx.get("isin")
        if not isin:
            continue
        titled += 1
        ticker = RENAMES.get((tx["ticker"], isin), tx["ticker"])
        if isin in seen:
            imposed += 1
            if seen[isin] != ticker:
                mismatches += 1
                mismatch_ids.append(tx["id"])
        else:
            seen[isin] = ticker
    return {
        "title_lines_with_isin": titled,
        "ticker_imposed_by_an_earlier_line": imposed,
        "first_entry_of_an_isin": titled - imposed,
        "imposed_differs_from_typed": mismatches,
        "mismatch_ids": mismatch_ids,
        "c4_passes": mismatches == 0,
    }


def _score(panel: dict[str, dict[str, Any]], rows: dict[str, list]) -> dict[str, Any]:
    lines = []
    for isin, wanted in sorted(panel.items()):
        candidates = rows.get(isin, [])
        chosen = rule_r(candidates, wanted["currency"]) if candidates else None
        lines.append(
            {
                "isin": isin,
                "ticker": wanted["ticker"],
                "currency": wanted["currency"],
                "covered": bool(candidates),
                "candidates": [
                    f"{c['symbol']} ({c['exchange']}{', radiée' if c['delisted'] else ''})"
                    for c in candidates
                ],
                "present": wanted["ticker"] in {c["symbol"] for c in candidates},
                "rule_r": chosen,
                "verdict": (
                    "absent de l'amont"
                    if not candidates
                    else "juste"
                    if chosen == wanted["ticker"]
                    else "aucun choix"
                    if chosen is None
                    else "FAUX CHOIX"
                ),
            }
        )
    covered = [line for line in lines if line["covered"]]
    n = len(lines)
    nc = len(covered)
    return {
        "isins": n,
        "covered": nc,
        "present": sum(line["present"] for line in covered),
        "right": sum(line["verdict"] == "juste" for line in covered),
        "no_choice": sum(line["verdict"] == "aucun choix" for line in covered),
        "wrong": sum(line["verdict"] == "FAUX CHOIX" for line in covered),
        "lines": lines,
    }


def freeze(fdb_dir: Path) -> int:
    files = sorted(fdb_dir.glob("*.csv"))
    if not files:
        _write(f"aucun CSV dans {fdb_dir}")
        return 3
    served = json.loads(SERVED.read_text(encoding="utf-8"))
    wanted_isins = set(_panel_a(served["transactions"]))
    by_symbol: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    upstream_rows = 0
    for path in files:
        with path.open(encoding="utf-8", errors="replace", newline="") as fh:
            for row in csv.DictReader(fh):
                upstream_rows += 1
                symbol = (row.get("symbol") or "").strip()
                isin = (row.get("isin") or "").strip()
                if symbol in WATCHLIST and isin:
                    by_symbol[symbol] = isin
                rows.append(
                    {
                        "symbol": symbol,
                        "isin": isin,
                        "exchange": (row.get("exchange") or "").strip() or None,
                        "delisted": (row.get("delisted") or "").strip().lower()
                        in ("true", "1"),
                    }
                )
    wanted_isins |= set(by_symbol.values())
    kept = [r for r in rows if r["isin"] in wanted_isins]
    gel = {
        "read_from": "FinanceDatabase, dossier database/equities, CSV deja telecharges par scripts.measure_universe_isin",
        "files": len(files),
        "upstream_rows": upstream_rows,
        "watchlist": list(WATCHLIST),
        "watchlist_isin": by_symbol,
        "rows": sorted(kept, key=lambda r: (r["isin"], r["symbol"])),
    }
    GEL.write_text(
        json.dumps(gel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    _write(f"gel ecrit : {len(kept)} lignes amont, {len(files)} fichiers")
    return 0


def measure() -> int:
    if not GEL.exists() or not SERVED.exists():
        _write("gel absent : lancer --freeze d'abord")
        return 2
    served = json.loads(SERVED.read_text(encoding="utf-8"))
    transactions = served["transactions"]
    if len(transactions) != EXPECTED_ROWS:
        _write(f"gel incomplet : {len(transactions)} lignes")
        return 2
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    rows: dict[str, list] = {}
    for row in gel["rows"]:
        rows.setdefault(row["isin"], []).append(row)
    exchange_of = {r["symbol"]: r["exchange"] for r in gel["rows"]}

    panel_a = _panel_a(transactions)
    panel_b: dict[str, dict[str, Any]] = {}
    b_without_isin = []
    for symbol in gel["watchlist"]:
        isin = gel["watchlist_isin"].get(symbol)
        if not isin:
            b_without_isin.append(symbol)
            continue
        panel_b[isin] = {
            "ticker": symbol,
            "currency": currency_of_place(exchange_of.get(symbol)),
        }

    a = _score(panel_a, rows)
    b = _score(panel_b, rows)
    b["watchlist_without_upstream_isin"] = b_without_isin
    internal = internal_rule(transactions)

    criteria = {
        "c1_coverage_a": a["covered"] / a["isins"] if a["isins"] else None,
        "c1_passes": a["isins"] > 0 and a["covered"] / a["isins"] >= C1_MIN,
        "c2_passes": a["present"] == a["covered"]
        and b["covered"] > 0
        and b["present"] / b["covered"] >= C2_MIN_B,
        "c3_passes": a["right"] == a["covered"]
        and a["wrong"] == 0
        and b["wrong"] == 0
        and b["covered"] > 0
        and b["right"] / b["covered"] >= C3_MIN_B,
        "c4_passes": internal["c4_passes"],
    }
    out = {
        "gel": {"files": gel["files"], "upstream_rows": gel["upstream_rows"]},
        "panel_a": a,
        "panel_b": b,
        "internal_rule": internal,
        "criteria": criteria,
    }
    RESULTS.write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    _write(json.dumps(criteria))
    for panel in (a, b):
        for line in panel["lines"]:
            _write(f"{line['ticker']:8} {line['verdict']:18} {line['candidates']}")
    _write(json.dumps({k: v for k, v in internal.items()}))
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--freeze":
        return freeze(Path(argv[1]))
    if argv:
        _write(__doc__ or "")
        return 2
    return measure()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
