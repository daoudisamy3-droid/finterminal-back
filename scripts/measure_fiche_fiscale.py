"""Lot 27-0 — Phase 0 : la fiche fiscale du compte et ses échéances.

Le lot 27 doit servir, pour le compte XTB de Daoudi, ce que la loi lui demande
(3916, IFU, 2778-DIV, PFU à 31,4 %), **chaque chiffre avec sa source publiée**,
et servir « à vérifier » ce qu'aucune source ne tranche. Cette sonde fixe ce
qui est établi avant qu'une ligne n'entre dans `app/` :

1. **Les sources.** Chaque chiffre de la fiche renvoie à un document déposé dans
   `docs/sources/` (paragraphe ou page). Les deux PDF déposés sont relus et leur
   empreinte recalculée : un fichier changé = sortie 2, rien d'écrit.

2. **Le prélèvement français a-t-il été opéré par XTB ?** Tout le reste en
   dépend : un payeur « établi en France » opère lui-même le 12,8 % et les
   prélèvements sociaux, et délivre l'IFU ; sinon c'est à Daoudi de déclarer.
   Critère, fixé avant de compter mais APRÈS la lecture des ratios de 22-0
   (`docs/phase0/contrat-transactions.md` §4, déjà publiés) : un payeur établi
   en France retient au moins les prélèvements sociaux (18,6 %), que la dispense
   ne couvre pas (brochure IR 2026, folio 121). Donc un versement reçu à plus de
   **1 − 0,186 = 0,814** de son brut attendu n'a PAS supporté de prélèvement
   français. Un ratio sous 0,814 ne prouve rien : la retenue étrangère suffit à
   l'expliquer.

3. **L'échéancier.** Pour chaque dividende saisi, la 2778-DIV (si elle est due)
   tombe le 15 du mois qui suit le paiement (BOFiP BOI-RPPM-RCM-30-20-50 § 10).
   Un dividende détaché mais non saisi n'a pas de date de paiement : son
   échéance est `null`, nommée.

Gel : `docs/phase0/contrat-transactions-served.json` (lot 22-0, les 46 lignes et
les montants par action). Aucun réseau.

Usage :

    python -m scripts.measure_fiche_fiscale

Codes de sortie : 0 mesuré ; 2 gel ou source déposée incohérents (rien d'écrit).
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from scripts.measure_contrat_transactions import EXPECTED_ROWS, SERVED, dividends

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "docs" / "sources"
RESULTS = ROOT / "docs" / "phase0" / "fiche-fiscale.json"

# Empreintes relevées au dépôt, le 2026-11-30.
DEPOSITED = {
    "impots-brochure-ir-2026-rcm.pdf": "444cdbc8315944cd02c9e56853dcf2d0276ce90905d2d0e843983855cb3a394b",
    "impots-brochure-ir-2026-nouveautes.pdf": "cd6fd98ea4ff2eb0a0089f61bbdae1d12611e8d623eacb514e7b9105b4d96f84",
}

INCOME_TAX_RATE = 0.128  # brochure IR 2026, folio 121 et tableau 1 folio 122
SOCIAL_RATE = 0.186  # Service-Public F2329 ; CSG 10,6 % depuis le 1.1.2026
NO_FRENCH_LEVY_ABOVE = round(1 - SOCIAL_RATE, 3)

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


def check_deposited(sources: Path = SOURCES) -> list[str]:
    """Noms des documents déposés absents ou dont l'empreinte a changé."""
    bad = []
    for name, expected in DEPOSITED.items():
        path = sources / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            bad.append(name)
    return bad


def next_month_15(paid: date) -> date:
    if paid.month == 12:
        return date(paid.year + 1, 1, 15)
    return date(paid.year, paid.month + 1, 15)


def french_levy(lines: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Le critère 2 : quels versements prouvent l'absence de prélèvement français."""
    judged = []
    for x in lines:
        ratio = x["received_over_gross"]
        if ratio is None:
            continue
        judged.append(
            {
                "isin": x["isin"],
                "ex_date": x["ex_date"],
                "received_over_gross": ratio,
                "proves_no_french_levy": ratio > NO_FRENCH_LEVY_ABOVE,
            }
        )
    proving = [j for j in judged if j["proves_no_french_levy"]]
    return {
        "threshold": NO_FRENCH_LEVY_ABOVE,
        "judged": judged,
        "proving": len(proving),
        "verdict": "no_french_levy_observed" if proving else "undecided",
    }


def schedule(spec: Mapping[str, Any], lines: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Une échéance 2778-DIV conditionnelle par détachement détenu."""
    by_id = {r["id"]: r for r in spec["transactions"]}
    out = []
    for x in lines:
        row = by_id.get(x["received_id"])
        gross = x["gross_expected"]
        entry: dict[str, Any] = {
            "isin": x["isin"],
            "ex_date": x["ex_date"],
            "gross_expected_native": gross,
            "currency": None,
            "paid_on": None,
            "due_on": None,
            "due_unavailable_reason": "dividend_not_entered",
            # Ordre de grandeur en devise native : la base en euros (taux de
            # conversion) n'est pas tranchée par une source déposée.
            "income_tax_at_12_8_native": round(gross * INCOME_TAX_RATE, 4),
            "social_at_18_6_native": round(gross * SOCIAL_RATE, 4),
        }
        if row is not None:
            paid = date.fromisoformat(row["date"])
            entry.update(
                currency=row["currency"],
                paid_on=paid.isoformat(),
                due_on=next_month_15(paid).isoformat(),
                due_unavailable_reason=None,
            )
        out.append(entry)
    return out


def measure(spec: Mapping[str, Any]) -> dict[str, Any]:
    lines = dividends(spec)["lines"]
    return {
        "read_at": spec["read_at"],
        "sheet": list(SHEET),
        "established": sum(1 for s in SHEET if s["status"] == "established"),
        "to_verify": sum(1 for s in SHEET if s["status"] == "to_verify"),
        "french_levy": french_levy(lines),
        "schedule_2778_div": schedule(spec, lines),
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
    result = measure(spec)
    RESULTS.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    levy = result["french_levy"]
    sys.stdout.write(
        f"etabli {result['established']}, a verifier {result['to_verify']}\n"
        f"prelevement francais : {levy['verdict']} ({levy['proving']} versements au-dessus de {levy['threshold']})\n"
    )
    for j in levy["judged"]:
        sys.stdout.write(f"  {j['isin']} {j['ex_date']} ratio {j['received_over_gross']}\n")
    for e in result["schedule_2778_div"]:
        sys.stdout.write(f"  echeance {e['isin']} paye {e['paid_on']} -> {e['due_on']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
