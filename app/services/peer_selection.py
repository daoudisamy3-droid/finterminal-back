"""Sélection des pairs par TAILLE — logique pure, aucune base, aucun réseau.

`/peers` choisissait ses dix lignes par ordre ALPHABÉTIQUE, derrière un
classement sur la catégorie textuelle `universe.market_cap`. Mesuré en
production le 2026-09-19 : `peers/AAPL` servait `ATER` (12,6 M$) et `BCHT`
(46,3 M$) comme comparables d'un émetteur de 4 906 Md$, soit des rapports de
2,6e-06 et 9,4e-06. La conséquence n'était pas cosmétique — `/relative-valuation`
consomme cette liste et servait un P/B à **+3 769,7 %**.

Ce qui rend la correction possible : `DiscoveryMetrics.market_cap` porte un
MONTANT (PR #113), là où `Universe.market_cap` n'est qu'une catégorie de texte.
Mesures : `docs/phase0/peers-taille.md`. Décision : `docs/peers-taille.md`.

TROIS RÈGLES, ET CHACUNE RÉPOND À UNE MESURE
--------------------------------------------
1. **On classe par PROXIMITÉ de taille**, sur `|ln(cap_pair / cap_sujet)|` :
   un rapport est symétrique, deux fois plus grand est aussi loin que deux fois
   plus petit, ce qu'une différence de montants ne dit pas.
2. **On BORNE la bande à un ordre de grandeur** (`SIZE_BAND_FACTOR`), et le
   classement seul n'y suffisait pas : mesuré sur KO, les dix plus proches par
   taille contiennent encore trois nano-capitalisations faute de candidats dans
   son industrie, et la médiane de P/B sort à **+272,1 %** contre **+35,5 %**
   sur les seuls pairs de la bande. **Le classement ORDONNE, la borne FILTRE.**
3. **Aucun remplissage hors bande.** Un pair servi est une affirmation
   (« ceci est un comparable ») ; en servir un que la bande vient d'écarter
   serait se contredire dans le même payload — et `/relative-valuation` lit
   cette liste, donc le remplissage rentrerait dans la médiane. Coût mesuré sur
   les 3 293 sujets dont la capitalisation est connue : **6,9 %** gardent moins
   de trois pairs dans la bande et **3,5 %** n'en gardent aucun (AAPL, AMZN,
   TSLA, LIN, CP). C'est un fait de marché — une mega-cap n'a pas de comparable
   de sa taille dans son industrie — pas un défaut de donnée, et il se NOMME.

CE QUI N'EST PAS FAIT, ET POURQUOI
----------------------------------
**Aucun écrêtage de prime.** On corrige la SÉLECTION, jamais le résultat : le
P/B d'AAPL reste à +702,9 % face à ses comparables de taille, et ce chiffre est
réel. Même règle que `max_roe` au screener.

**Aucun classement par taille quand la taille du SUJET est inconnue.** Mesuré :
`RIO` n'a pas de montant (`share_basis_unverified`, un ADR), et ses cinq
candidats n'en ont aucun non plus. Trier dessus écarterait tout le monde ; on
retombe sur l'ordre historique et **on le dit** (`criterion`), au lieu de
laisser un tri par défaut passer pour un choix.

**`null` n'est pas `0`.** Une capitalisation nulle ou négative n'est pas une
taille : elle est traitée comme inconnue, et le candidat est compté dans
`candidates_without_market_cap` plutôt que classé au plus loin.
"""

from __future__ import annotations

import math
from typing import Any

# Largeur de la bande de taille, en RAPPORT de capitalisations : un pair vaut
# entre un dixième et dix fois le sujet. Un ordre de grandeur, et le chiffre
# vient d'une mesure sur les 3 293 sujets dont la capitalisation est connue :
# la bande garde au moins trois candidats pour 93,1 % d'entre eux (88,2 % à x3,
# 94,5 % à x30, 95,1 % à x100). x3 écarterait trop de sujets pour un gain de
# pertinence que rien ne mesure ; x100 laisserait entrer un pair 100 fois plus
# petit, ce qu'aucun analyste n'appelle un comparable.
SIZE_BAND_FACTOR = 10.0

# Les deux critères servis, jamais devinés par l'appelant.
CRITERION_SIZE_BAND = "market_cap_proximity_within_band"
CRITERION_ALPHABETICAL = "alphabetical_subject_market_cap_unknown"

# Les raisons, quand la liste est plus courte qu'attendu ou bâtie autrement.
REASON_SUBJECT_CAP_UNKNOWN = "subject_market_cap_unknown"
REASON_NO_CANDIDATE_IN_BAND = "no_candidate_within_market_cap_band"

# --- L'AXE du pool : cascade SIC 4 → SIC 3 → industrie (D30-1) -------------
#
# L'industrie FinanceDatabase range dans « Oil, Gas & Fuels » producteurs,
# pipelines et raffineurs : mesuré le 2026-11-25 (`docs/phase0/pairs-sic.md`),
# un seul producteur parmi les dix pairs d'EOG, et une décote EV/EBITDA de
# −48,3 % qui devient +23,0 % contre ses dix producteurs SIC 1311. Sur six
# sujets, la part médiane du pool d'industrie au même SIC 4 est de 49,9 % (K1)
# et cinq gardent au moins trois pairs au SIC 4 (K2). FF48 est HORS cascade :
# plus large que l'industrie chez 4 sujets sur 6 (K3). Le premier niveau qui
# garde `MIN_PEERS_PER_AXIS` pairs dans la bande est servi ; l'industrie, le
# statu quo, reste le dernier niveau, donc la couverture ne baisse jamais.
AXIS_SIC4 = "sic4"
AXIS_SIC3 = "sic3"
AXIS_INDUSTRY = "industry"
MIN_PEERS_PER_AXIS = 3

# Pourquoi la cascade n'a pas été tentée. Une capitalisation inconnue garde la
# raison du critère (`REASON_SUBJECT_CAP_UNKNOWN`) : sans taille, aucun niveau
# ne peut être jugé « suffisant ».
REASON_SUBJECT_SIC_UNKNOWN = "subject_sic_unknown"

# Ce que le payload affirme sur sa propre construction. SERVI, pas écrit en
# commentaire : un comparable dont on ne sait pas d'où il vient est
# inutilisable, et un lecteur de l'API n'a pas à ouvrir le dépôt.
SELECTION_NOTICE = (
    "Pairs de même pays, une ligne par société, classés par proximité de "
    "capitalisation (rapport des montants) et bornés à un ordre de grandeur. "
    "Le pool suit une cascade : même code SIC à 4 chiffres de la SEC, sinon même "
    "groupe SIC à 3 chiffres, sinon même industrie FinanceDatabase ; le premier "
    "niveau qui garde au moins trois pairs dans la bande est servi, et "
    "`peer_axis` le nomme (`axes_tried` donne l'effectif de chaque niveau "
    "essayé). Un sujet sans code SIC ou sans capitalisation reste sur "
    "l'industrie, ce que `peer_axis_reason` dit. Les candidats dont la "
    "capitalisation en montant est inconnue sont écartés et comptés ; quand "
    "celle du sujet est inconnue, aucun classement par taille n'est possible et "
    "l'ordre historique (catégorie textuelle puis symbole) est servi tel quel, "
    "ce que `criterion` dit."
)


def axis_order(subject_cap: Any, subject_sic: Any) -> tuple[list[str], str | None]:
    """Les niveaux à essayer, dans l'ordre, et pourquoi la cascade est sautée.

    La cascade ne s'applique qu'au classement par taille (§4 de la Phase 0) :
    sans capitalisation du sujet, aucun niveau n'a de « pairs dans la bande »
    à compter.
    """
    if not is_size(subject_cap):
        return [AXIS_INDUSTRY], REASON_SUBJECT_CAP_UNKNOWN
    if not isinstance(subject_sic, int) or isinstance(subject_sic, bool) or subject_sic <= 0:
        return [AXIS_INDUSTRY], REASON_SUBJECT_SIC_UNKNOWN
    return [AXIS_SIC4, AXIS_SIC3, AXIS_INDUSTRY], None


def axis_is_enough(meta: dict[str, Any]) -> bool:
    """`True` si un niveau garde assez de pairs dans la bande pour être servi."""
    within = meta.get("candidates_within_band")
    return within is not None and within >= MIN_PEERS_PER_AXIS


def sic_group_bounds(sic: int) -> tuple[int, int]:
    """Bornes du groupe à 3 chiffres : 1311 → (1310, 1319).

    Un INTERVALLE et non une liste de codes : `screener_options` n'énumère pas
    les codes à 4 chiffres, et la SEC emploie des codes en `0` (`1310`, `3840`)
    absents du manuel de 1987 (relevé de la Phase 0).
    """
    low = (sic // 10) * 10
    return low, low + 9


def is_size(value: Any) -> bool:
    """`True` si la valeur est une capitalisation exploitable.

    `null` n'est pas `0`, et `0` n'est pas une taille : les deux disent qu'on ne
    connaît pas la capitalisation, jamais qu'elle est minuscule.
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def size_ratio(candidate_cap: Any, subject_cap: Any) -> float | None:
    """Rapport `pair / sujet`, ou `null` si l'un des deux manque."""
    if not is_size(candidate_cap) or not is_size(subject_cap):
        return None
    return float(candidate_cap) / float(subject_cap)


def _distance(candidate_cap: float, subject_cap: float) -> float:
    """Distance de taille, symétrique : `|ln(rapport)|`.

    En rapport et non en écart de montants — sinon un pair deux fois plus gros
    (rapport 2) serait « plus loin » qu'un pair dix fois plus petit (rapport
    0,1), ce qui est l'inverse de ce qu'un analyste lit.
    """
    return abs(math.log(candidate_cap / subject_cap))


def select_peers(
    subject_cap: Any,
    subject_cap_status: str | None,
    candidates: list[dict[str, Any]],
    limit: int,
    band_factor: float = SIZE_BAND_FACTOR,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Les pairs servis, et le bloc qui dit COMMENT la liste a été bâtie.

    `candidates` arrive dans l'ordre historique (même catégorie textuelle
    d'abord, puis symbole croissant), déjà dédupliqué par raison sociale : cet
    ordre reste celui du repli, et c'est la seule raison de l'exiger ici.

    Chaque pair servi porte son `market_cap_ratio` : une liste ordonnée par
    taille sans le rapport obligerait le lecteur à refaire la division pour
    savoir à quelle distance il regarde.
    """
    total = len(candidates)
    with_cap = [c for c in candidates if is_size(c.get("market_cap_usd"))]
    without_cap = total - len(with_cap)
    meta: dict[str, Any] = {
        "criterion": CRITERION_SIZE_BAND,
        "band_factor": band_factor,
        "subject_market_cap_usd": float(subject_cap) if is_size(subject_cap) else None,
        "subject_market_cap_status": subject_cap_status,
        "candidates": total,
        "candidates_with_market_cap": len(with_cap),
        "candidates_without_market_cap": without_cap,
        "candidates_within_band": None,
        "served": 0,
        "nearest_candidate_symbol": None,
        "nearest_candidate_ratio": None,
        "reason": None,
        "notice": SELECTION_NOTICE,
    }

    if not is_size(subject_cap):
        # Taille du sujet inconnue : aucun classement par taille n'est
        # possible. On sert l'ordre historique ET on le nomme — c'est
        # exactement ce que l'ancien comportement faisait en silence.
        served = [dict(c, market_cap_ratio=None) for c in candidates[:limit]]
        meta.update(
            criterion=CRITERION_ALPHABETICAL,
            candidates_within_band=None,
            served=len(served),
            reason=REASON_SUBJECT_CAP_UNKNOWN,
        )
        return served, meta

    subject = float(subject_cap)
    ranked = sorted(
        with_cap,
        key=lambda c: (_distance(float(c["market_cap_usd"]), subject), c["symbol"]),
    )
    if ranked:
        nearest = ranked[0]
        meta["nearest_candidate_symbol"] = nearest["symbol"]
        meta["nearest_candidate_ratio"] = size_ratio(nearest["market_cap_usd"], subject)

    low, high = 1.0 / band_factor, band_factor
    in_band = [c for c in ranked if low <= float(c["market_cap_usd"]) / subject <= high]
    served = [
        dict(c, market_cap_ratio=size_ratio(c["market_cap_usd"], subject))
        for c in in_band[:limit]
    ]
    meta.update(
        candidates_within_band=len(in_band),
        served=len(served),
        reason=None if served else REASON_NO_CANDIDATE_IN_BAND,
    )
    return served, meta
