"""Wrapper Redis async avec dégradation gracieuse.

Si REDIS_URL est absente ou si la connexion échoue, le cache est désactivé :
get() retourne None et set() est un no-op. L'application continue de tourner.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import redis.asyncio as aioredis

from app.config import REDIS_URL

logger = logging.getLogger(__name__)

# Borne du `ping` de `/health` : un Redis muet ne doit pas retenir la route.
PING_TIMEOUT_SECONDS = 1.0


class Cache:
    """Cache Redis async avec fallback no-op si indisponible."""

    def __init__(self) -> None:
        self.enabled: bool = False
        self._client: aioredis.Redis | None = None
        # Vrai entre la première erreur Redis d'une série et le retour.
        self._failing: bool = False

    async def connect(self) -> None:
        """Tente de se connecter à Redis. Désactive le cache si échec."""
        if REDIS_URL is None:
            self.enabled = False
            logger.warning("Cache désactivé : REDIS_URL absente")
            return
        try:
            self._client = aioredis.from_url(REDIS_URL, decode_responses=True)
            await self._client.ping()
            self.enabled = True
            logger.info("Cache Redis connecté")
        except Exception as e:
            self.enabled = False
            logger.warning("Cache désactivé : connexion Redis échouée (%s)", e)

    async def close(self) -> None:
        """Ferme la connexion Redis si ouverte."""
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception as e:
                logger.debug("Erreur fermeture Redis : %s", e)
            self._client = None
            self.enabled = False

    async def ping(self) -> bool:
        """Redis répond-il MAINTENANT ? Borné dans le temps, ne lève jamais.

        `enabled` seul date du démarrage. Un succès rallume aussi un cache que
        le démarrage avait laissé éteint.
        """
        if self._client is None:
            return False
        try:
            await asyncio.wait_for(self._client.ping(), PING_TIMEOUT_SECONDS)
        except Exception as e:
            self._failed(e)
            return False
        self.enabled = True
        self._recovered()
        return True

    def _failed(self, error: Exception) -> None:
        """Un seul avertissement par série : une page lit des dizaines de clés."""
        if not self._failing:
            self._failing = True
            logger.warning(
                "Redis en panne : les sources sont relues à chaque appel (%s)",
                str(error) or type(error).__name__,
            )

    def _recovered(self) -> None:
        if self._failing:
            self._failing = False
            logger.info("Redis répond de nouveau")

    async def get(self, key: str) -> Any | None:
        """Récupère une valeur JSON-décodée. None si absente ou erreur."""
        if not self.enabled or self._client is None:
            return None
        try:
            raw = await self._client.get(key)
            self._recovered()
            if raw is None:
                return None
            return json.loads(raw)
        except json.JSONDecodeError as e:
            logger.debug("Cache get error pour %s : %s", key, e)
            return None
        except Exception as e:
            self._failed(e)
            return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        """Stocke une valeur sérialisable en JSON avec TTL en secondes."""
        if not self.enabled or self._client is None:
            return
        try:
            payload = json.dumps(value, default=str)
        except (TypeError, ValueError) as e:
            logger.debug("Cache set error pour %s : %s", key, e)
            return
        try:
            await self._client.setex(key, ttl, payload)
            self._recovered()
        except Exception as e:
            self._failed(e)

    async def delete(self, key: str) -> None:
        """Supprime une clé du cache."""
        if not self.enabled or self._client is None:
            return
        try:
            await self._client.delete(key)
            self._recovered()
        except Exception as e:
            self._failed(e)

    @staticmethod
    def build_key(namespace: str, *parts: Any) -> str:
        """Construit une clé canonique : 'namespace:PART1:PART2:...'.

        Les parts string sont passées en majuscules ; les autres types sont
        convertis en string sans transformation.
        """
        chunks: list[str] = [namespace]
        for p in parts:
            if isinstance(p, str):
                chunks.append(p.upper())
            else:
                chunks.append(str(p))
        return ":".join(chunks)


def payload_exceeds(value: Any, max_bytes: int) -> int | None:
    """Taille sérialisée de `value` si elle dépasse `max_bytes`, sinon `None`.

    D251 (F38, F45). Le plafond BORNE L'ÉCRITURE, jamais la réponse : un
    appelant au-dessus du plafond est servi normalement, son résultat
    n'entre simplement pas en cache. C'est la seule forme de plafond qu'un
    cache a le droit de porter — refuser d'écrire est permis, refuser de
    répondre ne l'est pas.

    **Pourquoi une fonction pure et pas un paramètre de `Cache.set`.** Le
    paramètre a été écrit en premier, et il a cassé **54 tests d'un coup** :
    chaque doublure de cache des tests réimplémente `set` avec sa propre
    signature, et aucune ne connaissait le mot-clé. Un paramètre ajouté à
    une méthode que des dizaines de doublures redéfinissent est un
    changement de contrat pour toutes ; une fonction pure appelée AVANT
    `set` ne demande rien à personne. La leçon vaut au-delà de ce lot :
    **avant d'élargir la signature d'une méthode doublée partout, compter
    les doublures.**

    Rend la taille plutôt qu'un booléen pour que le refus se JOURNALISE
    avec son chiffre : « non écrit » sans l'octet est un refus qu'on ne
    peut pas instruire.
    """
    try:
        taille = len(json.dumps(value, default=str).encode("utf-8"))
    except (TypeError, ValueError):
        return None
    return taille if taille > max_bytes else None
