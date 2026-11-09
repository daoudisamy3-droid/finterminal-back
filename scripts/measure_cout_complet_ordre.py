"""Phase 0 du lot 8c — le coût complet d'un ordre, barème XTB publié contre ordres réels.

    python -m scripts.measure_cout_complet_ordre --out docs/phase0/cout-complet-ordre-mesure.md

**AUCUN RÉSEAU, AUCUNE BASE.** La sonde lit deux fichiers du dépôt :
`docs/phase0/fiche-ordre-transactions.json` (l'instantané des 19 ordres réels,
déjà versionné par le lot 8a) et les taux transcrits depuis
`docs/sources/xtb-table-frais-commissions-2026-05-29.md`. Elle est donc
rejouable à l'identique, hors ligne, et `transactions` n'est pas touchée.

## Ce que la sonde mesure

1. **le palier de commission réellement applicable au compte** : le chiffre
   d'affaires par mois calendaire, confronté au seuil de 100 000 EUR du barème ;
2. **l'écart entre le barème et ce qui a été payé**, ordre par ordre — le barème
   donne une commission, l'historique en donne une autre ;
3. **la jambe de conversion**, au taux publié de 0,5 %, et de combien elle
   déplace le montant d'équilibre du blocage « frais > 1 % » ;
4. **ce que les taxes locales ajouteraient par place**, la place restant une
   donnée DÉCLARÉE (lot 8b-2) et jamais déduite d'un symbole.

## Les taux viennent du document déposé, jamais de mémoire

Chaque constante porte la page du PDF d'où elle est recopiée. Un taux sans page
citée n'a rien à faire ici.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TRANSACTIONS = ROOT / "docs" / "phase0" / "fiche-ordre-transactions.json"
SOURCE = "docs/sources/xtb-table-frais-commissions-2026-05-29.md"
# La date que le document se donne lui-même, page 1. Elle sert à une seule
# chose : savoir si un désaccord peut s'expliquer par l'âge du barème.
GRID_EFFECTIVE_DATE = "2026-05-29"

# --- Barème XTB du 29/05/2026, recopié avec sa page ---------------------------
# Page 4, « Commissions pour les transactions sur les instruments des marchés
# organisés (Actions, ETF) ».
TURNOVER_THRESHOLD_EUR = 100_000.0
COMMISSION_UNDER = 0.0  # « 0%, minimum 0 EUR »
COMMISSION_OVER = 0.002  # « 0.2%, minimum 10 EUR »
COMMISSION_OVER_MIN_EUR = 10.0
# Page 4, note 2 : majoration de 0,5 % en plus du taux de change.
FX_MARKUP = 0.005
# Page 3, note 5 : 0,8 % le week-end et les jours fériés.
FX_MARKUP_WEEKEND = 0.008
# Page 5, « Frais et taxes imposés par les autorités locales ». La valeur est le
# taux à l'ACHAT ; `None` veut dire « aucune ligne pour ce marché dans le
# barème », ce qui n'est pas « zéro mesuré » — c'est une absence de ligne.
LOCAL_TAX_ON_BUY = {
    "XETR": None,  # l'Allemagne n'a pas de ligne dans la table
    "XNYS": 0.0,  # « Sec Fee : 0% de la valeur des titres vendus »
    "XNAS": 0.0,
    "XLON": 0.005,  # SDRT, siège hors Irlande ; 1 % si siège en Irlande
    "XTSE": None,  # le Canada n'a pas de ligne dans la table
}
# Page 5, notes 2, 3 et 5 : trois taux dépendent d'une LISTE publiée par
# l'administration, pas d'une capitalisation calculée.
TAX_NEEDS_OFFICIAL_LIST = {"France": 1_000_000_000, "Espagne": 1_000_000_000,
                           "Italie": 500_000_000}

# Le seuil de la cellule du lot, inchangé depuis le lot 8a.
FEE_LIMIT = 0.01


def _orders() -> list[dict[str, Any]]:
    """Les ordres réels, lus comme le fait `scripts.measure_fiche_ordre`."""
    raw = json.loads(TRANSACTIONS.read_text(encoding="utf-8"))
    rows = [dict(zip(raw["columns"], row)) for row in raw["rows"]]
    out = []
    for t in rows:
        if t["transaction_type"] not in ("BUY", "SELL"):
            continue
        gross = t["quantity"] * t["unit_price"]
        out.append(
            {
                "id": t["id"],
                "date": t["date"],
                "type": t["transaction_type"],
                "ticker": t["ticker"],
                "currency": t["currency"],
                "gross": gross,
                "gross_eur": gross * t["fx_rate_to_eur"],
                "fees_paid_eur": t["fees"] * t["fx_rate_to_eur"],
            }
        )
    return out


def measure_tier(orders: list[dict[str, Any]]) -> dict[str, Any]:
    """Le palier de commission applicable, mois calendaire par mois calendaire.

    Le barème compte le chiffre d'affaires « dans un délai d'un mois calendaire
    sur tous les comptes enregistrés » — donc on somme par mois, pas sur la vie
    du compte.
    """
    months: dict[str, float] = defaultdict(float)
    for o in orders:
        months[o["date"][:7]] += o["gross_eur"]
    per_month = [
        {
            "month": m,
            "turnover_eur": round(v, 2),
            "share_of_threshold": round(v / TURNOVER_THRESHOLD_EUR, 6),
            "tier": "over" if v > TURNOVER_THRESHOLD_EUR else "under",
        }
        for m, v in sorted(months.items())
    ]
    return {
        "threshold_eur": TURNOVER_THRESHOLD_EUR,
        "months": per_month,
        "max_monthly_turnover_eur": round(max(months.values()), 2),
        "n_months_over_threshold": sum(1 for m in per_month if m["tier"] == "over"),
        "applicable_commission_rate": COMMISSION_UNDER,
    }


def measure_gap(orders: list[dict[str, Any]]) -> dict[str, Any]:
    """Ce que le barème prévoit, contre ce que le compte a payé."""
    rows = []
    for o in orders:
        # Le palier mesuré est « under » sur chaque mois (cf. measure_tier), donc
        # la commission du barème est 0 %, minimum 0 EUR.
        expected = o["gross_eur"] * COMMISSION_UNDER
        rows.append(
            {
                "id": o["id"],
                "date": o["date"],
                "ticker": o["ticker"],
                "gross_eur": round(o["gross_eur"], 4),
                "grid_commission_eur": round(expected, 4),
                "paid_eur": round(o["fees_paid_eur"], 4),
                "gap_eur": round(o["fees_paid_eur"] - expected, 4),
            }
        )
    agree = [r for r in rows if abs(r["gap_eur"]) < 0.005]
    disagree = [r for r in rows if abs(r["gap_eur"]) >= 0.005]
    # Un désaccord POSTÉRIEUR à la date du barème ne peut pas s'expliquer par
    # l'âge du document : c'est le seul contrôle qui tranche entre « barème
    # périmé » et « ligne absente du barème ».
    after = [r for r in disagree if r["date"] >= GRID_EFFECTIVE_DATE]
    return {
        "orders": rows,
        "n_orders": len(rows),
        "n_agree_with_grid": len(agree),
        "n_disagree": len(disagree),
        "disagreement_eur_total": round(sum(r["gap_eur"] for r in rows), 2),
        "gap_values_eur": sorted({round(r["gap_eur"], 2) for r in rows if r["gap_eur"]}),
        "oldest_order": min(r["date"] for r in rows),
        "newest_order": max(r["date"] for r in rows),
        "grid_effective_date": GRID_EFFECTIVE_DATE,
        "n_disagree_after_grid_date": len(after),
        "disagree_after_grid_ids": [r["id"] for r in after],
    }


def measure_conversion(orders: list[dict[str, Any]]) -> dict[str, Any]:
    """La jambe de conversion au taux publié, et le montant d'équilibre.

    L'assiette est la valeur nominale (page 10 : « Valeur nominale
    d'achat/vente → Ask rate pour les ordres d'achat »). Deux hypothèses de
    devise de compte sont calculées : la DONNÉE ne dit pas laquelle est vraie.
    """
    paid = [o for o in orders if o["fees_paid_eur"] > 0]
    median_paid = float(np.median([o["fees_paid_eur"] for o in paid]))
    by_currency: dict[str, int] = defaultdict(int)
    for o in orders:
        by_currency[o["currency"]] += 1

    def _complete(o: dict[str, Any], converts: bool) -> dict[str, Any]:
        fx = o["gross_eur"] * FX_MARKUP if converts else 0.0
        total = o["fees_paid_eur"] + fx
        return {
            "id": o["id"],
            "ticker": o["ticker"],
            "currency": o["currency"],
            "gross_eur": round(o["gross_eur"], 4),
            "order_fee_eur": round(o["fees_paid_eur"], 4),
            "fx_fee_eur": round(fx, 4),
            "complete_cost_eur": round(total, 4),
            "complete_ratio": round(total / o["gross_eur"], 6),
            "over_limit": total / o["gross_eur"] > FEE_LIMIT,
        }

    scenarios = {}
    for name, rule in (
        ("account_eur_every_non_eur_order_converts", lambda o: o["currency"] != "EUR"),
        ("account_holds_the_quote_currency_no_conversion", lambda o: False),
    ):
        rows = [_complete(o, rule(o)) for o in orders]
        scenarios[name] = {
            "orders": rows,
            "n_converted": sum(1 for r in rows if r["fx_fee_eur"] > 0),
            "fx_fee_eur_total": round(sum(r["fx_fee_eur"] for r in rows), 2),
            "complete_cost_eur_total": round(sum(r["complete_cost_eur"] for r in rows), 2),
            "n_over_limit": sum(1 for r in rows if r["over_limit"]),
        }
    return {
        "markup_weekday": FX_MARKUP,
        "markup_weekend": FX_MARKUP_WEEKEND,
        "orders_by_currency": dict(by_currency),
        "median_order_fee_eur": round(median_paid, 6),
        # Un frais fixe seul passe sous 1 % à partir de frais/1 % ; avec une
        # majoration proportionnelle, le seuil est frais/(1 % − majoration).
        "break_even_fee_only_eur": round(median_paid / FEE_LIMIT, 2),
        "break_even_with_conversion_eur": round(
            median_paid / (FEE_LIMIT - FX_MARKUP), 2
        ),
        "break_even_with_weekend_conversion_eur": (
            round(median_paid / (FEE_LIMIT - FX_MARKUP_WEEKEND), 2)
            if FX_MARKUP_WEEKEND < FEE_LIMIT
            else None
        ),
        "largest_order_eur": round(max(o["gross_eur"] for o in orders), 2),
        "scenarios": scenarios,
    }


def measure_local_tax(orders: list[dict[str, Any]]) -> dict[str, Any]:
    """Ce qu'une taxe locale ajouterait, PAR PLACE DÉCLARÉE.

    La place n'est jamais déduite d'un symbole (lot 8b-2) : on rend donc un
    tableau par place, pas une ligne par ordre.
    """
    median_gross = float(np.median([o["gross_eur"] for o in orders]))
    rows = []
    for mic, rate in sorted(LOCAL_TAX_ON_BUY.items()):
        rows.append(
            {
                "exchange": mic,
                "rate_on_buy": rate,
                "tax_on_median_order_eur": (
                    None if rate is None else round(median_gross * rate, 4)
                ),
                "ratio_of_median_order": (
                    None if rate is None else round(rate, 6)
                ),
            }
        )
    return {
        "median_order_gross_eur": round(median_gross, 2),
        "venues": rows,
        "n_venues_without_a_line": sum(1 for r in rows if r["rate_on_buy"] is None),
        "rates_needing_an_official_list": TAX_NEEDS_OFFICIAL_LIST,
    }


def measure() -> dict[str, Any]:
    orders = _orders()
    return {
        "source": SOURCE,
        "n_orders": len(orders),
        "tier": measure_tier(orders),
        "gap": measure_gap(orders),
        "conversion": measure_conversion(orders),
        "local_tax": measure_local_tax(orders),
    }


def render(m: dict[str, Any]) -> str:
    out = io.StringIO()
    w = out.write
    w("# Mesure — le coût complet d'un ordre (lot 8c)\n\n")
    w(
        f"`python -m scripts.measure_cout_complet_ordre`, sans réseau ni base. "
        f"Taux recopiés de `{m['source']}`.\n\n"
    )

    t = m["tier"]
    w("## 1. Le palier de commission applicable au compte\n\n")
    w("| mois | chiffre d'affaires | part du seuil de 100 000 EUR | palier |\n")
    w("|---|---:|---:|---|\n")
    for r in t["months"]:
        w(
            f"| {r['month']} | {r['turnover_eur']:.2f} EUR | "
            f"{r['share_of_threshold'] * 100:.3f} % | {r['tier']} |\n"
        )
    w(
        f"\n**Mois au-dessus du seuil : {t['n_months_over_threshold']}.** "
        f"Chiffre d'affaires mensuel maximal : "
        f"**{t['max_monthly_turnover_eur']:.2f} EUR**. La commission du barème "
        f"est donc **{t['applicable_commission_rate'] * 100:.0f} %, minimum "
        f"0 EUR**, sur chaque ordre du compte.\n\n"
    )

    g = m["gap"]
    w("## 2. Le barème contre ce qui a été payé\n\n")
    w(
        f"{g['n_orders']} ordres, du {g['oldest_order']} au {g['newest_order']}. "
        f"**{g['n_agree_with_grid']} d'accord avec le barème, "
        f"{g['n_disagree']} en désaccord**, pour "
        f"{g['disagreement_eur_total']:.2f} EUR au total. Écarts observés : "
        + ", ".join(f"{v:.2f} EUR" for v in g["gap_values_eur"])
        + ".\n\n"
    )
    w(
        f"**Désaccords POSTÉRIEURS à la date du barème "
        f"({g['grid_effective_date']}) : {g['n_disagree_after_grid_date']}** "
        f"(ordres "
        + ", ".join(str(i) for i in g["disagree_after_grid_ids"])
        + "). Un barème périmé n'explique donc pas le désaccord.\n\n"
    )
    w("| ordre | date | titre | nominal | barème | payé | écart |\n")
    w("|---|---|---|---:|---:|---:|---:|\n")
    for r in g["orders"]:
        w(
            f"| {r['id']} | {r['date']} | {r['ticker']} | {r['gross_eur']:.2f} | "
            f"{r['grid_commission_eur']:.2f} | {r['paid_eur']:.2f} | "
            f"{r['gap_eur']:.2f} |\n"
        )

    c = m["conversion"]
    w("\n## 3. La jambe de conversion, et le montant d'équilibre\n\n")
    w(
        f"Majoration publiée : **{c['markup_weekday'] * 100:.1f} %** en semaine, "
        f"**{c['markup_weekend'] * 100:.1f} %** le week-end et les jours fériés. "
        f"Ordres par devise : "
        + ", ".join(f"{k} {v}" for k, v in sorted(c["orders_by_currency"].items()))
        + ".\n\n"
    )
    w("| frais d'ordre pris seul | avec conversion en semaine | avec conversion de week-end |\n")
    w("|---:|---:|---:|\n")
    w(
        f"| {c['break_even_fee_only_eur']:.2f} EUR | "
        f"{c['break_even_with_conversion_eur']:.2f} EUR | "
        f"{c['break_even_with_weekend_conversion_eur']} |\n"
    )
    w(
        f"\nMontant d'équilibre = frais médian "
        f"({c['median_order_fee_eur']:.6f} EUR) divisé par ce qui reste du 1 % "
        f"une fois la majoration retirée. Le plus gros ordre du compte vaut "
        f"**{c['largest_order_eur']:.2f} EUR**.\n\n"
    )
    for name, s in c["scenarios"].items():
        w(
            f"- `{name}` : {s['n_converted']} ordres convertis, "
            f"{s['fx_fee_eur_total']:.2f} EUR de change, coût complet "
            f"{s['complete_cost_eur_total']:.2f} EUR, "
            f"**{s['n_over_limit']}/{m['n_orders']} au-dessus de 1 %**.\n"
        )

    lt = m["local_tax"]
    w("\n## 4. Les taxes locales, par place DÉCLARÉE\n\n")
    w(
        f"Ordre médian du compte : {lt['median_order_gross_eur']:.2f} EUR. "
        f"La place n'est jamais déduite d'un symbole.\n\n"
    )
    w("| place | taux à l'achat | sur l'ordre médian |\n|---|---|---:|\n")
    for r in lt["venues"]:
        rate = "aucune ligne au barème" if r["rate_on_buy"] is None else f"{r['rate_on_buy'] * 100:.2f} %"
        tax = "—" if r["tax_on_median_order_eur"] is None else f"{r['tax_on_median_order_eur']:.4f} EUR"
        w(f"| {r['exchange']} | {rate} | {tax} |\n")
    w(
        f"\n**{lt['n_venues_without_a_line']} places sur "
        f"{len(lt['venues'])} n'ont aucune ligne dans le barème** — ce qui n'est "
        f"pas « taxe nulle mesurée ». Et trois taux dépendent d'une liste "
        f"nominative publiée par l'administration, pas d'une capitalisation "
        f"calculée : "
        + ", ".join(
            f"{pays} (seuil {seuil:,} EUR)".replace(",", " ")
            for pays, seuil in lt["rates_needing_an_official_list"].items()
        )
        + ".\n"
    )
    return out.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)

    m = measure()
    trace = render(m)
    if args.json:
        args.json.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.out:
        io.open(args.out, "w", encoding="utf-8", newline="").write(trace)
    else:
        sys.stdout.write(trace)
    return 0


if __name__ == "__main__":
    sys.exit(main())
