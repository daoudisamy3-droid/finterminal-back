"""Les trois colonnes payantes — hors réseau, sur fixtures RÉELLES.

Aucun mock de donnée : les fixtures de `tests/fixtures/watchlist_metrics/` sont
ce que yfinance a réellement servi le 2026-09-13, extraites par
`python -m scripts.extract_watchlist_metrics_fixtures`. **Rien n'a été écrit
dans la base de production pour les obtenir** — elles se prennent à la source,
pas en peuplant une watchlist pour se relire.

| symbole | PER | rendement | volatilité | ce qu'il exerce |
|---|---|---|---|---|
| `EOG` | 11,47 | 2,77 | 28,33 % | les trois servies |
| `AIXA.DE` | 72,19 | 0,40 | 55,91 % | place non US, devise EUR |
| `CRWD` | 5 168,50 | **`null`** | 63,32 % | champ **absent** du blob — jamais 0 |
| `TTAN` | `null` | `null` | **`null`** | **436 séances contre 1 000** |
| `BCTXL` | `null` | `null` | `null` | quasi aucun historique |
| `SBBP` | `null` | `null` | `null` | source muette de bout en bout |

Les nombres attendus ont été MESURÉS sur ces fixtures. Les ré-extraire les fera
bouger, et c'est voulu.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.config import CACHE_TTL
from app.config_routing import ROUTING_POLICY
from app.exceptions import OutOfCoverageError
from app.services import watchlist_metrics as M
from app.services.watchlist import SERIES_CONCURRENCY

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "watchlist_metrics"


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def fixture(symbol: str) -> dict[str, Any]:
    name = f"metrics_{symbol.replace('.', '_')}.json"
    payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    assert payload["symbol"] == symbol
    return payload


def row_of(symbol: str) -> dict[str, Any]:
    """La ligne construite depuis la fixture, comme la route la construit."""
    data = fixture(symbol)
    quote = ("yfinance", data["quote"]) if data["quote_error"] is None else ("none", None)
    if data["volatility_error"] == "OutOfCoverageError":
        volatility = ("insufficient_history", None)
    elif data["volatility_error"] is not None:
        volatility = ("none", None)
    else:
        volatility = ("yfinance", data["volatility"])
    return M.build_row(symbol, quote, volatility)


class _FakeYFinance:
    """Double de TRANSPORT : rend les blobs RÉELS, compte les appels."""

    def __init__(self, symbols: list[str]) -> None:
        self.calls: list[str] = []
        self.blobs = {s: fixture(s)["quote"] for s in symbols}

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        self.calls.append(symbol)
        if symbol not in self.blobs:
            from app.exceptions import TickerNotFoundError

            raise TickerNotFoundError()
        return self.blobs[symbol]


class _FakeRisk:
    """Double de TRANSPORT : rend les payloads de volatilité RÉELS."""

    def __init__(self, symbols: list[str]) -> None:
        self.calls: list[str] = []
        self.payloads = {}
        self.errors = {}
        for s in symbols:
            data = fixture(s)
            if data["volatility_error"]:
                self.errors[s] = data["volatility_error"]
            else:
                self.payloads[s] = data["volatility"]

    async def compute_ticker_volatility(self, symbol: str) -> dict[str, Any]:
        self.calls.append(symbol)
        error = self.errors.get(symbol)
        if error == "OutOfCoverageError":
            raise OutOfCoverageError(symbol, "436 séances exploitables, 1000 requises")
        if error:
            from app.exceptions import TickerNotFoundError

            raise TickerNotFoundError()
        return self.payloads[symbol]


# ---------------------------------------------------------------------------
# Les trois colonnes sur un titre complet
# ---------------------------------------------------------------------------


def test_a_complete_ticker_serves_the_three_columns():
    """EOG : PER, rendement et volatilité, plus la devise que la PR 1 n'avait pas."""
    row = row_of("EOG")

    assert row["symbol"] == "EOG"
    assert row["pe_ratio"] == pytest.approx(11.467704)
    assert row["dividend_yield_pct"] == pytest.approx(2.77)
    assert row["volatility_annualized_pct"] == pytest.approx(28.333941264383807)
    assert row["volatility_daily_pct"] == pytest.approx(1.7848704739961698)
    assert row["volatility_as_of"] == "2026-09-11"
    assert row["volatility_sessions_used"] == 1254

    # Aucune raison sur une ligne complète.
    assert row["pe_ratio_unavailable_reason"] is None
    assert row["dividend_yield_unavailable_reason"] is None
    assert row["volatility_unavailable_reason"] is None
    assert row["quote_source"] == "yfinance"
    assert row["volatility_source"] == "yfinance"


def test_the_currency_lifts_the_limit_the_free_columns_left_open():
    """La PR 1 ne servait AUCUNE devise ; le même blob que le PER la rend.

    C'est ce qui permettra au front d'écrire « 147,36 $ » là où il écrivait un
    nombre nu. Mesuré sur les deux places : EOG en USD, AIXA.DE en EUR.
    """
    assert row_of("EOG")["currency"] == "USD"
    assert row_of("AIXA.DE")["currency"] == "EUR"
    # Même sur une ligne dont la volatilité manque, la devise est servie.
    assert row_of("TTAN")["currency"] == "USD"


def test_the_dividend_yield_is_already_a_percentage():
    """`dividendYield` arrive en POURCENTAGE chez yfinance — pas en fraction.

    Le multiplier par 100 « pour convertir » donnerait 277 % sur EOG. Le test
    verrouille l'ordre de grandeur sur deux titres réels que tout écart de
    facteur 100 ferait sortir.
    """
    assert 1 < row_of("EOG")["dividend_yield_pct"] < 10
    assert 0 < row_of("AIXA.DE")["dividend_yield_pct"] < 1


# ---------------------------------------------------------------------------
# `null` ≠ 0, dans les deux sens
# ---------------------------------------------------------------------------


def test_a_field_the_source_does_not_carry_serves_null_and_never_zero():
    """CRWD au 2026-09-13 : pas de `dividendYield` dans le blob. `null`, pas `0.0`.

    Le dépôt n'écrit pas le zéro à la place de la source. Et la raison distingue
    les deux causes possibles de l'absence.
    """
    row = row_of("CRWD")

    assert row["dividend_yield_pct"] is None
    assert row["dividend_yield_pct"] != 0
    assert row["dividend_yield_unavailable_reason"] == M.REASON_NOT_PUBLISHED
    # Et le reste de la ligne est servi : une colonne absente n'en emporte pas
    # d'autre.
    assert row["pe_ratio"] == pytest.approx(5168.5005)
    assert row["volatility_annualized_pct"] == pytest.approx(63.32067304692059)


def test_a_zero_would_be_kept_as_a_measurement():
    """Le pendant : un 0 servi par la source RESTE un 0.

    D82-0 (`docs/phase0/rendement-zero.md`) : le 2026-12-01 la source rend 0.0
    pour 9 titres sur 22, tous sans versement sur douze mois. `if not value` en
    aurait fait une absence.
    """
    metrics = M.build_quote_metrics(
        {"trailingPE": 0.0, "dividendYield": 0.0, "currency": "USD"}, "yfinance"
    )

    assert metrics["pe_ratio"] == 0.0
    assert metrics["dividend_yield_pct"] == 0.0
    assert metrics["pe_ratio_unavailable_reason"] is None
    assert metrics["dividend_yield_unavailable_reason"] is None


def test_a_boolean_never_becomes_a_number():
    """`isinstance(True, int)` vaut `True` en Python : un booléen glissé par une
    source deviendrait un PER de 1,0 si on ne l'écartait pas explicitement.
    """
    metrics = M.build_quote_metrics(
        {"trailingPE": True, "dividendYield": False, "currency": "USD"}, "yfinance"
    )

    assert metrics["pe_ratio"] is None
    assert metrics["dividend_yield_pct"] is None


# ---------------------------------------------------------------------------
# R21-1 : l'état de séance, lu dans le MEME relevé de cotation
# ---------------------------------------------------------------------------


def test_the_session_state_is_served_raw_with_its_instant():
    """EOG et AIXA.DE : la valeur brute de `marketState`, jamais traduite.

    Les fixtures portent ce que Yahoo a servi (`POST` sur une place US,
    `POSTPOST` sur XETR) : `docs/phase0/cotation-watchlist.md` §5.5 en a relevé
    quatre sortes sur 16 titres, dont `PREPRE`. Aucun « ouvert / fermé » : le
    code ne sait pas ce que veut dire `POSTPOST`, et le dire serait inventer.
    """
    eog = row_of("EOG")
    assert eog["market_state"] == "POST"
    assert row_of("AIXA.DE")["market_state"] == "POSTPOST"
    assert eog["market_state_unavailable_reason"] is None
    assert eog["market_state_at_unavailable_reason"] is None
    # L'instant est `regularMarketTime`, un epoch UTC, servi en ISO-8601 UTC.
    assert eog["market_state_at"] == "2026-11-16T20:59:59+00:00"
    assert row_of("AIXA.DE")["market_state_at"] == "2026-11-16T16:35:52+00:00"


def test_a_source_answering_without_the_state_names_the_absence():
    """SBBP : le relevé a répondu, sans `marketState` ni `regularMarketTime`.

    `not_published`, comme le PER et le rendement voisins — et pas
    `source_unavailable`, qui voudrait dire « réessayer ». La valeur reste
    `null`, jamais une chaîne par défaut.
    """
    row = row_of("SBBP")
    assert row["market_state"] is None
    assert row["market_state_at"] is None
    assert row["market_state_unavailable_reason"] == M.REASON_NOT_PUBLISHED
    assert row["market_state_at_unavailable_reason"] == M.REASON_NOT_PUBLISHED


def test_a_silent_quote_source_says_so_for_the_state_too():
    metrics = M.build_quote_metrics(None, "none")
    assert metrics["market_state"] is None
    assert metrics["market_state_at"] is None
    assert metrics["market_state_unavailable_reason"] == M.REASON_SOURCE_SILENT
    assert metrics["market_state_at_unavailable_reason"] == M.REASON_SOURCE_SILENT


def test_a_state_without_its_instant_keeps_the_state_and_names_the_gap():
    """Un état sans heure ne se jette pas : il se sert, avec la raison de l'heure."""
    metrics = M.build_quote_metrics({"marketState": "REGULAR"}, "yfinance")
    assert metrics["market_state"] == "REGULAR"
    assert metrics["market_state_unavailable_reason"] is None
    assert metrics["market_state_at"] is None
    assert metrics["market_state_at_unavailable_reason"] == M.REASON_NOT_PUBLISHED


@pytest.mark.parametrize("bad", [0, -5, True, "", "abc", float("nan")])
def test_an_unreadable_instant_is_null_and_never_1970(bad):
    """`0` vaut 1970-01-01 : un instant illisible est une absence, pas une date."""
    metrics = M.build_quote_metrics(
        {"marketState": "POST", "regularMarketTime": bad}, "yfinance"
    )
    assert metrics["market_state_at"] is None
    assert metrics["market_state_at_unavailable_reason"] == M.REASON_NOT_PUBLISHED


@pytest.mark.parametrize("bad", ["", None, 3, True])
def test_a_state_that_is_not_a_string_is_an_absence(bad):
    metrics = M.build_quote_metrics({"marketState": bad}, "yfinance")
    assert metrics["market_state"] is None
    assert metrics["market_state_unavailable_reason"] == M.REASON_NOT_PUBLISHED


# ---------------------------------------------------------------------------
# Historique trop court — le cas TTAN
# ---------------------------------------------------------------------------


def test_a_short_history_nulls_only_the_volatility():
    """TTAN : 436 séances contre 1 000. La volatilité tombe, le reste vit.

    `ticker_volatility_payload` LÈVE `OutOfCoverageError` dans ce cas — c'est
    juste pour un endpoint mono-ticker, où un corps vide serait un 200 qui ne
    sert rien. Ici les autres lignes ont quelque chose à dire, donc l'exception
    devient une RAISON.
    """
    row = row_of("TTAN")

    assert row["volatility_annualized_pct"] is None
    assert row["volatility_unavailable_reason"] == M.REASON_INSUFFICIENT_HISTORY
    assert row["volatility_source"] == "none"
    # La cotation, elle, a répondu : la devise est servie.
    assert row["currency"] == "USD"
    assert row["quote_source"] == "yfinance"


def test_a_short_history_is_not_a_silent_source():
    """Les deux absences ne se confondent pas, et n'appellent pas la même chose.

    `insufficient_history` ne se retentera pas avant des années de cotation ;
    `source_unavailable` se retentera demain. Les servir sous la même raison
    ferait re-sonder tous les jours un titre qui ne rendra jamais rien.
    """
    assert row_of("TTAN")["volatility_unavailable_reason"] == "insufficient_history"
    assert row_of("SBBP")["volatility_unavailable_reason"] == "source_unavailable"


# ---------------------------------------------------------------------------
# Source muette — la ligne reste, la forme ne change pas
# ---------------------------------------------------------------------------


def test_a_silent_source_keeps_the_row_and_the_shape():
    """SBBP : rien nulle part, et la ligne porte quand même les douze clés."""
    row = row_of("SBBP")

    assert row["symbol"] == "SBBP"
    assert set(row) == {"symbol", *M.empty_metrics()}
    for field in (
        "currency",
        "pe_ratio",
        "dividend_yield_pct",
        "volatility_annualized_pct",
        "volatility_daily_pct",
        "volatility_as_of",
        "volatility_sessions_used",
    ):
        assert row[field] is None, field
    assert row["quote_source"] == "yfinance"  # la source a répondu, à vide
    assert row["volatility_source"] == "none"


def test_the_shape_never_varies_across_rows():
    """Les six lignes portent EXACTEMENT les mêmes clés.

    C'est l'invariant de la PR 1, repris ici : une clé absente et une valeur
    absente ne disent pas la même chose, et une seule des deux doit exister.
    """
    shapes = {
        frozenset(row_of(s))
        for s in ("EOG", "AIXA.DE", "CRWD", "TTAN", "BCTXL", "SBBP")
    }

    assert len(shapes) == 1


def test_a_dead_quote_source_still_serves_the_row():
    """Blob absent : les deux raisons disent `source_unavailable`."""
    row = M.build_row("ZZZZ", ("none", None), ("none", None))

    assert row["pe_ratio_unavailable_reason"] == M.REASON_SOURCE_SILENT
    assert row["dividend_yield_unavailable_reason"] == M.REASON_SOURCE_SILENT
    assert row["volatility_unavailable_reason"] == M.REASON_SOURCE_SILENT


# ---------------------------------------------------------------------------
# Le chargement : un appel par titre et par panier, jamais de levée
# ---------------------------------------------------------------------------


def test_one_call_per_ticker_and_per_basket():
    """Deux paniers, un appel chacun par titre. Pas un de plus."""
    symbols = ["EOG", "CRWD", "TTAN"]
    yf, risk = _FakeYFinance(symbols), _FakeRisk(symbols)

    out = run(M.load_metrics(yf, risk, symbols))

    assert sorted(yf.calls) == ["CRWD", "EOG", "TTAN"]
    assert sorted(risk.calls) == ["CRWD", "EOG", "TTAN"]
    assert set(out) == {"EOG", "CRWD", "TTAN"}


def test_a_duplicate_symbol_is_fetched_once():
    yf, risk = _FakeYFinance(["EOG"]), _FakeRisk(["EOG"])

    run(M.load_metrics(yf, risk, ["EOG", "EOG", "EOG"]))

    assert yf.calls == ["EOG"]
    assert risk.calls == ["EOG"]


def test_a_silent_ticker_does_not_take_the_page_down():
    """Un titre muet sort avec ses nulls ; les autres sont servis normalement."""
    symbols = ["EOG", "SBBP"]
    yf, risk = _FakeYFinance(symbols), _FakeRisk(symbols)

    out = run(M.load_metrics(yf, risk, symbols))

    assert set(out) == {"EOG", "SBBP"}
    assert out["EOG"]["volatility_annualized_pct"] is not None
    assert out["SBBP"]["volatility_annualized_pct"] is None


def test_missing_services_do_not_raise():
    """Ni cotation ni risque — l'app démarrée sans lifespan. Douze nulls."""
    out = run(M.load_metrics(None, None, ["EOG"]))

    assert out["EOG"]["quote_source"] == "none"
    assert out["EOG"]["volatility_source"] == "none"
    assert out["EOG"]["volatility_unavailable_reason"] == M.REASON_SOURCE_SILENT


def test_an_incomplete_double_does_not_raise():
    """La promesse « ne lève jamais » ne dépend pas du type de l'appelant."""
    out = run(M.load_metrics(object(), object(), ["EOG"]))

    assert out["EOG"]["pe_ratio"] is None
    assert out["EOG"]["volatility_annualized_pct"] is None


# ---------------------------------------------------------------------------
# TTL, clés de cache, limiteur
# ---------------------------------------------------------------------------


def test_no_ttl_and_no_cache_key_are_declared_here():
    """Ce module ne pose NI clé NI TTL : il délègue aux deux qui en ont déjà.

    Superposer une seconde clé créerait deux durées de vie pour une seule
    donnée. Le test verrouille les deux TTL délégués et la forme des deux clés.
    """
    from app.cache import Cache
    from app.services.risk import build_ticker_volatility_cache_key

    from datetime import date

    # Le PER et le rendement voyagent sous la clé de COTATION, 60 s — jamais
    # sous `profile`, dont les 7 jours ont déjà servi un prix périmé six jours.
    assert CACHE_TTL["quote"] == 60
    assert Cache.build_key("yfinance", "quote", "EOG") == "yfinance:QUOTE:EOG"

    # La volatilité sous une clé qui porte `as_of` : une séance nouvelle produit
    # une clé neuve, donc le TTL n'est pas le mécanisme d'invalidation.
    assert CACHE_TTL["risk"] == 604800
    key = build_ticker_volatility_cache_key("EOG", date(2026, 9, 11))
    assert key.endswith(":EOG:2026-09-11")

    source = Path(M.__file__).read_text(encoding="utf-8")
    assert "CACHE_TTL" not in source
    assert "build_key" not in source


def test_the_fan_out_is_bounded_by_the_same_constant_as_the_free_columns():
    """Une seule borne pour les deux chemins : ils ne peuvent pas dériver.

    C'est une borne de CONCURRENCE, pas un limiteur de débit — yfinance n'en a
    pas dans ce dépôt, seul SEC EDGAR en a un, et `rate_limiter.py` explique
    pourquoi les deux ne sont pas la même chose.
    """
    assert SERIES_CONCURRENCY == 8
    source = Path(M.__file__).read_text(encoding="utf-8")
    assert "Semaphore(SERIES_CONCURRENCY)" in source


def test_the_metrics_are_routed_to_yfinance_alone():
    """Politique déclarée, et FMP en est absent — même budget de 250/jour."""
    assert ROUTING_POLICY["watchlist_metrics"] == ["yfinance"]
    assert "fmp" not in ROUTING_POLICY["watchlist_metrics"]


# ---------------------------------------------------------------------------
# L'enveloppe
# ---------------------------------------------------------------------------


def test_an_empty_watchlist_is_an_empty_list_and_not_an_error():
    payload = M.build_payload([], total=0)

    assert payload["items"] == []
    assert payload["count"] == 0
    assert payload["total"] == 0
    assert payload["shape_version"] == M.METRICS_SHAPE_VERSION


def test_the_envelope_names_what_the_numbers_are():
    payload = M.build_payload([row_of("EOG")])

    assert payload["count"] == payload["total"] == 1
    assert "60 s" in payload["note"]
    assert "DÉJÀ en pourcentage" in payload["note"]
    assert "`null` n'est jamais 0" in payload["note"]


def test_truncation_is_visible_from_the_response():
    payload = M.build_payload([row_of("EOG")], total=42)

    assert payload["count"] == 1
    assert payload["total"] == 42


# ---------------------------------------------------------------------------
# D96 : un PER vide sur une société en perte le dit
# ---------------------------------------------------------------------------

GEL_D96 = Path(__file__).resolve().parents[1] / "docs/phase0/suivis-pe-perte.json"


def quote_of(symbol: str) -> dict[str, Any]:
    """Les champs RÉELS du relevé, clés absentes retirées comme chez Yahoo."""
    rows = json.loads(GEL_D96.read_text(encoding="utf-8"))["rows"]
    row = next(r for r in rows if r["symbol"] == symbol)
    return {
        key: value
        for key, value in row.items()
        if key not in ("symbol", "group", "absent_keys") and key not in row["absent_keys"]
    }


@pytest.mark.parametrize("symbol", ["TTAN", "NAVN", "ARDX", "BGL", "OLMA"])
def test_a_missing_pe_with_a_negative_eps_names_the_loss(symbol):
    """`BGL` et `OLMA` sont à une marge de 0 (aucun revenu) : le BPA tranche."""
    metrics = M.build_quote_metrics(quote_of(symbol), "yfinance")

    assert metrics["pe_ratio"] is None
    assert metrics["pe_ratio_unavailable_reason"] == "non_positive_earnings"


def test_a_zero_eps_leaves_the_ratio_undefined():
    metrics = M.build_quote_metrics({"trailingEps": 0.0}, "yfinance")

    assert metrics["pe_ratio_unavailable_reason"] == "non_positive_earnings"


@pytest.mark.parametrize(
    "info",
    [
        {"currency": "USD"},
        {"trailingEps": None, "profitMargins": -0.4},
        {"trailingEps": 2.5, "profitMargins": -0.4},
        {"trailingEps": False},
    ],
)
def test_without_an_established_loss_the_reason_stays_not_published(info):
    metrics = M.build_quote_metrics(info, "yfinance")

    assert metrics["pe_ratio_unavailable_reason"] == M.REASON_NOT_PUBLISHED


def test_a_served_pe_keeps_its_value_and_no_reason():
    metrics = M.build_quote_metrics(quote_of("EOG"), "yfinance")

    assert metrics["pe_ratio"] == pytest.approx(quote_of("EOG")["trailingPE"])
    assert metrics["pe_ratio_unavailable_reason"] is None


def test_the_loss_says_nothing_about_the_dividend_column():
    metrics = M.build_quote_metrics({"trailingEps": -1.39}, "yfinance")

    assert metrics["dividend_yield_unavailable_reason"] == M.REASON_NOT_PUBLISHED


def test_the_shape_version_moved_with_the_new_reason():
    payload = M.build_payload([], total=0)

    assert payload["shape_version"] == "v4"
    assert "non_positive_earnings" in payload["note"]
    # D264 : la garde de devise entre dans la forme et dans la note.
    assert "quote_and_financial_currency_differ" in payload["note"]
