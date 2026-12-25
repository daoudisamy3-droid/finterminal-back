"""Tests du snapshot d'estimations d'analystes.

Chaque piège mesuré en Phase 0 (`docs/phase0/estimates_snapshot_phase0.md`)
est ici un cas. Les fixtures sont le jeu RÉEL du 2026-09-06, figé par le même
extracteur que le job — une fixture écrite à la main ne prouverait pas que le
chemin réel produit cette forme.

Aucun réseau, aucune base : la logique est pure, comme `thirteenf.py` et
`short_interest.py`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.exceptions import DataIncompleteError, SourceUnavailableError
from app.services.estimates_snapshot import (
    ANCHOR_MAX_DAYS,
    SOURCE_FMP,
    SOURCE_YFINANCE,
    STATUS_ANCHOR_UNRESOLVED,
    STATUS_EMPTY,
    STATUS_OK,
    STATUS_REFUSED,
    capture_symbols,
    coerce_count,
    coerce_estimate,
    next_probe_batch,
    open_symbols,
    period_end_for_label,
    refusal,
    resolve_anchor,
    rows_from_fmp,
    rows_from_yfinance,
    stale_before,
)
from tests.conftest import attach_mock

FIXTURES = Path(__file__).parent / "fixtures" / "estimates"
SNAPSHOT_DAY = date(2026, 9, 6)
FETCHED_AT = datetime(2026, 9, 6, 16, 55, 7, tzinfo=timezone.utc)


def run(coro):
    return asyncio.run(coro)


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def yf(symbol: str):
    return load(f"yfinance_{symbol.lower()}_2026_09_06.json")


# ---------------------------------------------------------------------------
# Le piège n° 1 : le 0 trimestriel de RIO
# ---------------------------------------------------------------------------


def test_rio_quarterly_revenue_is_a_zero_in_the_raw_fixture():
    """Garde-fou sur la fixture elle-même.

    Si yfinance cessait un jour de rendre des zéros, ce test tomberait et
    signalerait que le piège a changé de forme — plutôt que de laisser la
    règle de conversion protéger un cas qui n'existe plus.
    """
    payload = yf("RIO")
    quarter = payload["revenue_estimate"]["0q"]
    assert quarter["avg"] == 0
    assert quarter["low"] == 0
    assert quarter["high"] == 0
    assert quarter["numberOfAnalysts"] == 0
    # Et l'autre moitié du piège : le MÊME vide, rendu en `null` ailleurs.
    assert payload["earnings_estimate"]["0q"]["avg"] is None


def test_zero_with_no_analyst_becomes_null():
    """0 analyste ⇒ pas de prévision ⇒ `null`, quelle que soit la valeur."""
    assert coerce_estimate(0, 0) is None
    assert coerce_estimate(0.0, None) is None
    assert coerce_estimate(1234.5, 0) is None


def test_a_genuine_zero_survives_when_someone_forecast_it():
    """LE point de la règle : le test porte sur le COMPTE, pas sur la valeur.

    Filtrer « si la valeur vaut 0 alors null » détruirait un vrai zéro — un EPS
    prévisionnel nul existe, une société à l'équilibre en publie.
    """
    assert coerce_estimate(0.0, 7) == 0.0
    assert coerce_estimate(0, 1) == 0.0


def test_nan_is_never_a_value():
    assert coerce_estimate(float("nan"), 12) is None
    assert coerce_count(float("nan")) is None


def test_zero_analysts_is_null_not_zero():
    assert coerce_count(0) is None
    assert coerce_count(None) is None
    assert coerce_count(6.0) == 6


# ---------------------------------------------------------------------------
# Le piège n° 2 : les périodes relatives, et l'ancre
# ---------------------------------------------------------------------------


def test_the_anchor_resolves_on_the_four_real_fixtures():
    for symbol in ("RIO", "AIXA", "EOG", "TMDX"):
        payload = yf(symbol)
        anchor, reason = resolve_anchor(
            payload["info"]["nextFiscalYearEnd"], SNAPSHOT_DAY
        )
        assert reason is None, symbol
        assert anchor == date(2026, 12, 31), symbol


def test_the_rule_never_assumes_december():
    """Un exercice décalé est ancré chez l'émetteur, pas sur une convention.

    Non mesuré sur un vrai émetteur — les quatre du portefeuille clôturent au
    31 décembre. Le test vérifie donc la RÈGLE, qui est ce que le rapport
    engage : un 27 septembre reste un 27 septembre.
    """
    september = datetime(2026, 9, 27, tzinfo=timezone.utc).timestamp()
    anchor, reason = resolve_anchor(september, date(2026, 9, 6))
    assert reason is None
    assert anchor == date(2026, 9, 27)
    assert period_end_for_label("+1y", anchor) == date(2027, 9, 27)


def test_an_absent_anchor_is_refused_not_guessed():
    anchor, reason = resolve_anchor(None, SNAPSHOT_DAY)
    assert anchor is None
    assert "absent" in reason


def test_an_anchor_beyond_the_guard_is_refused():
    far = datetime(2028, 12, 31, tzinfo=timezone.utc).timestamp()
    anchor, reason = resolve_anchor(far, SNAPSHOT_DAY)
    assert anchor is None
    assert str(ANCHOR_MAX_DAYS) in reason


def test_unresolvable_anchor_writes_a_capture_and_no_row():
    """Une période mal datée se mélangerait en silence à une autre : on
    n'écrit rien, et la table des refus dit pourquoi."""
    payload = yf("EOG")
    payload["info"]["nextFiscalYearEnd"] = None
    rows, capture = rows_from_yfinance(
        "EOG", payload, snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    assert rows == []
    assert capture["status"] == STATUS_ANCHOR_UNRESOLVED
    assert capture["snapshot_date"] == SNAPSHOT_DAY
    assert capture["error_message"]
    assert capture["rows_written"] == 0


def test_period_end_is_absolute_and_derived_from_the_anchor():
    rows, _ = rows_from_yfinance(
        "TMDX", yf("TMDX"), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    by_label = {row["period_label"]: row for row in rows}
    assert by_label["0y"]["period_end"] == date(2026, 12, 31)
    assert by_label["+1y"]["period_end"] == date(2027, 12, 31)
    assert by_label["0y"]["fiscal_year"] == 2026
    assert by_label["+1y"]["fiscal_year"] == 2027


def test_the_raw_label_is_kept_so_a_wrong_anchor_stays_repairable():
    rows, _ = rows_from_yfinance(
        "RIO", yf("RIO"), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    assert {row["period_label"] for row in rows} == {"0y", "+1y"}


# ---------------------------------------------------------------------------
# Le piège n° 3 : le symbole rendu par la source
# ---------------------------------------------------------------------------


def test_a_divergent_symbol_is_written_with_symbol_matches_false():
    """Mesuré sur Finnhub : on demande `RIO`, la source rend `RIO.L` — la ligne
    de Londres et non l'ADR détenu, 35 analystes contre 10. La ligne est écrite
    MALGRÉ la divergence : une anomalie se marque, elle ne se jette pas.
    """
    data = load("fmp_bac_2026_09_06.json")
    for entry in data:
        entry["symbol"] = "BAC.L"
    rows, capture = rows_from_fmp(
        "BAC", data, snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    assert len(rows) == 4
    assert all(row["symbol"] == "BAC" for row in rows)
    assert all(row["symbol_returned"] == "BAC.L" for row in rows)
    assert all(row["symbol_matches"] is False for row in rows)
    assert capture["symbol_returned"] == "BAC.L"
    assert capture["status"] == STATUS_OK


def test_a_matching_symbol_is_marked_true_on_the_real_fixture():
    rows, capture = rows_from_fmp(
        "BAC",
        load("fmp_bac_2026_09_06.json"),
        snapshot_date=SNAPSHOT_DAY,
        fetched_at=FETCHED_AT,
    )
    assert all(row["symbol_matches"] is True for row in rows)
    assert capture["symbol_returned"] == "BAC"


def test_a_quote_mapping_is_not_a_divergence():
    """Trouvé par le RUN RÉEL, pas par relecture : `AIXA` sortait avec
    `symbol_matches = False` à chaque passage.

    yfinance rend `AIXA.DE` parce que c'est ce qu'on lui a demandé — notre
    propre mapping de cotation, pas une divergence de source. La comparaison
    porte donc sur le symbole DEMANDÉ. Un détecteur qui crie sur un cas normal
    cesse d'être lu, et c'est ce qui aurait masqué un vrai `RIO.L`.
    """
    rows, _ = rows_from_yfinance(
        "AIXA",
        yf("AIXA"),
        snapshot_date=SNAPSHOT_DAY,
        fetched_at=FETCHED_AT,
        requested_symbol="AIXA.DE",
    )
    assert rows, "la fixture AIXA doit produire des lignes"
    for row in rows:
        assert row["symbol"] == "AIXA"  # le ticker de portefeuille est conservé
        assert row["symbol_returned"] == "AIXA.DE"
        assert row["symbol_matches"] is True


def test_a_real_divergence_still_fires_under_a_quote_mapping():
    """Le mapping ne doit pas devenir une amnistie : si la source rend encore
    autre chose que ce qu'on lui a demandé, la ligne reste marquée."""
    payload = yf("AIXA")
    payload["info"]["symbol"] = "AIXA.SG"  # une autre place, non demandée
    rows, _ = rows_from_yfinance(
        "AIXA",
        payload,
        snapshot_date=SNAPSHOT_DAY,
        fetched_at=FETCHED_AT,
        requested_symbol="AIXA.DE",
    )
    assert all(row["symbol_matches"] is False for row in rows)


def test_an_absent_symbol_is_null_not_false():
    """On ne peut pas comparer ce qui n'existe pas : `None`, pas `False`.

    Un `False` affirmerait une divergence constatée, là où la source n'a rien
    dit du tout.
    """
    data = [{"date": "2026-12-31", "epsAvg": 1.0, "numAnalystsEps": 3}]
    rows, _ = rows_from_fmp(
        "ZZZZ", data, snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    assert rows[0]["symbol_returned"] is None
    assert rows[0]["symbol_matches"] is None


# ---------------------------------------------------------------------------
# Le piège n° 4 : le refus d'une source
# ---------------------------------------------------------------------------


def test_a_refusal_carries_its_message_and_its_date():
    row = refusal(
        source=SOURCE_FMP,
        symbol="EOG",
        snapshot_date=SNAPSHOT_DAY,
        fetched_at=FETCHED_AT,
        http_status=503,
        error_message="SourceUnavailableError: fmp indisponible",
    )
    assert row["status"] == STATUS_REFUSED
    assert row["snapshot_date"] == SNAPSHOT_DAY
    assert row["http_status"] == 503
    assert "indisponible" in row["error_message"]
    assert row["rows_written"] == 0


def test_refused_and_empty_are_not_the_same_status():
    """La source qui OPPOSE un message n'est pas celle qui ne connaît pas le
    titre. Les confondre ferait re-sonder tous les jours un symbole hors plan.
    """
    _, empty = rows_from_fmp(
        "EOG", [], snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    assert empty["status"] == STATUS_EMPTY
    assert empty["status"] != STATUS_REFUSED


def test_an_unparsable_date_is_counted_not_silently_dropped():
    data = [
        {"symbol": "X", "date": "pas-une-date", "epsAvg": 1, "numAnalystsEps": 3},
        {"symbol": "X", "date": "2026-12-31", "epsAvg": 2, "numAnalystsEps": 3},
    ]
    rows, capture = rows_from_fmp(
        "X", data, snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    assert len(rows) == 1
    assert "illisible" in capture["error_message"]


# ---------------------------------------------------------------------------
# Les trois comptes d'analystes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "symbol,opinions,n_eps,n_rev",
    [
        ("RIO", 9, 6, 19),
        ("AIXA", 15, 15, 14),
        ("EOG", 27, 27, 9),
        ("TMDX", 10, 9, 13),
    ],
)
def test_the_three_analyst_counts_are_stored_separately(symbol, opinions, n_eps, n_rev):
    """Aucun des quatre titres n'a les trois égaux, et EOG va de 9 à 27.

    Trois panels — ceux qui notent le titre, ceux qui prévoient l'EPS, ceux qui
    prévoient le chiffre d'affaires. Les fondre fabriquerait un chiffre qui
    n'existe pas.
    """
    rows, _ = rows_from_yfinance(
        symbol, yf(symbol), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    current = next(r for r in rows if r["period_label"] == "0y")
    assert current["num_analysts_opinions"] == opinions
    assert current["num_analysts_eps"] == n_eps
    assert current["num_analysts_revenue"] == n_rev


def test_fmp_has_no_opinions_count_and_says_null():
    """`null` par absence de CONCEPT, pas de donnée — `source` le distingue."""
    rows, _ = rows_from_fmp(
        "BAC",
        load("fmp_bac_2026_09_06.json"),
        snapshot_date=SNAPSHOT_DAY,
        fetched_at=FETCHED_AT,
    )
    assert all(row["num_analysts_opinions"] is None for row in rows)
    assert all(row["num_analysts_eps"] is not None for row in rows)


# ---------------------------------------------------------------------------
# Le jeu réel, bout en bout
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("symbol", ["RIO", "AIXA", "EOG", "TMDX"])
def test_every_portfolio_title_yields_two_annual_rows(symbol):
    rows, capture = rows_from_yfinance(
        symbol, yf(symbol), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    assert capture["status"] == STATUS_OK
    assert capture["rows_written"] == 2
    assert len(rows) == 2
    assert {row["period_type"] for row in rows} == {"annual"}
    assert all(row["source"] == SOURCE_YFINANCE for row in rows)
    assert all(row["fetched_at"] == FETCHED_AT for row in rows)


def test_quarterly_is_out_of_scope_on_day_one():
    """`0q` et `+1q` ne sont PAS ingérés : `mostRecentQuarter` est servi, mais
    aucune mesure ne prouve que `0q` soit le trimestre suivant, et ancrer sur
    une supposition contredirait le rapport."""
    all_labels = set()
    for symbol in ("RIO", "AIXA", "EOG", "TMDX"):
        rows, _ = rows_from_yfinance(
            symbol, yf(symbol), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
        )
        all_labels |= {row["period_label"] for row in rows}
    assert all_labels == {"0y", "+1y"}
    assert "0q" not in all_labels


def test_real_values_land_unchanged_for_eog():
    rows, _ = rows_from_yfinance(
        "EOG", yf("EOG"), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    current = next(r for r in rows if r["period_label"] == "0y")
    assert current["eps_avg"] == pytest.approx(16.57013)
    assert current["revenue_avg"] == pytest.approx(29839714780)
    assert current["eps_low"] == pytest.approx(14.21378)
    assert current["year_ago_eps"] == pytest.approx(10.16)


def test_eps_trend_is_carried_so_the_ninety_days_are_not_lost():
    """La source porte déjà 90 jours de révision : le snapshot les ÉTEND, il ne
    les crée pas, et les capturer coûte zéro appel de plus."""
    rows, _ = rows_from_yfinance(
        "TMDX", yf("TMDX"), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    current = next(r for r in rows if r["period_label"] == "0y")
    assert current["eps_current"] == pytest.approx(1.559)
    assert current["eps_90d"] == pytest.approx(2.16598)
    assert current["eps_down_7d"] == 8


def test_revision_counters_keep_their_zero():
    """Un compteur de révision à 0 est un FAIT — personne n'a révisé — là où
    une prévision sans analyste est une absence. Deux zéros, deux sens."""
    rows, _ = rows_from_yfinance(
        "TMDX", yf("TMDX"), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    current = next(r for r in rows if r["period_label"] == "0y")
    assert current["eps_up_30d"] == 0


def test_fmp_rows_carry_the_columns_yfinance_does_not_have():
    rows, _ = rows_from_fmp(
        "BAC",
        load("fmp_bac_2026_09_06.json"),
        snapshot_date=SNAPSHOT_DAY,
        fetched_at=FETCHED_AT,
    )
    row_2026 = next(r for r in rows if r["period_end"] == date(2026, 12, 31))
    assert row_2026["ebitda_avg"] == pytest.approx(41717859541)
    assert row_2026["net_income_avg"] == pytest.approx(35899509003.5)
    assert row_2026["eps_avg"] == pytest.approx(4.64277)
    assert row_2026["period_label"] is None  # FMP date, il n'y a rien à ancrer


def test_yfinance_rows_leave_the_fmp_only_columns_null():
    rows, _ = rows_from_yfinance(
        "EOG", yf("EOG"), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    for row in rows:
        assert row["ebitda_avg"] is None
        assert row["net_income_avg"] is None
        assert row["sga_avg"] is None


def test_the_two_sources_never_collide_on_the_key():
    """`source` est DANS la clé : les deux séries coexistent sur le même titre,
    le même exercice et le même jour, sans qu'aucune n'écrase l'autre."""
    yf_rows, _ = rows_from_yfinance(
        "EOG", yf("EOG"), snapshot_date=SNAPSHOT_DAY, fetched_at=FETCHED_AT
    )
    fmp_rows, _ = rows_from_fmp(
        "EOG",
        [{"symbol": "EOG", "date": "2026-12-31", "epsAvg": 16.4, "numAnalystsEps": 30}],
        snapshot_date=SNAPSHOT_DAY,
        fetched_at=FETCHED_AT,
    )

    def key(row):
        return (
            row["source"],
            row["symbol"],
            row["period_type"],
            row["period_end"],
            row["snapshot_date"],
        )

    keys = [key(r) for r in yf_rows + fmp_rows]
    assert len(keys) == len(set(keys))


# ---------------------------------------------------------------------------
# Le sondage, mémoire du périmètre
# ---------------------------------------------------------------------------


def test_the_probe_skips_what_is_already_known():
    batch = next_probe_batch(["A", "B", "C", "D"], {"B", "D"}, 2)
    assert batch == ["A", "C"]


def test_a_probe_limit_of_zero_probes_nothing():
    assert next_probe_batch(["A", "B"], set(), 0) == []


def test_refusals_are_replayed_monthly_not_daily():
    assert stale_before(date(2026, 9, 6), 30) == date(2026, 8, 7)


# ---------------------------------------------------------------------------
# Le contournement de cache : lecture sautée, écriture CONSERVÉE
# ---------------------------------------------------------------------------


class RecordingCache:
    """Cache instrumenté : compte les lectures et retient les écritures."""

    enabled = True

    def __init__(self, stored=None):
        self.stored = stored
        self.reads = 0
        self.writes: list[tuple[str, object, int]] = []
        self.deletes: list[str] = []

    async def get(self, key: str):
        self.reads += 1
        return self.stored

    async def set(self, key: str, value, ttl: int) -> None:
        self.writes.append((key, value, ttl))

    async def delete(self, key: str) -> None:
        # Un succès FMP efface le refus mémorisé sous la clé négative (cf.
        # `FMPService._get`). La doublure doit le supporter, sinon c'est elle
        # qui fait échouer le test et non le code.
        self.deletes.append(key)

    @staticmethod
    def build_key(namespace: str, *parts) -> str:
        chunks = [namespace]
        for p in parts:
            chunks.append(p.upper() if isinstance(p, str) else str(p))
        return ":".join(chunks)


def _fmp_with(cache, payload):
    from app.services.fmp import FMPService

    service = FMPService("clé-de-test", cache)
    attach_mock(service, lambda request: httpx.Response(200, json=payload))
    return service


def _fmp_with_status(cache, status, body: bytes):
    """Un FMP qui rend un statut d'erreur avec un corps NON-JSON — la forme
    exacte du 402 mesuré au premier run."""
    from app.services.fmp import FMPService

    service = FMPService("clé-de-test", cache)
    attach_mock(service, lambda request: httpx.Response(status, content=body))
    return service


def test_bypass_cache_skips_the_read():
    """Sans ça, le TTL de 7 jours ferait écrire six copies identiques sous six
    dates différentes — la table se remplit, rien n'est frais."""
    stale = [{"symbol": "AAPL", "date": "2020-01-01"}]
    fresh = [{"symbol": "AAPL", "date": "2026-12-31"}]
    cache = RecordingCache(stored=stale)
    service = _fmp_with(cache, fresh)
    data = run(service.get_analyst_estimates("AAPL", bypass_cache=True))
    run(service.close())
    assert data == fresh
    assert cache.reads == 0


def test_bypass_cache_still_writes_so_the_job_warms_the_cache():
    """L'asymétrie est le cœur du drapeau : le job réchauffe le cache pour les
    autres appelants au lieu de les ignorer."""
    fresh = [{"symbol": "AAPL", "date": "2026-12-31"}]
    cache = RecordingCache(stored=None)
    service = _fmp_with(cache, fresh)
    run(service.get_analyst_estimates("AAPL", bypass_cache=True))
    run(service.close())
    assert len(cache.writes) == 1
    key, value, ttl = cache.writes[0]
    assert value == fresh
    assert ttl == 604800


def test_the_default_is_unchanged_for_the_twenty_other_endpoints():
    """Le défaut reste `False` : aucun autre appelant ne change de
    comportement, et le cache continue de court-circuiter le réseau."""
    stale = [{"symbol": "AAPL", "date": "2020-01-01"}]
    cache = RecordingCache(stored=stale)
    service = _fmp_with(cache, [{"symbol": "AAPL", "date": "2026-12-31"}])
    data = run(service.get_analyst_estimates("AAPL"))
    run(service.close())
    assert data == stale
    assert cache.reads == 1
    assert cache.writes == []


# ---------------------------------------------------------------------------
# La frontière pandas -> Python
# ---------------------------------------------------------------------------


def test_numpy_scalars_are_converted_at_the_boundary():
    """Trouvé en figeant les fixtures, pas en relisant le code : `frame.loc`
    rend des `numpy.int64`, qu'`asyncpg` refuse à l'écriture et que `json.dump`
    refuse à la sérialisation."""
    numpy = pytest.importorskip("numpy")
    from scripts.snapshot_estimates import _native

    assert _native(numpy.int64(27)) == 27
    assert isinstance(_native(numpy.int64(27)), int)
    assert _native(numpy.float64(1.5)) == pytest.approx(1.5)
    assert isinstance(_native(numpy.float64(1.5)), float)
    assert _native(numpy.float64("nan")) is None
    assert _native(None) is None


def test_the_fixtures_hold_only_json_native_types():
    """Une fixture qui porterait un scalaire numpy prouverait que la frontière
    fuit — elle n'aurait pas pu être sérialisée."""
    for name in FIXTURES.glob("yfinance_*_2026_09_06.json"):
        payload = json.loads(name.read_text(encoding="utf-8"))
        for block in ("earnings_estimate", "revenue_estimate", "eps_trend"):
            for record in payload[block].values():
                for value in record.values():
                    assert value is None or isinstance(value, (int, float)), name


# ---------------------------------------------------------------------------
# Correctifs post-premier-run (§12) — le statut RÉEL de la source
# ---------------------------------------------------------------------------


def test_a_402_is_a_readable_refusal_not_a_malformed_response():
    """Le défaut du premier run : 50 refus servis en 402 enregistrés comme
    « réponse non JSON », parce que `_get` ne traitait que 429/401/403/404/5xx
    et laissait le 402 filer jusqu'à `resp.json()`."""
    cache = RecordingCache(stored=None)
    service = _fmp_with_status(cache, 402, b"Payment Required")
    with pytest.raises(SourceUnavailableError) as excinfo:
        run(service.get_analyst_estimates("0A3N.L"))
    run(service.close())
    assert excinfo.value.http_status == 402
    assert "402" in str(excinfo.value)
    assert "non JSON" not in str(excinfo.value)


@pytest.mark.parametrize("status", [400, 402, 405, 410, 418, 451])
def test_every_error_status_is_carried_not_invented(status):
    cache = RecordingCache(stored=None)
    service = _fmp_with_status(cache, status, b"<html>nope</html>")
    with pytest.raises(SourceUnavailableError) as excinfo:
        run(service.get_analyst_estimates("X"))
    run(service.close())
    assert excinfo.value.http_status == status


def test_an_empty_list_is_a_SUCCESS_without_data():
    """200 + `[]` : la source répond et ne couvre pas le titre. Le statut porté
    est celui du succès, pas un code de refus — c'est ce qui sépare `empty` de
    `refused` et évite de re-sonder un symbole hors plan comme un non couvert.
    """
    cache = RecordingCache(stored=None)
    service = _fmp_with(cache, [])
    with pytest.raises(DataIncompleteError) as excinfo:
        run(service.get_analyst_estimates("ZZZZ"))
    run(service.close())
    assert excinfo.value.http_status == 200


def test_a_network_failure_carries_no_status_rather_than_a_fake_one():
    """`None` honnête plutôt qu'un code inventé : une panne réseau n'a pas de
    statut HTTP, et c'est exactement le `503` en dur qu'on retire."""
    from app.services.fmp import FMPService

    cache = RecordingCache(stored=None)
    service = FMPService("clé-de-test", cache)

    def boom(request):
        raise httpx.ConnectError("pas de réseau")

    attach_mock(service, boom)
    with pytest.raises(SourceUnavailableError) as excinfo:
        run(service.get_analyst_estimates("AAPL"))
    run(service.close())
    assert excinfo.value.http_status is None


def test_a_missing_key_carries_no_status_either():
    from app.services.fmp import FMPService

    service = FMPService(None, RecordingCache(stored=None))
    with pytest.raises(SourceUnavailableError) as excinfo:
        run(service.get_analyst_estimates("AAPL"))
    run(service.close())
    assert excinfo.value.http_status is None


# ---------------------------------------------------------------------------
# Périmètre yfinance : positions OUVERTES seulement
# ---------------------------------------------------------------------------


def _tx(ticker, kind, qty=None, price=None, day="2026-03-03", currency="USD"):
    return {
        "id": abs(hash((ticker, kind, day, qty))) % 100000,
        "date": day,
        "transaction_type": kind,
        "ticker": ticker,
        "company": ticker,
        "isin": None,
        "quantity": qty,
        "unit_price": price,
        "currency": currency,
        "fees": 0,
        "net_cash_flow": None,
        "fx_rate_to_eur": 1.0,
        "fx_rate_source": "auto",
        "dividend_amount": None,
        "notes": None,
        "created_at": None,
    }


def test_closed_positions_leave_the_scope():
    """Le cas mesuré au premier run : 7 titres servis au lieu de 4, parce que
    `SELECT DISTINCT ticker` rend tout titre JAMAIS négocié. `CRWD`, `NVO` et
    `VOXR` sont clôturés depuis des mois."""
    from app.services.portfolio_engine import compute_positions

    transactions = [
        _tx("EOG", "BUY", 1.0, 100.0, "2026-04-20"),
        _tx("TMDX", "BUY", 2.0, 70.0, "2026-08-05"),
        _tx("CRWD", "BUY", 1.0, 386.0, "2026-03-03"),
        _tx("CRWD", "SELL", 1.0, 419.0, "2026-03-05"),
        _tx("NVO", "BUY", 3.0, 36.0, "2026-03-03"),
        _tx("NVO", "SELL", 3.0, 38.0, "2026-03-16"),
        _tx("CASH", "DEPOSIT", None, None, "2026-05-07"),
    ]
    assert open_symbols(compute_positions(transactions)) == ["EOG", "TMDX"]


def test_a_partially_sold_position_stays_in_scope():
    """Vendre une partie ne clôture pas : la ligne reste détenue, donc suivie."""
    from app.services.portfolio_engine import compute_positions

    transactions = [
        _tx("RIO", "BUY", 2.0, 90.0, "2026-03-05"),
        _tx("RIO", "SELL", 1.0, 100.0, "2026-06-05"),
    ]
    assert open_symbols(compute_positions(transactions)) == ["RIO"]


def test_the_cash_ticker_is_never_a_position():
    assert open_symbols({"open_positions": [{"ticker": "CASH"}]}) == []
    assert open_symbols({}) == []


# ---------------------------------------------------------------------------
# D99 — les titres suivis entrent dans la série yfinance, sans doublon
# ---------------------------------------------------------------------------

# Relevés au MCP le 2026-12-05.
HELD_D99 = ["AIXA", "AIXA.DE", "EOG", "RIO", "TMDX", "TTAN"]
WATCHED_D99 = ["NAVN", "6525.T", "RS", "MPWR", "KEX", "ARDX", "TTAN"]


def test_watched_symbols_follow_the_positions_and_none_is_captured_twice():
    """`TTAN` détenu ET suivi : une seule capture. La double capture `AIXA` /
    `AIXA.DE` des positions préexiste et n'est pas touchée."""
    assert capture_symbols(HELD_D99, WATCHED_D99) == HELD_D99 + [
        "6525.T", "ARDX", "KEX", "MPWR", "NAVN", "RS",
    ]


@pytest.mark.parametrize(
    "held, watched, expected",
    [
        (["AIXA.DE"], ["AIXA"], ["AIXA.DE"]),
        (["AIXA"], ["aixa.de"], ["AIXA"]),
        ([], ["AIXA.DE", "AIXA"], ["AIXA"]),
        ([], ["CASH", " "], []),
        (["EOG"], [], ["EOG"]),
    ],
)
def test_a_quote_symbol_already_covered_is_not_added(held, watched, expected):
    assert capture_symbols(held, watched) == expected


def test_the_job_reads_watched_symbols_on_yfinance_only(monkeypatch):
    import scripts.snapshot_estimates as job
    from app.services.fmp import FMPService

    asked: list[str] = []
    fmp_asked: list[str] = []

    async def held():
        return ["EOG", "TTAN"]

    async def watched():
        return ["NAVN", "TTAN"]

    def payload(quote):
        asked.append(quote)
        return {"info": {"symbol": quote}}

    async def fmp(self, symbol, **kwargs):
        fmp_asked.append(symbol)
        return []

    monkeypatch.setattr(job, "portfolio_symbols", held)
    monkeypatch.setattr(job, "watchlist_symbols", watched)
    monkeypatch.setattr(job, "fetch_yfinance_payload", payload)
    monkeypatch.setattr(FMPService, "get_analyst_estimates", fmp)

    report = run(job.snapshot(
        snapshot_day=SNAPSHOT_DAY, yf_symbols=None, fmp_symbols=["KO"],
        probe_limit=0, skip_yfinance=False, skip_fmp=False, dry_run=True,
    ))

    assert asked == ["EOG", "TTAN", "NAVN"]
    assert fmp_asked == ["KO"]
    assert report["yfinance"]["symbols"] == 3
    assert report["yfinance"]["watched_added"] == 1


# ---------------------------------------------------------------------------
# Sondage : la gate US, et l'ordre
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "symbol",
    ["0A3N.L", "0A40.L", "0A5V.IL", "096.F", "096.MU", "096.SG", "07G.F", "002795.SZ"],
)
def test_the_us_gate_rejects_every_symbol_the_first_probe_wasted_a_call_on(symbol):
    """Les 50 candidats du premier run, échantillonnés : 0 sur 50 au format US.

    La gate existe et la ROUTE l'applique avant tout réseau ; le job ne le
    faisait pas. Ce test encode les formes réellement observées, pas une
    intuition sur ce qu'un symbole non-US pourrait être.
    """
    from app.routing import is_us_ticker

    assert is_us_ticker(symbol) is False


@pytest.mark.parametrize("symbol", ["AAPL", "KO", "TMDX", "F", "GOOGL"])
def test_the_us_gate_keeps_real_us_symbols(symbol):
    from app.routing import is_us_ticker

    assert is_us_ticker(symbol) is True


# ---------------------------------------------------------------------------
# Le filtre de journalisation
# ---------------------------------------------------------------------------


def test_a_logged_url_comes_out_masked():
    """Le cas réel : `httpx` journalise l'URL complète, clé comprise."""
    from app.log_redaction import redact

    line = (
        'HTTP Request: GET https://financialmodelingprep.com/stable/'
        "analyst-estimates?symbol=KO&period=annual&apikey=d805SECRET805 "
        '"HTTP/1.1 200 OK"'
    )
    masked = redact(line)
    assert "d805SECRET805" not in masked
    assert "apikey=***" in masked
    # Le reste de la ligne survit : c'est tout l'intérêt d'un filtre plutôt que
    # d'une coupure du logger.
    assert "symbol=KO" in masked
    assert "HTTP/1.1 200 OK" in masked


def test_the_filter_masks_the_ARGS_not_only_the_message():
    """LE piège : `httpx` ne formate pas son message, il passe l'URL dans
    `record.args`. Un filtre qui ne traite que `record.msg` laisse la clé
    intacte tout en ayant l'air de fonctionner.

    **ET CE TEST-CI AVAIT L'AIR DE FONCTIONNER AUSSI.** Il fabrique le
    `LogRecord` à la main avec l'URL **en `str`** — or `httpx` passe un objet
    `httpx.URL`. Il imitait la FORME de l'appel sans ses TYPES, et le seul
    détail qui comptait était le type : la clé est sortie en clair en
    production pendant que ce test était vert (F11 de l'audit du 2026-12-19,
    corrigée par D246). Il reste — il couvre bien le chemin `args` — mais la
    garde réelle est dans `tests/test_log_redaction_types.py`, qui fait
    produire la ligne par un vrai client `httpx`."""
    from app.log_redaction import SecretRedactingFilter

    record = logging.LogRecord(
        name="httpx",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='HTTP Request: %s "%s"',
        args=("https://x.test/v1?apikey=TOPSECRET", "HTTP/1.1 402 Payment Required"),
        exc_info=None,
    )
    assert SecretRedactingFilter().filter(record) is True
    rendered = record.getMessage()
    assert "TOPSECRET" not in rendered
    assert "apikey=***" in rendered
    assert "402 Payment Required" in rendered


def test_the_filter_leaves_ordinary_lines_alone():
    from app.log_redaction import SecretRedactingFilter

    record = logging.LogRecord(
        name="httpx", level=logging.INFO, pathname=__file__, lineno=1,
        msg="snapshot 2026-09-07 : yfinance 8 lignes", args=None, exc_info=None,
    )
    assert SecretRedactingFilter().filter(record) is True
    assert record.getMessage() == "snapshot 2026-09-07 : yfinance 8 lignes"


def test_other_secret_parameter_names_are_masked_too():
    from app.log_redaction import redact

    assert "SECRET" not in redact("https://x.test/?token=SECRET&b=1")
    assert "SECRET" not in redact("https://x.test/?api_key=SECRET")
    assert redact("https://x.test/?token=SECRET&b=1").endswith("&b=1")


def test_installing_the_filter_covers_httpcore_as_well_as_httpx():
    """N'en filtrer qu'un laisserait la clé sortir par l'autre."""
    from app.log_redaction import DEFAULT_LOGGERS, install_secret_redaction

    installed = install_secret_redaction()
    assert "httpx" in installed
    assert "httpcore" in installed
    assert set(installed) == set(DEFAULT_LOGGERS)


def test_installing_twice_does_not_stack_filters():
    from app.log_redaction import SecretRedactingFilter, install_secret_redaction

    install_secret_redaction()
    install_secret_redaction()
    count = sum(
        isinstance(f, SecretRedactingFilter)
        for f in logging.getLogger("httpx").filters
    )
    assert count == 1
