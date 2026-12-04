"""D89 : chaque rubrique 8-K est-elle servie ou ecartee avec son motif ?

    python -m scripts.measure_rubriques_8k            # relit le gel, hors reseau
    python -m scripts.measure_rubriques_8k --fetch    # refait le gel (SEC)

Protocole et criteres : docs/phase0/rubriques-8k.md. Les comptes et les tailles
passent par `app/services/filing_alerts.py` : rejouee apres un changement de
perimetre, la sonde mesure le perimetre du jour.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import httpx

from app.config import SEC_EDGAR_DATA_URL, SEC_EDGAR_USER_AGENT, SEC_TICKERS_URL
from app.services import filing_alerts as fa
from app.services.edgar import SEC_LIMITER

GEL = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "rubriques-8k.json"

# Les emetteurs nommes par docs/phase0/filing-alerts.md, puis les titres US du
# portefeuille et de la liste suivie releves au MCP le 2026-12-04.
PANEL = (
    "AAPL", "MSFT", "KO", "JNJ", "PFE", "QMCO", "SPWR", "CORZ", "CLMT", "IMMR",
    "BNED", "MARA", "RIOT", "PLUG", "JPM", "MS", "GS", "C", "BAC", "WFC", "RIO",
    "SPY", "XOM",
    "EOG", "TMDX", "TTAN", "CRWD", "NVO", "VOXR", "NAVN", "RS", "MPWR", "KEX",
    "ARDX",
)

PLAFOND = 200_000
FORMES_HORS_8K = (
    fa.LATE_FILING_FORMS | fa.ANNUAL_AMENDMENT_FORMS | fa.QUARTERLY_AMENDMENT_FORMS
    | {f"{f}/A" for f in fa.LATE_FILING_FORMS}
)


async def _get(client: httpx.AsyncClient, url: str) -> dict:
    await SEC_LIMITER.acquire()
    resp = await client.get(url)
    resp.raise_for_status()
    return resp.json()


async def fetch() -> int:
    if not SEC_EDGAR_USER_AGENT:
        print("SEC_EDGAR_USER_AGENT absent : rien n'est ecrit")
        return 3
    today = date.today()
    depuis = (today - timedelta(days=round(fa.MAX_MONTHS * 30.44))).isoformat()
    emetteurs: dict[str, dict] = {}
    absents: list[str] = []
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, connect=15.0),
        headers={"User-Agent": SEC_EDGAR_USER_AGENT},
    ) as client:
        table = await _get(client, SEC_TICKERS_URL)
        cik_of = {str(e["ticker"]).upper(): str(e["cik_str"]).zfill(10) for e in table.values()}
        for symbole in PANEL:
            if symbole not in cik_of:
                absents.append(symbole)
                continue
            brut = await _get(
                client, f"{SEC_EDGAR_DATA_URL}/submissions/CIK{cik_of[symbole]}.json"
            )
            recent = brut["filings"]["recent"]
            lignes = []
            for forme, depot, items in zip(recent["form"], recent["filingDate"], recent["items"]):
                forme = str(forme).strip().upper()
                if depot < depuis:
                    continue
                if forme.startswith("8-K"):
                    lignes.append([forme, depot, str(items or "")])
                elif forme in FORMES_HORS_8K:
                    lignes.append([forme, depot, ""])
            emetteurs[symbole] = {
                "cik": brut.get("cik"),
                "name": brut.get("name"),
                "filings_scanned": len(recent["form"]),
                "covers_from": recent["filingDate"][-1] if recent["filingDate"] else None,
                "lignes": lignes,
            }
            print(f"{symbole}: {len(lignes)} depots retenus")
    GEL.write_text(
        json.dumps(
            {"releve_le": today.isoformat(), "depuis": depuis, "absents": absents,
             "emetteurs": emetteurs},
            ensure_ascii=False, separators=(",", ":"),
        ) + "\n",
        encoding="utf-8",
    )
    print(f"ecrit : {GEL.name} ({GEL.stat().st_size / 1024:.0f} Ko), absents : {absents}")
    return 0


def _extrait(emetteur: dict) -> dict:
    lignes = emetteur["lignes"]
    soumissions = {
        "cik": emetteur["cik"],
        "name": emetteur["name"],
        "filings": {"recent": {
            "form": [l[0] for l in lignes],
            "filingDate": [l[1] for l in lignes],
            "reportDate": [l[1] for l in lignes],
            "accessionNumber": [f"0000000000-26-{i:06d}" for i in range(len(lignes))],
            "items": [l[2] for l in lignes],
        }},
    }
    extrait = fa.extract_alerts(soumissions)
    extrait["index"]["covers_from"] = emetteur["covers_from"]
    extrait["index"]["filings_scanned"] = emetteur["filings_scanned"]
    return extrait


def _taille(symbole: str, data: dict) -> int:
    enveloppe = {"source": "edgar", "data": data, "symbol": symbole, "family": "filing_alerts"}
    return len(json.dumps(enveloppe, ensure_ascii=False, separators=(",", ":")).encode())


def pire_possible() -> int:
    """`MAX_LIMIT` alertes a l'etiquette la plus longue, CIK a dix chiffres."""
    longue = max(fa.ALERT_TYPES, key=lambda s: len((s["label"] + s["type"]).encode()))
    une = {
        "type": longue["type"], "label": longue["label"], "form": "8-K12B/A",
        "item": "4.02", "filed_date": "2026-12-04", "report_date": "2026-12-03",
        "accession_number": "0001628280-26-059879",
        "url": fa.filing_url("1234567890", "0001628280-26-059879"),
    }
    data = fa.build_payload(
        {"alerts": [dict(une) for _ in range(fa.MAX_LIMIT)], "entity_name": "X" * 120,
         "cik": 1234567890, "index": {"filings_scanned": 26173, "covers_from": "2015-01-01"}},
        today=date(2026, 12, 4), months=fa.MAX_MONTHS, limit=fa.MAX_LIMIT,
    )
    return _taille("ZZZZZ", data)


def lire() -> int:
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    today = date.fromisoformat(gel["releve_le"])
    connues = set(fa.ITEM_TO_TYPE) | {r["item"] for r in fa.EXCLUDED_ITEMS}
    debut_24 = (today - timedelta(days=round(24 * 30.44))).isoformat()
    par_item: dict[str, list] = {}
    huit_k = Counter()
    coupes, pire_reel, pire_defaut, alertes_24 = [], (0, ""), (0, ""), 0
    for symbole, emetteur in gel["emetteurs"].items():
        for forme, depot, items in emetteur["lignes"]:
            if not forme.startswith("8-K"):
                continue
            huit_k["120"] += 1
            huit_k["24"] += depot >= debut_24
            for item in fa.parse_items(items):
                ligne = par_item.setdefault(item, [0, 0, set()])
                ligne[0] += 1
                if depot >= debut_24:
                    ligne[1] += 1
                    ligne[2].add(symbole)
        extrait = _extrait(emetteur)
        defaut = fa.build_payload(extrait, today=today)
        pire_defaut = max(pire_defaut, (_taille(symbole, defaut), symbole))
        alertes_24 += defaut["window"]["alerts_in_window"]
        if defaut["window"]["truncated"]:
            coupes.append((symbole, defaut["window"]["alerts_in_window"]))
        large = fa.build_payload(extrait, today=today, months=fa.MAX_MONTHS, limit=fa.MAX_LIMIT)
        pire_reel = max(pire_reel, (_taille(symbole, large), symbole))

    tues = sorted(set(par_item) - connues)
    print(f"releve le {gel['releve_le']} : {len(gel['emetteurs'])} emetteurs, "
          f"{huit_k['120']} 8-K sur {fa.MAX_MONTHS} mois, {huit_k['24']} sur 24")
    print("rubrique | statut | 8-K 120 mois | 8-K 24 mois | emetteurs 24 mois")
    for item in sorted(par_item):
        total, recent, qui = par_item[item]
        statut = ("servie" if item in fa.ITEM_TO_TYPE
                  else "ecartee" if item in connues else "TUE")
        print(f"{item} | {statut} | {total} | {recent} | {len(qui)}")
    print(f"perimetre : {len(fa.ITEM_TO_TYPE)} servies, {len(fa.EXCLUDED_ITEMS)} ecartees")
    print(f"K1 rubriques observees et tues : {len(tues)} {tues}")
    print(f"K2 pire payload reel (120 mois, limit {fa.MAX_LIMIT}) : "
          f"{pire_reel[0]} o ({pire_reel[1]}), tenu : {pire_reel[0] < PLAFOND}")
    possible = pire_possible()
    print(f"K3 pire payload possible : {possible} o, tenu : {possible < PLAFOND}")
    print(f"alertes a 24 mois (defaut) : {alertes_24} ; coupes a {fa.DEFAULT_LIMIT} : {coupes}")
    print(f"pire payload reel aux parametres par defaut : {pire_defaut[0]} o ({pire_defaut[1]})")
    ardx = fa.build_payload(_extrait(gel["emetteurs"]["ARDX"]), today=today, months=3)
    print(f"ARDX 3 mois : {[(a['filed_date'], a['item']) for a in ardx['alerts']]}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(fetch()) if "--fetch" in sys.argv else lire())
