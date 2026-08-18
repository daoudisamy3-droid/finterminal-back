"""Extraction de séries annuelles depuis les companyfacts XBRL de la SEC.

Logique PURE stdlib : chaînage de tags, déduplication, filtre de période,
garde-fou d'unités. Aucun réseau — le fetch vit dans `app/services/edgar.py`.

Remplace le XBRL brut que `/fundamentals/long` servait tel quel (3,5 Mo sur
EOG) par des séries exploitables (~30 Ko).

Profondeur réelle
-----------------
XBRL n'est obligatoire que depuis 2009 ; les premières années n'existent que
comme comparatifs dans les premiers dépôts. Le plafond mesuré est **2006-2025**,
soit une vingtaine d'exercices. Jamais 30 ans.

Le champ `fy` est un piège
--------------------------
Il porte l'exercice **du dépôt**, pas de la donnée : la première ligne d'Apple
couvre 2006-10-01 → 2007-09-29 et porte `"fy": 2009`, parce qu'elle figurait en
comparatif dans le 10-K FY2009. L'année est donc dérivée de `end`.

Filtrer sur `form == "10-K"` ne suffit pas non plus : un 10-K contient aussi
des faits trimestriels (208 lignes ~90 j chez Apple). Pour un flux, c'est la
DURÉE qui tranche (350-400 j) ; pour un instantané, l'absence de `start`.

Deux niveaux de choix, à ne pas confondre
----------------------------------------
1. **Dédup INTRA-tag, par `filed` le plus récent.** Chaque 10-K republie trois
   ans de comparatifs, et les valeurs changent en cas de retraitement : le
   résultat net Apple FY2009 est passé de 5 704 M$ (déposé 2009-10-27) à
   8 235 M$ (déposé 2010-01-25), soit **+44 %**. Prendre la première valeur, ou
   un `max`, sert un chiffre faux.

2. **Coalesce INTER-tags, par PRIORITÉ SÉMANTIQUE.** Mesuré sur un panel de 12
   émetteurs : 676 cas où deux tags d'une même chaîne déclarent la même année
   dans le même dépôt avec des valeurs différentes. Ce ne sont pas des
   retraitements mais des concepts distincts —
   `LongTermDebtNoncurrent` 85,75 Md$ contre `LongTermDebt` 96,66 Md$ chez Apple
   en 2024 (+12,7 %), ou les 80,6 M$ de `PaymentsForCapitalImprovements` contre
   254,4 M$ de `PaymentsToAcquireRealEstate` chez Prologis (×3,2). Trancher par
   `filed` ferait dépendre le chiffre servi de l'ordre d'itération d'un dict.
   L'ordre des chaînes ci-dessous est donc une hiérarchie de sens — le total
   explicite avant ses composantes — et le premier tag qui couvre une année
   gagne.

`tag_used` est exposé par point : le chaînage doit rester auditable, on voit à
quelle année la SEC a changé de tag.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

logger = logging.getLogger(__name__)

DURATION = "duration"
INSTANT = "instant"

USGAAP = "us-gaap"
IFRS = "ifrs-full"

# Bornes de durée d'un exercice annuel. Les exercices décalés (52/53 semaines
# chez Apple) tombent dedans, les semestres et trimestres non.
_ANNUAL_MIN_DAYS = 350
_ANNUAL_MAX_DAYS = 400

# (unité attendue, type de période, chaîne ordonnée par PRIORITÉ SÉMANTIQUE)
#
# Ces chaînes vivent ici en constantes plutôt que de s'appuyer sur la
# standardisation d'edgartools : son mapping `Revenue` exclut délibérément
# `RevenueFromContractWithCustomer*`, rangés sous une clé séparée. C'est correct
# pour rendre un état financier, mais ça coupe la série d'Apple en 2019. Il n'a
# par ailleurs aucune entrée pour le flux de trésorerie, le capex ni les fonds
# propres.
CONCEPTS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "revenues": ("USD", DURATION, (
        "Revenues",
        "SalesRevenueNet",
        "OperatingRevenue",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "RevenuesNetOfInterestExpense",  # banques
    )),
    "net_income": ("USD", DURATION, ("NetIncomeLoss", "ProfitLoss")),
    "assets": ("USD", INSTANT, ("Assets",)),
    # Absent chez EOG et KO : tous les émetteurs ne taguent pas le total des
    # passifs. Série vide + missing_concepts, jamais un total reconstitué.
    "liabilities": ("USD", INSTANT, ("Liabilities",)),
    "stockholders_equity": ("USD", INSTANT, (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    )),
    "cash_and_equivalents": ("USD", INSTANT, (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndDueFromBanks",  # banques
    )),
    "shares_outstanding_basic": ("shares", DURATION, (
        "WeightedAverageNumberOfSharesOutstandingBasic",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    )),
    # Pas de repli sur le résultat AVANT IMPÔT : il donnerait 12/12 de
    # couverture au prix d'un chiffre voisin mais faux (Apple 2012 : 55 241 M$
    # d'opérationnel contre 55 763 M$ d'avant-impôt). Les banques n'ont pas de
    # résultat opérationnel au sens GAAP — null honnête.
    "operating_income": ("USD", DURATION, ("OperatingIncomeLoss",)),
    # 4 émetteurs sur 12 seulement : financières, REIT et énergie ne publient
    # pas de marge brute. Conservé là où il existe (19 ans chez AAPL/MSFT/KO).
    "gross_profit": ("USD", DURATION, ("GrossProfit",)),
    "operating_cash_flow": ("USD", DURATION, (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    )),
    # Pas de tags REIT (`PaymentsForCapitalImprovements`,
    # `PaymentsToAcquireRealEstate`) : entretien et acquisitions sont deux
    # notions différentes, les mélanger donnait un facteur 3,2 sur Prologis.
    "capex": ("USD", DURATION, (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquireOilAndGasProperty",  # énergie
    )),
    "long_term_debt": ("USD", INSTANT, (
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermBorrowings",
    )),
    # Actif et passif courants : ajoutés pour le `current_ratio` du screener
    # bulk, et servis du même coup par `/fundamentals/long`.
    #
    # Couverture mesurée sur 200 émetteurs du bulk : **60,5 % chacun, et
    # exactement le même ensemble d'émetteurs**. L'absence est SÉMANTIQUE, pas
    # accidentelle : banques, assureurs et sociétés d'investissement publient
    # un bilan NON CLASSÉ, où la distinction courant / non courant n'existe
    # pas. Il n'y a donc rien à reconstituer — série vide, `missing_concepts`,
    # et `current_ratio` à null chez eux. Ne pas chaîner de tags de repli ici :
    # additionner des sous-postes donnerait un total qui n'est pas celui que
    # l'émetteur a choisi de ne pas publier.
    "assets_current": ("USD", INSTANT, ("AssetsCurrent",)),
    "liabilities_current": ("USD", INSTANT, ("LiabilitiesCurrent",)),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _to_float(value: Any) -> float | None:
    """Decimal en interne, float en sortie JSON."""
    if value is None:
        return None
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _is_annual_duration(row: dict[str, Any]) -> bool:
    start = row.get("start")
    end = row.get("end")
    if not start or not end:
        return False
    try:
        span = (date.fromisoformat(end) - date.fromisoformat(start)).days
    except (ValueError, TypeError):
        return False
    return _ANNUAL_MIN_DAYS <= span <= _ANNUAL_MAX_DAYS


def _is_annual_instant(row: dict[str, Any]) -> bool:
    # Un instantané n'a pas de `start` : c'est le seul critère qui reste ici.
    #
    # Cette fonction portait aussi un `form.startswith("10-K")`, destiné à
    # écarter les quatre points trimestriels d'un 10-Q. `_is_annual_report`
    # s'en charge désormais, en amont et pour TOUS les concepts — et il le fait
    # mieux : le `startswith` excluait aussi les 20-F et 40-F, si bien que les
    # émetteurs privés étrangers et canadiens n'avaient aucune donnée de bilan
    # (actif, capitaux propres, dette, trésorerie) alors que leur compte de
    # résultat passait. Le doublon n'était pas seulement redondant, il était
    # plus restrictif que voulu.
    return not row.get("start")


def _year_of(row: dict[str, Any]) -> int | None:
    end = row.get("end")
    try:
        return int(str(end)[:4])
    except (TypeError, ValueError):
        return None


# Formulaires dont un fait annuel est recevable : les RAPPORTS FINANCIERS
# annuels, et eux seuls.
#
# Un fait XBRL peut venir de n'importe quel dépôt — proxy, 8-K, S-1, 10-Q — et
# la déduplication par `filed` le plus récent faisait gagner le dernier déposé,
# quelle qu'en soit la nature. C'est faux : un DEF 14A tague `NetIncomeLoss`
# dans sa table pay-vs-performance, avec ses propres conventions d'échelle.
#
# Cas mesuré, Black Diamond Therapeutics (CIK 1701541), exercice 2025 :
#
#   10-K     déposé 2026-03-16 → NetIncomeLoss =     22 367 000
#   DEF 14A  déposé 2026-04-29 → NetIncomeLoss = 22 367 000 000   (×1000)
#
# Le proxy, plus récent, l'emportait — et le ROE sortait à 19 933 % au lieu de
# 19,9 %. Mesuré sur 400 émetteurs : **1,04 % des points de série venaient d'un
# DEF 14A, touchant 100 émetteurs sur 400.**
#
# Le filtre coûte 0,15 % des couples année-concept (69 sur 46 561, 20 émetteurs
# sur 400) — des années dont un 8-K ou un S-1 était l'unique source. Perdre
# 0,15 % de données honnêtes pour supprimer des valeurs fausses chez un quart
# des émetteurs est le bon échange.
#
# Ne PAS élargir cet ensemble sans mesurer : chaque forme ajoutée rouvre la
# porte à une convention d'échelle différente.
ANNUAL_REPORT_FORMS: frozenset[str] = frozenset(
    {
        "10-K", "10-K/A", "10-KT", "10-KT/A",  # émetteurs domestiques
        "20-F", "20-F/A",                       # émetteurs privés étrangers
        "40-F", "40-F/A",                       # régime canadien (MJDS)
    }
)


def _is_annual_report(row: dict[str, Any]) -> bool:
    """Vrai si le fait provient d'un rapport financier annuel."""
    return str(row.get("form") or "").strip().upper() in ANNUAL_REPORT_FORMS


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def series_for_tag(
    gaap: dict[str, Any], tag: str, period_type: str, expected_unit: str
) -> tuple[dict[int, dict[str, Any]], int]:
    """Série annuelle d'UN tag, dédupliquée par `filed` le plus récent.

    Deux filtres AVANT la déduplication, et l'ordre compte : on restreint
    d'abord aux rapports financiers annuels (`ANNUAL_REPORT_FORMS`), puis on
    garde le dépôt le plus récent PARMI EUX. Dédupliquer d'abord laisserait un
    proxy plus récent écraser le 10-K qu'il commente.

    Retourne (série par année, nombre de points écartés par le garde-fou
    d'unités). Le garde-fou n'a jamais mordu sur le panel de mesure, mais un
    émetteur hors panel peut taguer un `USD/shares` sous un concept monétaire —
    et un écart silencieux serait une omission silencieuse, d'où le compteur.
    """
    node = gaap.get(tag)
    if not node:
        return {}, 0

    best: dict[int, dict[str, Any]] = {}
    mismatched = 0
    for unit, rows in (node.get("units") or {}).items():
        if unit != expected_unit:
            mismatched += len(rows or ())
            continue
        for row in rows or ():
            if not _is_annual_report(row):
                continue
            keep = (
                _is_annual_duration(row)
                if period_type == DURATION
                else _is_annual_instant(row)
            )
            if not keep:
                continue
            year = _year_of(row)
            value = _to_float(row.get("val"))
            filed = row.get("filed")
            if year is None or value is None or not filed:
                continue
            previous = best.get(year)
            if previous is None or filed > previous["filed"]:
                best[year] = {
                    "year": year,
                    "value": value,
                    "end": row.get("end"),
                    "filed": filed,
                    "form": row.get("form"),
                    "tag_used": tag,
                }
    return best, mismatched


def build_concept(
    gaap: dict[str, Any], spec: tuple[str, str, tuple[str, ...]]
) -> tuple[list[dict[str, Any]], int]:
    """Série d'un concept, coalescée par priorité sémantique.

    Le premier tag de la chaîne qui couvre une année la garde : un tag moins
    prioritaire ne remplace JAMAIS un tag plus prioritaire, quelle que soit sa
    date de dépôt.
    """
    expected_unit, period_type, chain = spec
    merged: dict[int, dict[str, Any]] = {}
    mismatched = 0
    for tag in chain:
        rows, skipped = series_for_tag(gaap, tag, period_type, expected_unit)
        mismatched += skipped
        for year, row in rows.items():
            merged.setdefault(year, row)
    ordered = [merged[y] for y in sorted(merged, reverse=True)]
    return ordered, mismatched


def detect_taxonomy(facts: dict[str, Any]) -> str | None:
    """Taxonomie principale du dépôt, ou None si indéterminable."""
    available = set((facts or {}).get("facts") or {})
    if USGAAP in available:
        return USGAAP
    if IFRS in available:
        return IFRS
    return next(iter(sorted(available - {"dei"})), None)


def extract_fundamentals(facts: dict[str, Any]) -> dict[str, Any]:
    """Corps de la réponse `/fundamentals/long`, depuis un payload companyfacts.

    Ne construit pas l'enveloppe `{source, data, symbol, family}` : elle est
    posée par `_route`, comme pour les autres endpoints EDGAR.
    """
    gaap = ((facts or {}).get("facts") or {}).get(USGAAP) or {}

    concepts: dict[str, Any] = {}
    missing: list[str] = []
    mismatched_total = 0
    years: list[int] = []

    for name, spec in CONCEPTS.items():
        expected_unit, period_type, _ = spec
        series, mismatched = build_concept(gaap, spec)
        mismatched_total += mismatched
        concepts[name] = {
            "unit": expected_unit,
            "period_type": period_type,
            "series": series,
        }
        if series:
            years.extend(row["year"] for row in series)
        else:
            missing.append(name)

    return {
        "entity_name": (facts or {}).get("entityName"),
        "cik": str((facts or {}).get("cik") or "").zfill(10) or None,
        "taxonomy": detect_taxonomy(facts),
        "concepts": concepts,
        "coverage": {
            "concepts_requested": len(CONCEPTS),
            "concepts_with_data": len(CONCEPTS) - len(missing),
            "missing_concepts": missing,
            "years_min": min(years) if years else None,
            "years_max": max(years) if years else None,
            "unit_mismatched": mismatched_total,
        },
    }
