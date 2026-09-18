"""Fige les fixtures d'alertes de dépôt. Manuel, jamais au boot.

    python -m scripts.extract_filing_alerts_fixtures

Les fixtures sont des EXTRAITS RÉELS de `submissions/CIK….json`, jamais des
index synthétiques. Un index fabriqué à la main ne porterait ni les colonnes
mortes (`filmNumber`, `act`), ni les formes exotiques (`8-K12B`, `NT 11-K`,
`EFFECT` avec un `items` non vide), ni la fenêtre glissante des gros
déposants — c'est-à-dire précisément ce que le module doit traverser sans
broncher.

CE QUE CHAQUE ÉMETTEUR PROTÈGE — un dossier de fixtures sans cette liste, ce
serait du poids sans garde :

- **QMCO** (Quantum) — l'émetteur complet : 4 `NT 10-K`, 7 `NT 10-Q`, un
  `10-K/A`, un `10-Q/A`, un 8-K item 4.02 et un item 4.01. Il couvre à lui
  seul six des neuf types.
- **SPWR** (SunPower) — le pire cas de VOLUME mesuré sur 24 mois : 46 alertes,
  dont 21 items 1.01. C'est lui qui dit si la fenêtre et le plafond tiennent.
- **IMMR** (Immersion) — quatre `10-K/A` et un 4.02 déposés à des dates
  différentes : c'est la fixture qui prouve qu'un `10-K/A` n'est PAS un 4.02,
  et donc qu'on ne peut pas dire « retraitement » de l'un parce que l'autre
  existe.
- **RIO** (Rio Tinto) — passe la regex US à cinq lettres, dépose en `ifrs-full`
  et **n'a AUCUN 8-K** sur 1 001 dépôts (il publie des 6-K). Zéro alerte sur
  24 mois, quatre `20-F/A` au-delà : la fixture de « l'absence d'alerte n'est
  pas une absence de risque ».
- **SPY** — 275 dépôts, zéro 8-K, zéro alerte sur toute la profondeur. Le cas
  « rien du tout », distinct du précédent : ici il n'y a vraiment rien, même
  pas un amendement.
- **WFC** (Wells Fargo) — le gros déposant, et c'est lui plutôt que JPM pour
  une raison de poids au sens propre. Les deux portent EXACTEMENT la même
  propriété : chez un émetteur qui dépose plus de mille fois par an, `recent`
  n'est plus « les 1 000 derniers dépôts » mais une **fenêtre glissante de 12
  mois**, donc une demande à 24 mois n'en examine que 12 et
  `window_fully_covered` tombe à `false`. WFC la prouve avec 1 058 dépôts et
  9 pages supplémentaires ; JPM la prouverait avec 26 173 dépôts et 2,9 Mo de
  fixture, soit dix fois le plus gros fichier de `tests/fixtures/`. **On paie
  la taille là où elle achète une propriété, pas là où elle en répète une.**
  Les chiffres de JPM restent mesurés et datés dans
  `docs/phase0/filing-alerts.md`, et un test `network` rejoue le cas réel
  bout en bout.
- **XOM** (`ExxonMobil Holdings Corp`, CIK 2115436) — 29 dépôts, aucune page
  supplémentaire, 2,6 mois de profondeur : la holding neuve, où l'index est
  court pour la raison EXACTEMENT INVERSE de celle de WFC. Les deux rendent
  `window_fully_covered: false`, l'un parce qu'il dépose trop, l'autre parce
  qu'il n'existe pas depuis assez longtemps — et le payload ne prétend
  distinguer ni l'un ni l'autre, il donne la profondeur et laisse lire.

Le script ne fige que les colonnes réellement lues par le module, PLUS
`primaryDocDescription` — que le module ne lit pas, et qui est là exprès :
c'est la colonne dont un lecteur pressé attendrait qu'elle qualifie un
`10-K/A`, et `test_the_document_description_never_disambiguates_an_amendment`
la lit dans la fixture pour prouver qu'elle ne le fait pas. Les nombres attendus de `tests/test_filing_alerts.py` bougent
quand on ré-extrait — c'est voulu, comme pour les fixtures risque : un nombre
attendu qui ne bouge pas quand la donnée bouge ne teste rien.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import httpx

from app.config import SEC_EDGAR_DATA_URL, SEC_EDGAR_USER_AGENT, SEC_TICKERS_URL
from app.services.edgar import SEC_LIMITER

OUT_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "filing_alerts"

PANEL = ("QMCO", "SPWR", "IMMR", "RIO", "SPY", "WFC", "XOM")

# Les cinq colonnes que `filing_alerts` lit, plus `primaryDocDescription`
# qu'il ne lit PAS et qui est là pour qu'un test le prouve. Les dix autres
# (`filmNumber`, `act`, `size`, `isXBRL`…) ne sont pas figées : une colonne
# jamais lue ne peut pas casser, et sur WFC elles doubleraient le fichier.
_KEPT_COLUMNS = (
    "form",
    "filingDate",
    "reportDate",
    "accessionNumber",
    "items",
    "primaryDocDescription",
)


async def _get(client: httpx.AsyncClient, url: str) -> dict:
    """Un GET SEC, sous le budget de débit partagé. Sans exception."""
    await SEC_LIMITER.acquire()
    resp = await client.get(url)
    resp.raise_for_status()
    return resp.json()


async def main() -> None:
    if not SEC_EDGAR_USER_AGENT:
        raise SystemExit(
            "SEC_EDGAR_USER_AGENT absent : la SEC bannit par IP les appels sans "
            "User-Agent, et le déblocage est manuel."
        )
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, connect=15.0),
        headers={"User-Agent": SEC_EDGAR_USER_AGENT},
    ) as client:
        raw_map = await _get(client, SEC_TICKERS_URL)
        cik_of = {
            str(entry["ticker"]).upper(): str(entry["cik_str"]).zfill(10)
            for entry in raw_map.values()
        }

        for symbol in PANEL:
            cik = cik_of.get(symbol)
            if cik is None:
                print(f"{symbol}: absent de company_tickers.json, ignoré")
                continue
            submissions = await _get(
                client, f"{SEC_EDGAR_DATA_URL}/submissions/CIK{cik}.json"
            )
            recent = submissions["filings"]["recent"]
            size = len(recent["form"])
            pages = submissions["filings"].get("files") or []
            trimmed = {
                "cik": submissions.get("cik"),
                "name": submissions.get("name"),
                "filings": {
                    "recent": {
                        name: list(recent.get(name) or []) for name in _KEPT_COLUMNS
                    },
                    # Seul `filingCount` est lu ; le reste de la page (nom,
                    # bornes de dates) est gardé parce qu'il documente la
                    # fenêtre glissante que la fixture existe pour prouver.
                    "files": pages,
                },
            }
            target = OUT_DIR / f"submissions_{symbol}.json"
            target.write_text(
                json.dumps(trimmed, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            print(
                f"{symbol}: {size} dépôts, {len(pages)} pages supplémentaires, "
                f"{target.stat().st_size / 1024:.1f} Ko écrits"
            )

    (OUT_DIR / "PROVENANCE.json").write_text(
        json.dumps(
            {
                "extracted_on": date.today().isoformat(),
                "source": f"{SEC_EDGAR_DATA_URL}/submissions/CIK{{cik}}.json",
                "panel": list(PANEL),
                "columns_kept": list(_KEPT_COLUMNS),
                "note": (
                    "Extraits réels, colonnes de `filings.recent` restreintes à "
                    "celles que `app/services/filing_alerts.py` lit. Les pages "
                    "supplémentaires (`filings.files`) sont gardées telles quelles "
                    "et ne sont JAMAIS téléchargées par le service."
                ),
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"écrit : {OUT_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
