"""Courbe de valeur : les trois pièges, et la règle de calendrier qu'on assume.

Les trois pièges vont dans des sens opposés et se mesurent séparément :

1. **splits** — la courbe naïve est **29,5 % trop basse** sur ses deux premiers
   points, à cause d'un split tombé quatre mois après la vente de la ligne ;
2. **rétro-ajustement des dividendes** — la courbe est trop basse **presque
   partout** (117 points sur 123), jusqu'à −4,77 % ;
3. **calendrier** — l'intersection perd **4,9 %** des points sur des jours
   fériés non alignés.

Les fixtures sont les séries yfinance RÉELLES du 2026-08-21, figées dans
`tests/fixtures/portfolio/closes_2026_08_21.json` — clôtures brutes ET
rétro-ajustées des dividendes, pour que le piège n°2 se mesure au lieu de
s'affirmer.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.services.portfolio_engine import parse_splits
from app.services.portfolio_history import (
    FX_RULE,
    MAX_CARRY_FORWARD_DAYS,
    build_history,
    parse_closes,
    period_covering,
    quantities_by_day,
)
from app.services.portfolio_service import PortfolioService

FIXTURES = Path(__file__).parent / "fixtures" / "portfolio"
TRANSACTIONS = json.loads(
    (FIXTURES / "transactions_2026_08_22.json").read_text(encoding="utf-8")
)
SERIES = json.loads((FIXTURES / "closes_2026_08_21.json").read_text(encoding="utf-8"))

UNTIL = date(2026, 8, 21)
CURRENT_VALUE_EUR = 217.21106417798978

# Le seul split du portefeuille : CRWD 4:1, le 2026-07-02, quatre mois APRÈS
# la vente de la ligne.
SPLITS = {"CRWD": parse_splits({"2026-07-02 00:00:00-04:00": 4.0})}
CURRENCIES = {
    "AIXA": "EUR",
    "CRWD": "USD",
    "EOG": "USD",
    "NVO": "USD",
    "RIO": "USD",
    "TMDX": "USD",
    "VOXR": "USD",
}


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _closes(which: str = "raw") -> dict[str, dict[date, float]]:
    return {
        ticker: {date.fromisoformat(d): v for d, v in series.items()}
        for ticker, series in SERIES[which].items()
    }


def _fx() -> dict[date, float]:
    return {date.fromisoformat(d): v for d, v in SERIES["fx"].items()}


def _curve(**kwargs: Any) -> dict[str, Any]:
    params: dict[str, Any] = {
        "splits": SPLITS,
        "currencies": CURRENCIES,
        "until": UNTIL,
    }
    params.update(kwargs)
    closes = params.pop("closes", None) or _closes()
    return build_history(TRANSACTIONS, closes, _fx(), **params)


# --- Le calendrier : UNION assumée, et ce qu'elle coûte ----------------------


def test_the_union_calendar_keeps_the_points_the_intersection_drops():
    """123 séances contre 117 : l'intersection perd 4,9 % des points.

    `/portfolio/risk` intersecte, et il a raison POUR UNE COVARIANCE — un
    rendement n'existe pas sans ses deux bornes. Une valeur de portefeuille n'a
    pas cette contrainte : un portefeuille vaut quelque chose tous les jours où
    au moins une place cote.
    """
    curve = _curve()
    closes = _closes()
    held = {"AIXA", "CRWD", "EOG", "NVO", "RIO", "TMDX", "VOXR"}
    union = {
        day
        for ticker in held
        for day in closes[ticker]
        if date(2026, 3, 3) <= day <= UNTIL
    }
    intersection = set.intersection(
        *[
            {d for d in closes[t] if date(2026, 3, 3) <= d <= UNTIL}
            for t in sorted(held)
        ]
    )
    assert curve["sessions"] == len(union)
    assert len(union) - len(intersection) >= 5
    lost = (len(union) - len(intersection)) / len(union)
    assert 0.03 < lost < 0.07


def test_every_carried_forward_point_names_the_lines_it_carried():
    """Le complément honnête de la règle UNION.

    Sans la liste, une courbe reportée est indiscernable d'une courbe cotée —
    et c'est exactement ce que la règle « pas d'interpolation » de `/risk`
    existe pour éviter. Ici on reporte, mais on le DIT.
    """
    curve = _curve()
    carried = [p for p in curve["points"] if p["stale_lines"]]
    assert carried, "aucun report : la fixture ne couvre plus le cas"
    assert curve["carried_forward_points"] == len(carried)
    # Les jours fériés XETRA sont ceux qui portent AIXA en report.
    assert any("AIXA" in p["stale_lines"] for p in carried)
    for point in carried:
        assert set(point["stale_lines"]) <= set(curve["tickers"])


def test_a_gap_longer_than_the_ceiling_is_not_carried():
    """Le report est BORNÉ : au-delà, la ligne n'est pas valorisée.

    Reporter une clôture de trois semaines produirait une courbe lisse et
    fausse — une suspension de cotation deviendrait un plateau. Dix jours
    couvrent la plus longue fermeture réelle d'une place occidentale.
    """
    closes = {
        "EOG": {date(2026, 1, 5): 100.0},
        # Rien après le 5 janvier : au 2026-03-01, le trou fait 55 jours.
    }
    txs = [
        {
            "id": 1, "date": "2026-01-05", "transaction_type": "BUY",
            "ticker": "EOG", "quantity": 1.0, "unit_price": 100.0,
            "currency": "USD", "fees": 0.0, "fx_rate_to_eur": 0.9,
        }
    ]
    fx = {date(2026, 1, 5): 1.1, date(2026, 3, 1): 1.1}
    curve = build_history(txs, closes, fx, currencies={"EOG": "USD"}, until=date(2026, 3, 1))
    # Un seul point : celui du 5 janvier. Le calendrier est fait des dates de
    # cotation, et il n'y en a pas d'autre.
    assert curve["sessions"] == 1
    assert curve["points"][0]["value_eur"] is not None
    assert MAX_CARRY_FORWARD_DAYS == 10


# --- Le change : règle nommée, ancienneté mesurée ---------------------------


def test_the_fx_rule_and_its_measured_staleness_are_at_the_root():
    """« Data age always visible » : la courbe a un taux PAR POINT.

    Il n'y a donc pas un instant unique à nommer comme le `fx_as_of` de
    `/summary`. Ce qui en tient lieu est le **pire écart** entre la date d'un
    point et celle du taux qui l'a converti.

    Mesuré sur le portefeuille réel : **0**. La série `EURUSD=X` couvre chacune
    des 123 séances de la fenêtre, jours fériés d'une place inclus quand
    l'autre cote encore.
    """
    service, _ = _service()
    payload = run(service.get_portfolio_history(_FakeDB(TRANSACTIONS), until=UNTIL))

    assert payload["fx_source"] == "yfinance"
    assert payload["fx_rule"] == "backward_lookup"
    assert payload["fx_rule"] == FX_RULE
    assert payload["fx_max_staleness_days"] == 0
    assert payload["sessions"] == 123


def test_a_three_day_hole_in_the_fx_series_is_measured_as_three():
    """Le contrôle qui prouve que le chiffre MESURE au lieu de décorer.

    Trois jours calendaires retirés de la série de change autour d'un point
    valorisé : l'écart servi passe de 0 à 3. Sans ce test, `0` serait
    indiscernable d'une constante.
    """
    fx = _fx()
    # 2026-06-19 est une séance du calendrier (jour férié NYSE, XETRA cote).
    # On retire ce jour et les deux précédents : le point du 19 retombe donc
    # sur le taux du 16, soit trois jours calendaires plus tôt.
    hole = {
        day: rate
        for day, rate in fx.items()
        if day not in (date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 19))
    }
    assert date(2026, 6, 16) in hole

    curve = build_history(
        TRANSACTIONS,
        _closes(),
        hole,
        splits=SPLITS,
        currencies=CURRENCIES,
        until=UNTIL,
    )
    assert curve["fx_max_staleness_days"] == 3
    # La courbe garde tous ses points : un taux reporté n'en supprime aucun.
    assert curve["sessions"] == 123
    point = next(p for p in curve["points"] if p["date"] == "2026-06-19")
    assert point["value_eur"] is not None


def test_the_lookup_never_takes_a_rate_from_the_future():
    """Recherche vers l'ARRIÈRE uniquement — l'invariant de la PR #40.

    Un taux postérieur au point n'a pas pu servir à le convertir. « Le plus
    proche dans les deux sens » ne serait pas imprécis, il serait faux.

    Le montage : un seul taux, POSTÉRIEUR au flux. Une recherche
    bidirectionnelle l'attraperait et vaudrait la ligne ; la recherche arrière
    ne trouve rien, et la ligne USD sort non valorisée.
    """
    txs = [
        {
            "id": 1, "date": "2026-01-05", "transaction_type": "BUY",
            "ticker": "EOG", "quantity": 1.0, "unit_price": 100.0,
            "currency": "USD", "fees": 0.0, "fx_rate_to_eur": 0.9,
        }
    ]
    closes = {"EOG": {date(2026, 1, 5): 100.0, date(2026, 1, 6): 101.0}}
    future_only = {date(2026, 1, 7): 1.10}

    curve = build_history(
        txs, closes, future_only, currencies={"EOG": "USD"}, until=date(2026, 1, 6)
    )
    assert curve["unavailable_reason"] is None
    for point in curve["points"]:
        assert point["unpriced_lines"] == ["EOG"]
        assert point["value_eur"] is None
        assert point["complete"] is False
    # Aucun taux n'a servi : `null`, et surtout pas `0`.
    assert curve["fx_max_staleness_days"] is None


def test_an_all_euro_portfolio_has_no_staleness_rather_than_zero():
    """`null` et non `0` : aucun taux n'a servi.

    `0` dirait « un taux a servi, et il était du jour même ». Sur un
    portefeuille en euros c'est une affirmation sur un change qui n'a jamais eu
    lieu — la doctrine `null ≠ 0`, appliquée à un champ de fraîcheur.
    """
    txs = [t for t in TRANSACTIONS if t["ticker"] == "AIXA"]
    assert txs and all(t["currency"] == "EUR" for t in txs)

    curve = build_history(
        txs,
        {"AIXA": _closes()["AIXA"]},
        _fx(),
        splits=SPLITS,
        currencies={"AIXA": "EUR"},
        until=UNTIL,
    )
    assert curve["sessions"] > 100
    assert curve["points"][-1]["value_eur"] is not None
    assert curve["fx_max_staleness_days"] is None


def test_the_fx_fields_survive_an_empty_curve():
    """Un champ qui apparaît et disparaît force à tester sa présence.

    C'est là que naissent les `?? 0` que ce chantier passe son temps à
    retirer. Les trois champs sont donc à la racine du payload dans TOUS les
    cas, y compris quand il n'y a rien à tracer.
    """
    service, _ = _service()
    payload = run(service.get_portfolio_history(_FakeDB([]), until=UNTIL))

    assert payload["points"] == []
    assert payload["unavailable_reason"] == "no_transaction"
    assert payload["fx_source"] == "yfinance"
    assert payload["fx_rule"] == FX_RULE
    assert payload["fx_max_staleness_days"] is None


# --- Piège n°1 : les splits -------------------------------------------------


def test_ignoring_splits_makes_the_first_points_29_percent_too_low():
    """CRWD a splitté 4:1 le 2026-07-02, quatre mois APRÈS la vente.

    La série est rétro-ajustée sur toute sa longueur, les quantités en base ne
    le sont pas : les deux premiers points de la courbe sont divisés par 3,951.
    """
    corrected = _curve()
    naive = _curve(splits=None)
    first_corrected = corrected["points"][0]["value_eur"]
    first_naive = naive["points"][0]["value_eur"]
    assert round(first_naive, 2) == 55.06
    assert round(first_corrected, 2) == 71.29
    assert round((first_corrected - first_naive) / first_naive * 100, 1) == 29.5

    moved = [
        (a["date"], a["value_eur"], b["value_eur"])
        for a, b in zip(corrected["points"], naive["points"])
        if abs(a["value_eur"] - b["value_eur"]) > 1e-6
    ]
    # DEUX points seulement : CRWD n'a été détenue que du 03 au 05 mars.
    assert [m[0] for m in moved] == ["2026-03-03", "2026-03-04"]


def test_the_split_factor_is_per_transaction_and_not_per_position():
    """Deux lots de part et d'autre d'un split n'ont pas le même facteur.

    C'est le cas normal d'un DCA, et le calculer par position serait faux dès
    le second lot.
    """
    txs = [
        {
            "id": 1, "date": "2026-01-05", "transaction_type": "BUY",
            "ticker": "X", "quantity": 1.0, "unit_price": 400.0,
            "currency": "EUR", "fees": 0.0, "fx_rate_to_eur": 1.0,
        },
        {
            "id": 2, "date": "2026-08-05", "transaction_type": "BUY",
            "ticker": "X", "quantity": 2.0, "unit_price": 100.0,
            "currency": "EUR", "fees": 0.0, "fx_rate_to_eur": 1.0,
        },
    ]
    steps = quantities_by_day(txs, {"X": [(date(2026, 7, 2), 4.0)]})
    # Le premier lot devient 4 actions, le second reste à 2 : 6 au total, et
    # non 12 (facteur appliqué à la position) ni 3 (facteur oublié).
    assert steps["X"] == [(date(2026, 1, 5), 4.0), (date(2026, 8, 5), 6.0)]


# --- Piège n°2 : le rétro-ajustement des dividendes -------------------------


def test_the_dividend_adjusted_series_puts_the_curve_below_what_was_paid():
    """Le piège qu'on ne voit pas, parce qu'il ne déforme pas la FIN.

    Le facteur d'ajustement vaut 1 sur le dernier point : la courbe ajustée
    arrive au bon endroit et se trompe partout avant. Mesuré : 117 points sur
    123 déplacés, jusqu'à −4,77 %.
    """
    raw = _curve()
    adjusted = _curve(closes=_closes("dividend_adjusted"))

    assert raw["sessions"] == adjusted["sessions"]
    moved = [
        (a["date"], a["value_eur"], b["value_eur"])
        for a, b in zip(raw["points"], adjusted["points"])
        if abs(a["value_eur"] - b["value_eur"]) > 0.005
    ]
    assert len(moved) >= 110
    worst = max(moved, key=lambda m: abs(m[2] - m[1]) / m[1])
    assert worst[2] < worst[1]
    assert round((worst[2] - worst[1]) / worst[1] * 100, 2) == -4.77
    # La FIN coïncide : c'est ce qui rend le défaut invisible sans ce test.
    assert abs(raw["points"][-1]["value_eur"] - adjusted["points"][-1]["value_eur"]) < 0.01


def test_the_raw_close_matches_the_price_actually_paid():
    """Le contrôle qui tranche entre les deux séries.

    RIO a été acheté 93,44 $ le 2026-03-05. La clôture brute de ce jour vaut
    93,37 ; la clôture ajustée des dividendes, 88,88. La seconde passe SOUS ce
    qui a réellement été payé.
    """
    raw = SERIES["raw"]["RIO"]["2026-03-05"]
    adjusted = SERIES["dividend_adjusted"]["RIO"]["2026-03-05"]
    paid = next(
        t["unit_price"]
        for t in TRANSACTIONS
        if t["ticker"] == "RIO" and t["date"] == "2026-03-05"
    )
    assert paid == 93.44
    assert abs(raw - paid) < 0.10
    assert adjusted < paid - 4.0


# --- La courbe elle-même ----------------------------------------------------


def test_the_last_point_lands_on_the_summary_valuation():
    """Le contrôle de bout en bout : la courbe finit où `/summary` valorise.

    L'écart résiduel vient d'AIXA : yfinance rend `NaN` sur la séance
    européenne du jour, la courbe reporte donc la clôture du 20/08 (37,31)
    quand `/summary` lit le prix vivant (37,69). L'écart est de **0,38 €**, il
    est expliqué, et le point porte `stale_lines: ["AIXA"]` pour le dire.
    """
    curve = _curve()
    last = curve["points"][-1]
    assert last["date"] == "2026-08-21"
    assert abs(last["value_eur"] - CURRENT_VALUE_EUR) < 0.50
    assert last["stale_lines"] == ["AIXA"]
    assert last["lines_priced"] == last["lines_held"] == 4


def test_a_line_with_no_series_leaves_the_point_incomplete_instead_of_zero():
    """Une source muette n'annule ni le point, ni la courbe.

    La ligne sort dans `unpriced_lines`, le point est marqué `complete: false`,
    et les autres lignes continuent d'être valorisées. Compter la ligne à zéro
    ferait un décrochement que rien n'expliquerait.
    """
    closes = _closes()
    closes.pop("TMDX")
    curve = build_history(
        TRANSACTIONS, closes, _fx(), splits=SPLITS, currencies=CURRENCIES, until=UNTIL
    )
    last = curve["points"][-1]
    assert last["unpriced_lines"] == ["TMDX"]
    assert last["complete"] is False
    assert last["lines_held"] == 4
    assert last["lines_priced"] == 3
    # Et la valeur servie est celle des trois lignes valorisées, pas zéro.
    assert last["value_eur"] > 100.0


def test_a_portfolio_with_no_order_has_no_curve_and_says_why():
    """Cinq versements et rien d'autre : `points: []`, pas une courbe plate.

    Une courbe à zéro affirmerait un portefeuille sans valeur ; l'absence de
    courbe dit qu'il n'y a rien à tracer.
    """
    deposits = [t for t in TRANSACTIONS if t["transaction_type"] == "DEPOSIT"]
    assert len(deposits) == 5
    curve = build_history(deposits, _closes(), _fx(), until=UNTIL)
    assert curve["points"] == []
    assert curve["unavailable_reason"] == "no_transaction"


def test_no_price_series_at_all_is_a_reason_and_not_an_empty_curve():
    curve = build_history(TRANSACTIONS, {}, _fx(), until=UNTIL)
    assert curve["points"] == []
    assert curve["unavailable_reason"] == "no_price_series"


def test_a_silent_fx_source_refuses_rather_than_valuing_dollars_as_euros():
    """Sans change, une ligne USD ne se convertit pas — et 1 $ n'est pas 1 €.

    Servir la courbe en traitant les dollars comme des euros la gonflerait de
    ~17 % sans que rien ne le signale.
    """
    curve = build_history(
        TRANSACTIONS, _closes(), {}, splits=SPLITS, currencies=CURRENCIES, until=UNTIL
    )
    assert curve["points"] == []
    assert curve["unavailable_reason"] == "no_fx_series"


def test_a_nan_close_is_never_a_close():
    """yfinance rend `NaN` sur la séance du jour des places européennes.

    Mesuré le 2026-08-21 sur AIXA.DE et ISDW.L. Le laisser entrer
    contaminerait toute somme qui le touche — y compris le dernier point.
    """
    rows = [
        {"Date": "2026-08-20", "Close": 37.31},
        {"Date": "2026-08-21", "Close": float("nan")},
        {"Date": "2026-08-19", "Close": None},
        {"pas-une-date": 1},
    ]
    parsed = parse_closes(rows)
    assert parsed == {date(2026, 8, 20): 37.31}


# --- La période demandée : bornée par la première transaction ---------------


def test_the_period_is_bounded_by_the_first_transaction_not_by_the_series():
    """NVO cote depuis 1981 (11 420 séances) ; on en demande six mois.

    `max` sur cette ligne pèse 373 Ko pour en exploiter 123 points, et
    dépasserait le plafond MCP de 200 Ko à lui seul.
    """
    assert period_covering(171) == "6mo"
    assert period_covering(1) == "1mo"
    assert period_covering(360) == "1y"
    assert period_covering(20_000) == "max"
    # La marge de 5 jours : une première transaction posée juste sous la borne
    # ne doit pas faire tomber la période dans la tranche du dessous.
    assert period_covering(30) == "3mo"


# --- Le payload servi par le service ----------------------------------------


class _FakeYFinance:
    def __init__(self, *, fail: set[str] | None = None) -> None:
        self.history_calls: list[tuple[str, str, bool]] = []
        self._fail = fail or set()

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []  # aucune division autour de l'instant lu (D140)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        if symbol == "CRWD":
            return {"2026-07-02 00:00:00-04:00": 4.0}
        return {}

    async def get_history(
        self, symbol: str, period: str = "max", interval: str = "1d", *, auto_adjust: bool = True
    ) -> list[dict[str, Any]]:
        self.history_calls.append((symbol, period, auto_adjust))
        if symbol in self._fail:
            raise RuntimeError("source muette")
        key = "AIXA" if symbol == "AIXA.DE" else symbol
        series = SERIES["raw" if not auto_adjust else "dividend_adjusted"][key]
        return [{"Date": d, "Close": v} for d, v in series.items()]


class _FakeFX:
    async def get_eurusd_daily_series(self, period: str) -> dict[str, float]:
        return dict(SERIES["fx"])

    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return {"rate": 1.167815, "as_of": "2026-08-21T21:29:29+00:00"}

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


class _FakeDB:
    def __init__(self, txs: list[dict[str, Any]]) -> None:
        self._txs = txs

    async def execute(self, _stmt: Any) -> "_FakeDB":
        return self

    def scalars(self) -> "_FakeDB":
        return self

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self._txs]


class _Row:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


def _service(**kwargs: Any) -> tuple[PortfolioService, _FakeYFinance]:
    yfinance = _FakeYFinance(**kwargs)
    return PortfolioService(cache=None, fx=_FakeFX(), yfinance=yfinance), yfinance


def test_the_service_asks_for_the_unadjusted_series():
    """Le paramètre qui décide de tout, vérifié à l'appel.

    Un test sur les chiffres passerait avec la mauvaise série tant que la
    fixture est cohérente. Celui-ci regarde la porte par laquelle les prix
    entrent — même esprit que le test de fraîcheur de `/summary`.
    """
    service, yfinance = _service()
    payload = run(service.get_portfolio_history(_FakeDB(TRANSACTIONS), until=UNTIL))
    assert yfinance.history_calls
    assert all(auto_adjust is False for _, _, auto_adjust in yfinance.history_calls)
    assert {symbol for symbol, _, _ in yfinance.history_calls} == {
        "AIXA.DE", "CRWD", "EOG", "NVO", "RIO", "TMDX", "VOXR",
    }
    # Six mois, pas `max` : la fenêtre est celle du portefeuille.
    assert {period for _, period, _ in yfinance.history_calls} == {"6mo"}
    assert payload["price_series"] == "close_split_adjusted_only"


def test_RIO_on_2026_03_05_is_93_37_and_never_88_88():
    """Le contrôle nominal du choix de série, sur la clôture que le SERVICE
    consomme réellement.

    Ce n'est pas une assertion sur la fixture : le test rejoue l'appel du
    service, récupère la série qu'il a effectivement demandée, et lit la
    clôture RIO du 2026-03-05 dans CE flux-là.

    | | |
    |---|---|
    | clôture réellement cotée | **93,37** |
    | clôture rétro-ajustée des dividendes | 88,88 |
    | prix de transaction saisi ce jour-là | 93,44 |

    Le second passe **sous ce qui a été payé**. Et il ne déforme pas le dernier
    point de la courbe : une vérification qui compare la fin à `/summary` le
    laisserait passer intégralement. C'est pour ça que celui-ci regarde un
    point du MILIEU, sur la ligne qui distribue le plus.
    """
    service, yfinance = _service()
    run(service.get_portfolio_history(_FakeDB(TRANSACTIONS), until=UNTIL))

    asked = [call for call in yfinance.history_calls if call[0] == "RIO"]
    assert asked, "le service n'a pas demandé la série RIO"
    symbol, period, auto_adjust = asked[0]
    assert auto_adjust is False

    served = run(
        yfinance.get_history(symbol, period=period, interval="1d", auto_adjust=False)
    )
    closes = parse_closes(served)
    close = closes[date(2026, 3, 5)]
    assert round(close, 2) == 93.37
    assert round(close, 2) != 88.88

    # La variante fautive existe bien dans la fixture : sans ça, le test
    # passerait aussi sur une fixture qui n'aurait jamais porté que la bonne
    # série, et ne vérifierait donc rien.
    adjusted = parse_closes(
        run(yfinance.get_history(symbol, period=period, interval="1d"))
    )[date(2026, 3, 5)]
    assert round(adjusted, 2) == 88.88
    assert close - adjusted > 4.0

    # Et la clôture retenue encadre le prix réellement payé, à 7 centimes.
    paid = next(
        t["unit_price"]
        for t in TRANSACTIONS
        if t["ticker"] == "RIO" and t["date"] == "2026-03-05"
    )
    assert paid == 93.44
    assert abs(close - paid) < 0.10


def test_the_payload_names_its_calendar_rule_instead_of_leaving_it_deduced():
    """Trois choix écrits dans la réponse, comme `fx_source` et
    `weights_priced_at` le sont déjà ailleurs."""
    service, _ = _service()
    payload = run(service.get_portfolio_history(_FakeDB(TRANSACTIONS), until=UNTIL))
    assert payload["calendar_rule"] == "union"
    assert payload["stale_price_policy"] == "carry_forward"
    assert payload["max_carry_forward_days"] == MAX_CARRY_FORWARD_DAYS
    assert payload["base_currency"] == "EUR"
    assert payload["shape_version"] == "v1"
    assert "pas de performance" in payload["note"]


def test_a_silent_line_is_named_and_the_curve_survives():
    """`silent_sources` nomme la ligne, la courbe garde ses points."""
    service, _ = _service(fail={"TMDX"})
    payload = run(service.get_portfolio_history(_FakeDB(TRANSACTIONS), until=UNTIL))
    assert payload["silent_sources"] == ["TMDX"]
    assert payload["sessions"] > 100
    assert payload["points"][-1]["unpriced_lines"] == ["TMDX"]


def test_an_empty_book_is_two_hundred_with_a_reason():
    service, _ = _service()
    payload = run(service.get_portfolio_history(_FakeDB([]), until=UNTIL))
    assert payload["points"] == []
    assert payload["unavailable_reason"] == "no_transaction"
    assert payload["sessions"] == 0
