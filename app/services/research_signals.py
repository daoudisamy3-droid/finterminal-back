"""Catalogue des signaux de la littérature académique — *Open Source Asset Pricing*.

Feuille P18 du chantier Parallèle. Mesures : `docs/phase0/parallele-signaux-litterature.md`,
décision : `docs/research-signals.md`.

**Ce qui est servi : la PREUVE PUBLIÉE, jamais une prévision.** Chaque entrée est
un article — ses auteurs, son année, sa revue, sa période d'échantillon, le
rendement long-short et le t-stat qu'il annonce. Mesuré : les articles vont de
**1973 à 2016** et les échantillons s'arrêtent au plus tard en **2014**. Un
t-stat de 2016 sur un échantillon clos en 2014 n'est pas une performance
d'aujourd'hui, et le payload le dit (`meaning`) plutôt que de laisser
l'appelant le supposer.

**Aucun verdict, et c'est le même arbitrage que `/quality`.** La position d'un
chiffre face à un seuil publié est servie ; le mot qui jugerait ne l'est pas.
Les codes sont ceux des auteurs, relayés tels quels — jamais traduits en « ça
marche ». `replication_in_op` (colonne `Predictability in OP` : `1_clear`,
`2_likely`, `4_not`, `indirect`) est la preuve dans l'article D'ORIGINE ; la
reproduction est `replication_quality` (`Signal Rep Quality`).

**LES PLACEBOS SONT SERVIS, PAS CACHÉS, et c'est l'intérêt principal du jeu.**
Mesuré sur les 331 entrées : **212 prédicteurs, 114 placebos, 5 écartés** —
**14 placebos sont en `4_not`** (preuve non significative dans l'article
d'origine) et 100 en `indirect`. Un catalogue qui ne garderait que les
prédicteurs serait précisément le biais de publication que ce jeu documente.

**Le seuil de 3, et pourquoi il est servi comme une COORDONNÉE.** Sur les 208
t-stats publiés : médiane **3,67**, et **183 dépassent 1,96** — mais seulement
**133 dépassent 3,00**, le seuil que Harvey, Liu et Zhu (2016) réclamaient pour
tenir compte des tests multiples. Soit **75 résultats publiés sur 208 sous la
barre**. `t_stat_at_least_3` est de l'arithmétique sur un seuil cité, pas un
jugement sur l'article.

## Licence : CC BY-4.0, et l'attribution est SERVIE

Mesuré sur l'API du jeu : `license: cc-by-4.0`. C'est **plus permissif que ce
que la Phase 0 du lot P18 avait supposé** en lisant le GPL-2.0 du dépôt de
code : le code et les données ne portent pas la même licence. CC BY-4.0 exige
l'attribution — elle part donc dans **chaque réponse** (`license`,
`attribution`, `source_page`), jamais reléguée dans un fichier de
documentation que personne ne sert.

## `null ≠ 0`

Mesuré : **208 entrées sur 331 portent un t-stat**, 159 un rendement. Les
autres n'en publient pas — un placebo n'a pas de rendement long-short à
annoncer. Ces champs sortent à `null`, jamais à `0` : un t-stat de zéro serait
un résultat nul publié, ce qui n'est pas la même chose qu'un article qui n'en
publie aucun.
"""

from __future__ import annotations

import csv
import io
import logging
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    HUGGINGFACE_RATE_BURST,
    HUGGINGFACE_RATE_LIMIT_PER_SEC,
    RESEARCH_SIGNALS_CARD_URL,
    RESEARCH_SIGNALS_DOC_URL,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

FAMILY = "research_signals"
SOURCE = "open_source_asset_pricing"

# Budget PROPRE. Aucune limite n'est documentée par l'hôte : même prudence que
# `BUNDESBANK_LIMITER`, et surtout jamais le limiteur d'un régulateur — une
# sanction inconnue se paie plus cher qu'un débit bridé. Deux appels tous les
# sept jours derrière le cache, donc le bridage ne coûte rien.
HUGGINGFACE_LIMITER = RateLimiter(
    HUGGINGFACE_RATE_LIMIT_PER_SEC, capacity=HUGGINGFACE_RATE_BURST
)

#: Version de la FORME de ce qui est caché ici (le catalogue réduit + sa date).
_CACHE_VERSION = "v1"

LICENSE = "cc-by-4.0"
ATTRIBUTION = (
    "Chen, Andrew Y. and Zimmermann, Tom, « Open Source Cross-Sectional Asset "
    "Pricing », Critical Finance Review, 2022. Données sous licence CC BY 4.0."
)
SOURCE_PAGE = "https://huggingface.co/datasets/OpenSourceAP/CrossSection"

#: Ce que le payload affirme, et ce qu'il n'affirme pas. Servi à chaque appel :
#: un t-stat publié en 2016 sur un échantillon clos en 2014 n'est pas une
#: performance d'aujourd'hui.
MEANING = (
    "published_in_sample_evidence_at_publication_date_not_a_forecast"
)

#: Le seuil cité, avec son article. Ce n'est PAS notre seuil : c'est celui que
#: la littérature sur les tests multiples réclame, et il est nommé pour que
#: `t_stat_at_least_3` ne passe pas pour une invention du dépôt.
MULTIPLE_TESTING_NOTE = (
    "Harvey, Liu et Zhu (2016), « … and the Cross-Section of Expected Returns », "
    "Review of Financial Studies : avec des centaines de signaux testés sur les "
    "mêmes données, un t-stat de 2 ne suffit plus ; les auteurs proposent un "
    "seuil d'environ 3."
)

T_STAT_REFERENCE_THRESHOLD = 3.0

#: Colonnes du CSV -> champs servis, pour la forme COMPACTE de la liste.
#: Les textes longs (`Detailed Definition`, `Evidence Summary`, `Notes`) n'y
#: sont pas : 331 entrées complètes pèsent ~180 Ko, soit le plafond MCP de
#: 200 Ko heurté par construction. Ils sont servis par la fiche d'un signal.
_COMPACT: dict[str, str] = {
    "Acronym": "acronym",
    "LongDescription": "description",
    "Authors": "authors",
    "Year": "year",
    "Journal": "journal",
    "Cat.Signal": "kind",
    "Cat.Economic": "economic_category",
    "Cat.Data": "data_category",
    "Cat.Form": "form_category",
    "SampleStartYear": "sample_start_year",
    "SampleEndYear": "sample_end_year",
    "Predictability in OP": "replication_in_op",
    "Signal Rep Quality": "replication_quality",
    "Sign": "sign",
    "Stock Weight": "stock_weight",
    "LS Quantile": "ls_quantile",
    "Portfolio Period": "portfolio_period",
}

#: Champs supplémentaires de la FICHE d'un signal : les textes longs.
_DETAIL: dict[str, str] = {
    "Detailed Definition": "detailed_definition",
    "Evidence Summary": "evidence_summary",
    "Notes": "notes",
    "Filter": "sample_filter",
    "Quantile Filter": "quantile_filter",
    "Start Month": "start_month",
    "Key Table in OP": "key_table_in_op",
    "Test in OP": "test_in_op",
    "Acronym2": "alternate_acronym",
}

_INT_FIELDS = ("year", "sample_start_year", "sample_end_year")


def _text(value: str | None) -> str | None:
    """Une chaîne vide, un `NA` ou un blanc du CSV valent ABSENCE, pas valeur vide."""
    if value is None:
        return None
    s = value.strip()
    return None if s == "" or s.upper() in {"NA", "N/A", "NONE"} else s


def _number(value: str | None) -> float | None:
    """`null` et jamais `0` quand l'article n'en publie pas (cf. le docstring)."""
    s = _text(value)
    if s is None:
        return None
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _integer(value: str | None) -> int | None:
    n = _number(value)
    return int(n) if n is not None else None


def parse_catalogue(raw: str) -> list[dict[str, Any]]:
    """Le CSV du jeu -> une entrée par signal, champs typés, absences en `null`.

    Logique PURE : aucun réseau, aucun cache. C'est elle que les tests
    exercent sur une fixture, exactement comme `short_interest` ou
    `cot_positioning`.
    """
    rows = list(csv.DictReader(io.StringIO(raw)))
    out: list[dict[str, Any]] = []
    for row in rows:
        entry: dict[str, Any] = {}
        for src, dst in _COMPACT.items():
            entry[dst] = _integer(row.get(src)) if dst in _INT_FIELDS else _text(row.get(src))
        for src, dst in _DETAIL.items():
            entry[dst] = _text(row.get(src))
        entry["published_return_pct_per_month"] = _number(row.get("Return"))
        entry["published_t_stat"] = _number(row.get("T-Stat"))
        entry["scholar_citations"] = _integer(row.get("GScholarCites202509"))
        t = entry["published_t_stat"]
        # Arithmétique sur un seuil CITÉ (`MULTIPLE_TESTING_NOTE`), pas un
        # jugement : `null` quand l'article ne publie pas de t-stat, jamais
        # `false` — un article sans t-stat n'est pas un article sous le seuil.
        entry["t_stat_at_least_3"] = None if t is None else abs(t) >= T_STAT_REFERENCE_THRESHOLD
        if entry["acronym"]:
            out.append(entry)
    return out


def compact(entry: dict[str, Any]) -> dict[str, Any]:
    """La forme de LISTE : tout sauf les textes longs (plafond MCP, cf. `_COMPACT`)."""
    return {k: v for k, v in entry.items() if k not in _DETAIL.values()}


def summarise(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Les comptes qui rendent le jeu lisible sans le parcourir — et le PLACEBO visible."""
    def tally(field: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in entries:
            key = e.get(field) or "(non renseigné)"
            counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    t_stats = [e["published_t_stat"] for e in entries if e["published_t_stat"] is not None]
    return {
        "signals": len(entries),
        "by_kind": tally("kind"),
        "by_replication_in_op": tally("replication_in_op"),
        "by_economic_category": tally("economic_category"),
        "by_data_category": tally("data_category"),
        "with_published_t_stat": len(t_stats),
        "t_stat_at_least_1_96": sum(1 for t in t_stats if abs(t) >= 1.96),
        "t_stat_at_least_3": sum(1 for t in t_stats if abs(t) >= T_STAT_REFERENCE_THRESHOLD),
        "with_published_return": sum(
            1 for e in entries if e["published_return_pct_per_month"] is not None
        ),
    }


def filter_entries(
    entries: list[dict[str, Any]],
    *,
    kind: str | None = None,
    economic_category: str | None = None,
    data_category: str | None = None,
    replication_in_op: str | None = None,
    journal: str | None = None,
    min_t_stat: float | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    """Filtres, comparés sans tenir compte de la casse. Logique pure.

    `min_t_stat` porte sur la VALEUR ABSOLUE : un signal au signe négatif publié
    avec t = −4,2 est un résultat aussi fort qu'un t = +4,2. Et il **exclut** les
    entrées sans t-stat publié, par la même règle qu'un filtre financier du
    screener : `null > 3` ne vaut pas `true`.
    """
    def same(a: str | None, b: str | None) -> bool:
        return a is not None and b is not None and a.strip().lower() == b.strip().lower()

    out = entries
    if kind:
        out = [e for e in out if same(e.get("kind"), kind)]
    if economic_category:
        out = [e for e in out if same(e.get("economic_category"), economic_category)]
    if data_category:
        out = [e for e in out if same(e.get("data_category"), data_category)]
    if replication_in_op:
        out = [e for e in out if same(e.get("replication_in_op"), replication_in_op)]
    if journal:
        out = [e for e in out if same(e.get("journal"), journal)]
    if min_t_stat is not None:
        out = [
            e for e in out
            if e["published_t_stat"] is not None and abs(e["published_t_stat"]) >= min_t_stat
        ]
    if q:
        needle = q.strip().lower()
        out = [
            e for e in out
            if needle in (e.get("acronym") or "").lower()
            or needle in (e.get("description") or "").lower()
            or needle in (e.get("authors") or "").lower()
        ]
    return out


class ResearchSignalsClient:
    """Lecture du catalogue sur l'hôte du jeu, puis cache. Ne lève jamais.

    **À la demande + cache, PAS d'ingestion**, et c'est le même arbitrage que
    `short_interest` : le fichier pèse 183 100 octets, un seul appel, et le jeu
    n'est republié qu'une fois l'an (`Release Notes 2026.10`). Une table ingérée
    coûterait une migration et un cron pour supprimer une requête de 183 Ko.
    """

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or HUGGINGFACE_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=True,
            # `User-Agent` générique : jamais de donnée personnelle vers un tiers.
            headers={"User-Agent": "FinTerminal/1.0", "Accept": "*/*"},
        ), "research_signals")

    async def close(self) -> None:
        await self.client.aclose()

    async def _dataset_last_modified(self) -> str | None:
        """La date que l'hôte déclare pour le jeu, pour que l'ÂGE soit visible.

        Un catalogue servi sans sa date se lirait comme à jour. `None` si la
        fiche ne répond pas : l'absence est servie, pas remplacée.
        """
        try:
            await self.limiter.acquire()
            r = await self.client.get(RESEARCH_SIGNALS_CARD_URL)
            if r.status_code != 200:
                logger.warning("research_signals : fiche du jeu en %s", r.status_code)
                return None
            payload = r.json()
        except Exception as e:  # noqa: BLE001 — l'absence est servie
            logger.warning("research_signals : fiche illisible (%s)", type(e).__name__)
            return None
        value = payload.get("lastModified") if isinstance(payload, dict) else None
        return value[:10] if isinstance(value, str) else None

    async def get_catalogue(self) -> dict[str, Any] | None:
        """Le catalogue complet et sa date, caché. `None` si l'hôte est muet."""
        key = self.cache.build_key("research_signals", "catalogue", _CACHE_VERSION)
        cached = await self.cache.get(key)
        if cached is not None:
            return cached
        try:
            await self.limiter.acquire()
            r = await self.client.get(RESEARCH_SIGNALS_DOC_URL)
            if r.status_code != 200:
                logger.warning("research_signals : catalogue en %s", r.status_code)
                return None
            raw = r.text
        except Exception as e:  # noqa: BLE001 — le client ne lève jamais
            logger.warning("research_signals : catalogue injoignable (%s)", type(e).__name__)
            return None
        entries = parse_catalogue(raw)
        if not entries:
            logger.warning("research_signals : catalogue lu mais vide (%d octets)", len(raw))
            return None
        payload = {
            "entries": entries,
            "dataset_last_modified": await self._dataset_last_modified(),
            "bytes_read": len(raw.encode("utf-8")),
        }
        await self.cache.set(key, payload, CACHE_TTL[FAMILY])
        return payload
