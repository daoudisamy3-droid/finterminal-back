"""Le benchmark contre la source réelle : la LIGNE DE COTATION, pas le cours.

`pytest -m "not network"` les exclut. Aucun mock ici non plus, et c'est le
point : ces tests ne vérifient pas un calcul, ils vérifient une **hypothèse sur
le monde extérieur** — que `ISDW.L` cote toujours en dollars.

## Pourquoi ça mérite un test

`app/config_portfolio.py` déclare `{"symbol": "ISDW.L", "currency": "USD"}`.
Cette devise n'est pas une préférence : c'est le diviseur de chaque flux
rejoué. Si iShares recotait la ligne, ou si yfinance rattachait le symbole à
une autre ligne du même fonds, **la simulation continuerait de tourner** et
rendrait un benchmark faux d'un facteur ~100 sans rien signaler. Le taux servi
resterait un pourcentage d'allure normale.

Le fonds existe en effet sous deux lignes à Londres, mesurées le 2026-08-22 :

```
ISDW.L   currency: USD   exchange: LSE   ISHARES II PLC ISHRS MSCI WRLD ...
ISWD.L   currency: GBp   exchange: LSE   ISHARES II PLC ISHRS MSCI WRLD ...
```

**Même fonds, même nom, même place — deux devises.** C'est exactement le piège
du §3.4, et il n'est pas hypothétique : les deux symboles diffèrent d'une
transposition de lettres.

## Ce que le test compare, et ce qu'il ne compare pas

Il lit `info["currency"]` chez la source et le confronte à
`PORTFOLIO_BENCHMARK["currency"]` — **jamais à la constante `"USD"` écrite en
dur dans le test**. Un test qui réaffirmerait `"USD"` des deux côtés ne
détecterait rien : il faut que la source et la configuration soient
confrontées, pas que la configuration soit recopiée.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest

from app.config_portfolio import BENCHMARK_SUPPORTED_CURRENCIES, PORTFOLIO_BENCHMARK
from app.services.portfolio_benchmark import REASON_UNSUPPORTED_CURRENCY, simulate
from app.services.yfinance_service import YFinanceService
from tests.conftest import FakeCache

pytestmark = pytest.mark.network

# La ligne en PENCE du même fonds. Elle n'est utilisée par aucun code de
# production : elle est ici pour prouver que le piège est actuel, pas ancien.
PENCE_TWIN = "ISWD.L"


def _run(coro):
    return asyncio.run(coro)


def _info(symbol: str) -> dict:
    service = YFinanceService(FakeCache())

    async def _fetch() -> dict:
        try:
            return await service.get_info(symbol)
        finally:
            await service.close()

    return _run(_fetch())


def test_the_benchmark_line_still_quotes_in_the_declared_currency():
    """La devise de la config, confrontée à celle de la SOURCE.

    Aucune constante `"USD"` dans l'assertion : c'est le rapprochement des deux
    qui a de la valeur. Le jour où l'un des deux bouge, ce test tombe — et
    c'est tout ce qu'on lui demande.
    """
    symbol = PORTFOLIO_BENCHMARK["symbol"]
    declared = PORTFOLIO_BENCHMARK["currency"]

    info = _info(symbol)
    served = info.get("currency")

    assert served, f"{symbol} : la source ne rend aucune devise"
    assert served == declared, (
        f"{symbol} cote désormais en {served!r} alors que "
        f"app/config_portfolio.py déclare {declared!r}. Chaque flux du "
        "benchmark est divisé par cette devise : la simulation continuerait "
        "de tourner et rendrait un résultat faux sans rien signaler."
    )
    # La devise déclarée doit aussi être une de celles que le module sait
    # convertir — sans quoi la config serait cohérente avec la source et
    # inutilisable quand même.
    assert declared in BENCHMARK_SUPPORTED_CURRENCIES


def test_the_pence_twin_is_still_a_different_line_and_still_a_trap():
    """`ISWD.L` cote en `GBp`, aujourd'hui encore.

    Le test ne vérifie pas « GBp » : il vérifie que les deux lignes **ne
    partagent pas leur devise**. Si iShares les alignait un jour, le piège
    disparaîtrait et ce test tomberait — ce qui est l'information utile, pas
    une régression.
    """
    benchmark = _info(PORTFOLIO_BENCHMARK["symbol"])
    twin = _info(PENCE_TWIN)

    assert twin.get("currency"), f"{PENCE_TWIN} : aucune devise servie"
    assert twin["currency"] != benchmark["currency"], (
        f"{PENCE_TWIN} et {PORTFOLIO_BENCHMARK['symbol']} servent désormais la "
        f"même devise ({twin['currency']!r}) : le piège du §3.4 a disparu, et "
        "le commentaire de `app/config_portfolio.py` doit être remesuré."
    )
    # Même place, donc l'écart ne vient pas d'une cotation à l'étranger : c'est
    # bien deux lignes du MÊME fonds sur le MÊME marché.
    assert twin.get("exchange") == benchmark.get("exchange")


def test_the_module_would_refuse_the_pence_twin_as_the_source_describes_it():
    """Le fait mesuré et la garde, reliés dans un seul test.

    On prend la devise que la source annonce pour la ligne en pence, et on la
    passe au simulateur. Il doit refuser. Sans ce chaînon, on aurait d'un côté
    une mesure et de l'autre une garde, sans preuve qu'elles parlent de la même
    chose.
    """
    twin_currency = _info(PENCE_TWIN).get("currency")
    assert twin_currency not in BENCHMARK_SUPPORTED_CURRENCIES

    out = simulate(
        [(date(2026, 3, 3), -100.0)],
        {date(2026, 3, 3): 5000.0},
        {date(2026, 3, 3): 1.09},
        currency=twin_currency,
        valuation_date=date(2026, 8, 21),
    )
    assert out["unavailable_reason"] == REASON_UNSUPPORTED_CURRENCY
    assert out["units"] is None
    assert out["final_value_eur"] is None
