"""Tests du fil d'actualités générales de marché (`/api/v1/markets/news`).

Ce qu'ils gardent, et pourquoi chacun casserait sur une réponse PLAUSIBLE ET
FAUSSE :

1. Un refus de quota rendu en liste vide est indiscernable d'une journée sans
   actualité. Les quatre raisons sont NOMMÉES et DISJOINTES, et `data` vaut
   `null` sur chacune — jamais `[]`.
2. Le fil « general » n'est PAS une édition du jour : mesuré, 100 articles
   étalés sur 92,6 heures dont 3 publiés depuis moins de 24 heures. La date de
   chaque article et l'amplitude du lot sont donc servies, sinon la page se
   lit comme « l'actualité d'aujourd'hui » et affirme un faux.
3. Un article sans URL, sans titre ou sans date n'est pas servi : un lien vide
   est un lien cassé, et une actualité sans date est la seule chose que ce
   payload ne doit jamais laisser deviner.
4. Aucun verdict : une actualité est une actualité, pas un signal.
5. Tout chiffre servi dans un texte est dans le document de mesure.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.exceptions import RateLimitError, SourceUnavailableError
from app.routes.markets import router
from app.services import market_news

REPO_ROOT = Path(__file__).resolve().parent.parent
MEASUREMENT_DOC = "docs/phase0/market-news.md"
DECISION_DOC = "docs/market-news.md"
PROBE = "scripts/measure_market_news.py"

# Un item Finnhub RÉEL, recopié du relevé du 2026-10-04 (premier article du
# fil). Les neuf champs sont ceux que la source sert vraiment — aucun inventé.
REAL_ITEM = {
    "category": "top news",
    "datetime": 1791127985,
    "headline": "Here are 3 things we're watching in the stock market in the week ahead",
    "id": 8580874,
    "image": "https://image.cnbcfm.com/api/v1/image/108315159.jpeg",
    "related": "",
    "source": "CNBC",
    "summary": "The oil and bond markets will remain a critical driver of stocks.",
    "url": "https://www.cnbc.com/investingclub/2026/10/04/here-are-3-things.html",
}

SECOND_ITEM = {
    "category": "business",
    "datetime": 1791122401,
    "headline": "This NYC startup requires 4 days in office",
    "id": 8580871,
    "image": "",
    "related": "",
    "source": "Reuters",
    "summary": "",
    "url": "https://www.reuters.com/world/us/nyc-startup.html",
}


# ---------------------------------------------------------------------------
# 1. La normalisation : ce que la source sert, et ce qu'on en fait
# ---------------------------------------------------------------------------


def test_an_article_keeps_its_nine_source_fields_under_named_keys():
    article = market_news.normalize_article(REAL_ITEM)
    assert article is not None
    assert article["id"] == 8580874
    assert article["headline"] == REAL_ITEM["headline"]
    assert article["url"] == REAL_ITEM["url"]
    assert article["source_name"] == "CNBC"
    assert article["category"] == "top news"
    assert article["summary"] == REAL_ITEM["summary"]
    assert article["image"] == REAL_ITEM["image"]
    # La date est servie en ISO 8601 UTC, pas en epoch : un horodatage nu se
    # lit dans le mauvais fuseau une fois sur deux.
    assert article["published_at"] == "2026-10-04T15:33:05+00:00"


def test_the_related_field_is_null_because_the_source_never_fills_it():
    """`related` est vide sur 100 articles sur 100 (relevé du 2026-10-04).

    Servir `""` laisserait croire à un champ renseignable ; `null` dit
    l'absence. Le champ est conservé parce qu'il EXISTE dans la source.
    """
    assert market_news.normalize_article(REAL_ITEM)["related"] is None


def test_an_empty_summary_or_image_is_null_never_an_empty_string():
    article = market_news.normalize_article(SECOND_ITEM)
    assert article["summary"] is None
    assert article["image"] is None


@pytest.mark.parametrize(
    "broken",
    [
        {**REAL_ITEM, "url": ""},
        {**REAL_ITEM, "url": None},
        {**REAL_ITEM, "headline": ""},
        {**REAL_ITEM, "datetime": 0},
        {**REAL_ITEM, "datetime": None},
    ],
)
def test_an_article_without_url_headline_or_date_is_NOT_served(broken):
    """Les trois champs sans lesquels la carte mentirait.

    Un lien vide est un lien cassé ; un titre vide est une carte muette ; une
    date absente est exactement ce que la mesure interdit de laisser deviner
    sur un fil qui mélange 92,6 heures d'articles.
    """
    assert market_news.normalize_article(broken) is None


def test_the_dropped_articles_are_COUNTED_not_silently_swallowed():
    feed = market_news.normalize_feed([REAL_ITEM, {**SECOND_ITEM, "url": ""}])
    assert feed["count"] == 1
    assert feed["dropped"] == 1


# ---------------------------------------------------------------------------
# 2. Déduplication : mesurée à ZÉRO, donc observable
# ---------------------------------------------------------------------------


def test_duplicates_are_removed_by_url_and_the_count_is_SERVED():
    """Mesuré : 0 doublon sur 100 articles, par identifiant, par URL et par
    titre. La déduplication est donc INERTE aujourd'hui — et c'est précisément
    pour ça que son compteur est servi : un lot qui se mettrait à doubler se
    verrait dans le payload au lieu de gonfler la page en silence.
    """
    feed = market_news.normalize_feed([REAL_ITEM, dict(REAL_ITEM), SECOND_ITEM])
    assert feed["count"] == 2
    assert feed["duplicates_removed"] == 1
    assert market_news.normalize_feed([REAL_ITEM, SECOND_ITEM])["duplicates_removed"] == 0


def test_two_articles_sharing_a_headline_but_not_a_url_are_BOTH_served():
    """On déduplique sur l'URL, pas sur le titre : deux agences qui titrent
    pareil sont deux articles, et les fusionner perdrait une source."""
    twin = {**SECOND_ITEM, "url": "https://apnews.com/other", "id": 999,
            "headline": REAL_ITEM["headline"]}
    assert market_news.normalize_feed([REAL_ITEM, twin])["count"] == 2


# ---------------------------------------------------------------------------
# 3. La fenêtre : l'amplitude réelle du lot, servie
# ---------------------------------------------------------------------------


def test_the_window_serves_the_real_span_of_the_batch():
    feed = market_news.normalize_feed([REAL_ITEM, SECOND_ITEM])
    window = feed["window"]
    assert window["newest_published_at"] == "2026-10-04T15:33:05+00:00"
    assert window["oldest_published_at"] == "2026-10-04T14:00:01+00:00"
    assert window["span_hours"] == pytest.approx(1.55, abs=0.01)


def test_the_window_is_null_when_nothing_is_served_but_the_keys_REMAIN():
    feed = market_news.normalize_feed([])
    assert feed["count"] == 0
    assert feed["window"]["newest_published_at"] is None
    assert feed["window"]["span_hours"] is None


def test_the_articles_are_served_newest_first():
    """La source les sert déjà dans cet ordre (vérifié : trié décroissant sur
    100 articles). On le GARANTIT sans rien classer d'autre : ce n'est pas un
    classement éditorial, c'est l'ordre chronologique."""
    feed = market_news.normalize_feed([SECOND_ITEM, REAL_ITEM])
    assert [a["id"] for a in feed["articles"]] == [8580874, 8580871]


# ---------------------------------------------------------------------------
# 4. Les refus : nommés, disjoints, jamais une liste vide muette
# ---------------------------------------------------------------------------


def test_the_four_refusal_reasons_are_NAMED_and_DISJOINT():
    reasons = {
        market_news.REASON_KEY_MISSING,
        market_news.REASON_RATE_LIMITED,
        market_news.REASON_UNAVAILABLE,
        market_news.REASON_EMPTY,
    }
    assert len(reasons) == 4
    assert all(r and r.islower() for r in reasons)


def test_a_refusal_serves_data_NULL_never_an_empty_list():
    """Le faux vert que ce dépôt démonte partout : une liste vide rendue sur un
    quota dépassé est indiscernable d'une journée sans actualité."""
    for reason in (
        market_news.REASON_KEY_MISSING,
        market_news.REASON_RATE_LIMITED,
        market_news.REASON_UNAVAILABLE,
        market_news.REASON_EMPTY,
    ):
        payload = market_news.refusal(reason)
        assert payload["data"] is None
        assert payload["data"] != []
        assert payload["unavailable_reason"] == reason
        assert payload["source"] == "none"


# ---------------------------------------------------------------------------
# 5. La route : 200 partout, jamais 500, le quota NOMMÉ
# ---------------------------------------------------------------------------


class _FakeCache:
    def __init__(self) -> None:
        self.store: dict[str, object] = {}
        self.sets: list[tuple[str, int]] = []

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value, ttl: int) -> None:
        self.store[key] = value
        self.sets.append((key, ttl))


class _FakeFinnhub:
    """Le client réel lève ; `_safe` n'est PAS utilisé par cette route."""

    def __init__(self, result=None, raises: Exception | None = None) -> None:
        self.result = result
        self.raises = raises
        self.calls = 0

    async def get_general_news(self):
        self.calls += 1
        if self.raises is not None:
            raise self.raises
        return self.result


def _client(finnhub=None, cache=None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.finnhub = finnhub
    app.state.cache = cache if cache is not None else _FakeCache()
    return TestClient(app)


def test_the_route_serves_the_standard_envelope():
    with _client(_FakeFinnhub([REAL_ITEM, SECOND_ITEM])) as client:
        response = client.get("/api/v1/markets/news")
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) >= {"source", "data", "cached", "unavailable_reason"}
        assert body["source"] == "finnhub"
        assert body["unavailable_reason"] is None
        assert body["data"]["count"] == 2
        assert body["data"]["note"]


def test_a_rate_limit_is_served_as_a_NAMED_reason_and_a_200():
    """Back #130 a fermé trois routes qui rendaient « Internal Server Error »
    en texte brut. Un quota Finnhub dépassé ne doit ni faire un 500, ni se
    déguiser en fil vide."""
    with _client(_FakeFinnhub(raises=RateLimitError("finnhub"))) as client:
        response = client.get("/api/v1/markets/news")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["unavailable_reason"] == market_news.REASON_RATE_LIMITED
        assert body["data"] is None
        assert body["source"] == "none"


def test_an_unavailable_source_is_served_as_a_NAMED_reason_and_a_200():
    with _client(
        _FakeFinnhub(raises=SourceUnavailableError("finnhub", "erreur réseau"))
    ) as client:
        body = _ok(client.get("/api/v1/markets/news"))
        assert body["unavailable_reason"] == market_news.REASON_UNAVAILABLE
        assert body["data"] is None


def test_a_missing_key_is_served_as_a_NAMED_reason_WITHOUT_calling_the_source():
    with _client(None) as client:
        body = _ok(client.get("/api/v1/markets/news"))
        assert body["unavailable_reason"] == market_news.REASON_KEY_MISSING
        assert body["data"] is None


def test_an_empty_feed_is_NOT_confused_with_a_refusal_but_is_still_NAMED():
    """La source répond, correctement, et ne sert rien. Jamais observé sur le
    relevé du 2026-10-04 (100 articles à chaque appel) — donc le cas est
    nommé plutôt que supposé impossible."""
    with _client(_FakeFinnhub([])) as client:
        body = _ok(client.get("/api/v1/markets/news"))
        assert body["unavailable_reason"] == market_news.REASON_EMPTY
        assert body["data"] is None


def test_every_article_dropped_leaves_the_refusal_NAMED_not_an_empty_list():
    with _client(_FakeFinnhub([{**REAL_ITEM, "url": ""}])) as client:
        body = _ok(client.get("/api/v1/markets/news"))
        assert body["unavailable_reason"] == market_news.REASON_EMPTY
        assert body["data"] is None


def _ok(response):
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# 6. Cache et limite
# ---------------------------------------------------------------------------


def test_the_second_call_is_served_from_cache_WITHOUT_touching_the_source():
    cache, finnhub = _FakeCache(), _FakeFinnhub([REAL_ITEM, SECOND_ITEM])
    with _client(finnhub, cache) as client:
        first = _ok(client.get("/api/v1/markets/news"))
        second = _ok(client.get("/api/v1/markets/news"))
    assert first["cached"] is False and second["cached"] is True
    assert finnhub.calls == 1
    assert second["data"]["count"] == first["data"]["count"]


def test_the_cache_ttl_is_the_one_declared_in_config():
    cache = _FakeCache()
    with _client(_FakeFinnhub([REAL_ITEM]), cache) as client:
        _ok(client.get("/api/v1/markets/news"))
    assert cache.sets and cache.sets[0][1] == CACHE_TTL["market_news"]


def test_a_refusal_is_NEVER_cached():
    """Un quota dépassé se vide en une minute (mesuré : 60 appels/minute, le
    compteur repart). Le cacher 900 secondes transformerait une seconde de
    dépassement en un quart d'heure de page vide."""
    cache = _FakeCache()
    with _client(_FakeFinnhub(raises=RateLimitError("finnhub")), cache) as client:
        _ok(client.get("/api/v1/markets/news"))
    assert cache.sets == []


def test_an_out_of_range_limit_is_422_BEFORE_any_call():
    finnhub = _FakeFinnhub([REAL_ITEM, SECOND_ITEM])
    with _client(finnhub) as client:
        assert client.get("/api/v1/markets/news?limit=0").status_code == 422
        assert client.get("/api/v1/markets/news?limit=101").status_code == 422
        assert finnhub.calls == 0
        body = _ok(client.get("/api/v1/markets/news?limit=1"))
        assert body["data"]["count"] == 1


def test_the_limit_truncates_the_served_list_but_the_window_follows_it():
    """La fenêtre décrit CE QUI EST SERVI, pas ce que la source a rendu : une
    amplitude calculée sur 100 articles et affichée au-dessus de 10 serait un
    chiffre juste collé à la mauvaise liste."""
    with _client(_FakeFinnhub([REAL_ITEM, SECOND_ITEM])) as client:
        body = _ok(client.get("/api/v1/markets/news?limit=1"))
    window = body["data"]["window"]
    assert window["newest_published_at"] == window["oldest_published_at"]
    assert window["span_hours"] == 0.0


# ---------------------------------------------------------------------------
# 7. Zéro verdict
# ---------------------------------------------------------------------------

# Les mots de jugement que `check-benchmark.mjs` grep côté front, repris ici sur
# les textes SERVIS par le back : le refus de verdict se tient aux deux bouts de
# la chaîne.
#
# **Appariés sur une FRONTIÈRE DE MOT, et c'est une correction payée ici** : en
# simple sous-chaîne, « cher » matche « affi-cher-ait » et le contrôle refuse une
# phrase qui ne juge rien. Un verdict est un MOT, pas une suite de lettres. Les
# radicaux (« recommand- », « surpondér- ») gardent leur `\w*` final pour couvrir
# les flexions, les mots pleins sont bornés des deux côtés.
VERDICT_WORDS = (
    "acheter", "vendre", "achat", "vente", "chère", "attractif", "surévalué",
    "sous-évalué", "opportunité", "conseil", "haussier", "baissier", "signal",
    "prometteur", "risqué", "sûr", "excellent", "bon marché",
)
VERDICT_STEMS = ("recommand", "surpondér", "sous-pondér", "cher ")


def test_no_served_text_carries_a_verdict_word():
    texts = {
        "note": market_news.MARKET_NEWS_NOTE,
        "docstring du module": market_news.__doc__,
        "docstring de la route": _route_news_description(),
    }
    patterns = [(w, re.compile(rf"\b{re.escape(w)}\b")) for w in VERDICT_WORDS]
    patterns += [(s, re.compile(rf"\b{re.escape(s)}\w*")) for s in VERDICT_STEMS]
    for where, text in texts.items():
        lowered = text.lower()
        for word, pattern in patterns:
            assert not pattern.search(lowered), (where, word)


def test_the_note_says_the_feed_is_not_an_edition_of_the_day():
    """Le seul contresens que la mesure rend possible : lire ce fil comme
    « l'actualité d'aujourd'hui » alors que 3 articles sur 100 le sont."""
    note = market_news.MARKET_NEWS_NOTE.lower()
    assert "n'est pas une édition du jour" in note
    assert MEASUREMENT_DOC in market_news.MARKET_NEWS_NOTE


def _route_news_description() -> str:
    from app.routes import markets

    return markets.market_news_route.__doc__ or ""


# ---------------------------------------------------------------------------
# 8. Tout chiffre servi a sa mesure commitée
#
# Reprise de la FORME de `test_dcf.py::
# test_every_working_capital_figure_SERVED_has_its_MEASUREMENT` : les nombres
# sont EXTRAITS des textes servis par une regex, et aucune liste de nombres
# n'est maintenue ici. Ajouter un chiffre quelque part sans le mesurer casse
# ce test.
# ---------------------------------------------------------------------------

# Une grandeur mesurée est un nombre COLLÉ à son unité. La regex ne prend que
# ceux-là, et pas les chiffres de prose (un « 3 » isolé, un numéro de version),
# parce qu'une unité est ce qui rend un nombre vérifiable.
MEASURED_FIGURE = re.compile(
    r"\d+(?:[  ]\d{3})*(?:,\d+)?\s?(?:%|heures?|minutes?|secondes?|articles?|appels?|jours?)"
)


def _flat(text: str) -> str:
    """Replie les blancs avant toute comparaison.

    Une docstring est coupée à 79 colonnes : « 100 articles » y devient
    « 100\\narticles » une fois sur trois, selon la longueur de la phrase.
    Comparer sans replier faisait échouer ce test sur une césure — c'est-à-dire
    sur une mise en page, pas sur un chiffre non mesuré. On replie les DEUX
    côtés : un chiffre coupé reste un chiffre servi, et doit être vérifié.
    """
    return re.sub(r"\s+", " ", text)


def test_every_market_news_figure_SERVED_has_its_MEASUREMENT():
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    measurement = _flat((REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8"))

    served = {
        "market_news.MARKET_NEWS_NOTE": market_news.MARKET_NEWS_NOTE,
        "docstring du module market_news": market_news.__doc__,
        "docstring de la route": _route_news_description(),
    }

    for where, text in served.items():
        figures = set(MEASURED_FIGURE.findall(_flat(text)))
        assert figures, f"{where} ne sert plus aucune grandeur — vérifier ce test"
        for figure in sorted(figures):
            assert figure in measurement, (
                f"« {figure} » est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )
        assert MEASUREMENT_DOC in text, (
            f"{where} sert des grandeurs sans nommer le document qui les mesure"
        )


def test_the_measurement_document_is_DATED_and_names_its_probe():
    doc = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    assert "2026-10-04" in doc
    assert PROBE in doc
