"""Taux de change EUR/USD via yfinance (EURUSD=X).

EUR/USD = combien de USD vaut 1 EUR (ex: 1.08).
usd_to_eur_rate convertit ce taux en EUR par USD (ex: 0.926).

Source yfinance volontairement (pas FMP) : robuste au rate limit FMP.

**Seule une transaction DATÉE lit la BCE** (`get_eurusd_rate_at_date`, D62-2) ;
tout le reste du service est Yahoo.

**Ce service sert le SPOT du jour, et `/portfolio/risk` n'en veut pas.** Le
module risque convertit ses prix par le taux de référence ECB
(`app/services/ecb.py`), figé une fois publié. Ce n'est pas une redondance,
c'est deux questions : « combien vaut mon portefeuille maintenant » contre
« quelle volatilité sur une série de clôtures reproductible ». Les deux
endpoints exposent `fx_source` et `fx_as_of` pour que l'écart soit lisible
au lieu d'être deviné — mesuré le 20/08 : ECB 1,1576 (fixing du 18/08) contre
spot 1,1693, soit 1,01 %.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import yfinance as yf

from app.cache import Cache
from app.services.ecb import EcbClient
from app.services.markets_enrichment import weekend_quote_day
from app.services.yfinance_service import YFinanceService, session_yahoo

logger = logging.getLogger(__name__)

_PAIR = "EURUSD=X"
_TTL_CURRENT = 3600  # 1h

# Provenance du change d'une transaction datée. Préfixe `auto` : le front ne
# distingue que `manual` du reste. 20 caractères au plus (modèle de restauration).
FX_RATE_SOURCE_ECB = "auto_bce"
FX_RATE_SOURCE_SPOT = "auto_cours"

# Jours remontés pour trouver le dernier fixing : la plus longue fermeture TARGET
# (Pâques, Noël) en compte quatre.
_FIXING_LOOKBACK_DAYS = 10

# Le fixing du jour est publié vers 16:00 CET : une fenêtre qui finit
# aujourd'hui est incomplète jusque-là, elle ne se garde pas 24 h.
_TTL_FIXING_DU_JOUR = 3600

# Le snapshot `{rate, as_of}` a sa PROPRE clé, versionnée : l'ancienne clé
# `fx:EURUSD:CURRENT` stocke un float nu, qui ne sert plus qu'au repli du
# snapshot. Deux formes, deux clés — jamais un float et un objet sous le même
# nom. v2 : marché fermé, le taux est celui du vendredi (D119).
_SNAPSHOT_CACHE_VERSION = "current_snapshot_v2"

# Nom de la source servie dans les payloads. Constante plutôt que littéral :
# `/portfolio/summary` et `/portfolio/risk` exposent le même champ, et deux
# littéraux finiraient par diverger.
FX_SOURCE_YFINANCE = "yfinance"

# Clé versionnée : l'ancienne `series` porte des taux d'OUVERTURE du jour, la
# v1 un vendredi daté par une cotation de week-end (D119).
_SERIES_CACHE_KEY = "series_fin_de_journee_v2"

# Écart maximal, en jours, entre la dernière barre et le relevé courant qui la
# date : 2, du vendredi à la réouverture du dimanche soir. Au-delà la barre est
# en retard sur le marché, et le relevé appartient à une autre séance.
_MAX_SNAPSHOT_LAG_DAYS = 2


def _iso_from_epoch(ts: Any) -> str | None:
    """Epoch -> ISO 8601 UTC. `None` si absent, nul, négatif ou illisible.

    Même contrat que `normalize._epoch_to_iso` : un `0` vaut 1970-01-01, donc
    une date inventée dans un champ qui n'existe que pour être vrai.
    """
    if ts is None or isinstance(ts, bool):
        return None
    try:
        seconds = int(ts)
    except (ValueError, TypeError):
        return None
    if seconds <= 0:
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()
    except (ValueError, OSError, OverflowError):
        return None


def usd_to_eur_rate(eurusd: float | None) -> float | None:
    """Convertit EUR/USD (USD par EUR) en taux USD->EUR (EUR par USD)."""
    if eurusd and eurusd > 0:
        return 1.0 / eurusd
    return None


class FXService:
    """Récupère les taux EUR/USD courants et historiques (caché Redis)."""

    def __init__(self, cache: Cache, ecb: EcbClient | None = None) -> None:
        self.cache = cache
        # Requis par `get_eurusd_rate_at_date` seulement.
        self.ecb = ecb
        # D308 : une session ordinaire remplaçait celle du service dans le
        # singleton de yfinance, budget et drapeau d'abandon compris.
        self.session = session_yahoo("chrome124")

    async def close(self) -> None:
        """Ferme la session curl_cffi."""
        try:
            self.session.close()
        except Exception:
            pass

    async def get_eurusd_rate_current(self) -> float | None:
        """Repli du snapshot : la « clôture » de la dernière barre quotidienne.

        Ce n'est PAS le taux courant : chez Yahoo, la clôture d'une barre de
        change est le cours d'ouverture de la journée (D61,
        `docs/phase0/fx-courant.md`). None si indisponible.
        """
        cache_key = Cache.build_key("fx", "eurusd", "current")
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        def _fetch() -> float | None:
            ticker = yf.Ticker(_PAIR, session=self.session)
            df = ticker.history(period="5d")
            if df is None or df.empty:
                return None
            return float(df["Close"].dropna().iloc[-1])

        try:
            rate = await asyncio.to_thread(_fetch)
        except Exception as e:
            logger.warning("EUR/USD courant indisponible : %s", e)
            return None

        if rate is not None:
            await self.cache.set(cache_key, rate, _TTL_CURRENT)
        return rate

    def _fetch_quote(self, pair: str) -> dict[str, Any] | None:
        """Cotation `.info` d'une paire, `{price, time}` (epoch). Synchrone.

        D119 : publiée marché fermé (vendredi 17:00 à dimanche 17:00 à New
        York), elle cède la place au dernier échange du vendredi, la règle de
        `markets_forex`. Mesuré le dimanche 2026-12-06 : EUR/USD à 0,065 % de
        lui en médiane, 11 des 13 autres paires à 0,02 % ou plus
        (`docs/phase0/change-portefeuille-weekend.md`). Sans barre du vendredi
        lisible, la cotation reste, avec sa vraie heure.
        """
        ticker = yf.Ticker(pair, session=self.session)
        info = ticker.info or {}
        price = info.get("regularMarketPrice")
        if not price:
            return None
        quote = {"price": float(price), "time": info.get("regularMarketTime")}
        closed_on = weekend_quote_day(
            {
                **quote,
                "timezone": info.get("exchangeTimezoneName"),
                "instrument_type": info.get("quoteType"),
            }
        )
        if closed_on is None:
            return quote
        bars = YFinanceService._hourly_bars(ticker, "5d")
        traded = YFinanceService._last_traded_before_weekend(bars, closed_on)
        if traded is None:
            logger.warning("%s : marché fermé, barre du vendredi illisible", pair)
        return traded or quote

    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        """Taux EUR/USD courant AVEC son horodatage. `{rate, as_of}`.

        Mesuré le 20/08 en séance : `history(period="5d")` rend un dernier
        close de 1,168088 et `.info` un `regularMarketPrice` de 1,1680878.
        Hors séance les deux divergent (D61, 28/11 : 1,0972 contre 1,0939) et
        **seul `.info` sait dire QUAND**.

        Pourquoi il fallait changer de chemin plutôt qu'ajouter un champ :
        l'index du DataFrame de `history` est horodaté à **minuit Europe/London**
        (`Timestamp('2026-08-20 00:00:00+0100')`). Ce n'est pas l'instant du
        taux, c'est le début de la barre du jour. Le convertir en UTC donnerait
        `2026-08-19T23:00:00Z`, soit un instant faux, la veille au soir. Servir
        cela dans un champ dont tout le propos est de dater serait pire que ne
        rien servir. `.info` porte `regularMarketTime`, un vrai epoch — mesuré
        à 20:03:53 UTC pour un appel passé à 20:04.

        `as_of` est `null` si l'horodatage manque. **Jamais `now()`** : l'heure
        de notre serveur n'est pas l'heure de la cotation, et les confondre
        ferait passer un taux figé pour un taux frais.

        Marché fermé, le taux et son heure sont ceux du dernier échange du
        vendredi (D119, `_fetch_quote`).

        Dégradation : si `.info` échoue, on retombe sur l'ancien chemin, avec
        `as_of: null`. `/summary` continue de servir un taux — c'est la
        provenance qui manque, pas la valeur.
        """
        cache_key = Cache.build_key("fx", "eurusd", _SNAPSHOT_CACHE_VERSION)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        def _fetch() -> dict[str, Any] | None:
            quote = self._fetch_quote(_PAIR)
            if quote is None:
                return None
            return {"rate": quote["price"], "as_of": _iso_from_epoch(quote["time"])}

        snapshot: dict[str, Any] | None = None
        try:
            snapshot = await asyncio.to_thread(_fetch)
        except Exception as e:  # noqa: BLE001
            logger.warning("EUR/USD snapshot indisponible : %s", e)

        if snapshot is None:
            rate = await self.get_eurusd_rate_current()
            logger.info(
                "EUR/USD : repli sur le close quotidien, sans horodatage "
                "(taux=%s)", rate
            )
            return {"rate": rate, "as_of": None}

        await self.cache.set(cache_key, snapshot, _TTL_CURRENT)
        return snapshot

    async def get_eur_cross_quote(self, currency: str) -> dict[str, Any] | None:
        """Cotation `EUR<C>=X` : `{price, time}` (devise pour 1 EUR, epoch).

        R8-1. Marché fermé, le dernier échange du vendredi (D119). Ni inversée
        ni jugée sur son âge : c'est `eur_equivalent.build_eur_equivalent` qui
        juge l'âge et inverse le taux, pour que la règle se teste sans réseau.
        Le sens `EUR<C>=X` est le seul lu — mesuré le 2026-11-16 sur 14
        devises (`docs/phase0/equivalent-euro.md` §6.2). `None` si la source
        est muette ; la raison part au log, jamais un taux par défaut.
        """
        code = currency.strip().upper()
        cache_key = Cache.build_key("fx", "eur_cross", "v2", code)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            quote = await asyncio.to_thread(self._fetch_quote, f"EUR{code}=X")
        except Exception as e:  # noqa: BLE001
            logger.warning("EUR%s=X indisponible : %s", code, e)
            return None
        if quote is not None:
            await self.cache.set(cache_key, quote, _TTL_CURRENT)
        return quote

    async def get_eurusd_daily_series(self, period: str) -> dict[str, float]:
        """Série quotidienne EUR/USD `{"AAAA-MM-JJ": taux}` sur `period`.

        **Le taux du jour J est celui de FIN de journée**, c'est-à-dire
        l'ouverture de la barre SUIVANTE : la « clôture » Yahoo d'une barre de
        change est son ouverture, à 0,199 % d'écart médian de la clôture de New
        York contre 0,046 % pour l'ouverture suivante
        (`docs/phase0/change-historique.md`). La dernière barre n'a pas de
        suivante : elle prend le relevé courant s'il est daté de sa séance,
        sinon elle manque — jamais son ouverture.

        Un appel unique pour toute la fenêtre, là où `get_eurusd_rate_at_date`
        en coûte un PAR JOUR : sur 123 séances, la différence est de 123
        allers-retours contre 1. Chaque date garde sa propre clé de cache
        historique, mais rien n'oblige à les remplir une par une.

        **Aucune interpolation, aucun report** ici : la série est rendue telle
        que la source la donne, avec ses trous. C'est l'appelant qui décide
        quoi en faire — `/portfolio/history` reporte la dernière clôture
        connue et le DIT dans son payload, `/portfolio/risk` exclut la séance.
        Deux règles justes, chacune pour sa question ; les mélanger ici les
        rendrait indiscernables.

        Rend `{}` si la source est muette, jamais une exception : une courbe
        sans change se refuse en aval avec sa raison, elle ne fait pas tomber
        la page.
        """
        cache_key = Cache.build_key("fx", "eurusd", _SERIES_CACHE_KEY, period)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        def _fetch() -> tuple[dict[str, float], date | None]:
            ticker = yf.Ticker(_PAIR, session=self.session)
            df = ticker.history(period=period, interval="1d", auto_adjust=False)
            if df is None or df.empty:
                return {}, None
            # D119 : marché fermé, Yahoo pose une barre provisoire datée du
            # week-end (une sur 5 972 le 2026-12-06, celle du jour). Son
            # ouverture passait pour la fin du vendredi, à 0,13 % de son
            # dernier échange.
            df = df[df.index.dayofweek < 5]
            if df.empty:
                return {}, None
            days = [index.date() for index in df.index]
            out: dict[str, float] = {}
            for day, value in zip(days, df["Open"].iloc[1:]):
                # `value != value` teste le NaN sans importer numpy. yfinance
                # en rend un sur la séance du jour des places européennes —
                # mesuré le 2026-08-21 sur AIXA.DE et ISDW.L. Un NaN n'est pas
                # un cours, et le laisser passer contaminerait toute somme
                # qui le touche.
                if value is None or value != value:
                    continue
                out[str(day)] = float(value)
            return out, days[-1]

        try:
            series, last_day = await asyncio.to_thread(_fetch)
        except Exception as e:  # noqa: BLE001
            logger.warning("Série EUR/USD %s indisponible : %s", period, e)
            return {}

        if last_day is not None:
            snapshot = await self.get_eurusd_snapshot()
            rate, as_of = snapshot.get("rate"), snapshot.get("as_of")
            # `as_of` absent : le taux est le repli sur la barre du jour, donc
            # une ouverture.
            if rate and as_of:
                lag = (datetime.fromisoformat(as_of).date() - last_day).days
                if 0 <= lag <= _MAX_SNAPSHOT_LAG_DAYS:
                    series[str(last_day)] = float(rate)

        if series:
            await self.cache.set(cache_key, series, _TTL_CURRENT)
        return series

    @staticmethod
    def _today() -> date:
        """Le jour courant à l'heure de la BCE."""
        return datetime.now(ZoneInfo("Europe/Paris")).date()

    async def get_eurusd_rate_at_date(
        self, at_date: date
    ) -> tuple[float, str] | None:
        """Change d'une transaction datée : `(EUR/USD, provenance)`. None si KO.

        Le fixing BCE du jour, à 0,105 % d'écart médian du marché à 11:00 à New
        York contre 0,461 % au 90ᵉ centile pour la barre Yahoo du jour
        (`docs/phase0/change-historique.md`). Un jour passé sans fixing
        (week-end, férié TARGET) prend le dernier d'avant ; aujourd'hui avant
        la publication prend le cours courant. Une BCE muette ne se remplace
        pas : la saisie refuse et propose le taux manuel.
        """
        today = self._today()
        end = min(at_date, today)
        fixings = await self.ecb.get_eurusd_reference_rates(
            end - timedelta(days=_FIXING_LOOKBACK_DAYS),
            end,
            ttl=_TTL_FIXING_DU_JOUR if end == today else None,
        )
        if not fixings:
            return None
        if at_date >= today and at_date.isoformat() not in fixings:
            rate = (await self.get_eurusd_snapshot()).get("rate")
            return (float(rate), FX_RATE_SOURCE_SPOT) if rate else None
        return fixings[max(fixings)], FX_RATE_SOURCE_ECB

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return usd_to_eur_rate(eurusd)
