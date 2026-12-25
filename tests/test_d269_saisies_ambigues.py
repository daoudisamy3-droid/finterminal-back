"""D269 — une saisie ou « 1 » peut vouloir dire 1 % ou 100 %.

Trois points, et les deux premiers sont la MEME faute dans les deux sens.

**FRACTION** (`/dcf`) : 0,02 vaut 2 %, donc « 1 » pour 1 % devient **100 %**.
Mesure du 2026-12-25 en production, et elle se verifie dans le payload servi :

    ticker_dcf("EOG", revenue_growth=1)  ->  HTTP 200
    dcf_fcff.scenarios.central.value_per_share       =  94 424,36 USD
    dcf_fcff.scenarios.central.price                 =     147,72 USD
    dcf_fcff.scenarios.central.margin_of_safety_pct  =  63 821,17 %

Une valeur **639 fois le cours**, servie sans un seul drapeau.

**POURCENT** (le seuil d'un pari du comite) : 15 vaut 15 %, donc « 0.15 » pour
15 % devient **0,15 %** — un seuil qu'un rendement total franchit presque
surement, donc une affirmation decidee d'avance, exactement ce que la garde
voisine refuse deja pour l'autre borne.

**DEVISE** (`/sizing`) : `amount` est en USD quand toutes les autres sommes des
routes portefeuille sont en EUR et le DISENT (`amount_eur`,
`break_even_amount_eur`).
"""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routes.portfolio as portfolio_routes
from app.db.database import get_db
from app.services import fraction_inputs as F

#: Relevé RÉEL de `ticker_dcf("EOG", revenue_growth=1)`, production 2026-12-25.
EOG_VALEUR_PAR_ACTION = 94424.35625562059
EOG_COURS = 147.72
EOG_MARGE_SERVIE_PCT = 63821.17266153574


# ---------------------------------------------------------------------------
# La mesure, verifiable depuis le payload servi
# ---------------------------------------------------------------------------

def test_la_saisie_ambigue_servait_une_valeur_639_fois_le_cours():
    """La preuve tient entre deux champs du MEME payload : une contradiction
    verifiable, le seul type que la doctrine du depot autorise a trancher."""
    rapport = EOG_VALEUR_PAR_ACTION / EOG_COURS
    assert rapport == pytest.approx(639.2, abs=0.1)
    # Et la marge de securite servie EST cette arithmetique, a l'unite pres.
    marge = 100.0 * (EOG_VALEUR_PAR_ACTION - EOG_COURS) / EOG_COURS
    assert marge == pytest.approx(EOG_MARGE_SERVIE_PCT, rel=1e-9)
    assert marge > 60000.0


# ---------------------------------------------------------------------------
# Le module
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "valeur, attendu",
    [
        (0.0, F.PLAUSIBLE),
        (0.02, F.PLAUSIBLE),
        (0.15, F.PLAUSIBLE),
        (0.28, F.PLAUSIBLE),
        (0.49, F.PLAUSIBLE),
        (-0.3, F.PLAUSIBLE),
        (-0.49, F.PLAUSIBLE),
        (0.5, F.AMBIGUOUS),
        (0.97, F.AMBIGUOUS),
        (1.0, F.AMBIGUOUS),
        (-0.5, F.AMBIGUOUS),
        (-1.0, F.AMBIGUOUS),
        (None, F.NOT_A_NUMBER),
        (float("nan"), F.NOT_A_NUMBER),
        (float("inf"), F.NOT_A_NUMBER),
        (True, F.NOT_A_NUMBER),
    ],
    ids=["zero", "deux_pct", "quinze_pct", "marge", "juste_sous", "negatif",
         "negatif_sous", "seuil", "presque_un", "un", "moins_seuil", "moins_un",
         "none", "nan", "inf", "booleen"],
)
def test_la_bande_douteuse_en_FRACTION(valeur, attendu):
    assert F.check_fraction(valeur) == attendu


@pytest.mark.parametrize(
    "valeur, attendu",
    [
        (0.0, F.PLAUSIBLE),
        (1.0, F.PLAUSIBLE),
        (15.0, F.PLAUSIBLE),
        (-15.0, F.PLAUSIBLE),
        (-100.0, F.PLAUSIBLE),
        (0.15, F.AMBIGUOUS),
        (0.99, F.AMBIGUOUS),
        (-0.15, F.AMBIGUOUS),
        (None, F.NOT_A_NUMBER),
        (True, F.NOT_A_NUMBER),
    ],
    ids=["zero", "un_pct", "quinze", "moins_quinze", "moins_cent",
         "quinze_en_fraction", "presque_un", "negatif", "none", "booleen"],
)
def test_la_bande_douteuse_en_POURCENT(valeur, attendu):
    assert F.check_percent(valeur) == attendu


def test_zero_echappe_au_doute_dans_LES_DEUX_conventions():
    """Et il y echappe par ARITHMETIQUE, pas par indulgence : 0 % et 0,00 sont
    le meme nombre, donc la faute de convention n'y change rien."""
    assert F.check_fraction(0.0) == F.PLAUSIBLE
    assert F.check_percent(0.0) == F.PLAUSIBLE
    assert 0.0 * 100 == 0.0 / 100 == 0.0


def test_le_refus_NOMME_les_deux_lectures_et_ce_qu_il_faut_retaper():
    """Un refus qui dit seulement « hors bornes » fait retaper la meme valeur."""
    m = F.fraction_message("revenue_growth", 1.0)
    assert "revenue_growth" in m
    assert "FRACTION" in m
    assert "100 %" in m, "la lecture qu\'on a faite"
    assert "0.01" in m, "ce qu\'il faut saisir pour 1 %"
    p = F.percent_message("threshold", 0.15)
    assert "POURCENT" in p
    assert "0.15 %" in p and "saisissez 15" in p


def test_les_deux_conventions_sont_SYMETRIQUES_et_ne_se_recouvrent_pas():
    """Le point de fond : une meme valeur n\'est pas douteuse des deux cotes.

    0,15 est lisible en fraction (15 %) et douteux en pourcent ; 1,0 est
    douteux en fraction et lisible en pourcent. Une garde unique appliquee aux
    deux refuserait des valeurs justes dans la moitie des cas.
    """
    assert F.check_fraction(0.15) == F.PLAUSIBLE
    assert F.check_percent(0.15) == F.AMBIGUOUS
    assert F.check_fraction(1.0) == F.AMBIGUOUS
    assert F.check_percent(1.0) == F.PLAUSIBLE


# ---------------------------------------------------------------------------
# Le comite — le chemin REEL de validation
# ---------------------------------------------------------------------------

def _pari(**changements: Any) -> dict[str, Any]:
    from tests.test_committee_claims import GOOD

    base = dict(GOOD)
    base.update(changements)
    return base


@pytest.mark.parametrize("seuil", [0.15, -0.15, 0.5, 0.99, -0.99])
def test_le_comite_REFUSE_un_seuil_de_la_bande_douteuse(seuil):
    from app.services.committee_claims import CommitteeClaimError, validate_claim

    with pytest.raises(CommitteeClaimError) as e:
        validate_claim(_pari(threshold=seuil))
    assert "POURCENT" in str(e.value)


@pytest.mark.parametrize("seuil", [-15, -15.0, 15.0, 1.0, -1.0, 0, 0.0, -99.9])
def test_le_comite_ACCEPTE_les_seuils_lisibles(seuil):
    """La moitie du controle : une garde qui refuse aussi le juste n\'en est pas
    une. -15 est le seuil du pari reel deja enregistre."""
    from app.services.committee_claims import validate_claim

    out = validate_claim(_pari(threshold=seuil))
    assert out["threshold"] == float(seuil)


def test_la_garde_du_comite_ne_REMPLACE_pas_celle_de_moins_cent():
    """Les deux bornes sont gardees, chacune pour sa raison, et la premiere
    passe toujours en premier."""
    from app.services.committee_claims import CommitteeClaimError, validate_claim

    with pytest.raises(CommitteeClaimError) as e:
        validate_claim(_pari(threshold=-150.0))
    assert "-100" in str(e.value)


# ---------------------------------------------------------------------------
# `/sizing` — le chemin REEL de la route
# ---------------------------------------------------------------------------

@pytest.fixture()
def sizing_client(monkeypatch) -> TestClient:
    from tests.test_portfolio_sizing_route import RISK, SECTORS

    async def fake_risk(request: Any, db: Any) -> dict[str, Any]:
        return RISK

    async def fake_sectors(db: Any, tickers: Any) -> dict[str, str | None]:
        return {t: SECTORS.get(t) for t in tickers}

    monkeypatch.setattr(portfolio_routes, "get_risk", fake_risk)
    monkeypatch.setattr(portfolio_routes, "load_sector_map", fake_sectors)
    app = FastAPI()
    app.include_router(portfolio_routes.router)

    async def _db():
        yield None

    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_amount_usd_et_amount_donnent_LE_MEME_panier(sizing_client):
    """L\'alias n\'est un alias que s\'il rend exactement la meme chose."""
    a = sizing_client.get("/api/v1/portfolio/sizing?amount=10000").json()
    b = sizing_client.get("/api/v1/portfolio/sizing?amount_usd=10000").json()
    assert a["whole_shares"] == b["whole_shares"]
    assert a["whole_shares"] is not None, "le panier doit etre calcule"


def test_deux_valeurs_DIFFERENTES_sortent_en_422(sizing_client):
    """Un alias qui choisit en silence est pire que pas d\'alias du tout."""
    r = sizing_client.get(
        "/api/v1/portfolio/sizing?amount=10000&amount_usd=20000"
    )
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert "amount" in detail and "amount_usd" in detail
    assert "USD" in detail


def test_la_meme_valeur_deux_fois_PASSE(sizing_client):
    """Refuser la redondance inoffensive casserait un appelant qui migre."""
    r = sizing_client.get("/api/v1/portfolio/sizing?amount=10000&amount_usd=10000")
    assert r.status_code == 200
    assert r.json()["whole_shares"] is not None


def test_sans_montant_le_panier_reste_NULL(sizing_client):
    """Le defaut ne bouge pas : les deux parametres sont facultatifs."""
    body = sizing_client.get("/api/v1/portfolio/sizing").json()
    assert body["whole_shares"] is None


def test_la_description_d_amount_dit_sa_DEVISE_et_renvoie_a_l_alias():
    """C\'est la moitie du correctif : le nom reste faux, la description non."""
    import inspect

    from app.routes.portfolio import get_sizing

    params = inspect.signature(get_sizing).parameters
    assert "amount_usd" in params
    for nom in ("amount", "amount_usd"):
        d = params[nom].default.description or ""
        assert "USD" in d, nom
    assert "amount_usd" in (params["amount"].default.description or "")


# ---------------------------------------------------------------------------
# `/dcf` — le chemin REEL de la route. La garde tombe AVANT tout appel sortant,
# donc elle se teste sans aucun service : c\'est exactement ce qu\'on veut
# verifier, puisqu\'un refus apres un appel SEC serait un appel gaspille.
# ---------------------------------------------------------------------------

import app.routes.ticker as route_ticker


@pytest.fixture()
def dcf_client() -> TestClient:
    app = FastAPI()
    app.include_router(route_ticker.router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    "param, valeur",
    [
        (p, v)
        for p in ("revenue_growth", "operating_margin", "capex_pct_of_revenue",
                  "working_capital_pct_of_revenue")
        for v in (1, 0.5, 0.97)
    ]
    # Le cote negatif de la bande, sauf pour le capex : sa borne `ge=0.0` le
    # refuse AVANT la garde, et c\'est juste — un capex negatif serait un
    # encaissement. Une garde qui doublerait une borne existante masquerait
    # laquelle des deux a parle.
    + [
        (p, -0.5)
        for p in ("revenue_growth", "operating_margin",
                  "working_capital_pct_of_revenue")
    ],
)
def test_le_DCF_REFUSE_en_422_une_saisie_de_la_bande_douteuse(
    dcf_client, param, valeur
):
    """Les quatre parametres vises, sur toute la bande qu\'ils acceptent."""
    r = dcf_client.get(f"/api/v1/ticker/EOG/dcf?{param}={valeur}")
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert param in detail
    assert "FRACTION" in detail


def test_le_refus_du_DCF_arrive_AVANT_la_gate_de_couverture(dcf_client):
    """Sur un ticker hors couverture, c\'est bien 422 et pas 404 : la saisie est
    jugee avant la ressource. L\'ordre inverse dirait « ce titre n\'existe pas »
    a quelqu\'un dont le seul tort est une virgule mal placee.
    """
    r = dcf_client.get("/api/v1/ticker/AIXA.DE/dcf?revenue_growth=1")
    assert r.status_code == 422, r.text
    assert "revenue_growth" in r.json()["detail"]
    # Et sans la saisie fautive, le meme ticker ne sort PAS en 422 : il va
    # jusqu\'a la gate, qui leve `OutOfCoverageError`. Le routeur nu n\'a pas
    # le handler qui la traduit en 404 (il vit dans `app/main.py`), donc on
    # verifie l\'ORDRE, qui est ce que ce test protege, et pas le code final.
    r2 = dcf_client.get("/api/v1/ticker/AIXA.DE/dcf")
    assert r2.status_code != 422, (
        "sans saisie fautive, le refus ne doit PAS venir de la garde de saisie"
    )


def test_le_refus_du_DCF_arrive_AVANT_le_controle_d_horizon(dcf_client):
    """Meme raison, autre voisin : la saisie d\'abord."""
    r = dcf_client.get("/api/v1/ticker/EOG/dcf?revenue_growth=1&horizon_years=7")
    assert r.status_code == 422
    assert "revenue_growth" in r.json()["detail"]


@pytest.mark.parametrize("valeur", [0.02, 0.15, 0.49, -0.49, 0])
def test_le_DCF_LAISSE_PASSER_les_saisies_lisibles(dcf_client, valeur):
    """La moitie du controle. La route ira plus loin et echouera faute de
    services — ce qui compte est qu\'elle ne sorte PAS en 422 sur la saisie.
    """
    r = dcf_client.get(f"/api/v1/ticker/EOG/dcf?revenue_growth={valeur}")
    assert r.status_code != 422, r.text


def test_terminal_growth_n_a_PAS_la_garde_et_sa_raison_est_SERVIE(dcf_client):
    """Sa bande legitime est tout entiere sous le seuil, et une valeur trop
    haute y est deja ECRETEE visiblement par le taux sans risque — le
    plafonnement est un champ de la reponse. Une garde de plus y refuserait des
    valeurs que la route traite correctement.
    """
    import inspect

    from app.routes.ticker import get_discounted_cash_flow

    params = inspect.signature(get_discounted_cash_flow).parameters
    d = params["terminal_growth"].default.description or ""
    assert "capped_by_risk_free" in d
    assert "D269" in d
    # La borne haute de terminal_growth est sous le seuil d\'ambiguite.
    from app.services import dcf as dcf_module

    assert dcf_module.ERP_MAX < F.FRACTION_AMBIGUITY_THRESHOLD
