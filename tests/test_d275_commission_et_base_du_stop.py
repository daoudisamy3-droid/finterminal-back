"""D275 — la commission comptee deux fois, et la base du stop.

Le troisieme point — la quantite d'avant-division croisee avec un prix de sortie
deja ajuste — attendait le cablage de D239 et a ete livre le 2026-12-25, une
fois ce cablage en place. Il ne l'a PAS ete en donnant un plan de division a
`fund_snapshot`, qui reste pure : le produit se LIT dans la valorisation de la
seance de sortie, laquelle porte deja la quantite remise a l'echelle. Son
comportement est verrouille dans `tests/test_d275_produit_de_sortie.py` ;
`test_fund_snapshot_reste_PURE_et_c_est_la_bonne_solution` dit ici pourquoi le
test qui figeait le constat << point ouvert >> etait mal vise.
"""

import pytest

from app.services import fee_schedule as FS
from app.services import fund_limits as FL
from app.services.order_ticket import FEE_LIMIT_RATIO, ORDER_TICKET_SHAPE_VERSION

#: Bande de change REELLE du portefeuille, 17 taux releves le 2026-12-25.
FX_BAS, FX_HAUT = 0.8468000586296885, 0.875300


# ---------------------------------------------------------------------------
# Point 1 : la commission etait comptee DEUX FOIS dans le plancher du cout
# ---------------------------------------------------------------------------

def _plancher_avant(payee, commission, fx, taxe=0.0):
    """Ce que le code faisait : observe + total du bareme, commission comprise."""
    return payee + commission + fx + taxe


def _plancher_apres(payee, commission, fx, taxe=0.0):
    """Ce qu'il fait : la commission compte UNE fois, au maximum des deux."""
    return max(payee, commission) + fx + taxe


@pytest.mark.parametrize(
    "ca, montant, payee, trop",
    [
        (0.0, 1_000.0, 1.0, 0.0),
        (99_000.0, 1_000.0, 1.0, 0.0),
        (99_000.0, 5_000.0, 1.0, 1.0),
        (100_000.0, 10_000.0, 10.0, 10.0),
        (150_000.0, 50_000.0, 100.0, 100.0),
        (500_000.0, 100_000.0, 200.0, 200.0),
    ],
    ids=["ca_nul", "sous_seuil", "a_cheval", "au_seuil", "au_dessus", "gros"],
)
def test_le_compte_en_trop_vaut_le_MINIMUM_des_deux_commissions(ca, montant, payee, trop):
    """Le double comptage est exactement `min(payee, baremee)` — pas une estimation."""
    c = FS.commission_eur(montant, ca)
    fx = montant * FS.FX_MARKUP
    avant, apres = _plancher_avant(payee, c, fx), _plancher_apres(payee, c, fx)
    assert avant - apres == pytest.approx(trop, abs=1e-9)
    assert avant - apres == pytest.approx(min(payee, c), abs=1e-9)


def test_sous_le_seuil_la_somme_etait_juste_PAR_ACCIDENT():
    """La raison pour laquelle le defaut est LATENT sur ce compte.

    `COMMISSION_UNDER` vaut 0, donc le bareme chiffre 0 EUR sous les
    100 000 EUR de chiffre d'affaires mensuel, et additionner ne doublait rien.
    Le defaut mord quand le portefeuille grossit — pas avant.
    """
    assert FS.COMMISSION_UNDER == 0.0
    assert FS.TURNOVER_THRESHOLD_EUR == 100_000.0
    assert FS.commission_eur(1_000.0, 0.0) == 0.0
    assert _plancher_avant(1.0, 0.0, 5.0) == _plancher_apres(1.0, 0.0, 5.0)
    # Et au-dessus, non.
    c = FS.commission_eur(10_000.0, 100_000.0)
    assert c > 0
    assert _plancher_avant(10.0, c, 50.0) > _plancher_apres(10.0, c, 50.0)


@pytest.mark.parametrize(
    "ca, montant, payee",
    [
        (150_000.0, 50_000.0, 200.0),
        (150_000.0, 50_000.0, 250.0),
        (200_000.0, 40_000.0, 180.0),
        (300_000.0, 20_000.0, 100.0),
        (120_000.0, 30_000.0, 120.0),
    ],
    ids=["a", "b", "c", "d", "e"],
)
def test_le_plancher_surestime_rendait_exceeded_TRUE_a_tort(ca, montant, payee):
    """Le defaut INVERSAIT la garantie ecrite au-dessus de la ligne.

    « La BORNE BASSE du cout complet [...] ne peut que monter. Donc `true` se
    conclut, `false` jamais. » Un plancher surestime rend `true` concluable
    SOUS la limite — donc la phrase devenait fausse dans les deux sens.
    """
    c = FS.commission_eur(montant, ca)
    fx = montant * FS.FX_MARKUP
    r_avant = _plancher_avant(payee, c, fx) / montant
    r_apres = _plancher_apres(payee, c, fx) / montant
    assert r_avant > FEE_LIMIT_RATIO, "le code concluait au depassement"
    assert r_apres <= FEE_LIMIT_RATIO, "alors que le cout reel est sous la limite"


def test_le_maximum_garde_la_propriete_de_BORNE_BASSE():
    """`max` et non une moyenne : les deux chiffres bornent le MEME poste par
    en dessous, donc leur maximum le borne aussi — le plancher ne peut toujours
    que monter, ce que la garantie exige."""
    for payee, c in [(1.0, 0.0), (0.0, 10.0), (10.0, 20.0), (200.0, 200.0), (5.0, 3.0)]:
        plancher = max(payee, c)
        assert plancher >= payee and plancher >= c
        assert plancher <= payee + c, "jamais plus que la somme : ce serait l\'ancien defaut"


def test_la_version_de_forme_a_BOUGE():
    """Le payload change de forme ET `exceeded` peut changer de valeur."""
    assert ORDER_TICKET_SHAPE_VERSION == 6


# ---------------------------------------------------------------------------
# Point 2 : le stop-loss est en PRIX NATIF, `realized_return` est en EUROS
# ---------------------------------------------------------------------------

def test_la_base_du_stop_nomme_desormais_la_DEVISE():
    """`price_excluding_fees` nommait les FRAIS et pas la devise.

    C'etait l'autre moitie de la meme phrase, et les deux « rendements » du
    livre n'ont pas la meme base.
    """
    etat = FL.fund_snapshot([], [], [])
    frais = etat["fee_convention"]
    assert frais["stop_loss_basis"] == "price_excluding_fees"
    assert frais["stop_loss_currency_basis"] == "native_quote_currency"
    assert frais["stop_loss_comparable_to_realized_return"] is False


@pytest.mark.parametrize(
    "fx_entree, fx_sortie, attendu",
    [
        (FX_BAS, FX_HAUT, -0.121392),
        (FX_HAUT, FX_BAS, -0.177676),
        (FX_BAS, FX_BAS, -0.15),
    ],
    ids=["dollar_en_baisse", "dollar_en_hausse", "change_inchange"],
)
def test_un_stop_a_moins_15_pourcent_en_natif_vaut_de_moins_12_a_moins_18_en_euros(
    fx_entree, fx_sortie, attendu
):
    """La mesure, sur la bande de change REELLE du portefeuille.

    Donc une ligne peut toucher le stop sans avoir perdu 15 % en euros, et
    l'inverse. Jusqu'a 2,86 points d'ecart.
    """
    stop = FL.LIMITS["stop_loss"]
    assert stop == -0.15
    en_euros = (1 + stop) * fx_sortie / fx_entree - 1
    assert en_euros == pytest.approx(attendu, abs=1e-6)
    assert abs(en_euros - stop) <= 0.0287, "ecart maximal mesure : 2,8608 points"


def test_le_stop_n_est_PAS_converti_et_c_est_delibere():
    """Le poste a ete pris sur un PRIX ; un stop en euros se declencherait sur
    un mouvement de change qui ne dit rien de l'entreprise. On nomme la base,
    on ne change pas la regle."""
    etat = FL.fund_snapshot([], [], [])
    assert etat["fee_convention"]["stop_loss_currency_basis"] == "native_quote_currency"
    assert etat["fee_convention"]["decision"] == "#1317"


# ---------------------------------------------------------------------------
# Le troisieme point, LIVRE le 2026-12-25 (cf. test_d275_produit_de_sortie.py)
# ---------------------------------------------------------------------------

def test_fund_snapshot_reste_PURE_et_c_est_la_bonne_solution():
    """Le correctif n'a PAS donne de plan de division a cette fonction.

    Le troisieme point est livre, et il l'est en LISANT la valorisation de la
    seance de sortie — qui porte deja la quantite remise a l'echelle depuis
    D239 — plutot qu'en recalculant le produit. La fonction reste donc pure et
    garde sa signature.

    **Et c'est pour cela que le test qui figeait ici le constat << point ouvert
    >> etait mal vise** : il epinglait les PARAMETRES de `fund_snapshot`, donc
    il serait reste VERT apres le correctif, en continuant d'affirmer que le
    point n'etait pas fait. Un test qui epingle une signature teste la
    signature, pas le comportement — meme lecon que la constante lue des deux
    cotes en D278. Le comportement est verrouille dans
    `tests/test_d275_produit_de_sortie.py`, bout en bout, a travers le job.
    """
    import inspect

    params = set(inspect.signature(FL.fund_snapshot).parameters)
    assert params == {"proposals", "positions", "valuations", "limits"}


# ---------------------------------------------------------------------------
# Le VRAI chemin de code. Les tests ci-dessus prouvaient l'arithmetique ; ceux-ci
# prouvent le CORRECTIF. Ecrits apres qu'un defi eut fait tomber ZERO test :
# neutraliser la correction ne cassait rien, donc elle n'etait pas verrouillee.
# ---------------------------------------------------------------------------

from app.services.order_ticket import compute_order_ticket


def _ordres(ca_eur: float, frais: float = 1.0) -> list[dict]:
    """Des ordres payes qui portent `ca_eur` de chiffre d'affaires sur le mois.

    Forme exacte attendue par `_reconcile` : un BUY dont le brut est
    `quantity x unit_price` converti, et des frais non nuls.
    """
    return [
        {
            "id": 1,
            "transaction_type": "BUY",
            "date": "2026-12-01",
            "ticker": "EOG",
            "quantity": ca_eur,
            "unit_price": 1.0,
            "currency": "EUR",
            "fees": frais,
            "fx_rate_to_eur": 1.0,
            "net_cash_flow": -(ca_eur + frais),
        }
    ]


def _fiche(ca_eur: float, montant: float, frais: float = 1.0) -> dict:
    return compute_order_ticket(
        _ordres(ca_eur, frais),
        montant,
        month="2026-12",
        exchange=None,
        account_currency="EUR",
        order_currency="USD",
    )


def test_le_bareme_sert_son_total_HORS_COMMISSION():
    """La decomposition est SERVIE, pas recalculee ailleurs : le plancher se
    verifie depuis le payload, comme les trois composantes de la liquidite nette."""
    fiche = _fiche(150_000.0, 50_000.0)
    bareme = fiche["published_schedule"]
    commission = bareme["commission"]["fee_eur"]
    assert commission is not None and commission > 0
    assert bareme["total_eur"] == pytest.approx(
        commission + bareme["total_excluding_commission_eur"], abs=1e-4
    )


def test_le_plancher_SERVI_ne_compte_plus_la_commission_deux_fois():
    """Le coeur du correctif, sur le chemin reel.

    Le plancher doit valoir `max(paye, baremee) + le reste`, et NON la somme
    des deux commissions.
    """
    fiche = _fiche(150_000.0, 50_000.0, frais=200.0)
    bareme = fiche["published_schedule"]
    commission = bareme["commission"]["fee_eur"]
    paye = fiche["order_fee"]["observed_fee_eur"]
    plancher = fiche["complete_cost_lower_bound_eur"]
    reste = bareme["total_excluding_commission_eur"]
    assert plancher == pytest.approx(max(paye, commission) + reste, abs=1e-3)
    assert plancher < paye + commission + reste, "la commission comptait deux fois"


def test_le_plancher_SERVI_reste_une_BORNE_BASSE():
    """Jamais sous l'une des deux estimations : la garantie « ne peut que
    monter » doit survivre au correctif."""
    fiche = _fiche(150_000.0, 50_000.0, frais=200.0)
    bareme = fiche["published_schedule"]
    plancher = fiche["complete_cost_lower_bound_eur"]
    assert plancher >= (bareme["commission"]["fee_eur"] or 0.0)
    assert plancher >= (bareme["total_excluding_commission_eur"] or 0.0)


def test_le_cas_SOUS_LE_SEUIL_ne_bouge_pas():
    """Le defaut etait latent : sous 100 000 EUR de CA le bareme chiffre 0, donc
    le plancher servi est le meme avant et apres. C'est la moitie du controle."""
    fiche = _fiche(1_000.0, 1_000.0)
    bareme = fiche["published_schedule"]
    assert bareme["commission"]["fee_eur"] == 0.0
    paye = fiche["order_fee"]["observed_fee_eur"]
    assert fiche["complete_cost_lower_bound_eur"] == pytest.approx(
        paye + bareme["total_excluding_commission_eur"], abs=1e-4
    )


def test_le_verdict_SERVI_ne_conclut_plus_au_depassement_a_tort():
    """Le cas mesure : 150 000 EUR de CA, un ordre de 50 000 EUR, 200 EUR payes.

    1,1000 % servi avant contre 0,9000 % reel — donc un depassement affirme
    SOUS la limite, ce que la garantie « `false` jamais » interdit.
    """
    fiche = _fiche(150_000.0, 50_000.0, frais=200.0)
    ratio = fiche["complete_cost_lower_bound_ratio"]
    assert ratio == pytest.approx(0.009, abs=1e-6)
    assert ratio <= FEE_LIMIT_RATIO
    assert fiche["limit_exceeded"] is None, "aucun depassement ne doit etre conclu"
    # Et l\'ancien calcul l\'aurait conclu :
    bareme = fiche["published_schedule"]
    ancien = (200.0 + bareme["total_eur"]) / 50_000.0
    assert ancien == pytest.approx(0.011, abs=1e-6)
    assert ancien > FEE_LIMIT_RATIO


def test_un_VRAI_depassement_est_toujours_conclu():
    """Le correctif ne doit pas rendre la garde aveugle : `true` se conclut
    encore quand le cout reel depasse."""
    fiche = _fiche(500_000.0, 1_000.0, frais=200.0)
    assert fiche["complete_cost_lower_bound_ratio"] > FEE_LIMIT_RATIO
    assert fiche["limit_exceeded"] is True
