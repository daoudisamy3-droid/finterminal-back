"""R46-1 — actualités hors US en repli : recherche Yahoo par le nom de l'émetteur.

Module pur. La route `/ticker/{s}/news` n'a rien hors US : Finnhub y est sauté,
FMP n'y rend rien, et `yfinance .news` lève sur 11 lectures sur 11, témoin US
compris (`docs/phase0/actualites-hors-us.md` §5.2). La recherche Yahoo, elle,
répond — par le NOM, jamais par le symbole hors US (0 article sur 10).

Ce module rejoue les règles de R46-0b (`docs/phase0/actualites-hors-us-nom-long.md`),
mesurées sur dix cotations : 7 alimentées sur 10 avec `longName`, 3 avec
`shortName`, qui est un champ de longueur fixe coupé (« AIXTRON SE␣…␣N »).

- le nom envoyé : `longName` (`shortName` s'il manque), réduit par la clé du
  lot 11d puis les formes juridiques retirées en fin ;
- un article est RATTACHÉ si la cotation exacte est dans ses étiquettes
  (`listing_tag`) OU si le nom réduit est dans son titre en mots entiers
  (`name_in_title`). Les deux sont servis à part : sur AIXA.DE, 13 des 20
  rattachés ne sont qu'étiquetés et parlent du marché (R46-0b §5.2). Six
  émetteurs sur dix ne sont rattachés QUE par le nom, Yahoo les étiquetant
  sous leur cotation américaine (`RIO`, `NVO`, `ASML`, `SAP`, `SHEL`).
- les autres sont écartés et comptés, jamais servis.

Aucun texte n'est jugé : « rattaché » veut dire « étiqueté ou titré au nom de
l'émetteur », jamais « porte sur lui ».
"""

from __future__ import annotations

import re
from typing import Any

from app.services.committee_risks import label_key
from app.services.normalize import _iso_from_unix

#: Les deux champs, dans l'ordre (R46-0b §2).
NAME_FIELDS = ("longName", "shortName")

#: Formes juridiques retirées en fin de nom : la liste du lot 12
#: (`scripts/measure_actualites_regles.SUFFIXES`) et celle élargie par R46-0 §2.
#: Liste fermée : un mot ajouté ici change la mesure, il exige une Phase 0.
LEGAL_SUFFIXES = frozenset(
    "inc corp corporation co company group plc ltd limited se ag sa nv "
    "holdings class a common stock "
    "a/s asa ab oyj spa s.p.a n.v s.a holding kk k.k".split()
)


def pick_name(info: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """`(nom brut, champ lu)` : `longName`, `shortName` s'il manque, `(None, None)` sinon."""
    for field in NAME_FIELDS:
        value = (info or {}).get(field)
        if isinstance(value, str) and value.strip():
            return value, field
    return None, None


def reduce_name(company: str) -> str:
    """Clé du lot 11d, puis formes juridiques retirées en fin (R46-0 §2)."""
    s = label_key(company)
    while True:
        s = s.rstrip(" .,")
        words = s.split(" ")
        if len(words) > 1 and words[-1].strip(".,") in LEGAL_SUFFIXES:
            s = " ".join(words[:-1])
            continue
        return s


def matches_name(title: str, name: str) -> bool:
    """Le nom réduit figure dans le titre, en mots entiers (`matches_name` du lot 12)."""
    pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
    return re.search(pattern, label_key(title)) is not None


def attach(symbol: str, name: str, articles: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Les articles rattachés au format FMP de la route, et le nombre d'écartés.

    L'ordre servi par Yahoo est gardé. `image` et `text` sont `null` : la
    recherche ne sert pas de résumé, et une vignette n'est pas lue.
    """
    kept: list[dict[str, Any]] = []
    for a in articles:
        by_tag = symbol in (a.get("relatedTickers") or [])
        by_name = bool(name) and matches_name(a.get("title") or "", name)
        if not (by_tag or by_name):
            continue
        kept.append(
            {
                "symbol": symbol,
                # même conversion que le chemin Finnhub de la route
                "publishedDate": _iso_from_unix(a.get("providerPublishTime")),
                "title": a.get("title"),
                "image": None,
                "site": a.get("publisher"),
                "text": None,
                "url": a.get("link"),
                "attached_by": {"listing_tag": by_tag, "name_in_title": by_name},
            }
        )
    return kept, len(articles) - len(kept)
