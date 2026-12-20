"""Trimestres américains lus dans les 10-Q : le témoin servi à côté de Yahoo.

Logique PURE stdlib, comme `xbrl_facts` : aucun réseau, le payload
companyfacts arrive tout fait. Ce module ne remplace jamais une valeur Yahoo,
il rend celle du 10-Q pour qu'on la lise à côté.

Ce que les deux mesures ont tranché
-----------------------------------
`docs/phase0/trimestriels-10q.md` (R2-0, 5 997 émetteurs) et
`docs/phase0/trimestriels-10q-apparies.md` (R2-0b, panel disjoint de douze) :

- **Seize semaines (D235).** Kroger, Albertsons ou CAVA coupent leur année en
  16, 12, 12 et 12 semaines : 111 jours exactement, au lendemain d'une clôture
  annuelle, 98 trimestres sur 101 égaux à celui du rapport annuel. Toute autre
  durée au-delà de 100 jours est une société née en cours d'année ou une
  transition. Chaque point dit sa durée (`days`, `long_quarter`) : un
  trimestre de 16 semaines ne se compare pas à un de 12.
  `docs/phase0/premier-trimestre-seize-semaines.md`.
- **Déclaré seulement.** Un trimestre 10-Q strict (`10-Q`, `10-Q/A`, 80 à 100
  jours) est servi : 139 concordants sur 142 avec Yahoo, postes appariés (A1),
  0 à une échelle de mille (A3).
- **Calculé par cumuls : `null`.** Six mois − trois mois, neuf mois − six
  mois : 25 paires sur 25 concordantes, sous le minimum de 40 fixé d'avance
  (A2 non tranché). La valeur n'est pas servie, la raison l'est.
- **Quatrième trimestre : `null`.** Aucun 10-Q ne le porte, et « année −
  neuf mois » ne concorde qu'à 89,28 % avec son témoin 10-K (C3, seuil 95 %) :
  l'année et le neuf-mois ne sont pas toujours du même millésime. Donc **aucun
  TTM** ne se somme ici.
- **Recoupé par le neuf-mois, refusé à l'échelle.** Un 10-Q strict peut être
  saisi en milliers (CIK 2186, T1 2023 : 18 721 contre 18 996 000 au trimestre
  suivant) ; 50 émetteurs sur 5 922 (0,84 %). Q1, Q2 et Q3 se recoupent par
  le neuf-mois de même début : un triplet dont un trimestre est à une échelle
  de mille du reste impliqué fait RETIRER ses trois trimestres, nommés avec
  leur valeur déposée, jamais divisés. Un triplet simplement divergent (3,9 %
  des triplets, C2) reste servi, marqué.
- **Coalescé par trimestre**, comme l'annuel : le premier tag de la chaîne qui
  porte une fin de trimestre la garde. La règle « un seul tag par concept »
  laissait MSFT, JNJ, HD, NUE, NEE et JPM sur `Revenues`, muet depuis
  2010-2014 ; coalescé, 162 paires concordantes sur 168 (96,4 %).

Le chiffre d'affaires 10-Q n'est pas « le » chiffre d'affaires de Yahoo pour
les pétrolières (EOG, XOM : autres revenus compris), les banques (JPM) et les
services publics (NEE) : le tag est servi par point pour qu'on le voie.

Cinq concepts, ceux que R2-0b a appariés. Les investissements (`capex`) n'y
sont pas : le tag 10-Q et la ligne Yahoo ne couvrent pas le même périmètre
(logiciel capitalisé, puits seuls), l'accord n'a donc jamais été mesuré.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from app.services import xbrl_facts

#: Concepts appariés par R2-0b (§3), dans l'ordre de `xbrl_facts.CONCEPTS`.
QUARTER_CONCEPTS: tuple[str, ...] = (
    "revenues",
    "net_income",
    "operating_income",
    "pretax_income",
    "operating_cash_flow",
)

STRICT_FORMS = frozenset({"10-Q", "10-Q/A"})
#: Durées en jours (R2-0 §2) ; six et neuf mois descendent à 24 et 36 semaines
#: (PepsiCo, Domino's : 167 et 251 jours, D235).
QUARTER = (80, 100)
LONG_QUARTER = (111, 111)
HALF = (160, 200)
NINE = (245, 285)
YEAR = (xbrl_facts._ANNUAL_MIN_DAYS, xbrl_facts._ANNUAL_MAX_DAYS)
#: Deux dates « de même jour » : 3 jours au plus (exercices de 52/53 semaines).
SAME_DAY = 3
#: Concordance : 1 % du plus grand, ou 1 unité.
REL_TOL = 0.01
ABS_TOL = 1.0
#: Échelle de mille, dans les deux sens.
SCALE_BANDS = ((900.0, 1100.0), (1 / 1100.0, 1 / 900.0))

REPORTED = "reported"
# Raisons d'un trimestre sans valeur servie.
SCALE_REFUSED = "scale_refused"
DERIVED_NOT_VALIDATED = "derived_ytd_not_validated"
FOURTH_QUARTER = "fourth_quarter_not_computed"

# Recoupement d'un trimestre par son neuf-mois.
CHECK_CONCORDANT = "concordant"
CHECK_DIVERGENT = "divergent"
CHECK_SCALE = "scale"


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


def _d(value: str) -> date:
    return date.fromisoformat(str(value)[:10])


def _days(row: dict[str, Any]) -> int | None:
    try:
        return (_d(row["end"]) - _d(row["start"])).days
    except (KeyError, TypeError, ValueError):
        return None


def _in(n: int | None, band: tuple[int, int]) -> bool:
    return n is not None and band[0] <= n <= band[1]


def _near(a: str, b: str) -> bool:
    return abs((_d(a) - _d(b)).days) <= SAME_DAY


def _follows(prev_end: str, start: str) -> bool:
    """Contigu : `start` suit `prev_end` de 0 à 3 jours."""
    return 0 <= (_d(start) - _d(prev_end)).days <= SAME_DAY


def concordant(a: float, b: float) -> bool:
    diff = abs(a - b)
    return diff <= ABS_TOL or diff <= REL_TOL * max(abs(a), abs(b))


def at_scale(a: float, b: float) -> bool:
    if a == 0 or b == 0:
        return False
    ratio = abs(a / b)
    return any(lo <= ratio <= hi for lo, hi in SCALE_BANDS)


def _form(row: dict[str, Any]) -> str:
    return str(row.get("form") or "").strip().upper()


def _usd_rows(facts: dict[str, Any] | None, tag: str) -> list[dict[str, Any]]:
    """Faits USD d'un tag us-gaap qui ont des bornes et une valeur numérique."""
    node = (xbrl_facts._facts_of(facts).get(xbrl_facts.USGAAP) or {}).get(tag) or {}
    out = []
    for row in (node.get("units") or {}).get("USD") or ():
        if not isinstance(row, dict) or not row.get("start") or not row.get("end"):
            continue
        val = row.get("val")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        if _days(row) is None:
            continue
        out.append(row)
    return out


def _dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Par (start, end), le dépôt le plus récent (`filed`, puis `accn`).

    Filtrer d'abord, dédupliquer ensuite, comme `xbrl_facts.series_for_tag` :
    un 10-Q/A plus récent remplace le 10-Q qu'il corrige.
    """
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row["start"])[:10], str(row["end"])[:10])
        cur = out.get(key)
        if cur is None or (str(row.get("filed")), str(row.get("accn"))) > (
            str(cur.get("filed")), str(cur.get("accn"))
        ):
            out[key] = row
    return list(out.values())


def _strict(rows: list[dict[str, Any]], band: tuple[int, int]) -> list[dict[str, Any]]:
    return _dedupe([r for r in rows if _form(r) in STRICT_FORMS and _in(_days(r), band)])


# ---------------------------------------------------------------------------
# Un tag
# ---------------------------------------------------------------------------


def _long_quarters(
    rows: list[dict[str, Any]], quarters: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Premiers trimestres de 16 semaines, au lendemain d'un exercice déposé.

    À fin égale, un trimestre court garde sa place.
    """
    taken = {str(q["end"])[:10] for q in quarters}
    closes = [str(y["end"])[:10] for y in _fiscal_years(rows)]
    return [
        r for r in _strict(rows, LONG_QUARTER)
        if str(r["end"])[:10] not in taken
        and any(_follows(close, r["start"]) for close in closes)
    ]


def _nine_month_checks(
    quarters: list[dict[str, Any]], nines: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Par fin de trimestre, le recoupement de son triplet par le neuf-mois.

    Triplet : Q1 de même début que le neuf-mois, Q2 et Q3 contigus, Q3 de même
    fin. `scale` dès qu'un trimestre est à une échelle de mille de « neuf mois
    moins les deux autres ».
    """
    ordered = sorted(quarters, key=lambda r: str(r["start"]))
    out: dict[str, dict[str, Any]] = {}
    for nine in nines:
        q1 = next((q for q in ordered if _near(q["start"], nine["start"])), None)
        q2 = q1 and next((q for q in ordered if _follows(q1["end"], q["start"])), None)
        q3 = q2 and next((q for q in ordered if _follows(q2["end"], q["start"])), None)
        if not q3 or not _near(q3["end"], nine["end"]):
            continue
        vals = [float(q["val"]) for q in (q1, q2, q3)]
        n = float(nine["val"])
        status = CHECK_CONCORDANT if concordant(sum(vals), n) else CHECK_DIVERGENT
        for i in range(3):
            implied = n - sum(v for j, v in enumerate(vals) if j != i)
            if at_scale(vals[i], implied):
                status = CHECK_SCALE
                break
        check = {
            "status": status,
            "nine_months_end": str(nine["end"])[:10],
            "nine_months_value": n,
            "quarters_sum": sum(vals),
        }
        for q in (q1, q2, q3):
            out[str(q["end"])[:10]] = check
    return out


def _tag_quarters(rows: list[dict[str, Any]], tag: str) -> dict[str, dict[str, Any]]:
    """Par fin de trimestre, ce qu'UN tag en dit : déclaré, refusé, ou dérivable."""
    quarters = _strict(rows, QUARTER)
    quarters += _long_quarters(rows, quarters)
    halves = _strict(rows, HALF)
    nines = _strict(rows, NINE)
    checks = _nine_month_checks(quarters, nines)
    out: dict[str, dict[str, Any]] = {}
    for row in quarters:
        end = str(row["end"])[:10]
        check = checks.get(end)
        point = {
            "end": end,
            "start": str(row["start"])[:10],
            "days": _days(row) + 1,  # bornes comprises : 84, 91, 112
            "long_quarter": _in(_days(row), LONG_QUARTER),
            "tag": tag,
            "form": row.get("form"),
            "filed": row.get("filed"),
            "accn": row.get("accn"),
        }
        if check and check["status"] == CHECK_SCALE:
            point.update(value=None, reason=SCALE_REFUSED, value_filed=float(row["val"]),
                         nine_month_check=check)
        else:
            point.update(value=float(row["val"]), mode=REPORTED,
                         nine_month_check=check)
        out[end] = point
    # Un trimestre sans fait direct mais qu'une différence de cumuls donnerait :
    # nommé, jamais calculé (A2 non tranché).
    cumuls = quarters + halves + nines
    for longer in cumuls:
        end = str(longer["end"])[:10]
        if end in out:
            continue
        for shorter in cumuls:
            if shorter is longer or not _near(shorter["start"], longer["start"]):
                continue
            if _in((_d(longer["end"]) - _d(shorter["end"])).days, QUARTER):
                out[end] = {
                    "end": end,
                    "start": str(shorter["end"])[:10],
                    "tag": tag,
                    "value": None,
                    "reason": DERIVED_NOT_VALIDATED,
                }
                break
    return out


def _fiscal_years(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Exercices déposés dans un rapport annuel : ils situent les quatrièmes trimestres."""
    return _dedupe([
        r for r in rows
        if _form(r) in xbrl_facts.ANNUAL_REPORT_FORMS and _in(_days(r), YEAR)
    ])


# ---------------------------------------------------------------------------
# Un concept, un émetteur
# ---------------------------------------------------------------------------


def build_quarters(facts: dict[str, Any] | None, concept: str) -> list[dict[str, Any]]:
    """Trimestres d'un concept, coalescés sur sa chaîne us-gaap, le plus récent d'abord.

    Le premier tag qui dit quelque chose d'une fin de trimestre la garde — y
    compris pour la REFUSER : un trimestre retiré pour échelle n'est jamais
    comblé par un tag moins prioritaire, qui mesure un autre poste.

    Les quatrièmes trimestres sont nommés seulement dans les exercices dont un
    trimestre est servi : un trou au milieu de la série se voit, un exercice
    entier sans 10-Q n'ajoute rien.
    """
    merged: dict[str, dict[str, Any]] = {}
    years: list[dict[str, Any]] = []
    for tag in xbrl_facts.CONCEPTS[concept].usgaap:
        rows = _usd_rows(facts, tag)
        if not rows:
            continue
        for end, point in _tag_quarters(rows, tag).items():
            merged.setdefault(end, point)
        years.extend(_fiscal_years(rows))
    served = [p["end"] for p in merged.values() if p.get("value") is not None]
    for year in years:
        end = str(year["end"])[:10]
        if any(_near(end, e) for e in merged):
            continue
        start = str(year["start"])[:10]
        if not any(start <= e < end for e in served):
            continue
        merged[end] = {"end": end, "start": None, "value": None, "reason": FOURTH_QUARTER}
    return [merged[e] for e in sorted(merged, reverse=True)]


def _tenq_currency(facts: dict[str, Any] | None) -> str | None:
    """Devise la plus fréquente des faits monétaires us-gaap déposés en 10-Q."""
    counts: Counter[str] = Counter()
    for node in (xbrl_facts._facts_of(facts).get(xbrl_facts.USGAAP) or {}).values():
        for unit, rows in ((node or {}).get("units") or {}).items():
            if xbrl_facts._shape_of_unit(unit) != xbrl_facts.MONETARY:
                continue
            counts[unit] += sum(1 for r in rows or () if _form(r) in STRICT_FORMS)
    return xbrl_facts._most_common(+counts, ("USD",))


def extract_quarters(facts: dict[str, Any] | None) -> dict[str, Any]:
    """Les trimestres 10-Q des cinq concepts appariés, avec leurs comptes.

    Un émetteur qui ne publie pas en us-gaap et en USD ne dépose pas de 10-Q
    lisible ici (les privés étrangers déposent des 6-K, hors filtre) : rien
    n'est servi, et la raison le dit.

    La devise se lit d'abord sur le dernier rapport annuel, comme l'annuel ;
    sans rapport annuel, sur les 10-Q. Mesuré sur le panel de R2-0b : le CIK
    0002115436 (« ExxonMobil Holdings Corporation ») ne porte encore que des
    10-Q, `profile` y rend une devise inconnue, et ses 12 trimestres déclarés
    auraient été tus.
    """
    taxonomy, currency = xbrl_facts.profile(facts)
    if taxonomy == xbrl_facts.USGAAP and currency is None:
        currency = _tenq_currency(facts)
    payload = facts if isinstance(facts, dict) else {}
    head = {
        "entity_name": payload.get("entityName"),
        "cik": str(payload.get("cik") or "").zfill(10) or None,
        "taxonomy": taxonomy,
        "currency": currency,
    }
    if taxonomy != xbrl_facts.USGAAP or currency != "USD":
        return {**head, "available": False, "reason": "not_us_gaap_usd", "concepts": {}}
    concepts: dict[str, Any] = {}
    for name in QUARTER_CONCEPTS:
        quarters = build_quarters(facts, name)
        concepts[name] = {"unit": "USD", "quarters": quarters, "counts": _counts(quarters)}
    return {**head, "available": True, "concepts": concepts}


def _counts(quarters: list[dict[str, Any]]) -> dict[str, int]:
    return {
        REPORTED: sum(1 for p in quarters if p.get("mode") == REPORTED),
        SCALE_REFUSED: sum(1 for p in quarters if p.get("reason") == SCALE_REFUSED),
        DERIVED_NOT_VALIDATED: sum(
            1 for p in quarters if p.get("reason") == DERIVED_NOT_VALIDATED),
        FOURTH_QUARTER: sum(1 for p in quarters if p.get("reason") == FOURTH_QUARTER),
    }


# ---------------------------------------------------------------------------
# Deux entités pour un ticker (R2-2)
# ---------------------------------------------------------------------------

#: Colonne ajoutée à chaque point d'un témoin FUSIONNÉ, comme l'index des dépôts.
ROW_CIK_COLUMN = "cik"
OVERLAP_CONTRADICTED = "overlap_contradicted"


def _provenance(payload: dict[str, Any], merged: bool) -> dict[str, Any]:
    return {
        "cik": payload.get("cik"),
        "entity_name": payload.get("entity_name"),
        "origin": "company_tickers_json",
        "substituted": False,
        "merged": merged,
    }


def not_merged(payload: dict[str, Any]) -> dict[str, Any]:
    """Le cas normal : « pas de fusion » est une information, pas une absence."""
    return {**payload, "cik_source": _provenance(payload, False)}


def merge_reporting_entity(
    table: dict[str, Any], reporting: dict[str, Any], resolution: dict[str, Any]
) -> dict[str, Any]:
    """Le témoin du CIK de la table, complété par celui de l'entité qui dépose.

    Pour les tickers dont le CIK de `company_tickers.json` ne porte aucun
    rapport annuel et que `cik_resolution` rattache à un autre CIK. Mesuré sur
    XOM (archive du 2026-11-23) : le CIK de la table (2115436, la holding)
    dépose les 10-Q depuis juin 2026, comparatifs compris ; l'ancien (34088)
    porte 37 fins de trimestre de 2017 à mars 2026. Les deux trimestres communs
    concordent au dollar près. Servir l'un tairait l'historique, servir l'autre
    tairait les deux derniers trimestres.

    Le CIK de la table garde chaque fin qu'il porte ; l'autre ne fait que
    combler. **Un seul trimestre commun qui se contredit, et rien n'est
    fusionné** : la règle de la résolution porte sur les rapports annuels, et
    ce recoupement-ci est le seul qui porte sur les trimestres servis.
    """
    compared = agreeing = 0
    for name, block in (table.get("concepts") or {}).items():
        theirs = ((reporting.get("concepts") or {}).get(name) or {}).get("quarters") or ()
        for mine in block["quarters"]:
            if mine.get("value") is None:
                continue
            for other in theirs:
                if other.get("value") is not None and _near(mine["end"], other["end"]):
                    compared += 1
                    agreeing += concordant(mine["value"], other["value"])
                    break
    overlap = {
        "quarters_compared": compared,
        "agreeing": agreeing,
        "contradicted": compared - agreeing,
    }
    provenance = {
        **_provenance(table, True),
        "reporting_cik": reporting.get("cik"),
        "reporting_entity_name": reporting.get("entity_name"),
        "overlap": overlap,
        "row_columns": [ROW_CIK_COLUMN],
        "evidence": dict(resolution.get("evidence") or {}),
    }
    if compared != agreeing:
        return {**table, "cik_source": {
            **provenance, "merged": False, "not_merged_reason": OVERLAP_CONTRADICTED,
            "row_columns": []}}

    head = table if table.get("available") else reporting
    concepts: dict[str, Any] = {}
    for name in QUARTER_CONCEPTS if head.get("available") else ():
        points: list[dict[str, Any]] = []
        for source in (table, reporting):
            block = (source.get("concepts") or {}).get(name) or {}
            for p in block.get("quarters") or ():
                if not any(_near(p["end"], q["end"]) for q in points):
                    points.append({**p, ROW_CIK_COLUMN: source.get("cik")})
        points.sort(key=lambda p: p["end"], reverse=True)
        concepts[name] = {"unit": "USD", "quarters": points, "counts": _counts(points)}
    # La tête (taxonomie, devise, disponibilité, raison) vient d'UNE entité :
    # celle de la table si elle est lisible. Recopier `**table` laisserait son
    # `not_us_gaap_usd` sur un témoin que l'autre entité a rempli.
    merged = {k: table.get(k) for k in ("entity_name", "cik")}
    merged.update({k: v for k, v in head.items() if k not in ("entity_name", "cik")})
    return {**merged, "concepts": concepts, "cik_source": provenance}


def limit_depth(payload: dict[str, Any], depth: int) -> dict[str, Any]:
    """Les `depth` fins de trimestre les plus récentes de chaque concept.

    Copie : le jeu caché reste entier. `counts` se recompte sur la fenêtre
    servie, `quarter_ends_available` dit ce que la coupe a laissé derrière.
    """
    concepts = {}
    for name, block in (payload.get("concepts") or {}).items():
        served = block["quarters"][:depth]
        concepts[name] = {
            **block,
            "quarters": served,
            "counts": _counts(served),
            "quarter_ends_available": len(block["quarters"]),
        }
    return {**payload, "depth": depth, "concepts": concepts}
