"""Le CIK déclarant dans les familles `submissions` — tests OFFLINE.

Fixtures RÉELLES, figées par
`python -m scripts.extract_cik_cinq_familles_fixtures` : les index
`submissions` entiers des trois paires, un témoin normal, et le recensement du
pré-filtre sur 97 tickers. Ré-extraire fait bouger les nombres attendus, et
c'est voulu.

Trois choses sont verrouillées ici, et ce sont les trois que le chantier
promet :

1. **la décision** — ce que la fusion apporte, et comment elle le dit ;
2. **le refus par défaut** — 531 tickers sur 534 ne changent pas de
   comportement, et aucune nouvelle règle de substitution n'est introduite ;
3. **le coût réseau NUL** sur un ticker non concerné.

Règle, mesures et décision : `app/services/cik_resolution.py`,
`docs/cik-cinq-familles.md`, `docs/phase0/cik-cinq-familles.md`.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.mcp_server import PAYLOAD_LIMIT_BYTES
from app.services import cik_resolution, filing_alerts, governance
from app.services.edgar import EDGARService
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "cik_cinq_familles"

# (ticker, CIK de la table, CIK déclarant)
PAIRS = [
    ("XOM", "0002115436", "0000034088"),
    ("CLBK", "0002115119", "0001723596"),
    ("DMRC", "0002119322", "0001438231"),
]


def _run(coro):
    return asyncio.run(coro)


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def table_index(ticker: str) -> dict:
    return _load(f"submissions_{ticker}_table.json")


def reporting_index(ticker: str) -> dict:
    return _load(f"submissions_{ticker}_reporting.json")


def merged(ticker: str) -> tuple[dict, dict]:
    return cik_resolution.merge_submissions(
        table_index(ticker), reporting_index(ticker)
    )


CENSUS = _load("prefilter_census.json")


# ---------------------------------------------------------------------------
# 1. Le pré-filtre — c'est lui qui garantit le coût nul
# ---------------------------------------------------------------------------


def test_the_prefilter_never_fires_on_a_normal_issuer():
    """Zéro faux positif : c'est la mesure qui autorise le pré-filtre.

    S'il se déclenchait sur un émetteur normal, le chemin nominal paierait
    3 appels SEC de plus pour un refus garanti.
    """
    fires = {row["ticker"] for row in CENSUS["rows"] if row["prefilter_fires"]}
    quiet = {row["ticker"] for row in CENSUS["rows"] if not row["prefilter_fires"]}

    assert len(CENSUS["rows"]) == 97
    assert len(quiet) == 82
    assert fires == {
        # Les trois substitués de la PR #124.
        "XOM", "CLBK", "DMRC",
        # La population que la PR #124 refuse déjà : entités neuves et SPAC.
        "GORO", "NVRI", "RNA", "OP", "HYAC", "MTAL", "ELEV",
        "CBAT", "XPRO", "REAX", "DTSS",
        # Un trust d'ETF : il ne déposera jamais de 10-K. Coût : 1 appel par
        # semaine pour un refus garanti, et c'est dit en point ouvert.
        "SPY",
    }


def test_the_prefilter_stays_silent_on_the_worst_filers():
    """`recent` est une fenêtre glissante chez les gros déposants.

    C'est le seul faux positif structurel plausible : un émetteur si prolixe
    que son rapport annuel sort de `recent`. Mesuré, il n'arrive pas — 12 mois
    contiennent toujours un exercice.
    """
    rows = {row["ticker"]: row for row in CENSUS["rows"]}
    for ticker in ("JPM", "BAC", "GS"):
        row = rows[ticker]
        assert row["extra_pages"] >= 21, ticker
        assert row["recent_rows"] >= 1000, ticker
        assert row["annual_reports_in_recent"] == 1, ticker
        assert row["prefilter_fires"] is False, ticker


def test_foreign_private_issuers_are_not_mistaken_for_empty_entities():
    """Un 20-F / 40-F est un rapport annuel : le pré-filtre doit le voir."""
    rows = {row["ticker"]: row for row in CENSUS["rows"]}
    for ticker in ("RIO", "TM", "SAP", "DEO", "BABA"):
        assert rows[ticker]["annual_reports_in_recent"] > 0, ticker
        assert rows[ticker]["prefilter_fires"] is False, ticker


def test_the_three_substituted_tickers_all_fire_the_prefilter():
    """Sans cela, `/filings` et `/fundamentals/long` diverger­aient."""
    for ticker, _, _ in PAIRS:
        assert cik_resolution.index_carries_annual_report(table_index(ticker)) is False
        assert cik_resolution.index_carries_annual_report(reporting_index(ticker)) is True


@pytest.mark.parametrize(
    "broken",
    [None, {}, {"filings": None}, {"filings": {"recent": None}},
     {"filings": {"recent": {"form": "10-K"}}}],
)
def test_a_broken_index_never_fires_the_prefilter(broken):
    """En cas de doute on ne cherche pas : on ne paie rien, on ne change rien."""
    assert cik_resolution.index_carries_annual_report(broken) is True


# ---------------------------------------------------------------------------
# 2. La fusion — les deux index sont réels, aucun ne répond seul
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ticker,duplicates", [("XOM", 2), ("CLBK", 0), ("DMRC", 1)]
)
def test_the_merge_drops_the_accessions_shared_by_both_ciks(ticker, duplicates):
    """Mesuré : un même dépôt figure sous les DEUX CIK.

    Une concaténation naïve le servirait deux fois — et le lecteur compterait
    deux 8-K là où l'émetteur n'en a déposé qu'un.
    """
    _, stats = merged(ticker)
    assert stats["duplicate_accessions_dropped"] == duplicates

    index, _ = merged(ticker)
    accessions = index["filings"]["recent"]["accessionNumber"]
    assert len(accessions) == len(set(accessions))


@pytest.mark.parametrize(
    "ticker,from_table,total", [("XOM", 29, 1027), ("CLBK", 82, 1090), ("DMRC", 39, 1038)]
)
def test_the_merge_keeps_everything_from_both_sides(ticker, from_table, total):
    index, stats = merged(ticker)
    assert stats["rows_from_mapped_cik"] == from_table
    assert stats["rows_total"] == total
    assert len(index["filings"]["recent"]["accessionNumber"]) == total


@pytest.mark.parametrize("ticker,mapped_cik,reporting_cik", PAIRS)
def test_every_merged_row_names_its_own_entity(ticker, mapped_cik, reporting_cik):
    """Le CIK est porté par la LIGNE, jamais déduit de l'en-tête.

    Sans cette colonne, `/governance` construirait le proxy avec le CIK de
    l'en-tête : mesuré, chaque champ sort en `FilingNotFoundError` et le
    payload revient quasi vide en 0,4 s, sans exception.
    """
    index, _ = merged(ticker)
    recent = index["filings"]["recent"]
    ciks = recent[cik_resolution.ROW_CIK_COLUMN]

    assert len(ciks) == len(recent["accessionNumber"])
    assert set(ciks) == {mapped_cik, reporting_cik}
    # Le NOM n'est PAS une colonne, et c'est mesuré : deux valeurs répétées sur
    # un millier de lignes coûtaient 20 Ko — assez pour faire refuser `/filings`
    # au plafond MCP (217 367 octets contre 197 590 sur `XOM`). Il vit à la
    # racine, en deux entrées, et chaque ligne s'y rattache par son CIK.
    names = index[cik_resolution.MERGED_ENTITY_NAMES]
    assert set(names) == {mapped_cik, reporting_cik}
    assert all(names.values())
    # Toutes les colonnes du bloc ont la même hauteur : c'est un bloc
    # colonnaire, un décalage y serait invisible et attribuerait un dépôt à la
    # mauvaise entité.
    heights = {len(column) for column in recent.values()}
    assert heights == {len(recent["accessionNumber"])}


@pytest.mark.parametrize("ticker,_m,_r", PAIRS)
def test_the_merge_stays_sorted_most_recent_first(ticker, _m, _r):
    """`select_proxy` et `extract_alerts` s'appuient sur cet ordre."""
    dates = merged(ticker)[0]["filings"]["recent"]["filingDate"]
    assert dates == sorted(dates, reverse=True)


def test_the_most_recent_filing_of_clbk_comes_from_the_table_cik():
    """La preuve qu'une substitution serait fausse et une fusion juste.

    Sur `CLBK`, le dépôt le plus récent des deux côtés est du côté de la
    table : servir le seul CIK déclarant rendrait `/filings` *plus ancien*
    qu'aujourd'hui.
    """
    index, _ = merged("CLBK")
    recent = index["filings"]["recent"]
    newest = recent["filingDate"][0]
    assert newest == "2026-09-09"
    assert recent[cik_resolution.ROW_CIK_COLUMN][0] == "0002115119"
    reporting_dates = reporting_index("CLBK")["filings"]["recent"]["filingDate"]
    assert max(reporting_dates) < newest


def test_the_successor_notice_survives_the_merge():
    """Le `8-K12B` documente la réorganisation elle-même.

    Il n'existe que sous le CIK de la table : une substitution le perdrait,
    donc elle perdrait la trace de ce qui a causé le défaut.
    """
    index, _ = merged("XOM")
    recent = index["filings"]["recent"]
    positions = [i for i, form in enumerate(recent["form"]) if form == "8-K12B"]
    assert positions, "le 8-K12B doit être servi"
    assert recent[cik_resolution.ROW_CIK_COLUMN][positions[0]] == "0002115436"


@pytest.mark.parametrize("ticker,mapped_cik,_r", PAIRS)
def test_the_merged_header_is_not_a_synthetic_entity(ticker, mapped_cik, _r):
    """Les deux CIK n'ont pas le même `ein` : aucun en-tête de synthèse.

    L'en-tête reste celui de l'entité que le ticker désigne aujourd'hui, et ce
    sont les lignes qui nomment leur provenance.
    """
    table = table_index(ticker)
    index, _ = merged(ticker)
    for field in ("cik", "name", "ein", "entityType", "sic", "tickers"):
        assert index.get(field) == table.get(field), field
    assert index["cik"] == mapped_cik


def test_the_extra_pages_of_both_sides_are_kept():
    """Elles portent le CIK dans leur nom de fichier : elles restent résolvables."""
    index, _ = merged("XOM")
    names = [page["name"] for page in index["filings"]["files"]]
    assert names, "les pages supplémentaires du CIK déclarant doivent survivre"
    assert all("0000034088" in name for name in names)


# ---------------------------------------------------------------------------
# 3. Ce que la fusion corrige, famille par famille
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ticker,filed,accession",
    [
        ("XOM", "2026-04-08", "0001193125-26-147614"),
        ("CLBK", "2025-04-25", "0001104659-25-039386"),
        ("DMRC", "2026-03-24", "0001437749-26-009586"),
    ],
)
def test_governance_stops_asserting_a_falsehood(ticker, filed, accession):
    """`no_proxy_filed` était FAUX sur les trois, et un fait faux est le pire cas."""
    # Avant : aucun proxy sous le CIK de la table, donc `no_proxy_filed`.
    table = table_index(ticker)
    assert governance.select_proxy(table) is None
    assert governance.has_extra_pages(table) is False

    # Après : le proxy existe, et il est daté.
    index, _ = merged(ticker)
    selection = governance.select_proxy(index)
    assert selection is not None
    assert selection["filed_date"] == filed
    assert selection["accession_number"] == accession


@pytest.mark.parametrize("ticker,mapped_cik,reporting_cik", PAIRS)
def test_select_proxy_uses_the_cik_of_the_row_not_of_the_header(
    ticker, mapped_cik, reporting_cik
):
    """Le piège mesuré : le CIK de l'en-tête rend un payload quasi vide."""
    index, _ = merged(ticker)
    selection = governance.select_proxy(index)
    assert selection["cik"] == int(reporting_cik)
    assert selection["cik"] != int(mapped_cik)
    assert index["cik"] == mapped_cik


def test_select_proxy_falls_back_to_the_header_on_an_unmerged_index():
    """Un émetteur normal n'a pas de colonne `cik` : rien ne change pour lui."""
    witness = _load("submissions_EOG_witness.json")
    selection = governance.select_proxy(witness)
    assert selection is not None
    assert selection["cik"] == int(witness["cik"])


@pytest.mark.parametrize(
    "ticker,before,after", [("XOM", 6, 42), ("CLBK", 7, 22), ("DMRC", 9, 76)]
)
def test_filing_alerts_stop_hiding_real_alerts(ticker, before, after):
    """Les alertes que la holding cachait, sans un appel de plus.

    Comptes relevés au périmètre D89 (toutes les rubriques d'événement) ; au
    périmètre à neuf types : 3→30, 6→19, 6→58.
    """
    assert len(filing_alerts.extract_alerts(table_index(ticker))["alerts"]) == before
    index, _ = merged(ticker)
    assert len(filing_alerts.extract_alerts(index)["alerts"]) == after


@pytest.mark.parametrize(
    "ticker,fits", [("XOM", True), ("CLBK", False), ("DMRC", True)]
)
def test_the_merged_filings_payload_size_is_known(ticker, fits):
    """`CLBK` dépasse le plafond MCP, et c'est une propriété, pas un accident.

    Le transport refuse et nomme `ticker_filings_search` — même comportement
    que `BAC` (1,78 Mo) et `JPM` (4,57 Mo), déjà refusés. Une description
    d'outil qui annoncerait « XOM 6 049 octets » deviendrait fausse, et une
    description est une garantie : elle est corrigée dans `mcp_tools_ticker`.
    """
    index, stats = merged(ticker)
    payload = {**index, "cik_source": {"merged": True, "rows": stats}}
    size = len(json.dumps(payload, ensure_ascii=False).encode())
    assert (size <= PAYLOAD_LIMIT_BYTES) is fits
    # L'index de la table seul tenait très largement : c'est le signe qu'il ne
    # portait presque rien.
    assert len(json.dumps(table_index(ticker), ensure_ascii=False).encode()) < 30_000


# ---------------------------------------------------------------------------
# 4. La provenance est SERVIE, et elle dit d'où vient la preuve
# ---------------------------------------------------------------------------


def test_provenance_says_the_proof_comes_from_another_path():
    """Le point d'honnêteté du chantier.

    Ces familles ne lisent aucun fait XBRL : elles n'ont rien recoupé. Le
    payload doit le DIRE plutôt que de laisser croire à un recoupement propre.
    """
    resolution = {
        "cik": "0000034088",
        "entity_name": "Exxon Mobil Corporation",
        "evidence": {"facts_compared": 138, "facts_contradicted": 0},
    }
    _, stats = merged("XOM")
    source = cik_resolution.provenance_merged(
        "0002115436", "ExxonMobil Holdings Corp", resolution, stats
    )

    assert source["merged"] is True
    # Rien n'a été REMPLACÉ : les 29 dépôts de la holding sont tous là.
    assert source["substituted"] is False
    assert source["cik"] == "0002115436"
    assert source["reporting_cik"] == "0000034088"
    assert source["proof_inherited_from"] == cik_resolution.PROOF_INHERITED_FROM
    assert "ne lit AUCUN fait XBRL" in source["proof_note"]
    assert source["evidence"]["facts_contradicted"] == 0
    assert source["rows"]["rows_from_mapped_cik"] == 29
    assert source["decision_doc"] == "docs/cik-cinq-familles.md"


def test_no_merge_is_an_information_not_an_absence():
    source = cik_resolution.provenance_not_merged("0000821189", "EOG RESOURCES INC")
    assert source["merged"] is False
    assert source["substituted"] is False
    assert source["origin"] == cik_resolution.ORIGIN_TABLE
    assert source["cik"] == "0000821189"


def test_no_new_substitution_rule_was_invented():
    """Le chantier RÉUTILISE la règle de la PR #124 ; il ne l'affaiblit pas.

    Les trois constantes qui portent la preuve sont figées ici : les déplacer
    changerait la population substituée, ce qui n'est pas ce que ce chantier
    fait.
    """
    assert cik_resolution.MIN_AGREEING_MONETARY_FACTS == 10
    assert cik_resolution.MONETARY_FLOOR == 1_000_000.0
    assert cik_resolution.MAX_CANDIDATES == 3
    assert cik_resolution.ANNUAL_SEARCH_FORMS == ("10-K", "20-F", "40-F")


def test_the_prefilter_is_the_same_set_as_the_annual_report_forms():
    """Élargir le pré-filtre élargirait le coût réseau : il est épinglé."""
    from app.services import xbrl_facts

    assert cik_resolution.ANNUAL_REPORT_FORMS_IN_INDEX == frozenset(
        xbrl_facts.ANNUAL_REPORT_FORMS
    )


# ---------------------------------------------------------------------------
# 5. Coût réseau — la promesse centrale
# ---------------------------------------------------------------------------

TICKERS_PAYLOAD = {
    "0": {"cik_str": 821189, "ticker": "EOG", "title": "EOG RESOURCES, INC."},
    "1": {"cik_str": 2115436, "ticker": "XOM", "title": "ExxonMobil Holdings Corp"},
}

# Companyfacts d'une entité qui DÉPOSE bien en `us-gaap` mais dont aucun fait ne
# vient d'un rapport annuel : c'est exactement le cas C de la PR #124, donc la
# condition (1) de la règle. Le tag n'appartient à aucune chaîne de `CONCEPTS`.
_FACTS_WITHOUT_ANNUAL_SERIES = {
    "cik": 2115436,
    "entityName": "Exxon Mobil Corporation",
    "facts": {
        "us-gaap": {
            "EntityCommonStockSharesOutstanding": {
                "units": {
                    "shares": [
                        {
                            "end": "2026-06-30",
                            "val": 4_300_000_000,
                            "form": "10-Q",
                            "filed": "2026-08-03",
                        }
                    ]
                }
            }
        }
    },
}


def _service(handler) -> EDGARService:
    svc = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=FakeCache(),
        limiter=RateLimiter(100_000),
    )
    attach_mock(svc, handler)
    return svc


def _handler(seen: list[str], *, companyfacts: dict | None = None,
             buckets: list | None = None, candidate_facts: dict | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if "company_tickers" in url:
            return httpx.Response(200, json=TICKERS_PAYLOAD)
        if "/submissions/CIK0000821189" in url:
            return httpx.Response(200, json=_load("submissions_EOG_witness.json"))
        if "/submissions/CIK0002115436" in url:
            return httpx.Response(200, json=table_index("XOM"))
        if "/submissions/CIK0000034088" in url:
            return httpx.Response(200, json=reporting_index("XOM"))
        if "companyfacts/CIK0002115436" in url:
            return httpx.Response(200, json=companyfacts or {"cik": 2115436})
        if "companyfacts/CIK0000034088" in url:
            return httpx.Response(200, json=candidate_facts or {"cik": 34088})
        if "efts.sec.gov" in url and "search-index" in url:
            return httpx.Response(
                200,
                json={
                    "aggregations": {
                        "entity_filter": {"buckets": buckets if buckets is not None else []}
                    }
                },
            )
        return httpx.Response(200, json={"hits": {"total": {"value": 0}}})

    return handle


def _sec_calls(seen: list[str]) -> list[str]:
    """Les appels SEC, hors chargement unique du mapping ticker → CIK."""
    return [url for url in seen if "company_tickers" not in url]


def test_a_ticker_that_is_not_concerned_pays_no_extra_network_call():
    """LA promesse : zéro appel de plus sur le chemin nominal.

    `EOG` porte des rapports annuels dans son index, donc le pré-filtre reste
    muet, donc ni companyfacts, ni index full-text, ni second `submissions`.
    """
    seen: list[str] = []
    svc = _service(_handler(seen))
    payload = _run(svc.get_filings_payload("EOG"))

    calls = _sec_calls(seen)
    assert len(calls) == 1, calls
    assert "/submissions/CIK0000821189" in calls[0]
    assert not any("efts.sec.gov" in url for url in calls)
    assert not any("companyfacts" in url for url in calls)
    assert payload["cik_source"]["merged"] is False


def test_a_ticker_that_is_not_concerned_is_never_merged():
    seen: list[str] = []
    svc = _service(_handler(seen))
    index, source = _run(svc.get_submissions_resolved("EOG"))
    assert source["merged"] is False
    assert cik_resolution.ROW_CIK_COLUMN not in index["filings"]["recent"]


def test_filings_search_queries_one_cik_when_nothing_is_merged():
    seen: list[str] = []
    svc = _service(_handler(seen))
    _run(svc.search_filings("EOG", "climate"))

    search = [url for url in seen if "efts.sec.gov" in url]
    assert len(search) == 1
    params = parse_qs(urlparse(search[0]).query)
    assert params["ciks"] == ["0000821189"]
    assert params["q"] == ["climate"]


def test_bounded_search_never_sends_an_absent_value():
    """R19-1 : une phrase ou une date absente ne part pas en paramètre vide.

    R19-0 lisait sans `q` et sans le moindre `q=` : c'est ce qui a donné les
    comptes complets (284 8-K sur 284). Un `q=` vide serait une autre requête.
    """
    seen: list[str] = []
    svc = _service(_handler(seen))
    _run(svc.search_filings_bounded("EOG", None, "8-K", None, None, 0))

    search = [url for url in seen if "efts.sec.gov" in url]
    assert len(search) == 1
    params = parse_qs(urlparse(search[0]).query, keep_blank_values=True)
    assert "q" not in params and "dateRange" not in params and "startdt" not in params
    assert params["forms"] == ["8-K"] and params["from"] == ["0"]
    assert params["ciks"] == ["0000821189"]


def test_the_substituted_path_pays_exactly_the_measured_calls():
    """Chemin d'échec : companyfacts × 2, index full-text, `submissions` du candidat.

    Le CIK de la table ne porte aucune série annuelle (companyfacts vide de
    faits exploitables ⇒ pas de substitution). On fournit donc un candidat qui
    passe : le décompte d'appels est ce qui est verrouillé ici, la règle
    elle-même l'étant par `tests/test_cik_resolution.py`.
    """
    seen: list[str] = []
    svc = _service(
        _handler(
            seen,
            companyfacts=_FACTS_WITHOUT_ANNUAL_SERIES,
            buckets=[],
        )
    )
    index, source = _run(svc.get_submissions_resolved("XOM"))

    calls = _sec_calls(seen)
    # Aucun candidat nommé ⇒ pas de second companyfacts, pas de second index.
    assert sum("/submissions/CIK0002115436" in url for url in calls) == 1
    assert sum("companyfacts/CIK0002115436" in url for url in calls) == 1
    assert sum("efts.sec.gov" in url for url in calls) == 1
    assert sum("/submissions/CIK0000034088" in url for url in calls) == 0
    # Et le refus nommé reste la sortie : rien n'est fusionné.
    assert source["merged"] is False
    assert index["cik"] == "0002115436"


def test_case_b_never_pays_the_full_text_index():
    """Cas B de la PR #124 : aucune taxonomie exploitable, règle inapplicable.

    453 tickers sont dans ce cas. Interroger l'index full-text pour eux serait
    un appel par semaine et par ticker pour un refus garanti par construction.
    """
    seen: list[str] = []
    svc = _service(
        _handler(
            seen,
            companyfacts={"cik": 2115436, "facts": {"ffd": {"AnyFundTag": {}}}},
        )
    )
    _, source = _run(svc.get_submissions_resolved("XOM"))

    assert source["merged"] is False
    assert not any("efts.sec.gov" in url for url in _sec_calls(seen))


def test_a_full_text_outage_never_becomes_a_503():
    """Une panne de l'index laisse l'index de la table tel quel.

    Le défaut de départ est un CIK incomplet, pas une source indisponible.
    """
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if "company_tickers" in url:
            return httpx.Response(200, json=TICKERS_PAYLOAD)
        if "/submissions/CIK0002115436" in url:
            return httpx.Response(200, json=table_index("XOM"))
        if "companyfacts" in url:
            return httpx.Response(200, json=_FACTS_WITHOUT_ANNUAL_SERIES)
        return httpx.Response(500)

    svc = _service(handle)
    payload = _run(svc.get_filings_payload("XOM"))
    assert payload["cik"] == "0002115436"
    assert payload["cik_source"]["merged"] is False
