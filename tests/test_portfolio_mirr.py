"""`mirr` à côté du `xirr` dans `/portfolio/performance` — sur le portefeuille RÉEL.

Fixture : `tests/fixtures/risk_metrics/portfolio.json`, la même que
`test_portfolio_performance.py` — les 46 transactions servies en production et
la courbe de `/portfolio/history`, extraites par
`scripts.extract_risk_metrics_fixtures`. Aucun mock, aucun flux synthétique.

Ce que ces tests verrouillent avant tout : **le MIRR ne doit jamais devenir un
second chemin de lecture des flux.** Il lit les mêmes flux que le TWR et le
XIRR, la même valeur terminale et la même date de valorisation, et il importe
le seuil d'horizon du XIRR au lieu de le recopier. Chacune de ces quatre
propriétés, cassée, rendrait une réponse PLAUSIBLE et FAUSSE.

Et une propriété porte tout le reste : **quand les deux taux posés valent le
XIRR, le MIRR vaut le XIRR.** C'est la définition du TRI, donc elle se vérifie
sans aucune valeur de référence à maintenir — et c'est elle qui établit que
l'écart MIRR − XIRR mesure la distance entre les taux déclarés et le taux
interne, et rien d'autre.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.services import mirr as mirr_module
from app.services import portfolio_performance as pp
from app.services.portfolio_engine import typed_portfolio_cash_flows
from app.services.xirr import HORIZON_WARNING_BELOW_DAYS, xirr

REPO_ROOT = Path(__file__).resolve().parent.parent
MEASUREMENT_DOC = "docs/phase0/portfolio-mirr.md"
PROBE = "scripts/measure_mirr.py"
DECISION_DOC = "docs/portfolio-mirr.md"

FIXTURE = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "risk_metrics" / "portfolio.json").read_text(
        encoding="utf-8"
    )
)

# Pourcentage « à la française » : la virgule décimale est OBLIGATOIRE dans le
# motif, donc un « 3 % » d'exemple d'unité n'est pas un chiffre mesuré et
# n'entre pas dans le contrôle. Même motif que `tests/test_dcf.py`.
FR_PERCENT = re.compile(r"\d+(?:[  ]\d{3})*,\d+[  ]?%")

# Les 21 mots de jugement que `scripts/check-benchmark.mjs` interdit côté
# front, repris tels quels : les deux dépôts doivent interdire le MÊME
# vocabulaire, sinon le back sert un mot que le front s'interdit d'afficher.
FORBIDDEN_WORDS = (
    "surpondéré", "sous-pondéré", "sous-exposé", "surexposé", "à renforcer",
    "à alléger", "overweight", "underweight", "opportunité", "attractif",
    "verdict", "severity", "recommand", "conseill", "acheter", "vendre",
    "trop concentré", "alerte", "dangereux", "idéal", "devrait",
)
# Ce que la CONSÉQUENCE ARITHMÉTIQUE du MIRR invite à écrire, et qui serait un
# jugement de gestion. Aucun ne doit apparaître.
FORBIDDEN_COMPARISONS = (
    "sous-performe", "surperforme", "sous-performance", "surperformance",
    "décevant", "décevante", "mauvais rendement", "meilleure mesure",
    "plus fiable", "plus juste", "préférer", "faible rendement",
)


def _flows() -> list[tuple[date, float, str]]:
    flows, reason, _ = typed_portfolio_cash_flows(FIXTURE["transactions"])
    assert reason is None
    return flows


def _points() -> list[dict[str, Any]]:
    return [p for p in FIXTURE["history"]["points"] if p.get("value_eur") is not None]


def _terminal() -> tuple[float, date]:
    last = _points()[-1]
    return float(last["value_eur"]), date.fromisoformat(last["date"])


def _amounts() -> list[tuple[date, float]]:
    """Les flux du calcul pondéré par l'argent : les flux réels PLUS le terminal."""
    terminal, valuation = _terminal()
    return [(w, a) for w, a, _ in _flows()] + [(valuation, terminal)]


def _money_weighted() -> dict[str, Any]:
    terminal, valuation = _terminal()
    rate, reason = xirr(_amounts())
    first = min(w for w, _, _ in _flows())
    return {
        "source": "/portfolio/summary",
        "note": "trois mesures",
        "xirr": rate,
        "xirr_unavailable_reason": reason,
        "xirr_valuation_date": valuation.isoformat(),
        "xirr_window_days": (valuation - first).days,
        "xirr_day_count": "ACT/365F",
        "xirr_horizon_warning": (valuation - first).days < HORIZON_WARNING_BELOW_DAYS,
        "xirr_first_cash_flow": first.isoformat(),
        "terminal_value_eur": terminal,
    }


def _risk_free() -> dict[str, Any]:
    estr = [(date.fromisoformat(d), v) for d, v in FIXTURE["estr"]]
    first, last = _points()[0]["date"], _points()[-1]["date"]
    window = [(d, v) for d, v in estr if first <= d.isoformat() <= last]
    return {
        "mean_annual_pct": sum(v for _, v in window) / len(window),
        "first_date": window[0][0].isoformat(),
        "last_date": window[-1][0].isoformat(),
    }


def _block(**overrides: Any) -> dict[str, Any]:
    return pp.money_weighted_with_mirr(
        _money_weighted(), _flows(), _risk_free(), **overrides
    )


# ---------------------------------------------------------------------------
# 1. LA propriété : le MIRR vaut le XIRR quand les deux taux valent le XIRR
# ---------------------------------------------------------------------------


def test_the_mirr_EQUALS_the_xirr_when_both_posed_rates_ARE_the_xirr():
    """La définition du TRI, et le seul test de ce module sans chiffre à tenir.

    Elle vérifie le calcul ET établit ce que l'écart MESURE. Un module qui la
    raterait servirait un écart qu'on attribuerait à l'hypothèse alors qu'il
    viendrait de la formule — un chiffre plausible et faux, servi en silence.

    Aucune valeur de référence n'est épinglée : si la fixture est ré-extraite,
    les deux membres bougent ensemble et l'égalité tient.
    """
    amounts = _amounts()
    _, valuation = _terminal()
    reference, reason = xirr(amounts)
    assert reason is None and reference is not None

    value, why = mirr_module.mirr(
        amounts,
        finance_rate=reference,
        reinvestment_rate=reference,
        valuation_date=valuation,
    )
    assert why is None
    assert value == pytest.approx(reference, abs=1e-12)


def test_the_gap_to_the_xirr_is_a_CONTINUOUS_function_of_the_posed_rate():
    """Le corollaire, et il interdit de lire l'écart autrement.

    L'écart est strictement croissant avec le taux posé et s'annule au taux
    interne. Il ne peut donc mesurer qu'une distance de taux. Le test
    l'exerce sur une échelle de taux plutôt que sur un point : un seul point
    serait compatible avec une formule qui se tromperait partout ailleurs.
    """
    amounts = _amounts()
    _, valuation = _terminal()
    reference, _ = xirr(amounts)

    values = []
    for rate in (0.0, 0.02, 0.05, 0.10, reference, reference + 0.10):
        value, why = mirr_module.mirr(
            amounts, finance_rate=rate, reinvestment_rate=rate, valuation_date=valuation
        )
        assert why is None
        values.append(value)

    assert values == sorted(values), values
    # Sous le taux interne, le MIRR est sous le XIRR ; au-dessus, au-dessus.
    assert values[0] < reference
    assert values[-2] == pytest.approx(reference, abs=1e-12)
    assert values[-1] > reference


# ---------------------------------------------------------------------------
# 2. Aucun second chemin : mêmes flux, même terminal, même date, même seuil
# ---------------------------------------------------------------------------


def test_the_mirr_reads_the_SAME_cash_flows_and_the_SAME_terminal_as_the_xirr():
    """Deux lectures des flux divergeraient un jour sans rien casser.

    Le contrôle ne relit pas une étiquette : il confronte le nombre de flux
    servi par le MIRR à celui du jeu que le XIRR a réellement escompté, et la
    date du premier flux à celle de `/summary`.
    """
    block = _block()
    assert block["mirr_cash_flows"] == len(_amounts())
    assert block["mirr_cash_flows"] == len(_flows()) + 1
    assert block["mirr_first_cash_flow"] == block["xirr_first_cash_flow"]
    assert block["mirr_valuation_date"] == block["xirr_valuation_date"]
    assert block["mirr_day_count"] == block["xirr_day_count"]


def test_the_terminal_value_is_the_one_SUMMARY_priced_not_the_history_curve():
    """La mesure qui a imposé l'architecture : 7,8e-6 € d'écart entre les deux.

    En production, `/summary` sert 312,8709884526533 € (prix de marché) et le
    dernier point de `/history` 312,87099623420823 € (clôtures). Deux nombres
    qu'aucune relecture ne distingue. Le test exige donc que le MIRR refuse
    plutôt que de se rabattre sur une valeur terminale que le XIRR n'a pas
    vue — un `terminal_value_eur` absent ne doit JAMAIS être remplacé.
    """
    without = dict(_money_weighted())
    without["terminal_value_eur"] = None
    block = pp.money_weighted_with_mirr(without, _flows(), _risk_free())
    assert block["mirr"] is None
    assert block["mirr_unavailable_reason"] == mirr_module.REASON_NO_VALUATION

    no_date = dict(_money_weighted())
    no_date["xirr_valuation_date"] = None
    block = pp.money_weighted_with_mirr(no_date, _flows(), _risk_free())
    assert block["mirr"] is None
    assert block["mirr_unavailable_reason"] == mirr_module.REASON_MONEY_WEIGHTED_UNAVAILABLE


def test_the_horizon_threshold_is_IMPORTED_from_the_xirr_never_copied():
    """Un seuil recopié diverge le jour où l'un des deux change de règle.

    Le test ne compare pas deux nombres écrits à deux endroits : il vérifie
    que le seuil servi EST l'objet `HORIZON_WARNING_BELOW_DAYS` de
    `app.services.xirr`, et que les deux avertissements de la même fenêtre
    valent la même chose.
    """
    assert mirr_module.HORIZON_WARNING_BELOW_DAYS is HORIZON_WARNING_BELOW_DAYS
    block = _block()
    assert block["mirr_horizon_warning_below_days"] == HORIZON_WARNING_BELOW_DAYS
    assert block["mirr_window_days"] == block["xirr_window_days"]
    assert block["mirr_horizon_warning"] == block["xirr_horizon_warning"]
    # Sur la fenêtre réelle, les deux avertissent — et c'est la même raison.
    assert block["mirr_window_days"] < HORIZON_WARNING_BELOW_DAYS
    assert block["mirr_horizon_warning"] is True


# ---------------------------------------------------------------------------
# 3. L'hypothèse : sourcée, datée, surchargeable, et JAMAIS une seconde moyenne
# ---------------------------------------------------------------------------


def test_the_posed_rate_IS_the_estr_mean_the_payload_serves():
    """Deux moyennes d'€STR dans un payload seraient deux hypothèses sous un nom.

    Le taux posé n'est pas « calculé comme » celui de `risk_free` : il EST ce
    nombre, converti d'ACT/360 simple en annuel effectif ACT/365F et de rien
    d'autre. Un calcul local redonnerait presque le même nombre, et
    « presque » est exactement le défaut qu'on empêche.

    D267 : il valait ce nombre divisé par cent, sans conversion, alors que le
    MIRR capitalise en ACT/365F — deux conventions dans un même quotient, et la
    contradiction était écrite dans le payload (`day_count: "ACT/360"` à côté de
    `mirr_day_count: "ACT/365F"`).
    """
    risk_free = _risk_free()
    block = _block()
    attendu = mirr_module.effective_annual_from_act360(
        risk_free["mean_annual_pct"] / 100.0
    )
    assert block["mirr_finance_rate"] == attendu
    assert block["mirr_reinvestment_rate"] == attendu
    # Et il est bien PLUS HAUT que le taux brut : c'est le sens de la
    # capitalisation, et un signe inversé serait une conversion à l'envers.
    assert attendu > risk_free["mean_annual_pct"] / 100.0
    # Le taux SERVI, lui, reste celui de la BCE, non converti.
    assert block["mirr_rate_assumption"]["mean_annual_pct"] == risk_free["mean_annual_pct"]
    assert block["mirr_finance_rate"] == block["mirr_reinvestment_rate"]


def test_the_assumption_is_SOURCED_DATED_and_carries_its_AGE():
    """Une hypothèse servie nue n'est pas relisible — règle de back #110."""
    assumption = _block()["mirr_rate_assumption"]
    for field in ("series", "name", "author", "source", "day_count", "method"):
        assert assumption[field], field
    assert assumption["series"] == pp.ESTR_SERIES
    assert assumption["day_count"] == pp.ESTR_DAY_COUNT
    assert assumption["mean_annual_pct"] == _risk_free()["mean_annual_pct"]
    assert assumption["first_date"] == _risk_free()["first_date"]
    assert assumption["last_date"] == _risk_free()["last_date"]
    # L'âge se MESURE, il n'est pas déclaré : date de valorisation moins
    # dernière date du taux. C'est ce qui le rend juste sans entretien.
    _, valuation = _terminal()
    assert assumption["age_days"] == (
        valuation - date.fromisoformat(_risk_free()["last_date"])
    ).days
    assert assumption["measurement_doc"] == MEASUREMENT_DOC


def test_the_two_rates_are_overridable_SEPARATELY_and_say_so():
    """DEUX hypothèses, donc deux surcharges indépendantes.

    Une surcharge jointe laisserait croire qu'un seul taux est en jeu, et la
    sensibilité mesurée dit le contraire : le financement pèse une fois et
    demie le réinvestissement.
    """
    only_finance = _block(finance_override=0.05)
    assert only_finance["mirr_finance_rate"] == 0.05
    assert only_finance["mirr_finance_rate_source"] == "caller"
    assert only_finance["mirr_finance_rate_overridden"] is True
    # Le réinvestissement n'a PAS bougé, et dit toujours d'où il vient.
    assert only_finance["mirr_reinvestment_rate"] == mirr_module.effective_annual_from_act360(
        _risk_free()["mean_annual_pct"] / 100.0
    )
    assert only_finance["mirr_reinvestment_rate_source"] == "estr"
    assert only_finance["mirr_reinvestment_rate_overridden"] is False

    only_reinvestment = _block(reinvestment_override=0.05)
    assert only_reinvestment["mirr_reinvestment_rate"] == 0.05
    assert only_reinvestment["mirr_reinvestment_rate_source"] == "caller"
    assert only_reinvestment["mirr_finance_rate_source"] == "estr"

    # Les deux surcharges ne produisent PAS le même MIRR : ce sont bien deux
    # hypothèses, et pas un seul taux servi deux fois.
    assert only_finance["mirr"] != only_reinvestment["mirr"]
    # La provenance par défaut reste lisible même surchargée.
    assert only_finance["mirr_rate_assumption"]["mean_annual_pct"] is not None


def test_a_rate_that_is_not_served_refuses_instead_of_posing_zero():
    """Sans moyenne d'€STR, il n'y a pas d'hypothèse — et zéro en est une."""
    block = pp.money_weighted_with_mirr(
        _money_weighted(), _flows(), {"mean_annual_pct": None}
    )
    assert block["mirr"] is None
    assert block["mirr_unavailable_reason"] == mirr_module.REASON_RATE_UNAVAILABLE
    assert block["mirr_finance_rate"] is None
    assert block["mirr_reinvestment_rate"] is None


# ---------------------------------------------------------------------------
# 4. Les refus : disjoints, atteignables, et jamais `0.0`
# ---------------------------------------------------------------------------


def test_the_mirr_needs_a_negative_AND_a_positive_flow_with_TWO_reasons():
    """Deux absences de nature différente, et les confondre égare le lecteur.

    « Aucun achat » se corrige en saisissant un achat, « aucune rentrée » en
    valorisant ou en vendant : un seul code enverrait chercher le défaut du
    mauvais côté du calcul.
    """
    day = date(2026, 3, 3)
    later = date(2026, 10, 9)

    value, reason = mirr_module.mirr(
        [(day, 10.0), (later, 20.0)],
        finance_rate=0.02, reinvestment_rate=0.02, valuation_date=later,
    )
    assert value is None and reason == mirr_module.REASON_NO_NEGATIVE_FLOW

    value, reason = mirr_module.mirr(
        [(day, -10.0), (later, -20.0)],
        finance_rate=0.02, reinvestment_rate=0.02, valuation_date=later,
    )
    assert value is None and reason == mirr_module.REASON_NO_POSITIVE_FLOW

    value, reason = mirr_module.mirr(
        [], finance_rate=0.02, reinvestment_rate=0.02, valuation_date=later
    )
    assert value is None and reason == mirr_module.REASON_NO_CASH_FLOW

    # Durée nulle : le taux ANNUALISÉ n'existe pas. Ce n'est pas 0 %.
    value, reason = mirr_module.mirr(
        [(day, -10.0), (day, 20.0)],
        finance_rate=0.02, reinvestment_rate=0.02, valuation_date=day,
    )
    assert value is None and reason == mirr_module.REASON_SINGLE_DATE


def test_the_refusal_reasons_are_all_DISTINCT():
    """Huit raisons, huit chaînes : deux égales rendraient un refus ambigu."""
    reasons = [
        mirr_module.REASON_NO_CASH_FLOW,
        mirr_module.REASON_NO_NEGATIVE_FLOW,
        mirr_module.REASON_NO_POSITIVE_FLOW,
        mirr_module.REASON_SINGLE_DATE,
        mirr_module.REASON_NO_VALUATION,
        mirr_module.REASON_RATE_UNAVAILABLE,
        mirr_module.REASON_NON_POSITIVE_BASE,
        mirr_module.REASON_MONEY_WEIGHTED_UNAVAILABLE,
    ]
    assert len(set(reasons)) == len(reasons)


def test_no_refusal_path_ever_serves_a_zero_or_drops_the_structure():
    """`null` n'est jamais `0`, et un refus ne perd pas ses champs.

    Un refus amputé obligerait l'appelant à tester la présence avant la
    valeur — et `/portfolio/performance` répond toujours 200.
    """
    broken: list[dict[str, Any]] = [
        pp.money_weighted_with_mirr(_money_weighted(), [], _risk_free()),
        pp.money_weighted_with_mirr(_money_weighted(), _flows(), {"mean_annual_pct": None}),
    ]
    no_terminal = dict(_money_weighted())
    no_terminal["terminal_value_eur"] = None
    broken.append(pp.money_weighted_with_mirr(no_terminal, _flows(), _risk_free()))

    for block in broken:
        assert block["mirr"] is None
        assert block["mirr"] != 0.0
        assert block["mirr_unavailable_reason"]
        for field in (
            "mirr",
            "mirr_unavailable_reason",
            "mirr_window_days",
            "mirr_cash_flows",
            "mirr_valuation_date",
            "mirr_horizon_warning_below_days",
            "mirr_finance_rate",
            "mirr_reinvestment_rate",
            "mirr_vs_xirr_pp",
        ):
            assert field in block, field


def test_an_absent_money_weighted_block_stays_absent():
    """Pas de `money_weighted`, pas de `mirr_*` fabriqué autour de rien."""
    assert pp.money_weighted_with_mirr(None, _flows(), _risk_free()) is None


# ---------------------------------------------------------------------------
# 5. Le payload complet : les trois mesures cohabitent, refus compris
# ---------------------------------------------------------------------------


def _build(**overrides: Any) -> dict[str, Any]:
    from app.services.portfolio_history import parse_closes

    kwargs: dict[str, Any] = dict(
        as_of=date(2026, 9, 16),
        benchmark_closes=parse_closes(
            [{"Date": d, "Close": c} for d, c in FIXTURE["benchmark"]["closes"].items()]
        ),
        fx_series={date.fromisoformat(d): v for d, v in FIXTURE["fx_eurusd"].items()},
        benchmark={"symbol": "ISDW.L", "name": "iShares", "currency": "USD"},
        estr=[(date.fromisoformat(d), v) for d, v in FIXTURE["estr"]],
        money_weighted=_money_weighted(),
    )
    kwargs.update(overrides)
    return pp.build_performance(FIXTURE["history"]["points"], _flows(), **kwargs)


def test_the_payload_serves_the_THREE_measures_side_by_side():
    payload = _build()
    assert payload["twr"]["cumulative_pct"] is not None
    assert payload["money_weighted"]["xirr"] is not None
    assert payload["money_weighted"]["mirr"] is not None
    # Le taux posé vient du `risk_free` DÉFINITIF du payload, pas d'un autre.
    served = payload["risk_free"]["mean_annual_pct"]
    pose = mirr_module.effective_annual_from_act360(served / 100.0)
    assert payload["money_weighted"]["mirr_finance_rate"] == pose
    assert payload["money_weighted"]["mirr_reinvestment_rate"] == pose
    # L'écart est servi pour qu'il ne se refasse pas à la main.
    gap = payload["money_weighted"]["mirr_vs_xirr_pp"]
    assert gap == pytest.approx(
        (payload["money_weighted"]["mirr"] - payload["money_weighted"]["xirr"]) * 100
    )


def test_the_shape_version_was_bumped_for_the_additive_block():
    """Un bloc ajouté change le contrat, donc la version DOCUMENTAIRE bouge.

    v2 au bloc `mirr_*`, v3 au bloc `bridge` du lot 18-1 (le pont du TWR),
    v4 au bloc `active_contribution` du lot 19-1 (l'écart réparti par ligne),
    v5 au bloc `session_check` de D91-2 (`as_of` recule quand une ligne ou
    l'indice attend sa clôture).
    """
    assert pp.PERFORMANCE_SHAPE_VERSION == "v6"
    assert _build()["shape_version"] == "v6"


def test_a_refusing_payload_still_carries_the_mirr_structure():
    """Les chemins de refus ne perdent pas le bloc — toujours 200."""
    payload = _build(points=[]) if False else pp.build_performance(
        [], _flows(),
        as_of=date(2026, 9, 16), benchmark_closes={}, fx_series={},
        benchmark={"symbol": "ISDW.L", "name": "i", "currency": "USD"},
        estr=None, money_weighted=_money_weighted(),
    )
    assert payload["unavailable_reason"] == pp.REASON_NO_VALUATION
    money = payload["money_weighted"]
    assert money is not None
    assert money["mirr"] is None
    assert money["mirr_unavailable_reason"] == mirr_module.REASON_RATE_UNAVAILABLE


def test_the_route_exposes_BOTH_overrides_with_their_bounds():
    from app.routes.portfolio import router

    route = next(
        r for r in router.routes if getattr(r, "path", "") == "/api/v1/portfolio/performance"
    )
    names = {p.name for p in route.dependant.query_params}
    assert {"mirr_finance_rate", "mirr_reinvestment_rate"} <= names
    for param in route.dependant.query_params:
        if param.name in ("mirr_finance_rate", "mirr_reinvestment_rate"):
            assert param.field_info.default is None
            assert param.field_info.description


def test_the_service_forwards_the_overrides_to_the_payload():
    """Un paramètre accepté par la route et perdu en route serait muet.

    Le chemin de REFUS est choisi exprès : c'est le plus court, et c'est celui
    où un paramètre oublié serait le plus difficile à voir — le payload a déjà
    un `unavailable_reason` qui attire l'œil.
    """
    from app.services.portfolio_service import PortfolioService

    terminal, valuation = _terminal()

    class _Service(PortfolioService):
        def __init__(self) -> None:
            super().__init__(cache=None, fx=None, yfinance=None)

        async def get_portfolio_history(self, db: Any, *, until: date | None = None):
            return {"points": [], "unavailable_reason": "no_transaction"}

        async def _load_transactions(self, db: Any):
            return FIXTURE["transactions"]

        async def get_portfolio_summary(self, db: Any, *, valuation_date: date | None = None):
            return {
                "totals": {
                    "xirr": 0.5,
                    "xirr_valuation_date": valuation.isoformat(),
                    "current_value_eur": terminal,
                }
            }

    out = asyncio.run(
        _Service().get_portfolio_performance(
            None, None, as_of=date(2026, 9, 16),
            mirr_finance_rate=0.07, mirr_reinvestment_rate=0.09,
        )
    )
    money = out["money_weighted"]
    assert money["mirr_finance_rate"] == 0.07
    assert money["mirr_finance_rate_overridden"] is True
    assert money["mirr_reinvestment_rate"] == 0.09
    assert money["mirr_reinvestment_rate_overridden"] is True
    # ET LE REFUS RESTE NOMMÉ. Ce chemin passe DÉLIBÉRÉMENT une liste de flux
    # VIDE à `build_performance` (comportement antérieur à ce lot, inchangé),
    # donc le seul montant restant est la valeur terminale : un flux positif,
    # aucun négatif. Le MIRR refuse, et il dit lequel des deux manque plutôt
    # que de servir le rendement d'un portefeuille qui n'aurait rien acheté.
    assert money["mirr"] is None
    assert money["mirr_unavailable_reason"] == mirr_module.REASON_NO_NEGATIVE_FLOW
    # Les taux restent servis dans le refus : l'appelant doit pouvoir ranger
    # la réponse sous l'hypothèse qu'il a demandée.
    assert money["mirr_finance_rate"] == 0.07


# ---------------------------------------------------------------------------
# 6. AUCUN CHIFFRE SERVI SANS SA MESURE COMMITÉE
# ---------------------------------------------------------------------------


def _mirr_paragraph(text: str, start: str, stop: str) -> str:
    """Le paragraphe MIRR d'un texte qui parle aussi d'autre chose.

    La description de l'outil MCP et celle de la route servent d'autres
    chiffres, mesurés ailleurs (`docs/risk-performance.md`). Les passer dans
    le contrôle les ferait exiger une entrée dans le document du MIRR, où ils
    n'ont rien à faire.

    **Et ce découpage a trouvé un chiffre périmé dans le texte d'à côté** : la
    description MCP annonce « +316 % de variation de valeur pour +23,8 % de
    TWR », mesuré le 2026-09-16, là où la production du 2026-10-09 sert
    338,88 % et 30,64 %. Mesuré, laissé en place — c'est une autre case et un
    autre lot, et le corriger ici le corrigerait à un endroit sur deux.
    """
    assert start in text, start
    assert stop in text, stop
    return text[text.index(start): text.index(stop)]


def _mcp_performance_description() -> str:
    """La description de l'outil MCP, telle qu'elle est SERVIE.

    Pas la docstring relue à la main : l'objet que `list_tools` rend, parce
    que c'est lui que l'agent reçoit.
    """
    from app.mcp_server import build_server

    tools = asyncio.run(build_server().list_tools())
    tool = next(t for t in tools if t.name == "portfolio_performance")
    return _mirr_paragraph(
        tool.description or "", "TROIS MESURES DE RENDEMENT", "CHAQUE RATIO A SON SEUIL"
    )


def _route_performance_description() -> str:
    from app.routes.portfolio import router

    route = next(
        r for r in router.routes if getattr(r, "path", "") == "/api/v1/portfolio/performance"
    )
    parts = [
        _mirr_paragraph(
            route.description or "",
            "**TROIS mesures de rendement",
            "**Les rendements sont corrigés des flux du jour**",
        )
    ]
    for param in route.dependant.query_params:
        if param.name.startswith("mirr_"):
            parts.append(param.field_info.description or "")
    return "\n".join(parts)


def _mirr_assumptions() -> str:
    return "\n".join(a for a in pp.ASSUMPTIONS if "MIRR" in a)


def _served_texts() -> dict[str, str]:
    return {
        "docstring du module mirr": mirr_module.__doc__ or "",
        "docstring de mirr.mirr": mirr_module.mirr.__doc__ or "",
        "docstring de mirr.build_payload": mirr_module.build_payload.__doc__ or "",
        "méthode de l'hypothèse €STR": mirr_module.ESTR_ASSUMPTION["method"],
        "hypothèses MIRR de /performance": _mirr_assumptions(),
        "note mirr_vs_xirr servie": _block()["mirr_vs_xirr_note"],
        "docstring de money_weighted_with_mirr": pp.money_weighted_with_mirr.__doc__ or "",
        "description de la route": _route_performance_description(),
        "description de l'outil MCP": _mcp_performance_description(),
    }


def test_every_mirr_figure_SERVED_has_its_MEASUREMENT():
    """Tout pourcentage à la française servi par ce lot est dans la mesure.

    Reprise de la FORME de
    `test_dcf.py::test_every_working_capital_figure_SERVED_has_its_MEASUREMENT` :
    **aucune liste de nombres à maintenir.** Le test balaie par regex les
    textes RÉELLEMENT servis — OpenAPI réelle et `list_tools()`, pas des
    docstrings relues — et exige que chaque pourcentage se retrouve
    littéralement dans le document de mesure. Ajouter un chiffre quelque part
    sans le mesurer casse ce test.

    Le motif exige une VIRGULE décimale : « 0.03 = 3 % », qui dit une unité et
    non une mesure, n'entre pas dans le contrôle. C'est voulu — un exemple
    d'unité n'a rien à mesurer.
    """
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")

    found = 0
    for where, text in _served_texts().items():
        for figure in sorted(set(FR_PERCENT.findall(text))):
            found += 1
            assert figure in measurement, (
                f"{figure} est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )
    # Si plus aucun texte ne sert de chiffre, ce test ne garde plus rien.
    assert found >= 3, found


def test_the_served_texts_NAME_the_document_that_measures_them():
    """Un chiffre corrigé à cinq endroits sur six est pire qu'avant."""
    measurement = _served_texts()
    citing = [
        "docstring du module mirr",
        "hypothèses MIRR de /performance",
        "note mirr_vs_xirr servie",
        "description de la route",
        "description de l'outil MCP",
    ]
    for where in citing:
        assert MEASUREMENT_DOC in measurement[where], where
    # L'hypothèse ne cite pas le document dans sa PHRASE : elle le porte dans
    # un CHAMP, `measurement_doc`, servi à côté de sa valeur. Un chemin dans
    # une phrase se lit, un chemin dans un champ se suit — et c'est ce champ
    # que le consommateur machine utilisera.
    assert _block()["mirr_rate_assumption"]["measurement_doc"] == MEASUREMENT_DOC


def test_the_probe_is_POSITIONAL_and_names_its_four_measures():
    """La sonde se rejoue `measure_mirr identity`, pas `--mesure identity`."""
    source = (REPO_ROOT / PROBE).read_text(encoding="utf-8")
    assert 'add_argument("mesure"' in source
    assert "--mesure" not in source
    for name in ("identity", "sensitivity", "prod", "all"):
        assert f'"{name}"' in source, name
    # LECTURE SEULE : une sonde qui écrit en base est une sonde qui casse.
    for forbidden in ("INSERT", "UPDATE", "create_all", "DELETE"):
        assert f"{forbidden} " not in source.upper().replace("AUCUN ", "")


# ---------------------------------------------------------------------------
# 7. ZÉRO VERDICT — et le contrôle est mécanique
# ---------------------------------------------------------------------------


def test_no_served_text_of_this_lot_carries_a_JUDGEMENT_word():
    """Les 21 mots que `check:benchmark` interdit côté front, par FRONTIÈRE de mot.

    Recherche par frontière et non par sous-chaîne, pour la même raison que
    côté front : une recherche de sous-chaîne verrait « achat » dans
    « rachats », et « vendre » dans « revendre ».
    """
    for where, text in _served_texts().items():
        for word in FORBIDDEN_WORDS:
            pattern = re.compile(rf"(^|[^\w]){re.escape(word)}", re.IGNORECASE | re.UNICODE)
            assert not pattern.search(text), f"« {word} » apparaît dans {where}"


def test_no_served_text_RANKS_the_three_measures():
    """La conséquence arithmétique du MIRR invite exactement à ces mots.

    Un réinvestissement à 2,09 % face à un taux interne de 32,26 % fait sortir
    le MIRR très en dessous du XIRR. C'est mécanique, et le payload doit le
    dire sans jamais conclure qu'une mesure est meilleure qu'une autre ni
    qu'un rendement est décevant.
    """
    for where, text in _served_texts().items():
        for word in FORBIDDEN_COMPARISONS:
            pattern = re.compile(rf"(^|[^\w]){re.escape(word)}", re.IGNORECASE | re.UNICODE)
            assert not pattern.search(text), f"« {word} » apparaît dans {where}"


def test_the_payload_SAYS_that_the_gap_measures_the_assumption_and_nothing_else():
    """Un écart servi sans sa lecture serait lu comme un classement.

    C'est la moitié positive du test précédent : interdire les mots de
    jugement ne suffit pas, il faut que la phrase juste soit là.
    """
    note = _block()["mirr_vs_xirr_note"]
    assert "hypothèse" in note.lower()
    assert "ne se réconcilient pas" in note
    assert "ne se classent pas" in note
    # La phrase doit nommer l'identité qui fonde la lecture.
    assert "le MIRR vaut le XIRR" in note
    # Et le bloc doit servir l'écart, pas seulement en parler.
    assert isinstance(_block()["mirr_vs_xirr_pp"], float)


def test_the_note_of_money_weighted_names_the_THREE_measures():
    """Elle ne disait que TWR/XIRR : le MIRR devait rejoindre la même phrase."""
    from app.services.portfolio_service import PortfolioService

    class _Mute(PortfolioService):
        def __init__(self) -> None:  # noqa: D107 — aucune dépendance à monter
            pass

        async def get_portfolio_summary(self, db: Any, *, valuation_date: date | None = None):
            raise RuntimeError("muet")

    block = asyncio.run(_Mute()._money_weighted_block(None))
    assert "MIRR" in block["note"]
    assert "XIRR" in block["note"]
    assert "TWR" in block["note"]
    assert "TROIS" in block["note"]
    # Même muet, le bloc nomme sa raison et ne fabrique pas de terminal.
    assert block["xirr_unavailable_reason"] == "summary_unavailable"
    assert block["terminal_value_eur"] is None
