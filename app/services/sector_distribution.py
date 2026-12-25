"""La vue SECTEUR des cadres SEC — comparer des secteurs, pas situer un titre.

Ce que ce module ajoute à `/relative-valuation`
----------------------------------------------
`/ticker/{s}/relative-valuation` répond « où se situe CE titre dans SON
secteur » : il lit une distribution sectorielle et n'en rend qu'un percentile,
celui de l'émetteur demandé. Le reste de la distribution — les quartiles des
dix autres secteurs, les effectifs, la dispersion — est calculé, caché, et
jeté à la sortie.

Ce module sert **la distribution elle-même, pour tous les secteurs à la fois**.
C'est le sens inverse : on ne part plus d'un titre qu'on détient, on part d'un
indicateur et on regarde quel secteur se distingue. C'est la moitié de la
chaîne de découverte que le dépôt ne servait pas.

**Rien n'est recalculé.** `relative_value._sector_distributions` construit déjà
exactement ce payload, le réduit et le cache sept jours sous
`sector_frames:V1:{année}` — une clé **sans symbole**, précisément parce qu'un
cadre sert tous les émetteurs de tous les secteurs. On l'appelle, on le
présente. Écrire une seconde extraction ferait diverger les deux vues sans
qu'aucun test ne casse — c'est la leçon des chaînes de sources
d'`earnings_routes`, et celle de `/peers` appelée plutôt que réimplémentée.

Les quantiles sont ceux de `relative_valuation._quantile`, IMPORTÉS et non
recopiés : interpolation linéaire sur `n−1`, la définition de
`numpy.percentile`. Deux définitions de quartile dans le dépôt donneraient
deux médianes différentes pour la même distribution.

TROIS LIMITES, TOUTES HÉRITÉES DES CADRES ET TOUTES SERVIES
------------------------------------------------------------
1. **`us-gaap` SEULEMENT.** `ifrs-full/Assets` et `ifrs-full/ProfitLoss`
   rendent 404 dans `frames`, en USD comme en EUR, GBP et JPY (mesuré dans
   `docs/phase0/relative-valuation.md`). Ce n'est pas un trou de couverture,
   c'est l'absence de la taxonomie dans l'index. Un secteur dont les gros
   émetteurs déposent en IFRS est donc décrit par ses seuls déposants
   us-gaap — et `taxonomy` le dit dans chaque réponse.
2. **AUCUN COURS.** Les trois métriques servies sont sans prix. Un P/E médian
   par secteur demanderait une capitalisation pour ~6 000 sociétés : mesuré
   hors budget, pas jugé inutile. La conséquence pratique : ce bloc décrit ce
   que les sociétés d'un secteur FONT de leur trésorerie, pas ce qu'elles
   coûtent. `/markets/valuation-history` répond à la question du prix, mais au
   niveau du marché entier, pas du secteur.
3. **Le secteur vient d'`universe`, pas de la SEC.** `frames` ne porte pas de
   code SIC. Le rattachement mesuré est de **4 874 CIK sur 6 265 (77,8 %)**, et
   `issuers_with_sector` est servi : les 22 % non rattachés ne sont pas répartis
   au prorata, ils sont absents.

ET UNE QUATRIÈME, PROPRE À CETTE VUE
------------------------------------
**Un exercice en cours n'est PAS comparable à un exercice clos, et le comparer
est le piège naturel de cette route.** Un cadre annuel se remplit pendant un
an : au 2026-09-18, `CY2025` comptait 5 655 sociétés contre 6 056 pour
`CY2024`. Les 400 manquantes ne sont pas un échantillon au hasard — ce sont
celles qui déposent tard. Chaque secteur porte donc son `n` par métrique, le
payload porte `issuers_in_frames`, et `frame_completeness` compare l'effectif
de l'année demandée à celui de l'année précédente. Aucun de ces trois
chiffres n'est un verdict ; ils existent pour qu'un écart entre deux secteurs
ne se lise pas quand c'est un écart entre deux taux de dépôt.

AUCUN VERDICT
-------------
Une médiane sectorielle est une coordonnée. Ni « secteur attractif », ni
« sous-valorisé », ni « à surpondérer » : le payload sert des nombres, des
effectifs et des définitions, et un test verrouille l'absence de ce
vocabulaire.
"""

from __future__ import annotations

from typing import Any

from app.services.relative_valuation import (
    SECTOR_METRIC_DEFINITIONS,
    _quantile,
)

METRIC_KEYS: tuple[str, ...] = tuple(SECTOR_METRIC_DEFINITIONS)

# Même seuil que `/relative-valuation`, et pour la même raison : en dessous de
# vingt sociétés, un quartile décrit un échantillon, pas un secteur. Importer
# le nombre plutôt que le réécrire n'était pas possible — il est inline dans
# `sector_comparison` — mais un test vérifie que les deux vues refusent la
# même distribution.
MIN_ISSUERS = 20


def describe_distribution(values: list[float]) -> dict[str, Any]:
    """Une distribution → ses coordonnées. Jamais un jugement.

    En dessous de `MIN_ISSUERS`, `n` et les bornes restent servis mais les
    quartiles sont `null` avec leur raison : refuser en silence laisserait
    croire que le secteur n'existe pas, alors qu'il est seulement peu couvert
    par `us-gaap`.
    """
    n = len(values)
    if n == 0:
        return {
            "n": 0, "min": None, "max": None, "median": None,
            "q1": None, "q3": None, "iqr": None,
            "reason": "no_issuer_in_frame",
        }
    ordered = sorted(values)
    if n < MIN_ISSUERS:
        return {
            "n": n, "min": ordered[0], "max": ordered[-1],
            "median": None, "q1": None, "q3": None, "iqr": None,
            "reason": "fewer_than_twenty_sector_issuers",
        }
    q1 = _quantile(ordered, 0.25)
    q3 = _quantile(ordered, 0.75)
    return {
        "n": n,
        "min": ordered[0],
        "max": ordered[-1],
        "median": _quantile(ordered, 0.5),
        "q1": q1,
        "q3": q3,
        # L'écart interquartile plutôt que l'écart-type : ces distributions ont
        # des queues extrêmes réelles (un taux de distribution sur un résultat
        # net quasi nul), et un écart-type y mesurerait surtout l'extrême.
        "iqr": (q3 - q1) if (q1 is not None and q3 is not None) else None,
        "reason": None,
    }


def build_sector_view(
    payload: dict[str, Any],
    metric: str,
    previous_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Les distributions d'UN indicateur pour TOUS les secteurs d'un exercice.

    `payload` est celui que `relative_value._sector_distributions` cache. Les
    secteurs sont ordonnés par médiane décroissante, ceux dont la médiane est
    refusée (effectif insuffisant) rejetés en fin de liste : un classement qui
    mêlerait des secteurs mesurés et des secteurs non mesurables laisserait
    lire un rang là où il n'y a pas de mesure.
    """
    by_sector = (payload or {}).get("sectors") or {}
    rows: list[dict[str, Any]] = []
    for sector, metrics in sorted(by_sector.items()):
        values = (metrics or {}).get(metric) or []
        row = describe_distribution(list(values))
        row["sector"] = sector
        rows.append(row)

    rows.sort(
        key=lambda r: (r["median"] is None, -(r["median"] or 0), r["sector"])
    )

    served = [r for r in rows if r["reason"] is None]
    covered = sum(r["n"] for r in rows)

    completeness: dict[str, Any] = {
        "issuers_in_frames": payload.get("issuers_in_frames"),
        "issuers_with_sector": payload.get("issuers_with_sector"),
        "issuers_in_this_metric": covered,
        "previous_year_issuers_in_frames": None,
        "ratio_vs_previous_year": None,
        "note": (
            "Un cadre annuel se remplit pendant un an : l'exercice le plus "
            "recent est toujours incomplet, et les emetteurs manquants sont "
            "ceux qui deposent tard, pas un echantillon au hasard."
        ),
    }
    if previous_payload:
        before = previous_payload.get("issuers_in_frames")
        now = payload.get("issuers_in_frames")
        completeness["previous_year_issuers_in_frames"] = before
        if before and now:
            completeness["ratio_vs_previous_year"] = round(now / before, 4)

    return {
        "metric": metric,
        "definition": SECTOR_METRIC_DEFINITIONS.get(metric),
        "year": payload.get("year"),
        "taxonomy": payload.get("taxonomy"),
        "period_annual": payload.get("period_annual"),
        "period_instant": payload.get("period_instant"),
        "frames_requested": payload.get("frames_requested"),
        "sectors": rows,
        "n_sectors": len(rows),
        "n_sectors_with_median": len(served),
        "frame_completeness": completeness,
        "limitations": {
            "taxonomy": "us-gaap uniquement : `frames` ne contient pas `ifrs-full`",
            "prices": "aucun cours dans `frames` : aucune metrique de valorisation",
            "sector_source": "secteur lu dans `universe` par CIK -> ticker, pas dans la SEC",
        },
    }


def build_all_metrics_view(
    payload: dict[str, Any], previous_payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Les trois indicateurs d'un coup, même exercice, même cadre."""
    return {
        "year": payload.get("year"),
        "taxonomy": payload.get("taxonomy"),
        # D278 : le même bloc que la fiche titre, pour que les deux écrans
        # lisent la même limite — un caveat servi d'un seul côté serait pire
        # qu'aucun, le lecteur de l'autre écran se croyant mieux loti.
        "shares_change_population": payload.get("shares_change_population"),
        "metrics": {
            metric: build_sector_view(payload, metric, previous_payload)
            for metric in METRIC_KEYS
        },
    }
