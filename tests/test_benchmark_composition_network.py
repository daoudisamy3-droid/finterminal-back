"""Remesure LIVE de `funds_data` — hors CI, marqué `network`.

Ce fichier ne verrouille aucune valeur : il verrouille les trois FORMES de
réponse mesurées le 2026-10-04, parce que ce sont elles qui fondent la garde.
Un poids sectoriel bouge à chaque rééquilibrage ; le fait que
`funds_data.description` réponde sur une action ordinaire, lui, ne doit pas
bouger sans qu'on le sache.

`docs/phase0/benchmark-isdw-composition.md` porte le relevé complet.

**Aucun appel ne passe `repair=True`** : il plante sur cette pile
(`ValueError: output array is read-only`) et `funds_data` n'est pas une série
de prix.
"""

from __future__ import annotations

import asyncio

import pytest

from app.config_portfolio import PORTFOLIO_BENCHMARK
from app.exceptions import NotAFundError, TickerNotFoundError
from app.services import benchmark_composition as BC
from app.services.yfinance_service import YFinanceService

pytestmark = pytest.mark.network


class _NoCache:
    async def get(self, *_a, **_k):
        return None

    async def set(self, *_a, **_k):
        return None


def _service() -> YFinanceService:
    return YFinanceService(_NoCache())


def run(coro):
    return asyncio.run(coro)


def test_the_benchmark_really_is_a_fund_and_serves_the_four_usable_blocks():
    """Le symbole déclaré dans `PORTFOLIO_BENCHMARK` répond en fonds.

    Si ce test tombe, c'est la CONFIGURATION qu'il faut lire — pas ce
    chantier : `ISDW.AS` et `ISDW.MI`, mesurés absents, sont les voisins dans
    lesquels il serait facile de glisser.
    """
    service = _service()
    try:
        raw = run(service.get_funds_data(PORTFOLIO_BENCHMARK["symbol"]))
    finally:
        run(service.close())

    weights = raw["sector_weightings"]
    assert len(weights) == 11
    # La TABLE couvre ce que la source sert réellement, aujourd'hui encore.
    assert set(weights) == set(BC.YAHOO_TO_GICS)
    assert abs(sum(weights.values()) - 1.0) <= BC.WEIGHT_SUM_TOLERANCE

    assert len(raw["top_holdings"]) == 10
    assert all(h["symbol"] and h["weight"] is not None for h in raw["top_holdings"])
    # ~36 % mesuré. La borne est large : c'est la FORME qu'on vérifie — dix
    # lignes qui ne font pas le fonds — pas le chiffre du jour.
    covered = sum(h["weight"] for h in raw["top_holdings"])
    assert 0.1 < covered < 0.9

    # Les frais en FRACTION. Un ratio de 0,60 % sort à 0.006, jamais à 0.6 :
    # la borne haute est ce qui attraperait une bascule d'unité en amont.
    assert raw["expense_ratio"] is not None
    assert 0.0 < raw["expense_ratio"] < 0.05

    assert raw["fund_overview"]["legalType"] == "Exchange Traded Fund"


def test_an_ordinary_stock_is_NOT_A_FUND_and_never_a_source_outage():
    """La garde, en vrai. `not_a_fund`, pas un 503.

    Mesuré : `YFDataException("No Fund data found.")` ← `KeyError('topHoldings')`,
    sans aucune `HTTPError` dans la chaîne. Déléguée à `_classify_error`, cette
    chaîne sortirait en `SourceUnavailableError`.
    """
    service = _service()
    try:
        with pytest.raises(NotAFundError):
            run(service.get_funds_data("MSFT"))
    finally:
        run(service.close())


def test_the_description_false_green_on_a_stock_is_ORDER_DEPENDENT():
    """LE FAUX VERT, remesuré — et il est PIRE que « `description` répond ».

    Mesuré sur MSFT, trois fois de suite dans le même run :

        description SEULE, en premier          -> LÈVE  YFDataException
        sector_weightings PUIS description     -> description REND le résumé
        description, sector_weightings, desc.  -> LÈVE, LÈVE, puis REND

    Autrement dit : `funds_data.description` lève au PREMIER accès et rend le
    `longBusinessSummary` de l'action à tout accès ULTÉRIEUR, dès qu'un autre
    attribut a été touché entre-temps.

    C'est la pire forme possible de ce défaut : **un réessai réussit avec la
    mauvaise donnée.** Un `try/except` qui retenterait une fois — le réflexe le
    plus banal sur une source réseau — déclarerait MSFT « fonds valide avec
    description » et servirait un texte d'entreprise dans un panneau de
    composition d'ETF. Et le défaut serait INTERMITTENT, donc attribué au
    réseau.

    D'où la règle : la sonde est `sector_weightings`, qui lève à TOUS les
    accès, et `description` n'est jamais interrogée pour décider. Le jour où
    l'amont corrigerait ce comportement, ce test tomberait — et ce serait une
    bonne nouvelle à lire, pas un échec à masquer.
    """
    import curl_cffi.requests as curl_requests
    import yfinance as yf

    session = curl_requests.Session(impersonate="chrome124")
    try:
        data = yf.Ticker("MSFT", session=session).funds_data
        # L'objet se construit SANS lever : impossible de garder dessus.
        assert data is not None

        # 1er accès : `description` lève.
        with pytest.raises(Exception):
            data.description

        # La sonde lève, elle, à tous les coups.
        with pytest.raises(Exception):
            getattr(data, BC.FUND_PROBE_ATTRIBUTE)

        # 2e accès à `description`, après la sonde : ELLE RÉPOND, et avec le
        # résumé d'activité de l'action.
        description = data.description
        assert isinstance(description, str) and len(description) > 200
        assert "Microsoft" in description

        # Et la sonde, elle, lève TOUJOURS — c'est ce qui la rend utilisable.
        with pytest.raises(Exception):
            getattr(data, BC.FUND_PROBE_ATTRIBUTE)
    finally:
        session.close()


def test_an_unknown_symbol_is_a_CLEAN_404_unlike_dot_info():
    """`funds_data` lève une vraie `HTTPError` ; `.info` masque le 404.

    C'est la mesure qui permet de réutiliser `_http_status` sans l'étendre, et
    la raison de ne pas appeler `.info` pour chercher le second témoin de
    frais.
    """
    service = _service()
    try:
        with pytest.raises(TickerNotFoundError):
            run(service.get_funds_data("ZZQQNOTAREALTICKER.XX"))
    finally:
        run(service.close())


def test_the_turnover_LINE_really_serves_values_above_one_on_other_funds():
    """Remesure LIVE de ce qui FIXE l'unité de `holdings_turnover`.

    Ce test ne verrouille pas un chiffre — une rotation bouge d'un exercice à
    l'autre. Il verrouille le FAIT qui tranche l'unité : la ligne `Annual
    Holdings Turnover` de `fund_operations` sert, sur d'autres fonds que le
    benchmark, des valeurs **> 1**. Une grandeur qui dépasse 1 n'est pas une
    part de 1, et à l'autre bout un indiciel large reste à quelques
    centièmes. Si ce test tombe, c'est l'unité servie qu'il faut rouvrir — pas
    le code qui la sert.

    Mesures du 2026-10-04 : `docs/phase0/benchmark-turnover-unit.md`.
    """
    import curl_cffi.requests as curl_requests
    import yfinance as yf

    session = curl_requests.Session(impersonate="chrome124")
    try:
        high = yf.Ticker("BIL", session=session).funds_data.fund_operations
        low = yf.Ticker("VOO", session=session).funds_data.fund_operations

        row = "Annual Holdings Turnover"
        bil = float(high.loc[row, "BIL"])
        voo = float(low.loc[row, "VOO"])
    finally:
        session.close()

    # Le fait qui tranche : > 1 existe sur cette ligne.
    assert bil > 1.0, f"BIL={bil} : l'unité servie doit être rouverte"
    # Et l'autre bout de l'échelle reste très en dessous de 1.
    assert 0.0 <= voo < 0.2, f"VOO={voo}"
    # Deux ordres de grandeur d'écart : c'est ce rapport qui exclut la lecture
    # en pourcentage, pas un seuil choisi.
    assert bil / max(voo, 1e-9) > 20.0


def test_the_benchmark_has_NO_second_turnover_witness_in_dot_info():
    """`.info.annualHoldingsTurnover` est ABSENT sur le benchmark.

    C'est la différence mesurée avec les frais, qui existent en DEUX unités
    sur le même symbole (`0.006` contre `0.6`). Si cette clé apparaissait un
    jour sur ISDW.L, il faudrait confronter les deux lectures avant de
    continuer à servir l'unité actuelle — d'où ce test.
    """
    import curl_cffi.requests as curl_requests
    import yfinance as yf

    session = curl_requests.Session(impersonate="chrome124")
    try:
        info = yf.Ticker(PORTFOLIO_BENCHMARK["symbol"], session=session).info
    finally:
        session.close()

    assert "annualHoldingsTurnover" not in info
    # Le témoin de frais en POURCENTAGE, lui, est bien là : la mesure qui
    # distingue les deux champs tient dans ces deux lignes.
    assert info.get("netExpenseRatio") == 0.6
