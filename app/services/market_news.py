"""Fil d'actualités générales de marché — normalisation et refus nommés.

Ce module ne contient AUCUN appel réseau : il met en forme ce que
`FinnhubClient.get_general_news` rend, et nomme les quatre façons de ne rien
servir. Le découpage est volontaire — toute la logique vérifiable est ici,
testable sans clé et sans réseau, et la route ne fait que du transport.

CE QUE LA SOURCE SERT, MESURÉ LE 2026-10-04
-------------------------------------------
`GET /news?category=general` rend **100 articles** par appel, neuf champs sur
chacun, aucun champ manquant sur les 100. Deux surprises, toutes deux dans
`docs/phase0/market-news.md` :

1. `related` est vide sur **100 articles** sur 100. Le champ existe, la source
   ne le remplit jamais sur ce fil : il est servi à `null`, pas à `""`.
2. Le fil **n'est pas une édition du jour**. Les 100 articles s'étalent sur
   **92,6 heures** et **3 articles** seulement ont moins de **24 heures**. Le
   plus gros trou entre deux publications mesure **23,1 heures**, pour un
   écart médian de **19,4 minutes** : le fil est irrégulier, par rafales.
   D'où la fenêtre servie et la date portée par chaque article — une page qui
   s'intitulerait « aujourd'hui » afficherait un faux.

CE QU'ON NE FAIT PAS, ET POURQUOI
---------------------------------
Aucun classement éditorial, aucun sentiment, aucun résumé reformulé, aucun
regroupement par thème, aucune note. Le terminal mesure ; il ne juge pas une
actualité. Le seul ordre appliqué est **chronologique décroissant**, et la
source le rend déjà ainsi (vérifié : trié décroissant sur les 100 articles).

La déduplication, elle, est **inerte sur la mesure** : 0 doublon sur les 100
articles, par identifiant, par URL et par titre. Elle est conservée pour une
seule raison — son compteur est SERVI. Un lot qui se mettrait à doubler se
verrait dans le payload, au lieu de gonfler la page en silence.

Décision complète : `docs/market-news.md`.
Mesure et sonde rejouable : `docs/phase0/market-news.md`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

# --- Les quatre refus, nommés et disjoints ---------------------------------
#
# Une liste vide rendue sur un quota dépassé est indiscernable d'une journée
# sans actualité : c'est le faux vert que ce dépôt démonte partout. Les quatre
# cas ci-dessous sont les quatre façons de ne rien servir, et chacun sort avec
# `data: null` et son nom.

#: Aucune clé Finnhub dans l'environnement. Aucun appel n'est tenté.
REASON_KEY_MISSING = "finnhub_key_missing"

#: Quota Finnhub dépassé. Mesuré : **60 appels** par minute et par endpoint,
#: le 61e rend un HTTP 429. Ce n'est pas une absence d'actualité, c'est une
#: absence de droit de regarder — et elle se vide en moins de 60 secondes.
REASON_RATE_LIMITED = "finnhub_rate_limited"

#: Réseau, clé refusée, 5xx, réponse non JSON. La source n'a pas répondu.
REASON_UNAVAILABLE = "finnhub_unavailable"

#: La source a répondu, correctement, et rien n'est servable — soit zéro
#: article, soit aucun qui porte à la fois une URL, un titre et une date.
#: Jamais observé sur le relevé du 2026-10-04 (100 articles à chaque appel) ;
#: nommé plutôt que supposé impossible.
REASON_EMPTY = "source_returned_empty"

#: Avertissement porté par CHAQUE payload servi, pas seulement par la
#: documentation : un consommateur de l'API n'a pas à ouvrir le dépôt pour
#: apprendre que ce fil mélange près de quatre jours d'articles. Même règle que
#: `_YAHOO_DISCLAIMER` dans `app/routes/discovery.py`.
#:
#: Toute grandeur citée ici est dans `docs/phase0/market-news.md`, et
#: `tests/test_market_news.py` l'extrait par regex pour l'exiger.
MARKET_NEWS_NOTE = (
    "Fil « general » de Finnhub, servi tel quel : ni classement éditorial, ni "
    "sentiment, ni résumé reformulé, ni regroupement par thème. Les articles "
    "sont dans l'ordre chronologique décroissant, celui de la source. "
    "CE FIL N'EST PAS UNE ÉDITION DU JOUR : mesuré le 2026-10-04, un appel "
    "rend 100 articles étalés sur 92,6 heures, dont 3 articles seulement "
    "publiés depuis moins de 24 heures, avec un écart médian de 19,4 minutes "
    "entre deux publications et un trou maximal de 23,1 heures. La date est "
    "donc portée par chaque article, et `window` donne l'amplitude réelle du "
    "lot servi. Mesure : docs/phase0/market-news.md."
)

#: Les trois champs sans lesquels une carte mentirait. Un lien vide est un lien
#: cassé ; un titre vide est une carte muette ; une date absente est la seule
#: chose que ce payload ne doit jamais laisser deviner, sur un fil dont
#: l'amplitude mesurée est de 92,6 heures.
_REQUIRED = ("url", "headline", "published_at")


def _iso_from_unix(ts: Any) -> str | None:
    """Epoch Finnhub -> ISO 8601 UTC, ou `None` si la source n'a rien d'utile.

    Même garde que `normalize._iso_from_unix` : un `0`, un booléen ou un
    non-entier ne produit pas une date de 1970, il produit `None`.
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


def _text_or_none(value: Any) -> str | None:
    """`""` -> `None`. Servir une chaîne vide laisse croire à un champ
    renseignable ; `null` dit l'absence."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def normalize_article(item: Any) -> dict[str, Any] | None:
    """Un item Finnhub -> un article servi, ou `None` s'il n'est pas servable.

    Les neuf champs de la source sont conservés sous des noms explicites.
    Aucun champ n'est inventé, aucun n'est calculé.
    """
    if not isinstance(item, dict):
        return None

    article = {
        "id": item.get("id"),
        "headline": _text_or_none(item.get("headline")),
        "url": _text_or_none(item.get("url")),
        "published_at": _iso_from_unix(item.get("datetime")),
        "source_name": _text_or_none(item.get("source")),
        "category": _text_or_none(item.get("category")),
        "summary": _text_or_none(item.get("summary")),
        "image": _text_or_none(item.get("image")),
        # Vide sur 100 articles sur 100 : le champ est gardé parce qu'il EXISTE
        # dans la source, et servi à `null` parce qu'elle ne le remplit pas.
        "related": _text_or_none(item.get("related")),
    }
    if any(article[field] is None for field in _REQUIRED):
        return None
    return article


def _epoch(article: dict[str, Any]) -> float:
    return datetime.fromisoformat(article["published_at"]).timestamp()


def _window(articles: list[dict[str, Any]]) -> dict[str, Any]:
    """L'amplitude de CE QUI EST SERVI, jamais de ce que la source a rendu.

    Une amplitude calculée sur 100 articles et affichée au-dessus de 10 serait
    un chiffre juste collé à la mauvaise liste. Les clés subsistent à `null`
    quand il n'y a rien : un bloc qui disparaît casse l'appelant.
    """
    if not articles:
        return {
            "oldest_published_at": None,
            "newest_published_at": None,
            "span_hours": None,
        }
    newest, oldest = articles[0], articles[-1]
    return {
        "oldest_published_at": oldest["published_at"],
        "newest_published_at": newest["published_at"],
        "span_hours": round((_epoch(newest) - _epoch(oldest)) / 3600, 2),
    }


def normalize_feed(
    items: Any, limit: int | None = None
) -> dict[str, Any]:
    """La liste brute -> le bloc servi, avec ses compteurs.

    Trois compteurs, et aucun n'est décoratif : `dropped` dit combien
    d'articles la source a rendus sans URL, sans titre ou sans date ;
    `duplicates_removed` dit combien partageaient une URL ; `count` dit
    combien sont réellement servis. Sans eux, 100 articles rendus et 60 servis
    se liraient « 60 actualités aujourd'hui ».
    """
    raw = items if isinstance(items, list) else []
    normalized: list[dict[str, Any]] = []
    dropped = 0
    for item in raw:
        article = normalize_article(item)
        if article is None:
            dropped += 1
        else:
            normalized.append(article)

    # Chronologique décroissant. La source le rend déjà ainsi (vérifié sur les
    # 100 articles du relevé) ; on le garantit sans rien classer d'autre.
    normalized.sort(key=_epoch, reverse=True)

    # Déduplication sur l'URL et PAS sur le titre : deux agences qui titrent
    # pareil sont deux articles, et les fusionner perdrait une source.
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for article in normalized:
        if article["url"] in seen:
            continue
        seen.add(article["url"])
        unique.append(article)
    duplicates_removed = len(normalized) - len(unique)

    served = unique[:limit] if limit is not None else unique
    return {
        "articles": served,
        "count": len(served),
        "returned_by_source": len(raw),
        "dropped": dropped,
        "duplicates_removed": duplicates_removed,
        "window": _window(served),
        "note": MARKET_NEWS_NOTE,
    }


def refusal(reason: str) -> dict[str, Any]:
    """Un refus : 200, `data: null`, la raison nommée. Jamais `[]`."""
    return {
        "source": "none",
        "data": None,
        "cached": False,
        "unavailable_reason": reason,
    }


def served(feed: dict[str, Any], cached: bool) -> dict[str, Any]:
    """Un succès, dans l'enveloppe standard du dépôt."""
    return {
        "source": "finnhub",
        "data": feed,
        "cached": cached,
        "unavailable_reason": None,
    }
