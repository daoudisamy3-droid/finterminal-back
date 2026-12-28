"""Tests OFFLINE du CIK déclarant : ce qui autorise une substitution, et — plus
important — ce qui l'interdit.

Un mauvais CIK ne produit pas une erreur : il produit **les comptes d'une autre
société**, plausibles, sous le nom du ticker demandé. La moitié de ce fichier
verrouille donc des REFUS, et chaque refus est un ticker dont l'index de la SEC
nomme pourtant un « candidat ».

Fixtures RÉELLES figées par
`python -m scripts.extract_cik_resolution_fixtures --archive companyfacts.zip` :
companyfacts du bulk SEC et agrégats `entity_filter` du full-text, tels quels.
Ré-extraire fait bouger les nombres attendus, et c'est voulu.

Règle et mesures : `app/services/cik_resolution.py`, `docs/cik-entite-vide.md`,
`docs/phase0/cik-entite-vide.md`.
"""

from __future__ import annotations

import asyncio
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.exceptions import EntityWithoutXBRLFactsError
from app.services import cik_resolution
from app.services.edgar import EDGARService
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "cik_resolution"


@lru_cache(maxsize=None)
def _case(symbol: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))


def case(symbol: str) -> dict[str, Any]:
    return _case(symbol)


def _run(coro):
    return asyncio.run(coro)


def _handler(symbol: str, calls: dict[str, int] | None = None):
    """Rejoue la SEC pour un ticker : table, index d'entités, companyfacts."""
    data = case(symbol)
    mapped_cik = data["mapped_cik"]
    counters = calls if calls is not None else {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "company_tickers" in url:
            counters["tickers"] = counters.get("tickers", 0) + 1
            return httpx.Response(
                200,
                json={"0": {"cik_str": int(mapped_cik), "ticker": symbol}},
            )
        if "search-index" in url:
            counters["search"] = counters.get("search", 0) + 1
            return httpx.Response(
                200,
                json={
                    "aggregations": {
                        "entity_filter": {"buckets": data["entity_search_buckets"]}
                    }
                },
            )
        if "companyfacts" in url:
            counters["facts"] = counters.get("facts", 0) + 1
            for cik, facts in data["candidate_facts"].items():
                if cik in url:
                    return httpx.Response(200, json=facts)
            if mapped_cik in url:
                return httpx.Response(200, json=data["mapped_facts"])
            return httpx.Response(404)
        raise AssertionError(f"appel sortant non prévu : {url}")

    return handler


def _service(symbol: str, calls: dict[str, int] | None = None) -> EDGARService:
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, _handler(symbol, calls))
    return svc


def _cross(symbol: str) -> dict[str, Any]:
    data = case(symbol)
    mapped = cik_resolution.latest_fact_index(data["mapped_facts"])
    candidate = next(iter(data["candidate_facts"].values()))
    return cik_resolution.crosscheck(
        mapped, cik_resolution.latest_fact_index(candidate)
    )


# ---------------------------------------------------------------------------
# 1. L'attachement de ticker : un champ de la SEC, jamais une ressemblance
# ---------------------------------------------------------------------------


def test_the_sec_writes_the_ticker_next_to_the_cik_and_we_read_that_field():
    """`display_names` de l'index full-text porte le ticker ENTRE PARENTHÈSES,
    à côté du CIK. C'est ce champ qui est lu — pas une comparaison de noms."""
    cik, name, tickers = cik_resolution.parse_display_name(
        "EXXON MOBIL CORP  (XOM)  (CIK 0000034088)"
    )
    assert cik == "0000034088"
    assert name == "EXXON MOBIL CORP"
    assert tickers == ("XOM",)


def test_a_filer_without_a_listed_security_carries_no_ticker_at_all():
    """Administrateurs et fonds apparaissent sans bloc de tickers : la regex
    doit les lire sans les confondre avec un porteur du ticker."""
    cik, name, tickers = cik_resolution.parse_display_name(
        "Rosenthal David S  (CIK 0001445705)"
    )
    assert (cik, name, tickers) == ("0001445705", "Rosenthal David S", ())


def test_the_same_cik_under_two_former_names_is_ONE_candidate():
    """`NVRI` : la SEC nomme le CIK 45876 sous « HARSCO CORP » ET sous
    « ENVIRI Corp ». Compter deux fois ferait passer un candidat unique pour
    une ambiguïté, donc un refus par le mauvais motif."""
    data = case("NVRI")
    names = [b["key"] for b in data["entity_search_buckets"] if "0000045876" in b["key"]]
    assert len(names) >= 2
    candidates = cik_resolution.candidates_from_entity_filter(
        data["entity_search_buckets"], "NVRI", data["mapped_cik"]
    )
    assert [c["cik"] for c in candidates] == ["0000045876"]


def test_the_mapped_cik_is_never_its_own_candidate():
    data = case("XOM")
    candidates = cik_resolution.candidates_from_entity_filter(
        data["entity_search_buckets"], "XOM", data["mapped_cik"]
    )
    assert data["mapped_cik"] not in [c["cik"] for c in candidates]


def test_a_ticker_that_merely_appears_in_a_name_is_not_an_attachment():
    """Le filtre porte sur le TICKER EXACT de la liste, pas sur le texte du
    libellé : « XOMA » ne rend pas `XOM` candidat."""
    buckets = [{"key": "XOMA CORP  (XOMA)  (CIK 0000791908)", "doc_count": 40}]
    assert cik_resolution.candidates_from_entity_filter(buckets, "XOM", "0002115436") == []


# ---------------------------------------------------------------------------
# 2. La preuve : les deux entités publient-elles les MÊMES comptes ?
# ---------------------------------------------------------------------------


def test_xom_agrees_on_every_single_common_fact():
    """La mesure qui autorise la substitution. Les 10-Q du CIK 2115436 et les
    faits du CIK 34088 se recoupent sur 138 points et n'en contredisent
    AUCUN — dont l'actif au 31/12/2025, identique au dollar près."""
    evidence = _cross("XOM")
    assert evidence["facts_compared"] == 138
    assert evidence["facts_agreeing"] == 138
    assert evidence["facts_contradicted"] == 0
    assert evidence["monetary_facts_agreeing"] == 111
    assert evidence["passes"] is True


def test_the_agreement_is_on_real_amounts_not_on_zeros():
    """Un accord sur deux zéros ne prouve rien : le plancher ne compte que les
    montants au-dessus d'un million, dans une unité de DEVISE."""
    data = case("XOM")
    mapped = cik_resolution.latest_fact_index(data["mapped_facts"])
    candidate = cik_resolution.latest_fact_index(
        next(iter(data["candidate_facts"].values()))
    )
    assets = [
        (key, mapped[key])
        for key in set(mapped) & set(candidate)
        if key[1] == "Assets" and key[4] == "2025-12-31"
    ]
    assert assets and assets[0][1] == 448_980_000_000.0
    assert mapped[assets[0][0]] == candidate[assets[0][0]]


def test_clbk_proves_the_rule_is_not_cut_for_xom():
    """Une caisse d'épargne, 344 points communs, aucun contredit. Deux
    émetteurs sans rapport l'un avec l'autre passent la même règle."""
    evidence = _cross("CLBK")
    assert evidence["facts_compared"] == 344
    assert evidence["facts_contradicted"] == 0
    assert evidence["passes"] is True


def test_nvri_is_refused_although_it_agrees_on_three_hundred_facts():
    """LE CAS LIMITE, et la tolérance est ZÉRO. Les deux entités s'accordent
    sur 341 points et se contredisent sur 116 — l'actif au 31/12/2025 vaut
    2 742 789 k$ d'un côté et 2 708 671 k$ de l'autre. Un seuil « 75 % » aurait
    servi une série dont on sait qu'elle est contredite."""
    evidence = _cross("NVRI")
    assert evidence["facts_agreeing"] == 341
    assert evidence["facts_contradicted"] == 116
    assert evidence["monetary_facts_agreeing"] >= cik_resolution.MIN_AGREEING_MONETARY_FACTS
    assert evidence["passes"] is False


def test_shot_is_two_different_companies_and_every_common_fact_says_so():
    """35 points communs, 0 accord : 218 M$ d'actif contre 31 M$ à la même
    date. C'est la forme la plus visible du défaut qu'on refuse de produire."""
    evidence = _cross("SHOT")
    assert evidence["facts_compared"] == 35
    assert evidence["facts_agreeing"] == 0
    assert evidence["passes"] is False


def test_goro_is_the_reassigned_ticker_and_has_no_common_fact_at_all():
    """`GORO` a changé d'émetteur : l'index attache le ticker aux DEUX CIK,
    et c'est exactement pourquoi l'attachement ne peut pas être la preuve.
    Aucun point commun ⇒ aucune preuve ⇒ refus."""
    data = case("GORO")
    candidates = cik_resolution.candidates_from_entity_filter(
        data["entity_search_buckets"], "GORO", data["mapped_cik"]
    )
    assert [c["cik"] for c in candidates] == ["0001160791"]
    evidence = _cross("GORO")
    assert evidence["facts_compared"] == 0
    assert evidence["passes"] is False


def test_two_ciks_can_share_the_EXACT_same_entity_name_and_still_disagree():
    """L'ARGUMENT QUI TRANCHE CONTRE LE RAPPROCHEMENT PAR NOM.

    Les companyfacts des deux CIK de `NVRI` portent le même `entityName`
    (« ENVIRI CORPORATION »), au caractère près — une règle de nom, même
    stricte, aurait substitué. Leurs comptes se contredisent sur 116 points.
    Et chez `XOM`, les deux CIK portent aussi le même nom : le champ ne
    distingue rien, dans un sens comme dans l'autre.
    """
    nvri = case("NVRI")
    candidate = next(iter(nvri["candidate_facts"].values()))
    assert nvri["mapped_facts"]["entityName"] == candidate["entityName"]
    assert _cross("NVRI")["facts_contradicted"] == 116

    xom = case("XOM")
    assert xom["mapped_facts"]["entityName"] == next(
        iter(xom["candidate_facts"].values())
    )["entityName"]


def test_cni_has_no_candidate_at_all():
    """Déposant MJDS : son XBRL vit bien sous ce CIK, mais tout en 6-K, forme
    hors `ANNUAL_REPORT_FORMS`. L'index ne nomme aucun autre CIK — il n'y a
    rien à substituer, et le refus reste celui de la PR #115."""
    data = case("CNI")
    assert cik_resolution.candidates_from_entity_filter(
        data["entity_search_buckets"], "CNI", data["mapped_cik"]
    ) == []


def test_a_restatement_is_not_a_contradiction_between_entities():
    """La déduplication par `filed` le plus récent est la même que celle de
    `xbrl_facts` : comparer deux dépôts d'âges différents fabriquerait une
    contradiction là où il n'y a qu'un retraitement."""
    facts = {
        "facts": {
            "us-gaap": {
                "Assets": {
                    "units": {
                        "USD": [
                            {"val": 100, "end": "2024-12-31", "filed": "2025-02-01"},
                            {"val": 120, "end": "2024-12-31", "filed": "2026-02-01"},
                        ]
                    }
                }
            }
        }
    }
    index = cik_resolution.latest_fact_index(facts)
    assert list(index.values()) == [120.0]


# ---------------------------------------------------------------------------
# 3. Le service — ce qui est servi, et ce qui reste refusé
# ---------------------------------------------------------------------------


def test_xom_is_served_from_the_cik_that_actually_publishes_the_accounts():
    out = _run(_service("XOM").get_fundamentals_long("XOM"))
    assert out["cik"] == "0000034088"
    assert out["currency"] == "USD"
    assert out["coverage"]["concepts_with_data"] >= 30
    assert out["coverage"]["years_min"] <= 2007
    assert out["coverage"]["years_max"] >= 2025


def test_the_payload_says_where_the_cik_comes_from_and_what_proved_it():
    """Un chiffre qui ne dit pas de quelle entité il provient est
    inutilisable. La provenance est SERVIE, pas seulement décidée."""
    source = _run(_service("XOM").get_fundamentals_long("XOM"))["cik_source"]
    assert source["substituted"] is True
    assert source["cik"] == "0000034088"
    assert source["mapped_cik"] == "0002115436"
    # Les DEUX CIK portent le meme `entityName` dans les companyfacts : la
    # provenance vaut par les CIK, pas par les noms (cf. le test NVRI).
    assert source["mapped_entity_name"] == "Exxon Mobil Corporation"
    assert source["mapped_forms_present"] == ["10-Q"]
    assert source["origin"] == cik_resolution.ORIGIN_SUBSTITUTED
    assert source["evidence"]["ticker_attached_by"] == cik_resolution.TICKER_ATTACHED_BY
    assert source["evidence"]["facts_contradicted"] == 0
    assert source["evidence"]["facts_agreeing"] == 138
    assert source["evidence"]["candidates_named"] == 1
    assert "nom" in source["rule"]


def test_an_ordinary_ticker_says_its_cik_comes_from_the_table():
    """« Pas de substitution » est une information, pas une absence : le
    payload le dit sur TOUS les émetteurs, pas seulement sur les trois."""
    facts = {
        "entityName": "Thin Co",
        "cik": 999,
        "facts": {
            "us-gaap": {
                "Assets": {
                    "units": {
                        "USD": [
                            {
                                "val": 50,
                                "end": "2024-09-28",
                                "filed": "2024-11-01",
                                "form": "10-K",
                            }
                        ]
                    }
                }
            }
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(request.url):
            return httpx.Response(200, json={"0": {"cik_str": 999, "ticker": "THIN"}})
        if "search-index" in str(request.url):
            raise AssertionError(
                "un émetteur qui sert ses séries ne doit déclencher AUCUN "
                "appel de résolution : le coût est réservé au chemin d'échec"
            )
        return httpx.Response(200, json=facts)

    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    out = _run(svc.get_fundamentals_long("THIN"))
    assert out["cik_source"] == {
        "cik": "0000000999",
        "entity_name": "Thin Co",
        "origin": cik_resolution.ORIGIN_TABLE,
        "substituted": False,
    }


@pytest.mark.parametrize("symbol", ["NVRI", "SHOT", "CNI"])
def test_a_ticker_without_a_defensible_candidate_STAYS_in_404(symbol):
    """LE VERROU DU CHANTIER. `NVRI` et `SHOT` ont un candidat nommé par la SEC
    elle-même, et `NVRI` porte en plus le même `entityName` que lui. Aucun
    n'est servi : un 404 honnête vaut mieux qu'un bilan qui vient d'ailleurs."""
    with pytest.raises(EntityWithoutXBRLFactsError) as exc:
        _run(_service(symbol).get_fundamentals_long(symbol))
    assert exc.value.cik == case(symbol)["mapped_cik"]
    assert case(symbol)["mapped_cik"].lstrip("0") in exc.value.detail


def test_a_cik_without_any_extractable_taxonomy_is_refused_BEFORE_the_search():
    """La règle est structurellement inapplicable au cas B, et c'est délibéré :
    la preuve vit dans les faits du CIK résolu, donc une entité sans faits
    exploitables ne peut pas être substituée. `GORO` est dans ce cas — il sort
    en `out_of_coverage` à la deuxième gate, sans qu'aucun index soit
    interrogé, alors que la SEC lui nomme bien un autre CIK.
    """
    from app.exceptions import OutOfCoverageError

    assert case("GORO")["mapped_facts"]["facts"] == {}
    with pytest.raises(OutOfCoverageError) as exc:
        _run(_service("GORO").get_fundamentals_long("GORO"))
    assert not isinstance(exc.value, EntityWithoutXBRLFactsError)


@pytest.mark.parametrize("symbol", ["NVRI", "SHOT"])
def test_the_refused_candidate_never_reaches_a_payload(symbol):
    """Le pire défaut possible serait de servir ces comptes-là : on vérifie
    que le CIK refusé n'apparaît NULLE PART, pas seulement que l'appel lève."""
    candidate = next(iter(case(symbol)["candidate_facts"]))
    try:
        served = _run(_service(symbol).get_fundamentals_long(symbol))
    except EntityWithoutXBRLFactsError as exc:
        assert candidate.lstrip("0") not in exc.detail
        return
    raise AssertionError(f"{symbol} servi depuis {candidate} : {served['cik']}")


def test_the_refusal_says_the_other_cik_was_searched_for():
    """Un refus qui tairait la recherche laisserait croire qu'elle n'a pas eu
    lieu — et la première réaction serait de la redemander."""
    with pytest.raises(EntityWithoutXBRLFactsError) as exc:
        _run(_service("SHOT").get_fundamentals_long("SHOT"))
    assert "CHERCHÉ" in exc.value.detail
    assert "ressemblance de nom" in exc.value.detail


def test_an_unreachable_entity_index_leaves_the_named_refusal_in_place():
    """Une panne de l'index ne doit pas transformer un refus nommé en 503 :
    le défaut de départ est un CIK vide, pas une source indisponible."""
    data = case("XOM")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "company_tickers" in url:
            return httpx.Response(200, json={"0": {"cik_str": 2115436, "ticker": "XOM"}})
        if "search-index" in url:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json=data["mapped_facts"])

    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    with pytest.raises(EntityWithoutXBRLFactsError):
        _run(svc.get_fundamentals_long("XOM"))


def test_two_defensible_candidates_are_an_ambiguity_not_a_choice():
    """On ne départage pas deux jeux de comptes qui se valent."""
    data = case("XOM")
    candidate = next(iter(data["candidate_facts"].values()))
    buckets = list(data["entity_search_buckets"]) + [
        {"key": "EXXON MOBIL CLONE  (XOM)  (CIK 0009999999)", "doc_count": 10}
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "company_tickers" in url:
            return httpx.Response(200, json={"0": {"cik_str": 2115436, "ticker": "XOM"}})
        if "search-index" in url:
            return httpx.Response(
                200, json={"aggregations": {"entity_filter": {"buckets": buckets}}}
            )
        if "0002115436" in url:
            return httpx.Response(200, json=data["mapped_facts"])
        return httpx.Response(200, json=candidate)

    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    with pytest.raises(EntityWithoutXBRLFactsError):
        _run(svc.get_fundamentals_long("XOM"))


# ---------------------------------------------------------------------------
# 4. Cache — le NÉGATIF est caché, sinon 531 tickers repaient l'index
# ---------------------------------------------------------------------------


class _DictCache(FakeCache):
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


def test_the_decision_key_carries_the_cik_it_was_taken_against():
    """`XOM` a changé d'entité en 2025 : c'est le CIK de la table qui bouge dans
    ce défaut. Une clé par symbole seul servirait pendant 7 jours une
    substitution justifiée contre un CIK qui n'est plus celui du ticker."""
    cache = _DictCache()
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=cache,
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, _handler("XOM"))
    _run(svc.get_fundamentals_long("XOM"))
    keys = [k for k in cache.store if "CIK_RESOLUTION" in k]
    assert keys == ["edgar:CIK_RESOLUTION:XOM:0002115436:V1"]


def test_the_refusal_caches_its_decision_so_the_index_is_asked_once():
    calls: dict[str, int] = {}
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=_DictCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, _handler("SHOT", calls))
    for _ in range(3):
        with pytest.raises(EntityWithoutXBRLFactsError):
            _run(svc.get_fundamentals_long("SHOT"))
    assert calls["search"] == 1


def test_the_substituted_payload_is_cached_under_the_bumped_version():
    cache = _DictCache()
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=cache,
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, _handler("XOM"))
    _run(svc.get_fundamentals_long("XOM"))
    version = EDGARService._FUNDAMENTALS_LONG_CACHE_VERSION.upper()
    key = f"edgar:FUNDAMENTALS_LONG:XOM:{version}"
    assert key in cache.store
    assert cache.store[key]["cik"] == "0000034088"


def test_every_family_that_reads_the_payload_carries_the_provenance():
    """`/quality`, `/cost-of-capital`, `/dcf`, `/shareholder-returns` et
    `/valuation-bands` servent des chiffres bâtis sur ce payload. Chacun porte
    déjà `cik` et `entity_name` ; sans `cik_source`, aucun ne dirait que le CIK
    n'est PAS celui de la table."""
    from app.services import dcf, quality_scores, relative_value

    fundamentals = _run(_service("XOM").get_fundamentals_long("XOM"))
    expected = fundamentals["cik_source"]

    quality = quality_scores.compute_quality(fundamentals)
    assert quality["cik"] == "0000034088"
    assert quality["cik_source"] == expected

    cost = dcf.build_cost_of_capital("XOM", fundamentals, None, None, None)
    assert cost["cik_source"] == expected
    assert dcf.build_dcf(cost, fundamentals)["cik_source"] == expected

    # `/shareholder-returns` et `/valuation-bands` recopient depuis le bloc
    # commun : c'est cette recopie qu'on vérifie, pas le calcul.
    core = {
        "entity_name": fundamentals["entity_name"],
        "cik": fundamentals["cik"],
        "cik_source": expected,
        "taxonomy": fundamentals["taxonomy"],
        "computed_at": "2026-09-19",
        "shareholder_returns": {"years": [], "coverage": {}},
        "valuation_bands": {"history": [], "coverage": {}},
    }
    for builder in (
        relative_value.get_shareholder_returns,
        relative_value.get_valuation_bands,
    ):
        served = _run(_with_core(builder, core))
        assert served["cik_source"] == expected


async def _with_core(builder, core):
    """Appelle un constructeur de `relative_value` en lui posant son bloc
    commun déjà calculé — le cache du service est le seul point d'entrée."""
    from app.services import relative_value

    class _Edgar:
        def __init__(self) -> None:
            self.cache = _DictCache()

    edgar = _Edgar()
    key = relative_value.Cache.build_key(
        "relative_valuation", "XOM", relative_value.RELATIVE_VALUATION_CACHE_VERSION
    )
    await edgar.cache.set(key, core, 1)
    return await builder("XOM", edgar, None)


def test_the_cache_version_was_bumped_for_this_change():
    """Le payload change de FORME (`cik_source`) et de CONTENU (`XOM` passait
    d'un 404 à vingt exercices). Sans bump, sept jours d'ancien refus.

    Passée à v9 par la dette D12 (BPA en cents retiré, `bpa-echelle.md`) : un
    bump plus récent contient celui-ci, la garde tient toujours. Puis v10 par
    la dette D72 (actions redéposées en milliers, `actions-echelle.md`), puis
    v11 par la dette D73 (bilan trimestriel pris pour la clôture,
    `fin-exercice.md`), v12 par R65 (bloc `debt_maturities`), v13 par R66
    (échéancier éteint), v14 par D160 (actions émises retirées), v15 par
    D166 (`stopped_shares_check`) v16 par D224 (`long_term_debt_check`), v18 par D224-2
    (`current_portion_removed`) et v17 par D226 (exercices de 52 ou
    53 semaines, `exercice-53-semaines.md`), v19 par D228
    (`trailing_twelve_months`), v20 par D234, v21 par D237 (chiffre d'affaires
    des cartes, `revenus-interets.md`), v22 par D33 (`liabilities_reconstructed`,
    `passif-reconstruit.md`)."""
    assert EDGARService._FUNDAMENTALS_LONG_CACHE_VERSION == "v22"
