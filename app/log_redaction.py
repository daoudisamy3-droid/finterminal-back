"""Expurgation des secrets dans les journaux.

`httpx` journalise l'URL complète de chaque requête, et FMP prend sa clé **en
query string** — c'est son protocole, pas notre choix
(`FMPService._get` : `{**params, "apikey": self.api_key}`). Chaque ligne de log
d'un appel FMP porte donc la clé en clair.

Constaté au premier run du cron d'estimations (`estimates_snapshot_phase0.md`
§11.5). Les logs Railway sont privés, donc ce n'était pas une fuite publique —
mais le dépôt refuse d'exposer jusqu'à un *fragment* de la clé partagée dans
`/api/v1/health`, et une clé en clair traverse ensuite tout ce qui agrège des
journaux.

**Un filtre, pas une coupure du logger.** Mettre `httpx` en `WARNING`
supprimerait la fuite et, avec elle, les URL — qui sont précisément ce qui rend
un diagnostic possible. Le filtre garde la ligne et retire le secret.

**Ce qui n'est PAS fait : passer la clé en en-tête.** La documentation FMP
`/stable/` ne décrit que le paramètre `apikey`, et aucune mesure ne prouve
qu'un en-tête soit accepté. Le supposer serait exactement l'écart doc/réalité
qui a fait câbler un porteur OAuth optionnel côté FINRA — à mesurer avant, pas
à câbler sur une hypothèse.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Iterable

# Les noms de paramètres dont la VALEUR est un secret. `apikey` est celui de
# FMP ; les autres sont là parce qu'ils coûtent zéro et qu'une source ajoutée
# demain n'aura pas à y penser.
_SECRET_PARAMS = ("apikey", "api_key", "token", "apiKey", "access_token")

# Capture `nom=valeur` jusqu'au prochain séparateur d'URL. La valeur peut
# contenir n'importe quoi sauf `&`, `"`, une espace ou un guillemet simple —
# ce qui suffit à s'arrêter sur `?a=1&b=2` comme sur `GET <url> "HTTP/1.1 200"`.
_SECRET_RE = re.compile(
    r"(?i)\b(" + "|".join(_SECRET_PARAMS) + r")=([^&\s\"']+)"
)

REDACTED = r"\1=***"


def redact(text: str) -> str:
    """Remplace la valeur de tout paramètre secret par `***`."""
    return _SECRET_RE.sub(REDACTED, text)


class SecretRedactingFilter(logging.Filter):
    """Expurge les secrets du message ET des arguments d'un enregistrement.

    Les deux, parce que `httpx` ne formate pas son message lui-même : il
    journalise `'HTTP Request: %s %s "%s %s %s"'` avec l'URL dans `args`. Ne
    traiter que `record.msg` laisserait donc la clé intacte — c'est le piège de
    ce filtre, et un test le verrouille.

    Un filtre qui lève ferait perdre la ligne de log ; celui-ci ne touche que ce
    qu'il sait traiter et laisse passer le reste tel quel.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str) and "=" in record.msg:
            record.msg = redact(record.msg)

        args: Any = record.args
        if isinstance(args, tuple):
            record.args = tuple(
                redact(a) if isinstance(a, str) else a for a in args
            )
        elif isinstance(args, dict):
            record.args = {
                k: (redact(v) if isinstance(v, str) else v) for k, v in args.items()
            }
        return True


# `httpcore` autant que `httpx` : le premier journalise la requête de plus bas
# niveau, et n'en filtrer qu'un laisserait la clé sortir par l'autre.
DEFAULT_LOGGERS: tuple[str, ...] = ("httpx", "httpcore", "httpcore.http11")


def install_secret_redaction(
    logger_names: Iterable[str] = DEFAULT_LOGGERS,
) -> list[str]:
    """Pose le filtre sur les loggers nommés. Idempotent.

    Rend la liste des loggers effectivement équipés — un appelant qui veut le
    journaliser peut le faire, et un test peut vérifier qu'aucun n'a été
    oublié.
    """
    installed: list[str] = []
    for name in logger_names:
        logger = logging.getLogger(name)
        if any(isinstance(f, SecretRedactingFilter) for f in logger.filters):
            installed.append(name)
            continue
        logger.addFilter(SecretRedactingFilter())
        installed.append(name)
    return installed
