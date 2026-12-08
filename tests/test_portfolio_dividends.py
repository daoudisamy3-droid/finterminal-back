"""Rapprochement des dividendes, et le `null` qu'il rend enfin honnête.

Deux choses sont vérifiées ici, et la seconde est celle qui a de la valeur :

1. **Le rapprochement** — ce qui a été détaché contre ce qui a été saisi, avec
   ses quatre pièges (date de paiement ≠ date de détachement, quantité de la
   veille, retenue à la source, dividendes rétro-ajustés des splits).
2. **Le `null` à TROIS états.** `/summary` servait `0.0` partout. Corriger en
   servant `null` partout serait la même faute dans l'autre sens : TMDX ne
   verse aucun dividende, et `0` y est un FAIT mesuré contre le calendrier de
   l'émetteur. Ce qui distingue les deux, c'est le rapprochement — d'où une PR
   unique pour les deux moitiés, comme le §18 du plan l'imposait.

**Ce que la remesure a fait tomber :** la Phase 0 §6.2 annonçait deux
dividendes détachés et jamais saisis (EOG 0,3866 $ et VOXR 0,0791 $). Ils ont
été saisis depuis — transactions #19 et #20. Le rapprochement les retrouve et
les rapproche. Le cas `unrecorded_detachment` n'a donc **plus d'occurrence
réelle**, et il est testé sur une base amputée à dessein : un mécanisme qui
n'est exercé que par le hasard des données n'est pas testé.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.mcp_server import build_server
from app.services.dividend_reconciliation import (
    DETACHMENT_STATUS_VALUES,
    DIVIDENDS_STATUS_VALUES,
    PAID_WITHIN_DAYS,
    PAYMENT_WINDOW_DAYS,
    STATUS_NONE_DETACHED,
    STATUS_PENDING,
    STATUS_RECORDED,
    STATUS_UNKNOWN,
    STATUS_UNRECORDED,
    parse_dividends,
    reconcile_ticker,
)
from app.services.portfolio_service import PortfolioService

FIXTURE = (
    Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_08_22.json"
)

AS_OF = date(2026, 8, 21)

# Détachements réellement servis par yfinance, fenêtre du portefeuille.
REAL_DIVIDENDS: dict[str, dict[str, float]] = {
    "RIO": {"2026-03-06 00:00:00-05:00": 2.54, "2026-08-14 00:00:00-04:00": 2.11},
    "EOG": {
        "2026-01-16 00:00:00-05:00": 1.02,
        "2026-04-16 00:00:00-04:00": 1.02,
        "2026-07-17 00:00:00-04:00": 1.02,
    },
    "AIXA.DE": {"2026-05-14 00:00:00+02:00": 0.15},
    "VOXR": {"2026-03-31 00:00:00-04:00": 0.015, "2026-06-30 00:00:00-04:00": 0.015},
    "NVO": {"2026-03-30 00:00:00-04:00": 1.275, "2026-08-17 00:00:00-04:00": 0.579},
    "CRWD": {},
    "TMDX": {},
}


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def transactions() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def rows_for(ticker: str, txs: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    return [t for t in (txs or transactions()) if t["ticker"] == ticker]


def calendar_for(ticker: str) -> list[tuple[date, float]]:
    quote = "AIXA.DE" if ticker == "AIXA" else ticker
    return parse_dividends(REAL_DIVIDENDS[quote])


# --- Les quatre pièges ------------------------------------------------------


def test_a_ten_day_window_would_declare_rio_and_eog_missing():
    """Le piège n°1, mesuré dans les deux sens.

    La transaction est datée du PAIEMENT, la source du DÉTACHEMENT. Décalages
    réels : AIXA +5 j, VOXR +15 j, EOG +30 j, RIO +41 j. Une fenêtre de
    ±10 jours — le réflexe naturel, et la première version écrite en Phase 0 —
    déclarerait TROIS lignes sur quatre manquantes.
    """
    lags = {}
    for ticker in ("RIO", "EOG", "AIXA", "VOXR"):
        rec = reconcile_ticker(
            rows_for(ticker), calendar_for(ticker), as_of=AS_OF,
        )
        matched = [r for r in rec["detachments"] if r["status"] == "matched"]
        assert len(matched) == 1, ticker
        lags[ticker] = matched[0]["payment_lag_days"]

    assert lags == {"AIXA": 5, "VOXR": 15, "EOG": 30, "RIO": 41}
    # TROIS des quatre dépassent 10 jours : c'est ce que la fenêtre étroite
    # aurait cassé. La Phase 0 n'en avait mesuré qu'un (RIO) sur les deux
    # rapprochements dont elle disposait ; sur quatre, c'est le cas GÉNÉRAL.
    assert sum(1 for lag in lags.values() if lag > 10) == 3
    # Et la fenêtre retenue reste SOUS la cadence trimestrielle (~92 j), sans
    # quoi un paiement pourrait se rapprocher du détachement SUIVANT.
    assert max(lags.values()) < PAYMENT_WINDOW_DAYS < 92


def test_a_detachment_before_the_position_existed_is_not_claimed():
    """Le piège n°2 : la quantité de la VEILLE, pas celle d'aujourd'hui.

    EOG a détaché 1,02 $ le 2026-04-16 ; la position n'a été ouverte que le
    2026-04-20. Un rapprochement naïf par ticker réclamerait 0,39 $ jamais dus.
    Idem pour le détachement du 2026-01-16, antérieur à tout.
    """
    rec = reconcile_ticker(rows_for("EOG"), calendar_for("EOG"), as_of=AS_OF)
    ex_dates = [r["ex_date"] for r in rec["detachments"]]
    assert ex_dates == ["2026-07-17"]
    assert rec["detachments_count"] == 1
    assert rec["matched_count"] == 1


def test_a_detachment_after_the_position_was_sold_is_not_claimed():
    """Même piège, autre bout : NVO a détaché 1,275 $ le 2026-03-30, la ligne
    était soldée depuis le 2026-03-16.

    Sans ce filtre, une ligne clôturée réclamerait des dividendes à perpétuité.
    """
    rec = reconcile_ticker(rows_for("NVO"), calendar_for("NVO"), as_of=AS_OF)
    assert rec["detachments"] == []
    assert rec["status"] == STATUS_NONE_DETACHED
    assert rec["dividends_native"] == 0.0


def test_the_withholding_tax_is_measured_and_never_called_an_error():
    """Le piège n°3 : les montants saisis sont NETS.

    AIXA sort à **73,2 %** du brut, compatible AU CENTIME avec la retenue
    allemande de 26,375 % (impôt + Soli). Un rapprochement qui conclurait
    « écart = erreur » signalerait une faute sur chaque ligne allemande.
    """
    rates = {}
    for ticker in ("RIO", "EOG", "AIXA", "VOXR"):
        rec = reconcile_ticker(rows_for(ticker), calendar_for(ticker), as_of=AS_OF)
        matched = [r for r in rec["detachments"] if r["status"] == "matched"][0]
        rates[ticker] = round(matched["recorded_pct_of_gross"] * 100, 1)

    assert rates == {"RIO": 97.8, "EOG": 82.8, "AIXA": 73.2, "VOXR": 72.4}
    # La retenue allemande, retrouvée AU CENTIME — et pas « exactement », ce
    # que la Phase 0 §6.2 affirmait de trop : 0,15 x 1,00136051 = 0,150204 de
    # brut, dont 73,625 % font 0,1106 €, saisis 0,11 €. C'est l'arrondi de la
    # saisie qui creuse les 0,4 point d'écart entre 73,2 % et 73,625 %, pas la
    # fiscalité.
    aixa = reconcile_ticker(rows_for("AIXA"), calendar_for("AIXA"), as_of=AS_OF)
    gross = aixa["detachments"][0]["gross_due_native"]
    assert round(gross * (1 - 0.26375), 2) == 0.11
    # Aucun statut « erreur » n'existe : les quatre sont RAPPROCHÉS.
    for ticker in rates:
        rec = reconcile_ticker(rows_for(ticker), calendar_for(ticker), as_of=AS_OF)
        assert rec["missing_count"] == 0


def test_split_adjusted_dividends_meet_split_adjusted_quantities():
    """Le piège n°4 : les deux ajustements se compensent, et il faut les DEUX.

    yfinance rétro-ajuste ses dividendes comme ses prix. 1 action pré-split ×
    4 $ devient 4 actions post-split × 1 $ : le montant dû est le même. Ne
    corriger qu'un des deux côtés diviserait — ou multiplierait — le brut dû
    par le ratio, la même erreur que celle mesurée à 29,5 % sur la courbe.
    """
    txs = [
        {
            "id": 1,
            "date": "2026-01-05",
            "transaction_type": "BUY",
            "ticker": "X",
            "quantity": 1.0,
            "unit_price": 400.0,
            "currency": "USD",
            "fees": 0.0,
            "fx_rate_to_eur": 0.9,
        }
    ]
    splits = [(date(2026, 7, 2), 4.0)]
    # Détachement APRÈS le split : 1 $/action sur 4 actions ajustées.
    after = reconcile_ticker(
        txs, [(date(2026, 7, 20), 1.0)], as_of=AS_OF, splits=splits
    )
    assert round(after["gross_due_native"], 6) == 4.0
    assert round(after["detachments"][0]["quantity_held"], 6) == 4.0

    # Sans plan de splits, la même donnée rendrait 1,00 $ — quatre fois moins.
    naive = reconcile_ticker(txs, [(date(2026, 7, 20), 1.0)], as_of=AS_OF)
    assert round(naive["gross_due_native"], 6) == 1.0


# --- Les quatre états, et pourquoi il en faut quatre ------------------------


def test_a_line_that_never_paid_serves_zero_as_a_measured_fact():
    """TMDX : `0.0` et `none_detached`, pas `null`.

    Servir `null` ici serait aussi faux que servir `0` sur une ligne dont un
    dividende manque : on SAIT qu'il n'y avait rien à toucher, parce que le
    calendrier de l'émetteur est vide sur la période de détention.
    """
    rec = reconcile_ticker(rows_for("TMDX"), calendar_for("TMDX"), as_of=AS_OF)
    assert rec["status"] == STATUS_NONE_DETACHED
    assert rec["dividends_native"] == 0.0
    assert rec["detachments"] == []


def test_a_missing_detachment_serves_null_and_names_what_is_missing():
    """Le cas que la Phase 0 avait mesuré, rejoué sur une base amputée.

    Les transactions #19 (VOXR) et #20 (EOG) ont été saisies depuis, donc le
    cas n'a plus d'occurrence réelle. Le retirer serait laisser un mécanisme
    testé par le seul hasard des données : ici on retire la saisie EOG et on
    vérifie que le rapprochement retrouve exactement les 0,3866 $ dus.
    """
    amputated = [t for t in transactions() if t["id"] != 20]
    # 2026-09-30 et non le 2026-08-21 de la valorisation : le détachement du
    # 17/07 n'a que 35 jours ce jour-là, donc il est NON ÉCHU. La Phase 0 le
    # déclarait « MANQUANT (35 j) » — et elle avait tort dans le même sens que
    # sa fenêtre de ±10 jours, puisque RIO a réellement mis 41 jours à payer.
    rec = reconcile_ticker(
        rows_for("EOG", amputated), calendar_for("EOG"), as_of=date(2026, 9, 30)
    )
    assert rec["status"] == STATUS_UNRECORDED
    assert rec["dividends_native"] is None
    assert rec["missing_count"] == 1
    assert round(rec["missing_gross_native"], 4) == 0.3866
    row = rec["detachments"][0]
    assert row["ex_date"] == "2026-07-17"
    assert row["amount_per_share"] == 1.02
    assert round(row["quantity_held"], 8) == 0.37901706
    assert row["recorded_native"] is None


def test_a_silent_source_says_unknown_and_never_zero():
    """Sans calendrier, on ne sait pas — et c'est la troisième réponse.

    Confondre « aucun dividende détaché » et « on n'a pas pu regarder » ferait
    d'une panne de source une affirmation sur l'émetteur.
    """
    rec = reconcile_ticker(rows_for("TMDX"), None, as_of=AS_OF)
    assert rec["status"] == STATUS_UNKNOWN
    assert rec["dividends_native"] is None
    assert rec["detachments"] is None
    assert rec["source"] is None


def test_a_silent_source_does_not_erase_what_was_actually_recorded():
    """Contrôle du refus précédent : RIO a une transaction `DIVIDEND` en base.

    Même sans calendrier, 0,66 $ ont été touchés — c'est un fait de NOTRE base,
    pas de la source. Le rapprochement est impossible, le montant reste.
    """
    rec = reconcile_ticker(rows_for("RIO"), None, as_of=AS_OF)
    assert rec["status"] == STATUS_RECORDED
    assert rec["dividends_native"] == 0.66
    assert rec["detachments"] is None


def test_a_recent_detachment_is_pending_rather_than_missing():
    """RIO, ex-2026-08-14, 7 jours : `pending`, pas `missing`, 1,1430 $ dus.

    Le prix de cette prudence est écrit : un oubli réel reste invisible
    60 jours. L'alternative — crier au bout d'une semaine — produirait une
    alerte fausse sur chaque dividende en cours de règlement, et une alerte qui
    crie faux n'est plus lue.
    """
    rec = reconcile_ticker(rows_for("RIO"), calendar_for("RIO"), as_of=AS_OF)
    assert rec["detachments_count"] == 2
    recent = [r for r in rec["detachments"] if r["ex_date"] == "2026-08-14"][0]
    assert recent["status"] == "pending"
    assert recent["age_days"] == 7
    assert round(recent["gross_due_native"], 4) == 1.1430
    assert rec["missing_count"] == 0
    assert rec["pending_count"] == 1
    # Le même détachement, vu 61 jours plus tard, devient MANQUANT.
    later = reconcile_ticker(
        rows_for("RIO"), calendar_for("RIO"), as_of=date(2026, 10, 15)
    )
    assert [r for r in later["detachments"] if r["ex_date"] == "2026-08-14"][0][
        "status"
    ] == "missing"


def test_a_line_with_only_a_pending_detachment_serves_neither_zero_nor_none_detached():
    """D84 : détenue, détachement de moins de 60 jours, aucune saisie.

    Elle sortait `none_detached` et 0.0, dont la définition servie dit « aucun
    détachement » : faux. Le montant touché est inconnu, donc `null`.
    """
    txs = [
        {
            "id": 1, "date": "2026-01-05", "transaction_type": "BUY",
            "ticker": "X", "quantity": 10.0, "unit_price": 100.0,
            "currency": "USD", "fees": 0.0, "fx_rate_to_eur": 0.9,
        },
    ]
    rec = reconcile_ticker(txs, [(date(2026, 5, 1), 0.5)], as_of=date(2026, 6, 1))
    assert rec["status"] == STATUS_PENDING
    assert rec["dividends_native"] is None
    assert rec["pending_count"] == 1
    assert rec["missing_count"] == 0

    # Un manque échu passe devant l'attente.
    both = reconcile_ticker(
        txs,
        [(date(2026, 2, 1), 0.5), (date(2026, 5, 1), 0.5)],
        as_of=date(2026, 6, 1),
    )
    assert both["status"] == STATUS_UNRECORDED
    assert both["dividends_native"] is None


def test_a_payment_is_consumed_once_and_never_matches_two_detachments():
    """Deux détachements, un seul paiement : le second ne se rapproche pas.

    Sans consommation, un unique versement rapprocherait tout ce qui tombe dans
    sa fenêtre — et un dividende oublié disparaîtrait derrière celui d'avant.
    """
    txs = [
        {
            "id": 1, "date": "2026-01-05", "transaction_type": "BUY",
            "ticker": "X", "quantity": 10.0, "unit_price": 100.0,
            "currency": "USD", "fees": 0.0, "fx_rate_to_eur": 0.9,
        },
        {
            "id": 2, "date": "2026-02-10", "transaction_type": "DIVIDEND",
            "ticker": "X", "currency": "USD", "fees": 0.0,
            "dividend_amount": 5.0, "fx_rate_to_eur": 0.9,
        },
    ]
    rec = reconcile_ticker(
        txs,
        [(date(2026, 2, 1), 0.5), (date(2026, 3, 1), 0.5)],
        as_of=date(2026, 6, 1),
    )
    statuses = [r["status"] for r in rec["detachments"]]
    assert statuses == ["matched", "missing"]
    assert rec["detachments"][0]["matched_transaction_id"] == 2


def test_a_payment_no_detachment_explains_is_named_not_ignored():
    """Un versement qu'aucun détachement ne réclame ressort dans
    `unmatched_transaction_ids`.

    Erreur de saisie, dividende exceptionnel absent de la source, ou ticker
    passé d'un émetteur à l'autre — c'est un symptôme, pas un diagnostic, et
    l'ignorer le rendrait introuvable.
    """
    txs = [
        {
            "id": 1, "date": "2026-01-05", "transaction_type": "BUY",
            "ticker": "X", "quantity": 10.0, "unit_price": 100.0,
            "currency": "USD", "fees": 0.0, "fx_rate_to_eur": 0.9,
        },
        {
            "id": 7, "date": "2026-05-10", "transaction_type": "DIVIDEND",
            "ticker": "X", "currency": "USD", "fees": 0.0,
            "dividend_amount": 3.0, "fx_rate_to_eur": 0.9,
        },
    ]
    rec = reconcile_ticker(txs, [], as_of=date(2026, 6, 1))
    assert rec["unmatched_transaction_ids"] == [7]
    assert rec["status"] == STATUS_RECORDED
    assert rec["dividends_native"] == 3.0


def test_a_zero_dividend_is_not_a_detachment():
    """Un montant nul ou négatif est écarté du calendrier.

    Le garder créerait une ligne « manquant 0,00 » sur laquelle personne ne
    peut agir.
    """
    parsed = parse_dividends(
        {"2026-01-05": 0.0, "2026-02-05": -1.0, "2026-03-05": 0.5, "pas-une-date": 1.0}
    )
    assert parsed == [(date(2026, 3, 5), 0.5)]


# --- Le payload de `/summary` -----------------------------------------------


class _FakeYFinance:
    def __init__(self, prices: dict[str, float], *, dividends_fail: bool = False) -> None:
        self._prices = prices
        self._fail = dividends_fail

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []  # aucune division autour de l'instant lu (D140)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        if symbol == "CRWD":
            return {"2026-07-02 00:00:00-04:00": 4.0}
        return {}

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        if self._fail:
            raise RuntimeError("source muette")
        return dict(REAL_DIVIDENDS.get(symbol, {}))

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        if symbol not in self._prices:
            raise RuntimeError(f"pas de cotation pour {symbol}")
        return {
            "regularMarketPrice": self._prices[symbol],
            # 2026-08-21T20:00:02Z — le `regularMarketTime` RÉELLEMENT servi par la
            # production pour la clôture qui porte ces prix. La valeur
            # précédente (1787515202) datait du 2026-08-23, soit deux jours
            # APRÈS la valorisation que ces fixtures annoncent : invisible
            # tant que le XIRR se datait du calendrier, contradictoire dès
            # qu'il se date des prix (§8).
            "regularMarketTime": 1787342402,
            "marketState": "CLOSED",
        }


class _FakeFX:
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

    def mappings(self) -> "_NoUniverseRows":
        """`/summary` lit aussi `universe.sector`, en UNE requête de plus.

        Le double implémente donc les deux chemins de résultat : `.scalars()`
        pour les transactions, `.mappings()` pour les secteurs. Un double qui
        n'a pas les méthodes de ce qu'il remplace ferait passer les tests pour
        une raison sans rapport avec ce qu'ils vérifient — la leçon déjà écrite
        ici même sur `get_dividends`.
        """
        return _NoUniverseRows()

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self._txs]


class _NoUniverseRows:
    """Aucune ligne d'univers servie : le résumé sort 100 % « inconnu ».

    C'est un état RÉEL et servi, pas une panne du double : un portefeuille dont
    aucune ligne n'est classée obtient `by_sector: {}` et `unknown.pct: 1.0`.
    Le bloc sectoriel lui-même est exercé sur des secteurs réels dans
    `tests/test_sector_exposure.py` ; ici, il doit seulement ne rien casser.
    """

    def all(self) -> list[dict[str, Any]]:
        return []


class _Row:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


_PROD_PRICES = {"RIO": 105.30, "AIXA.DE": 37.69, "EOG": 153.05, "TMDX": 94.77}


def _summary(txs=None, as_of: date = AS_OF, **kwargs) -> dict[str, Any]:
    service = PortfolioService(
        cache=None, fx=_FakeFX(), yfinance=_FakeYFinance(_PROD_PRICES, **kwargs)
    )
    return run(
        service.get_portfolio_summary(
            _FakeDB(transactions() if txs is None else txs), valuation_date=as_of
        )
    )


def test_the_real_book_reconciles_four_out_of_five_detachments():
    """L'état réel au 2026-08-22, et il n'est plus celui de la Phase 0.

    Cinq détachements sur positions détenues, **quatre rapprochés**, un non
    échu (RIO, 7 jours). **Zéro manquant** — les deux « MANQUANT » du §6.2 ont
    été saisis entre-temps.
    """
    totals = _summary()["totals"]
    rec = totals["dividends_reconciliation"]
    assert rec["detachments"] == 5
    assert rec["matched"] == 4
    assert rec["missing"] == 0
    assert rec["pending"] == 1
    assert rec["lines_with_missing"] == []
    assert rec["lines_unresolved"] == []
    assert round(rec["pending_gross_by_currency"]["USD"], 4) == 1.1430
    assert rec["payment_window_days"] == PAYMENT_WINDOW_DAYS


def test_every_real_line_serves_a_number_and_none_serves_null_today():
    """Conséquence du test précédent, dite explicitement.

    Aucune ligne réelle ne sort `null` aujourd'hui. C'est le résultat d'une
    saisie complète, pas d'un `0` par défaut — et c'est justement ce que le
    statut permet de distinguer.
    """
    payload = _summary()
    lines = payload["open_positions"] + payload["closed_positions"]
    statuses = {line["ticker"]: line["dividends_status"] for line in lines}
    assert statuses == {
        "RIO": "recorded",
        "AIXA": "recorded",
        "EOG": "recorded",
        "TMDX": "none_detached",
        "CRWD": "none_detached",
        "NVO": "none_detached",
        "VOXR": "recorded",
    }
    assert all(line["dividends_native"] is not None for line in lines)


def test_the_five_states_are_enumerated_in_the_payload_not_inferred():
    """Les états sont SERVIS, pas déduits de `null` / `0.0`.

    Un consommateur qui inférerait l'état depuis la valeur referait le
    raisonnement que ce chantier supprime — et le referait faux : `null`
    couvre DEUX cas très différents, un dividende détaché jamais saisi et une
    source qui n'a pas répondu. Le premier appelle une saisie, le second une
    nouvelle tentative.
    """
    payload = _summary()
    enumeration = payload["totals"]["dividends_reconciliation"][
        "dividends_status_values"
    ]
    assert set(enumeration) == {
        "recorded",
        "none_detached",
        "unrecorded_detachment",
        # D84 : cinquième état, un détachement encore en attente sans saisie.
        "pending_detachment",
        "unknown",
    }
    assert set(enumeration) == set(DIVIDENDS_STATUS_VALUES)
    assert "null" in enumeration["pending_detachment"]
    # Chaque état porte sa définition, et elle dit ce que vaut le champ.
    assert "0.0" in enumeration["none_detached"]
    assert "null" in enumeration["unrecorded_detachment"]
    assert "null" in enumeration["unknown"]

    # Toute ligne servie porte un état de cette énumération : rien à inférer.
    lines = payload["open_positions"] + payload["closed_positions"]
    assert lines
    for line in lines:
        assert line["dividends_status"] in enumeration


def test_the_three_detachment_states_are_enumerated_too():
    """Même règle un cran plus bas : `matched` / `pending` / `missing`.

    `pending` et `missing` se ressemblent — les deux disent « rien n'est saisi »
    — et n'appellent pas la même action. L'énumération porte la différence.
    """
    reconciliation = _summary()["totals"]["dividends_reconciliation"]
    enumeration = reconciliation["detachment_status_values"]
    assert set(enumeration) == {"matched", "pending", "missing"}
    assert set(enumeration) == set(DETACHMENT_STATUS_VALUES)
    # D83 : la définition affirmait « Ce n'est PAS un manque » alors que
    # `portfolio_missing_dividends` rendait la même ligne `missing` (EOG, 46 j).
    # `pending` dit sa fenêtre et renvoie à qui juge l'oubli, il ne le juge pas.
    pending = enumeration["pending"]
    assert "PAS un manque" not in pending
    assert "fenêtre de rapprochement" in pending
    assert "portfolio_missing_dividends" in pending
    assert f"{PAID_WITHIN_DAYS} jours" in pending

    served = {
        row["status"]
        for line in _summary()["open_positions"]
        if line["dividends_reconciliation"]
        for row in (line["dividends_reconciliation"]["detachments"] or [])
    }
    assert served <= set(enumeration)


def test_the_mcp_summary_says_pending_does_not_clear_a_dividend():
    """D83 : un client MCP lit la description avant le payload."""
    server = build_server()
    tools = {t.name: t.description for t in asyncio.run(server.list_tools())}
    description = " ".join(tools["portfolio_summary"].split())

    assert "`pending`" in description
    assert f"{PAYMENT_WINDOW_DAYS} jours" in description
    assert "portfolio_missing_dividends" in description
    assert f"{PAID_WITHIN_DAYS} jours" in description


def test_RIO_ex_2026_08_14_is_pending_with_1_1430_dollars_due():
    """Le cas nommé en revue, de bout en bout dans le payload.

    Sept jours d'ancienneté : `pending`, pas `missing` — le pire décalage réel
    mesuré est de 41 jours (RIO lui-même, en mars). Et le montant attendu est
    servi, sans quoi « en attente » ne serait pas actionnable.
    """
    payload = _summary()
    rio = next(p for p in payload["open_positions"] if p["ticker"] == "RIO")
    rows = rio["dividends_reconciliation"]["detachments"]
    recent = next(r for r in rows if r["ex_date"] == "2026-08-14")

    assert recent["status"] == "pending"
    assert round(recent["gross_due_native"], 4) == 1.1430
    assert rio["currency"] == "USD"
    assert recent["age_days"] == 7
    assert recent["recorded_native"] is None
    assert recent["matched_transaction_id"] is None

    # La ligne, elle, reste `recorded` : le détachement de mars a bien été
    # touché. Un détachement en attente ne fait pas basculer la ligne entière.
    assert rio["dividends_status"] == "recorded"
    assert rio["dividends_native"] == 0.66

    totals = payload["totals"]["dividends_reconciliation"]
    assert totals["pending"] == 1
    assert totals["missing"] == 0
    assert round(totals["pending_gross_by_currency"]["USD"], 4) == 1.1430


def test_a_missing_dividend_makes_the_line_total_null_and_not_smaller():
    """La conséquence en cascade, et elle est voulue.

    Un dividende inconnu rend `total_return_native`, `dividends_eur` et
    `total_pnl_eur` `null` sur la ligne. Ce n'est pas « le total sans les
    dividendes » : c'est un total dont un terme manque. Le front le recalculait
    avec des `?? 0` — exactement ce que la doctrine proscrit.
    """
    amputated = [t for t in transactions() if t["id"] != 20]
    payload = _summary(txs=amputated, as_of=date(2026, 9, 30))
    eog = next(p for p in payload["open_positions"] if p["ticker"] == "EOG")
    assert eog["dividends_status"] == "unrecorded_detachment"
    assert eog["dividends_native"] is None
    assert eog["dividends_eur"] is None
    assert eog["total_return_native"] is None
    assert eog["total_pnl_eur"] is None
    # Le P&L en capital, lui, reste connu : seul le terme manquant disparaît.
    assert eog["capital_pnl_eur"] is not None
    assert payload["totals"]["dividends_reconciliation"]["lines_with_missing"] == ["EOG"]


def test_a_silent_dividend_source_degrades_the_page_instead_of_breaking_it():
    """Source muette : `unknown` partout, aucune ligne perdue, aucun 500.

    Le portefeuille reste valorisé — ce sont les dividendes qui deviennent
    inconnus, pas la page qui tombe.
    """
    payload = _summary(dividends_fail=True)
    assert len(payload["open_positions"]) == 4
    assert payload["totals"]["current_value_eur"] is not None
    statuses = {p["ticker"]: p["dividends_status"] for p in payload["open_positions"]}
    # TMDX n'a aucune transaction DIVIDEND : sans calendrier, on ne sait plus.
    assert statuses["TMDX"] == "unknown"
    # RIO en a une : le montant saisi reste un fait de notre base.
    assert statuses["RIO"] == "recorded"
    # TOUTES les lignes sont non résolues, y compris celles qui portent un
    # montant : le rapprochement est impossible partout, même là où un chiffre
    # reste servi. Confondre « montant connu » et « rapprochement fait » ferait
    # croire la page vérifiée alors qu'elle ne l'est plus.
    assert payload["totals"]["dividends_reconciliation"]["lines_unresolved"] == [
        "AIXA", "CRWD", "EOG", "NVO", "RIO", "TMDX", "VOXR",
    ]
    assert payload["totals"]["dividends_reconciliation"]["detachments"] == 0


def test_the_cash_ticker_never_reaches_a_market_data_source():
    """`CASH` ne cote nulle part : ni splits, ni dividendes ne sont demandés.

    La version précédente demandait bien ses splits — un aller-retour réseau
    garanti sans réponse, à chaque appel de la page.
    """
    asked: list[str] = []

    class _Spy(_FakeYFinance):
        async def get_splits(self, symbol: str) -> dict[str, Any]:
            asked.append(symbol)
            return await super().get_splits(symbol)

        async def get_dividends(self, symbol: str) -> dict[str, Any]:
            asked.append(symbol)
            return await super().get_dividends(symbol)

    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_Spy(_PROD_PRICES))
    run(service.get_portfolio_summary(_FakeDB(transactions()), valuation_date=AS_OF))
    assert "CASH" not in asked
    assert sorted(set(asked)) == ["AIXA.DE", "CRWD", "EOG", "NVO", "RIO", "TMDX", "VOXR"]
