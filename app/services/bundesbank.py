"""Client Bundesbank — rendement quotidien du Bund 10 ans (`BBSIS`).

Gratuit, sans clé. Décision : `docs/euro-yield-curve.md`, mesures :
`docs/phase0/euro-yield-curve.md` §6.

**Pourquoi un second hôte alors que la BCE répond déjà.** Le flux `YC` est un
composite zone euro : son `REF_AREA` est figé à `U2` et il n'a aucune dimension
d'émetteur. La BCE publie bien un 10 ans allemand, dans son flux `IRS`
(« Long-term interest rate for convergence purposes »), mais **en mensuel** —
mesuré à `2026-09` le 24 octobre, soit un mois de retard. Un point mensuel posé
dans une courbe quotidienne mélangerait deux dates, ce que le module de courbe
interdit partout ailleurs. D'où la Bundesbank, quotidienne,
`1997-08-07` → 7 416 observations.

Et ce n'est PAS un doublon du composite AAA, mesuré sur 38 séances : moyenne
**+3,71 pb**, minimum **−3,52**, maximum **+9,25**, le signe changeant en cours
de mois. Vingt fois moins que les ~70 pb qui séparent les deux variantes de
notation, mais pas zéro.

## TROIS PIÈGES DE PROTOCOLE, tous mesurés, tous verrouillés par un test

1. **`format=jsondata` fait rendre 406.** C'est un paramètre propre à la BCE.
   `Accept: application/json` suffit. La première mesure de la phase 0 en avait
   conclu « la Bundesbank ne sert pas de JSON » — c'était faux, et c'est la
   raison pour laquelle ce client n'envoie aucun paramètre de format.

2. **La « même forme SDMX » est FAUSSE pour cet hôte.** La Bundesbank sert du
   SDMX-JSON **1.0** : `dataSets` et `structure` vivent sous `data`, pas à la
   racine. `EcbClient._parse_history` rend `None` sur le payload brut et rend
   les 7 416 observations sur `payload["data"]`. Le pont est donc **un
   déballage** — mais il doit être écrit, et le dire « même forme » serait faux.

3. **`lastNObservations` est ININTERPRÉTABLE ici.** Mesuré : `=5000` rend
   **3 472** observations depuis 2013 quand `startPeriod=1990-01-01` en rend
   **7 416** depuis 1997. Le paramètre ne rend donc pas « les N dernières » et
   **cache 3 944 observations sans rien dire** ; `firstNObservations=1` rend une
   liste vide. **On borne par dates, jamais par compte.** Même classe de piège
   que `limit` + `observation_start` côté FRED, en pire : là-bas la date était
   ignorée, ici c'est la profondeur qui disparaît.

Comme Finnhub, FRED, TwelveData, la BCE et la CFTC, ce client **ne lève
jamais** : il rend `None` et journalise un avertissement.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    BUNDESBANK_BASE_URL,
    BUNDESBANK_RATE_BURST,
    BUNDESBANK_RATE_LIMIT_PER_SEC,
    CACHE_TTL,
)
from app.services.ecb import EcbClient
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

# Budget PROPRE. Cf. le commentaire de `app/config.py` : autre fournisseur,
# autre politique, autre sanction — et une sanction inconnue se paie plus cher
# qu'un débit bridé.
BUNDESBANK_LIMITER = RateLimiter(
    BUNDESBANK_RATE_LIMIT_PER_SEC, capacity=BUNDESBANK_RATE_BURST
)

# Clé de série du rendement du Bund 10 ans, mesurée. `ZST` = structure par
# terme, ajustement de **Svensson** (« Zinsstrukturkurve (Svensson-Methode) /
# Börsennotierte Bundeswertpapiere / 10,0 Jahr(e) RLZ / Tageswerte »).
# Le Bund n'est donc pas davantage un point coté que le composite — à
# 2 décimales contre 6 côté BCE.
BUND_10Y_FLOW = "BBSIS"
BUND_10Y_KEY = "D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A"

# Rendement MOYEN NON PONDÉRÉ des titres fédéraux cotés de durée résiduelle de
# plus de 9 à 10 ans, quotidien (« ungewogene Umlaufsrenditen … RLZ von über 9
# bis 10 Jahren / Tageswerte »). C'est le taux sans risque des comptes en EUR
# (R11-1b) : mesuré le 2026-11-16, la série mensuelle OCDE servie jusque-là
# (`IRLTLT01DEM156N`) EST sa moyenne mensuelle — 441 mois, écart médian 0,00 pb
# — publiée avec ~47 jours de retard. Ce n'est PAS le Bund ci-dessus : le
# zéro-coupon de Svensson s'en écarte de +12,8 pb en moyenne
# (`docs/phase0/taux-sans-risque-euro.md` §7).
BUND_9_10Y_YIELD_KEY = "D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A"

# Version de forme de ce qui est caché ici : une liste `[[date ISO, valeur]]`.
_BUND_CACHE_VERSION = "v1"


class BundesbankClient:
    """Wrapper async pour l'API statistique de la Bundesbank (SDMX-JSON 1.0)."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or BUNDESBANK_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            # Aucun paramètre de format, et `Accept` explicite : cf. le piège 1.
            headers={"Accept": "application/json"},
        ), "bundesbank")

    async def close(self) -> None:
        await self.client.aclose()

    @staticmethod
    def _unwrap(payload: dict | None) -> dict | None:
        """Déballe l'enveloppe SDMX-JSON 1.0 (`{meta, data}`).

        Le parseur du dépôt attend `dataSets` et `structure` à la racine, ce que
        la BCE sert et que cet hôte ne sert pas. Un payload déjà à plat est
        rendu tel quel : le pont n'a pas à savoir d'où il vient.
        """
        if not isinstance(payload, dict):
            return None
        if "dataSets" in payload:
            return payload
        inner = payload.get("data")
        return inner if isinstance(inner, dict) else None

    async def get_bund_10y_history(
        self, start: date, end: date
    ) -> list[tuple[date, float]] | None:
        """Rendement du Bund 10 ans entre deux dates, trié ASC.

        **Bornée par dates et jamais par compte** (piège 3). `None` si la série
        est injoignable ou illisible : l'appelant décide quoi en faire.
        """
        return await self._history("bund10y", BUND_10Y_KEY, start, end)

    async def get_bund_9_10y_yield_history(
        self, start: date, end: date
    ) -> list[tuple[date, float]] | None:
        """Rendement des titres fédéraux cotés à 9-10 ans entre deux dates, trié ASC.

        Même chemin que le Bund (en-tête, déballage, parseur, bornes par dates).
        """
        return await self._history("bund9_10y_yield", BUND_9_10Y_YIELD_KEY, start, end)

    async def _history(
        self, name: str, key: str, start: date, end: date
    ) -> list[tuple[date, float]] | None:
        cache_key = Cache.build_key(
            "bundesbank",
            name,
            _BUND_CACHE_VERSION,
            key,
            start.isoformat(),
            end.isoformat(),
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            try:
                return [(date.fromisoformat(d), float(v)) for d, v in cached]
            except (TypeError, ValueError):
                pass

        url = f"{BUNDESBANK_BASE_URL}/{BUND_10Y_FLOW}/{key}"
        params: dict[str, Any] = {
            "startPeriod": start.isoformat(),
            "endPeriod": end.isoformat(),
        }
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=params)
        except httpx.TimeoutException as e:
            logger.warning("bundesbank %s timeout : %s: %s", name, type(e).__name__, e)
            return None
        except httpx.RequestError as e:
            logger.warning(
                "bundesbank %s erreur réseau : %s: %s",
                name,
                type(e).__name__,
                e or repr(e),
            )
            return None

        if resp.status_code >= 400:
            logger.warning("bundesbank %s HTTP %s", name, resp.status_code)
            return None
        try:
            payload = resp.json()
        except Exception:
            logger.warning("bundesbank %s réponse non JSON", name)
            return None

        history = EcbClient._parse_history(self._unwrap(payload))
        if not history:
            return None
        await self.cache.set(
            cache_key,
            [[d.isoformat(), v] for d, v in history],
            CACHE_TTL["macro"],
        )
        return history
