"""D136, Phase 0 — que devient une réponse calculée pendant que la source de prix manque ?

    python -m scripts.measure_prix_manquant_cache

Réseau (SEC et Yahoo) ; écrit `docs/phase0/prix-manquant-cache.json`. Les vrais
services (`quality`, `relative_value`, `EDGARService`, `YFinanceService`) tournent
sur un cache en mémoire qui note chaque durée d'écriture. Sort en 3, sans rien
écrire, si le témoin `EOG` n'a pas de prix.

Critères, fixés AVANT lecture :

P1. Réponse gardée. `EOG`, historique en panne au premier appel, rétabli au
    second. Défaut confirmé pour un service si le second appel rend encore
    `price_source_unavailable`, et si la durée écrite est de 86 400 s.
P2. Panne réseau vue par yfinance. Toute requête lève `Timeout`. Une erreur
    `TickerNotFoundError` rendue ici par `get_history` ou `get_info` ne prouve PAS
    une absence durable : on ne peut alors pas la garder 24 h sur cette foi.
P3. Plan de divisions des titres amputés. `get_splits` est comparé aux divisions
    que porte la série MENSUELLE (restée entière, D134), par mois et rapport. Un
    seul plan incomplet suffit : il ne doit plus être croisé, depuis son cache
    de 24 h, avec un historique relu après coup. Contrôle : sur les témoins, le
    plan de `get_splits` égale la colonne `Stock Splits` du quotidien `max`.
P4. Prix d'une durée courte. Sur cinq blocs de pairs réels (relevés au MCP le
    2026-12-07) : émetteurs sans prix, par classe d'erreur ; requêtes Yahoo et
    secondes à froid, puis au recalcul avec les entrées encore en cache, puis
    avec les historiques expirés (600 s en séance). Durée courte retenue plutôt
    que « ne rien écrire » si le recalcul le plus cher dépasse 2 s : les routes
    d'une même page le paieraient chacune.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from functools import partialmethod
from pathlib import Path
from typing import Any

import yfinance as yf
from curl_cffi import requests as curl_requests

from app.cache import Cache
from app.exceptions import SourceUnavailableError
from app.services import quality, relative_value
from app.services.edgar import EDGARService
from app.services.yfinance_service import YFinanceService

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "prix-manquant-cache.json"
WITNESS = "EOG"
TRUNCATED = ("SITM", "RC", "APRE", "ACP", "VIVS")
WITNESSES = ("EOG", "NVDA", "AAPL", "MPWR")
BLOCKS = {
    "SITM": "FSLR SMTC MTSI SWKS CRDO RMBS AMKR LSCC VIAV SLAB",
    "EOG": "OXY FANG DVN EQT EXE PR OVV APA RRC AR",
    "MPWR": "ADI ALAB CBRS CRDO ENTG FSLR GFS KLAC LSCC MCHP",
    "TTAN": "ACIW AGYS ALRM AMPL APPF APPN ASAN AUR AVPT BILL",
    "ARDX": "OLMA NVCT SNDX ORIC RIGL LXRX KURA SVRA COLL IRWD",
}


class MemoryCache(Cache):
    """Même contrat que Redis (JSON aller-retour), sans expiration ; durées notées."""

    def __init__(self) -> None:
        super().__init__()
        self.enabled = True
        self.store: dict[str, str] = {}
        self.ttl: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        raw = self.store.get(key)
        return None if raw is None else json.loads(raw)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key], self.ttl[key] = json.dumps(value, default=str), ttl

    def drop(self, *fragments: str) -> None:
        for key in [k for k in self.store if any(f in k for f in fragments)]:
            del self.store[key]


class CountingSession(curl_requests.Session):
    calls = 0

    def request(self, *args: Any, **kwargs: Any) -> Any:
        type(self).calls += 1
        return super().request(*args, **kwargs)

    # curl_cffi lie `get` et `post` au `request` de SA classe : sans ces deux
    # lignes, le premier passage comptait zéro requête et ne coupait rien.
    get = partialmethod(request, "GET")
    post = partialmethod(request, "POST")


class DeadSession(curl_requests.Session):
    def request(self, *args: Any, **kwargs: Any) -> Any:
        raise curl_requests.exceptions.Timeout("Phase 0 : réseau coupé")

    get = partialmethod(request, "GET")
    post = partialmethod(request, "POST")


def service(cache: Cache, session: Any) -> YFinanceService:
    out = YFinanceService(cache)
    out.session = session
    return out


async def outcome(coro: Any) -> str:
    try:
        value = await coro
    except Exception as e:  # noqa: BLE001 — la classe d'erreur EST la lecture
        return type(e).__name__
    return f"rendu ({len(value)})"


async def p1(edgar: EDGARService, yfsvc: YFinanceService) -> dict[str, Any]:
    cache, real = edgar.cache, yfsvc.get_history

    async def down(*_: Any, **__: Any) -> Any:
        raise SourceUnavailableError("yfinance", "Phase 0")

    async def reasons() -> dict[str, Any]:
        bands = await relative_value.get_valuation_bands(WITNESS, edgar, yfsvc)
        block = await relative_value.load_peer_block(WITNESS, [], edgar, yfsvc)
        scores = await quality.get_quality(WITNESS, edgar, yfsvc)
        return {
            "bandes": bands["market_data"]["reason"],
            "pairs": block["multiples"]["pe"]["target_reason"],
            "qualite": scores["market_data"]["reason"],
        }

    yfsvc.get_history = down  # type: ignore[method-assign]
    during = await reasons()
    yfsvc.get_history = real  # type: ignore[method-assign]
    after = await reasons()
    ttl = {k: v for k, v in cache.ttl.items() if k.startswith(("quality:", "relative_valuation"))}
    cache.drop("quality:", "relative_valuation")
    return {"pendant": during, "apres": after, "durees": ttl, "temoin": await reasons()}


def month_plan(pairs: Any) -> list[list[Any]]:
    return sorted([str(when)[:7], round(float(ratio), 6)] for when, ratio in pairs if ratio)


async def p3(yfsvc: YFinanceService) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for symbol in (*TRUNCATED, *WITNESSES):
        row: dict[str, Any] = {"historique": await outcome(yfsvc.get_history(symbol, auto_adjust=False))}
        row["get_splits"] = month_plan((await yfsvc.get_splits(symbol)).items())
        monthly = await asyncio.to_thread(
            lambda s=symbol: yf.Ticker(s, session=yfsvc.session).history(
                period="max", interval="1mo", auto_adjust=False
            )
        )
        row["mensuel"] = month_plan(zip(monthly.index, monthly.get("Stock Splits", [])))
        if symbol in WITNESSES:
            daily = await yfsvc.get_history(symbol, auto_adjust=False)
            row["quotidien"] = month_plan((r["Date"], r["Stock Splits"]) for r in daily)
        out[symbol] = row
        sys.stdout.write(f"P3 {symbol} {row}\n")
    return out


async def p4(edgar: EDGARService, yfsvc: YFinanceService) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for symbol, peers in BLOCKS.items():
        names, row = peers.split(), {}
        for step, dropped in (
            ("froid", ("yfinance:",)),
            ("entrees_en_cache", ()),
            ("historiques_expires", ("HISTORY_",)),
        ):
            edgar.cache.drop("relative_valuation_peers", *dropped)
            before, start = CountingSession.calls, time.perf_counter()
            await relative_value.load_peer_block(symbol, names, edgar, yfsvc)
            row[step] = {
                "requetes_yahoo": CountingSession.calls - before,
                "secondes": round(time.perf_counter() - start, 2),
            }
        states: Counter[str] = Counter()
        for name in (symbol, *names):
            try:
                _, market = await relative_value._load_inputs(name, edgar, yfsvc)
                state = str(market["reason"] or market["status"])
                if market["status"] == "unavailable":
                    state = f"{name} {await outcome(yfsvc.get_history(name, auto_adjust=False))}"
            except Exception as e:  # noqa: BLE001
                state = f"{name} comptes {type(e).__name__}"
            states[state] += 1
        row["emetteurs"] = dict(states)
        out[symbol] = row
        sys.stdout.write(f"P4 {symbol} {row}\n")
    return out


async def run() -> int:
    cache = MemoryCache()
    edgar = EDGARService(os.environ.get("SEC_EDGAR_USER_AGENT"), cache)
    yfsvc = service(cache, CountingSession(impersonate="chrome124"))
    out: dict[str, Any] = {"lu_a": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    out["P1"] = await p1(edgar, yfsvc)
    sys.stdout.write(f"P1 {out['P1']}\n")
    if any(out["P1"]["temoin"].values()):
        sys.stdout.write("temoin sans prix : rien n'est ecrit\n")
        return 3
    out["P3"] = await p3(yfsvc)
    out["P4"] = await p4(edgar, yfsvc)
    # En dernier : yfinance garde la session dans un singleton de module.
    dead = service(Cache(), DeadSession(impersonate="chrome124"))
    out["P2"] = {
        "get_info": await outcome(dead.get_info(WITNESS)),
        "get_history": await outcome(dead.get_history(WITNESS, auto_adjust=False)),
        "get_splits": await outcome(dead.get_splits(WITNESS)),
    }
    sys.stdout.write(f"P2 {out['P2']}\n")
    await edgar.close()
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
