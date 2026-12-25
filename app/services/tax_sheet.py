"""La fiche fiscale du compte et son échéancier (lot 27-1).

Module stdlib pur, sans réseau. Décision et sources :
`docs/phase0/fiche-fiscale.md` ; documents cités dans `docs/sources/`.

La fiche CITE, elle ne choisit rien : ni l'option au barème, ni la dispense.
Chaque ligne porte sa source, un point qu'aucune source ne tranche vaut `null`
et `to_verify`. **Aucun montant d'impôt n'est calculé** : sans le revenu fiscal
de référence du foyer et sans conversion en euros tranchée, ce serait un chiffre
fabriqué.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.services import currency_compare
from app.services.dividend_reconciliation import (
    DETACHMENT_MATCHED,
    reconcile_by_isin,
    unrecorded_payments,
)
from app.services.portfolio_engine import _as_date

SOURCES_READ_ON = "2026-11-30"

INCOME_TAX_RATE = 0.128  # brochure IR 2026, folio 121 et tableau 1 folio 122
SOCIAL_RATE = 0.186  # Service-Public F2329 ; CSG 10,6 % depuis le 1.1.2026
SOCIAL_RATE_FROM = date(2026, 1, 1)
# Un payeur établi en France retient au moins les prélèvements sociaux, que la
# dispense ne couvre pas : reçu au-dessus de 1 - 18,6 % du brut = rien retenu en
# France (`docs/phase0/fiche-fiscale.md` §2). Sous le seuil, rien n'est prouvé.
NO_FRENCH_LEVY_ABOVE = round(1 - SOCIAL_RATE, 3)

# Les deux faits dont dépend l'obligation d'une 2778-DIV, tous deux « à vérifier ».
SCHEDULE_CONDITIONS = ["payer_established_in_france", "household_rfr_vs_threshold"]

# La fiche : ce que la loi demande, et ce qui le tranche. `status` vaut
# `established` (une source publiée le dit) ou `to_verify` (aucune ne le dit,
# ou le fait dépend d'une donnée que FinTerminal n'a pas).
SHEET: tuple[dict[str, Any], ...] = (
    {
        "item": "pfu_rate",
        "value": 0.314,
        "parts": {"income_tax": INCOME_TAX_RATE, "social": SOCIAL_RATE},
        "status": "established",
        "source": "service-public-prelevements-sociaux-2026-11-30.md ; impots-brochure-ir-2026-rcm.md page 4",
        "note": "12,8 % d'impôt + 18,6 % de prélèvements sociaux, dividendes encaissés depuis le 1.1.2026",
    },
    {
        "item": "social_rate_from",
        "value": "2026-01-01",
        "status": "established",
        "source": "impots-brochure-ir-2026-nouveautes.md page 1",
        "note": "CSG 9,2 % -> 10,6 % pour les produits de placement",
    },
    {
        "item": "option_bareme",
        "value": "case 2OP de la 2042",
        "status": "established",
        "source": "impots-brochure-ir-2026-rcm.md page 4",
        "note": "option globale ; la fiche ne la conseille pas",
    },
    {
        "item": "dispense_threshold",
        "value": {"single": 50000, "joint": 75000},
        "status": "established",
        "source": "impots-brochure-ir-2026-rcm.md page 1 ; bofip-2778-div-2026-11-30.md § 260",
        "note": "revenu fiscal de référence de l'avant-dernière année",
    },
    {
        "item": "dispense_deadline",
        "value": "30 novembre de l'année précédant le paiement",
        "status": "established",
        "source": "impots-brochure-ir-2026-rcm.md page 1",
        "note": "attestation remise au payeur ; ne couvre pas les prélèvements sociaux",
    },
    {
        "item": "form_2778_div_deadline",
        "value": "15 du mois qui suit le paiement",
        "status": "established",
        "source": "bofip-2778-div-2026-11-30.md § 10 et § 290",
        "note": "due par le contribuable si le payeur est hors de France et non mandaté",
    },
    {
        "item": "form_3916_fine",
        "value": {"per_account": 1500, "non_cooperative_state": 10000},
        "status": "established",
        "source": "bofip-comptes-etranger-3916-2026-11-30.md § 2 (BOI-CF-INF-20-10-50 § 10)",
        "note": "par compte et par année",
    },
    {
        "item": "form_3916_with",
        "value": "jointe à la 2042",
        "status": "established",
        "source": "bofip-comptes-etranger-3916-2026-11-30.md § 200",
        "note": "une déclaration par compte, même non utilisé depuis 2019",
    },
    {
        "item": "payer_established_in_france",
        "value": None,
        "status": "to_verify",
        "source": "bofip-2778-div-2026-11-30.md § 60",
        "note": "établi en France si succursale française ET compte-titres géré par elle ; "
        "se lit sur le contrat d'ouverture ou un relevé XTB (entité, adresse)",
    },
    {
        "item": "account_abroad_3916",
        "value": None,
        "status": "to_verify",
        "source": "bofip-comptes-etranger-3916-2026-11-30.md § 120",
        "note": "aucun paragraphe ne traite la succursale ; même pièce que ci-dessus",
    },
    {
        "item": "ifu_2561_ter",
        "value": None,
        "status": "to_verify",
        "source": "impots-brochure-ir-2026-rcm.md page 1",
        "note": "délivré par un payeur établi en France ; sinon la 2047 et la 2778-DIV",
    },
    {
        "item": "household_rfr_vs_threshold",
        "value": None,
        "status": "to_verify",
        "source": "bofip-2778-div-2026-11-30.md § 260",
        "note": "le revenu fiscal de référence n'est pas dans FinTerminal",
    },
    {
        "item": "social_levies_below_threshold_foreign_payer",
        "value": None,
        "status": "to_verify",
        "source": "bofip-2778-div-2026-11-30.md (silence)",
        "note": "comment se paient les 18,6 % sous le seuil quand le payeur est étranger",
    },
    {
        "item": "form_2042_2027_deadline",
        "value": None,
        "status": "to_verify",
        "source": None,
        "note": "calendrier de la campagne 2027 non publié au 2026-11-30",
    },
)


def next_month_15(paid: date) -> date:
    if paid.month == 12:
        return date(paid.year + 1, 1, 15)
    return date(paid.year, paid.month + 1, 15)


def _is_dividend(tx: dict[str, Any]) -> bool:
    return str(tx.get("transaction_type", "")).upper() == "DIVIDEND"


def _judge(
    group: dict[str, Any], row: dict[str, Any], paid: dict[str, Any]
) -> dict[str, Any]:
    """Un versement rapproché : prouve-t-il qu'aucun prélèvement français n'a eu lieu ?"""
    gross, received = row["gross_due_native"], row["recorded_native"]
    paid_on = date.fromisoformat(row["matched_date"])
    line: dict[str, Any] = {
        "ticker": group["ticker"],
        "isin": group["isin"],
        "ex_date": row["ex_date"],
        "paid_on": row["matched_date"],
        "gross_expected_native": round(gross, 4),
        "received_native": received,
        "received_over_gross": None,
        "proves_no_french_levy": None,
        "reason": None,
    }
    # Un montant reçu dans une autre devise que celle de la ligne ne se divise
    # pas par un brut : le rapport mesurerait le change.
    if paid.get("currency") != group["currency"] or gross <= 0:
        line["reason"] = "currency_mismatch"
        return line
    # D273 — LE TROISIÈME CÔTÉ DU TRIANGLE : COTATION contre ORDRE.
    #
    # Le test ci-dessus compare le PAYÉ à l'ORDRE, et il est juste. Mais
    # `gross` ne vient d'aucun des deux : il vaut un montant par action servi
    # dans la devise de COTATION, multiplié par une quantité. Quand les ordres
    # et le paiement s'accordent mais que la cotation est en pence, le test
    # ci-dessus PASSE et le rapport sort faux d'un facteur exactement 100 —
    # donc parfaitement plausible, et `proves_no_french_levy` bascule sur lui.
    statut = group.get("currency_status", currency_compare.UNKNOWN)
    if not currency_compare.comparable(statut):
        line["reason"] = statut
        return line
    line["received_over_gross"] = round(received / gross, 4)
    if paid_on < SOCIAL_RATE_FROM:
        line["reason"] = "paid_before_social_rate_from"
    # Plus d'un centime au-dessus du brut : quantité manquante au carnet ou
    # dividende absent de la source, le brut n'est pas le bon.
    elif received > gross + 0.01:
        line["reason"] = "received_above_gross"
    else:
        line["proves_no_french_levy"] = (
            line["received_over_gross"] > NO_FRENCH_LEVY_ABOVE
        )
    return line


def tax_sheet(
    txs: list[dict[str, Any]],
    dividend_plan: dict[str, list[tuple[date, float]] | None],
    *,
    as_of: date,
    splits: dict[str, list[tuple[date, float]]] | None = None,
    quote_currencies: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """La fiche, le constat mesuré sur les versements, et l'échéancier 2778-DIV."""
    judged: list[dict[str, Any]] = []
    detached: dict[Any, str] = {}
    for group in reconcile_by_isin(
        txs,
        dividend_plan,
        as_of=as_of,
        splits=splits,
        quote_currencies=quote_currencies,
    ):
        if group["result"] is None:
            continue
        by_id = {t.get("id"): t for t in group["transactions"] if _is_dividend(t)}
        for row in group["result"]["detachments"]:
            if row["status"] != DETACHMENT_MATCHED:
                continue
            tx_id = row["matched_transaction_id"]
            detached[tx_id] = row["ex_date"]
            judged.append(_judge(group, row, by_id[tx_id]))
    judged.sort(key=lambda r: (r["ex_date"], r["ticker"]))
    proving = sum(1 for j in judged if j["proves_no_french_levy"])

    # L'échéance part de la date de PAIEMENT saisie, sans passer par la source :
    # une source muette ne doit pas faire disparaître une date due.
    lines: list[dict[str, Any]] = []
    for tx in txs:
        if not _is_dividend(tx):
            continue
        paid_on = _as_date(tx["date"])
        amount = tx.get("dividend_amount")
        lines.append(
            {
                "ticker": tx["ticker"],
                "isin": tx.get("isin"),
                "ex_date": detached.get(tx.get("id")),
                "paid_on": paid_on.isoformat(),
                "due_on": next_month_15(paid_on).isoformat(),
                "due_unavailable_reason": None,
                "currency": tx.get("currency"),
                "received_native": amount if amount is not None else tx.get("net_cash_flow"),
                "gross_expected_native": None,
            }
        )

    unrecorded = unrecorded_payments(txs, dividend_plan, as_of=as_of, splits=splits)
    for key, reason in (
        ("missing", "dividend_not_entered"),
        ("awaiting", "payment_not_late_yet"),
    ):
        for row in unrecorded[key]:
            lines.append(
                {
                    "ticker": row["ticker"],
                    "isin": row["isin"],
                    "ex_date": row["ex_date"],
                    "paid_on": None,
                    "due_on": None,
                    "due_unavailable_reason": reason,
                    "currency": row["currency"],
                    "received_native": None,
                    "gross_expected_native": round(row["gross_expected"], 4),
                }
            )
    lines.sort(key=lambda r: (r["paid_on"] or r["ex_date"], r["ticker"]))

    return {
        "as_of": as_of.isoformat(),
        "sources_read_on": SOURCES_READ_ON,
        "sources_dir": "docs/sources",
        "items": [dict(item) for item in SHEET],
        "counts": {
            status: sum(1 for item in SHEET if item["status"] == status)
            for status in ("established", "to_verify")
        },
        "french_levy": {
            "threshold": NO_FRENCH_LEVY_ABOVE,
            "social_rate_from": SOCIAL_RATE_FROM.isoformat(),
            "judged": judged,
            "proving": proving,
            "verdict": "no_french_levy_observed" if proving else "undecided",
        },
        "schedule_2778_div": {
            "conditional_on": list(SCHEDULE_CONDITIONS),
            "weekend_shift_handled": False,
            "lines": lines,
        },
        "unavailable": unrecorded["unavailable"],
    }
