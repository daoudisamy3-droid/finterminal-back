"""R170 (P22-17) — les stocks de gaz d'Eurostat, servis par `macro_eurostat` : la mesure.

Rejouable :

    python -m scripts.measure_r170_gaz_eurostat --fetch   # réseau : écrit mesures/r170/
    python -m scripts.measure_r170_gaz_eurostat           # mesure sur le fichier lu
    python -m scripts.measure_r170_gaz_eurostat --freeze  # fige docs/phase0/r170-gaz-eurostat.json

Critères fixés AVANT la lecture (la Phase 0 est `docs/phase0/p22-gaz-europe.md`) :

- C1 la réponse de l'appel RÉEL de l'indicateur (`stk_flow=STKCL_NAT`, `unit=MIO_M3`)
  passe le parseur du dépôt sans refus : aucune dimension hors `geo`/`time` à
  plus d'une valeur ;
- C2 au moins 23 pays de l'UE27 ont une valeur, et CY, EE, LU restent à 0
  publié (jamais absents, jamais `null`) ;
- C3 la dernière période de l'ensemble a moins de `max_period_age_days` ;
- C4 la vue servie sans `geo` et la vue `geo` de dix zones, historique entier,
  pèsent chacune moins de 204 800 octets au format compact ;
- C5 la page de licence d'Eurostat porte la phrase de réutilisation lue à R130.

Codes de sortie : 0 les cinq passent, 1 un critère tombe, 3 fichier absent ou
réseau muet (rien d'écrit).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.config import EUROSTAT_BASE_URL
from app.db.database import Base
from app.db.models import EurostatObservation
from app.services import eurostat as es
from app.services import eurostat_read
from scripts import refresh_eurostat as job

KEY = "gas_storage"
DIR = Path("mesures/r170")
RAW = DIR / "nrg_stk_gasm.json"
LICENCE = DIR / "copyright-notice.html"
META = DIR / "meta.json"
FREEZE = Path("docs/phase0/r170-gaz-eurostat.json")
CEILING = 204_800
EU27 = (
    # La Grèce est `EL` chez Eurostat (un premier passage avec `GR` la disait absente).
    "AT BE BG CY CZ DE DK EE ES FI FR EL HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK"
).split()
NO_STORAGE = ("CY", "EE", "LU")
LICENCE_SENTENCE = "is authorised provided the source is acknowledged"
# Les dix plus gros stocks de l'UE au dernier mois (Phase 0), plus l'agrégat.
TEN = "IT,DE,FR,NL,AT,HU,PL,SK,CZ,EU27_2020"


def _out(text: str) -> None:
    sys.stdout.buffer.write((text + "\n").encode("ascii", "replace"))


def _size(obj) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def fetch() -> int:
    import httpx

    DIR.mkdir(parents=True, exist_ok=True)
    params = es.build_params(es.INDICATORS[KEY])
    headers = {"User-Agent": "FinTerminal/1.0"}
    try:
        r = httpx.get(f"{EUROSTAT_BASE_URL}/nrg_stk_gasm", params=params, headers=headers,
                      timeout=60)
        lic = httpx.get(es.LICENCE_URL, headers=headers, timeout=60, follow_redirects=True)
    except httpx.HTTPError as exc:
        _out(f"reseau muet : {type(exc).__name__}")
        return 3
    if r.status_code != 200:
        _out(f"eurostat HTTP {r.status_code}")
        return 3
    RAW.write_bytes(r.content)
    LICENCE.write_bytes(lic.content)
    META.write_text(json.dumps({
        "url": str(r.url), "bytes": len(r.content), "read_on": date.today().isoformat(),
        "licence_status": lic.status_code, "licence_bytes": len(lic.content),
    }, indent=2), encoding="utf-8")
    _out(f"lu : {len(r.content)} octets ; licence HTTP {lic.status_code}")
    return 0


async def _served(parsed: dict, today: date) -> tuple[dict, dict]:
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                 connect_args={"check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[EurostatObservation.__table__])
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _fetch(key, since):
        return parsed, None

    await job.run(session_factory=factory, fetch=_fetch, today=today, only=[KEY])
    async with factory() as s:
        flat = await eurostat_read.read_indicator(s, KEY, geos=None, start=None, today=today)
        ten = await eurostat_read.read_indicator(s, KEY, geos=TEN.split(","), start=None,
                                                 today=today)
    await engine.dispose()
    return eurostat_read.envelope(flat), eurostat_read.envelope(ten)


def measure() -> dict | None:
    if not RAW.exists():
        _out("fichier absent : lancer --fetch")
        return None
    meta = json.loads(META.read_text(encoding="utf-8"))
    today = date.fromisoformat(meta["read_on"])
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    dims = dict(zip(raw.get("id", []), raw.get("size", [])))
    parsed, reason = es.parse_jsonstat(raw, es.INDICATORS[KEY])
    res: dict = {"read_on": meta["read_on"], "url": meta["url"], "bytes_read": meta["bytes"],
                 "dimensions": dims, "parse_refusal": reason}
    if parsed is None:
        res["criteria"] = {"C1": False}
        return res
    obs = parsed["observations"]
    last: dict[str, dict] = {}
    for o in obs:
        if o["geo"] not in last or o["period"] > last[o["geo"]]["period"]:
            last[o["geo"]] = o
    eu_with = sorted(g for g in EU27 if g in last and last[g]["value"] > 0)
    eu_zero = sorted(g for g in EU27 if g in last and last[g]["value"] == 0)
    eu_absent = sorted(g for g in EU27 if g not in last)
    newest = max(o["period"] for o in obs)
    age = (today - es.period_end(newest)).days
    flat, ten = asyncio.run(_served(parsed, today))
    lic = LICENCE.read_text(encoding="utf-8", errors="replace") if LICENCE.exists() else ""
    res.update({
        "updated": parsed["updated"],
        "unit_label": parsed["unit_label"],
        "observations": len(obs),
        "zones": len(last),
        "eu27_with_stock": eu_with,
        "eu27_zero_published": {g: last[g]["period"] for g in eu_zero},
        "eu27_absent": eu_absent,
        "newest_period": newest,
        "newest_period_age_days": age,
        "lagging_eu27": {g: last[g]["period"] for g in EU27 if g in last
                         and last[g]["period"] < newest},
        "examples": {g: [last[g]["period"], last[g]["value"]] for g in ("FR", "IT", "DE")
                     if g in last},
        "status_flags": sorted({o["status"] for o in obs if o["status"]}),
        "served_bytes_no_geo": _size(flat),
        "served_bytes_ten_zones_full_history": _size(ten),
        "ten_zones": TEN,
        "licence_http": meta["licence_status"],
        "licence_sentence_found": LICENCE_SENTENCE in lic,
    })
    res["criteria"] = {
        "C1": True,
        "C2": len(eu_with) + len([g for g in eu_zero if g not in NO_STORAGE]) >= 23
        and all(g in eu_zero for g in NO_STORAGE),
        "C3": age <= es.INDICATORS[KEY].max_period_age_days,
        "C4": res["served_bytes_no_geo"] < CEILING
        and res["served_bytes_ten_zones_full_history"] < CEILING,
        "C5": res["licence_sentence_found"],
    }
    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--freeze", action="store_true")
    a = p.parse_args(argv)
    if a.fetch:
        return fetch()
    res = measure()
    if res is None:
        return 3
    _out(json.dumps(res, indent=2, ensure_ascii=True))
    if a.freeze:
        FREEZE.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if all(res["criteria"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
