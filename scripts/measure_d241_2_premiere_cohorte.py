"""D241-2 — le job du soir écrit-il la séance d'entrée, et vaut-elle le coût ?

Rejoue `FundBookService.run_evening` sur un vrai moteur SQLite en mémoire,
avec des doubles de source (clôtures et fixings choisis), dans les cinq
scénarios de `docs/phase0/d241-2-premiere-cohorte.md`, et juge C1 et C2 avec
les seuils écrits AVANT la mesure. Aucun réseau.

    python -m scripts.measure_d241_2_premiere_cohorte

Sortie 0 quand C1 et C2 passent 5 sur 5, 1 sinon. Sortie ASCII seulement
(console cp1252 du poste).
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import Base, FundPosition, FundProposal, FundValuation
from app.services.fund_book import FundBookService
from app.services.fund_journal import PENDING_REASON_NO_SESSION_YET

UTC = timezone.utc
TOLERANCE_RELATIVE = 1e-9
REQUIS = 5

# Cinq séances, un cours et un fixing DIFFÉRENTS chaque jour : l'égalité
# coût = valeur ne doit pas tenir par un taux unique.
CLOTURES = {
    date(2026, 10, 19): 100.0,
    date(2026, 10, 20): 110.0,
    date(2026, 10, 21): 121.0,
    date(2026, 10, 22): 118.0,
    date(2026, 10, 23): 125.0,
}
FIXINGS = {  # dollars pour un euro
    date(2026, 10, 19): 1.17,
    date(2026, 10, 20): 1.18,
    date(2026, 10, 21): 1.16,
    date(2026, 10, 22): 1.19,
    date(2026, 10, 23): 1.15,
}


class Cours:
    def __init__(self, devise: str) -> None:
        self.devise = devise

    async def get_history(self, symbol: str, period: str = "max", interval: str = "1d",
                          *, auto_adjust: bool = True) -> list[dict[str, Any]]:
        return [{"Date": d.isoformat(), "Close": c, "Stock Splits": 0.0}
                for d, c in sorted(CLOTURES.items())]

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"currency": self.devise, "exchangeTimezoneName": "America/New_York"}


class Bce:
    def __init__(self, trous: set[date] | None = None) -> None:
        self.trous = trous or set()

    async def get_eurusd_reference_rates(self, start: date, end: date) -> dict[str, float] | None:
        servis: dict[str, float] = {}
        jour = start
        while jour <= end:
            if jour in FIXINGS and jour not in self.trous:
                servis[jour.isoformat()] = FIXINGS[jour]
            jour += timedelta(days=1)
        return servis or None


async def _scenario(proposee: datetime, soirs: list[datetime], devise: str,
                    trous: set[date] | None = None) -> dict[str, Any]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with factory() as session:
            res = await session.execute(insert(FundProposal).values(
                recorded_at=proposee, symbol="X", role="FO", action="BUY",
                conviction=4.0, horizon_days=90, notional_eur=1000.0, thesis="mesure"))
            await session.execute(insert(FundPosition).values(
                proposal_id=res.inserted_primary_key[0], symbol="X", quote_symbol="X",
                pending_reason=PENDING_REASON_NO_SESSION_YET))
            await session.commit()
        service = FundBookService(factory, Cours(devise), Bce(trous))
        for soir in soirs:
            await service.run_evening(now=soir)
        async with factory() as session:
            position = (await session.execute(select(FundPosition))).scalars().one().to_dict()
            marques = [v.to_dict() for v in (await session.execute(
                select(FundValuation).order_by(FundValuation.session_date))).scalars().all()]
    finally:
        await engine.dispose()
    entree = position.get("entry_date")
    a_l_entree = [m for m in marques if str(m.get("session_date")) == str(entree)]
    marque = a_l_entree[0] if a_l_entree else None
    c1 = marque is not None and marque.get("value_eur") is not None
    c2 = False
    ecart = None
    if c1 and marque.get("cost_eur"):
        ecart = abs(float(marque["value_eur"]) - float(marque["cost_eur"]))
        c2 = ecart <= TOLERANCE_RELATIVE * float(marque["cost_eur"])
    return {"entree": str(entree), "seances": [str(m["session_date"]) for m in marques],
            "valeur": marque.get("value_eur") if marque else None,
            "cout": marque.get("cost_eur") if marque else None,
            "ecart": ecart, "c1": c1, "c2": c2}


def _soir(jour: int) -> datetime:
    return datetime(2026, 10, jour, 23, 30, tzinfo=UTC)


SCENARIOS = {
    "A matin, job le soir meme (USD)": (datetime(2026, 10, 20, 13, 0, tzinfo=UTC),
                                         [_soir(20), _soir(21)], "USD", None),
    "B soir apres cloture (USD)": (datetime(2026, 10, 20, 21, 0, tzinfo=UTC),
                                   [_soir(20), _soir(21), _soir(22)], "USD", None),
    "C seance d'entree sans fixing, D243 (USD)": (datetime(2026, 10, 20, 13, 0, tzinfo=UTC),
                                                  [_soir(21), _soir(22)], "USD",
                                                  {date(2026, 10, 20)}),
    "D job absent deux soirs (USD)": (datetime(2026, 10, 19, 13, 0, tzinfo=UTC),
                                      [_soir(21), _soir(22)], "USD", None),
    "E ligne en euros": (datetime(2026, 10, 20, 13, 0, tzinfo=UTC),
                         [_soir(20), _soir(21)], "EUR", None),
}


def main() -> int:
    c1 = c2 = 0
    for nom, (proposee, soirs, devise, trous) in SCENARIOS.items():
        r = asyncio.run(_scenario(proposee, soirs, devise, trous))
        c1 += r["c1"]
        c2 += r["c2"]
        print(f"{nom}: entree {r['entree']}, seances {r['seances']}, "
              f"valeur {r['valeur']}, cout {r['cout']}, ecart {r['ecart']}, "
              f"C1 {'ok' if r['c1'] else 'KO'}, C2 {'ok' if r['c2'] else 'KO'}")
    print(f"C1 {c1}/{REQUIS}  C2 {c2}/{REQUIS}")
    return 0 if c1 == REQUIS and c2 == REQUIS else 1


if __name__ == "__main__":
    sys.exit(main())
