"""Les six colonnes de la watchlist — hors réseau, sur fixtures RÉELLES.

Aucun mock, aucune série synthétique, aucune série tronquée à la main : les
fixtures de `tests/fixtures/watchlist/` sont les séries que yfinance a
réellement servies le 2026-09-13, extraites par
`python -m scripts.extract_watchlist_fixtures`.

**Les cas de bord sont des titres qui existent.** Il aurait été plus simple de
couper une série complète pour fabriquer une « fenêtre courte » ; ç'aurait été
une fenêtre courte inventée, et elle n'aurait rien dit de ce que la source rend
réellement sur une ligne récente. Les six symboles ont été trouvés en balayant
60 tirages au hasard de `universe` :

| symbole   | séances | amplitude | ce qu'il exerce                          |
|-----------|--------:|----------:|------------------------------------------|
| `EOG`     |     251 |     364 j | la fenêtre pleine                        |
| `AIXA.DE` |     253 |     365 j | une place non US, 2 séances de plus      |
| `TTAN`    |     251 |     364 j | **`position_in_52w_pct == 0.0`** mesuré  |
| `BHAV`    |     103 |     148 j | fenêtre courte : 1 an et 52 s. à `null`  |
| `FTRK`    |      40 |      56 j | **`change_1d_pct == 0.0`** mesuré        |
| `BCTXL`   |       1 |       0 j | une séance : variation du jour à `null`  |

Les nombres attendus ci-dessous ont été MESURÉS sur ces fixtures. Les
ré-extraire les fera bouger, et c'est voulu : une fixture qui bouge doit se
voir, pas être rattrapée par une tolérance.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.config import CACHE_TTL
from app.config_routing import ROUTING_POLICY
from app.services import watchlist as W

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "watchlist"


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def rows_of(symbol: str) -> list[dict[str, Any]]:
    name = f"closes_{symbol.replace('.', '_')}.json"
    payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    assert payload["symbol"] == symbol
    # La fixture DIT sous quel réglage elle a été extraite. Sans cette
    # assertion, ré-extraire avec `auto_adjust=True` changerait tous les
    # nombres sous les mêmes noms de fichiers, et les tests échoueraient sans
    # dire pourquoi.
    assert payload["auto_adjust"] is False
    assert payload["period"] == W.SERIES_PERIOD
    return payload["rows"]


def metrics_of(symbol: str) -> dict[str, Any]:
    return W.build_metrics(W.parse_closes(rows_of(symbol)))


def coverage_of(symbol: str) -> dict[str, Any]:
    return W.build_coverage(W.parse_closes(rows_of(symbol)))


# ---------------------------------------------------------------------------
# La fenêtre pleine : les six colonnes sont servies
# ---------------------------------------------------------------------------


def test_a_full_window_serves_all_six_columns():
    """EOG, 251 séances sur 364 jours. Aucune colonne ne manque."""
    m = metrics_of("EOG")
    c = coverage_of("EOG")

    assert c["sessions"] == 251
    assert c["span_days"] == 364
    assert c["covers_one_year"] is True

    assert m["last_close"] == pytest.approx(147.36000061035156)
    assert m["last_close_date"] == "2026-09-11"
    assert m["previous_close"] == pytest.approx(147.4600067138672)
    assert m["previous_close_date"] == "2026-09-10"
    assert m["change_1d_pct"] == pytest.approx(-0.06781913668950104)
    assert m["change_1mo_pct"] == pytest.approx(2.948163503351465)
    assert m["change_1mo_base_date"] == "2026-08-12"
    assert m["change_1y_pct"] == pytest.approx(24.712251221439168)
    assert m["change_1y_base_date"] == "2025-09-12"
    assert m["high_52w"] == pytest.approx(153.0500030517578)
    assert m["low_52w"] == pytest.approx(101.77999877929688)
    assert m["position_in_52w_pct"] == pytest.approx(88.90188810757996)


def test_the_close_never_travels_without_its_date():
    """Toute clôture servie porte sa date, sur les six fixtures.

    C'est l'arbitrage qui rend la colonne honnête sous un cache de 24 h : la
    watchlist ne sert pas un prix, elle sert une CLÔTURE, et l'âge de la donnée
    doit être lisible sans le déduire.
    """
    for symbol in ("EOG", "AIXA_DE", "TTAN", "BHAV", "FTRK", "BCTXL"):
        m = metrics_of(symbol.replace("AIXA_DE", "AIXA.DE"))
        assert (m["last_close"] is None) == (m["last_close_date"] is None)
        assert (m["previous_close"] is None) == (m["previous_close_date"] is None)
        assert (m["change_1mo_pct"] is None) == (m["change_1mo_base_date"] is None)
        assert (m["change_1y_pct"] is None) == (m["change_1y_base_date"] is None)


def test_a_non_us_venue_has_its_own_session_count():
    """AIXA.DE : 253 séances là où les lignes US en ont 251.

    C'est la raison pour laquelle les deux règles de couverture comptent en
    JOURS et non en séances — une borne à « 22 séances » ne recouvrirait pas la
    même durée sur XETR et sur XNAS.
    """
    us, xetr = coverage_of("EOG"), coverage_of("AIXA.DE")

    assert us["sessions"] == 251
    assert xetr["sessions"] == 253
    assert us["covers_one_year"] is True
    assert xetr["covers_one_year"] is True
    assert metrics_of("AIXA.DE")["change_1y_pct"] == pytest.approx(209.73598407584197)


# ---------------------------------------------------------------------------
# `null` ≠ 0, dans les DEUX sens, sur des cas mesurés
# ---------------------------------------------------------------------------


def test_zero_is_a_measurement_on_the_52_week_band():
    """TTAN clôture le 2026-09-11 SUR son plus bas de 52 semaines.

    `position_in_52w_pct` vaut donc **0.0**, et ce zéro est un fait : le titre
    est au plancher de sa bande. Le servir à `null` perdrait l'information la
    plus forte de la colonne.
    """
    m = metrics_of("TTAN")

    assert m["position_in_52w_pct"] == 0.0
    assert m["position_in_52w_pct"] is not None
    assert m["low_52w"] == m["last_close"] == pytest.approx(54.68000030517578)
    assert m["high_52w"] == pytest.approx(117.25)


def test_zero_is_a_measurement_on_the_day_change():
    """FTRK clôture deux séances de suite au même cours. `change_1d_pct` = 0.0.

    Séance réellement plate, mesurée. C'est le pendant exact du test suivant :
    ici `0.0` affirme « pas de variation », là-bas `null` dit « on ne sait
    pas ». Les confondre ferait afficher « stable » sur un titre dont on n'a
    qu'une séance.
    """
    m = metrics_of("FTRK")

    assert m["change_1d_pct"] == 0.0
    assert m["change_1d_pct"] is not None
    assert m["previous_close"] == m["last_close"]


def test_a_single_session_yields_null_and_never_zero():
    """BCTXL n'a qu'UNE séance. Tout ce qui demande une base sort à `null`.

    C'est le raccourci de `markets_enrichment.build_enriched_quote` — `prev =
    closes[-2] if len(closes) >= 2 else last` — qui aurait servi `0.0` ici, et
    la raison pour laquelle ce module ne le réutilise pas.
    """
    m = metrics_of("BCTXL")
    c = coverage_of("BCTXL")

    assert c["sessions"] == 1
    assert c["span_days"] == 0

    # Ce qui existe : la clôture et sa date.
    assert m["last_close"] == pytest.approx(0.8799999952316284)
    assert m["last_close_date"] == "2026-09-11"

    # Tout le reste est `null`, et aucune de ces valeurs n'est `0`.
    for field in (
        "previous_close",
        "previous_close_date",
        "change_1d_pct",
        "change_1mo_pct",
        "change_1y_pct",
        "high_52w",
        "low_52w",
        "position_in_52w_pct",
    ):
        assert m[field] is None, field


def test_a_silent_source_keeps_the_shape_and_names_its_reason():
    """Aucune séance : les douze champs existent, tous à `null`.

    Mesuré le 2026-09-13 : **12 symboles sur 60** tirés de l'univers ne rendent
    aucune séance (`SBBP`, `CATM`…). Une forme de payload différente pour ces
    lignes obligerait le front à distinguer « clé absente » de « valeur nulle »,
    qui ne veulent pas dire la même chose.
    """
    m = W.build_metrics([])

    assert set(m) == set(W.empty_metrics())
    assert all(value is None for value in m.values())

    row = W.build_row({"symbol": "SBBP"}, None, "none", [])
    assert row["unavailable_reason"] == W.REASON_NO_PRICE_SERIES
    assert row["source"] == "none"
    assert row["coverage"]["sessions"] == 0
    assert row["in_universe"] is False


# ---------------------------------------------------------------------------
# La fenêtre courte : les colonnes disponibles sont servies, les autres `null`
# ---------------------------------------------------------------------------


def test_a_short_window_serves_what_it_has_and_nulls_the_rest():
    """BHAV : 103 séances sur 148 jours.

    Le jour et le mois sont servis — leurs bases existent. L'année et la bande
    de 52 semaines sont `null` : un plus-haut calculé sur cinq mois n'est pas
    un plus-haut de 52 semaines, et le servir sous ce nom serait un mensonge
    que rien dans le payload ne signalerait.
    """
    m = metrics_of("BHAV")
    c = coverage_of("BHAV")

    assert c["sessions"] == 103
    assert c["span_days"] == 148
    assert c["covers_one_year"] is False

    assert m["last_close"] == pytest.approx(10.029999732971191)
    assert m["change_1d_pct"] == pytest.approx(0.09979316118465761)
    assert m["change_1mo_pct"] == pytest.approx(0.29999732971191406)
    assert m["change_1mo_base_date"] == "2026-08-12"

    assert m["change_1y_pct"] is None
    assert m["change_1y_base_date"] is None
    assert m["high_52w"] is None
    assert m["low_52w"] is None
    assert m["position_in_52w_pct"] is None


def test_forty_sessions_still_serve_the_month():
    """FTRK : 40 séances sur 56 jours, et le mois reste calculable.

    La borne du mois n'est pas un compte de séances mais une DATE : il existe
    une séance à `dernière − 30 jours` ou avant, donc la colonne existe. Le
    titre a perdu 78,6 % sur la période, et c'est une mesure, pas un artefact
    de fenêtre tronquée.
    """
    m = metrics_of("FTRK")
    c = coverage_of("FTRK")

    assert c["sessions"] == 40
    assert c["covers_one_year"] is False
    assert m["change_1mo_pct"] == pytest.approx(-78.63950115593444)
    assert m["change_1mo_base_date"] == "2026-08-12"
    assert m["change_1y_pct"] is None


def test_the_payload_names_the_rule_that_nulled_a_column():
    """Un `null` doit être relisible depuis la réponse, pas deviné.

    `coverage` porte l'amplitude mesurée ET le seuil appliqué. 148 jours contre
    350 requis : le lecteur retrouve seul pourquoi `change_1y_pct` est `null`.
    """
    c = coverage_of("BHAV")

    assert c["span_days"] == 148
    assert c["min_span_days_for_one_year"] == W.MIN_SPAN_DAYS_FOR_ONE_YEAR == 350
    assert c["month_lookback_days"] == W.MONTH_LOOKBACK_DAYS == 30
    assert c["span_days"] < c["min_span_days_for_one_year"]


def test_the_one_year_threshold_separates_the_two_measured_groups():
    """350 jours sépare les fenêtres pleines des incomplètes, sur les mesures.

    Pleines : 364, 365 (et 359 pour STUB, coté 5 jours après le bord).
    Incomplètes : 291 au plus. Le seuil doit tomber entre les deux, et sa
    justification est dans le commentaire de la constante — pas dans une
    convention.
    """
    assert coverage_of("EOG")["span_days"] == 364
    assert coverage_of("AIXA.DE")["span_days"] == 365
    assert coverage_of("BHAV")["span_days"] == 148

    assert 291 < W.MIN_SPAN_DAYS_FOR_ONE_YEAR < 359


# ---------------------------------------------------------------------------
# Les fonctions pures, sur leurs cas limites
# ---------------------------------------------------------------------------


def test_a_zero_base_yields_null_and_not_a_division():
    """Une variation depuis un prix de zéro n'existe pas ; elle ne vaut pas 0."""
    assert W.pct_change(0.0, 10.0) is None
    assert W.pct_change(None, 10.0) is None
    assert W.pct_change(10.0, None) is None
    # Et une base non nulle rend bien un zéro quand rien n'a bougé.
    assert W.pct_change(10.0, 10.0) == 0.0


def test_the_month_base_is_looked_up_backwards_only():
    """Jamais une base POSTÉRIEURE à la date visée.

    Invariant de la PR #40, repris par `portfolio_history` et
    `portfolio_benchmark` : un point ne peut pas être calculé depuis une donnée
    qui lui est postérieure. Vérifié sur la série réelle d'EOG — le 2026-08-12
    est bien ≤ 2026-09-11 − 30 jours.
    """
    from datetime import date, timedelta

    closes = W.parse_closes(rows_of("EOG"))
    last_date = closes[-1][0]
    target = last_date - timedelta(days=W.MONTH_LOOKBACK_DAYS)
    found = W.close_at_or_before(closes[:-1], target)

    assert found is not None
    assert found[0] <= target
    assert found[0] == date(2026, 8, 12)

    # Avant la première séance, il n'y a rien à trouver — et surtout pas la
    # première séance elle-même, qui lui est postérieure.
    assert W.close_at_or_before(closes, closes[0][0] - timedelta(days=1)) is None


def test_nan_closes_are_rejected_not_carried():
    """Un `NaN` n'est pas une clôture. yfinance en rend sur la séance du jour
    des places européennes, mesuré sur AIXA.DE et ISDW.L — le laisser entrer
    contaminerait `max`, `min` et toute variation qui le touche.
    """
    rows = [
        {"Date": "2026-09-10T00:00:00-04:00", "Close": 10.0},
        {"Date": "2026-09-11T00:00:00-04:00", "Close": float("nan")},
    ]
    closes = W.parse_closes(rows)

    assert len(closes) == 1
    assert closes[0][1] == 10.0
    # La dernière clôture est donc celle du 10, pas un `NaN` daté du 11.
    assert W.build_metrics(closes)["last_close_date"] == "2026-09-10"


# ---------------------------------------------------------------------------
# Le contrat de chargement : une série par titre, sous la bonne clé et le bon TTL
# ---------------------------------------------------------------------------


class _RecordingYFinance:
    """Double de transport : rend les fixtures RÉELLES, enregistre les appels.

    Ce n'est pas un mock de la donnée — les séries rendues sont celles que la
    source a servies. Seul le transport est remplacé, pour que le test ne
    dépende pas du réseau.
    """

    def __init__(self, series: dict[str, list[dict[str, Any]]]) -> None:
        self.series = series
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def get_history(self, symbol: str, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append((symbol, kwargs))
        if symbol not in self.series:
            from app.exceptions import TickerNotFoundError

            raise TickerNotFoundError()
        return self.series[symbol]


def test_one_network_call_per_symbol_with_the_measured_window():
    """Un appel par titre, `period="1y"`, et la série NON ajustée des dividendes.

    Les trois arguments sont le chiffrage de la Phase 0 : 0,44 s pour 25 titres
    tient parce que c'est `history(1y)` et rien d'autre. Et `auto_adjust=False`
    est ce qui fait que `last_close` est la clôture réellement cotée — la série
    ajustée passe sous les prix payés (RIO à 88,88 contre 93,37).
    """
    fake = _RecordingYFinance({"EOG": rows_of("EOG"), "TTAN": rows_of("TTAN")})

    out = run(W.load_series(fake, ["EOG", "TTAN"]))

    assert len(fake.calls) == 2
    assert {symbol for symbol, _ in fake.calls} == {"EOG", "TTAN"}
    for _, kwargs in fake.calls:
        assert kwargs["period"] == W.SERIES_PERIOD == "1y"
        assert kwargs["interval"] == W.SERIES_INTERVAL == "1d"
        assert kwargs["auto_adjust"] is False
    assert out["EOG"][0] == "yfinance"
    assert out["TTAN"][0] == "yfinance"


def test_a_duplicate_symbol_is_fetched_once():
    """Le même titre deux fois dans la liste ne coûte pas deux appels."""
    fake = _RecordingYFinance({"EOG": rows_of("EOG")})

    run(W.load_series(fake, ["EOG", "EOG", "EOG"]))

    assert len(fake.calls) == 1


def test_a_silent_symbol_does_not_take_the_page_down():
    """Un titre muet sort à `("none", None)` ; les autres vivent.

    C'est le même arbitrage que `load_split_map` : une ligne qui dégrade ne
    doit pas emporter les autres. Chaque symbole demandé a une entrée — une clé
    absente et une série vide ne diraient pas la même chose.
    """
    fake = _RecordingYFinance({"EOG": rows_of("EOG")})

    out = run(W.load_series(fake, ["EOG", "SBBP"]))

    assert set(out) == {"EOG", "SBBP"}
    assert out["SBBP"] == ("none", None)
    assert out["EOG"][0] == "yfinance"

    row = W.build_row({"symbol": "SBBP"}, None, *out["SBBP"])
    assert row["unavailable_reason"] == W.REASON_NO_PRICE_SERIES
    assert row["last_close"] is None


def test_a_service_without_the_method_does_not_raise():
    """La promesse « ne lève jamais » ne dépend pas du type de l'appelant.

    `try_sources_chain` attrape ce que lève l'APPEL. Un service qui n'expose
    pas `get_history` casse ailleurs — c'est le piège constaté sur
    `load_split_map`, et la raison du `try` qui enveloppe la chaîne.
    """
    out = run(W.load_series(object(), ["EOG"]))

    assert out["EOG"] == ("none", None)


def test_no_yfinance_service_at_all_is_a_silent_source_not_a_crash():
    """`app.state.yfinance` absent (lifespan non démarré) : `("none", None)`."""
    out = run(W.load_series(None, ["EOG"]))

    assert out["EOG"] == ("none", None)


def test_the_series_ttl_and_cache_key_come_from_the_repo_and_not_from_here():
    """Ce module ne pose NI clé NI TTL : il délègue à `get_history`.

    C'est délibéré. La série est déjà cachée sous
    `yfinance:history_1y_1d_raw:{SYMBOLE}` avec le TTL `ohlcv_daily`, et poser
    une seconde clé au-dessus créerait deux durées de vie pour une seule
    donnée. Le test verrouille les deux bouts : la constante existe bien dans
    `CACHE_TTL`, et le namespace que produit `auto_adjust=False` est distinct
    de celui de la série ajustée — sans quoi les deux séries se serviraient
    l'une pour l'autre selon qui a chauffé le cache en premier.
    """
    from app.cache import Cache

    assert CACHE_TTL["ohlcv_daily"] == 86400
    assert "ttl" not in W.__dict__ and "TTL" not in W.__dict__

    adjusted = f"history_{W.SERIES_PERIOD}_{W.SERIES_INTERVAL}"
    raw = f"{adjusted}_raw"
    assert adjusted != raw
    # Le namespace reste tel quel, seules les `parts` passent en majuscules :
    # c'est le contrat de `Cache.build_key`, et l'écrire en dur ici verrouille
    # la clé que la watchlist partage avec `/ticker/{s}/ohlcv`.
    assert Cache.build_key("yfinance", raw, "EOG") == "yfinance:HISTORY_1Y_1D_RAW:EOG"


def test_the_series_is_routed_to_yfinance_alone():
    """La politique de routing existe, et elle n'appelle PAS FMP.

    Décision mesurée, cf. `app/config_routing.py` : FMP partage un budget de
    250 appels/jour et `historical-price-eod/full` rend l'historique ENTIER.
    Une watchlist de 25 titres y consommerait 10 % du budget par chargement,
    pour une fenêtre vingt fois trop longue.
    """
    assert ROUTING_POLICY["watchlist_series"] == ["yfinance"]
    assert "fmp" not in ROUTING_POLICY["watchlist_series"]


# ---------------------------------------------------------------------------
# L'enveloppe
# ---------------------------------------------------------------------------


def test_an_empty_watchlist_is_an_empty_list_and_not_an_error():
    """Une watchlist vide est l'état du premier jour, pas une absence."""
    payload = W.build_payload([], total=0)

    assert payload["items"] == []
    assert payload["count"] == 0
    assert payload["total"] == 0
    assert payload["shape_version"] == W.WATCHLIST_SHAPE_VERSION


def test_the_envelope_names_what_the_numbers_are():
    """`price_series` et `returns` sont servis, pas laissés à déduire.

    Sans eux, un lecteur prendrait des rendements de PRIX pour des rendements
    totaux. L'écart n'est pas cosmétique : c'est exactement celui qui vaut
    1,50 point annualisé sur le benchmark du portefeuille.
    """
    payload = W.build_payload([W.build_row({"symbol": "EOG"}, None, "yfinance", rows_of("EOG"))])

    assert payload["price_series"] == "close_split_adjusted_only"
    assert payload["returns"] == "price_return_excluding_dividends"
    assert payload["period"] == "1y"
    assert payload["count"] == payload["total"] == 1


def test_the_price_series_matches_portfolio_history_and_not_the_benchmark():
    """Même question, donc même série — et surtout PAS celle du benchmark.

    `portfolio_history` demande « que valait la ligne ce jour-là » et prend la
    série non ajustée des dividendes. `portfolio_benchmark` demande « qu'a
    rapporté l'argent » et prend le rendement total. La watchlist sert une
    clôture : elle est du premier côté.
    """
    from app.services import portfolio_benchmark, portfolio_history

    assert W.PRICE_SERIES == portfolio_history.PRICE_SERIES
    assert W.PRICE_SERIES != portfolio_benchmark.PRICE_SERIES


def test_truncation_is_visible_from_the_response():
    """`count` et `total` diffèrent quand le plafond a tronqué.

    Une troncature muette ferait disparaître un favori de l'écran sans que rien
    ne l'explique — exactement ce qu'on refuse à une ligne muette.
    """
    payload = W.build_payload([{"symbol": "EOG"}], total=42)

    assert payload["count"] == 1
    assert payload["total"] == 42
    assert payload["max_symbols"] == W.WATCHLIST_MAX_SYMBOLS


def test_a_row_keeps_its_universe_identity_when_it_has_one():
    """`in_universe` est un FAIT servi, pas une déduction du front."""
    known = W.build_row(
        {"symbol": "EOG", "added_at": "2026-09-13T00:00:00+00:00", "notes": None},
        {"symbol": "EOG", "name": "EOG Resources, Inc.", "mic": "XNYS", "exchange": "NYQ"},
        "yfinance",
        rows_of("EOG"),
    )
    unknown = W.build_row({"symbol": "AIXA"}, None, "yfinance", rows_of("EOG"))

    assert known["in_universe"] is True
    assert known["company"] == "EOG Resources, Inc."
    assert known["mic"] == "XNYS"

    # `AIXA` — une position réellement détenue — n'est PAS dans l'univers.
    # La ligne vit quand même, et le dit.
    assert unknown["in_universe"] is False
    assert unknown["company"] is None
    assert unknown["mic"] is None
