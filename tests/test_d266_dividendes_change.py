"""D266 — chaque dividende au change de SON jour, et plus jamais deux chiffres.

Mesuré le 2026-12-25 sur le portefeuille réel (`/portfolio/transactions`) :
`dividends_eur` convertissait les dividendes de la ligne au taux d'achat MOYEN
PONDÉRÉ, soit le taux d'une AUTRE opération à une AUTRE date.

    RIO : servi 0,567884 EUR | juste 0,558888 EUR | -1,584 %
    EOG : servi 0,272544 EUR | juste 0,277200 EUR | +1,708 %
    TOTAL : -0,004340 EUR

Les deux écarts sont de SIGNE OPPOSÉ : le total ne bouge que de quatre
dixièmes de centime pour deux lignes fausses de 1,6 à 1,7 % chacune. C'est la
forme la plus discrète du chiffre faux — un total juste par compensation.

Et la MÊME réponse servait déjà l'autre chiffre : les flux du XIRR et
`all_lines` prennent `_fx_for(tx)` depuis toujours.
"""

import pytest

from app.services import portfolio_engine as E
from app.services.portfolio_service import SUMMARY_SHAPE_VERSION

#: Les achats RIO réels, au dollar et au taux près (production, 2026-12-25).
RIO_ACHATS = [
    (0.265625, 93.44, 1.16, 0.8594300551683779),
    (0.27606007, 90.56, 0.0, 0.8614699938413674),
]
#: Le dividende RIO réel et le taux de SON jour de paiement.
RIO_DIVIDENDE = (0.66, 0.8468000586296885)


def _ligne(achats, dividendes, ticker="RIO", devise="USD"):
    """Les transactions d'une ligne, dans la forme que le moteur attend."""
    txs = []
    for i, (q, p, f, fx) in enumerate(achats):
        txs.append({
            "date": f"2026-03-{5 + i:02d}", "transaction_type": "BUY", "ticker": ticker,
            "quantity": q, "unit_price": p, "fees": f, "currency": devise,
            "fx_rate_to_eur": fx,
        })
    for j, (montant, fx) in enumerate(dividendes):
        txs.append({
            "date": f"2026-04-{16 + j:02d}", "transaction_type": "DIVIDEND",
            "ticker": ticker, "dividend_amount": montant, "fees": 0,
            "currency": devise, "fx_rate_to_eur": fx,
        })
    return txs


def _position(txs, ticker="RIO"):
    res = E.compute_positions(txs)
    toutes = res["open_positions"] + res["closed_positions"]
    return next(p for p in toutes if p["ticker"] == ticker)


def test_le_dividende_RIO_vaut_le_taux_de_SON_jour_et_pas_celui_des_achats():
    """Le chiffre de la dette, au centième de centime."""
    pos = _position(_ligne(RIO_ACHATS, [RIO_DIVIDENDE]))
    montant, taux_du_jour = RIO_DIVIDENDE
    assert pos["dividends_received_eur"] == pytest.approx(montant * taux_du_jour, rel=1e-12)
    assert pos["dividends_received_eur"] == pytest.approx(0.558888, abs=5e-7)

    # Et le chiffre d'AVANT, celui qu'on vient de retirer, est bien différent.
    faux = montant * pos["weighted_fx_rate"]
    assert faux == pytest.approx(0.567884, abs=5e-7)
    ecart = pos["dividends_received_eur"] / faux - 1
    assert ecart == pytest.approx(-0.01584, abs=5e-5), "les -1,58 % mesurés sur RIO"


def test_DEUX_dividendes_a_DEUX_taux_ne_se_moyennent_PAS():
    """Le cas que le taux unique ne peut pas rendre, et la raison du lot.

    Deux dividendes identiques payés à des taux très différents : le total juste
    est la somme des deux produits, jamais le produit de la somme par un taux
    moyen quelconque.
    """
    txs = _ligne(RIO_ACHATS, [(1.00, 0.80), (1.00, 0.95)])
    pos = _position(txs)
    assert pos["dividends_received_native"] == pytest.approx(2.00)
    assert pos["dividends_received_eur"] == pytest.approx(1.75, rel=1e-12)
    # Au taux d'achat pondéré (~0,8604), les 2,00 $ auraient fait 1,72 EUR.
    assert 2.00 * pos["weighted_fx_rate"] == pytest.approx(1.7209, abs=1e-4)
    assert pos["dividends_received_eur"] != pytest.approx(2.00 * pos["weighted_fx_rate"])


def test_UN_dividende_sans_taux_rend_le_total_NUL_et_pas_PLUS_PETIT():
    """Doctrine `null != 0`, et le piège est l'addition partielle.

    Additionner ce qu'on sait convertir donnerait un total plus petit que la
    réalité, sans rien pour le signaler — exactement ce que `fees_eur` et
    `weighted_fx_rate` refusent déjà.
    """
    txs = _ligne(RIO_ACHATS, [(0.66, 0.8468000586296885), (0.50, None)])
    pos = _position(txs)
    assert pos["dividends_received_native"] == pytest.approx(1.16)
    assert pos["dividends_received_eur"] is None, "jamais 0,558888 pour 1,16 $ reçus"


def test_une_ligne_en_EUROS_vaut_son_montant_nominal():
    """Le contrôle qui prouve que l'écart mesuré est bien le CHANGE.

    AIXA est en euros : les deux règles y coïncident exactement. Si ce test
    tombait, l'écart des lignes en dollars ne serait pas imputable au change.
    """
    txs = _ligne(
        [(0.52875082, 30.26, 1.0, 1.0)], [(0.11, 1.0)], ticker="AIXA", devise="EUR"
    )
    pos = _position(txs, "AIXA")
    assert pos["dividends_received_eur"] == pytest.approx(0.11, rel=1e-12)
    assert pos["dividends_received_eur"] == pytest.approx(
        pos["dividends_received_native"] * pos["weighted_fx_rate"], rel=1e-12
    )


def test_aucun_dividende_vaut_ZERO_et_non_NUL():
    """Un fait mesuré, pas une absence : la ligne n'a rien détaché."""
    pos = _position(_ligne(RIO_ACHATS, []))
    assert pos["dividends_received_native"] == 0.0
    assert pos["dividends_received_eur"] == 0.0


def test_le_moteur_et_les_flux_du_XIRR_disent_DESORMAIS_le_MEME_chiffre():
    """La contradiction interne que le lot referme.

    `build_cash_flows` convertit chaque dividende par `_fx_for(tx)` depuis
    toujours. Le résumé servait l'autre chiffre dans le même payload.
    """
    txs = _ligne(RIO_ACHATS, [RIO_DIVIDENDE])
    pos = _position(txs)
    flux, _, _ = E.typed_portfolio_cash_flows(txs)
    dividendes_du_xirr = sum(m for _, m, t in flux if t == "DIVIDEND")
    assert pos["dividends_received_eur"] == pytest.approx(dividendes_du_xirr, rel=1e-12)


def test_la_version_de_forme_a_bouge_avec_la_regle():
    """Un changement de contrat se date."""
    assert SUMMARY_SHAPE_VERSION == "v21"
