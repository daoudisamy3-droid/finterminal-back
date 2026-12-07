"""Les plus-values au format du cadre 510 de la 2074 (lot 29-1).

Module stdlib pur, sans réseau. Décision et sources :
`docs/phase0/plus-values-2074.md` ; documents cités dans `docs/sources/`.

La fiche reproduit les lignes 512 à 524, sans choisir à la place du déclarant et
**sans calculer d'impôt dû**. Le `realized_pnl_eur` du portefeuille n'est pas ce
résultat (§3) : l'écart se dit dans la réponse.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Callable, Iterable, Mapping

from app.services.portfolio_engine import _as_date, split_factor

FX_SET = "ecb_reference"
CENT = Decimal("0.01")
UNIT = Decimal("0.0001")
FINE = Decimal("0.00000001")
# Quantités saisies à 8 décimales au plus ; un ratio de regroupement flottant
# laisse un reste en dessous.
EPS = Decimal("0.000000001")

REALIZED_PNL_NOTE = (
    "Le realized_pnl_eur de /portfolio/summary n'est pas ce résultat : il tient "
    "le prix de revient par ticker, frais compris, et convertit chaque opération "
    "au change enregistré avec elle, pas au fixing BCE. L'écart peut aller "
    "jusqu'au signe (docs/phase0/plus-values-2074.md §3)."
)

TO_VERIFY: tuple[dict[str, str], ...] = (
    {
        "item": "settlement_date_not_entered",
        "source": "impots-notice-2074-2026.md page 11",
        "note": "la ligne 512 demande la date de règlement-livraison ; seule la date "
        "d'ordre est saisie, ce qui peut changer l'année fin décembre",
    },
    {
        "item": "exchange_rate_source",
        "source": "bofip-plus-values-pmp-2026-12-01.md § 170 et § 20",
        "note": "le texte demande le change du jour de l'opération sans nommer de "
        "source ; ici le fixing BCE",
    },
    {
        "item": "broker_may_compute",
        "source": "impots-notice-2074-2026.md page 4",
        "note": "dispense possible si le courtier a calculé toutes les plus-values ; "
        "rien dans FinTerminal ne le dit",
    },
)


def D(value: Any) -> Decimal:
    """Un nombre servi en JSON vers `Decimal`, par son écriture décimale."""
    return value if isinstance(value, Decimal) else Decimal(str(value))


def cessions_2074(
    operations: Iterable[Mapping[str, Any]],
    rate_to_eur: Callable[[Mapping[str, Any]], Decimal | None],
    splits: Mapping[str, list[tuple[date, float]]] | None = None,
) -> list[dict[str, Any]]:
    """Les lignes 512 à 524 du cadre 510 de la 2074, une par vente.

    `operations` : achats et ventes (`transaction_type` BUY / SELL), avec
    `date`, `isin`, `quantity`, `unit_price`, `fees` en devise de l'opération.
    `rate_to_eur(op)` : le change de CETTE opération (1 pour l'euro), `None`
    quand il manque. `splits` : plan par ticker.

    La série est l'ISIN (« titres de même nature »). Montants non arrondis ;
    l'arrondi est celui de l'affichage. Une ligne incalculable porte `None` et
    `unavailable_reason`.
    """
    ops = [o for o in operations if o["transaction_type"] in ("BUY", "SELL")]
    # Une opération sans ISIN peut appartenir à n'importe quelle série de son
    # ticker : ces séries ne sont plus sûres.
    orphans = {o.get("ticker") for o in ops if not o.get("isin")}
    unsure = {o["isin"] for o in ops if o.get("isin") and o.get("ticker") in orphans}

    series: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "qty": Decimal(0),
            "cost": Decimal(0),
            "fees": Decimal(0),
            "no_rate_on": None,
            "broken": False,
            "bought_on": None,
        }
    )
    out = []
    # La date n'a pas d'heure : le même jour, l'achat passe avant la vente.
    for op in sorted(ops, key=lambda o: (o["date"], o["transaction_type"] != "BUY")):
        s = series[op.get("isin") or f"ticker:{op.get('ticker')}"]
        q, price, fees = D(op["quantity"]), D(op["unit_price"]), D(op["fees"])
        rate = rate_to_eur(op)
        # Le stock est tenu dans la base d'aujourd'hui : un split change le
        # nombre de titres, jamais le coût.
        plan = (splits or {}).get(op.get("ticker"))
        factor = D(split_factor(plan, _as_date(op["date"]))) if plan else Decimal(1)
        if op["transaction_type"] == "BUY":
            s["qty"] += q * factor
            s["bought_on"] = op["date"]
            if rate is None:
                s["no_rate_on"] = s["no_rate_on"] or op["date"]
            else:
                s["cost"] += q * price * rate
                s["fees"] += fees * rate
            continue

        sold = q * factor
        reason = None
        if not op.get("isin"):
            reason = "no_isin"
        elif op["isin"] in unsure:
            reason = "operation_without_isin"
        elif s["broken"]:
            reason = "earlier_sale_exceeds_stock"
        elif sold > s["qty"] + EPS:
            reason = "sale_exceeds_stock"
            s["broken"] = True

        row: dict[str, Any] = {
            "ticker": op.get("ticker"),
            "isin": op.get("isin"),
            "currency": op.get("currency"),
            "l512_date": op["date"],
            "l515_quantity": q,
            "rate_to_eur": rate,
            "same_day_buy": s["bought_on"] == op["date"],
        }
        l514 = None if rate is None else price * rate
        l516 = None if l514 is None else l514 * q
        l517 = None if rate is None else fees * rate
        l518 = None if l516 is None else l516 - l517
        row.update(
            l514_unit_sale_price=l514,
            l516_gross_sale=l516,
            l517_sale_fees=l517,
            l518_net_sale=l518,
        )
        pmp = l521 = l522 = None
        if not s["broken"] and s["qty"] > 0:
            taken = s["qty"] if abs(s["qty"] - sold) <= EPS else sold
            if s["no_rate_on"] is None:
                average = s["cost"] / s["qty"]
                pmp = average * factor
                l521 = average * taken
                l522 = s["fees"] / s["qty"] * taken
                # § 50 : le PMP des titres restants est inchangé par la vente.
                s["cost"] -= l521
                s["fees"] -= l522
            elif reason is None:
                reason = f"no_ecb_fixing_on_acquisition:{s['no_rate_on']}"
            s["qty"] -= taken
            if s["qty"] <= EPS:
                s.update(qty=Decimal(0), cost=Decimal(0), fees=Decimal(0), no_rate_on=None)
        if reason is not None:
            pmp = l521 = l522 = None
        elif rate is None:
            reason = "no_ecb_fixing_on_sale"
        l523 = None if l521 is None else l521 + l522
        row.update(
            l520_pmp=pmp,
            l521_acquisition_price=l521,
            l522_acquisition_fees=l522,
            l523_cost=l523,
            l524_result=(
                None if reason or l518 is None or l523 is None else l518 - l523
            ),
            unavailable_reason=reason,
        )
        out.append(row)
    return out


def _number(value: Decimal | None, step: Decimal = CENT) -> float | None:
    return None if value is None else float(value.quantize(step))


def capital_gains(
    txs: list[dict[str, Any]],
    *,
    fx: Mapping[str, Mapping[str, float] | None],
    splits: Mapping[str, list[tuple[date, float]]],
    as_of: date,
    split_failures: Iterable[str] = (),
) -> dict[str, Any]:
    """Une ligne par vente saisie. `fx[devise]` : unités pour 1 EUR, par jour."""

    def rate(op: Mapping[str, Any]) -> Decimal | None:
        if op["currency"] == "EUR":
            return Decimal(1)
        per_eur = (fx.get(op["currency"]) or {}).get(op["date"])
        return None if not per_eur else Decimal(1) / D(per_eur)

    ops = [
        {
            **t,
            "transaction_type": str(t["transaction_type"]).upper(),
            "date": _as_date(t["date"]).isoformat(),
        }
        for t in txs
    ]
    failed = set(split_failures)
    failed_isins = {o.get("isin") for o in ops if o.get("ticker") in failed} - {None}

    lines = []
    for row in cessions_2074(ops, rate, splits):
        reason = row["unavailable_reason"]
        currency = row["currency"]
        # Une BCE muette n'est pas un jour sans fixing.
        if reason and reason.startswith("no_ecb_fixing") and None in fx.values():
            reason = "ecb_unavailable"
        to_verify = []
        if row["l518_net_sale"] is not None and row["l518_net_sale"] < 0:
            to_verify.append("negative_net_sale")
        if row["same_day_buy"]:
            to_verify.append("same_day_buy_before_sale")
        if row["ticker"] in failed or row["isin"] in failed_isins:
            to_verify.append("splits_unavailable")
        lines.append(
            {
                "ticker": row["ticker"],
                "isin": row["isin"],
                "year": int(row["l512_date"][:4]),
                "currency": currency,
                "rate_to_eur": _number(row["rate_to_eur"], FINE),
                "l512_date": row["l512_date"],
                "l514_unit_sale_price_eur": _number(row["l514_unit_sale_price"], UNIT),
                "l515_quantity": _number(row["l515_quantity"], FINE),
                "l516_gross_sale_eur": _number(row["l516_gross_sale"]),
                "l517_sale_fees_eur": _number(row["l517_sale_fees"]),
                "l518_net_sale_eur": _number(row["l518_net_sale"]),
                "l520_pmp_eur": _number(row["l520_pmp"], UNIT),
                "l521_acquisition_price_eur": _number(row["l521_acquisition_price"]),
                "l522_acquisition_fees_eur": _number(row["l522_acquisition_fees"]),
                "l523_cost_eur": _number(row["l523_cost"]),
                "l524_result_eur": _number(row["l524_result"]),
                "unavailable_reason": reason,
                "to_verify": to_verify,
            }
        )

    return {
        "as_of": as_of.isoformat(),
        "form": "2074",
        "frame": "510",
        "method": "weighted_average_price_by_isin",
        "sources_dir": "docs/sources",
        "fx_set": FX_SET,
        "to_verify": [dict(item) for item in TO_VERIFY],
        "realized_pnl_note": REALIZED_PNL_NOTE,
        "lines": lines,
    }
