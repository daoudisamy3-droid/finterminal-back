"""D263 — les notices MCP disent-elles l'unité que le code sert ?

Dans ce dépôt une description d'outil est une GARANTIE. Ces tests comparent
chaque phrase d'unité au code qui produit le chiffre, pour qu'une notice ne
puisse plus dériver sans qu'un test casse.

Mesures : `docs/phase0/d263-unites-notices-mcp.md`.
"""

import asyncio
import inspect
import re

import pytest

from app.mcp_server import build_server


def _notices() -> dict[str, str]:
    outils = asyncio.run(build_server().list_tools())
    return {o.name: (o.description or "") for o in outils}


NOTICES = _notices()


def test_portfolio_summary_dit_que_ses_pct_sont_des_FRACTIONS():
    """Mesuré : `_pct` rend `numerator / denominator`, sans ×100.

    La notice citait « un secteur à 43,90 % » pour un champ servi `0.439`. Un
    agent qui recopie le nombre derrière un signe % se trompe d'un facteur 100.
    """
    from app.services.portfolio_service import PortfolioService

    source = inspect.getsource(PortfolioService._pct)
    assert "100" not in source, "si `_pct` multiplie, cette notice est à refaire"

    notice = NOTICES["portfolio_summary"]
    assert "FRACTION" in notice
    assert "0.439" in notice, "l'exemple doit porter la valeur SERVIE"


def test_le_secteur_est_une_fraction_dans_le_code_qui_le_calcule():
    from app.services import portfolio_service

    source = inspect.getsource(portfolio_service.compute_sector_exposure)
    assert '"pct": (value / total)' in source


def test_goal_simulator_dit_que_son_taux_se_SAISIT_en_pour_cent():
    """Et qu'il REND du pour cent aussi — mesuré, les trois `*_pct` ont un ×100.

    Une première rédaction de ce lot affirmait l'inverse (« des fractions comme
    partout ailleurs »). C'est faux : cet outil est en pour cent des deux
    côtés, et c'est l'exception dans sa famille.
    """
    from app.services import goal_simulator

    source = inspect.getsource(goal_simulator)
    assert "annual_pct / 100.0" in source
    # Cinq lignes portent un `*_pct` : le cas `None`, le RENVOI du paramètre
    # d'entrée (déjà en pour cent — c'est tout l'objet de la notice), et trois
    # taux CALCULÉS. Les trois calculés portent tous un ×100.
    lignes = [l.strip() for l in source.splitlines() if '_pct": ' in l]
    assert len(lignes) == 5, lignes
    calcules = [
        l for l in lignes
        if '_pct": None' not in l
        and '"annual_rate_pct": annual_rate_pct' not in l
    ]
    assert len(calcules) == 3, calcules
    for ligne in calcules:
        assert "100" in ligne, ligne

    notice = NOTICES["goal_simulator"]
    assert "EN POUR CENT" in notice
    assert "annual_rate_pct / 100" in notice, "la formule doit porter sa division"


def test_ticker_ratios_nomme_l_unite_de_CHAQUE_champ():
    """Les champs sont relayés tels quels : leur unité est celle de la source.

    Mesuré sur KO et EOG — les marges et `payoutRatio` sont des fractions,
    `dividendYield` (2,25) et `debtToEquity` (107,449) sont déjà en pour cent.
    Le suffixe ne dit rien, d'où la liste explicite.
    """
    notice = NOTICES["ticker_ratios"]
    for champ in (
        "profitMargins", "operatingMargins", "grossMargins", "returnOnAssets",
        "returnOnEquity", "payoutRatio", "dividendYield", "debtToEquity",
        "trailingPE", "priceToBook", "currentRatio", "quickRatio", "beta",
    ):
        assert champ in notice, champ
    assert "FRACTIONS" in notice
    assert "POUR CENT" in notice
    assert "107.449" in notice, "la mesure, pas une affirmation"


def test_les_parametres_de_taux_du_DCF_sont_dits_EN_FRACTION():
    """Les bornes de la route le prouvent ; la notice MCP ne le disait pas.

    D269 : ce test lisait le CODE SOURCE de la route, et une chaîne littérale
    du fichier. Il a cassé au lot suivant pour la seule raison que la phrase
    avait été réécrite, alors que le contrat qu'il protège s'était RENFORCÉ.
    Il lit désormais la DESCRIPTION SERVIE, par la signature de la route — ce
    que le client reçoit, pas ce que le fichier contient.
    """
    import inspect as _inspect

    from app.routes.ticker import get_discounted_cash_flow

    params = _inspect.signature(get_discounted_cash_flow).parameters
    for nom in (
        "terminal_growth", "equity_risk_premium", "cost_of_debt",
        "revenue_growth", "operating_margin", "capex_pct_of_revenue",
        "working_capital_pct_of_revenue",
    ):
        assert nom in params, nom
        description = params[nom].default.description or ""
        assert "FRACTION" in description.upper(), (nom, description)

    notice = NOTICES["ticker_dcf"]
    assert "EN FRACTION" in notice
    for param in (
        "terminal_growth", "equity_risk_premium", "cost_of_debt",
        "revenue_growth", "operating_margin", "capex_pct_of_revenue",
        "working_capital_pct_of_revenue",
    ):
        assert param in notice, param


def test_l_ecart_estime_de_la_fiche_d_ordre_est_dit_FRACTION():
    from app.services import spread_edge

    source = inspect.getsource(spread_edge)
    assert "math.sqrt(square)" in source
    assert "* 100" not in source, "si la source passe en %, cette notice est à refaire"

    notice = NOTICES["portfolio_order_ticket"]
    assert "FRACTION" in notice
    assert "0.0014" in notice


def test_le_brut_attendu_avertit_que_sa_devise_n_est_pas_celle_de_l_etiquette():
    from app.services import dividend_reconciliation

    source = inspect.getsource(dividend_reconciliation)
    assert '"gross_expected": row["gross_due_native"]' in source

    notice = NOTICES["portfolio_missing_dividends"]
    # D273 a posé le contrôle que D269 réclamait : la notice ne dit plus « attention,
    # rien ne vérifie », elle nomme le statut servi. Ce qui reste épinglé : que la
    # devise des ORDRES et celle de COTATION y soient distinguées, et que `unknown`
    # y soit dit « pas un accord » (deux sources muettes ne se confirment pas).
    assert "ORDRES" in notice and "COTATION" in notice
    assert "D273" in notice, "le contrôle de devise doit être nommé"
    assert "currency_status" in notice
    assert "PAS un accord" in notice


def test_le_tear_sheet_NE_SERT_NI_ROE_NI_MARGES_et_ne_les_annonce_pas():
    """Point (7) de la file : FAUX POSITIF, et ce test fige la mesure.

    Les 26 concepts ne portent ni ROE ni marges ; la seule mention de
    `profitMargins` dans la notice est la RAISON d'un P/E absent, ce qui est
    exact. On ne répare pas ce qui n'est pas cassé — mais on l'épingle, pour
    que la prochaine lecture de cette ligne de file n'y revienne pas.
    """
    from app.services.tear_sheet import RUBRICS

    concepts = [c for rubrique in RUBRICS.values() for c in rubrique]
    assert len(concepts) == 26, len(concepts)
    for interdit in ("roe", "profit_margin", "gross_margin", "operating_margin"):
        assert interdit not in concepts, interdit

    notice = NOTICES["ticker_tear_sheet"]
    assert "non_positive_earnings" in notice
    # `profitMargins` n'y est cité QUE comme raison, jamais comme chiffre servi.
    assert "la marge nette servie" in notice
