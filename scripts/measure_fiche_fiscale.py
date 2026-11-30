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

# La fiche vit dans l application depuis 27-1 : une seule transcription.
from app.services.tax_sheet import (
    INCOME_TAX_RATE,
    NO_FRENCH_LEVY_ABOVE,
    SHEET,
    SOCIAL_RATE,
    next_month_15,
)
from scripts.measure_contrat_transactions import EXPECTED_ROWS, SERVED, dividends

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "docs" / "sources"
RESULTS = ROOT / "docs" / "phase0" / "fiche-fiscale.json"

# Empreintes relevées au dépôt, le 2026-11-30.
DEPOSITED = {
    "impots-brochure-ir-2026-rcm.pdf": "444cdbc8315944cd02c9e56853dcf2d0276ce90905d2d0e843983855cb3a394b",
    "impots-brochure-ir-2026-nouveautes.pdf": "cd6fd98ea4ff2eb0a0089f61bbdae1d12611e8d623eacb514e7b9105b4d96f84",
}


def check_deposited(sources: Path = SOURCES) -> list[str]:
    """Noms des documents déposés absents ou dont l'empreinte a changé."""
    bad = []
    for name, expected in DEPOSITED.items():
        path = sources / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            bad.append(name)
    return bad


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
