"""Phase 0 du lot 11d — la liste figée des risques : quand la figer, comment comparer.

Protocole : `docs/phase0/comite-risques.md` (commité avant cette sonde).
Aucun réseau, aucune base, aucun aléa : deux énumérations exhaustives.

    python -m scripts.measure_comite_risques [--json <f>]
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
import unicodedata
from pathlib import Path
from typing import Callable

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "comite-risques.json"

# --- Question 1 : l'instant de gel --------------------------------------------

#: D le tirage, H l'argument haussier, B l'argument baissier, R une inscription.
EVENTS: tuple[str, ...] = ("D", "H", "B", "R")


def _admissible(order: tuple[str, ...]) -> bool:
    # `record_claim --draw-id` exige un tirage existant : D précède H et B.
    return order.index("D") < order.index("H") and order.index("D") < order.index("B")


def _cutoff(order: tuple[str, ...], rule: str) -> int:
    pos = order.index
    if rule == "gel_au_tirage":
        return pos("D")
    if rule == "gel_au_premier_argument":
        return min(pos("H"), pos("B"))
    if rule == "gel_a_l_argument_baissier":
        return pos("B")
    raise ValueError(rule)


FREEZE_RULES: tuple[str, ...] = (
    "gel_au_tirage",
    "gel_au_premier_argument",
    "gel_a_l_argument_baissier",
)


def freeze_table() -> dict:
    orders = [o for o in itertools.permutations(EVENTS) if _admissible(o)]
    rows = {}
    for rule in FREEZE_RULES:
        listed = informed = 0
        for o in orders:
            in_list = o.index("R") < _cutoff(o, rule)
            listed += in_list
            # Informée : faite APRÈS le tirage, donc en connaissant le baissier.
            informed += in_list and o.index("R") > o.index("D")
        rows[rule] = {"orders": len(orders), "listed": listed, "informed_listed": informed}
    clean = [r for r in FREEZE_RULES if rows[r]["informed_listed"] == 0]
    chosen = max(clean, key=lambda r: rows[r]["listed"]) if clean else None
    return {"rules": rows, "chosen": chosen}


# --- Question 2 : le comparateur ----------------------------------------------

BASE_LABELS: tuple[str, ...] = (
    "risque de change",
    "dépendance à un client",
    "réglementation des émissions",
    "concentration géographique",
    "endettement à taux variable",
    "rupture d'approvisionnement",
    "dilution par émission d'actions",
    "expiration d'un brevet",
)

MINIMAL_PAIRS: tuple[tuple[str, str], ...] = (
    ("marché", "marche"),
    ("côte", "cote"),
    ("pêche", "péché"),
    ("retraité", "retraite"),
    ("traité", "traite"),
    ("dû", "du"),
)


def variants(label: str) -> dict[str, str]:
    """Les six variantes typographiques du protocole §2."""
    first = label[0]
    swapped = (first.lower() if first.isupper() else first.upper()) + label[1:]
    return {
        "casse_initiale": swapped,
        "capitales": label.upper(),
        "espace_de_bord": f" {label} ",
        "espace_double": label.replace(" ", "  ", 1),
        "nfd": unicodedata.normalize("NFD", label),
        "insecable": label.replace(" ", " ", 1),
    }


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    )


COMPARATORS: dict[str, Callable[[str], str]] = {
    "exact": lambda s: s,
    "strip": lambda s: s.strip(),
    "casefold": lambda s: s.strip().casefold(),
    "nfkc_casefold_espaces": lambda s: _collapse(unicodedata.normalize("NFKC", s).casefold()),
    "sans_accents": lambda s: _strip_accents(
        _collapse(unicodedata.normalize("NFKC", s).casefold())
    ),
}


def comparator_table() -> dict:
    rows = {}
    for name, key in COMPARATORS.items():
        caught = total = 0
        missed: dict[str, int] = {}
        for label in BASE_LABELS:
            for kind, v in variants(label).items():
                total += 1
                if key(v) == key(label):
                    caught += 1
                else:
                    missed[kind] = missed.get(kind, 0) + 1
        merged = [list(p) for p in MINIMAL_PAIRS if key(p[0]) == key(p[1])]
        rows[name] = {
            "variants": total,
            "caught": caught,
            "missed_by_kind": missed,
            "minimal_pairs_merged": len(merged),
            "merged": merged,
        }
    clean = [n for n in COMPARATORS if rows[n]["minimal_pairs_merged"] == 0]
    # Les comparateurs sont rangés du plus faible au plus fort.
    chosen = clean[-1] if clean else None
    return {"comparators": rows, "chosen": chosen}


def measure() -> dict:
    return {"freeze": freeze_table(), "compare": comparator_table()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, default=OUT)
    args = parser.parse_args(argv)
    result = measure()
    args.json.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # Sortie ASCII seulement : la console du poste est en cp1252.
    for rule, row in result["freeze"]["rules"].items():
        sys.stdout.write(f"{rule}: {row}\n")
    sys.stdout.write(f"gel retenu: {result['freeze']['chosen']}\n")
    for name, row in result["compare"]["comparators"].items():
        sys.stdout.write(
            f"{name}: {row['caught']}/{row['variants']} variantes, "
            f"{row['minimal_pairs_merged']} paires fusionnees\n"
        )
    sys.stdout.write(f"comparateur retenu: {result['compare']['chosen']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
