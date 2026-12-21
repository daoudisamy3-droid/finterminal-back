"""D236-5 — la règle de surveillance des lignes Yahoo, verrouillée.

Les quatre critères de `docs/phase0/surveillance-lignes-yahoo.md` ont été jugés
sur un gel de 11 titres. Ces tests verrouillent la règle TELLE QU'ELLE A ÉTÉ
JUGÉE, plus le cas limite trouvé en rejouant ce gel à travers le module.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import yf_fundamentals as yff
from app.services.yahoo_line_watch import (
    FRAMES,
    MIN_SYMBOLS_READ,
    REASON_THIN_PANEL,
    build_rows,
    disappeared,
    watched_labels,
)

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "surveillance-lignes-yahoo.json"
_FRAME_NAMES = {
    "income_annual": "income:annual",
    "balance_annual": "balance:annual",
    "cashflow_annual": "cashflow:annual",
    "income_quarterly": "income:quarterly",
}


def _gel() -> tuple[dict, list[str]]:
    raw = json.loads(GEL.read_text(encoding="utf-8"))
    readings, errors = {}, []
    for symbol, frames in raw["rows"].items():
        out, failed = {}, False
        for old, new in _FRAME_NAMES.items():
            frame = frames.get(old) or {}
            if frame.get("error"):
                failed = True
                continue
            out[new] = frame.get("lines") or {}
        readings[symbol] = out
        if failed and not out:
            errors.append(symbol)
    return readings, errors


def _state(**lines):
    return {label: {"2025-12-31": value} for label, value in lines.items()}


def test_the_watched_labels_are_derived_from_the_chains_not_copied():
    """Un libellé ajouté à une chaîne est surveillé sans que personne y pense."""
    income = watched_labels(yff.INCOME)
    for label in yff.WATCHED_INCOME_LINES:
        assert label in income
    assert "Total Operating Income As Reported" in income
    assert len(income) == len(set(income)), "aucun libellé en double"
    assert watched_labels(yff.BALANCE) and watched_labels(yff.CASHFLOW)
    assert set(income).isdisjoint(watched_labels(yff.BALANCE))


def test_the_four_frames_cover_the_three_statements_and_the_quarters():
    assert len(FRAMES) == 4
    assert {(s, f) for s, f, _ in FRAMES} == {
        (yff.INCOME, "annual"),
        (yff.BALANCE, "annual"),
        (yff.CASHFLOW, "annual"),
        (yff.INCOME, "quarterly"),
    }


def test_the_rule_reproduces_the_measurement_on_the_frozen_panel():
    """C1, C2 et C3 rejoués : la règle écrite est celle qui a été jugée.

    Mesuré le 2026-12-20 à 23:13 UTC : les six lignes de D236 signalées en
    annuel ET en trimestriel, aucune des 57 autres, et 11 / 11 / 11 / 10 titres
    lus — le dernier parce que `RIO` n'a pas de trimestres chez Yahoo.
    """
    readings, errors = _gel()
    rows = build_rows(readings, read_errors=errors)
    assert len(rows) == 69, "69 libellés sur quatre cadres"

    six = set(yff.WATCHED_INCOME_LINES)
    by_frame = {}
    for row in rows:
        by_frame.setdefault((row.statement, row.frequency), []).append(row)

    assert {k: v[0].symbols_read for k, v in by_frame.items()} == {
        (yff.INCOME, "annual"): 11,
        (yff.BALANCE, "annual"): 11,
        (yff.CASHFLOW, "annual"): 11,
        (yff.INCOME, "quarterly"): 10,
    }
    for (statement, _frequency), group in by_frame.items():
        absent = {r.label for r in group if r.absent_everywhere}
        if statement == yff.INCOME:
            assert absent == six, "C1 : les six, et rien d'autre"
        else:
            assert absent == set(), "C2 : aucun faux cri hors du compte de résultat"


def test_an_entire_statement_gone_is_a_thin_panel_and_NOT_seventeen_alarms():
    """Le cas limite qui a fait refuser de compter un état VIDE comme lu.

    Le jour où Yahoo cesse de servir un état entier, les onze titres rendent
    onze états vides. Les compter comme lus signalerait les dix-sept libellés
    « absente partout » d'un coup — la fausse alerte la plus bruyante possible,
    et pointant la mauvaise cause. Hors du dénominateur, le minimum de titres
    mord et le verdict devient `panel_insuffisant`, qui est la vérité.
    """
    readings = {f"T{i}": {f"{s}:{f}": {} for s, f, _ in FRAMES} for i in range(11)}
    rows = build_rows(readings)
    assert all(r.symbols_read == 0 for r in rows)
    assert all(r.absent_everywhere is None for r in rows), "jamais un verdict fabriqué"
    assert all(r.unavailable_reason == REASON_THIN_PANEL for r in rows)


def test_a_symbol_without_quarters_leaves_only_that_frame():
    """`RIO` sort du trimestriel sans sortir de l'annuel."""
    served = _state(**{label: 1.0 for label in watched_labels(yff.INCOME)})
    readings = {
        f"T{i}": {
            "income:annual": served,
            "balance:annual": _state(**{l: 1.0 for l in watched_labels(yff.BALANCE)}),
            "cashflow:annual": _state(**{l: 1.0 for l in watched_labels(yff.CASHFLOW)}),
            "income:quarterly": served if i else {},
        }
        for i in range(6)
    }
    rows = {(r.statement, r.frequency): r for r in build_rows(readings)}
    assert rows[(yff.INCOME, "annual")].symbols_read == 6
    assert rows[(yff.INCOME, "quarterly")].symbols_read == 5


def test_a_zero_is_a_value_and_a_nan_is_not():
    """Yahoo sert ses états en DataFrame : une ligne vide arrive en `NaN`."""
    labels = watched_labels(yff.INCOME)
    readings = {
        f"T{i}": {
            "income:annual": {labels[0]: {"a": 0.0}, labels[1]: {"a": float("nan")}},
            "balance:annual": {},
            "cashflow:annual": {},
            "income:quarterly": {},
        }
        for i in range(MIN_SYMBOLS_READ)
    }
    rows = {r.label: r for r in build_rows(readings) if r.statement == yff.INCOME
            and r.frequency == "annual"}
    assert rows[labels[0]].absent_everywhere is False, "un 0 est une valeur"
    assert rows[labels[1]].absent_everywhere is True, "un NaN n'en est pas une"


def test_a_symbol_whose_read_raised_is_never_counted_as_an_absent_line():
    """Une panne de réseau ne doit pas se lire comme une disparition chez Yahoo."""
    labels = watched_labels(yff.INCOME)
    full = {label: {"a": 1.0} for label in labels}
    readings = {f"T{i}": {"income:annual": full} for i in range(5)}
    readings["KO1"] = {"income:annual": {}}
    rows = {r.label: r for r in build_rows(readings, read_errors=["KO1"])
            if r.statement == yff.INCOME and r.frequency == "annual"}
    assert rows[labels[0]].symbols_read == 5
    assert rows[labels[0]].absent_everywhere is False


@pytest.mark.parametrize("read", [0, 1, MIN_SYMBOLS_READ - 1])
def test_under_the_minimum_no_verdict_is_rendered(read):
    """`null`, jamais `false` : « on n'a pas pu juger » n'est pas « tout va bien »."""
    readings = {f"T{i}": {"income:annual": {"Total Revenue": {"a": 1.0}}} for i in range(read)}
    rows = [r for r in build_rows(readings) if r.statement == yff.INCOME
            and r.frequency == "annual"]
    assert all(r.absent_everywhere is None for r in rows)
    assert all(r.unavailable_reason == REASON_THIN_PANEL for r in rows)


class _Row:
    def __init__(self, label, absent, statement=yff.INCOME, frequency="annual"):
        self.statement, self.frequency, self.label = statement, frequency, label
        self.absent_everywhere = absent


def test_a_line_disappears_only_if_it_was_served_before():
    before = [_Row("Total Revenue", False), _Row("EBITDA", True)]
    now = [_Row("Total Revenue", True), _Row("EBITDA", True)]
    assert disappeared(before, now) == [(yff.INCOME, "annual", "Total Revenue")]


def test_a_line_unknown_to_the_previous_pass_has_not_disappeared():
    """Une surveillance qui crie sur sa propre première lecture crie sur elle-même."""
    assert disappeared([], [_Row("Total Revenue", True)]) == []


def test_an_unjudged_pass_fabricates_no_disappearance():
    """Le minimum de titres, appliqué au rapprochement."""
    assert disappeared([_Row("Total Revenue", None)], [_Row("Total Revenue", True)]) == []
    assert disappeared([_Row("Total Revenue", False)], [_Row("Total Revenue", None)]) == []


# --------------------------------------------------------------------------
# Le câblage : la table, son seuil, son étape et son surveillant partent
# ENSEMBLE (règle 3 du dépôt). Un seul des quatre manquant, et la surveillance
# existe sans que personne la lise — le défaut même que D236-5 ferme.
# --------------------------------------------------------------------------


def test_the_surveillance_is_a_SECOND_STEP_and_costs_no_new_railway_service():
    from app.services.scheduled_refresh import JOBS

    job = JOBS["estimates"]
    assert job.steps == (
        ("scripts.snapshot_estimates",),
        ("scripts.watch_yahoo_lines",),
    ), "la capture d'abord : un jour manqué ne s'y rattrape pas"
    assert job.cron == "0 22 * * *"


def test_the_table_its_threshold_and_both_registries_went_in_together():
    from app import config
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    assert "yahoo_line_watch" in _FRESHNESS_SOURCES
    assert "yahoo_line_watch" in _SNAPSHOT_COLUMNS
    assert config.FRESHNESS_MAX_AGE_DAYS["yahoo_line_watch"] == 3
    assert (
        config.FRESHNESS_MAX_AGE_DAYS["yahoo_line_watch"]
        == config.FRESHNESS_MAX_AGE_DAYS["analyst_estimates_capture"]
    ), "même job, même cadence, donc même seuil"


@pytest.mark.parametrize(
    "block, expected",
    [
        ({}, None),
        ({"checked_on": None}, None),
        ({"checked_on": "2026-12-21", "disappeared": None}, None),
        (
            {
                "checked_on": "2026-12-21",
                "disappeared": [],
                "absent_everywhere": ["income/annual/EBITDA"],
                "not_judged": [],
            },
            False,
        ),
        (
            {
                "checked_on": "2026-12-21",
                "disappeared": ["income/annual/EBITDA"],
                "absent_everywhere": ["income/annual/EBITDA"],
                "not_judged": [],
            },
            True,
        ),
    ],
)
def test_only_a_NEW_disappearance_turns_the_service_red(block, expected):
    """Une panne qui dure est servie et journalisée, mais ne rougit pas.

    Un rouge que personne ne peut éteindre en relançant quoi que ce soit est
    l'alarme que `health.py` nomme destructrice de toutes les autres — même
    décision que l'arriéré amont, et pour la même raison.
    """
    from scripts.check_schedules import yahoo_lines_state

    verdict, line = yahoo_lines_state(block)
    assert verdict is expected
    assert line.startswith("lignes Yahoo | ")
    if expected:
        assert "income/annual/EBITDA" in line


def test_a_line_absent_for_weeks_is_still_NAMED_even_though_it_is_not_an_alert():
    from scripts.check_schedules import yahoo_lines_state

    _verdict, line = yahoo_lines_state(
        {
            "checked_on": "2026-12-21",
            "disappeared": [],
            "absent_everywhere": [f"income/annual/{l}" for l in yff.WATCHED_INCOME_LINES],
            "not_judged": [],
        }
    )
    assert "6 absente(s) partout" in line, "rien n'est masqué, seul le rouge est retenu"


def test_the_health_block_reads_what_the_table_holds():
    """Bout en bout sur une base jetable : deux passages, une disparition."""
    import asyncio

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.db.models import Base, YahooLineWatch
    from app.routes import health as health_module

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    def row(day, label, absent, **kw):
        return YahooLineWatch(
            checked_on=day, statement="income", frequency="annual", label=label,
            symbols_read=kw.get("read", 11), symbols_serving=0 if absent else 3,
            absent_everywhere=absent, unavailable_reason=kw.get("reason"),
            read_errors='["KO1"]',
        )

    async def scenario():
        from datetime import date as _date

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as session:
            session.add_all([
                row(_date(2026, 12, 20), "EBITDA", False),
                row(_date(2026, 12, 20), "Total Revenue", True),
                row(_date(2026, 12, 21), "EBITDA", True),
                row(_date(2026, 12, 21), "Total Revenue", True),
                row(_date(2026, 12, 21), "Basic EPS", None, read=2, reason=REASON_THIN_PANEL),
            ])
            await session.commit()
        return await health_module._yahoo_lines()

    previous = health_module.engine
    health_module.engine = engine
    try:
        block = asyncio.run(scenario())
    finally:
        health_module.engine = previous

    assert block["checked_on"] == "2026-12-21"
    assert block["previous_checked_on"] == "2026-12-20"
    assert block["disappeared"] == ["income/annual/EBITDA"], (
        "`Total Revenue` était DÉJÀ absente la veille : elle n'a pas disparu aujourd'hui"
    )
    assert block["absent_everywhere"] == [
        "income/annual/EBITDA",
        "income/annual/Total Revenue",
    ]
    assert block["not_judged"] == ["income/annual/Basic EPS"]
    assert block["read_errors"] == ["KO1"]
    assert block["max_age_days"] == 3


def test_the_health_block_says_null_rather_than_an_empty_list_without_a_base():
    """« On n'a pas pu lire » n'est pas « rien à signaler »."""
    import asyncio

    from app.routes import health as health_module

    previous = health_module.engine
    health_module.engine = None
    try:
        block = asyncio.run(health_module._yahoo_lines())
    finally:
        health_module.engine = previous
    assert block["absent_everywhere"] is None
    assert block["disappeared"] is None
    assert block["checked_on"] is None
    assert block["max_age_days"] == 3


def test_a_concept_emptied_by_the_outage_carries_its_REASON_not_just_its_name():
    """D236 (4) hors US : `revenues` avait sa raison, `eps_diluted` n'en avait aucune.

    Mesuré le 2026-12-21 sur `AIXA.DE` : `coverage.missing_concepts` nommait bien
    `eps_diluted`, et `coverage.notes` n'en disait pas la cause — un lecteur
    voyait le BPA vide sans savoir si le dépôt avait renoncé à le lire, si
    l'émetteur ne le publiait pas, ou si la source avait cessé de le servir.
    Nommer sans expliquer est à mi-chemin du silence que D236-3 a fermé.
    """
    from app.services.yf_fundamentals import build_fundamentals_long

    annee = {"2025-12-31": None}
    income = {
        "Diluted EPS": dict(annee),
        "Basic Average Shares": dict(annee),
        "Diluted Average Shares": dict(annee),
        "Total Operating Income As Reported": {"2025-12-31": 1.0},
    }
    payload = build_fundamentals_long(income, {}, {}, {"longName": "T", "currency": "EUR"})
    notes = payload["coverage"]["notes"]
    raison = [n for n in notes if "ne sert plus la ligne" in n]
    assert raison, "le BPA vide doit porter sa cause, pas seulement son nom"
    note = raison[0]
    assert "`eps_diluted`" in note
    assert "`Diluted EPS`" in note
    assert "eps_diluted" in payload["coverage"]["missing_concepts"]
    # Le libellé cité doit être LU par l'un des concepts cités : `EBITDA` est
    # absente elle aussi, mais aucun concept de `CONCEPTS` ne la lit.
    assert "`EBITDA`" not in note.split("—")[1]
