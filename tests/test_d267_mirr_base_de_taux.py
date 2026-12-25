"""D267 — l'€STR est en ACT/360 SIMPLE, le MIRR capitalise en ACT/365F.

Mesuré en production le 2026-12-25 (`/portfolio/performance`, flux réels
reconstruits et recoupés au MIRR servi **à 0,00e+00 près**) :

    €STR moyen servi          2,184890 %   (risk_free.day_count = ACT/360)
    pris tel quel comme effectif 2,184890 %
    equivalent annuel EFFECTIF   2,239885 %   -> +5,500 pb
    MIRR avant                  11,5260347428 %
    MIRR apres                  11,5577523599 %  -> +3,172 pb

**La contradiction était ÉCRITE DANS LE PAYLOAD** : la même réponse sert
`risk_free.day_count: "ACT/360"` et `mirr_day_count: "ACT/365F"`, la seconde
consommant le taux de la première sans le convertir. Le bloc d'hypothèses
annonçait même « €STR capitalisé par jour calendaire en ACT/360 » — ce que le
Sharpe fait (`growth *= 1 + rate / 100 / 360`) et que le MIRR ne faisait pas.
"""

from datetime import date

import pytest

from app.services import mirr as M
from app.services import portfolio_performance as pp

#: Le relevé de production du 2026-12-25, au chiffre près.
ESTR_SERVI_PCT = 2.18488995215311
EFFECTIF_ATTENDU_PCT = 2.239885
MIRR_AVANT_PCT = 11.5260347428
MIRR_APRES_PCT = 11.5577523599


def test_la_conversion_vaut_les_55_centiemes_de_point_de_base_mesures():
    """Le chiffre de la dette, au centième de point de base."""
    pose = ESTR_SERVI_PCT / 100.0
    juste = M.effective_annual_from_act360(pose)
    assert juste * 100 == pytest.approx(EFFECTIF_ATTENDU_PCT, abs=5e-7)
    assert (juste - pose) * 1e4 == pytest.approx(5.500, abs=0.001), "les 5,500 pb"


def test_un_taux_NUL_reste_exactement_nul():
    """Aucun taux fabriqué à partir de rien.

    `expm1`/`log1p` plutôt que `(1 + r/360) ** 365 - 1` : à taux nul la seconde
    forme peut rendre un epsilon, et un epsilon dans un taux sans risque est
    exactement le genre de chiffre qui ne se remarque pas.
    """
    assert M.effective_annual_from_act360(0.0) == 0.0


def test_un_taux_NEGATIF_reste_negatif():
    """La zone euro en a connu, et elle peut y revenir."""
    assert M.effective_annual_from_act360(-0.005) < -0.005
    assert M.effective_annual_from_act360(-0.005) * 100 == pytest.approx(-0.505665, abs=5e-7)


@pytest.mark.parametrize(
    "taux_pct, ecart_pb_attendu",
    [(1.50, 3.24), (2.50, 6.70), (3.00, 8.83), (4.00, 13.87)],
    ids=["1.5%", "2.5%", "3%", "4%"],
)
def test_l_ecart_CROIT_avec_le_niveau_du_taux(taux_pct, ecart_pb_attendu):
    """Ce n'est pas un biais constant : il double de 1,5 % à 4 %.

    Donc le lot ne se referme pas en disant « cinq points de base, négligeable »
    — le chiffre dépend du régime de taux, et le prochain cycle le fera monter.
    """
    pose = taux_pct / 100.0
    juste = M.effective_annual_from_act360(pose)
    assert (juste - pose) * 1e4 == pytest.approx(ecart_pb_attendu, abs=0.01)


def test_la_conversion_est_MONOTONE_et_ne_renverse_jamais_un_classement():
    """Un taux plus haut reste plus haut : la garde la plus simple, et utile.

    Si la conversion renversait l'ordre, deux portefeuilles comparés par leur
    MIRR changeraient de rang sans qu'aucun flux ne bouge.
    """
    bruts = [-0.01, 0.0, 0.005, 0.0218488995215311, 0.03, 0.05, 0.10]
    convertis = [M.effective_annual_from_act360(r) for r in bruts]
    assert convertis == sorted(convertis)


def test_le_diviseur_est_360_et_le_multiplicateur_365():
    """Les deux conventions sont NOMMÉES, pas enfouies dans une expression."""
    assert M.ESTR_DAY_COUNT_DAYS == 360.0
    assert M.ESTR_ASSUMPTION["day_count"] == "ACT/360"
    # Et le MIRR, lui, capitalise sur 365 : c'est l'écart qui fait la dette.
    assert M._DAYS_PER_YEAR == 365.0


def test_l_hypothese_DECLARE_la_conversion_quelle_applique():
    """Un payload qui convertit sans le dire sert un chiffre inexplicable."""
    methode = M.ESTR_ASSUMPTION["method"]
    assert "ACT/360" in methode and "ACT/365F" in methode
    assert "effective_annual_from_act360" in methode


def test_le_taux_SERVI_reste_celui_de_la_BCE_et_pas_le_converti():
    """Le piège que ce lot a failli introduire, et qu'un test existant a vu.

    Convertir le taux ANNONCÉ dans `mirr_rate_assumption.mean_annual_pct` le
    ferait mentir sur sa source : ce champ dit ce que la BCE publie. Seuls
    `mirr_finance_rate` et `mirr_reinvestment_rate` portent le taux employé.
    """
    flux = [(date(2026, 3, 3), -100.0), (date(2026, 12, 24), 130.0)]
    servi = ESTR_SERVI_PCT / 100.0
    employe = M.effective_annual_from_act360(servi)
    bloc = M.build_payload(
        flux,
        valuation_date=date(2026, 12, 24),
        finance_rate=employe,
        reinvestment_rate=employe,
        reference_rate=employe,
        reference_rate_as_published=servi,
        reference_first_date="2026-03-03",
        reference_last_date="2026-12-23",
    )
    assert bloc["mirr_rate_assumption"]["mean_annual_pct"] == pytest.approx(ESTR_SERVI_PCT)
    assert bloc["mirr_finance_rate"] == employe
    assert bloc["mirr_reinvestment_rate"] == employe
    assert bloc["mirr_finance_rate"] > bloc["mirr_rate_assumption"]["mean_annual_pct"] / 100


def test_sans_taux_publie_l_hypothese_retombe_sur_le_taux_EMPLOYE():
    """Rétrocompatibilité : un appelant qui ne convertit pas garde son contrat."""
    flux = [(date(2026, 3, 3), -100.0), (date(2026, 12, 24), 130.0)]
    bloc = M.build_payload(
        flux,
        valuation_date=date(2026, 12, 24),
        finance_rate=0.02,
        reinvestment_rate=0.02,
        reference_rate=0.02,
        reference_first_date="2026-03-03",
        reference_last_date="2026-12-23",
    )
    assert bloc["mirr_rate_assumption"]["mean_annual_pct"] == pytest.approx(2.0)


def test_le_deplacement_du_MIRR_mesure_sur_les_flux_REELS():
    """Les 3,172 pb, rejoués sur les flux réels du portefeuille.

    Les montants sont ceux de `typed_portfolio_cash_flows` sur les transactions
    de production, et la valeur terminale et la date de valorisation celles que
    `/summary` servait le 2026-12-25. Le MIRR « avant » recoupe le MIRR servi en
    production **à 0,00e+00**, ce qui prouve que ces flux sont bien les siens.
    """
    flux = FLUX_REELS + [(date(2026, 12, 24), 318.81312785855636)]
    pose = ESTR_SERVI_PCT / 100.0
    juste = M.effective_annual_from_act360(pose)
    avant, r1 = M.mirr(
        flux, finance_rate=pose, reinvestment_rate=pose, valuation_date=date(2026, 12, 24)
    )
    apres, r2 = M.mirr(
        flux, finance_rate=juste, reinvestment_rate=juste, valuation_date=date(2026, 12, 24)
    )
    assert r1 is None and r2 is None
    assert avant * 100 == pytest.approx(MIRR_AVANT_PCT, abs=5e-9), "le MIRR servi en production"
    assert apres * 100 == pytest.approx(MIRR_APRES_PCT, abs=5e-9)
    assert (apres - avant) * 1e4 == pytest.approx(3.172, abs=0.002), "les 3,172 pb"


#: Les flux EUR réels du portefeuille, tels que `typed_portfolio_cash_flows` les
#: rend sur les transactions de production du 2026-12-25. Figés ici pour que la
#: mesure se rejoue hors ligne.
FLUX_REELS: list[tuple[date, float]] = [
    (date(2026, 3, 3), -21.372500161785336),
    (date(2026, 3, 3), -50.37070838129568),
    (date(2026, 3, 5), 22.327992833274457),
    (date(2026, 3, 5), -35.27100946411023),
    (date(2026, 3, 5), -22.327992833274457),
    (date(2026, 3, 6), -21.536749846034184),
    (date(2026, 3, 10), -17.0),
    (date(2026, 3, 12), -11.99),
    (date(2026, 3, 12), -5.5),
    (date(2026, 3, 16), 85.77095980573078),
    (date(2026, 4, 16), 0.5588880386955944),
    (date(2026, 4, 20), -21.29250018173969),
    (date(2026, 4, 20), -21.2754661815943),
    (date(2026, 5, 6), -25.606501650809776),
    (date(2026, 5, 19), 0.11),
    (date(2026, 6, 8), -17.357199891494325),
    (date(2026, 7, 15), 0.08752999756357022),
    (date(2026, 8, 3), 0.277199993101895),
    (date(2026, 8, 5), -65.01666282203765),
    (date(2026, 8, 6), 37.85468629174325),
    (date(2026, 8, 6), -0.9690799690686273),
    (date(2026, 9, 1), -36.6),
    (date(2026, 9, 9), -56.83805554332292),
]


def test_les_flux_figes_sont_bien_ceux_du_portefeuille():
    """Garde-fou : 23 flux — 16 sorties de poche, 7 rentrées (ventes et dividendes)."""
    assert len(FLUX_REELS) == 23
    negatifs = [m for _, m in FLUX_REELS if m < 0]
    positifs = [m for _, m in FLUX_REELS if m > 0]
    assert len(negatifs) == 16 and len(positifs) == 7
