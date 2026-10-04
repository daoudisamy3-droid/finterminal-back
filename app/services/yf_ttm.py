"""Agrégat glissant (TTM) SANS la SEC — et la PREUVE de sa fenêtre.

Ce module sert `/fundamentals/ttm` : les concepts de FLUX du dépôt sur les douze
derniers mois, depuis `Ticker.ttm_income_stmt` et `Ticker.ttm_cashflow`. Il est
**pur** — il reçoit les six états déjà aplatis par `YFinanceService`
(`{libellé de ligne: {date: valeur}}`) plus `.info`, et ne fait aucun appel.

Il se branche sur le socle hors US de `yf_fundamentals` et **ne crée pas un
second chemin** : la table de libellés (`YF_LINES`), les signes (`flip`), la
relation de devise (`currency_basis`) et les unités (`unit_for`) sont REPRIS
tels quels. Un second mapping divergerait du premier au premier changement de
vocabulaire chez Yahoo.

---
CE QUE LA MESURE AUTORISE, ET CE QU'ELLE INTERDIT
`docs/phase0/ttm-non-us.md` (2026-10-04, 43 cotations + 5 non-actions)
---------------------------------------------------------------------------

**DIX-NEUF CONCEPTS, PAS TRENTE-SEPT.** Les 37 concepts du dépôt se partagent en
19 de FLUX (`period_type` `duration`) et 18 d'INSTANT (bilan). Un agrégat
glissant n'existe que pour les premiers, et `Ticker` n'expose **aucun**
`ttm_balance_sheet` (`hasattr` vaut `False`). Servir un bilan « glissant »
exigerait de choisir une date d'arrêté, donc d'inventer. Les 18 concepts de
bilan ne sont pas servis ici du tout — ils le restent par `/fundamentals/long`.

**UNE SEULE PÉRIODE, JAMAIS UNE SÉRIE.** Mesuré : 0 cotation sur 43 ne rend plus
d'une colonne. Il n'y a donc aucune profondeur à servir, et rien à comparer dans
le temps depuis ce payload.

**LE COMPTEUR DE CE PAYLOAD COMPTE DES CONCEPTS. C'EST UN TROISIÈME COMPTEUR.**
Le dépôt en porte déjà deux qui divergent et qu'on ne fusionne jamais :
`fundamentals_coverage.depth` compte des ÉTATS annuels,
`coverage.years_available` compte des exercices de SCORE. `ttm_coverage` ne
compte ni l'un ni l'autre : une fenêtre glissante n'a qu'une période. Il
n'emprunte donc aucune de leurs clés (`depth`, `years_available`, `years_min`,
`years_max` sont absentes à dessein).

**LA FENÊTRE DE DOUZE MOIS EST PROUVÉE SUR 103 CELLULES SUR 172, PAS SUR
TOUTES.** C'est le cœur de ce module. La colonne TTM de Yahoo porte une date
d'arrêté mais **ne déclare jamais la durée qu'elle couvre**. Le dépôt la vérifie
donc lui-même : il lit le RYTHME de publication dans les colonnes intermédiaires
(écart médian de 3 mois ou de 6 mois, jamais déduit du suffixe du symbole),
construit la fenêtre que l'arrêté implique, et ne la déclare prouvée que si
TOUTES ses périodes sont présentes ET que leur somme colle. Répartition mesurée
sur 43 cotations et 4 postes :

| statut de fenêtre | cellules |
|---|---|
| prouvée | 103 sur 172 |
| aucune période intermédiaire | 37 sur 172 |
| trou dans la grille | 11 sur 172 |
| poste absent du cadre TTM | 10 sur 172 |
| intérims en retard sur le TTM | 10 sur 172 |
| somme divergente | 1 sur 172 |

**TROIS OPÉRATIONS DE RECOMPOSITION, MESURÉES ET NON SUPPOSÉES.** Un flux se
SOMME. Un nombre d'actions servi par Yahoo est DÉJÀ une moyenne de période : le
sommer rend exactement quatre fois le bon chiffre, soit 75,00 % d'écart, et la
moyenne le recompose à 0,00 % (AAPL) et 0,14 % au plus (EOG), sur 13 cellules
sur 13 du panel. Un poste PAR ACTION n'est ni l'un ni l'autre : la somme des BPA
trimestriels colle sur 9 cellules sur 12 et manque sur 3, de 0,95 % à 3,12 %
(`INTC`, `SAP`, `6758.T`), parce que le nombre d'actions bouge pendant la
fenêtre. Sa fenêtre n'est donc **pas vérifiée du tout**, et le statut le dit —
revendiquer 9 sur 12 comme une preuve accuserait la source d'une approximation
qui serait la nôtre. `window.aggregation` nomme toujours l'opération retenue.

**NEUF STATUTS, ET DEUX VIDES QU'ON NE CONFOND PAS.** Un cadre intermédiaire
ABSENT (émetteur semestriel) et un cadre présent dont le POSTE manque sont deux
refus différents, et ils portent deux noms :
`no_interim_statement_available` et `concept_absent_from_interim_statement`. Le
second est rare mais réel : 4 cellules sur 669 du panel, dont une vraie
DIVERGENCE de libellé — `PETR4.SA` porte sa D&A sous
`Depreciation Amortization Depletion` dans le cadre TTM et sous
`Depreciation And Amortization` dans le trimestriel. Les sommer l'un avec
l'autre comparerait deux lignes différentes.

**LE CAS QUI JUSTIFIAIT LA CASE EST LE PLUS FAIBLE DU PANEL.** La justification
écrite était « testé sur RIO.L : fonctionne là où la SEC ne répond pas ».
L'attribut répond, c'est exact. Mais Yahoo ne sert **aucun** cadre trimestriel
pour RIO.L — l'émetteur publie par semestre — donc la fenêtre n'est vérifiable
sur **aucun** des quatre postes, et le compteur de fenêtres prouvées de RIO.L
vaut zéro. Le chiffre est servi parce que la source le sert ; la fenêtre est
NOMMÉE invérifiable parce qu'elle l'est. Sept autres cotations du panel sont dans
ce cas, toutes des émetteurs semestriels.

**UNE SEULE CELLULE SUR 172 ACCUSE LA SOURCE.** `ASML.AS` / résultat net : la
fenêtre est complète, et la somme des quatre trimestres vaut 10 638,4 M€ contre
9 813,9 servis en TTM, soit un écart de 7,75 %. Le chiffre d'affaires du même
émetteur se recompose à l'euro près. Une divergence par POSTE, pas par émetteur
— d'où un statut de fenêtre par concept et non par payload.

**LE ZÉRO N'EST JAMAIS UNE VALEUR DE REPLI.** Un concept que le cadre ne porte
pas sort à `null` avec sa raison nommée, et les deux raisons sont DISJOINTES :
`concept_absent_from_ttm_frame` (la ligne manque) et
`ttm_cashflow_frame_empty` (le cadre entier est vide alors que le compte de
résultat répond — mesuré sur 2 cotations sur 31 hors US).

**LA DEVISE EST CELLE DE PUBLICATION, ET RIEN N'EST CONVERTI.** Le cadre TTM ne
porte **aucune** devise : ni dans son index, ni dans ses colonnes, ni dans un
attribut. Elle ne peut venir que d'`info["financialCurrency"]`, le même champ
que le chemin annuel, avec **la même limite qu'on ne peut pas lever** : une
seule devise par émetteur, sans dimension par période. Le chemin XBRL du dépôt
a la même borne par une autre cause (il garde la devise du dernier rapport
annuel et JETTE les faits des autres). Ici il n'y a même pas la possibilité
d'une dimension par exercice. Elle diverge de la devise de cotation sur 15
cotations sur 42 où les deux sont connues, dont plusieurs par la seule
SOUS-UNITÉ (GBp face à GBP) — qui n'est **pas** un taux de change.

**LE TTM N'APPORTE PARFOIS RIEN DE PLUS QUE L'ANNUEL.** Quand l'exercice vient
de clore, la fenêtre glissante et l'exercice coïncident : 27 cellules sur 172,
sur 9 cotations sur 43. Ce n'est pas une faute de la source, c'est de
l'arithmétique — mais `/fundamentals/long` sert déjà ce chiffre. Chaque concept
porte donc `equals_last_annual`, pour qu'un lecteur ne croie pas tenir une
donnée plus fraîche qu'elle ne l'est.

**AUCUN RATIO, AUCUNE CROISSANCE, AUCUN VERDICT.** Ce module relaie et vérifie.
Il ne divise rien par rien.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.services.xbrl_facts import CONCEPTS, DURATION, unit_for
from app.services.yf_fundamentals import (
    CASHFLOW,
    INCOME,
    SHAPE_VERSION,
    SOURCE_KIND,
    YF_LINES,
    YF_TAXONOMY,
    currency_basis,
)

#: Les 19 concepts de FLUX, DÉRIVÉS de `CONCEPTS` et jamais recopiés : un
#: concept de flux ajouté au dépôt entre ici sans qu'on y pense, et un concept
#: d'INSTANT ne peut pas y entrer par erreur.
TTM_CONCEPTS: tuple[str, ...] = tuple(
    name for name, concept in CONCEPTS.items() if concept.period_type == DURATION
)

# --- l'OPÉRATION qui recompose la fenêtre, et elle n'est pas la même partout --
#: Somme des périodes : l'opération des flux (chiffre d'affaires, résultat,
#: trésorerie, impôt, D&A…). Mesuré exact sur ces postes ; PAS sur le BPA, cf.
#: `AGG_NOT_ADDITIVE`.
AGG_SUM = "sum"
#: MOYENNE des périodes : l'opération des nombres d'actions, qui sont déjà des
#: MOYENNES de période et non des flux. Les sommer donne exactement 4 fois le
#: bon chiffre sur un émetteur trimestriel — un écart de 75,00 % qui aurait été
#: servi sous le statut « la somme diverge », c'est-à-dire en accusant la source
#: d'une erreur qui aurait été la nôtre.
AGG_MEAN = "mean"
#: NI l'une NI l'autre : un poste PAR ACTION. Le BPA glissant est le quotient de
#: deux agrégats (résultat de la fenêtre / actions moyennes de la fenêtre), pas
#: l'agrégat d'une période. Mesuré sur le panel : la somme des BPA trimestriels
#: colle sur 9 cellules sur 12 et manque sur 3 — de 0,95 % à 3,12 % (`INTC`,
#: `SAP`, `6758.T`), parce que le nombre d'actions bouge pendant la fenêtre. Un
#: statut « la somme diverge » sur ces trois-là accuserait la source d'une
#: approximation qui serait la NÔTRE : la fenêtre d'un poste par action n'est
#: donc pas vérifiée du tout, et le payload le dit.
AGG_NOT_ADDITIVE = "not_additive"

#: L'opération par concept. Tout est une SOMME sauf les deux nombres d'actions.
#: Mesuré le 2026-10-04 (`docs/phase0/ttm-non-us.md`) :
#:
#: - `Basic Average Shares` / `Diluted Average Shares` -> MOYENNE. Écart à la
#:   moyenne : 0,00 % sur AAPL, 0,14 % au plus sur EOG. Écart à la somme :
#:   75,00 %.
#: - `Diluted EPS` -> SOMME, à 0,00 % sur AAPL comme sur EOG. Le BPA est un
#:   quotient, mais Yahoo sert bien la somme des BPA trimestriels ; la moyenne
#:   en serait à 75,00 %.
_MEAN_CONCEPTS = ("shares_outstanding_basic", "shares_outstanding_diluted")
_NOT_ADDITIVE_CONCEPTS = ("eps_diluted",)

TTM_AGGREGATION: dict[str, str] = {
    name: (
        AGG_MEAN
        if name in _MEAN_CONCEPTS
        else AGG_NOT_ADDITIVE
        if name in _NOT_ADDITIVE_CONCEPTS
        else AGG_SUM
    )
    for name in TTM_CONCEPTS
}


# --- statuts de fenêtre : NOMMÉS et DISJOINTS -------------------------------
#: La fenêtre se recompose exactement depuis les périodes intermédiaires.
WINDOW_VERIFIED = "verified_against_interim_periods"
#: La fenêtre est complète et la somme NE colle PAS. Le seul statut qui accuse
#: la source.
WINDOW_DIVERGENT = "interim_aggregate_diverges_from_ttm"
#: Aucune période intermédiaire n'est publiée : émetteur semestriel dont Yahoo
#: ne sert aucun cadre trimestriel. Invérifiable, pas faux.
WINDOW_NO_INTERIM = "no_interim_statement_available"
#: Le cadre intermédiaire EXISTE mais ne porte pas la ligne de ce concept. Ce
#: n'est PAS `WINDOW_NO_INTERIM` : le cadre est plein, c'est le poste qui manque.
#: Les deux ne se confondent pas, et la comparaison est refusée dans les deux
#: cas — mais pour des raisons qu'un lecteur doit pouvoir distinguer.
#: Mesuré sur le panel : 4 cellules sur 669, dont une vraie DIVERGENCE de
#: libellé (`PETR4.SA`, D&A) et trois absences de ligne.
WINDOW_CONCEPT_ABSENT_FROM_INTERIM = "concept_absent_from_interim_statement"
#: Le dernier intérim est ANTÉRIEUR à l'arrêté TTM : la colonne TTM est plus
#: fraîche que les états qui permettraient de la recomposer.
WINDOW_STALE = "interims_older_than_ttm_cutoff"
#: Une période de la fenêtre manque. Sommer les autres donnerait un nombre
#: plausible qui ne couvrirait pas douze mois.
WINDOW_GAP = "interim_period_missing_from_window"
#: Le rythme de publication n'est pas lisible dans les colonnes.
WINDOW_CADENCE_UNREADABLE = "interim_cadence_unreadable"
#: Le concept n'est pas vérifiable en agrégeant des périodes : c'est un poste
#: PAR ACTION, donc le quotient de deux agrégats. La valeur est servie, la
#: fenêtre n'est pas prouvée, et on ne prétend pas le contraire.
WINDOW_NOT_ADDITIVE = "concept_not_verifiable_by_period_aggregation"
#: Pas de valeur : il n'y a aucune fenêtre à qualifier.
WINDOW_NO_VALUE = "no_ttm_value_served"

WINDOW_STATUSES: tuple[str, ...] = (
    WINDOW_VERIFIED,
    WINDOW_DIVERGENT,
    WINDOW_NO_INTERIM,
    WINDOW_CONCEPT_ABSENT_FROM_INTERIM,
    WINDOW_STALE,
    WINDOW_GAP,
    WINDOW_CADENCE_UNREADABLE,
    WINDOW_NOT_ADDITIVE,
    WINDOW_NO_VALUE,
)

# --- raisons d'indisponibilité : NOMMÉES et DISJOINTES ----------------------
#: Le cadre répond mais ne porte aucun des libellés retenus pour ce concept.
UNAVAILABLE_CONCEPT_ABSENT = "concept_absent_from_ttm_frame"
#: `ttm_cashflow` est entièrement vide alors que le compte de résultat répond.
UNAVAILABLE_CASHFLOW_FRAME_EMPTY = "ttm_cashflow_frame_empty"
#: `ttm_income_stmt` est entièrement vide alors que le flux répond.
UNAVAILABLE_INCOME_FRAME_EMPTY = "ttm_income_frame_empty"

#: Tolérance RELATIVE de la réconciliation, et elle est la MÊME que celle de la
#: sonde (`scripts/measure_ttm_non_us.py`) : deux tolérances divergentes
#: feraient qu'un chiffre mesuré « prouvé » serait servi « divergent ».
TOLERANCE = 0.005

#: Tolérance en JOURS pour apparier une colonne intermédiaire à la période
#: attendue. Yahoo NORMALISE ses arrêtés en fin de mois, et un émetteur peut
#: décaler le sien de quelques jours d'un exercice à l'autre. Deux arrêtés
#: trimestriels sont séparés d'environ 91 jours : 20 jours ne crée aucune
#: ambiguïté.
DAYS_TOLERANCE = 20


def _to_float(value: Any) -> float | None:
    """Float, ou `None` — un NaN, une chaîne vide et un `None` sont un trou."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out:  # NaN
        return None
    return out


def _as_date(text: str) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _series(
    frame: dict[str, Any], labels: tuple[str, ...], flip: bool
) -> tuple[dict[str, float], str | None]:
    """`{date: valeur}` du premier libellé présent, SIGNE DÉJÀ RETOURNÉ.

    Le retournement est appliqué ici, donc partout : la valeur TTM et les
    périodes intermédiaires auxquelles on la compare sont dans la MÊME
    convention. Sans cela, tout poste de sortie de trésorerie sortirait
    « divergent » pour la seule raison du signe.
    """
    for label in labels:
        cells = frame.get(label)
        if not isinstance(cells, dict):
            continue
        kept = {
            str(when)[:10]: (-v if flip else v)
            for when, raw in cells.items()
            if (v := _to_float(raw)) is not None
        }
        if kept:
            return kept, label
    return {}, None


def _close(a: float, b: float) -> bool:
    if a == b:
        return True
    scale = max(abs(a), abs(b))
    return scale > 0 and abs(a - b) / scale <= TOLERANCE


def _cadence_months(columns: list[str]) -> int | None:
    """Rythme de publication LU dans les colonnes, jamais déduit du suffixe.

    3 (trimestriel) ou 6 (semestriel) selon l'écart MÉDIAN entre deux colonnes
    consécutives. Moins de deux colonnes -> `None`, et c'est une réponse : il
    n'y a rien avec quoi contrôler l'agrégat.
    """
    dates = sorted(d for d in (_as_date(c) for c in columns) if d is not None)
    if len(dates) < 2:
        return None
    gaps = sorted((dates[i + 1] - dates[i]).days for i in range(len(dates) - 1))
    median = gaps[len(gaps) // 2]
    if 60 <= median <= 120:
        return 3
    if 150 <= median <= 210:
        return 6
    return None


def _expected_ends(ttm_end: date, cadence: int) -> list[date]:
    """Les arrêtés que la fenêtre de douze mois doit couvrir, à reculons."""
    out = [ttm_end]
    year, month = ttm_end.year, ttm_end.month
    for _ in range(12 // cadence - 1):
        month -= cadence
        while month <= 0:
            month += 12
            year -= 1
        if month == 12:
            out.append(date(year, 12, 31))
        else:
            out.append(date(year, month + 1, 1) - timedelta(days=1))
    return out


def _empty_window(status: str, aggregation: str = AGG_SUM) -> dict[str, Any]:
    """Toujours les mêmes clés, quel que soit le statut.

    `aggregation` est servi même quand rien n'a pu être recomposé : il dit quelle
    opération AURAIT été appliquée, donc comment lire `interim_aggregate` le jour
    où il est rempli. Un consommateur n'a pas à deviner si un chiffre est une
    somme ou une moyenne.
    """
    return {
        "status": status,
        "aggregation": aggregation,
        "cadence_months": None,
        "periods_expected": None,
        "periods_used": [],
        "periods_missing": [],
        "interim_aggregate": None,
        "relative_gap": None,
        "latest_interim_end": None,
        "months_covered": None,
    }


def _window_for(
    ttm_end_text: str,
    ttm_value: float,
    interims: dict[str, float],
    *,
    interim_frame_populated: bool,
    aggregation: str,
) -> dict[str, Any]:
    """Qualifie la fenêtre de douze mois d'UN poste, depuis ses intérims.

    Rend toujours les mêmes clés : un consommateur ne doit pas avoir à savoir
    quel statut il lit pour savoir quoi lire. `months_covered` n'est rempli que
    quand la fenêtre est PROUVÉE — une fenêtre dont la somme ne colle pas ne
    démontre aucune durée, et une durée supposée vaut un chiffre inventé.

    `interim_frame_populated` sépare deux vides qui ne disent pas la même chose :
    un cadre intermédiaire ABSENT (émetteur semestriel) et un cadre présent dont
    ce POSTE manque. Sans cette distinction, le second sortirait sous le nom du
    premier, ce qui serait faux — mesuré sur 4 cellules sur 669.
    """
    # Un poste PAR ACTION n'est pas l'agrégat d'une période : aucune opération
    # sur les intérims ne le prouve, et on s'arrête avant d'essayer plutôt que
    # de servir un écart qui serait le nôtre.
    if aggregation == AGG_NOT_ADDITIVE:
        return _empty_window(WINDOW_NOT_ADDITIVE, aggregation)

    window = _empty_window(
        WINDOW_CONCEPT_ABSENT_FROM_INTERIM
        if interim_frame_populated
        else WINDOW_NO_INTERIM,
        aggregation,
    )
    ttm_end = _as_date(ttm_end_text)
    if not interims or ttm_end is None:
        return window

    dates = {k: d for k in interims if (d := _as_date(k)) is not None}
    if not dates:
        return window
    window["latest_interim_end"] = max(dates.values()).isoformat()

    cadence = _cadence_months(list(dates))
    window["cadence_months"] = cadence
    if cadence is None:
        window["status"] = WINDOW_CADENCE_UNREADABLE
        return window

    if (ttm_end - max(dates.values())).days > DAYS_TOLERANCE:
        window["status"] = WINDOW_STALE
        return window

    window["periods_expected"] = 12 // cadence
    total = 0.0
    used: list[str] = []
    missing: list[str] = []
    for wanted in _expected_ends(ttm_end, cadence):
        best_key: str | None = None
        best_gap = DAYS_TOLERANCE + 1
        for key, when in dates.items():
            gap = abs((when - wanted).days)
            if gap < best_gap:
                best_gap, best_key = gap, key
        if best_key is None:
            missing.append(wanted.isoformat())
        else:
            total += interims[best_key]
            used.append(best_key)
    window["periods_used"] = used
    window["periods_missing"] = missing
    if missing:
        window["status"] = WINDOW_GAP
        return window

    # L'OPÉRATION, et c'est elle qui décide : sommer un nombre d'actions
    # moyen rendrait 4 fois le bon chiffre et accuserait la source.
    aggregate = total / len(used) if aggregation == AGG_MEAN else total
    window["interim_aggregate"] = aggregate
    scale = max(abs(aggregate), abs(ttm_value))
    window["relative_gap"] = abs(aggregate - ttm_value) / scale if scale else 0.0
    if _close(aggregate, ttm_value):
        window["status"] = WINDOW_VERIFIED
        window["months_covered"] = cadence * (12 // cadence)
    else:
        window["status"] = WINDOW_DIVERGENT
    return window


def build_ttm(
    ttm_income: dict[str, Any] | None,
    ttm_cashflow: dict[str, Any] | None,
    quarterly_income: dict[str, Any] | None,
    quarterly_cashflow: dict[str, Any] | None,
    annual_income: dict[str, Any] | None,
    annual_cashflow: dict[str, Any] | None,
    info: dict[str, Any] | None,
) -> dict[str, Any]:
    """Payload `/fundamentals/ttm` depuis les six états de Yahoo et `.info`.

    Les quatre derniers états ne servent qu'à **prouver la fenêtre** : sans eux,
    le payload servirait un agrégat dont il ne saurait rien dire. Les quatre
    états intermédiaires et annuels sont déjà cachés sous leurs propres clés —
    les mobiliser ici ne coûte aucune requête neuve.

    Rend un payload VIDE (aucun concept servi) plutôt que de lever : c'est
    l'appelant qui décide si le vide vaut un 404, comme partout ailleurs dans le
    dépôt. Mesuré sur 5 non-actions — ETF, indice, paire de devises, crypto,
    symbole inconnu — : **5 sur 5** rendent un cadre VIDE sur les deux attributs
    TTM, et aucun ne LÈVE. La détection du ticker introuvable ne peut donc pas
    venir d'eux (un ETF et un symbole inexistant y sont indiscernables) et passe
    par `.info`. Mesure et vérification du statut HTTP :
    `docs/phase0/ttm-non-us.md`.
    """
    frames = {
        INCOME: ttm_income if isinstance(ttm_income, dict) else {},
        CASHFLOW: ttm_cashflow if isinstance(ttm_cashflow, dict) else {},
    }
    interim_frames = {
        INCOME: quarterly_income if isinstance(quarterly_income, dict) else {},
        CASHFLOW: quarterly_cashflow if isinstance(quarterly_cashflow, dict) else {},
    }
    annual_frames = {
        INCOME: annual_income if isinstance(annual_income, dict) else {},
        CASHFLOW: annual_cashflow if isinstance(annual_cashflow, dict) else {},
    }
    meta = info if isinstance(info, dict) else {}
    reporting = meta.get("financialCurrency") or None
    quote = meta.get("currency") or None

    # Un cadre entièrement vide n'est pas la même chose qu'un poste absent, et
    # les deux refus ne doivent pas se confondre dans le payload.
    empty_frame_reason = {
        INCOME: UNAVAILABLE_INCOME_FRAME_EMPTY if not frames[INCOME] else None,
        CASHFLOW: UNAVAILABLE_CASHFLOW_FRAME_EMPTY if not frames[CASHFLOW] else None,
    }

    concepts: dict[str, Any] = {}
    missing: list[str] = []
    ends: set[str] = set()
    status_counts: dict[str, int] = {}
    zeros_ambiguous: list[str] = []

    for name in TTM_CONCEPTS:
        concept = CONCEPTS[name]
        line = YF_LINES.get(name)
        block: dict[str, Any] = {
            "value": None,
            "unit": unit_for(concept.kind, reporting),
            "period_type": concept.period_type,
            "end": None,
            "tag_used": None,
            "taxonomy": YF_TAXONOMY,
            "unavailable_reason": None,
            "equals_last_annual": None,
            "last_annual_end": None,
            "window": _empty_window(WINDOW_NO_VALUE, TTM_AGGREGATION[name]),
        }
        if line is None or not line.labels:
            block["unavailable_reason"] = UNAVAILABLE_CONCEPT_ABSENT
            concepts[name] = block
            missing.append(name)
            status_counts[WINDOW_NO_VALUE] = status_counts.get(WINDOW_NO_VALUE, 0) + 1
            continue

        cells, label = _series(frames[line.statement], line.labels, line.flip)
        if not cells:
            block["unavailable_reason"] = (
                empty_frame_reason[line.statement] or UNAVAILABLE_CONCEPT_ABSENT
            )
            concepts[name] = block
            missing.append(name)
            status_counts[WINDOW_NO_VALUE] = status_counts.get(WINDOW_NO_VALUE, 0) + 1
            continue

        end = max(cells)
        value = cells[end]
        block["value"] = value
        block["end"] = end
        block["tag_used"] = label
        ends.add(end)
        if value == 0 and line.note == "zero_may_be_undisclosed":
            zeros_ambiguous.append(name)

        # La fenêtre, prouvée depuis les mêmes libellés et le même signe.
        interims, _ = _series(interim_frames[line.statement], (label,), line.flip)
        block["window"] = _window_for(
            end,
            value,
            interims,
            interim_frame_populated=bool(interim_frames[line.statement]),
            aggregation=TTM_AGGREGATION[name],
        )
        status_counts[block["window"]["status"]] = (
            status_counts.get(block["window"]["status"], 0) + 1
        )

        # Le TTM apporte-t-il quelque chose de plus que le chemin annuel ?
        annuals, _ = _series(annual_frames[line.statement], (label,), line.flip)
        if annuals:
            a_end = max(annuals)
            block["last_annual_end"] = a_end
            block["equals_last_annual"] = _close(annuals[a_end], value)
        concepts[name] = block

    verified = status_counts.get(WINDOW_VERIFIED, 0)
    with_value = len(TTM_CONCEPTS) - len(missing)

    notes: list[str] = []
    if with_value:
        notes.append(
            "La colonne TTM de la source ne déclare PAS la durée qu'elle "
            "couvre : chaque concept porte un `window.status` qui dit si la "
            "fenêtre de douze mois a pu être recomposée depuis les périodes "
            "intermédiaires publiées, ou pourquoi elle ne l'a pas pu. Un "
            "`months_covered` à `null` signifie que la durée n'est pas "
            "démontrée — pas qu'elle est fausse."
        )
    if with_value and not verified:
        notes.append(
            "Aucune fenêtre n'est vérifiable sur cette cotation : la source ne "
            "sert aucune période intermédiaire exploitable. C'est le cas des "
            "émetteurs qui publient par semestre. Les montants sont ceux de la "
            "source, et le dépôt ne peut ni les confirmer ni les contredire."
        )
    notes.append(
        "Devise de PUBLICATION, lue dans `info['financialCurrency']` : la "
        "source ne porte aucune devise dans le cadre TTM lui-même, et ce champ "
        "n'offre AUCUNE dimension par période — une seule devise par émetteur, "
        "qu'on ne peut pas affiner. Rien n'est jamais converti."
    )
    if zeros_ambiguous:
        notes.append(
            "Yahoo sert `0` là où un émetteur n'a rien publié : sur "
            + ", ".join(sorted(zeros_ambiguous))
            + ", un zéro ne se distingue pas d'une ligne absente."
        )
    notes.append(
        "`ttm_coverage` compte des CONCEPTS. Il ne se compare ni à "
        "`fundamentals_coverage.depth` (des états annuels) ni à "
        "`coverage.years_available` (des exercices de score) : une fenêtre "
        "glissante n'a qu'une période."
    )

    return {
        "entity_name": meta.get("longName") or meta.get("shortName"),
        "taxonomy": YF_TAXONOMY,
        "taxonomies_used": [YF_TAXONOMY],
        "shape_version": SHAPE_VERSION,
        "source_kind": SOURCE_KIND,
        # L'arrêté servi par la source. Un seul, mesuré : 0 cotation sur 43 n'en
        # rend plus d'un. `None` quand rien n'est servi.
        "period_end": (max(ends) if ends else None),
        "currency": reporting,
        "reporting_currency": reporting,
        "quote_currency": quote,
        "currency_basis": currency_basis(quote, reporting),
        "concepts": concepts,
        "ttm_coverage": {
            "concepts_requested": len(TTM_CONCEPTS),
            "concepts_with_value": with_value,
            "concepts_window_verified": verified,
            "concepts_window_unverifiable": with_value - verified,
            "missing_concepts": missing,
            "window_status_counts": status_counts,
            "notes": notes,
        },
    }


def has_value(payload: dict[str, Any] | None) -> bool:
    """Vrai si au moins un concept porte une valeur. Sert à trancher le 404."""
    concepts = ((payload or {}).get("concepts") or {}).values()
    return any((block or {}).get("value") is not None for block in concepts)
