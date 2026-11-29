"""R34-1a — le jeu reconstruit des états tels que présentés : écrire, ne pas relire, ne rien inventer.

Hors réseau : les lectures SEC sont remplacées par le gel de R34-0
(`docs/phase0/etats-presentes-brut.json`), la base est un vrai moteur SQLite.
L'assemblage lui-même est testé par `test_presented_statements.py` ; ce qui se
teste ici, c'est ce que le JOB en fait.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import config
from app.db.database import Base
from app.db.models import PresentedStatements
from app.services.scheduled_refresh import JOBS, max_interval_between_runs
from scripts import refresh_presented_statements as job

RAW = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "etats-presentes-brut.json"
NOW = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)  # après `READ_RULE_SINCE`
TODAY = NOW.date()


@lru_cache(maxsize=None)
def _raw() -> dict:
    return json.loads(RAW.read_text(encoding="utf-8"))


def _factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class _Sec:
    """La SEC simulée par le gel. Compte les lectures complètes."""

    def __init__(self, *, failing=(), not_filers=("AIXA.DE",)):
        self.reads: list[str] = []
        self.failing = set(failing)
        self.not_filers = set(not_filers)

    def latest(self, symbol: str) -> str:
        if symbol in self.not_filers:
            raise job.NotAnSecFiler(symbol)
        if symbol in self.failing:
            raise ConnectionError("SEC muette")
        return _raw()["symbols"][symbol]["filings"][0]["accession_no"]

    def read(self, symbol: str) -> dict:
        self.reads.append(symbol)
        row = _raw()["symbols"][symbol]
        return {"form": row["form"], "filings": row["filings"]}


def _run(factory, sec, symbols, *, today=TODAY, dry_run=False, force=False) -> int:
    return asyncio.run(job.run(
        session_factory=factory, symbols=symbols, latest=sec.latest, read=sec.read,
        today=today, dry_run=dry_run, force=force, now=NOW,
    ))


def _rows(factory) -> dict[str, PresentedStatements]:
    async def read():
        async with factory() as session:
            return {r.symbol: r for r in (await session.execute(select(PresentedStatements))).scalars()}

    return asyncio.run(read())


def test_writes_the_assembled_statements_and_names_the_filings():
    factory, sec = _factory(), _Sec()
    assert _run(factory, sec, ["EOG", "AIXA.DE"]) == job.EXIT_OK
    rows = _rows(factory)
    assert set(rows) == {"EOG"}  # AIXA.DE ne dépose pas à la SEC : passé, pas un échec
    eog = rows["EOG"]
    assert eog.form == "10-K" and eog.latest_accession == "0000821189-26-000054"
    assert eog.checked_on == eog.computed_on == TODAY
    statements = json.loads(eog.statements)
    rev = next(r for r in statements["IncomeStatement"]["rows"]
               if r["concept"] == "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax")
    assert rev["values"][4] == 19_669_000_000
    assert len(json.loads(eog.filings)) == 5


def test_an_unchanged_latest_filing_is_NOT_reread_only_checked_on_moves():
    """La garde qui rend la cadence hebdomadaire tenable : cinq 20-F de RIO
    coûtent 135 s, pour un dépôt neuf par an."""
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["RIO"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, sec, ["RIO"], today=later) == job.EXIT_OK
    assert sec.reads == ["RIO"]
    row = _rows(factory)["RIO"]
    assert row.checked_on == later and row.computed_on == TODAY
    # --force relit quand même.
    _run(factory, sec, ["RIO"], today=later, force=True)
    assert sec.reads == ["RIO", "RIO"]


def test_a_row_computed_before_the_plain_fact_rule_is_reread_once():
    """D76 : la ligne écrite par le passage du 2026-11-29 à 04:01 UTC porte le
    montant faux ; elle est relue une fois, puis la garde reprend."""
    factory, sec = _factory(), _Sec()
    asyncio.run(job.run(
        session_factory=factory, symbols=["EOG"], latest=sec.latest, read=sec.read, today=TODAY,
        dry_run=False, force=False, now=datetime(2026, 11, 29, 4, 1, tzinfo=timezone.utc),
    ))
    later = TODAY + timedelta(days=7)
    _run(factory, sec, ["EOG"], today=later)
    _run(factory, sec, ["EOG"], today=later + timedelta(days=7))
    assert sec.reads == ["EOG", "EOG"]


def test_a_silent_SEC_keeps_the_old_row_and_exits_1():
    """Un titre que la SEC ne sert pas garde sa ligne d'avant, `checked_on`
    compris : son âge monte. Les autres titres sont écrits."""
    factory = _factory()
    _run(factory, _Sec(), ["EOG", "CRWD"])
    later = TODAY + timedelta(days=7)
    assert _run(factory, _Sec(failing={"EOG"}), ["EOG", "CRWD"], today=later) == job.EXIT_FAILED
    rows = _rows(factory)
    assert rows["EOG"].checked_on == TODAY
    assert rows["CRWD"].checked_on == later


def test_an_unreadable_latest_filing_is_a_failure_not_a_shorter_table():
    factory, sec = _factory(), _Sec()
    broken = {"form": "10-K", "filings": [{"accession_no": "x", "unreadable": True},
                                          *_raw()["symbols"]["EOG"]["filings"][1:]]}
    sec.read = lambda symbol: broken
    assert _run(factory, sec, ["EOG"]) == job.EXIT_FAILED
    assert _rows(factory) == {}


def test_dry_run_writes_nothing():
    factory = _factory()
    assert _run(factory, _Sec(), ["EOG"], dry_run=True) == job.EXIT_OK
    assert _rows(factory) == {}


def test_the_job_is_planned_aged_and_watched_the_three_or_nothing():
    """La règle 3 du dépôt : planification, seuil d'âge dans `/health` ET le
    surveillant qui le lit (il lit `_freshness`, donc entrer dans
    `_FRESHNESS_SOURCES` suffit à être surveillé)."""
    from app.routes.health import _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS

    j = JOBS["presented_statements"]
    assert j.scheduled
    assert j.steps == (("scripts.refresh_presented_statements",),)
    assert _FRESHNESS_SOURCES[j.dataset] is PresentedStatements.checked_on
    assert _SNAPSHOT_COLUMNS[j.dataset] is PresentedStatements.checked_on
    cadence = max_interval_between_runs(j.cron)
    assert cadence == timedelta(days=7)
    assert j.min_interval_days < cadence.days < config.FRESHNESS_MAX_AGE_DAYS[j.dataset]

def test_no_other_scheduled_job_fires_at_the_same_minute_over_two_years():
    """03:00 le dimanche aurait croisé `cvm_bresil` (`0 3 1 6,12 *`) les 1er
    juin et décembre tombant un dimanche : la propriété se vérifie, elle ne se
    lit pas dans les expressions."""
    from app.services.scheduled_refresh import next_run_after

    def fires(cron: str) -> set[datetime]:
        out, moment = set(), datetime(2026, 11, 23, tzinfo=timezone.utc)
        end = moment + timedelta(days=731)
        while (moment := next_run_after(cron, moment)) is not None and moment <= end:
            out.add(moment)
        return out

    ours = fires(JOBS["presented_statements"].cron)
    assert len(ours) >= 104
    for other in JOBS.values():
        if other.scheduled and other.name != "presented_statements":
            assert not ours & fires(other.cron), other.name


def test_no_identity_is_a_config_refusal(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    assert job.main(["--symbols", "EOG", "--dry-run"]) == job.EXIT_CONFIG


def test_the_table_is_born_by_create_all():
    assert "presented_statements" in Base.metadata.tables


# --- D76 : une ligne non ventilée ne porte que des faits sans dimension ------


def _crwd_items():
    """Le bilan tel qu'edgartools 5.49.0 le rend sur le 10-K de CRWD clos le
    2026-01-31 (`0001535527-26-000010`, sonde du 2026-11-29), réduit : deux
    vraies colonnes ; la valeur au 2023-01-31 est le fait VENTILÉ
    « Adjustments », sans fait propre à cette date."""
    cash = {"concept": "us-gaap_Cash", "label": "Cash",
            "values": {"instant_2026-01-31": 1.0, "instant_2025-01-31": 2.0}}
    return [
        cash, {**cash, "concept": "us-gaap_Assets"}, {**cash, "concept": "us-gaap_Liabilities"},
        {"concept": "us-gaap_AdditionalPaidInCapital", "label": "Additional paid-in capital",
         "values": {"instant_2026-01-31": 5694549000, "instant_2025-01-31": 4409503000,
                    "instant_2023-01-31": 29300000},
         "preferred_signs": {"instant_2026-01-31": 1, "instant_2023-01-31": 1}},
        {"concept": "us-gaap_AdditionalPaidInCapital", "label": "Adjustments", "is_dimension": True,
         "values": {"instant_2023-01-31": 29300000, "instant_2025-01-31": 42433000}},
    ]


_CRWD_PLAIN = {
    "us-gaap_Cash": {"instant_2026-01-31": [1.0], "instant_2025-01-31": [2.0]},
    "us-gaap_Assets": {"instant_2026-01-31": [1.0], "instant_2025-01-31": [2.0]},
    "us-gaap_Liabilities": {"instant_2026-01-31": [1.0], "instant_2025-01-31": [2.0]},
    "us-gaap_AdditionalPaidInCapital": {
        "instant_2026-01-31": [5694549000.0], "instant_2025-01-31": [4409503000.0],
    },
}


def test_a_dimensioned_fact_never_fills_a_plain_line_outside_the_columns():
    *_, line, adjustments = job._rows(_crwd_items(), plain=_CRWD_PLAIN)
    assert line["values"] == {"instant_2026-01-31": 5694549000.0, "instant_2025-01-31": 4409503000.0}
    assert line["preferred_signs"] == {"instant_2026-01-31": 1}
    # La ligne ventilée garde ses valeurs : elle est écartée de l'assemblage, pas réécrite.
    assert adjustments["values"] == {"instant_2023-01-31": 29300000.0, "instant_2025-01-31": 42433000.0}


def test_a_plain_fact_outside_the_columns_is_kept():
    plain = {**_CRWD_PLAIN, "us-gaap_AdditionalPaidInCapital": {
        **_CRWD_PLAIN["us-gaap_AdditionalPaidInCapital"], "instant_2023-01-31": [29300000.0]}}
    assert job._rows(_crwd_items(), plain=plain)[3]["values"]["instant_2023-01-31"] == 29300000.0


def test_inside_a_column_a_value_without_its_own_fact_is_kept():
    """EOG, 10-K 2025 : le chiffre d'affaires de contrats n'a aucun fait sans
    dimension ; 22 582 M$ est la somme des quatre produits que l'état présente."""
    items = _crwd_items()[:3] + [{
        "concept": "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax", "label": "Revenues",
        "values": {"instant_2026-01-31": 22582000000, "instant_2025-01-31": 23378000000},
    }]
    assert job._rows(items, plain=_CRWD_PLAIN)[3]["values"] == {
        "instant_2026-01-31": 22582000000.0, "instant_2025-01-31": 23378000000.0}


def test_plain_facts_keeps_only_undimensioned_facts_under_the_statement_concept_name():
    import pandas as pd

    class _X:
        class facts:  # noqa: N801 - la forme d'edgartools : x.facts.query().to_dataframe()
            @staticmethod
            def query():
                class _Q:
                    @staticmethod
                    def to_dataframe():
                        return pd.DataFrame([
                            {"concept": "us-gaap:AdditionalPaidInCapital", "period_key": "instant_2026-01-31",
                             "numeric_value": 5694549000.0, "is_dimensioned": False},
                            {"concept": "us-gaap:AdditionalPaidInCapital", "period_key": "instant_2023-01-31",
                             "numeric_value": 29300000.0, "is_dimensioned": True},
                            {"concept": "dei:EntityRegistrantName", "period_key": "duration_x",
                             "numeric_value": float("nan"), "is_dimensioned": False},
                        ])
                return _Q

    assert job._plain_facts(_X) == {"us-gaap_AdditionalPaidInCapital": {"instant_2026-01-31": [5694549000.0]}}


def test_without_facts_the_rows_are_read_as_before():
    assert job._rows(_crwd_items())[3]["values"]["instant_2023-01-31"] == 29300000.0


# --- D78 : la lecture dit quelles valeurs sont des sommes de la bibliothèque --


def test_a_value_without_its_own_fact_is_named_computed():
    items = _crwd_items()[:3] + [{
        "concept": "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax", "label": "Revenues",
        "values": {"instant_2026-01-31": 22582000000, "instant_2025-01-31": 23378000000},
    }]
    rows = job._rows(items, plain=_CRWD_PLAIN)
    assert rows[3]["computed"] == ["instant_2026-01-31", "instant_2025-01-31"]
    assert rows[0]["computed"] == []
    # Une ligne ventilée n'est pas assemblée : rien à marquer.
    assert "computed" not in job._rows(_crwd_items(), plain=_CRWD_PLAIN)[4]


def test_without_facts_nothing_is_named_computed():
    assert "computed" not in job._rows(_crwd_items())[3]


_INSTANCE = """<?xml version="1.0" encoding="utf-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
  <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
  <xbrli:unit id="shares"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
  <xbrli:unit id="usdPerShare"><xbrli:divide>
    <xbrli:unitNumerator><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unitNumerator>
    <xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator>
  </xbrli:divide></xbrli:unit>
</xbrli:xbrl>"""


def test_a_per_share_unit_keeps_its_denominator():
    """D79 : edgartools rend le bénéfice par action d'EOG en `USD` (la mesure du
    numérateur) ; l'unité se lit dans le document déposé."""
    assert job._document_units(_INSTANCE) == {"usd": "USD", "shares": "shares", "usdPerShare": "USD/shares"}


def test_each_value_carries_the_unit_of_its_own_period_or_nothing():
    items = _crwd_items()[:3]
    items[0] = {**items[0], "units": {"instant_2026-01-31": "usd", "instant_2025-01-31": "inconnue"}}
    rows = job._rows(items, plain=_CRWD_PLAIN, units={"usd": "USD"})
    assert rows[0]["units"] == {"instant_2026-01-31": "USD", "instant_2025-01-31": None}
    # Lecture sans unité : null, jamais la devise de la ligne voisine.
    assert rows[1]["units"] == {"instant_2026-01-31": None, "instant_2025-01-31": None}
    # Sans table d'unités, rien n'est ajouté.
    assert "units" not in job._rows(items, plain=_CRWD_PLAIN)[0]


def test_a_row_written_without_the_units_is_reread_once():
    """D79 : la ligne écrite avant la règle ne porte pas `units`."""
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["EOG"])

    async def strip():
        async with factory() as session:
            row = await session.get(PresentedStatements, "EOG")
            st = json.loads(row.statements)
            for table in st.values():
                for line in table["rows"]:
                    line.pop("units", None)
            row.statements = json.dumps(st, separators=(",", ":"))
            await session.commit()

    asyncio.run(strip())
    later = TODAY + timedelta(days=7)
    _run(factory, sec, ["EOG"], today=later)
    _run(factory, sec, ["EOG"], today=later + timedelta(days=7))
    assert sec.reads == ["EOG", "EOG"]


def test_a_row_written_without_the_computed_mark_is_reread_once():
    """D78 : une ligne écrite avant la règle ne porte pas `computed` ; elle est
    relue une fois, quel que soit le jour où la règle est déployée."""
    factory, sec = _factory(), _Sec()
    _run(factory, sec, ["EOG"])

    async def strip():
        async with factory() as session:
            row = await session.get(PresentedStatements, "EOG")
            st = json.loads(row.statements)
            for table in st.values():
                for line in table["rows"]:
                    line.pop("computed", None)
            row.statements = json.dumps(st)
            await session.commit()

    asyncio.run(strip())
    later = TODAY + timedelta(days=7)
    _run(factory, sec, ["EOG"], today=later)
    _run(factory, sec, ["EOG"], today=later + timedelta(days=7))
    assert sec.reads == ["EOG", "EOG"]
