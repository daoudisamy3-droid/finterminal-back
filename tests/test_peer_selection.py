"""La sélection des pairs par TAILLE — sans base, sans réseau, sans mock.

Ces tests verrouillent une DÉCISION, pas une forme : ils rejouent les chiffres
mesurés en production le 2026-09-19 (`docs/phase0/peers-taille.md`) et
échoueraient si le classement redevenait alphabétique, si la bande s'élargissait
en silence, ou si une liste courte se faisait compléter par des émetteurs que la
bande a écartés.

Les capitalisations sont RÉELLES, prises dans `discovery_metrics` le
2026-09-19 : c'est ce qui rend le test lisible comme une mesure et pas comme un
jeu de nombres ronds choisis pour passer.
"""

from __future__ import annotations

import math

from app.models.universe import PEERS_MAX
from app.services import peer_selection as sel

# --- Le pool réel d'AAPL, tel que `/peers` le servait ------------------------
#
# Industrie « Electronic Equipment, Instruments & Components », 109 candidats
# dédupliqués, dont 69 portent un montant. Les dix premiers par ordre
# alphabétique (l'ancien tri) et les cinq plus gros de l'industrie.
AAPL_CAP = 4_905_541_794_660.6

ALPHABETICAL_TEN = [
    {"symbol": "AMOT", "market_cap_usd": None, "market_cap_status": None},
    {"symbol": "APH", "market_cap_usd": 191_240_000_000.0, "market_cap_status": "computed"},
    {"symbol": "ARW", "market_cap_usd": 11_160_000_000.0, "market_cap_status": "computed"},
    {"symbol": "ATER", "market_cap_usd": 12_600_000.0, "market_cap_status": "computed"},
    {"symbol": "AVT", "market_cap_usd": 7_890_000_000.0, "market_cap_status": "computed"},
    {"symbol": "BCHT", "market_cap_usd": 46_300_000.0, "market_cap_status": "computed"},
    {"symbol": "BELFA", "market_cap_usd": None, "market_cap_status": "share_count_unavailable"},
    {"symbol": "BHE", "market_cap_usd": 2_710_000_000.0, "market_cap_status": "computed"},
    {"symbol": "BKSY", "market_cap_usd": 890_000_000.0, "market_cap_status": "computed"},
    {"symbol": "BNC", "market_cap_usd": 250_000_000.0, "market_cap_status": "computed"},
]

BIGGEST_FIVE = [
    {"symbol": "SNDK", "market_cap_usd": 262_360_000_000.0, "market_cap_status": "computed"},
    {"symbol": "GLW", "market_cap_usd": 129_320_000_000.0, "market_cap_status": "computed"},
    {"symbol": "COHR", "market_cap_usd": 62_150_000_000.0, "market_cap_status": "computed"},
    {"symbol": "KEYS", "market_cap_usd": 57_250_000_000.0, "market_cap_status": "computed"},
    {"symbol": "JBL", "market_cap_usd": 31_390_000_000.0, "market_cap_status": "computed"},
]

AAPL_POOL = ALPHABETICAL_TEN + BIGGEST_FIVE


def select(pool, cap=AAPL_CAP, status="computed", limit=PEERS_MAX, **kw):
    return sel.select_peers(cap, status, pool, limit, **kw)


def symbols(rows) -> list[str]:
    return [r["symbol"] for r in rows]


# ---------------------------------------------------------------------------
# Le défaut corrigé : une nano-capitalisation n'est pas un pair d'Apple
# ---------------------------------------------------------------------------


def test_the_nano_cap_that_production_served_as_a_peer_of_apple_is_gone():
    """`ATER` (12,6 M$) valait 2,6e-06 fois AAPL et sortait 4ᵉ, par ordre alphabétique.

    C'est le défaut mesuré en production le 2026-09-19, et la raison du
    chantier : `/relative-valuation` consomme cette liste et servait un P/B à
    +3 769,7 % contre la médiane de ces pairs-là.
    """
    served, meta = select(AAPL_POOL)
    assert "ATER" not in symbols(served)
    assert "BCHT" not in symbols(served)
    # Et la raison n'est PAS un nom d'émetteur en dur : c'est la bande.
    assert sel.size_ratio(12_600_000.0, AAPL_CAP) < 1 / meta["band_factor"]


def test_apple_keeps_no_peer_and_the_payload_says_so_rather_than_filling_up():
    """Aucun candidat dans la bande : liste vide NOMMÉE, jamais complétée.

    Mesuré sur les 3 293 sujets dont la capitalisation est connue : 3,5 %
    n'ont aucun candidat dans un ordre de grandeur (AAPL, AMZN, TSLA, LIN, CP).
    Le plus proche candidat d'AAPL vaut 0,053 fois sa taille — servir 10 lignes
    sous ce rapport-là est exactement ce qui produisait le chiffre illisible.
    """
    served, meta = select(AAPL_POOL)
    assert served == []
    assert meta["candidates_within_band"] == 0
    assert meta["reason"] == sel.REASON_NO_CANDIDATE_IN_BAND
    # La liste vide reste une MESURE : on dit à quelle distance est le plus proche.
    assert meta["nearest_candidate_symbol"] == "SNDK"
    assert round(meta["nearest_candidate_ratio"], 4) == 0.0535
    assert meta["candidates"] == 15
    assert meta["candidates_with_market_cap"] == 13
    assert meta["candidates_without_market_cap"] == 2


# ---------------------------------------------------------------------------
# Le classement : un RAPPORT, pas un écart de montants
# ---------------------------------------------------------------------------


def test_the_ranking_is_symmetric_in_ratio_not_in_amount():
    """Deux fois plus gros est aussi loin que deux fois plus petit.

    Classer sur `|cap_pair − cap_sujet|` mettrait le pair deux fois plus petit
    (écart de 50 Md$) devant celui deux fois plus gros (écart de 100 Md$), alors
    qu'un analyste les lit à la même distance. `|ln(rapport)|` les égalise, et
    le symbole départage — donc l'ordre reste total et reproductible.
    """
    pool = [
        {"symbol": "HALF", "market_cap_usd": 50e9, "market_cap_status": "computed"},
        {"symbol": "DOUBLE", "market_cap_usd": 200e9, "market_cap_status": "computed"},
        {"symbol": "CLOSE", "market_cap_usd": 110e9, "market_cap_status": "computed"},
    ]
    served, _ = select(pool, cap=100e9)
    assert symbols(served) == ["CLOSE", "DOUBLE", "HALF"]
    assert math.isclose(
        abs(math.log(50e9 / 100e9)), abs(math.log(200e9 / 100e9)), rel_tol=1e-12
    )


def test_the_order_is_deterministic_when_two_peers_are_equidistant():
    """Égalité de distance : le symbole tranche, jamais l'ordre d'arrivée SQL."""
    pool = [
        {"symbol": "ZZZ", "market_cap_usd": 200e9, "market_cap_status": "computed"},
        {"symbol": "AAA", "market_cap_usd": 50e9, "market_cap_status": "computed"},
    ]
    first, _ = select(pool, cap=100e9)
    second, _ = select(list(reversed(pool)), cap=100e9)
    assert symbols(first) == symbols(second) == ["AAA", "ZZZ"]


def test_the_served_rows_carry_their_ratio_so_the_distance_is_never_deduced():
    """Une liste ordonnée par taille sans le rapport ferait refaire la division."""
    pool = [{"symbol": "PEER", "market_cap_usd": 50e9, "market_cap_status": "computed"}]
    served, _ = select(pool, cap=100e9)
    assert served[0]["market_cap_ratio"] == 0.5
    # La ligne d'origine n'est pas mutée : le champ est ajouté sur une copie.
    assert "market_cap_ratio" not in pool[0]


# ---------------------------------------------------------------------------
# La borne : c'est elle, et pas le classement, qui rend une médiane défendable
# ---------------------------------------------------------------------------


def test_the_band_excludes_what_the_ranking_alone_would_have_kept():
    """Le cas KO, mesuré : 14 candidats avec un montant, 3 dans la bande.

    Les dix plus proches par taille contiennent encore trois
    nano-capitalisations faute de mieux dans l'industrie « Beverages », et la
    médiane de P/B sort alors à +272,1 % contre +35,5 % sur les seuls pairs de
    la bande. **Le classement ORDONNE, la borne FILTRE** — les deux sont
    nécessaires, et ce test échoue si la seconde disparaît.
    """
    ko_cap = 379_699_970_694.75
    pool = [
        {"symbol": "PEP", "market_cap_usd": 177_090_000_000.0, "market_cap_status": "computed"},
        {"symbol": "MNST", "market_cap_usd": 87_590_000_000.0, "market_cap_status": "computed"},
        {"symbol": "KDP", "market_cap_usd": 42_130_000_000.0, "market_cap_status": "computed"},
        {"symbol": "CELH", "market_cap_usd": 7_090_000_000.0, "market_cap_status": "computed"},
        {"symbol": "COCO", "market_cap_usd": 3_200_000_000.0, "market_cap_status": "computed"},
        {"symbol": "WVVI", "market_cap_usd": 10_700_000.0, "market_cap_status": "computed"},
        {"symbol": "BLNE", "market_cap_usd": 33_600_000.0, "market_cap_status": "computed"},
        {"symbol": "SRXH", "market_cap_usd": 33_800_000.0, "market_cap_status": "computed"},
    ]
    served, meta = select(pool, cap=ko_cap)
    assert symbols(served) == ["PEP", "MNST", "KDP"]
    assert meta["candidates_within_band"] == 3
    assert meta["served"] == 3
    assert meta["reason"] is None


def test_the_band_is_one_order_of_magnitude_and_the_bounds_are_inclusive():
    """Exactement x10 et x1/10 passent ; x10,1 ne passe pas.

    La largeur vient d'une mesure : la bande garde au moins trois candidats pour
    93,1 % des sujets (88,2 % à x3, 95,1 % à x100). Une bande élargie « pour
    remplir la liste » laisserait entrer un pair 100 fois plus petit, ce
    qu'aucun analyste n'appelle un comparable.
    """
    assert sel.SIZE_BAND_FACTOR == 10.0
    pool = [
        {"symbol": "TIMES10", "market_cap_usd": 1000e9, "market_cap_status": "computed"},
        {"symbol": "TENTH", "market_cap_usd": 10e9, "market_cap_status": "computed"},
        {"symbol": "JUSTOUT", "market_cap_usd": 1010e9, "market_cap_status": "computed"},
        {"symbol": "WAYOUT", "market_cap_usd": 9.9e9, "market_cap_status": "computed"},
    ]
    served, meta = select(pool, cap=100e9)
    assert set(symbols(served)) == {"TIMES10", "TENTH"}
    assert meta["candidates_within_band"] == 2


def test_the_list_is_capped_at_ten_and_the_ten_nearest_are_the_ones_kept():
    """Le plafond n'a pas changé (83,0 % des sujets ont ≥ 10 candidats en bande).

    Ce qui change est LESQUELS : les dix plus proches, pas les dix premiers de
    l'alphabet.
    """
    pool = [
        {"symbol": f"P{i:02d}", "market_cap_usd": 100e9 * (1 + i / 100), "market_cap_status": "computed"}
        for i in range(30)
    ]
    served, meta = select(list(reversed(pool)), cap=100e9)
    assert len(served) == PEERS_MAX
    assert symbols(served) == [f"P{i:02d}" for i in range(10)]
    assert meta["candidates_within_band"] == 30


# ---------------------------------------------------------------------------
# `null` n'est pas `0`, et une absence se NOMME
# ---------------------------------------------------------------------------


def test_an_unknown_subject_cap_never_falls_back_to_alphabetical_in_silence():
    """Le cas RIO, mesuré : ADR, `share_basis_unverified`, aucun montant.

    Et ses cinq candidats n'en ont aucun non plus. Trier par taille écarterait
    tout le monde ; on sert l'ordre historique ET on le nomme. C'est le défaut
    corrigé, formulé dans l'autre sens : un tri par défaut ne doit pas passer
    pour un choix.
    """
    pool = [
        {"symbol": "BGL", "market_cap_usd": None, "market_cap_status": "share_count_unavailable"},
        {"symbol": "GMTL", "market_cap_usd": None, "market_cap_status": "share_basis_unverified"},
        {"symbol": "GSM", "market_cap_usd": None, "market_cap_status": "share_basis_unverified"},
    ]
    served, meta = select(pool, cap=None, status="share_basis_unverified")
    assert symbols(served) == ["BGL", "GMTL", "GSM"]
    assert meta["criterion"] == sel.CRITERION_ALPHABETICAL
    assert meta["reason"] == sel.REASON_SUBJECT_CAP_UNKNOWN
    assert meta["subject_market_cap_usd"] is None
    assert meta["subject_market_cap_status"] == "share_basis_unverified"
    # Aucune bande n'a été appliquée : son effectif n'existe pas, il ne vaut pas 0.
    assert meta["candidates_within_band"] is None
    # Et le rapport à une taille inconnue est `null`, jamais 1.
    assert all(r["market_cap_ratio"] is None for r in served)


def test_a_candidate_without_an_amount_is_counted_not_silently_dropped():
    """40 des 109 candidats d'AAPL n'ont pas de montant. Le payload le dit.

    Sans ce compteur, une liste de deux pairs sortie d'un pool de mille
    ressemblerait à une liste de deux pairs sortie d'un pool de trois.
    """
    pool = [
        {"symbol": "KNOWN", "market_cap_usd": 100e9, "market_cap_status": "computed"},
        {"symbol": "NOCAP", "market_cap_usd": None, "market_cap_status": "share_count_unavailable"},
        {"symbol": "NOROW", "market_cap_usd": None, "market_cap_status": None},
    ]
    served, meta = select(pool, cap=100e9)
    assert symbols(served) == ["KNOWN"]
    assert meta["candidates"] == 3
    assert meta["candidates_with_market_cap"] == 1
    assert meta["candidates_without_market_cap"] == 2


def test_a_zero_or_negative_cap_is_unknown_and_never_the_smallest_company():
    """`0` n'est pas une taille : c'est l'absence, donc pas le rang du plus loin.

    Traité comme `null`, un zéro est compté dans les candidats sans montant. Le
    classer comme « minuscule » le mettrait au bout de la liste au lieu de
    l'écarter, et un rapport de 0 n'a pas d'inverse — `ln(0)` lève.
    """
    pool = [
        {"symbol": "ZERO", "market_cap_usd": 0.0, "market_cap_status": "computed"},
        {"symbol": "NEG", "market_cap_usd": -5.0, "market_cap_status": "computed"},
        {"symbol": "REAL", "market_cap_usd": 90e9, "market_cap_status": "computed"},
    ]
    served, meta = select(pool, cap=100e9)
    assert symbols(served) == ["REAL"]
    assert meta["candidates_without_market_cap"] == 2
    assert sel.is_size(0) is False and sel.is_size(-1) is False
    assert sel.is_size(True) is False  # un booléen n'est pas une capitalisation
    # Un sujet à zéro est un sujet sans taille : repli nommé, jamais une division.
    _, zero_meta = select(pool, cap=0.0)
    assert zero_meta["criterion"] == sel.CRITERION_ALPHABETICAL


def test_an_empty_pool_keeps_its_counters_readable():
    """Zéro candidat : la sélection reste décrite, sans division par personne."""
    served, meta = select([], cap=100e9)
    assert served == []
    assert meta["candidates"] == 0
    assert meta["candidates_within_band"] == 0
    assert meta["nearest_candidate_symbol"] is None
    assert meta["reason"] == sel.REASON_NO_CANDIDATE_IN_BAND


# ---------------------------------------------------------------------------
# Ce que le bloc AFFIRME
# ---------------------------------------------------------------------------


def test_the_notice_names_the_criterion_and_stays_free_of_any_verdict():
    """Le champ servi dit comment la liste a été bâtie — et ne juge rien.

    Un pair est une coordonnée, pas un jugement : aucun mot de valeur
    (« cher », « sous-évalué », « meilleur ») n'a sa place dans ce payload.
    """
    _, meta = select(AAPL_POOL)
    notice = meta["notice"].lower()
    for word in ("cher", "sous-évalué", "surévalué", "meilleur", "recommand", "attractif"):
        assert word not in notice
    assert "proximité de capitalisation" in notice
    assert "ordre de grandeur" in notice


def test_both_criteria_are_named_constants_and_never_the_same_string():
    """Deux critères, deux valeurs : un consommateur doit pouvoir les distinguer."""
    assert sel.CRITERION_SIZE_BAND != sel.CRITERION_ALPHABETICAL
    assert "market_cap" in sel.CRITERION_SIZE_BAND
    assert "unknown" in sel.CRITERION_ALPHABETICAL


# ---------------------------------------------------------------------------
# D30-1 : l'AXE du pool — cascade SIC 4 → SIC 3 → industrie
# ---------------------------------------------------------------------------
#
# Mesuré le 2026-11-25 (`docs/phase0/pairs-sic.md`) : le pool d'industrie
# d'EOG (« Oil, Gas & Fuels ») ne partage son SIC 1311 qu'à 38,5 %, et la
# décote EV/EBITDA servie passe de −48,3 % à +23,0 % contre ses dix
# producteurs. K3 a retiré FF48 de la cascade ; K4 garde l'industrie pour un
# sujet sans `sic`.

EOG_CAP = 75_652_840_813.4


def test_a_subject_with_size_and_sic_tries_sic4_then_sic3_then_industry():
    axes, reason = sel.axis_order(EOG_CAP, 1311)
    assert axes == [sel.AXIS_SIC4, sel.AXIS_SIC3, sel.AXIS_INDUSTRY]
    assert reason is None


def test_ff48_is_not_an_axis_because_k3_removed_it():
    """F48 ≤ I sur 2 sujets sur 6 seulement : plus large que l'industrie."""
    axes, _ = sel.axis_order(EOG_CAP, 1311)
    assert all("ff48" not in a for a in axes)


def test_a_subject_without_sic_stays_on_the_industry_and_says_why():
    axes, reason = sel.axis_order(EOG_CAP, None)
    assert axes == [sel.AXIS_INDUSTRY]
    assert reason == sel.REASON_SUBJECT_SIC_UNKNOWN


def test_a_subject_without_size_stays_on_the_industry_even_with_a_sic():
    """La cascade ne s'applique qu'au classement par taille (§4)."""
    axes, reason = sel.axis_order(None, 1311)
    assert axes == [sel.AXIS_INDUSTRY]
    assert reason == sel.REASON_SUBJECT_CAP_UNKNOWN


def test_a_level_is_kept_from_three_peers_in_the_band():
    assert sel.axis_is_enough({"candidates_within_band": 3}) is True
    assert sel.axis_is_enough({"candidates_within_band": 2}) is False
    # Repli alphabétique : aucune bande, donc aucun niveau n'est « assez ».
    assert sel.axis_is_enough({"candidates_within_band": None}) is False


def test_sic3_is_the_group_of_the_three_first_digits():
    assert sel.sic_group_bounds(1311) == (1310, 1319)
    assert sel.sic_group_bounds(4400) == (4400, 4409)
    assert sel.sic_group_bounds(2834) == (2830, 2839)


def test_the_notice_names_the_cascade():
    _, meta = select(AAPL_POOL)
    notice = meta["notice"].lower()
    assert "sic" in notice and "industrie" in notice
    assert "peer_axis" in notice
