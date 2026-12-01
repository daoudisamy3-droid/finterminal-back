"""Lot 29-0 — Phase 0 : les plus-values au format de la 2074.

Le résumé du lot 29 dit : « PMP en EUR en `Decimal`, test sur l'exemple BOFiP
(= 103). Tout FIFO est refusé. » Cette sonde confronte ce résumé aux documents
publiés (`docs/sources/bofip-plus-values-pmp-2026-12-01.md`,
`impots-formulaire-2074-2026.md`, `impots-notice-2074-2026.md`) et aux ventes
réelles du compte, avant qu'une ligne n'entre dans `app/` :

1. **Le calcul.** `cessions_2074` rend, pour chaque vente, les lignes 512 à 524
   du cadre 510 : prix de cession au cours de transaction (ligne 514), frais de
   cession (517), prix moyen pondéré d'acquisition HORS frais (520), frais
   d'acquisition à part (522), au prorata des titres cédés. Chaque montant en
   devise est converti en euros au change DE SON opération (BOFiP § 20 et
   § 170), jamais au change du jour de la vente pour un achat. Le PMP ne bouge
   pas à la vente (BOFiP § 50). Tout en `Decimal`.

2. **L'étalon.** Les deux exemples du BOFiP (§ 50 : 103 €, 1 050 € ; puis
   105 €, 600 €) et celui de la notice (105 €, 2 250 €) passent par la même
   fonction (`tests/test_measure_plus_values_2074.py`).

3. **Le compte.** Les quatre ventes du gel 22-0 sont rejouées avec deux jeux de
   change — celui enregistré sur chaque transaction (`auto` : la barre Yahoo du
   jour) et le fixing BCE du jour (gel D62-0) — et comparées au
   `realized_pnl_eur` servi aujourd'hui (`plus-values-2074-servi.json`).

4. **La « même nature ».** Le PMP se tient par série de titres de même nature,
   donc par ISIN : le moteur le tient par ticker, et AIXA / AIXA.DE (un seul
   ISIN) y ont deux prix de revient.

Gels : `docs/phase0/contrat-transactions-served.json` (lot 22-0),
`docs/phase0/change-historique.json` (D62-0),
`docs/phase0/plus-values-2074-servi.json`. Aucun réseau.

Usage :

    python -m scripts.measure_plus_values_2074

Codes de sortie : 0 mesuré ; 2 gel ou source déposée incohérents (rien d'écrit).
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Mapping

from app.services.capital_gains import D, cessions_2074
from scripts.measure_contrat_transactions import EXPECTED_ROWS, SERVED

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "docs" / "sources"
PHASE0 = ROOT / "docs" / "phase0"
FX_HISTORY = PHASE0 / "change-historique.json"
SERVED_PNL = PHASE0 / "plus-values-2074-servi.json"
RESULTS = PHASE0 / "plus-values-2074.json"

# Empreintes relevées au dépôt, le 2026-12-01.
DEPOSITED = {
    "impots-formulaire-2074-2026.pdf": "18d82602a9d11fd44735b458626b0cad52fe046b6cc1e1bc8cb42bbea04be2b5",
    "impots-notice-2074-2026.pdf": "c223c68bd40f899402473c88b41f407bb0440ec44bf849a334488c9db66d5f97",
}

CENT = Decimal("0.01")
UNIT = Decimal("0.0001")


# Les colonnes du gel de la Phase 0 ; le calcul vit dans
# `app/services/capital_gains.py` depuis 29-1.
KEYS = (
    "isin",
    "l512_date",
    "l514_unit_sale_price",
    "l515_quantity",
    "l516_gross_sale",
    "l517_sale_fees",
    "l518_net_sale",
    "l520_pmp",
    "l521_acquisition_price",
    "l522_acquisition_fees",
    "l523_cost",
    "l524_result",
    "rate_to_eur",
)


def display(row: Mapping[str, Any]) -> dict[str, Any]:
    """Une ligne de `cessions_2074` en nombres affichables (centimes, 4 décimales pour l'unitaire)."""
    unit = {"l514_unit_sale_price", "l520_pmp", "l515_quantity", "rate_to_eur"}
    out = {}
    for k in KEYS:
        v = row[k]
        if isinstance(v, Decimal):
            out[k] = float(v.quantize(Decimal("0.00000001") if k in ("l515_quantity", "rate_to_eur") else UNIT if k in unit else CENT))
        else:
            out[k] = v
    return out


def check_deposited(sources: Path = SOURCES) -> list[str]:
    bad = []
    for name, expected in DEPOSITED.items():
        path = sources / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            bad.append(name)
    return bad


def stored_rate(op: Mapping[str, Any]) -> Decimal:
    return Decimal(1) if op["currency"] == "EUR" else D(op["fx_rate_to_eur"])


def ecb_rate(fixings: Mapping[str, Mapping[str, Any]]) -> Callable[[Mapping[str, Any]], Decimal]:
    def rate(op: Mapping[str, Any]) -> Decimal:
        if op["currency"] == "EUR":
            return Decimal(1)
        # EUR/USD de la BCE : dollars pour un euro, donc l'inverse pour l'euro.
        return Decimal(1) / D(fixings[op["date"]]["B"])

    return rate


def same_nature(transactions: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Les ISIN tenus sous plusieurs tickers, et leur PMP hors frais par ticker et par ISIN."""
    by_isin: dict[str, dict[str, list[Mapping[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for t in transactions:
        if t["transaction_type"] == "BUY":
            by_isin[t["isin"]][t["ticker"]].append(t)
    out = []
    for isin, tickers in sorted(by_isin.items()):
        if len(tickers) < 2:
            continue

        def pmp(rows: list[Mapping[str, Any]]) -> Decimal:
            q = sum((D(r["quantity"]) for r in rows), Decimal(0))
            return sum((D(r["quantity"]) * D(r["unit_price"]) for r in rows), Decimal(0)) / q

        every = [r for rows in tickers.values() for r in rows]
        out.append(
            {
                "isin": isin,
                "pmp_by_ticker": {k: float(pmp(v).quantize(UNIT)) for k, v in sorted(tickers.items())},
                "pmp_by_isin": float(pmp(every).quantize(UNIT)),
            }
        )
    return out


def measure(spec: Mapping[str, Any], fixings: Mapping[str, Any], served: Mapping[str, Any]) -> dict[str, Any]:
    tx = spec["transactions"]
    stored = cessions_2074(tx, stored_rate)
    ecb = cessions_2074(tx, ecb_rate(fixings))
    total_stored = sum((r["l524_result"] for r in stored), Decimal(0))
    total_ecb = sum((r["l524_result"] for r in ecb), Decimal(0))
    served_total = D(served["realized_pnl_eur_total"])
    by_isin_served = {p["isin"]: D(p["realized_pnl_eur"]) for p in served["closed_positions"]}
    per_isin = []
    for isin in sorted(by_isin_served):
        s = sum((r["l524_result"] for r in stored if r["isin"] == isin), Decimal(0))
        e = sum((r["l524_result"] for r in ecb if r["isin"] == isin), Decimal(0))
        per_isin.append(
            {
                "isin": isin,
                "served_realized_pnl_eur": float(by_isin_served[isin].quantize(CENT)),
                "l524_stored_rate": float(s.quantize(CENT)),
                "l524_ecb_rate": float(e.quantize(CENT)),
                "served_minus_stored": float((by_isin_served[isin] - s).quantize(CENT)),
                "ecb_minus_stored": float((e - s).quantize(CENT)),
            }
        )
    return {
        "read_at": spec["read_at"],
        "served_read_at": served["read_at"],
        "cessions_stored_rate": [display(r) for r in stored],
        "cessions_ecb_rate": [display(r) for r in ecb],
        "per_isin": per_isin,
        "totals": {
            "served_realized_pnl_eur": float(served_total.quantize(CENT)),
            "l524_stored_rate": float(total_stored.quantize(CENT)),
            "l524_ecb_rate": float(total_ecb.quantize(CENT)),
        },
        "same_nature": same_nature(tx),
    }


def main() -> int:
    bad = check_deposited()
    if bad:
        sys.stdout.write(f"sources deposees absentes ou changees : {bad}\n")
        return 2
    spec = json.loads(SERVED.read_text(encoding="utf-8"))
    if len(spec["transactions"]) != EXPECTED_ROWS:
        sys.stdout.write(f"gel incomplet : {len(spec['transactions'])} lignes\n")
        return 2
    fixings = json.loads(FX_HISTORY.read_text(encoding="utf-8"))["taux"]
    served = json.loads(SERVED_PNL.read_text(encoding="utf-8"))
    result = measure(spec, fixings, served)
    RESULTS.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in result["cessions_stored_rate"]:
        sys.stdout.write(
            f"  {r['isin']} {r['l512_date']} 518 {r['l518_net_sale']} 520 {r['l520_pmp']} "
            f"521 {r['l521_acquisition_price']} 522 {r['l522_acquisition_fees']} 524 {r['l524_result']}\n"
        )
    for p in result["per_isin"]:
        sys.stdout.write(f"  {p}\n")
    sys.stdout.write(f"totaux : {result['totals']}\n")
    sys.stdout.write(f"meme nature : {result['same_nature']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
