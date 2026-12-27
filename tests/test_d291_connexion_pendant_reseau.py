"""D291 — aucun appel réseau ne part pendant que la connexion est tenue.

Critères poussés avant la mesure (`docs/phase0/d291-connexion-pendant-reseau.md`,
commit `e1742d73`). Mesuré hors réseau par une session-sonde qui suit la règle
d'une `AsyncSession` (tenue après `execute`, rendue après `close`) :

| route | avant | après |
|---|---:|---:|
| `get_benchmark` | **41 / 41** | 0 / 41 |
| `get_performance` | **70 / 70** | 0 / 70 |
| `get_relative_valuation` | **11 / 11** | 0 / 11 |
| `sector_fundamentals` | 10 / 18 | 0 / 18 |
| `get_sizing` | 7 / 8 | 0 / 8 |

Les cinq payloads sont identiques avant et après (sha256, hors `computed_at`).
"""

from __future__ import annotations

import asyncio

import pytest

from app.services.portfolio_service import (
    PortfolioReads,
    PortfolioService,
    load_sector_map,
    read_portfolio,
)
from scripts.measure_d291_connexion_pendant_reseau import ROUTES, SessionSonde, _une_route
from tests.test_portfolio_benchmark import TRANSACTIONS, UNTIL, _FakeDB, _FakeFX, _FakeYFinance


@pytest.mark.parametrize("nom", ROUTES)
def test_aucun_appel_reseau_ne_part_avec_la_connexion_tenue(nom: str) -> None:
    """C1 : zéro, sur chacune des cinq routes que D290 avait nommées."""
    mesure = asyncio.run(_une_route(nom))
    assert mesure["appels_reseau"] > 0, "la sonde n'a vu aucun appel : elle ne mesure rien"
    assert mesure["appels_reseau_connexion_tenue"] == 0, mesure["appels_tenus"]


def test_la_sonde_VOIT_une_connexion_tenue() -> None:
    """La garde ci-dessus ne vaut que si la sonde sait dire « tenue ».

    Leçon de D251 : une garde qui ne peut pas échouer ne se distingue pas d'une
    absence de garde. Avant le correctif, la même sonde comptait 41 sur 41.
    """

    async def scenario() -> list[tuple[str, bool]]:
        sonde = SessionSonde({})
        sonde.reseau("avant toute lecture")
        await sonde.execute("select 1 from transactions")
        sonde.reseau("apres la lecture")
        await sonde.close()
        sonde.reseau("apres le rendu")
        return sonde.appels

    assert asyncio.run(scenario()) == [
        ("avant toute lecture", False),
        ("apres la lecture", True),
        ("apres le rendu", False),
    ]


def _benchmark(db: object) -> dict:
    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_FakeYFinance())
    return asyncio.run(service.get_portfolio_benchmark(db, valuation_date=UNTIL))


def test_le_releve_sert_EXACTEMENT_ce_que_la_session_servait() -> None:
    """C2, sur le portefeuille réel du 2026-08-23 : même payload, champ à champ."""
    reads = asyncio.run(read_portfolio(_FakeDB(TRANSACTIONS)))
    assert _benchmark(reads) == _benchmark(_FakeDB(TRANSACTIONS))


def test_le_releve_rend_une_COPIE_des_lignes_a_chaque_appel() -> None:
    """`to_dict` rendait des dictionnaires neufs ; le relevé doit faire pareil."""
    reads = asyncio.run(read_portfolio(_FakeDB(TRANSACTIONS)))
    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_FakeYFinance())
    premiere = asyncio.run(service._load_transactions(reads))
    premiere[0]["ticker"] = "ANNOTÉ"
    seconde = asyncio.run(service._load_transactions(reads))
    assert seconde[0]["ticker"] == TRANSACTIONS[0]["ticker"]


def test_un_ticker_jamais_lu_n_est_PAS_rendu_inconnu() -> None:
    """`None` dirait « cherché, pas trouvé » et le rangerait dans la part inconnue."""
    reads = PortfolioReads(transactions=(), sectors={"RIO": "Materials"})
    assert asyncio.run(load_sector_map(reads, ["RIO"])) == {"RIO": "Materials"}
    with pytest.raises(LookupError):
        asyncio.run(load_sector_map(reads, ["RIO", "TMDX"]))


def test_le_releve_couvre_chaque_ticker_des_transactions() -> None:
    """C'est ce qui rend l'erreur ci-dessus impossible sur les lignes ouvertes."""
    reads = asyncio.run(read_portfolio(_FakeDB(TRANSACTIONS)))
    assert set(reads.sectors) == {tx["ticker"] for tx in TRANSACTIONS}
