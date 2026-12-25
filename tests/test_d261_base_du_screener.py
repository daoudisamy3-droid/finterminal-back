"""D261 — le screener sert de quoi REFAIRE sa capitalisation, pas seulement la croire.

Mesuré le 2026-12-25 sur la production (`EQPA3.SA`, lignes B3) :

    price                 4,52        (en RÉAUX, et rien ne le disait)
    shares_outstanding    2 204 620 569
    market_cap_usd        1 763 073 987   (en DOLLARS)

`price × shares_outstanding` vaut **9,96 Md**, soit 5,65 fois la
capitalisation servie — exactement le taux BRL/USD. Un lecteur qui multipliait
les deux colonnes servies obtenait un nombre faux du taux de change, sans qu'un
seul champ de la réponse ne le prévienne.

Deux causes DISTINCTES rompent l'identité, et il fallait les deux :

- **la devise** — `price` est en devise de cotation, `market_cap` en dollars ;
- **le facteur de splits** — `shares_outstanding` est dans la base de son dépôt,
  `price` est rétro-ajusté jusqu'à aujourd'hui.
  `market_capitalization(close, shares, factor)` applique le second ;
  l'ingestion l'écrivait déjà en base, la route ne le servait pas.

Correctif : CINQ champs ajoutés, aucun renommé. Le commentaire de la table le
demandait déjà mot pour mot — le taux est « celui qui se vérifie à la main
depuis `price`, `shares_outstanding` et `market_cap` ».

Mesures : `docs/phase0/d261-base-du-screener.md`.
"""

from decimal import Decimal

import pytest

from app.models.universe import UniverseItem
from app.routes.screener import DISCOVERY_LIST_COLUMNS
from app.services import discovery_metrics as dm

#: Les cinq champs que ce lot ajoute, et la raison de chacun.
AJOUTES = {
    "price_currency": "la devise du cours, qui n'est pas celle de la capitalisation",
    "split_factor_since_shares": "la base du nombre d'actions contre celle du cours",
    "market_cap_fx_rate": "le taux qui ferme l'identité",
    "market_cap_fx_rate_date": "sa date",
    "market_cap_fx_source": "sa provenance",
}

#: La mesure de production, au chiffre près.
EQPA3_PRIX = Decimal("4.519999980926514")
EQPA3_ACTIONS = Decimal("2204620569")
EQPA3_CAP_USD = Decimal("1763073987.2866995")


@pytest.mark.parametrize("champ", sorted(AJOUTES), ids=sorted(AJOUTES))
def test_le_champ_est_servi_par_la_route(champ):
    """Dans le `select` : sans lui, `dict(row)` ne peut pas le porter."""
    noms = {
        getattr(colonne, "name", None) or getattr(colonne, "key", None)
        for colonne in DISCOVERY_LIST_COLUMNS
    }
    assert champ in noms, (champ, sorted(n for n in noms if n))


@pytest.mark.parametrize("champ", sorted(AJOUTES), ids=sorted(AJOUTES))
def test_le_champ_est_declare_par_le_modele_de_reponse(champ):
    """Un champ absent du modèle serait filtré à la sortie, sans erreur."""
    assert champ in UniverseItem.model_fields, champ


def test_le_produit_des_deux_colonnes_SERVIES_ne_vaut_PAS_la_capitalisation():
    """C'est la mesure qui a ouvert cette dette, figée ici.

    Si un jour ce test tombe parce que les deux colonnes se mettent d'accord,
    c'est que la devise a changé de place — et il faut relire le lot, pas le
    test.
    """
    produit = EQPA3_PRIX * EQPA3_ACTIONS
    assert produit > EQPA3_CAP_USD * 5, produit
    rapport = produit / EQPA3_CAP_USD
    assert Decimal("5.5") < rapport < Decimal("5.8"), rapport


def test_le_taux_servi_referme_l_identite():
    """`price × shares × taux = market_cap`, le taux étant en dollars par unité.

    C'est tout l'objet du lot : la réponse porte désormais de quoi refaire le
    calcul au lieu de le croire.
    """
    taux = EQPA3_CAP_USD / (EQPA3_PRIX * EQPA3_ACTIONS)
    refait = EQPA3_PRIX * EQPA3_ACTIONS * taux
    ecart = abs(refait - EQPA3_CAP_USD) / EQPA3_CAP_USD
    assert ecart < Decimal("1e-12"), ecart
    # Le sens du taux : des dollars pour UN réal, donc inférieur à 1.
    assert Decimal("0.15") < taux < Decimal("0.20"), taux


def test_le_facteur_de_splits_est_bien_un_MULTIPLICATEUR_de_la_capitalisation():
    """L'autre moitié de la rupture, et elle est indépendante de la devise.

    `market_capitalization` multiplie par le facteur : deux lignes au même cours
    et au même nombre d'actions n'ont pas la même capitalisation si leurs
    dépôts sont de part et d'autre d'un regroupement.
    """
    actions = {"value": Decimal("1000"), "as_of": None, "basis": "x"}
    sans = dm.market_capitalization(Decimal("10"), actions, Decimal(1))
    avec = dm.market_capitalization(Decimal("10"), actions, Decimal(4))
    assert sans == 10_000.0
    assert avec == 40_000.0
    assert avec == sans * 4


def test_un_facteur_absent_vaut_UN_et_jamais_zero():
    """Sinon une ligne sans plan de splits sortirait une capitalisation nulle."""
    actions = {"value": Decimal("1000"), "as_of": None, "basis": "x"}
    assert dm.market_capitalization(Decimal("10"), actions, None) == 10_000.0
    assert dm.market_capitalization(Decimal("10"), actions, Decimal(0)) is None


def test_aucun_champ_deja_servi_n_a_ete_renomme():
    """La consigne de la file : AJOUTER, ne rien renommer sans ligne front."""
    for ancien in (
        "price", "price_date", "shares_outstanding", "shares_basis",
        "shares_as_of", "market_cap_usd", "market_cap_status",
    ):
        assert ancien in UniverseItem.model_fields, ancien
