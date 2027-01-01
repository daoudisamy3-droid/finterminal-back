"""D291 — combien d'appels réseau partent pendant que la connexion est tenue ?

Critères posés AVANT la mesure : `docs/phase0/d291-connexion-pendant-reseau.md`.

Hors réseau. Les cinq fonctions de route sont appelées telles quelles, avec :

- une **session-sonde** qui suit la règle d'une `AsyncSession` : elle prend une
  connexion à sa première requête (`execute`) et la rend à `close()` ;
- des **doublures de réseau** (yfinance, change, risque, EDGAR, cache) qui ne
  font que noter, à chaque appel, si la sonde tient une connexion à ce moment.

Les doublures du portefeuille sont celles de `tests/test_portfolio_benchmark.py`
(le portefeuille réel du 2026-08-23 et ses clôtures) : les réécrire ici en
ferait deux jeux qui divergeraient.

    python -m scripts.measure_d291_connexion_pendant_reseau --out docs/phase0/d291-connexion-pendant-reseau-apres.json

Sortie 0 quand la mesure a tourné (quel que soit le compte), 1 sur une erreur.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import inspect
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import app.routes.discovery as discovery_routes
import app.routes.portfolio as portfolio_routes
import app.routes.ticker as ticker_routes
from app.services import relative_value, sec_frames
from app.services.portfolio_service import PortfolioService
from app.services.portfolio_stress import PortfolioStressService
from tests.test_portfolio_benchmark import TRANSACTIONS, _FakeFX, _FakeYFinance
from tests.test_portfolio_sizing_route import RISK, SECTORS
from tests.test_risk_session_check import _RecordingCache, _StressEcb, _StressYf


class _Ligne:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


class _Resultat:
    """Les quatre lectures de résultat que ces routes emploient, et pas plus."""

    def __init__(self, table: str, secteurs: dict[str, str]) -> None:
        self._table = table
        self._secteurs = secteurs

    def scalars(self) -> "_Resultat":
        return self

    def mappings(self) -> "_Resultat":
        self._table = "universe-mappings"
        return self

    def all(self) -> list[Any]:
        if self._table == "transactions":
            return [_Ligne(tx) for tx in TRANSACTIONS]
        if self._table == "universe-mappings":
            return [{"symbol": s, "sector": v} for s, v in self._secteurs.items()]
        return list(self._secteurs.items())

    def scalar_one_or_none(self) -> str | None:
        return "Information Technology"


class SessionSonde:
    """Tenue après `execute`, rendue après `close` : la règle d'une `AsyncSession`."""

    def __init__(self, secteurs: dict[str, str]) -> None:
        self.tenue = False
        self.secteurs = secteurs
        self.lectures = 0
        self.appels: list[tuple[str, bool]] = []

    async def execute(self, stmt: Any, *_a: Any, **_k: Any) -> _Resultat:
        self.tenue = True
        self.lectures += 1
        texte = str(stmt).lower()
        table = "transactions" if "from transactions" in texte else "universe"
        return _Resultat(table, self.secteurs)

    async def close(self) -> None:
        self.tenue = False

    def reseau(self, nom: str) -> None:
        self.appels.append((nom, self.tenue))


class Reseau:
    """Enveloppe un service : chaque méthode asynchrone note l'état de la sonde."""

    def __init__(self, cible: Any, sonde: SessionSonde, nom: str) -> None:
        self._cible = cible
        self._sonde = sonde
        self._nom = nom

    def __getattr__(self, attr: str) -> Any:
        valeur = getattr(self._cible, attr)
        if not inspect.iscoroutinefunction(valeur):
            return valeur

        async def appel(*a: Any, **k: Any) -> Any:
            self._sonde.reseau(f"{self._nom}.{attr}")
            return await valeur(*a, **k)

        return appel


class _Risque:
    async def compute(self, _positions: Any) -> dict[str, Any]:
        return json.loads(json.dumps(RISK))


class _Cache:
    async def get(self, _cle: str) -> None:
        return None

    async def set(self, *_a: Any, **_k: Any) -> None:
        return None


def _requete(sonde: SessionSonde, **etat: Any) -> Any:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(**etat)))


def _service(sonde: SessionSonde) -> PortfolioService:
    return PortfolioService(
        cache=None,
        fx=Reseau(_FakeFX(), sonde, "fx"),
        yfinance=Reseau(_FakeYFinance(), sonde, "yfinance"),
    )


def _doublures_edgar(sonde: SessionSonde) -> list[tuple[Any, str, Any]]:
    """Les appels EDGAR de `relative_value`, remplacés par des notes."""

    async def core(symbol: str, _edgar: Any, _yf: Any) -> dict[str, Any]:
        sonde.reseau("edgar._core")
        return {
            "entity_name": symbol, "cik": 1, "cik_source": "doublure",
            "taxonomy": sec_frames.USGAAP, "computed_at": "2026-12-27",
            "valuation_bands": {"currency": "USD", "price_basis": "doublure"},
            "shareholder_returns": {
                "coverage": {"years_max": 2024},
                "years": [{"period_end": "2024-12-31",
                           "payout_ratio": {"value": 0.2},
                           "fcf_dividend_coverage": {"value": 2.0},
                           "shares": {"change_pct": -1.0}}],
            },
        }

    async def pairs(*_a: Any, **_k: Any) -> dict[str, Any]:
        sonde.reseau("edgar.load_peer_block")
        return {"status": "doublure"}

    async def cadre(_edgar: Any, concept: str, _unit: str, _period: str) -> Any:
        sonde.reseau(f"edgar.frame.{concept}")
        return {1: 10.0, 2: 20.0}, 1

    async def cik(_edgar: Any) -> dict[int, str]:
        sonde.reseau("edgar.cik_mapping")
        return {1: "AAPL", 2: "MSFT"}

    async def get_peers(_symbol: str, session: Any) -> Any:
        await session.execute("select symbol from universe")
        return SimpleNamespace(data=[SimpleNamespace(symbol="MSFT")], selection=None)

    return [
        (relative_value, "_core", core),
        (relative_value, "load_peer_block", pairs),
        (relative_value, "_coalesced_frame", cadre),
        (relative_value, "_cik_to_ticker", cik),
        (ticker_routes, "get_peers", get_peers),
    ]


async def _une_route(nom: str) -> dict[str, Any]:
    secteurs = {"AAPL": "Information Technology", "MSFT": "Information Technology",
                **{k: v for k, v in SECTORS.items() if v}}
    sonde = SessionSonde(secteurs)
    edgar = SimpleNamespace(cache=Reseau(_Cache(), sonde, "redis"))
    remplaces: list[tuple[Any, str, Any]] = []
    try:
        if nom in ("get_relative_valuation", "sector_fundamentals"):
            for module, attr, valeur in _doublures_edgar(sonde):
                remplaces.append((module, attr, getattr(module, attr)))
                setattr(module, attr, valeur)
        if nom == "get_summary":
            # D304. Mesure du 2026-12-28 en production : les 25 connexions de la
            # reserve etaient tenues depuis 37 min sur le meme `SELECT transactions`,
            # pendant un appel Yahoo de 35 min, et toute route lisant la base sortait
            # en `store_unreachable`. `/summary` est la premiere candidate : le rail
            # et la Synthese l'ouvrent a chaque visite.
            payload = await portfolio_routes.get_summary(db=sonde, service=_service(sonde))
        elif nom == "get_history":
            payload = await portfolio_routes.get_history(db=sonde, service=_service(sonde))
        elif nom == "get_close_check":
            payload = await portfolio_routes.get_close_check(
                _requete(sonde, twelvedata=None), db=sonde, service=_service(sonde)
            )
        elif nom == "get_historical_stress":
            # D304, dernier point. La doublure du service de stress manquait aux
            # tests quand D304 a etendu le banc (2026-12-28) ; D90-2 l'a posee
            # depuis dans `tests/test_risk_session_check.py`, reprise telle quelle.
            stress = PortfolioStressService(
                cache=_RecordingCache(),
                yfinance=Reseau(_StressYf(), sonde, "yfinance"),
                ecb=Reseau(_StressEcb(), sonde, "ecb"),
            )
            payload = await portfolio_routes.get_historical_stress(
                _requete(sonde, portfolio_stress=stress,
                         yfinance=Reseau(_FakeYFinance(), sonde, "yfinance")),
                db=sonde,
            )
        elif nom == "get_benchmark":
            payload = await portfolio_routes.get_benchmark(db=sonde, service=_service(sonde))
        elif nom == "get_performance":
            payload = await portfolio_routes.get_performance(
                _requete(sonde, ecb=None), db=sonde, service=_service(sonde),
                mirr_finance_rate=None, mirr_reinvestment_rate=None,
            )
        elif nom == "get_sizing":
            requete = _requete(
                sonde,
                risk=Reseau(_Risque(), sonde, "risk"),
                yfinance=Reseau(_FakeYFinance(), sonde, "yfinance"),
            )
            payload = await portfolio_routes.get_sizing(
                requete, amount=None, amount_usd=None, db=sonde
            )
        elif nom == "get_relative_valuation":
            payload = await ticker_routes.get_relative_valuation(
                "AAPL", services=(None, edgar, None), session=sonde
            )
        elif nom == "sector_fundamentals":
            payload = await discovery_routes.sector_fundamentals(
                _requete(sonde, edgar=edgar), year=2024, metric=None, session=sonde
            )
        else:
            raise ValueError(nom)
    finally:
        for module, attr, valeur in remplaces:
            setattr(module, attr, valeur)

    # `computed_at` est l'HEURE du calcul : mesuré, c'est le seul champ de
    # `/performance` qui change entre deux passages du MÊME code à trois
    # secondes d'écart. Gardé, il rendait C2 rouge sans que rien n'ait bougé.
    canon = json.dumps(_sans_horodatage(payload), sort_keys=True, default=str,
                       separators=(",", ":"))
    tenus = [n for n, t in sonde.appels if t]
    return {
        "lectures": sonde.lectures,
        "appels_reseau": len(sonde.appels),
        "appels_reseau_connexion_tenue": len(tenus),
        "appels_tenus": sorted(set(tenus)),
        "payload_sha256": hashlib.sha256(canon.encode("utf-8")).hexdigest(),
    }


def _sans_horodatage(valeur: Any) -> Any:
    if isinstance(valeur, dict):
        return {k: _sans_horodatage(v) for k, v in valeur.items() if k != "computed_at"}
    if isinstance(valeur, list):
        return [_sans_horodatage(v) for v in valeur]
    return valeur


ROUTES = ("get_summary", "get_history", "get_close_check",
          "get_benchmark", "get_performance", "get_sizing",
          "get_relative_valuation", "sector_fundamentals",
          "get_historical_stress")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    resultats = {nom: asyncio.run(_une_route(nom)) for nom in ROUTES}
    args.out.write_text(
        json.dumps({"routes": resultats}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    for nom, r in resultats.items():
        sys.stdout.write(
            f"{nom}: {r['appels_reseau_connexion_tenue']}/{r['appels_reseau']} "
            f"appels reseau avec connexion tenue, {r['lectures']} lectures\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
