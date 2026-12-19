"""D220-5 : l'unité imprimée en tête de colonne dément une mesure balisée à une autre échelle.

En-têtes et montants relevés à la SEC (`docs/phase0/unite-en-tete.md`).
"""

from __future__ import annotations

import importlib

import pytest
from lxml import html

from app.services import governance


@pytest.mark.parametrize("header,printed,scale,wrong", [
    ("CSM: Adjusted EBITDA in millions(4)", "143.5", 0, True),  # Kelly
    ("Adjusted EBITDA(in Thousands)($)", "161,546", 0, True),  # LSB
    ("Adjusted EBITDA (millions)8", "300.22", 0, True),  # RadNet
    ("Adjusted EBITDA(6) ($ Millions)", "492", 0, True),  # Visteon
    ("Company Selected Measure:Adjusted EBITDA ($000) (5)", "82,372", 0, True),  # IBEX
    ("Adjusted EBITDAR ($M) (4)", "709", 0, True),  # Ardent
    ("SemtechNon-GAAPOperatingIncome($ Thousands)(6)", "201,051", 3, False),
    ("PBT ($)(in 000s)(7)", "42,163", 3, False),
    ("Adjusted EBITDA (10)", "13,257,035", 0, False),  # aucune unité dite
    ("Diluted EPS (6) (m)", "1.83", 0, False),  # RBB, un appel de note
    ("(in millions, except per share) Adjusted EPS", "8.72", 0, False),
    ("(in thousands) Return on Equity (%)", "12.5", -2, False),
    ("Revenue (in thousands, $ in millions)", "161,546", 0, False),  # se contredit
    ("Company-Selected Measure (in millions)", "62,000,000", 0, False),  # déjà en dollars
])
def test_the_printed_unit_against_the_tag(header, printed, scale, wrong):
    assert governance.contradicts_printed_unit(printed, scale, [header]) is wrong


def test_the_amounts_above_are_not_headers():
    """Un pourcentage dans une ligne du dessus ne cache pas l'unité ; « 62,000,000 » n'en est pas une."""
    assert governance.contradicts_printed_unit("474", 0, ["Adjusted EBITDA", "($ Millions)", "12.5 %", "492"])
    assert governance.contradicts_printed_unit("474", 0, ["Adjusted EBITDA", "(000)", "492"])
    assert not governance.contradicts_printed_unit("26", 0, ["Operational EBITDA", "62,000,000"])


TABLE = """<table>
<tr><td rowspan="2">Year</td><td colspan="2">Paid (in thousands)</td><td rowspan="2">Adjusted EBITDA ($ Millions)</td></tr>
<tr><td>CEO</td><td>Others</td></tr>
<tr><td>2025</td><td>1</td><td><ix:nonFraction name="ecd:CoSelectedMeasureAmt" scale="3">7</ix:nonFraction></td>
<td>$<ix:nonFraction name="ecd:CoSelectedMeasureAmt" scale="0">492</ix:nonFraction></td></tr>
<tr><td>2024</td><td>1</td><td>2</td>
<td>(<ix:nonFraction name="ecd:CoSelectedMeasureAmt" scale="6">474</ix:nonFraction>)</td></tr>
</table><p><ix:nonFraction name="ecd:CoSelectedMeasureAmt" scale="0">12</ix:nonFraction></p>"""


def test_the_header_is_the_one_of_its_own_column():
    """Les cases sur deux lignes décalent la seconde : 7 est bien sous « in thousands »."""
    assert governance.measures_off_printed_unit(html.fromstring(f"<div>{TABLE}</div>")) == {492.0}
    assert governance.measures_off_printed_unit(None) == set()


def test_it_is_withheld_and_named():
    years = [{**dict.fromkeys(governance._PVP_COLUMNS), "peos": None, "peos_combined": None,
              "peo_total_comp": None, "neo_avg_total_comp": None, "fiscal_year_end": f"{y}-12-31",
              "company_selected_measure_value": v} for y, v in ((2024, 474000000.0), (2025, -492.0), (2026, None))]
    got = governance.withhold_misscaled(years, {}, [], False, {492.0})
    assert [(y["company_selected_measure_value"], y["scale_errors"]) for y in got] == [
        (474000000.0, []), (None, ["company_selected_measure_value"]), (None, [])]


@pytest.mark.parametrize("panel,circulars,withheld,named", [
    ("lu", 528, 8, {"VISTEON CORP", "CREDIT ACCEPTANCE CORP", "IBEX LIMITED"}),
    ("neuf", 344, 22, {"MONGODB, INC.", "ULTA BEAUTY, INC.", "N-able, Inc."}),
])
def test_the_frozen_circulars(panel, circulars, withheld, named):
    probe = importlib.import_module("scripts.measure_unite_en_tete")
    got = probe.analyse(panel)
    assert (got["circulars"], len(got["withheld"])) == (circulars, withheld)
    assert got["equal_but_withheld"] == 0 and got["kept"] == {}
    assert named <= set(got["withheld"])
