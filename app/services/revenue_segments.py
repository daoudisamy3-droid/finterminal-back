"""Chiffre d'affaires par segment et par zone, tel que publié — le rangement (R35-1a).

Pur : aucune E/S. Le job `revenue_segments` lit à la SEC le dernier dépôt
annuel (10-K, 20-F ou 40-F) de chaque titre suivi et passe ici ses faits de
chiffre d'affaires, tels qu'edgartools les rend (`xbrl.facts.get_facts()`) ;
ce module garde ceux qui portent un découpage segment ou zone, et les range par
exercice.

Les règles viennent de `docs/phase0/segments-revenus.md`, mesurées avant
d'écrire ce module :

- **un titre est découpé** s'il porte, sur l'exercice que le dépôt clôt, deux
  membres distincts d'un même axe segment ou zone — que le fait ait une seule
  dimension ou qu'il soit croisé (§6.1, option B de `#519`). Jugé sur un panel
  neuf : 13 titres sur 15 (seuil 11, K1) ;
- **un fait est servi** s'il porte au moins un axe segment ou zone, seul ou
  croisé, sur n'importe quel exercice annuel du dépôt ;
- **edgartools rend un fait une fois par tableau où il paraît** : dédoublonné
  sur (concept, période, dimensions, valeur) avant tout compte (§5.1 — compté
  en double, RS passait pour découpé) ;
- **par exercice** : JNJ pèse 221 993 octets sur trois exercices (K3) ;
- **tous les faits sont gardés, quel que soit leur nombre de dimensions** : la
  borne « quatre dimensions » du §6.5 ne tient pas, relevé en écrivant ce
  module (§6.6) — NVO porte 168 faits à TROIS dimensions par exercice
  (64 315 octets). Ce que la route liste par défaut se décide en R35-1b ; le
  jeu, lui, ne jette rien, et compte les faits par nombre de dimensions ;
- **chaque dimension garde son axe et son membre techniques** ; la classe
  (segment, zone, produit, propre) vient du tableau ci-dessous, jamais du
  libellé d'edgartools, qui nomme l'axe géographique de PLD « Europe [Member] »
  (K5). Le libellé du membre est servi tel que le dépôt le donne — et il peut
  être faux : XOM et JNJ libellent `country:US` « Pension Benefits - U.S. » et
  « U.S. Plans ». D'où le membre technique, toujours à côté ;
- **jamais de somme ni de part** : NVO publie des zones imbriquées
  (International = EUCAN + Emerging Markets + APAC + Chine, C2 : +44 %), et
  10 titres sur 15 portent des lignes de rapprochement (K6), servies telles
  quelles avec leur axe.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

#: Les concepts lus comme un chiffre d'affaires (protocole §2).
REVENUE_CONCEPTS: frozenset[str] = frozenset({
    "us-gaap:Revenues",
    "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
    "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax",
    "us-gaap:SalesRevenueNet",
    "us-gaap:RevenuesNetOfInterestExpense",
    "ifrs-full:Revenue",
    "ifrs-full:RevenueFromContractsWithCustomers",
})

#: Le seul dictionnaire du rangement, recopié du protocole §3. Tout autre axe
#: est `propre` (axe de l'émetteur, `srt:ConsolidationItemsAxis`…).
AXIS_CLASS: dict[str, str] = {
    "us-gaap:StatementBusinessSegmentsAxis": "segment",
    "ifrs-full:SegmentsAxis": "segment",
    "srt:StatementGeographicalAxis": "zone",
    "ifrs-full:GeographicalAreasAxis": "zone",
    "srt:ProductOrServiceAxis": "produit",
    "ifrs-full:ProductsAndServicesAxis": "produit",
}
OWN_CLASS = "propre"
STANDARD_CLASSES: frozenset[str] = frozenset({"segment", "zone"})

#: Un exercice dure de 330 à 400 jours (protocole §3, même borne que R34).
FISCAL_YEAR_DAYS = (330, 400)

# Une partie du libellé complet commence par « Nom d'axe: » ; une virgule dans
# un nom de membre n'est pas suivie d'un « Mot: » (règle de K4, R35-0b).
_PART_SPLIT = re.compile(r", (?=[^,:]+: )")
# Un nom technique rendu à la place d'un libellé (`xom:FooMember`, `Foo [Member]`).
_TECHNICAL = re.compile(r"[A-Za-z0-9-]+:[A-Za-z]|Member\b")


def axis_class(axis: str) -> str:
    return AXIS_CLASS.get(axis, OWN_CLASS)


def _days(f: dict[str, Any]) -> int | None:
    try:
        return (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days
    except (KeyError, TypeError, ValueError):
        return None


def _annual(f: dict[str, Any]) -> bool:
    d = _days(f)
    return d is not None and FISCAL_YEAR_DAYS[0] <= d <= FISCAL_YEAR_DAYS[1]


def distinct(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un fait par (concept, période, dimensions, valeur) ; deux membres
    distincts de même valeur restent deux."""
    seen: set = set()
    out: list[dict[str, Any]] = []
    for f in facts:
        key = (f.get("concept"), f.get("start"), f.get("end"), f.get("value"),
               tuple(sorted((f.get("dims") or {}).items())))
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def _standard_axes(f: dict[str, Any]) -> list[str]:
    return [a for a in f["dims"] if axis_class(a) in STANDARD_CLASSES]


def annual_facts(raw_facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Faits de chiffre d'affaires annuels, valeur présente, dédoublonnés."""
    return distinct([
        f for f in raw_facts
        if f.get("concept") in REVENUE_CONCEPTS and f.get("value") is not None and _annual(f)
    ])


def served_facts(raw_facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les faits servis : au moins un axe segment ou zone, tout exercice annuel."""
    return [f for f in annual_facts(raw_facts) if _standard_axes(f)]


def is_covered(raw_facts: list[dict[str, Any]], period_of_report: str | None) -> bool:
    """Deux membres distincts d'un même axe segment ou zone sur l'exercice clos."""
    members: dict[str, set[str]] = {}
    for f in annual_facts(raw_facts):
        if f["end"] != period_of_report:
            continue
        for a in _standard_axes(f):
            members.setdefault(a, set()).add(f["dims"][a])
    return any(len(v) >= 2 for v in members.values())


def _member_labels(f: dict[str, Any]) -> list[str | None]:
    """Le libellé de chaque membre, dans l'ordre des dimensions, `None` si
    illisible. Le nom d'axe que porte le libellé est jeté (K5 : PLD)."""
    dims = f["dims"]
    full = f.get("full_label")
    parts = _PART_SPLIT.split(full) if full else None
    if parts is None or len(parts) != len(dims):
        # Le gel de R35-0 n'a pas de libellé complet : un fait à une dimension
        # garde le libellé du membre que l'instance donne.
        if len(dims) == 1 and f.get("member_label"):
            return [f["member_label"]]
        return [None] * len(dims)
    out: list[str | None] = []
    for part in parts:
        label = part.split(": ", 1)[-1].strip()
        out.append(None if not label or _TECHNICAL.search(label) else label)
    return out


def _shape(f: dict[str, Any]) -> dict[str, Any]:
    dimensions = [
        {"axis": axis, "member": member, "member_label": label}
        for (axis, member), label in zip(f["dims"].items(), _member_labels(f))
    ]
    return {
        "concept": f["concept"],
        "start": f["start"],
        "end": f["end"],
        "value": f["value"],
        "currency": f.get("currency"),
        "dimensions": dimensions,
    }


def assemble(row: dict[str, Any]) -> dict[str, Any]:
    """Range les faits d'un dépôt par exercice, le plus récent d'abord.

    `row` porte `period_of_report` et `facts` (la forme du gel de R35-0b).
    `axes` donne la classe de chaque axe rencontré (une fois par titre, pas
    par fait) ; chaque exercice compte ses faits par nombre de dimensions.
    Un dépôt sans aucun découpage rend `fiscal_years: []` : c'est un zéro lu,
    pas une absence.
    """
    raw = row.get("facts") or []
    by_end: dict[str, dict[str, Any]] = {}
    axes: dict[str, str] = {}
    for f in served_facts(raw):
        year = by_end.setdefault(f["end"], {"end": f["end"], "by_dimensions": {}, "facts": []})
        n = str(len(f["dims"]))
        year["by_dimensions"][n] = year["by_dimensions"].get(n, 0) + 1
        year["facts"].append(_shape(f))
        for a in f["dims"]:
            axes[a] = axis_class(a)
    return {
        "covered": is_covered(raw, row.get("period_of_report")),
        "axes": dict(sorted(axes.items())),
        "fiscal_years": [by_end[k] for k in sorted(by_end, reverse=True)],
    }
