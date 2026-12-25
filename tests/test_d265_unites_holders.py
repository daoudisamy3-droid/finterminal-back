"""D265 — `/holders` servait des EUROS sous un nom qui dit dollars.

Mesuré en production le 2026-12-25 sur `AIXA.DE`, par deux champs SERVIS que
l'on peut confronter :

    ticker_quote("AIXA.DE").price        = 30,12  (en EUROS)
    value_usd / shares, 11 lignes sur 11 = 30,12  (ecart maximal 0,0030 %)

Donc `value_usd` porte la colonne `Value` de Yahoo **dans la devise de
cotation, sans conversion**, et cette route sert l'étranger depuis le lot 7b
(ses trois jambes yfinance répondent 27 fois sur 30 hors US). Un lecteur qui
croit lire des dollars se trompe de **14,48 %**.

Deux voisins de la même famille, mesurés avec :

- `pct_out` est une **FRACTION** (0,0146) à côté d'un
  `institutional_ownership_pct` qui est un **POURCENTAGE** (63,106) — dans le
  même payload, et rien ne le disait ;
- `heldPercentInstitutions` était converti par un `* 100.0` nu, sans aucune des
  gardes que sa voisine `insiders_pct` applique depuis le lot des initiés.
"""

import math

import pytest

from app.services import holders as H

#: Le relevé de production du 2026-12-25 : `ticker_holders("AIXA.DE")`.
COURS_EUR = 30.12
LIGNES_AIXA = [
    ("Pacer Advisors, Inc.", 445, 13403, None),
    ("Vanguard Total International Stock Index Fund", 1660395, 50011098, 0.0146),
    ("SmallCap World Fund Inc", 1638852, 49362223, 0.0145000005),
    ("Vanguard Mid-Cap Growth Fund", 1548853, 46651453, 0.0137),
    ("Vanguard Developed Markets Index Fund", 1099899, 33128958, 0.0097),
    ("T. Rowe Price New Horizons Fund, Inc.", 923237, 27807899, 0.0081),
    ("iShares Core MSCI EAFE ETF", 848797, 25565766, 0.0075),
    ("Goldman Sachs Intl Small Cap Insights Fd.", 828940, 24967673, 0.0073),
    ("Baillie Gifford International Growth Fund", 458975, 13824327, 0.004),
    ("Vanguard FTSE All-World ex-US Small-Cap", 427332, 12871240, 0.0038),
    ("Fidelity OTC Portfolio", 416400, 12541968, 0.0037),
]


def _rangs():
    return [
        {"holder": n, "shares": a, "pct_out": p, "value_usd": float(v), "source": "yfinance"}
        for n, a, v, p in LIGNES_AIXA
    ]


@pytest.mark.parametrize(
    "nom, actions, valeur",
    [(n, a, v) for n, a, v, _ in LIGNES_AIXA],
    ids=[n[:18] for n, _, _, _ in LIGNES_AIXA],
)
def test_chaque_ligne_vaut_le_cours_en_EUROS_et_pas_en_dollars(nom, actions, valeur):
    """Le cœur de la mesure : valeur / actions = le cours EN EUROS, au centime.

    C'est une contradiction entre deux champs SERVIS — le seul type de défaut
    que la doctrine du dépôt autorise à trancher sans hésiter.
    """
    assert valeur / actions == pytest.approx(COURS_EUR, rel=1e-4)


def test_le_montant_n_est_PAS_servi_sous_le_nom_USD_hors_dollar():
    """Et il n'est pas non plus flanqué d'un astérisque : il se refuse.

    « Le lecteur retient le chiffre, pas l'astérisque » — doctrine de
    `/governance`, appliquée ici à un montant qu'on SAIT dans une autre devise.
    """
    rangs = H.apply_quote_currency(_rangs(), "EUR")
    for r in rangs:
        assert r["value_usd"] is None
        assert r["value_usd_unavailable_reason"] == H.VALUE_NOT_IN_USD
        assert r["value_currency"] == "EUR"
    # Le montant lui-même n'est PAS perdu : il change de nom, pas de valeur.
    assert rangs[1]["value"] == 50011098.0


def test_une_ligne_en_DOLLARS_garde_son_value_usd():
    """Le cas US, qui ne doit rien perdre : c'est la moitié du contrôle."""
    rangs = H.apply_quote_currency(_rangs(), "usd")
    for r in rangs:
        assert r["value_currency"] == "USD"
        assert r["value_usd_unavailable_reason"] is None
    assert rangs[1]["value_usd"] == 50011098.0
    assert rangs[1]["value"] == 50011098.0


def test_une_devise_INCONNUE_refuse_d_affirmer_des_dollars():
    """Ne pas savoir n'autorise pas à supposer la devise la plus courante."""
    rangs = H.apply_quote_currency(_rangs(), None)
    assert rangs[1]["value_currency"] is None
    assert rangs[1]["value_usd"] is None
    assert rangs[1]["value_usd_unavailable_reason"] == H.VALUE_CURRENCY_UNKNOWN
    assert rangs[1]["value"] == 50011098.0


def test_un_montant_ABSENT_a_sa_propre_raison():
    """Trois causes distinctes, parce qu'elles se corrigent différemment."""
    rangs = H.apply_quote_currency(
        [{"holder": "X", "shares": 1, "pct_out": None, "value_usd": None}], "USD"
    )
    assert rangs[0]["value_usd"] is None
    assert rangs[0]["value_usd_unavailable_reason"] == H.VALUE_NOT_PUBLISHED
    assert {H.VALUE_NOT_PUBLISHED, H.VALUE_NOT_IN_USD, H.VALUE_CURRENCY_UNKNOWN} == {
        "not_published_by_source", "value_is_not_in_usd", "quote_currency_unknown"
    }


def test_la_devise_ne_se_DEDUIT_PAS_du_suffixe_du_symbole():
    """La leçon des sous-unités, appliquée ici.

    `.L` porte des lignes en GBP, en GBp et en USD. La fonction ne reçoit QUE la
    devise lue dans le même relevé que les lignes, et ne voit jamais le symbole.
    """
    import inspect

    params = inspect.signature(H.apply_quote_currency).parameters
    assert set(params) == {"rows", "currency"}, "aucun symbole dans la signature"
    # Sur le CODE, docstring retirée : celle-ci NOMME le symbole mesuré, et un
    # grep sur le texte brut trébucherait sur sa propre citation. Même leçon
    # qu'en D262 — dire ce qu'on interdit sans que le grep le prenne pour une
    # infraction.
    src = inspect.getsource(H.apply_quote_currency)
    corps = src.split('"""')[2] if src.count('"""') >= 2 else src
    assert ".DE" not in corps and "endswith" not in corps and "symbol" not in corps


def test_pct_out_est_une_FRACTION_et_son_unite_est_SERVIE():
    """Deux conventions dans un payload, désormais nommées.

    0,0146 vaut 1,46 %, à côté d'un 63,106 qui vaut 63,106 %. Le contrôle :
    1 660 395 / 0,0146 = 113,7 M d'actions, quand la capitalisation servie
    divisée par le cours en donne 112,8 M — 0,8 % d'écart, donc `pct_out` est
    bien une fraction des actions en circulation.
    """
    assert H.HOLDER_ROW_UNITS["pct_out"] == "fraction"
    assert H.HOLDER_ROW_UNITS["value"] == "quote_currency"
    assert H.HOLDER_ROW_UNITS["value_usd"] == "USD"
    assert H.HOLDER_ROW_UNITS["shares"] == "shares"
    actions_implicites = 1660395 / 0.0146
    actions_de_la_capi = 3397110016 / COURS_EUR
    assert abs(actions_implicites / actions_de_la_capi - 1) < 0.01


@pytest.mark.parametrize(
    "valeur, attendu, raison",
    [
        (0.63106, 63.106, None),
        (0.0, 0.0, None),
        (1.0, 100.0, None),
        (None, None, "not_published_by_source"),
        (1.5, None, "out_of_bounds"),
        (-0.1, None, "out_of_bounds"),
        (True, None, "out_of_bounds"),
        (float("nan"), None, "out_of_bounds"),
        (float("inf"), None, "out_of_bounds"),
        ("0.5", None, "out_of_bounds"),
    ],
    ids=["63%", "zero", "cent", "absent", "sup1", "negatif", "bool", "nan", "inf", "texte"],
)
def test_la_part_institutionnelle_est_BORNEE_comme_sa_voisine(valeur, attendu, raison):
    """Le `* 100.0` nu laissait passer booléens, NaN, inf et fractions hors [0,1].

    Un `True` valait 1, donc 100 % d'actionnariat institutionnel.
    """
    pct, r = H.institutional_pct(valeur)
    assert r == raison
    if attendu is None:
        assert pct is None
    else:
        assert pct == pytest.approx(attendu)


def test_les_deux_parts_appliquent_EXACTEMENT_les_memes_gardes():
    """Deux champs du même relevé ne peuvent pas avoir deux exigences.

    Les fonctions restent jumelles et non fusionnées — leurs raisons
    appartiennent à leur champ, et une seule fonction ferait croire que les deux
    chiffres mesurent la même population, ce que la notice dément.
    """
    cas = [None, -0.1, 0.0, 0.5, 1.0, 1.5, True, float("nan"), float("inf"), "0.5"]
    for v in cas:
        a, ra = H.institutional_pct(v)
        b, rb = H.insiders_pct(v)
        assert (a, ra) == (b, rb), v


def test_un_True_ne_vaut_PAS_cent_pour_cent():
    """Le piège précis que la garde ferme : `isinstance(True, int)` est vrai."""
    assert isinstance(True, int)
    assert H.institutional_pct(True) == (None, H.INSIDERS_OUT_OF_BOUNDS)
    assert math.isfinite(1.0)
