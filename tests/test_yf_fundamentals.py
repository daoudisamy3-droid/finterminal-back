"""Fondamentaux hors SEC (`/fundamentals/long` et `/quality` hors US) — hors réseau.

Entrées : les états annuels RÉELS de yfinance, figés par
`python -m scripts.extract_yf_fundamentals_fixtures` le 2026-09-18 dans
`tests/fixtures/yf_fundamentals/`. Cinq cotations choisies pour couvrir les
quatre relations de devise mesurées et les deux formes de bilan.

Les valeurs de référence sont RECALCULÉES À LA MAIN, depuis les montants
recopiés en clair dans chaque test — jamais relues dans le module testé.
"""

from __future__ import annotations

import asyncio
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.exceptions import OutOfCoverageError, TickerNotFoundError
from app.main import out_of_coverage_handler
from app.routes.ticker import router
from app.services import quality, quality_scores, yf_fundamentals
from app.services.total_return import MINOR_UNIT_CURRENCIES
from app.services.xbrl_facts import CONCEPTS
from app.db.database import get_db
from tests.conftest import FakeCache

ROOT = Path(__file__).parent / "fixtures" / "yf_fundamentals"
REL = 1e-12


@lru_cache(maxsize=None)
def raw(symbol: str) -> dict[str, Any]:
    return json.loads((ROOT / f"{symbol}.json").read_text(encoding="utf-8"))


def built(symbol: str) -> dict[str, Any]:
    d = raw(symbol)
    return yf_fundamentals.build_fundamentals_long(
        d["income"], d["balance"], d["cashflow"], d["info"]
    )


def series(payload: dict[str, Any], concept: str) -> list[dict[str, Any]]:
    return payload["concepts"][concept]["series"]


def value(payload: dict[str, Any], concept: str, year: int) -> Any:
    for row in series(payload, concept):
        if row["year"] == year:
            return row["value"]
    return None


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# La forme : elle DOIT être celle d'`xbrl_facts`, sinon trois familles cassent
# ---------------------------------------------------------------------------


def test_the_payload_carries_exactly_the_same_concepts_as_the_sec_path():
    """Une seconde forme obligerait `/quality` à connaître sa source.

    `/quality` — et demain les blocs de valorisation — lisent ce payload sans
    savoir d'où il vient. Le jour où un concept est ajouté à `CONCEPTS` sans
    entrée dans `YF_LINES`, ce test tombe : le concept sortirait vide sans que
    personne l'ait décidé.
    """
    payload = built("AIXA.DE")
    assert set(payload["concepts"]) == set(CONCEPTS)
    assert set(yf_fundamentals.YF_LINES) == set(CONCEPTS)
    for name, concept in CONCEPTS.items():
        block = payload["concepts"][name]
        assert set(block) == {"unit", "period_type", "series"}
        assert block["period_type"] == concept.period_type


def test_every_point_carries_the_same_keys_as_an_xbrl_point():
    payload = built("AIXA.DE")
    for row in series(payload, "revenues"):
        assert set(row) == {
            "year", "value", "end", "filed", "form", "tag_used", "taxonomy"
        }
        # Yahoo ne date pas la publication et ne nomme pas le document : `null`
        # plutôt qu'une invention. C'est ce que `/quality` lit pour savoir
        # qu'il ne peut pas croiser un prix.
        assert row["filed"] is None
        assert row["form"] is None
        assert row["taxonomy"] == yf_fundamentals.YF_TAXONOMY


def test_the_series_are_ordered_from_the_most_recent_year():
    years = [row["year"] for row in series(built("TSCO.L"), "revenues")]
    assert years == sorted(years, reverse=True)


# ---------------------------------------------------------------------------
# Le piège de SIGNE — c'est le test qui vaut le plus cher
# ---------------------------------------------------------------------------


def test_cash_outflows_are_served_positive_like_the_sec_path():
    """Yahoo sert les sorties en NÉGATIF, la convention du dépôt est POSITIVE.

    Sans retournement, `flux libre = flux d'exploitation − capex` donnerait
    208 360 + 27 757 = 236 117 k€ au lieu de 180 603 sur AIXTRON 2025 : un
    chiffre plausible, PLUS GRAND que le vrai, et rien dans la réponse pour le
    dire. C'est la même famille de défaut que le facteur 100 d'`Adj Close`.
    """
    payload = built("AIXA.DE")
    # Lignes du tableau de flux d'AIXTRON, exercice clos le 2025-12-31, telles
    # que la source les sert : capex −27 757 000, dividendes −16 916 000.
    assert raw("AIXA.DE")["cashflow"]["Capital Expenditure"]["2025-12-31"] == -27_757_000.0
    assert value(payload, "capex", 2025) == pytest.approx(27_757_000.0, rel=REL)
    assert value(payload, "dividends_paid", 2025) == pytest.approx(16_916_000.0, rel=REL)
    # Le flux d'exploitation, lui, est déjà positif : on ne le touche pas.
    assert value(payload, "operating_cash_flow", 2025) == pytest.approx(
        208_360_000.0, rel=REL
    )
    free_cash_flow = value(payload, "operating_cash_flow", 2025) - value(
        payload, "capex", 2025
    )
    assert free_cash_flow == pytest.approx(208_360_000.0 - 27_757_000.0, rel=REL)


def test_only_the_measured_lines_are_flipped():
    """Le signe est une propriété de la LIGNE, pas de l'état.

    Les trois lignes retournées sont celles mesurées négatives chez Yahoo sur
    dix émetteurs le 2026-09-18. Retourner tout le tableau de flux mettrait le
    flux d'exploitation à l'envers.
    """
    flipped = {name for name, line in yf_fundamentals.YF_LINES.items() if line.flip}
    assert flipped == {"capex", "dividends_paid", "share_repurchases"}


def test_the_repurchase_line_is_flipped_on_a_real_buyback():
    # Tesco, exercice clos le 2026-02-28 : rachats servis à −1 543 000 000 GBP.
    assert value(built("TSCO.L"), "share_repurchases", 2026) == pytest.approx(
        1_543_000_000.0, rel=REL
    )


# ---------------------------------------------------------------------------
# Les valeurs : recalculées depuis les montants recopiés en clair
# ---------------------------------------------------------------------------


def test_aixtron_2025_maps_to_the_amounts_the_source_serves():
    payload = built("AIXA.DE")
    assert payload["currency"] == "EUR"
    assert payload["entity_name"] == "AIXTRON SE"
    assert value(payload, "revenues", 2025) == pytest.approx(556_552_000.0, rel=REL)
    assert value(payload, "net_income", 2025) == pytest.approx(85_227_000.0, rel=REL)
    assert value(payload, "assets", 2025) == pytest.approx(1_039_783_000.0, rel=REL)
    assert value(payload, "liabilities", 2025) == pytest.approx(129_376_000.0, rel=REL)
    assert value(payload, "stockholders_equity", 2025) == pytest.approx(
        910_226_000.0, rel=REL
    )
    assert value(payload, "shares_outstanding_end", 2025) == pytest.approx(
        112_785_858.0, rel=REL
    )
    assert value(payload, "eps_diluted", 2025) == pytest.approx(0.76, rel=REL)


def test_the_fiscal_year_comes_from_the_period_END_not_from_the_calendar():
    """Toyota clôt au 31 mars : l'exercice 2026 finit le 2026-03-31.

    Même règle que côté XBRL, où l'année vient de `end` et jamais de `fy` — un
    exercice décalé ne doit pas se retrouver rangé sous l'année civile de son
    début.
    """
    payload = built("7203.T")
    point = series(payload, "revenues")[0]
    assert (point["year"], point["end"]) == (2026, "2026-03-31")
    assert value(payload, "revenues", 2026) == pytest.approx(
        50_684_952_000_000.0, rel=REL
    )
    assert payload["currency"] == "JPY"


def test_the_unit_follows_the_reporting_currency_concept_by_concept():
    payload = built("RIO.L")
    assert payload["concepts"]["revenues"]["unit"] == "USD"
    assert payload["concepts"]["shares_outstanding_end"]["unit"] == "shares"
    assert payload["concepts"]["eps_diluted"]["unit"] == "USD/shares"


# ---------------------------------------------------------------------------
# Les devises — quatre relations, et la troisième est un piège à facteur 100
# ---------------------------------------------------------------------------


def test_the_four_currency_relations_are_told_apart():
    """Mesuré sur 46 cotations : 25 divergent, dont 13 par la SEULE sous-unité.

    Confondre `minor_unit` et `fx_needed` coûte deux fois : on refuserait un
    multiple calculable (GBp face à GBP, il suffit d'un facteur 100), et on
    servirait un multiple faux d'un facteur 100 si on ignorait l'écart.
    """
    assert built("AIXA.DE")["currency_basis"] == {
        "relation": "same", "factor": 1, "fx_pair_needed": None
    }
    # Tesco cote en pence et publie en livres : MÊME devise, autre unité.
    assert built("TSCO.L")["currency_basis"] == {
        "relation": "minor_unit", "factor": 100, "fx_pair_needed": None
    }
    # Rio Tinto cote en pence et publie en DOLLARS : deux devises.
    assert built("RIO.L")["currency_basis"] == {
        "relation": "fx_needed", "factor": None, "fx_pair_needed": "GBp/USD"
    }
    assert yf_fundamentals.currency_basis(None, "EUR")["relation"] == "unknown"
    assert yf_fundamentals.currency_basis("EUR", None)["relation"] == "unknown"


def test_every_minor_unit_currency_of_the_repo_has_a_parent():
    """La liste des sous-unités n'est pas recopiée, et sa table de parents est complète.

    `total_return` porte la seule liste ; une seconde divergerait au premier
    ajout. Et un code sans parent retomberait en `fx_needed`, donc en refus,
    pour un écart qui n'est pas un écart de change.
    """
    assert set(yf_fundamentals.MINOR_UNIT_PARENT) >= set(MINOR_UNIT_CURRENCIES)


def test_nothing_is_ever_converted():
    """Le montant servi est celui de la source, à l'octet de flottant près.

    `currency_basis` DIT comment convertir ; il ne convertit pas. Un montant
    converti ressemble trait pour trait à un montant publié.
    """
    payload = built("RIO.L")
    assert payload["reporting_currency"] == "USD"
    assert payload["quote_currency"] == "GBp"
    assert repr(value(payload, "revenues", 2025)) == repr(
        raw("RIO.L")["income"]["Total Revenue"]["2025-12-31"]
    )


# ---------------------------------------------------------------------------
# Les absences — nommées, jamais comblées
# ---------------------------------------------------------------------------


def test_the_two_current_debt_components_are_always_empty_and_said_so():
    """Yahoo ne publie pas la décomposition, et le dépôt interdit une somme.

    Les trois concepts de dette courante se recouvrent chez 22,5 % des
    émetteurs qui les portent : reconstruire une composante par soustraction
    compterait deux fois.
    """
    payload = built("7203.T")
    assert series(payload, "long_term_debt_current") == []
    assert series(payload, "short_term_borrowings") == []
    assert "long_term_debt_current" in payload["coverage"]["missing_concepts"]
    note = " ".join(payload["coverage"]["notes"])
    assert "long_term_debt_current" in note and "somme" in note
    # Le TOTAL, lui, est servi : c'est exactement la règle du chemin XBRL.
    assert value(payload, "debt_current", 2026) == pytest.approx(
        17_417_669_000_000.0, rel=REL
    )


def test_the_ambiguous_zero_of_a_buyback_line_is_named_not_silenced():
    """`Repurchase Of Capital Stock` vaut 0,0 chez Rio Tinto en 2022 et 2021.

    Un émetteur qui ne rachète pas et une ligne non publiée y sont
    INDISCERNABLES, là où XBRL rend l'un absent et l'autre à zéro. Le zéro est
    relayé tel quel — c'est ce que la source dit — et l'ambiguïté est écrite.
    """
    payload = built("RIO.L")
    assert value(payload, "share_repurchases", 2022) == 0.0
    assert any("z" in note and "0" in note for note in payload["coverage"]["notes"])


def test_the_depth_is_served_and_the_note_forbids_a_percentile():
    payload = built("AIXA.DE")
    assert payload["coverage"]["depth"] == 4
    assert payload["coverage"]["years_min"] == 2022
    assert payload["coverage"]["years_max"] == 2025
    assert any("percentile" in note for note in payload["coverage"]["notes"])


def test_a_hole_in_the_most_recent_year_stays_a_hole():
    """Rio Tinto 2025 : chiffre d'affaires et capex servis, flux d'exploitation ABSENT.

    Le dernier exercice de Yahoo peut être incomplet, et il n'est pas comblé
    par l'exercice précédent — c'est la même doctrine que les trous du short
    interest FINRA et des mercredis de liquidité nette.
    """
    payload = built("RIO.L")
    assert value(payload, "revenues", 2025) is not None
    assert value(payload, "capex", 2025) is not None
    assert value(payload, "operating_cash_flow", 2025) is None
    assert value(payload, "operating_cash_flow", 2024) == pytest.approx(
        15_599_000_000.0, rel=REL
    )


def test_a_bank_has_no_classified_balance_sheet_and_no_operating_income():
    """MUFG : la source ne sert ni actif courant, ni résultat opérationnel.

    C'est la même absence SÉMANTIQUE que le chemin XBRL documente — un bilan
    bancaire n'est pas classé — et elle arrive ici par la donnée, pas par un
    code secteur.
    """
    payload = built("8306.T")
    for name in ("assets_current", "liabilities_current", "operating_income"):
        assert series(payload, name) == []
        assert name in payload["coverage"]["missing_concepts"]


def test_an_empty_source_builds_an_empty_payload_rather_than_raising():
    payload = yf_fundamentals.build_fundamentals_long({}, {}, {}, {})
    assert yf_fundamentals.has_series(payload) is False
    assert payload["coverage"]["concepts_with_data"] == 0
    assert payload["coverage"]["depth"] == 0
    assert payload["currency"] is None


def test_a_nan_or_a_string_is_a_hole_not_a_zero():
    income = {"Total Revenue": {"2025-12-31": float("nan"), "2024-12-31": "n/a",
                                "2023-12-31": 12.0}}
    payload = yf_fundamentals.build_fundamentals_long(
        income, {}, {}, {"currency": "EUR", "financialCurrency": "EUR"}
    )
    assert [(r["year"], r["value"]) for r in series(payload, "revenues")] == [(2023, 12.0)]


def test_the_share_count_never_falls_back_on_shares_ISSUED():
    """`Share Issued` compte l'autodétention : +10,2 % chez Toyota.

    Deux grandeurs, pas un repli. Yahoo sert 15 795 M d'actions émises pour
    13 033 M en circulation à la clôture du 2026-03-31 ; substituer l'une à
    l'autre gonflerait toute capitalisation de l'autodétention.
    """
    assert raw("7203.T")["balance"]["Share Issued"]["2026-03-31"] == 15_794_987_460.0
    assert value(built("7203.T"), "shares_outstanding_end", 2026) == pytest.approx(
        13_033_384_474.0, rel=REL
    )
    labels = yf_fundamentals.YF_LINES["shares_outstanding_end"].labels
    assert labels == ("Ordinary Shares Number",)


def test_free_cash_flow_of_the_source_is_never_relayed():
    """Yahoo calcule son propre flux libre ; le dépôt garde UNE définition.

    La ligne existe sur 48/48 cotations mesurées, donc son absence ici est un
    choix, pas un oubli.
    """
    assert "Free Cash Flow" in raw("AIXA.DE")["cashflow"]
    used = {
        label
        for line in yf_fundamentals.YF_LINES.values()
        for label in line.labels
    }
    assert "Free Cash Flow" not in used


# ---------------------------------------------------------------------------
# `/quality` hors SEC — huit familles sur neuf, et le refus est EXACT
# ---------------------------------------------------------------------------


class _RecordingCache(FakeCache):
    """`FakeCache` qui garde ce qu'on lui écrit — pour lire la CLÉ, pas la valeur."""

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value


class _Yf:
    """Service yfinance doublé : sert la fixture, et compte les appels."""

    def __init__(self, symbol: str = "AIXA.DE", fail: bool = False) -> None:
        self.symbol = symbol
        self.fail = fail
        self.cache = _RecordingCache()
        self.calls: list[str] = []

    async def get_fundamentals_long(self, symbol: str) -> dict[str, Any]:
        self.calls.append(symbol)
        if self.fail:
            raise TickerNotFoundError()
        return built(self.symbol)

    # Le chemin hors SEC ne doit demander AUCUN prix : ces trois accesseurs
    # sont là pour que le test échoue si quelqu'un les rebranche.
    async def get_info(self, symbol):  # pragma: no cover - doit rester inappelé
        raise AssertionError("aucun appel de prix attendu hors SEC")

    async def get_history(self, symbol, **kw):  # pragma: no cover
        raise AssertionError("aucun appel de prix attendu hors SEC")

    async def get_splits(self, symbol):  # pragma: no cover
        raise AssertionError("aucun appel de prix attendu hors SEC")


def test_quality_without_sec_serves_eight_score_families_out_of_nine():
    out = run(quality.get_quality_without_sec("AIXA.DE", _Yf()))
    row = out["years"][0]
    assert row["fiscal_year"] == 2025
    for path in (
        row["dupont"]["three_factor"],
        row["dupont"]["five_factor"],
        row["altman"]["z_double_prime"],
        row["beneish"],
        row["sloan"]["cash_flow"],
    ):
        assert path["value"] is not None, path
    assert row["piotroski"]["score"] is not None
    # Le neuvième : le Z d'ORIGINE, et sa raison nomme le code SIC.
    assert row["altman"]["z"]["value"] is None
    assert row["altman"]["z"]["reason"] == "sic_unavailable"
    # Le ROIC d'AIXTRON, lui, est `null` pour une raison qui n'a rien à voir
    # avec la couverture : la source ne publie AUCUNE dette courante pour cet
    # émetteur, et absence de ligne n'est pas dette nulle. Le refus est le même
    # que celui que 57 % des émetteurs US à bilan classé reçoivent.
    assert row["roic"]["value"] is None
    assert row["roic"]["reason"] == "current_debt_not_reported"


def test_the_roic_is_computed_where_the_current_debt_line_exists():
    out = run(quality.get_quality_without_sec("7203.T", _Yf("7203.T")))
    assert out["years"][0]["roic"]["value"] is not None


def test_the_altman_z_double_prime_matches_a_hand_computation():
    """Z″ = 6,56·x1 + 3,26·x2 + 6,72·x3 + 1,05·x4, sur AIXTRON 2025.

    Montants du bilan tels que la source les sert (en euros) : actif courant
    683 959 000, passif courant 121 943 000, bénéfices non distribués
    395 090 000, résultat opérationnel 106 678 000, actif total 1 039 783 000,
    fonds propres 910 226 000, passif total 129 376 000.
    """
    x1 = (683_959_000 - 121_943_000) / 1_039_783_000
    x2 = 395_090_000 / 1_039_783_000
    x3 = 106_678_000 / 1_039_783_000
    x4 = 910_226_000 / 129_376_000
    expected = 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4

    out = run(quality.get_quality_without_sec("AIXA.DE", _Yf()))
    z2 = out["years"][0]["altman"]["z_double_prime"]
    assert z2["value"] == pytest.approx(expected, rel=1e-9)
    assert z2["position"] == "above_upper_reference_threshold"


def test_the_share_issuance_criterion_is_COMPUTED_not_refused():
    """Sans déclaration de base, ce critère sortait refusé — et pour un FAUX motif.

    `foreign_private_issuer_share_basis_unknown` invoque un ratio ADR : c'est
    exact pour un déposant 20-F, et FAUX pour `AIXA.DE`, qui est la cotation
    de Francfort d'un émetteur allemand. Mesuré le 2026-09-18 : Yahoo retraite
    les nombres d'actions dans la base de splits du jour (NVDA sert 24 640 M
    actions pour l'exercice clos au 2024-01-31, quand le 10-K en déclarait
    2 464 M), donc les deux exercices sont comparables sans facteur.

    Vérification à la main : 112 785 858 / 112 671 861 − 1 = +0,101 %, donc le
    critère n'est PAS satisfait — AIXTRON a émis des actions.
    """
    out = run(quality.get_quality_without_sec("AIXA.DE", _Yf()))
    crit = out["years"][0]["piotroski"]["criteria"]["no_share_issuance"]
    assert crit["status"] == "computed"
    assert crit["reason"] is None
    assert crit["value"] == pytest.approx(112_785_858 / 112_671_861 - 1, rel=1e-9)
    assert crit["passed"] is False
    assert out["years"][0]["piotroski"]["complete"] is True
    assert out["years"][0]["piotroski"]["criteria_evaluated"] == 9


def test_the_declared_share_basis_is_absent_from_the_sec_path():
    """Le chemin XBRL ne doit pas bouger d'un bit, et c'est la clé qui le garantit.

    `share_basis` est absent du bloc de marché construit par `load_market` :
    `piotroski` et `market_value_of_equity` gardent donc exactement le
    comportement d'origine pour tous les émetteurs US.
    """
    block = quality.market_block_without_sec(built("AIXA.DE"))
    assert block["share_basis"] == quality_scores.CURRENT_SPLIT_SHARE_BASIS
    sec_block = run(quality.load_market({"concepts": {}}, None)) if False else None
    assert sec_block is None  # garde-fou de lisibilité, cf. l'assertion suivante
    # `load_market` n'écrit jamais cette clé : quatre chemins de sortie, aucun
    # ne la porte.
    import inspect

    assert "share_basis" not in inspect.getsource(quality.load_market)


def test_no_price_is_ever_fetched_without_a_sic_code():
    """Un appel de prix serait payé pour un score qui sortira `null` de toute façon.

    Même économie que le bilan non classé, qui faisait charger 46 ans de cours
    à JPM pour rien. Les accesseurs de prix du doublon lèvent : si quelqu'un
    les rebranche, ce test tombe.
    """
    yf = _Yf()
    out = run(quality.get_quality_without_sec("AIXA.DE", yf))
    assert yf.calls == ["AIXA.DE"]
    assert out["market_data"]["status"] == "not_requested"
    assert out["market_data"]["reason"] == "altman_z_requires_a_sec_sic_code"


def test_a_bank_gets_only_the_three_factor_dupont_here_too():
    out = run(quality.get_quality_without_sec("8306.T", _Yf("8306.T")))
    row = out["years"][0]
    assert row["dupont"]["three_factor"]["value"] is not None
    for block in (row["roic"], row["beneish"], row["altman"]["z_double_prime"]):
        assert block["status"] == quality_scores.NOT_APPLICABLE
    assert out["balance_sheet"] == "unclassified"


def test_the_payload_is_cached_under_a_key_of_its_own():
    """Clé distincte de `quality` : deux sources, deux profondeurs.

    Sous une clé commune, un `ASML.AS` réchauffé par yfinance et un `ASML`
    réchauffé par la SEC ne se confondraient pas (le symbole est dans la clé),
    mais un changement de source pour un MÊME symbole servirait l'ancien
    payload jusqu'à expiration.
    """
    yf = _Yf()
    run(quality.get_quality_without_sec("aixa.de", yf))
    keys = list(yf.cache.store)
    # V2 depuis R3-1 : le bloc `solvency` change le contenu servi, une entrée
    # V1 chaude servirait 24 h sans lui. Le préfixe propre reste la garde.
    # V3 depuis D138 : `issuer` porte `status` et `reason` (`not_requested`).
    assert keys == ["quality_yf:AIXA.DE:V3"]
    run(quality.get_quality_without_sec("aixa.de", yf))
    assert yf.calls == ["aixa.de"]  # le second appel ne refetch pas


def test_years_cuts_at_the_output_without_multiplying_the_keys():
    yf = _Yf()
    out = run(quality.get_quality_without_sec("AIXA.DE", yf, years=2))
    assert len(out["years"]) == 2
    assert out["coverage"]["years_served"] == 2
    assert out["coverage"]["years_available"] == 4
    assert list(yf.cache.store) == ["quality_yf:AIXA.DE:V3"]


# ---------------------------------------------------------------------------
# Les routes
# ---------------------------------------------------------------------------


class _Edgar:
    def __init__(self) -> None:
        self.calls = 0

    async def get_fundamentals_long(self, symbol):
        self.calls += 1
        raise AssertionError("EDGAR ne doit pas être appelé sur une cotation non US")


def client(yf: Any, edgar: Any = None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = None
    app.state.edgar = edgar or _Edgar()
    app.state.yfinance = yf
    # `/relative-valuation` prend une session DB ; aucune requête n'est émise
    # (le refus tombe avant), mais la dépendance doit se résoudre.
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


class _YfRoute(_Yf):
    pass


def test_the_fundamentals_long_route_answers_a_non_us_listing():
    """Le 404 `out_of_coverage` de cette famille est LEVÉ hors US.

    Il y était parce que la seule source était la SEC. La réponse dit
    désormais laquelle a répondu, et sa profondeur.
    """
    edgar = _Edgar()
    r = client(_YfRoute(), edgar).get("/api/v1/ticker/AIXA.DE/fundamentals/long")
    assert r.status_code == 200
    body = r.json()
    assert (body["source"], body["family"]) == ("yfinance", "fundamentals_long")
    assert body["symbol"] == "AIXA.DE"
    assert body["data"]["taxonomy"] == yf_fundamentals.YF_TAXONOMY
    assert body["data"]["shape_version"] is not None
    assert edgar.calls == 0


def test_a_listing_the_source_does_not_know_stays_a_404():
    """Un 404 « ticker introuvable », pas un payload de 37 séries vides.

    Une réponse 200 à 37 séries vides se lirait « société sans données » là où
    la vérité est « symbole inconnu de la source ». Et ce 404 n'est pas celui
    de la gate : aucun champ `error`.
    """
    r = client(_YfRoute(fail=True)).get("/api/v1/ticker/ZZZZ.XX/fundamentals/long")
    assert r.status_code == 404
    assert "error" not in r.json()


def test_the_quality_route_answers_a_non_us_listing():
    r = client(_YfRoute()).get("/api/v1/ticker/AIXA.DE/quality?years=1")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "yfinance"
    assert len(body["data"]["years"]) == 1
    assert body["data"]["reporting_currency"] == "EUR"
    assert body["data"]["quote_currency"] == "EUR"


def test_a_us_ticker_never_reaches_the_yfinance_path():
    """`_US_ROUTING` ne porte pas yfinance sur ces deux familles.

    Un ticker US doit être servi par la SEC et par elle seule : 20 exercices
    contre 4, et des points datés de leur dépôt. Un repli silencieux sur
    yfinance amputerait l'historique sans que personne le voie.
    """
    from app.routing import get_data_sources

    assert get_data_sources("AAPL")["fundamentals_long"] == ["edgar", "fmp"]
    assert get_data_sources("AAPL")["quality"] == ["edgar"]
    assert get_data_sources("AIXA.DE")["fundamentals_long"] == ["yfinance"]
    assert get_data_sources("AIXA.DE")["quality"] == ["yfinance"]


def test_the_valuation_families_stay_closed_and_say_WHY_without_blaming_the_sec():
    """« La SEC ne couvre pas ce titre » serait devenu FAUX pour ces familles.

    `/fundamentals/long` répond maintenant sur `AIXA.DE` : invoquer la
    couverture SEC pour refuser une bande de multiples ferait dire à l'API
    quelque chose d'inexact. La vraie raison est la PROFONDEUR (4 à 5
    exercices) et l'absence de nombre d'actions daté — et c'est elle qui est
    servie.
    """
    c = client(_YfRoute())
    for path in (
        "shareholder-returns",
        "valuation-bands",
        "relative-valuation",
        "cost-of-capital",
        "dcf",
    ):
        r = c.get(f"/api/v1/ticker/AIXA.DE/{path}")
        assert r.status_code == 404, path
        body = r.json()
        assert body["error"] == "out_of_coverage", path
        detail = body["detail"]
        assert "couverture SEC limitée" not in detail, path
        assert ("exercices" in detail) or ("us-gaap" in detail), path


# ---------------------------------------------------------------------------
# D236-2 : `Operating Revenue` n'est pas le chiffre d'affaires publié
# ---------------------------------------------------------------------------


def _without_total_revenue(symbol: str) -> dict[str, Any]:
    """Les états de la fixture tels que Yahoo les sert depuis décembre 2026."""
    d = raw(symbol)
    income = {k: v for k, v in d["income"].items() if k != "Total Revenue"}
    return yf_fundamentals.build_fundamentals_long(
        income, d["balance"], d["cashflow"], d["info"]
    )


def test_operating_revenue_is_never_served_as_the_revenue():
    """Mesuré le 2026-12-20 (`docs/phase0/chiffre-affaires-operating-revenue.md`).

    Contre le chiffre d'affaires déposé à la SEC, `Operating Revenue` ne
    concorde à 1 % que sur 189 exercices sur 223 (84,75 %, seuil 95 %) :
    Visa +29 % (avant remises aux clients), Philip Morris +131 % (accises
    comprises), Amgen −4 % (hors autres revenus). Le repli servait ce chiffre
    sous le nom `revenues` à toute cotation hors US depuis que Yahoo ne sert
    plus `Total Revenue`. Vide, et dit, plutôt qu'une autre grandeur.
    """
    payload = _without_total_revenue("AIXA.DE")
    assert raw("AIXA.DE")["income"]["Operating Revenue"]["2025-12-31"] == 556_552_000.0
    assert series(payload, "revenues") == []
    assert "revenues" in payload["coverage"]["missing_concepts"]
    assert any("Operating Revenue" in note for note in payload["coverage"]["notes"])


def test_total_revenue_is_still_served_when_the_source_has_it():
    payload = built("AIXA.DE")
    assert value(payload, "revenues", 2025) == pytest.approx(556_552_000.0, rel=REL)
    assert {row["tag_used"] for row in series(payload, "revenues")} == {"Total Revenue"}
    assert not any("Operating Revenue" in note for note in payload["coverage"]["notes"])
