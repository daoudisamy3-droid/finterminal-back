"""Prix mensuels des matières premières de la Banque mondiale — logique pure.

Chantier **Parallèle, lot P14**. Mesures :
`docs/phase0/parallele-pink-sheet.md`. Décision : `docs/pink-sheet.md`.

Le « Pink Sheet » est un classeur Excel public, sans clé, qui porte **71
séries** mensuelles depuis **1960M01**. Ce module ne fait aucun appel réseau :
il reçoit les octets du classeur et rend la forme servie. Le téléchargement, la
découverte de l'URL et le cache vivent dans `app/services/worldbank.py`.

Quatre pièges mesurés, chacun capable de produire un chiffre faux et plausible,
et chacun verrouillé par un test :

1. **L'URL fige le millésime.** Trois identifiants de document répondent 200
   avec un classeur valide ; deux s'arrêtent 12 et 24 mois avant le jour de la
   mesure. Ce module ne peut pas s'en protéger seul — c'est le client qui
   découvre l'URL — mais il SERT la fraîcheur sous trois formes indépendantes
   (`updated_on` lu en ligne 4, `last_modified` de l'en-tête, dernière période
   réelle) pour que la péremption soit visible et non déduite.
2. **71 séries, pas 89 colonnes.** Dix-sept colonnes sont entièrement vides.
3. **Trois marqueurs d'absence**, dont `#VALUE!` qui est une erreur de formule
   et non une absence déclarée : compté à part. Et **quatre cellules valent
   exactement zéro** — `null != 0` dans le sens qu'on oublie.
4. **Les séries changent de définition en cours de route**, et la feuille qui
   le documente **ne partage aucune clé** avec celle des prix. `Monthly Prices`
   dit `Coal, Australian`, `Description` dit `Coal (Australia)` ; sur les 71
   séries, un rapprochement EXACT (ensembles de racines de cinq lettres)
   n'apparie que **13 séries, soit 18,3 %**. Les notes sont **107** pour
   71 séries : en-têtes de section, renvois, et produits qui ne sont pas des
   colonnes de prix (`Coal (Colombia)`).
   Donc **aucune note n'est rattachée à une série** — se tromper servirait la
   définition du charbon sous le gaz naturel, ce qui est pire que ne rien
   servir. Les notes sont servies **en bloc**, et les faits d'ensemble avec
   elles : **45 notes étoilées, 31 chaînant au moins deux définitions, 15 avec
   une définition nouvelle depuis 2024, 3 portant un prix à terme** — dont
   `Coal (Australia)`, passé du COMPTANT au TERME en février 2022 sous le même
   nom. C'est la doctrine de `issuer_changed` sur le short interest FINRA :
   « rapprocher deux noms relèverait de l'impression, pas de la contradiction
   vérifiable entre champs » — on nomme le signal, l'appelant décide.

Et un refus, mesuré : **ces séries ne se raccordent pas aux séries quotidiennes
de FRED.** Écart absolu médian de 0,209 % sur le WTI et 0,437 % sur le Brent,
mais jusqu'à **+26,78 %** (Brent, avril 2020) et **−4,28 %** sur un mois aussi
récent qu'octobre 2026. Ce sont deux séries, pas deux résolutions d'une même
série. Aucun épissage.
"""

from __future__ import annotations

import io
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

LABEL = "Prix mensuels des matières premières (Banque mondiale)"

# Forme servie. Entre dans la clé de cache, avec la version du client.
# v2 (R168) : registre `indices` et bloc `index_weights` à côté des prix.
SHAPE_VERSION = "v2"

# Feuille des prix. JAMAIS par position : la première feuille du classeur
# s'appelait `AFOSHEET` au millésime de janvier 2026 et `Mismatch Details` à
# celui de décembre 2026. La liste des feuilles change entre millésimes.
SHEET_PRICES = "Monthly Prices"
SHEET_DESCRIPTION = "Description"
# R168 : deux feuilles de plus, mesurées par R165 (`docs/phase0/p22-pink-indices.md`).
SHEET_INDICES = "Monthly Indices"
SHEET_WEIGHTS = "Index Weights"
INDEX_KEY_PREFIX = "index_"

# Disposition mesurée de `Monthly Prices` : ligne 4 la date de mise à jour,
# ligne 5 les libellés, ligne 6 les unités, ligne 7 la première période.
_ROW_UPDATED = 3
_ROW_LABELS = 4
_ROW_UNITS = 5
_ROW_FIRST_DATA = 6

# Les trois marqueurs d'absence mesurés. `#VALUE!` est d'une autre nature : une
# erreur de formule, donc un classeur cassé à cet endroit, pas une absence que
# la source assume. Les trois sortent en `null` ; le troisième est compté à
# part, parce qu'une montée en nombre serait une panne de la source.
_ABSENT = ("\u2026", "...")
_ERROR_CELL = "#VALUE!"

_PERIOD = re.compile(r"^(\d{4})M(\d{2})$")
_UPDATED = re.compile(r"Updated on\s+(.+?)\s*$", re.IGNORECASE)

# Une unité qui n'est pas un prix en dollars. Mesurées : `(2010=100)` est un
# INDICE et `(cents/sheet)` est en CENTS, donc à un facteur 100 de ses
# voisines. Les mélanger à des prix est l'erreur déjà payée sur la liquidité
# nette (une moyenne de semaine avec des niveaux du mercredi).
NON_USD_UNITS = ("(2010=100)", "(cents/sheet)")

# Plafond de service. Les 71 séries complètes pèsent 1 916 404 octets, soit
# 958 % du plafond de transport de 200 Ko : l'appelant DOIT être borné, comme
# `macro_us_extended` exige 1 à 3 groupes. Une troncature muette est proscrite.
MAX_SERIES_PER_CALL = 8
DEFAULT_MONTHS = 120
MAX_MONTHS = 1200
# Borne sur les POINTS servis, pas seulement sur les clés (R168) : un point
# servi pèse 54 octets en JSON compact (803 points du Brent : 43 251 octets),
# et huit séries complètes pesaient 313 820 octets, 157 % du plafond, sans
# refus. 3 300 points laissent passer quatre séries complètes (3 212) sous
# 200 Ko, pas cinq.
MAX_POINTS_PER_CALL = 3300


def _norm(value: Any) -> str:
    return "" if value is None else str(value).strip()


def period_to_iso(period: str) -> str | None:
    """`1960M01` → `1960-01-01`. Une période illisible rend `None`."""
    m = _PERIOD.match(period or "")
    if not m:
        return None
    annee, mois = int(m.group(1)), int(m.group(2))
    if not 1 <= mois <= 12:
        return None
    return "%04d-%02d-01" % (annee, mois)


def slug(label: str) -> str:
    """Clé stable servie à l'appelant, dérivée du libellé du classeur.

    Le libellé porte des parenthèses, des virgules et des accents de place
    (`Crude oil, WTI`, `Coal (Australia)`), qui feraient une clé fragile dans
    une URL et dans une énumération MCP.
    """
    s = label.lower()
    s = s.replace("%", " pct ")
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def parse_workbook(body: bytes) -> dict[str, Any] | None:
    """Lit le classeur et rend le registre. `None` si la forme est inattendue.

    Ne lève pas sur une cellule : une cellule illisible est une absence de
    plus, comptée. Ne rend `None` que si la FEUILLE attendue manque ou si
    aucune série nommée n'en sort — c'est-à-dire si le classeur a changé de
    structure, ce qui doit être une panne nommée et non une réponse vide.
    """
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(body), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - nommé, jamais muet
        logger.warning("pink sheet classeur illisible: %s", type(e).__name__)
        return None
    try:
        if SHEET_PRICES not in wb.sheetnames:
            logger.warning(
                "pink sheet feuille %r absente (feuilles: %s)", SHEET_PRICES, wb.sheetnames
            )
            return None
        rows = list(wb[SHEET_PRICES].iter_rows(values_only=True))
        notes = _parse_description(wb) if SHEET_DESCRIPTION in wb.sheetnames else {}
        feuilles = list(wb.sheetnames)
        # Les indices et leurs pondérations ne conditionnent PAS les prix : un
        # classeur sans ces feuilles sert P14 comme avant, raison nommée.
        lignes_indices = (
            list(wb[SHEET_INDICES].iter_rows(values_only=True))
            if SHEET_INDICES in feuilles
            else None
        )
        lignes_poids = (
            list(wb[SHEET_WEIGHTS].iter_rows(values_only=True))
            if SHEET_WEIGHTS in feuilles
            else None
        )
    finally:
        try:
            wb.close()
        except Exception:  # noqa: BLE001 - fermeture, rien à servir
            pass

    if len(rows) <= _ROW_FIRST_DATA:
        logger.warning("pink sheet feuille trop courte (%d lignes)", len(rows))
        return None

    labels, units = rows[_ROW_LABELS], rows[_ROW_UNITS]
    updated_on = None
    m = _UPDATED.search(_norm(rows[_ROW_UPDATED][0]))
    if m:
        updated_on = m.group(1)

    # Les colonnes NOMMÉES, et elles seules. Dix-sept colonnes sont vides de
    # bout en bout : les compter donnerait « 89 séries » là où il y en a 71.
    colonnes: list[tuple[int, str, str]] = []
    for i in range(1, len(labels)):
        nom = _norm(labels[i])
        if nom:
            colonnes.append((i, nom, _norm(units[i]) if i < len(units) else ""))
    if not colonnes:
        logger.warning("pink sheet aucune colonne nommée")
        return None

    corps = [r for r in rows[_ROW_FIRST_DATA:] if _PERIOD.match(_norm(r[0]))]

    series: dict[str, dict[str, Any]] = {}
    compte_absent = 0
    compte_erreur = 0
    compte_zero = 0
    for i, nom, unite in colonnes:
        points: list[dict[str, Any]] = []
        for r in corps:
            brut = r[i] if i < len(r) else None
            if isinstance(brut, bool):
                continue  # un booléen n'est pas un prix
            if isinstance(brut, (int, float)):
                if brut == 0:
                    compte_zero += 1
                points.append({"period": _norm(r[0]), "value": float(brut)})
                continue
            texte = _norm(brut)
            if texte == _ERROR_CELL:
                compte_erreur += 1
            elif texte in _ABSENT or not texte:
                compte_absent += 1
            else:
                # Ni nombre, ni marqueur connu : comptée comme absence, mais
                # nommée une fois, pour qu'un quatrième marqueur se voie.
                compte_absent += 1
                logger.info("pink sheet cellule inattendue %r (%s)", texte[:20], nom)
        cle = slug(nom)
        series[cle] = {
            "key": cle,
            "label": nom,
            "unit": unite,
            "unit_is_price_in_usd": unite not in NON_USD_UNITS,
            "points": points,
            "first_period": points[0]["period"] if points else None,
            "last_period": points[-1]["period"] if points else None,
            "observations": len(points),
            # Pas de champ `definition` ici, et c'est délibéré : cf. le piège 4
            # du docstring. Les notes vivent dans le bloc `definitions`, qui
            # n'est PAS indexé par clé de série.
        }

    manquante = {"sheet": None, "unavailable_reason": "sheet_missing"}
    if lignes_indices is None:
        indices, index_coverage = {}, dict(manquante)
    else:
        indices, index_coverage = _parse_indices(lignes_indices)

    return {
        "label": LABEL,
        "shape_version": SHAPE_VERSION,
        "updated_on": updated_on,
        "sheets": feuilles,
        "series": series,
        "indices": indices,
        "index_coverage": index_coverage,
        "index_weights": dict(manquante) if lignes_poids is None else _parse_weights(lignes_poids),
        "definitions": notes,
        "coverage": {
            "series_named": len(colonnes),
            "columns_in_sheet": max((len(r) for r in rows), default=0),
            "periods": len(corps),
            "first_period": _norm(corps[0][0]) if corps else None,
            "last_period": _norm(corps[-1][0]) if corps else None,
            # Les trois compteurs sont DISJOINTS, comme `unit_mismatched` et
            # `currency_mismatched` sur les faits XBRL. Un écart silencieux
            # serait une omission silencieuse.
            "cells_absent": compte_absent,
            "cells_formula_error": compte_erreur,
            "cells_real_zero": compte_zero,
            # Les notes ne sont PAS les séries : 107 notes pour 71 séries, et
            # aucun rapprochement fiable entre les deux (18,3 % en exact).
            "definition_notes": notes["count"] if notes else 0,
            "definition_notes_flagged": notes["flagged"] if notes else 0,
            "definition_notes_chained": notes["chained"] if notes else 0,
            "definition_notes_new_since_2024": notes["new_since_2024"] if notes else 0,
            "definition_notes_futures": notes["futures"] if notes else 0,
            "definitions_joined_to_series": False,
        },
    }


def _parse_description(wb: Any) -> dict[str, Any]:
    """Les notes de définition, EN BLOC — jamais indexées par série.

    La feuille `Description` porte, note par note, la composition du prix et
    ses changements successifs. C'est le seul endroit où l'on apprend que
    `Coal (Australia)` est un prix à terme depuis février 2022 et était un prix
    comptant avant. Une étoile en marge signale les notes dont la définition a
    bougé récemment.

    **Elle n'est pas jointe aux prix**, et c'est mesuré : les deux feuilles ne
    nomment pas les mêmes choses de la même façon, et un rapprochement exact
    n'apparie que 18,3 % des séries. Le bloc est donc servi tel quel, avec les
    faits d'ensemble, et l'appelant lit la note qui le concerne.
    """
    bornes = re.compile(
        r"\bfrom [A-Z][a-z]+ \d{4}|\bfrom \d{4}|\b\d{4}\s*-\s*\d{4}"
        r"|\b[A-Z][a-z]+ \d{4} to [A-Z][a-z]+ \d{4}|\bduring \d{4}"
        r"|\bbeginning [A-Z][a-z]+ \d{4}|\bpreviously\b|\bonwards\b"
    )
    recent = re.compile(
        r"from (?:January|February|March|April|May|June|July|August|September"
        r"|October|November|December) (?:2024|2025|2026)"
    )
    notes: list[dict[str, Any]] = []
    for row in wb[SHEET_DESCRIPTION].iter_rows(values_only=True):
        cells = [_norm(c) for c in row]
        if not cells:
            continue
        marge = cells[0]
        texte = " ".join(c for c in cells[1:] if c).strip()
        if len(texte) < 20:
            continue
        notes.append(
            {
                "text": texte,
                "flagged": marge == "*",
                "definition_changes": len(bornes.findall(texte)),
                "new_definition_since_2024": bool(recent.search(texte)),
                "mentions_futures": "futures" in texte.lower(),
            }
        )
    return {
        "count": len(notes),
        "flagged": sum(1 for n in notes if n["flagged"]),
        "chained": sum(1 for n in notes if n["definition_changes"] >= 2),
        "new_since_2024": sum(1 for n in notes if n["new_definition_since_2024"]),
        "futures": sum(1 for n in notes if n["mentions_futures"]),
        "notes": notes,
    }


_BASE = re.compile(r"(\d{4})\s*=\s*100")


def _parse_indices(rows: list[tuple]) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """La feuille `Monthly Indices` (R168), mesurée par R165.

    Disposition mesurée : en colonne A, le titre, la phrase de base
    (« …, 2010=100, … »), la note sur le dollar courant, la date de mise à
    jour ; puis QUATRE lignes d'en-tête qui dessinent une hiérarchie (le nom
    d'un indice est posé sur la ligne de son rang) ; puis les périodes.

    Le rang se lit à la ligne d'en-tête où figure le nom, le parent est la
    colonne précédente la plus proche posée une ligne plus haut. C'est une
    transcription de la grille : `Energy` et `Precious Metals` y sont sur la
    première ligne comme `Total Index`, donc sans parent, et on ne leur en
    invente pas (R165, C3).
    """
    premier = next(
        (i for i, r in enumerate(rows) if r and _PERIOD.match(_norm(r[0]))), None
    )
    if premier is None:
        logger.warning("pink sheet feuille %r sans période", SHEET_INDICES)
        return {}, {"sheet": SHEET_INDICES, "unavailable_reason": "no_period_rows"}

    preface = [_norm(r[0]) for r in rows[:premier] if r and _norm(r[0])]
    updated_on = next(
        (m.group(1) for m in (_UPDATED.search(t) for t in preface) if m), None
    )
    base_text = next((t for t in preface if _BASE.search(t)), None)
    currency_note = next((t for t in preface if t.startswith("(")), None)
    m = _BASE.search(base_text or "")
    # Sans phrase de base dans la feuille, l'unité reste vide : on ne suppose
    # pas « 2010 » parce que le millésime mesuré le disait.
    unite = f"({m.group(1)}=100)" if m else ""

    entetes = [r for r in rows[:premier] if r and any(_norm(c) for c in r[1:])]
    corps = [r for r in rows[premier:] if r and _PERIOD.match(_norm(r[0]))]
    largeur = max((len(r) for r in entetes), default=0)

    indices: dict[str, dict[str, Any]] = {}
    dernier_par_niveau: dict[int, str] = {}
    absent = erreur = zero = ambigues = 0
    for i in range(1, largeur):
        poses = [
            (niveau, _norm(r[i])) for niveau, r in enumerate(entetes) if i < len(r) and _norm(r[i])
        ]
        if not poses:
            continue
        if len(poses) > 1:
            # Deux noms dans une même colonne : la grille a changé de forme.
            # Nommée et écartée, jamais départagée au hasard.
            ambigues += 1
            logger.warning("pink sheet indices colonne %d ambiguë: %s", i, poses)
            continue
        niveau, nom = poses[0]
        points: list[dict[str, Any]] = []
        for r in corps:
            brut = r[i] if i < len(r) else None
            if isinstance(brut, bool):
                continue
            if isinstance(brut, (int, float)):
                if brut == 0:
                    zero += 1
                points.append({"period": _norm(r[0]), "value": float(brut)})
            elif _norm(brut) == _ERROR_CELL:
                erreur += 1
            else:
                absent += 1
        cle = INDEX_KEY_PREFIX + slug(nom)
        if cle in indices:
            ambigues += 1
            logger.warning("pink sheet indices clé en double %r", cle)
            continue
        indices[cle] = {
            "key": cle,
            "label": nom,
            "unit": unite,
            "unit_is_price_in_usd": False,
            "sheet": SHEET_INDICES,
            "header_level": niveau,
            "parent_key": dernier_par_niveau.get(niveau - 1) if niveau > 0 else None,
            "points": points,
            "first_period": points[0]["period"] if points else None,
            "last_period": points[-1]["period"] if points else None,
            "observations": len(points),
        }
        dernier_par_niveau[niveau] = cle
        for plus_bas in [n for n in dernier_par_niveau if n > niveau]:
            del dernier_par_niveau[plus_bas]

    return indices, {
        "sheet": SHEET_INDICES,
        "updated_on": updated_on,
        "base_text": base_text,
        "currency_note": currency_note,
        "series_named": len(indices),
        "header_rows": len(entetes),
        "periods": len(corps),
        "first_period": _norm(corps[0][0]) if corps else None,
        "last_period": _norm(corps[-1][0]) if corps else None,
        "cells_absent": absent,
        "cells_formula_error": erreur,
        "cells_real_zero": zero,
        "columns_ambiguous": ambigues,
    }


_DATE_EN = re.compile(
    r"^(?:January|February|March|April|May|June|July|August|September|October"
    r"|November|December) \d{1,2}, \d{4}$"
)


def _parse_weights(rows: list[tuple]) -> dict[str, Any]:
    """Les pondérations des indices, EN BLOC, avec la date que la feuille se donne.

    Mesuré (R165) : indice de Laspeyres, parts fondées sur les exportations de
    2002-04, tableau daté du 2 mai 2023 en pied de feuille. Les libellés de
    cette feuille ne sont PAS ceux des indices (`Non-Energy` contre
    `Non-energy **`, `Agricultural Raw Materials` contre `Raw Materials`) :
    aucun rattachement à une série, même doctrine que les notes de P14.
    Une part absente de la grille est `null`, jamais 0.
    """
    textes = [[(j, " ".join(_norm(c).split())) for j, c in enumerate(r) if _norm(c)] for r in rows]
    titre = textes[0][0][1] if textes and textes[0] else None
    base = textes[1][0][1] if len(textes) > 1 and textes[1] else None
    ligne_entete = next(
        (n for n, t in enumerate(textes) if any(v == "Commodity Group" for _, v in t)), None
    )
    if ligne_entete is None:
        logger.warning("pink sheet pondérations sans en-tête « Commodity Group »")
        return {"sheet": SHEET_WEIGHTS, "unavailable_reason": "unexpected_shape"}
    colonnes = {j: v for j, v in textes[ligne_entete] if v != "Commodity Group"}
    fin = next(
        (n for n, t in enumerate(textes) if t and t[0][1].startswith("Source:")), len(textes)
    )
    lignes: list[dict[str, Any]] = []
    for n in range(ligne_entete + 1, fin):
        cellules = rows[n]
        etiquette = next(((j, v) for j, v in textes[n] if j not in colonnes), None)
        if etiquette is None:
            continue
        parts = {}
        for j, entete in colonnes.items():
            v = cellules[j] if j < len(cellules) else None
            parts[entete] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        lignes.append({"label": etiquette[1], "indent": etiquette[0], "shares": parts})
    notes = [
        " ".join(v for _, v in t)
        for t in textes[fin:]
        if t and re.match(r"^\d+/", t[0][1]) and len(t) > 1
    ]
    dated = next((t[0][1] for t in reversed(textes) if t and _DATE_EN.match(t[0][1])), None)
    return {
        "sheet": SHEET_WEIGHTS,
        "title": titre,
        "basis": base,
        "dated": dated,
        "unit": "percent",
        "columns": list(colonnes.values()),
        "rows": lignes,
        "notes": notes,
        "joined_to_series": False,
    }


def index_catalogue(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """Les indices sans leurs points, dans l'ordre de la grille (la hiérarchie)."""
    return [
        {k: v for k, v in s.items() if k != "points"}
        for s in parsed.get("indices", {}).values()
    ]


def select(
    parsed: dict[str, Any],
    keys: list[str],
    months: int = DEFAULT_MONTHS,
) -> dict[str, Any]:
    """Les séries demandées, bornées en profondeur. Clé inconnue → nommée.

    `months` borne APRÈS le cache : le classeur complet est parsé une fois,
    la coupe se fait à la sortie, donc changer la profondeur ne recharge rien.
    Même règle que `years` sur `/fundamentals/long` et que la fenêtre de
    `/analyst-actions`.
    """
    profondeur = max(1, min(int(months), MAX_MONTHS))
    servies: dict[str, Any] = {}
    inconnues: list[str] = []
    indices = parsed.get("indices", {})
    for k in keys:
        s = parsed["series"].get(k) or indices.get(k)
        if s is None:
            inconnues.append(k)
            continue
        points = s["points"]
        coupe = points[-profondeur:] if profondeur < len(points) else points
        servies[k] = {
            **{x: y for x, y in s.items() if x != "points"},
            "history": [
                {"period": p["period"], "date": period_to_iso(p["period"]), "value": p["value"]}
                for p in coupe
            ],
            "latest": (
                {
                    "period": points[-1]["period"],
                    "date": period_to_iso(points[-1]["period"]),
                    "value": points[-1]["value"],
                }
                if points
                else None
            ),
            "window": {
                "months_requested": profondeur,
                "months_served": len(coupe),
                "observations_available": len(points),
                "truncated": len(coupe) < len(points),
            },
        }
    return {
        "label": parsed["label"],
        "updated_on": parsed["updated_on"],
        "series": servies,
        "unknown_keys": inconnues,
        "coverage": parsed["coverage"],
        "index_coverage": parsed.get("index_coverage"),
        "points_served": sum(s["window"]["months_served"] for s in servies.values()),
    }


def catalogue(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """L'inventaire sans les points : de quoi choisir avant de demander.

    Servir les 71 séries complètes pèse 958 % du plafond de transport. Le
    catalogue, lui, tient en quelques Ko — c'est le chemin par lequel un
    appelant apprend quelles clés existent sans payer la donnée.
    """
    return sorted(
        (
            {
                "key": s["key"],
                "label": s["label"],
                "unit": s["unit"],
                "unit_is_price_in_usd": s["unit_is_price_in_usd"],
                "first_period": s["first_period"],
                "last_period": s["last_period"],
                "observations": s["observations"],
            }
            for s in parsed["series"].values()
        ),
        key=lambda s: s["key"],
    )
