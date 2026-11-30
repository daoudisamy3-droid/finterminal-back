"""Lot 25-1 — chaque chiffre d'un rapport se retrouve-t-il dans son dossier ?

Le dossier est celui de 24-1 (`scripts.report_dossier`) : les corps tels que
reçus. L'extraction, l'aplatissement et le rapprochement à une demi-unité sont
ceux de la sonde 25-0, importés et non recopiés : toute variante ajoutée
là-bas passe par son témoin avant d'arriver ici.

Quatre issues par chiffre (`docs/phase0/verif-chiffres.md` §6) :

- `rappele`     : au dossier, au moins 4 chiffres significatifs ;
- `sans_preuve` : au dossier, moins de 4 (un chiffre faussé de ±10 % s'y
                  « retrouve » à 66 %, 46 % et 10,2 % pour 1, 2 et 3) ;
- `calcul`      : égal au résultat d'un calcul nommé et vérifié ;
- `ecart`       : rien de tout cela.

Un calcul nommé : {"nom", "operation": somme | ecart | produit | quotient,
"termes": [nombre ou {"calcul": nom d'un précédent}], "resultat"}. Chaque terme
doit être au dossier À L'IDENTIQUE et le résultat déclaré est recalculé : un
chiffre inventé ne se blanchit pas par un calcul. Limite : un petit entier
(2, 100) est presque toujours quelque part au dossier.

Usage :

    python -m scripts.verify_report_figures <rapport.md> --dossier <dossier.json>
        [--calculs <calculs.json>] [--out <dossier de sortie>]

Écrit `<rapport>.tampon.json` et `<rapport>.tampon.md` à côté du rapport.

Codes de sortie : 0 aucun écart ; 1 au moins un écart ; 2 fichier illisible
(rien d'écrit) ; 3 dossier sans aucun corps reçu (rien d'écrit).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from scripts.measure_verif_chiffres import Source, _hit, extract_numbers, recall

PROOF_DIGITS = 4
OPERATIONS = ("somme", "ecart", "produit", "quotient")


def _term(term: Any, frozen: dict[str, list[float]], done: dict[str, float]) -> tuple[float | None, str | None]:
    if isinstance(term, dict):
        if term.get("calcul") in done:
            return done[term["calcul"]], None
        return None, "calcul_reference_inconnu"
    if isinstance(term, bool) or not isinstance(term, (int, float, Decimal)):
        return None, "calcul_incomplet"
    value = float(term)
    if _hit(frozen["brut"], value, 0.0) or _hit(frozen["chaine"], value, 0.0):
        return value, None
    return None, "terme_hors_dossier"


def _compute(calc: dict[str, Any], frozen: dict[str, list[float]], done: dict[str, float]) -> tuple[float | None, str | None]:
    """La valeur recalculée d'un calcul nommé, ou la raison de son refus."""
    operation, terms, declared = calc.get("operation"), calc.get("termes"), calc.get("resultat")
    if not calc.get("nom") or not isinstance(terms, list) or not isinstance(declared, (int, float, Decimal)):
        return None, "calcul_incomplet"
    if operation not in OPERATIONS:
        return None, "operation_inconnue"
    if len(terms) < 2 or (operation in ("ecart", "quotient") and len(terms) != 2):
        return None, "nombre_de_termes"
    values = []
    for term in terms:
        value, reason = _term(term, frozen, done)
        if reason:
            return None, reason
        values.append(value)
    if operation == "somme":
        result = math.fsum(values)
    elif operation == "ecart":
        result = values[0] - values[1]
    elif operation == "produit":
        result = math.prod(values)
    else:
        if values[1] == 0:
            return None, "division_par_zero"
        result = values[0] / values[1]
    # Le résultat déclaré vaut à une demi-unité de SA dernière décimale.
    exact = Decimal(str(declared))
    tol = 0.5 * 10.0 ** -max(0, -exact.as_tuple().exponent)
    if abs(float(exact) - result) > tol + 1e-9 * max(1.0, abs(result)):
        return None, "resultat_faux"
    return result, None


def verify(text: str, dossier: dict[str, Any], calculations: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    source = Source()
    without_body = 0
    for call in dossier["calls"]:
        if call.get("received") is None:
            without_body += 1
        else:
            source.add(call["received"])
    frozen = source.freeze()

    done: dict[str, float] = {}
    refused = []
    for calc in calculations or []:
        result, reason = _compute(calc, frozen, done)
        if reason:
            refused.append({"nom": calc.get("nom"), "raison": reason})
        else:
            done[calc["nom"]] = result
    by_calc = {}
    for name, result in done.items():
        one = Source()
        one.add(result)
        by_calc[name] = one.freeze()

    numbers, excluded = extract_numbers(text)
    figures = []
    for n in numbers:
        found = recall(n, frozen)
        figure = {"token": n["token"], "line": text.count("\n", 0, n["start"]) + 1,
                  "variant": found, "calculation": None}
        named = next((name for name, values in by_calc.items() if recall(n, values)), None)
        if found and n["sig_digits"] >= PROOF_DIGITS:
            figure["status"] = "rappele"
        elif named is not None:
            figure["status"], figure["calculation"] = "calcul", named
        else:
            figure["status"] = "sans_preuve" if found else "ecart"
        figures.append(figure)

    count = {s: sum(f["status"] == s for f in figures) for s in ("sans_preuve", "calcul", "ecart")}
    result = {
        "dossier_id": dossier.get("dossier_id"),
        "counts": {
            "chiffres": len(figures),
            "rappeles": len(figures) - count["ecart"],
            "sans_preuve": count["sans_preuve"],
            "par_calcul": count["calcul"],
            "ecarts": count["ecart"],
        },
        "figures": figures,
        "calculations": calculations or [],
        "refused_calculations": refused,
        "excluded": dict(sorted(excluded.items())),
        "calls_without_body": without_body,
    }
    result["stamp"] = _stamp(result)
    return result


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count > 1 else ''}"


def _stamp(result: dict[str, Any]) -> str:
    c = result["counts"]
    lines = [
        "## Tampon du contrôleur",
        "",
        f"{_n(c['chiffres'], 'chiffre')}, {_n(c['rappeles'], 'rappelé')}, dont {c['sans_preuve']} sans preuve "
        f"(moins de {PROOF_DIGITS} chiffres significatifs), {_n(c['ecarts'], 'écart')}.",
        f"Par calcul nommé : {c['par_calcul']}. Exclus (dates, heures, références) : "
        f"{sum(result['excluded'].values())}. Appels sans réponse lisible : {result['calls_without_body']}.",
    ]
    for title, status in (("Écarts", "ecart"), ("Sans preuve", "sans_preuve")):
        listed = [f for f in result["figures"] if f["status"] == status]
        if listed:
            lines += ["", f"### {title}", ""]
            lines += [f"- ligne {f['line']} : {f['token']}" for f in listed]
    if result["refused_calculations"]:
        lines += ["", "### Calculs refusés", ""]
        lines += [f"- {r['nom']} : {r['raison']}" for r in result["refused_calculations"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("report")
    parser.add_argument("--dossier", required=True)
    parser.add_argument("--calculs")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    report = Path(args.report)
    try:
        text = report.read_text(encoding="utf-8")
        dossier = json.loads(Path(args.dossier).read_text(encoding="utf-8"))
        calculations = json.loads(Path(args.calculs).read_text(encoding="utf-8")) if args.calculs else []
        if not isinstance(dossier.get("calls"), list) or not isinstance(calculations, list) \
                or not all(isinstance(c, dict) for c in calculations):
            raise ValueError("forme")
    except (OSError, ValueError, AttributeError):
        sys.stdout.write("rapport, dossier ou calculs illisible : rien d'ecrit\n")
        return 2
    if not any(call.get("received") is not None for call in dossier["calls"]):
        sys.stdout.write("dossier sans aucun corps recu : rien d'ecrit\n")
        return 3
    result = verify(text, dossier, calculations)
    out = Path(args.out) if args.out else report.parent
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{report.stem}.tampon.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / f"{report.stem}.tampon.md").write_text(result["stamp"], encoding="utf-8")
    c = result["counts"]
    sys.stdout.write(f"{c['chiffres']} chiffres, {c['sans_preuve']} sans preuve, {c['ecarts']} ecarts\n")
    return 1 if c["ecarts"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
