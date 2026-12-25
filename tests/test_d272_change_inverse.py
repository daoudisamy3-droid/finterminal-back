"""D272 — un taux de change saisi A L'ENVERS entrait sans aucun controle.

Mesure du 2026-12-25 sur la PRODUCTION (`/portfolio/fx/eurusd` et les 46
transactions reelles). `/portfolio/fx/eurusd` sert deux nombres, et l'ordre
pique : `rate` (1,0715816, USD par EUR) **avant** `usd_to_eur` (0,9332, EUR par
USD). Coller le premier multiplie par **R au carre**, R etant le taux EUR/USD.
"""

import pytest

from app.services import fx_sanity as S

#: Les 17 taux distincts des 46 transactions reelles, releves le 2026-12-25.
TAUX_REELS = [
    0.8468000586296885, 0.8512499772945425, 0.8517000072695876,
    0.8535500550269925, 0.8549000064714134, 0.8560500277420521,
    0.859099993097384, 0.8594300551683779, 0.8614699938413674,
    0.8652499723827028, 0.866249978443422, 0.8663100057956359,
    0.8671200696457407, 0.8678599945747163, 0.8718199533358623,
    0.874499998019278, 0.875299975635702,
]
#: `/portfolio/fx/eurusd` du 2026-12-25.
SPOT_RATE = 1.0715816
SPOT_USD_TO_EUR = 0.9332000474812184


def test_les_deux_bandes_ne_se_CHEVAUCHENT_PAS():
    """La mesure qui AUTORISE le controle, et sans laquelle il devinerait.

    Si les taux reels et leurs inverses se recouvraient, aucune garde ne
    pourrait distinguer les deux sens, et il faudrait se taire partout.
    """
    bas, haut = min(TAUX_REELS), max(TAUX_REELS)
    inv_bas, inv_haut = 1 / haut, 1 / bas
    assert (bas, haut) == pytest.approx((0.846800, 0.875300), abs=1e-6)
    assert (inv_bas, inv_haut) == pytest.approx((1.142465, 1.180916), abs=1e-6)
    assert haut < inv_bas, "les bandes se chevauchent : le controle ne peut pas trancher"
    assert inv_bas - haut == pytest.approx(0.267165, abs=1e-6)


@pytest.mark.parametrize("taux", TAUX_REELS, ids=[f"{t:.4f}" for t in TAUX_REELS])
def test_AUCUN_taux_reel_du_portefeuille_n_est_refuse(taux):
    """Onze gardes avaient ete ajoutees d'un coup ; la premiere question est
    toujours ce qu'elles cassent. Ici : rien, sur les 17 taux reels."""
    statut, _ = S.check_manual_fx_rate(taux, taux)
    assert statut == S.PLAUSIBLE


@pytest.mark.parametrize("taux", TAUX_REELS, ids=[f"{t:.4f}" for t in TAUX_REELS])
def test_l_INVERSE_de_chaque_taux_reel_est_refuse(taux):
    """L'autre moitie : la garde voit l'inversion sur les 17, pas sur 1."""
    statut, ecart = S.check_manual_fx_rate(1 / taux, taux)
    assert statut == S.INVERTED
    # L'ecart rendu est bien celui du taux SAISI, pas celui de son inverse.
    assert ecart == pytest.approx((1 / taux) / taux - 1.0)


def test_l_erreur_est_le_CARRE_du_taux_et_c_est_une_identite():
    """Pas une approximation : on divise par 1/R au lieu de multiplier par 1/R."""
    for R in (0.95, 1.0, 1.0715816, 1.10, 1.17, 1.25):
        juste = 1.0 / R          # EUR par USD, le bon sens
        faux = R                 # ce qu'on colle depuis `rate`
        assert faux / juste == pytest.approx(R * R, rel=1e-12)
    assert SPOT_RATE * SPOT_RATE == pytest.approx(1.148287, abs=1e-6)
    assert SPOT_RATE / SPOT_USD_TO_EUR == pytest.approx(1.148287, abs=1e-6)


def test_la_ligne_RIO_REELLE_passe_de_43_86_a_59_25_euros():
    """Le chiffre qui dit l'enjeu, sur le portefeuille reel et pas un exemple."""
    lignes = [
        (0.265625, 93.44, 1.16, 0.8594300551683779),
        (0.27606007, 90.56, 0.0, 0.8614699938413674),
    ]
    juste = sum((q * p + f) * t for q, p, f, t in lignes)
    faux = sum((q * p + f) * (1 / t) for q, p, f, t in lignes)
    assert juste == pytest.approx(43.864743, abs=1e-6)
    assert faux == pytest.approx(59.249499, abs=1e-6)
    assert faux / juste - 1 == pytest.approx(0.3507, abs=1e-4)


def test_a_la_PARITE_le_controle_se_TAIT_au_lieu_de_deviner():
    """R vaut 1/R a la parite : les deux sens sont indistinguables.

    Meme forme que `ratio_too_small_to_judge` de `previous_close_check` — on
    nomme ce qu'on ne peut pas trancher.
    """
    statut, ecart = S.check_manual_fx_rate(1.05, 1.001)
    assert statut == S.TOO_CLOSE_TO_PARITY
    assert ecart is not None
    # Et a la parite EXACTE, l'inversion ne change rien, donc rien a refuser.
    assert S.check_manual_fx_rate(1.0, 1.0)[0] == S.PLAUSIBLE


def test_la_bande_de_parite_est_CALCULEE_pas_choisie_au_doigt():
    """Hors de la bande, un taux et son inverse sont separables ; dedans, non.

    C'est ce qui garantit que le silence a la parite est structurel et non une
    precaution ajoutee apres coup.
    """
    assert S.PARITY_BAND > 2 * S.TOLERANCE * 0.5
    for ref in (1.0, 1.005, 1.01, 0.995, 0.99):
        assert abs(ref - 1.0) < S.PARITY_BAND
        # dans la bande, le taux et son inverse sont a moins de 2 tolerances
        assert abs((1 / ref) / ref - 1.0) < 4 * S.TOLERANCE + 1e-9


def test_une_reference_ABSENTE_laisse_PASSER_le_taux():
    """L'echappatoire de la panne doit survivre a sa propre garde.

    `fx_rate_to_eur` existe pour passer outre une source muette : exiger cette
    source pour valider le contournement serait une regression.
    """
    for ref in (None, 0, -1, float("nan"), float("inf"), True, "0.93"):
        statut, ecart = S.check_manual_fx_rate(0.9332, ref)
        assert statut == S.REFERENCE_UNAVAILABLE, ref
        assert ecart is None


def test_un_taux_ABERRANT_est_nomme_mais_PAS_refuse():
    """On ne refuse que l'inversion : elle seule est verifiable.

    Un taux de courtier n'est pas le fixing BCE, et refuser l'ecart punirait
    des saisies justes. Le depot ne flague que des contradictions entre champs.
    """
    statut, ecart = S.check_manual_fx_rate(0.5, 0.9332)
    assert statut == S.FAR_FROM_REFERENCE
    assert ecart == pytest.approx(0.5 / 0.9332 - 1.0)
    assert statut != S.INVERTED


def test_la_TOLERANCE_reste_tres_en_dessous_de_l_ecart_des_bandes():
    """Une tolerance trop large aveuglerait la garde sur ce qu'elle existe pour
    voir : 2 % contre les 26,7 points qui separent les deux bandes."""
    ecart_des_bandes = 1 / max(TAUX_REELS) - max(TAUX_REELS)
    assert S.TOLERANCE == 0.02
    assert S.TOLERANCE * 10 < ecart_des_bandes


def test_le_message_du_refus_donne_LE_BON_NOMBRE():
    """Un refus qui dit « invalide » laisse recoller le meme nombre."""
    msg = S.inversion_message(1.0715816, 0.9332, "USD")
    assert "USD" in msg
    assert repr(1.0 / 1.0715816) in msg, "le message doit servir la valeur A SAISIR"
    assert "0.9332" in msg
    assert "35,07" in msg


def test_un_taux_SAISI_illisible_ne_fait_pas_lever():
    """La garde ne doit jamais etre la cause d'une 500."""
    for mauvais in (None, 0, -0.5, float("nan"), True, "x", [], {}):
        statut, _ = S.check_manual_fx_rate(mauvais, 0.9332)
        assert statut == S.REFERENCE_UNAVAILABLE, mauvais


def test_les_cinq_statuts_sont_DISTINCTS():
    """Cinq causes, cinq noms : elles ne se corrigent pas de la meme facon."""
    statuts = {
        S.PLAUSIBLE, S.INVERTED, S.FAR_FROM_REFERENCE,
        S.TOO_CLOSE_TO_PARITY, S.REFERENCE_UNAVAILABLE,
    }
    assert len(statuts) == 5
    assert statuts == {
        "plausible", "inverted", "far_from_reference",
        "too_close_to_parity_to_judge", "reference_unavailable",
    }


# ---------------------------------------------------------------------------
# La ROUTE, et non plus le seul module : c'est le cablage qui protege la base.
# ---------------------------------------------------------------------------

import asyncio
from datetime import date
from typing import Any

from fastapi import HTTPException

from app.routes.portfolio import (
    TransactionIn,
    TransactionRestoreIn,
    _resolved_fields,
)


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


class _FauxFX:
    """La jambe de change, avec son taux EUR/USD et sa panne."""

    def __init__(self, eurusd: float | None = 1.1638, leve: bool = False) -> None:
        self._eurusd = eurusd
        self._leve = leve

    async def get_eurusd_rate_at_date(self, _d: date) -> tuple[float, str] | None:
        if self._leve:
            raise RuntimeError("source muette")
        if self._eurusd is None:
            return None
        return self._eurusd, "auto_bce"

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return None if not eurusd else 1.0 / eurusd


def _ligne(**o: Any) -> dict[str, Any]:
    """La ligne RIO reelle du 2026-03-05, dont le taux enregistre est 0,85943."""
    p = {
        "date": "2026-03-05",
        "transaction_type": "BUY",
        "ticker": "RIO",
        "company": "Rio Tinto",
        "isin": "US7672041008",
        "quantity": 0.265625,
        "unit_price": 93.44,
        "currency": "USD",
        "fees": 1.16,
        "net_cash_flow": -25.98,
    }
    p.update(o)
    return p


def test_la_ROUTE_refuse_le_taux_inverse_en_422():
    """Le cablage, pas le module : sans lui la garde ne protege rien."""
    paye = TransactionIn(**_ligne(fx_rate_to_eur=1.1638))
    with pytest.raises(HTTPException) as pris:
        _run(_resolved_fields(paye, _FauxFX(eurusd=1.1638)))
    assert pris.value.status_code == 422
    assert "INVERSE" in pris.value.detail
    assert repr(1.0 / 1.1638) in pris.value.detail


def test_la_ROUTE_accepte_le_taux_dans_le_BON_sens():
    """L'autre moitie, et la plus importante : ne rien casser."""
    paye = TransactionIn(**_ligne(fx_rate_to_eur=0.8594300551683779))
    champs = _run(_resolved_fields(paye, _FauxFX(eurusd=1.1638)))
    assert champs["fx_rate_to_eur"] == 0.8594300551683779
    assert champs["fx_rate_source"] == "manual"


def test_une_RESTAURATION_n_est_JAMAIS_jugee():
    """`TransactionRestoreIn` rejoue l'existant, et le tout ou rien ferait
    echouer un dump entier pour une ligne ancienne. Meme arbitrage que la
    12e garde : la garde vaut pour les ecritures futures."""
    paye = TransactionRestoreIn(**_ligne(fx_rate_to_eur=1.1638, id=5))
    champs = _run(_resolved_fields(paye, _FauxFX(eurusd=1.1638)))
    assert champs["fx_rate_to_eur"] == 1.1638, "une sauvegarde doit revenir intacte"


def test_une_SOURCE_MUETTE_laisse_passer_le_taux_manuel():
    """L'echappatoire de la panne survit a sa propre garde — les deux formes
    de panne : la source qui rend `None`, et la jambe qui LEVE."""
    for faux in (_FauxFX(eurusd=None), _FauxFX(leve=True)):
        paye = TransactionIn(**_ligne(fx_rate_to_eur=1.1638))
        champs = _run(_resolved_fields(paye, faux))
        assert champs["fx_rate_to_eur"] == 1.1638
        assert champs["fx_rate_source"] == "manual"


def test_une_ligne_en_EUROS_ne_passe_meme_pas_par_la_garde():
    """EUR vaut 1,0 : il n'y a rien a inverser, et aucun appel a faire."""
    paye = TransactionIn(**_ligne(currency="EUR", fx_rate_to_eur=None))
    champs = _run(_resolved_fields(paye, _FauxFX(leve=True)))
    assert champs["fx_rate_to_eur"] == 1.0


def test_un_taux_AUTOMATIQUE_n_est_pas_juge_contre_lui_meme():
    """Il EST la reference : se comparer a soi-meme n'apprend rien."""
    paye = TransactionIn(**_ligne(fx_rate_to_eur=None))
    champs = _run(_resolved_fields(paye, _FauxFX(eurusd=1.1638)))
    assert champs["fx_rate_to_eur"] == pytest.approx(1.0 / 1.1638)
    assert champs["fx_rate_source"] == "auto_bce"
