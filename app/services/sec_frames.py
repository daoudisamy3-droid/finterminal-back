"""API SEC `frames` — un concept XBRL pour TOUTES les sociétés d'une période.

`GET /api/xbrl/frames/{taxo}/{concept}/{unit}/CY{année}[Qn][I].json` rend, en
une requête, la valeur d'un concept chez chaque déposant de la période. C'est
la seule façon d'obtenir une distribution sectorielle sans 6 000 appels — et
elle a été mesurée AVANT d'être branchée (`docs/phase0/relative-valuation.md`).

Ce qui a été mesuré le 2026-09-18
---------------------------------
| appel | temps | poids | sociétés |
|---|---|---|---|
| `us-gaap/Assets/USD/CY2024Q4I` | 0,29 s | 815 Ko | 6 265 |
| `us-gaap/NetIncomeLoss/USD/CY2024` | 0,25 s | 902 Ko | 6 056 |
| `us-gaap/NetCashProvidedByUsedInOperatingActivities/USD/CY2024` | 0,34 s | 927 Ko | 6 184 |
| `us-gaap/CommonStockSharesOutstanding/shares/CY2024Q4I` | 0,29 s | 615 Ko | 4 761 |
| `us-gaap/PaymentsOfDividends/USD/CY2024` | 0,16 s | 142 Ko | **944** |

Quatre constats, et chacun a changé la conception :

1. **`ifrs-full` N'EXISTE PAS dans `frames`.** `ifrs-full/Assets/USD`,
   `/EUR`, `/GBP`, `/JPY` et `ifrs-full/ProfitLoss/USD` rendent tous **404**.
   Le percentile sectoriel est donc us-gaap SEULEMENT, et la description MCP
   le dit. Ce n'est pas une lacune de couverture, c'est l'absence pure de la
   taxonomie dans l'index.
2. **`frames` ne porte ni cours, ni code SIC, ni secteur.** Un percentile
   sectoriel de P/E demanderait une capitalisation par société ; le secteur,
   lui, se recolle par CIK → ticker (`company_tickers.json`, déjà caché pour
   le mapping CIK) → `universe.sector`. Mesuré : 5 288 des 6 265 CIK d'un
   cadre portent un ticker, **4 874 portent un secteur** (77,8 %).
3. **La fraîcheur suit les dépôts, pas le calendrier.** Au 2026-09-18,
   `CY2026Q2I` compte déjà 5 359 sociétés et `CY2025` (annuel) 5 655 contre
   6 056 pour `CY2024` — le dernier exercice n'est jamais complet, il se
   remplit pendant un an. Le `n` du secteur est donc SERVI : un percentile sur
   30 sociétés et un percentile sur 400 ne se lisent pas pareil.
4. **Un cadre annuel pèse jusqu'à 1 Mo.** On ne le cache donc JAMAIS tel
   quel : il est réduit en distributions par secteur (quelques Ko) avant
   d'entrer dans Redis, et la clé ne porte aucun symbole — un cadre sert tous
   les émetteurs de son secteur.

Un concept INSTANTANÉ (`Assets`, `CommonStockSharesOutstanding`) n'a pas de
cadre annuel : `us-gaap/Assets/USD/CY2025` rend 404, il faut `CY2025Q4I`. Les
deux formes de période sont donc explicites dans l'appelant, jamais devinées.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from app.cache import Cache
from app.config import CACHE_TTL, SEC_EDGAR_DATA_URL
from app.exceptions import SourceUnavailableError

logger = logging.getLogger(__name__)

# Version de FORME des distributions sectorielles cachées.
# v3 (D283) : le compteur de dénominateurs minuscules est désormais ventilé PAR
# SECTEUR. Sans bump, un cadre déjà chaud servirait le nouveau bloc à `null`
# pendant les 7 jours du TTL — un endpoint neuf dégradé par un cache ancien.
SECTOR_FRAMES_CACHE_VERSION = "v3"

USGAAP = "us-gaap"


def annual_period(year: int) -> str:
    """Cadre de DURÉE d'un exercice : `CY2024`."""
    return f"CY{year}"


def frame_year(period_end: str | None) -> int | None:
    """Année du cadre `CYaaaa` où la SEC range un exercice, d'après sa clôture.

    **Clôture avant le 30 juin → année civile précédente.** Mesuré sur
    `companyfacts.zip` (D75-0, `docs/phase0/cadre-secteur.md`) : 99,9989 % de
    440 121 faits annuels. L'année de la clôture n'en explique que 89,9 % —
    `TTAN` clos le 31/01/2026 est dans `CY2025`, et demander `CY2026` le
    comparait à 143 sociétés au lieu de 4 174. Le cadre instantané suit :
    une clôture de janvier est rangée en `CYaaaaQ4I` de l'année précédente.
    """
    try:
        end = date.fromisoformat(str(period_end))
    except ValueError:
        return None
    return end.year - 1 if (end.month, end.day) < (6, 30) else end.year


def instant_period(year: int) -> str:
    """Cadre INSTANTANÉ de fin d'exercice : `CY2024Q4I`.

    Le `I` final n'est pas décoratif — sans lui la SEC cherche un cadre de
    durée et rend 404 sur un concept de bilan.
    """
    return f"CY{year}Q4I"


async def fetch_frame(
    edgar: Any, concept: str, unit: str, period: str, taxonomy: str = USGAAP
) -> dict[int, float]:
    """Un cadre, réduit à `{cik: valeur}`. Ne lève jamais : `{}` sur échec.

    Passe par `EDGARService._get`, donc par `SEC_LIMITER` et le User-Agent
    obligatoire — **aucun `httpx.get` direct vers `sec.gov` ici**, c'est la
    règle de budget de débit du dépôt et elle n'a pas d'exception de commodité.

    Le cadre BRUT n'est PAS caché (`skip_cache=True`) : jusqu'à 1 Mo pièce, six
    par exercice, alors que la distribution sectorielle qu'on en tire pèse
    quelques Ko et se cache, elle, sept jours. Et il n'est jamais rendu tel
    quel à un appelant : 1 Mo de JSON n'a pas à traverser une réponse d'API.
    """
    url = (
        f"{SEC_EDGAR_DATA_URL}/api/xbrl/frames/{taxonomy}/{concept}/{unit}/{period}.json"
    )
    try:
        payload = await edgar._get(
            url, "frames", f"{taxonomy}:{concept}:{unit}:{period}", "sector_frames",
            skip_cache=True,
        )
    except SourceUnavailableError as e:
        logger.info("Cadre SEC indisponible (%s/%s/%s) : %s", concept, unit, period, e)
        return {}
    except Exception as e:  # noqa: BLE001 — 404 sur un cadre inexistant compris
        logger.info("Cadre SEC absent (%s/%s/%s) : %s", concept, unit, period, e)
        return {}

    out: dict[int, float] = {}
    for row in (payload or {}).get("data") or []:
        cik, value = row.get("cik"), row.get("val")
        if cik is None or value is None:
            continue
        try:
            out[int(cik)] = float(value)
        except (TypeError, ValueError):
            continue
    return out


def sector_cache_key(year: int) -> str:
    return Cache.build_key(
        "sector_frames", SECTOR_FRAMES_CACHE_VERSION, str(year)
    )


def sector_ttl() -> int:
    return CACHE_TTL["sector_frames"]
