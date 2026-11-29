"""États financiers tels que l'émetteur les présente — l'assemblage (R34-1a).

Pur : aucune E/S. Le job `presented_statements` lit les dépôts annuels à la SEC
et passe ici leurs trois états, tels que chaque dépôt les présente
(`XBRL.get_statement`) ; ce module en fait un tableau, une colonne par dépôt.

**Pourquoi un assemblage maison et pas `XBRLS`** : mesuré en R34-0
(`docs/phase0/etats-presentes.md` §5, C4a), l'assemblage d'edgartools garde la
valeur du dépôt le plus ANCIEN quand un exercice est repris par un dépôt plus
récent, sur 11 titres sur 13. Ici, chaque valeur vient du dépôt le plus récent
qui porte l'exercice, et le dépôt d'origine est nommé. (L'exemple de R34-0, le
chiffre d'affaires 2021 d'EOG, 18 642 puis 19 669 M$, s'est révélé être deux
sommes de membres faites par la bibliothèque, pas un retraitement : D78.)

Ce que l'assemblage ne fait jamais :

- **fusionner deux concepts de même libellé** (C3, 10 titres sur 13) : un
  changement de concept est souvent un changement de définition (EOG, capitaux
  propres avec ou sans minoritaires). Les deux lignes restent, chacune nomme
  l'autre dans `same_label_concepts` ;
- **retourner une valeur** : la valeur servie est la valeur stockée, et le
  signe présenté par l'émetteur est servi à côté (C9, les 13 titres) ;
- **compléter un exercice par une autre source** : un dépôt sans la colonne
  laisse `null` ;
- **dire « retraité » une somme** : une valeur que la lecture a dite
  `computed` (aucun fait sans dimension, D78) est servie et nommée dans
  `computed`, jamais comparée ;
- **supposer une devise** : `units` porte, par colonne, l'unité que le dépôt
  d'origine déclare (`USD`, `DKK`, `USD/shares`, `shares`), `null` sinon (D79).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

STATEMENTS: tuple[str, ...] = ("IncomeStatement", "BalanceSheet", "CashFlowStatement")

#: Écart relatif au-delà duquel une valeur est dite retraitée (C4 de R34-0).
RESTATED_TOLERANCE = 0.005

#: Un exercice dure de 330 à 400 jours (définition du protocole de R34-0 §3) :
#: assez large pour les exercices de 52 ou 53 semaines, assez étroit pour
#: écarter un semestre ou un exercice de transition de neuf mois.
FISCAL_YEAR_DAYS = (330, 400)

_PERIOD_RE = re.compile(
    r"^duration_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})$|^instant_(\d{4}-\d{2}-\d{2})$"
)


def _is_line(row: dict[str, Any]) -> bool:
    """Une ligne de l'état, pas une ventilation par axe (exclues de l'assemblage)."""
    return not row.get("dimension")


def _primary_period(rows: list[dict[str, Any]], period_of_report: str | None) -> str | None:
    """La colonne principale d'un dépôt : l'exercice qu'il clôt.

    Un 10-K porte aussi deux exercices comparatifs ; ils ne servent qu'à dire
    si une valeur a été retraitée, jamais à remplir une colonne (C2 de R34-0 :
    cinq 10-K donnent cinq exercices).
    """
    if not period_of_report:
        return None
    counts: dict[str, int] = {}
    for row in rows:
        if not _is_line(row):
            continue
        for key in row.get("values") or {}:
            m = _PERIOD_RE.match(key)
            if not m:
                continue
            if m.group(3):
                ok = m.group(3) == period_of_report
            else:
                ok = m.group(2) == period_of_report and (
                    FISCAL_YEAR_DAYS[0]
                    <= (date.fromisoformat(m.group(2)) - date.fromisoformat(m.group(1))).days
                    <= FISCAL_YEAR_DAYS[1]
                )
            if ok:
                counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda kv: kv[1])[0]


def _norm(label: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (label or "").lower())


def _sign(row: dict[str, Any]) -> int | None:
    signs = [s for s in (row.get("preferred_signs") or {}).values() if s in (1, -1)]
    return signs[0] if signs else None


def _differs(a: float, b: float) -> bool:
    base = max(abs(a), abs(b))
    return bool(base) and abs(a - b) / base > RESTATED_TOLERANCE


def mark_sign_flips(statements: dict[str, Any]) -> dict[str, Any]:
    """Dit, sur chaque retraitement, si seul le SIGNE a changé (D77). Rien d'autre ne bouge.

    VOXR publie la même charge positive dans un 40-F et négative dans un autre :
    19 des 195 retraitements de 21 titres sont dans ce cas, dont 18 chez VOXR
    (`docs/phase0/etats-presentes-signe.md`). `sign_flip` : signes contraires et
    montants égaux à `RESTATED_TOLERANCE` près. Appliqué à la LECTURE, sur le
    jeu déjà écrit : aucun dépôt à relire.
    """
    for table in statements.values():
        for row in table.get("rows") or []:
            for entry in row.get("restated") or []:
                value = row["values"][entry["column"]]
                first = entry["first_reported"]
                entry["sign_flip"] = value * first < 0 and not _differs(value, -first)
    return statements


def assemble_statement(filings: list[dict[str, Any]], statement: str) -> dict[str, Any]:
    """Un état, une colonne par dépôt. `filings` est trié du plus récent au plus ancien.

    Chaque dépôt : `accession_no`, `filing_date`, `period_of_report` et
    `statements[statement]`, la liste des lignes telles que le dépôt les
    présente (`concept`, `label`, `level`, `abstract`, `values` par clé de
    période, et facultativement `dimension`, `total`, `preferred_signs`).
    """
    tables: list[list[dict[str, Any]]] = []
    for f in filings:
        rows = (f.get("statements") or {}).get(statement)
        tables.append(rows if isinstance(rows, list) else [])

    columns: list[dict[str, Any]] = []
    for f, rows in zip(filings, tables):
        key = _primary_period(rows, f.get("period_of_report"))
        if key is not None:
            columns.append({
                "fiscal_year_end": f.get("period_of_report"),
                "period": key,
                "accession_no": f.get("accession_no"),
                "filing_date": f.get("filing_date"),
            })

    # Valeurs portées par chaque dépôt, par concept : la première ligne non
    # ventilée du concept dans l'état (un concept répété dans un même état
    # porte les mêmes valeurs).
    carried: list[dict[str, dict[str, Any]]] = []
    for rows in tables:
        by_concept: dict[str, dict[str, Any]] = {}
        for row in rows:
            concept = row.get("concept")
            if concept and _is_line(row) and concept not in by_concept:
                by_concept[concept] = row
        carried.append(by_concept)

    # Ordre : celui du dépôt le plus récent (rubriques comprises), puis les
    # concepts que lui ne porte plus, dans l'ordre du dépôt plus ancien qui les
    # porte. Les rubriques des dépôts anciens ne sont pas reprises : elles
    # n'encadrent plus rien.
    order: list[tuple[str, bool]] = []
    seen: set[str] = set()
    for i, rows in enumerate(tables):
        for row in rows:
            concept = row.get("concept")
            if not concept or not _is_line(row) or concept in seen:
                continue
            abstract = bool(row.get("abstract"))
            if abstract and i > 0:
                continue
            seen.add(concept)
            order.append((concept, abstract))

    out_rows: list[dict[str, Any]] = []
    for concept, abstract in order:
        newest = next(c[concept] for c in carried if concept in c)
        line: dict[str, Any] = {
            "concept": concept,
            "label": newest.get("label"),
            "level": newest.get("level"),
            "abstract": abstract,
        }
        if abstract:
            out_rows.append(line)
            continue
        values: list[float | None] = []
        origin: list[str | None] = []
        restated: list[dict[str, Any]] = []
        computed: list[int] = []
        units: list[str | None] = []
        for col_index, col in enumerate(columns):
            period = col["period"]
            # (dépôt, valeur, publiée, unité) — une valeur est publiée sauf si
            # la lecture l'a dite `computed` (D78) ; un jeu lu avant D78 ne le
            # dit pas et reste comparé comme avant.
            holders = [
                (filings[i].get("accession_no"), c[concept]["values"][period],
                 period not in (c[concept].get("computed") or ()),
                 (c[concept].get("units") or {}).get(period))
                for i, c in enumerate(carried)
                if concept in c and period in (c[concept].get("values") or {})
            ]
            if not holders:
                values.append(None)
                origin.append(None)
                units.append(None)
                continue
            value_acc, value, published, unit = holders[0]
            values.append(value)
            origin.append(value_acc)
            units.append(unit)
            if not published:
                # Une somme de la bibliothèque ne contredit rien (D78 : 2 des
                # 195 retraitements de 21 titres, EOG et XOM, n'étaient que ça).
                computed.append(col_index)
                continue
            # Deux unités lues différentes ne se comparent pas (D79) : un
            # changement de devise n'est pas un chiffre corrigé.
            first_acc, first = [
                h[:2] for h in holders if h[2] and (h[3] is None or unit is None or h[3] == unit)
            ][-1]
            if first_acc != value_acc and _differs(value, first):
                restated.append({
                    "column": col_index,
                    "first_reported": first,
                    "first_reported_in": first_acc,
                })
        if all(v is None for v in values):
            continue
        line.update({
            "total": newest.get("total"),
            "presented_sign": _sign(newest),
            "values": values,
            "origin": origin,
            "restated": restated,
            "computed": computed,
            "units": units,
            "same_label_concepts": [],
        })
        out_rows.append(line)

    # C3 : même libellé normalisé, concepts différents, et AUCUNE colonne où
    # les deux portent des valeurs différentes. R34-0 les comptait sur des
    # colonnes disjointes (l'assemblage `XBRLS` ne lit qu'un exercice par
    # dépôt) ; ici les comparatifs du dépôt récent remplissent les exercices
    # anciens sous le NOUVEAU concept, donc les deux lignes se recouvrent, à
    # valeurs égales — CRWD « Interest expense », `InterestExpense` puis
    # `InterestExpenseNonoperating`, 25 756 000 $ des deux côtés sur
    # l'exercice clos le 2024-01-31. Deux homonymes qui diffèrent sur une
    # colonne commune (« Other, net » de deux sections) ne sont pas une ligne
    # recodée.
    lines = [r for r in out_rows if not r["abstract"]]
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            if a["concept"] == b["concept"] or _norm(a["label"]) != _norm(b["label"]):
                continue
            shared = [
                (va, vb) for va, vb in zip(a["values"], b["values"])
                if va is not None and vb is not None
            ]
            if not any(_differs(va, vb) for va, vb in shared):
                a["same_label_concepts"].append(b["concept"])
                b["same_label_concepts"].append(a["concept"])

    filled = {k for r in lines for k, v in enumerate(r["values"]) if v is not None}
    return {"columns": columns, "fiscal_years": len(filled), "rows": out_rows}


def assemble(filings: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Les trois états d'un titre, du dépôt le plus récent au plus ancien."""
    return {st: assemble_statement(filings, st) for st in STATEMENTS}
