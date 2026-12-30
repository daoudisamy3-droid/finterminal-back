"""Tests de la logique gouvernance (DEF 14A).

Aucun réseau. Toutes les fixtures sont des valeurs RÉELLES capturées sur
EDGAR le 2026-08-18 via edgartools 5.49.0 — y compris, et surtout, les
valeurs cassées : ce sont elles que le module doit intercepter.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import lxml.html
import pytest

from app.exceptions import SourceUnavailableError, TickerNotFoundError
from app.services import governance
from app.services.edgar import EDGARService, _fetch_governance_sync, _records
from tests.conftest import FakeCache


def run(coro: Any) -> Any:
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Fixtures réelles — valeurs capturées sur EDGAR, non retouchées.
# ---------------------------------------------------------------------------

# AAPL, DEF 14A du 2026-01-08 : le cas nominal. Ratio 533, et 74 294 811 /
# 139 483 = 532,6 — le recoupement passe.
AAPL_PAY_RATIO = {
    "ratio": 533,
    "ceo_compensation": 74294811,
    "median_employee_compensation": 139483,
    "peo_total_comp": 74294811.0,
}

# NVDA, DEF 14A du 2026-05-12 : `ceo_compensation` contient en réalité la
# MÉDIANE des salariés (282 050), alors que le CEO a touché 36 343 830.
NVDA_PAY_RATIO = {
    "ratio": 129,
    "ceo_compensation": 282050,
    "median_employee_compensation": None,
    "peo_total_comp": 36343830.0,
}

# CRWD, DEF 14A du 2026-05-05 : facteur 10 exact entre les deux lectures du
# même chiffre. Impossible de savoir laquelle est la bonne.
CRWD_PAY_RATIO = {
    "ratio": 1391,
    "ceo_compensation": 24757914,
    "median_employee_compensation": None,
    "peo_total_comp": 247579143.0,
}

# RDDT, DEF 14A du 2026-04-23 : les composantes concordent entre elles
# (3 101 009 = peo_total_comp) mais pas avec le ratio publié — 3 contre 11,3.
RDDT_PAY_RATIO = {
    "ratio": 3,
    "ceo_compensation": 3101009,
    "median_employee_compensation": 274953,
    "peo_total_comp": 3101009.0,
}

# JPM, DEF 14A du 2026-04-06 : écart de 0,03 % entre les deux lectures — un
# arrondi de publication, pas une incohérence. Doit passer.
JPM_PAY_RATIO = {
    "ratio": 363,
    "ceo_compensation": 40644723,
    "median_employee_compensation": 111905,
    "peo_total_comp": 40632724.0,
}

# Forme RÉELLE du tableau `pay_vs_performance` : 7 colonnes, et AUCUN total.
# Les totaux vivent dans `executive_compensation`, ci-dessous.
AAPL_PVP_ROWS = [
    {
        "fiscal_year_end": "2021-09-25",
        "peo_actually_paid_comp": 311845801.0,
        "neo_avg_actually_paid_comp": 75307922.0,
        "total_shareholder_return": 131.69,
        "peer_group_tsr": 136.94,
        "net_income": 94680000000.0,
        "company_selected_measure_value": 365817000000.0,
    },
    {
        "fiscal_year_end": "2025-09-27",
        "peo_actually_paid_comp": 108423733.0,
        "neo_avg_actually_paid_comp": 34125743.0,
        "total_shareholder_return": 233.88,
        "peer_group_tsr": 279.51,
        "net_income": 112010000000.0,
        "company_selected_measure_value": 416161000000.0,
    },
]

# Forme RÉELLE du tableau `executive_compensation` : 5 colonnes, indexées sur
# le même `fiscal_year_end`.
AAPL_EXEC_COMP_ROWS = [
    {
        "fiscal_year_end": "2021-09-25",
        "peo_total_comp": 98734394.0,
        "peo_actually_paid_comp": 311845801.0,
        "neo_avg_total_comp": 26987631.0,
        "neo_avg_actually_paid_comp": 75307922.0,
    },
    {
        "fiscal_year_end": "2025-09-27",
        "peo_total_comp": 74294811.0,
        "peo_actually_paid_comp": 108423733.0,
        "neo_avg_total_comp": 23812358.0,
        "neo_avg_actually_paid_comp": 34125743.0,
    },
]

AAPL_SCT_ROWS = [
    {
        "name": "Tim Cook",
        "title": "CEO",
        "year": 2025,
        "salary": 3000000,
        "bonus": None,
        "stock_awards": 57535293,
        "option_awards": None,
        "non_equity_incentive": 12000000,
        "pension_change": None,
        "other_compensation": 1759518,
        "total": 74294811,
    },
    # Apostrophe typographique réelle du document.
    {
        "name": "Deirdre O’Brien Senior Vice",
        "title": "President, Retail + People",
        "year": 2025,
        "salary": 1000000,
        "bonus": None,
        "stock_awards": 22009766,
        "option_awards": None,
        "non_equity_incentive": 4000000,
        "pension_change": None,
        "other_compensation": 37867,
        "total": 27047633,
    },
]

# JPM : lignes nominatives dont toutes les colonnes monétaires sont vides.
JPM_SCT_ROWS = [
    {
        "name": "James DimonChairman and CEO",
        "title": "",
        "year": 2025,
        "salary": None,
        "bonus": None,
        "stock_awards": None,
        "option_awards": None,
        "non_equity_incentive": None,
        "pension_change": None,
        "other_compensation": None,
        "total": None,
    }
]

AAPL_DIRECTOR_ROWS = [
    {
        "name": "Wanda Austin",
        "fees_earned": 100000,
        "stock_awards": 310035,
        "option_awards": None,
        "non_equity_incentive": None,
        "pension_change": None,
        "other_compensation": 2815,
        "total": 412850,
    }
]


def proposal(number: Any, description: str, kind: str, reco: Any) -> SimpleNamespace:
    return SimpleNamespace(
        number=number,
        description=description,
        proposal_type=kind,
        board_recommendation=reco,
    )


# AAPL : 5 résolutions, une seule porte la recommandation du board.
AAPL_PROPOSALS = [
    proposal(1, "Election of Directors", "director_election", None),
    proposal(2, "Ratification of Appointment", "auditor_ratification", None),
    proposal(3, "Advisory Vote to Approve Executive Compensation", "say_on_pay", None),
    proposal(4, "Shareholder Proposal", "shareholder_proposal", "AGAINST"),
    proposal(5, "Company Proposal", "company_proposal", None),
]

# JPM : recommandation présente sur toutes.
JPM_PROPOSALS = [
    proposal(1, "Election of directors", "director_election", "FOR"),
    proposal(2, "Advisory resolution to approve", "company_proposal", "FOR"),
]


def submissions_with_proxy() -> dict[str, Any]:
    """Index `submissions` d'AAPL, réduit aux champs utilisés."""
    return {
        "cik": 320193,
        "name": "Apple Inc.",
        "filings": {
            "recent": {
                "form": ["8-K", "DEF 14A", "10-Q", "DEF 14A"],
                "filingDate": ["2026-02-01", "2026-01-08", "2025-11-01", "2025-01-10"],
                "accessionNumber": [
                    "0000320193-26-000010",
                    "0001308179-26-000008",
                    "0000320193-25-000101",
                    "0001308179-25-000006",
                ],
            },
            "files": [{"name": "CIK0000320193-submissions-001.json"}],
        },
    }


def submissions_xom() -> dict[str, Any]:
    """ExxonMobil Holdings Corp : holding neuve, aucun proxy, aucune page."""
    return {
        "cik": 2115436,
        "name": "ExxonMobil Holdings Corp",
        "filings": {
            "recent": {
                "form": ["8-K", "S-4"],
                "filingDate": ["2026-08-03", "2026-07-01"],
                "accessionNumber": [
                    "0002115436-26-000005",
                    "0002115436-26-000001",
                ],
            },
            "files": [],
        },
    }


def submissions_jpm_out_of_window() -> dict[str, Any]:
    """Gros déposant dont le proxy est sorti de la fenêtre de 12 mois."""
    return {
        "cik": 19617,
        "name": "JPMORGAN CHASE & CO",
        "filings": {
            "recent": {
                "form": ["8-K", "DEFA14A"],
                "filingDate": ["2026-08-18", "2026-04-07"],
                "accessionNumber": [
                    "0000019617-26-000200",
                    "0000019617-26-000097",
                ],
            },
            "files": [{"name": f"CIK0000019617-submissions-{i:03d}.json"} for i in range(69)],
        },
    }


# ---------------------------------------------------------------------------
# Normalisation des chaînes
# ---------------------------------------------------------------------------


def test_clean_text_removes_non_breaking_spaces():
    """`The\\xa0Vanguard\\xa0Group` ne doit jamais atteindre le front."""
    assert governance.clean_text("The\xa0Vanguard\xa0Group") == "The Vanguard Group"
    assert governance.clean_text("Mr.\xa0Huffman") == "Mr. Huffman"


def test_clean_text_normalises_typographic_punctuation():
    assert governance.clean_text("Deirdre O’Brien") == "Deirdre O'Brien"
    assert governance.clean_text("“Say on Pay”") == '"Say on Pay"'
    assert governance.clean_text("2024–2025") == "2024-2025"


def test_clean_text_collapses_whitespace_and_returns_none_when_empty():
    assert governance.clean_text("  Election   of \n Directors ") == "Election of Directors"
    assert governance.clean_text("") is None
    assert governance.clean_text("   ") is None
    assert governance.clean_text(None) is None


def test_clean_text_handles_exotic_spaces_nfkc_leaves_behind():
    # U+202F (espace fine insécable) survit à NFKC ; la regex l'attrape.
    assert governance.clean_text("Jane Doe") == "Jane Doe"


# ---------------------------------------------------------------------------
# Montants : null ≠ 0, mais 0 ≠ null non plus
# ---------------------------------------------------------------------------


def test_coerce_money_keeps_zero():
    """Un dirigeant à 0 $ de salaire est un fait, pas un trou.

    C'est l'inverse de `ownership.coerce_disclosed`, où un 0 est toujours un
    échec de lecture. Même principe, sens opposé selon le domaine.
    """
    assert governance.coerce_money(0) == 0.0
    assert governance.coerce_money(0.0) == 0.0
    assert governance.coerce_money(None) is None
    assert governance.coerce_money("illisible") is None


def test_coerce_money_goes_through_decimal_without_binary_dust():
    """Les valeurs numpy d'edgartools ne doivent pas traîner de poussière."""
    assert governance.coerce_money("112010000000") == 112010000000.0
    assert governance.coerce_money(float("nan")) is None
    assert governance.coerce_money(float("inf")) is None


# ---------------------------------------------------------------------------
# Pay ratio — les quatre cas réels
# ---------------------------------------------------------------------------


def test_pay_ratio_nominal_case_is_served_and_consistent():
    """AAPL : 533, composantes concordantes."""
    result = governance.build_pay_ratio(**AAPL_PAY_RATIO)
    assert result["ratio"] == 533
    assert result["ceo_compensation"] == 74294811.0
    assert result["median_employee_compensation"] == 139483.0
    assert result["consistent"] is True
    assert result["degraded_reason"] is None


def test_pay_ratio_rounding_gap_is_not_an_inconsistency():
    """JPM : 0,03 % d'écart entre deux lectures, c'est un arrondi."""
    result = governance.build_pay_ratio(**JPM_PAY_RATIO)
    assert result["ratio"] == 363
    assert result["ceo_compensation"] == 40644723.0
    assert result["consistent"] is True
    assert result["degraded_reason"] is None


def test_pay_ratio_suppresses_ceo_comp_when_it_holds_the_median():
    """NVDA : le champ CEO contient la médiane. On ne sert pas 282 050 $."""
    result = governance.build_pay_ratio(**NVDA_PAY_RATIO)
    assert result["ceo_compensation"] is None
    assert result["degraded_reason"] == "ceo_comp_mismatch"
    # Le ratio publié, lui, reste servi : rien ne le contredit.
    assert result["ratio"] == 129
    # Sans composante, pas de verdict de cohérence — surtout pas `False`.
    assert result["consistent"] is None


def test_pay_ratio_suppresses_ceo_comp_on_factor_ten_disagreement():
    """CRWD : facteur 10 exact. On ne sait pas laquelle est bonne, on n'en sert aucune."""
    result = governance.build_pay_ratio(**CRWD_PAY_RATIO)
    assert result["ceo_compensation"] is None
    assert result["degraded_reason"] == "ceo_comp_mismatch"


def test_pay_ratio_flags_inconsistency_when_ratio_contradicts_components():
    """RDDT : composantes concordantes entre elles, ratio publié incohérent."""
    result = governance.build_pay_ratio(**RDDT_PAY_RATIO)
    assert result["ratio"] == 3
    # Les composantes concordent avec peo_total : elles restent servies.
    assert result["ceo_compensation"] == 3101009.0
    assert result["median_employee_compensation"] == 274953.0
    assert result["degraded_reason"] is None
    # 3 101 009 / 274 953 = 11,3, pas 3.
    assert result["consistent"] is False


def test_pay_ratio_without_cross_check_relays_as_filed():
    """Sans `peo_total_comp`, aucun désaccord n'est vérifiable : on relaie.

    On ne flagge que des contradictions internes, jamais une impression
    d'invraisemblance — sinon on supprimerait de la vraie donnée sur des
    émetteurs qu'on ne peut pas tester un par un.
    """
    result = governance.build_pay_ratio(
        ratio=16, ceo_compensation=442, median_employee_compensation=None,
        peo_total_comp=None,
    )
    assert result["ceo_compensation"] == 442.0
    assert result["degraded_reason"] is None


def _median(ratio, ceo, median, total, section):
    result = governance.build_pay_ratio(
        ratio=ratio, ceo_compensation=ceo, median_employee_compensation=median,
        peo_total_comp=total, ratio_section=section,
    )
    return result["median_employee_compensation"], result["median_unavailable_reason"]


def test_pay_ratio_drops_a_median_that_ratio_and_total_both_contradict():
    """D173, ABBV : médiane lue à 100 $, ratio 192, total 32 530 984."""
    result = governance.build_pay_ratio(
        ratio=192, ceo_compensation=169019, median_employee_compensation=100,
        peo_total_comp=32530984, ratio_section="... was 192:1. ... was $169,019.",
    )
    assert result["median_employee_compensation"] is None
    assert result["median_unavailable_reason"] == "ratio_mismatch"
    # Rien n'est réattribué, et aucun verdict sans médiane.
    assert result["ceo_compensation"] is None
    assert result["consistent"] is None


def test_pay_ratio_keeps_the_median_when_the_text_publishes_total_over_median():
    """AVGO : le ratio lu (93) est le supplémentaire, le texte publie 543 to 1."""
    assert _median(93, None, 378281, 205278006, "Therefore, the Ratio is 543 to 1.") == (
        378281.0, None)


def test_pay_ratio_keeps_the_median_when_only_the_ratio_is_misread():
    """RDDT : ratio lu 3, le texte publie 11.3:1 = 3 101 009 / 274 953."""
    assert _median(3, 3101009, 274953, 3101009, "was approximately 11.3:1. Next") == (
        274953.0, None)


def test_pay_ratio_keeps_a_median_within_a_factor_of_two():
    """Dirigeant arrivé en cours d'année : sa paie est annualisée dans le ratio."""
    assert _median(213, None, 94703, 13_000_000, "was 213:1.") == (94703.0, None)


def test_pay_ratio_keeps_the_median_without_ratio_or_text():
    assert _median(None, None, 83000, 32758111, "...") == (83000.0, None)
    assert _median(192, None, 100, None, "was 192:1.") == (100.0, None)
    assert _median(192, None, 100, 32530984, None) == (100.0, None)


@pytest.mark.parametrize(
    ("ratio", "median", "total", "section", "served"),
    [
        # D176, C : la virgule des milliers coupe la lecture d'edgartools.
        (17, 73145, 95_747_000, "the ratio ... was 1,309 to 1.", 1309),
        # AVGO : le supplémentaire (93) est lu, le requis est publié plus haut.
        (93, 378281, 205_278_006, "is 543 to 1. Supplemental: 93 to 1.", 543),
        # RDDT : « 11.3:1 » lu 3.
        (3, 274953, 3_101_009, "was approximately 11.3:1.", 11.3),
        # WM : la tournure inversée, lue 1.
        (1, 100067, 19_048_786, "was $19,048,786, for a ratio of 1:190.", 190),
        # SCCO : « 27.49 to 1 » lu 49, moins d'un facteur deux mais écrit nulle part.
        (49, 47246, 1_298_630, "compensation is 27.49 to 1.", 27.49),
    ],
)
def test_pay_ratio_serves_the_published_ratio_that_matches_total_over_median(
    ratio, median, total, section, served
):
    result = governance.build_pay_ratio(ratio, total, median, total, ratio_section=section)
    assert result["ratio"] == served
    assert result["consistent"] is True
    assert result["median_employee_compensation"] == median


@pytest.mark.parametrize(
    ("ratio", "total", "section"),
    [
        # Aucun nombre publié ne vaut total / médiane : rien n'est calculé.
        (17, 95_747_000, "the ratio was 17 to 1."),
        # Moins d'un facteur deux : paie annualisée, le ratio publié reste.
        (1000, 95_747_000, "was 1,000 to 1; on the reported total, 1,309 to 1."),
        # Deux nombres publiés à 1 % du rapport : on ne choisit pas.
        (17, 95_747_000, "was 1,309 to 1 ... or 1,310 to 1."),
    ],
)
def test_pay_ratio_keeps_the_read_ratio_when_the_text_does_not_settle(ratio, total, section):
    result = governance.build_pay_ratio(ratio, None, 73145, total, ratio_section=section)
    assert result["ratio"] == ratio


@pytest.mark.parametrize(
    ("ratio", "section", "served", "reason"),
    [
        # D180, HOOD et BE : edgartools ne garde que les décimales.
        (5, "was approximately 15.5 times that of our median employee.", 15.5, None),
        (6, "was estimated to be 35.6 to 1.", 35.6, None),
        # XYZ : « less than » est une borne, pas une valeur.
        (1, "was less than 0.00001 times that of the median.", None, "published_as_bound"),
        # USB : « 1:178 » lu 1.
        (1, "of our CEO for 2025 is 1:178. The ratio", 178, None),
        # Un ratio écrit dans le passage ne bouge pas, même s'il est aussi une décimale.
        (5, "was 5 to 1; the supplemental ratio was 15.5 to 1.", 5, None),
        (281, "was 281 times that of our median employee.", 281, None),
        # Deux nombres finissent par le ratio lu : on ne choisit pas.
        (5, "was 15.5 to 1, or 12.5 to 1 excluding it.", 5, None),
        (1, "is 1:178, or 1:190 on the reported total.", 1, None),
        # D215, DASH : « 1:12 » n'est pas « 1: 1 » (`docs/phase0/ratio-un.md`).
        (1, "This results in a ratio of approximately 1:12. Total", 12, None),
        (1, "This results in a ratio of 1 to 17.", 17, None),
        # Un vrai « 1 to 1 », suivi de la ponctuation, reste.
        (1, "The ratio was 1:1. The median", 1, None),
    ],
)
def test_pay_ratio_repairs_a_ratio_that_edgartools_truncates(ratio, section, served, reason):
    result = governance.build_pay_ratio(ratio, None, None, None, ratio_section=section)
    assert result["ratio"] == served
    assert result["ratio_unavailable_reason"] == reason


# D213 : passages réels, raccourcis.
_TMDX = ("We determined that the 2025 median of the annual total compensation of all of our "
         "employees who were employed as of December 31, 2025, other than our CEO, was "
         "$127,304. Dr. Hassanein's 2025 annual total compensation was $10,915,533. The "
         "ratio was 86 to 1.")
_IBM = ("The ratio is 765:1, based on annual total compensation of $37,989,685 for the CEO "
        "and $49,630 for the median employee. The base salary for the median employee was "
        "$48,001.")
_VEEV = ("the annual total compensation for Mr. Gassner and our median employee was $470,833 "
         "and $140,473, respectively. Accordingly, the ratio was 3.4:1.")


@pytest.mark.parametrize(
    ("ratio", "median", "total", "section", "served"),
    [
        # Absente : edgartools ne reconnaît pas la tournure.
        (86, None, 10_915_533, _TMDX, 127304.0),
        # Le total du dirigeant n'est écrit que dans le passage (paie annualisée).
        (86, None, None, _TMDX, 127304.0),
        # Fausse : le salaire de base, puis la paie du dirigeant.
        (765, 48001, 37_989_685, _IBM, 49630.0),
        (3.4, 470833, 470_833, _VEEV, 140473.0),
        # Retirée par D173, puis lue : RS.
        (180, 9977089, 13_374_389,
         "compensation for our median employee was $74,489. ... was 180 to 1.", 74489.0),
        # BELDEN publie les centimes ; un appel de note collé (BNY) reste dehors.
        (184.12, None, 7_648_088, "The median compensation in 2025 was $41,539.33.", 41539.33),
        (1018, None, 83_500_000, "of the median employee of BNY was $81,9871.;", 81987.0),
    ],
)
def test_pay_ratio_serves_the_median_the_text_publishes(ratio, median, total, section, served):
    assert _median(ratio, None, median, total, section) == (served, None)


@pytest.mark.parametrize(
    "section",
    [
        None,
        # Aucun montant ne redonne le ratio : PPG publie 352 pour 316.
        "Our median employee's compensation was $47,032. ... was 352:1.",
        # Le bon quotient, mais loin du mot « median ».
        "Our median employee. " + "x" * 400 + " a retainer of $42,287. " + "x" * 200,
        # Deux montants possibles : on ne choisit pas.
        "the median employee earned $42,287, or $42,300 with benefits.",
    ],
)
def test_pay_ratio_names_a_median_it_could_not_read(section):
    """Un ratio servi sans médiane ni raison se lisait comme « non publiée » (WU)."""
    assert _median(352, None, None, 14_885_022, section) == (None, "not_read")


def test_pay_ratio_never_checks_an_amount_against_itself():
    """DASH : « 1:12 » lu 1 ; n'importe quel montant seul donnerait A / A = 1."""
    section = "our median employee received a bonus of $5,000. The ratio was 1:12."
    assert _median(1, None, None, 431_864, section) == (None, "not_read")


def test_pay_ratio_reads_the_median_beyond_the_ratio_passage():
    """HD et PODD la publient au-delà des 3 000 caractères que lisent les autres gardes."""
    result = governance.build_pay_ratio(
        86, None, None, 10_915_533, ratio_section="The ratio was 86 to 1.", median_section=_TMDX)
    assert result["median_employee_compensation"] == 127304.0


_SOUN_RATIO = (
    "total compensation in 2025 per our Summary Compensation Table was $9,326,833 and our median "
    "employee's total compensation in 2025 was $322,475. Therefore, the 2025 CEO Pay Ratio was 28:1."
)


def test_pay_ratio_reads_the_median_behind_a_truncated_ratio():
    """SOUN (D219) : 9 326 833 / 322 475 = 28,92, publié 28."""
    block = governance.build_pay_ratio(28, 9326833, None, None, [9326833.0],
                                       ratio_section=_SOUN_RATIO, executive_totals=[9326833.0])
    assert block["median_employee_compensation"] == 322475.0
    assert block["median_unavailable_reason"] is None and block["consistent"] is True


@pytest.mark.parametrize("ratio, total", [(19, 19.9 * 322475), (28.5, 9326833), (27, 9326833), (29, 9676250)])
def test_a_truncated_ratio_is_only_read_where_it_proves_the_median(ratio, total):
    """Trop petit, décimal, ou qui n'est pas la partie entière du quotient."""
    section = "our median employee was paid $322,475"
    assert governance.written_median(ratio, [total], section, truncated=True) == (
        322475.0 if ratio == 29 and int(total / 322475) == 29 else None)


def test_a_truncated_ratio_never_replaces_a_median_already_read():
    block = governance.build_pay_ratio(28, 9326833, 333000, None, [9326833.0], ratio_section=_SOUN_RATIO)
    assert block["median_employee_compensation"] == 333000.0


def test_pay_ratio_never_reads_an_executive_total_as_the_median():
    """D202 tient aussi pour un montant relu : une paie de la grille reste dehors."""
    result = governance.build_pay_ratio(
        86, None, None, 10_915_533, ratio_section=_TMDX, executive_totals=[127304.0])
    assert result["median_employee_compensation"] is None
    assert result["median_unavailable_reason"] == "not_read"


def test_coerce_ratio_keeps_integers_integral():
    """Un ratio n'est pas un montant : 533, pas 533.0."""
    assert governance.coerce_ratio(533) == 533
    assert isinstance(governance.coerce_ratio(533), int)
    assert governance.coerce_ratio("1739") == 1739
    # On ne force pas l'entier sur un déposant qui arrondit au dixieme.
    assert governance.coerce_ratio(12.5) == 12.5
    assert governance.coerce_ratio(None) is None


def test_pay_ratio_missing_everywhere_is_all_null_not_zero():
    result = governance.build_pay_ratio(None, None, None, None)
    assert result == {
        "ratio": None,
        "ratio_unavailable_reason": None,
        "ceo_compensation": None,
        "median_employee_compensation": None,
        "median_unavailable_reason": None,
        "consistent": None,
        "degraded_reason": None,
    }


# ---------------------------------------------------------------------------
# Pay vs performance
# ---------------------------------------------------------------------------


def test_pvp_years_keep_their_own_depth_and_are_chronological():
    years = governance.build_pvp_years(AAPL_PVP_ROWS, AAPL_EXEC_COMP_ROWS)
    assert [y["fiscal_year_end"] for y in years] == ["2021-09-25", "2025-09-27"]
    assert years[-1]["net_income"] == 112010000000.0
    assert years[-1]["company_selected_measure_value"] == 416161000000.0


def test_pvp_years_join_the_totals_from_the_other_table():
    """`peo_total_comp` n'est PAS dans `pay_vs_performance` : il faut joindre.

    Regression : sans la jointure, toute la serie de remuneration totale du
    dirigeant sortait a `null` — or c'est elle qui remplace le pay ratio
    pluriannuel, ecarte parce qu'il coute 18-22 s pour trois exercices.
    """
    years = governance.build_pvp_years(AAPL_PVP_ROWS, AAPL_EXEC_COMP_ROWS)
    assert years[0]["peo_total_comp"] == 98734394.0
    assert years[-1]["peo_total_comp"] == 74294811.0
    assert years[-1]["neo_avg_total_comp"] == 23812358.0
    # La trajectoire est bien la, sur toute la profondeur du depot.
    assert all(y["peo_total_comp"] is not None for y in years)


def test_pvp_years_without_the_totals_table_are_null_not_zero():
    years = governance.build_pvp_years(AAPL_PVP_ROWS, None)
    assert years[-1]["peo_total_comp"] is None
    assert years[-1]["peo_actually_paid_comp"] == 108423733.0


def test_pvp_years_join_ignores_a_year_absent_from_the_totals_table():
    years = governance.build_pvp_years(AAPL_PVP_ROWS, [AAPL_EXEC_COMP_ROWS[1]])
    assert years[0]["peo_total_comp"] is None
    assert years[1]["peo_total_comp"] == 74294811.0


def _peo_fact(concept: str, end: str, value: float, member: str | None = None) -> dict[str, Any]:
    """Une ligne du DataFrame des faits, l'absent en NaN comme edgartools le rend."""
    return {
        "concept": concept, "period_end": end, "numeric_value": value,
        "dim_ecd_IndividualAxis": float("nan") if member is None else member,
    }


_TOTAL, _PAID = "ecd:PeoTotalCompAmt", "ecd:PeoActuallyPaidCompAmt"
_PODD = ("podd:AshleyMcEvoyMember", "podd:JamesHollingsheadMember", "podd:ShaceyPetrovicMember")
# Circulaire de PODD du 2026-04-06, telle que balisée (docs/phase0/remuneration-dirigeant.md).
PODD_PEO_FACTS = [
    _peo_fact(concept, end, value, member)
    for concept, end, values in (
        (_TOTAL, "2024-12-31", (0, 13302350, 0)),
        (_PAID, "2024-12-31", (0, 32707769, 0)),
        (_TOTAL, "2025-12-31", (18858968, 13224270, 0)),
        (_PAID, "2025-12-31", (25206415, -32119390, 0)),
    )
    for member, value in zip(_PODD, values)
]


def test_peo_years_drop_the_dash_of_those_who_were_not_in_office():
    """PODD 2024 : edgartools servait `0`, le « — » d'un autre dirigeant."""
    year = governance.build_peo_years(PODD_PEO_FACTS)["2024-12-31"]
    assert year == {
        "peo_total_comp": 13302350.0, "peo_actually_paid_comp": 32707769.0,
        "peos": None, "peos_combined": None, "peo_unavailable_reason": None,
    }


def test_peo_years_with_two_people_choose_neither():
    year = governance.build_peo_years(PODD_PEO_FACTS)["2025-12-31"]
    assert year["peo_total_comp"] is None and year["peo_actually_paid_comp"] is None
    assert year["peo_unavailable_reason"] == "several_peos"
    assert year["peos"] == [
        {"executive_member": _PODD[0], "peo_total_comp": 18858968.0,
         "peo_actually_paid_comp": 25206415.0},
        {"executive_member": _PODD[1], "peo_total_comp": 13224270.0,
         "peo_actually_paid_comp": -32119390.0},
    ]


def test_peo_years_keep_a_lone_zero_and_refuse_an_all_zero_group():
    """Un dirigeant seul à 0 $ est un fait ; trois « — » ne désignent personne."""
    alone = governance.build_peo_years([_peo_fact(_TOTAL, "2025-12-31", 0)])["2025-12-31"]
    assert alone["peo_total_comp"] == 0.0 and alone["peo_unavailable_reason"] is None
    group = governance.build_peo_years(
        [_peo_fact(_TOTAL, "2025-12-31", 0, member) for member in _PODD]
    )["2025-12-31"]
    assert group["peo_total_comp"] is None
    assert group["peo_unavailable_reason"] == "ambiguous_peo"


_AVG_TOTAL, _AVG_PAID = "ecd:NonPeoNeoAvgTotalCompAmt", "ecd:NonPeoNeoAvgCompActuallyPaidAmt"
_ENTX_CEO = "entx:PrincipalExecutiveOfficerMember"
_ENTX_AVERAGE = "entx:NonPrincipalExecutiveOfficerAndNonExecutiveOfficerMember"
# Circulaire d'ENTX du 2026-10-14, exercice 2025, telle que balisée (D206).
ENTX_PEO_FACTS = [
    _peo_fact(_TOTAL, "2025-12-31", 1482000), _peo_fact(_PAID, "2025-12-31", 1351000),
    _peo_fact(_TOTAL, "2025-12-31", 1482000, _ENTX_CEO),
    _peo_fact(_PAID, "2025-12-31", 1351000, _ENTX_CEO),
    _peo_fact(_TOTAL, "2025-12-31", 518000, _ENTX_AVERAGE),
    _peo_fact(_PAID, "2025-12-31", 437000, _ENTX_AVERAGE),
    _peo_fact(_AVG_TOTAL, "2025-12-31", 518000), _peo_fact(_AVG_PAID, "2025-12-31", 437000),
]


def test_peo_years_count_neither_the_repeat_nor_the_average_of_the_others():
    """ENTX : une seule directrice générale, trois `peos` servis (D206)."""
    assert governance.build_peo_years(ENTX_PEO_FACTS)["2025-12-31"] == {
        "peo_total_comp": 1482000.0, "peo_actually_paid_comp": 1351000.0,
        "peos": None, "peos_combined": None, "peo_unavailable_reason": None,
    }


def test_peo_years_drop_the_average_tagged_without_a_member():
    """ZBRA 2025 : Burns seul, et la moyenne des autres sans membre."""
    year = governance.build_peo_years([
        _peo_fact(_TOTAL, "2025-12-31", 13890300, "zbra:WilliamBurnsMember"),
        _peo_fact(_PAID, "2025-12-31", 6427632, "zbra:WilliamBurnsMember"),
        _peo_fact(_TOTAL, "2025-12-31", 4123239), _peo_fact(_PAID, "2025-12-31", 1647313),
        _peo_fact(_AVG_TOTAL, "2025-12-31", 4123239), _peo_fact(_AVG_PAID, "2025-12-31", 1647313),
    ])["2025-12-31"]
    assert year["peo_total_comp"] == 13890300.0 and year["peos"] is None


@pytest.mark.parametrize("partial", [None, "ecd:PeoMember"])
def test_peo_years_complete_a_partial_repeat(partial):
    """GME répète le total sans membre, Manhattan Bridge le versé sous un membre."""
    whole = "gme:RyanCohenMember" if partial is None else None
    year = governance.build_peo_years([
        _peo_fact(_TOTAL, "2026-01-31", 1760467, whole),
        _peo_fact(_PAID, "2026-01-31", 1500000, whole),
        _peo_fact(_PAID, "2026-01-31", 1500000, partial),
    ])["2026-01-31"]
    assert year == {"peo_total_comp": 1760467.0, "peo_actually_paid_comp": 1500000.0,
                    "peos": None, "peos_combined": None, "peo_unavailable_reason": None}


_MA_2024 = [_peo_fact(_TOTAL, "2024-12-31", 30099482, "ma:MiebachMember"),
            _peo_fact(_PAID, "2024-12-31", 53750011)]


def test_peo_years_complete_the_only_named_person():
    """MA 2024 : le total sous Miebach, le versé sans membre."""
    year = governance.build_peo_years(_MA_2024)["2024-12-31"]
    assert year == {"peo_total_comp": 30099482.0, "peo_actually_paid_comp": 53750011.0,
                    "peos": None, "peos_combined": None, "peo_unavailable_reason": None}


def test_peo_years_do_not_guess_whom_an_untagged_amount_completes():
    """Deux nommés : on ne tranche pas."""
    extra = _peo_fact(_TOTAL, "2024-12-31", 5000000, "ma:OtherMember")
    year = governance.build_peo_years([*_MA_2024, extra])["2024-12-31"]
    assert year["peo_unavailable_reason"] == "several_peos"


def test_peo_years_never_give_the_average_of_the_others_to_the_peo():
    """Le montant sans membre est la moyenne des autres : ni à Miebach, ni une seconde personne (D219-4)."""
    extra = _peo_fact(_AVG_PAID, "2024-12-31", 53750011)
    year = governance.build_peo_years([*_MA_2024, extra])["2024-12-31"]
    assert year["peos"] is None
    assert year["peo_total_comp"] is not None and year["peo_actually_paid_comp"] is None


def test_peo_years_keep_the_only_person_who_is_also_the_average():
    year = governance.build_peo_years(ENTX_PEO_FACTS[4:])["2025-12-31"]
    assert year["peo_total_comp"] == 518000.0


def test_peo_years_keep_two_named_people_paid_the_same():
    """Deux codirecteurs payés au même dollar sont deux personnes."""
    year = governance.build_peo_years([
        _peo_fact(concept, "2025-12-31", value, member)
        for concept, value in ((_TOTAL, 900000), (_PAID, 800000))
        for member in ("x:AMember", "x:BMember")
    ])["2025-12-31"]
    assert year["peo_unavailable_reason"] == "several_peos" and len(year["peos"]) == 2


def test_peo_years_keep_a_member_matching_the_average_on_one_column_only():
    facts = [f for f in ENTX_PEO_FACTS if f["concept"] != _AVG_PAID]
    year = governance.build_peo_years(
        facts + [_peo_fact(_AVG_PAID, "2025-12-31", 437001)])["2025-12-31"]
    assert [p["executive_member"] for p in year["peos"]] == [_ENTX_AVERAGE, _ENTX_CEO]


def test_peo_years_keep_an_untagged_person_whose_amounts_differ():
    year = governance.build_peo_years([
        _peo_fact(_TOTAL, "2025-12-31", 1482000), _peo_fact(_PAID, "2025-12-31", 1351000),
        _peo_fact(_TOTAL, "2025-12-31", 1482000, _ENTX_CEO),
        _peo_fact(_PAID, "2025-12-31", 900000, _ENTX_CEO),
    ])["2025-12-31"]
    assert len(year["peos"]) == 2


# Circulaire de SOUN du 2026-04-09, exercice 2025 (D219) : un patron, cinq lignes d'ajustement.
_SOUN_ADJUSTMENTS = {
    "soun:GrantDateFairValueOfEquityAwardsAsReportedInSCTMember": -8780500,
    "soun:YearEndFairValueOfEquityAwardsGrantedInTheYearMember": 8909657,
    "soun:ChangeInFairValueOfOutstandingAndUnvestedEquityAwardsMember": -13758007,
    "soun:FairValueAsOfVestingDateOfEquityAwardsGrantedAndVestedInTheYearMember": 1376764,
    "soun:YearOverYearChangeInFairValueOfEquityAwardsGrantedInPriorYearsThatVestedInTheYearMember": -10624800,
}
_SOUN_2025 = [
    _peo_fact(_TOTAL, "2025-12-31", 9326833), _peo_fact(_PAID, "2025-12-31", -13550053),
    *(_peo_fact(_TOTAL, "2025-12-31", value, member) for member, value in _SOUN_ADJUSTMENTS.items()),
]


def test_peo_years_do_not_count_the_adjustments_as_people():
    assert governance.build_peo_years(_SOUN_2025)["2025-12-31"] == {
        "peo_total_comp": 9326833.0, "peo_actually_paid_comp": -13550053.0,
        "peos": None, "peos_combined": None, "peo_unavailable_reason": None,
    }


def test_peo_years_drop_a_proven_adjustment_from_every_year():
    """SOUN 2023 : le tableau de l'émetteur ne s'additionne pas, 81 744 $ d'écart."""
    amounts = zip(_SOUN_ADJUSTMENTS, (-1326000, 1178666, 301400, 138667, 145200))
    year = governance.build_peo_years([
        *_SOUN_2025, _peo_fact(_TOTAL, "2023-12-31", 1863978), _peo_fact(_PAID, "2023-12-31", 2220167),
        *(_peo_fact(_TOTAL, "2023-12-31", value, member) for member, value in amounts),
    ])["2023-12-31"]
    assert year["peo_total_comp"] == 1863978.0 and year["peos"] is None


def test_peo_years_keep_partial_lines_that_do_not_add_up():
    """Sans la somme, rien ne prouve qu'une ligne est un ajustement : on ne retire personne."""
    year = governance.build_peo_years(_SOUN_2025[:-1])["2025-12-31"]
    assert year["peo_unavailable_reason"] == "several_peos" and len(year["peos"]) == 5


def test_peo_years_keep_a_director_tagged_on_one_column_only():
    """TRTX 2023 : Bouquard entier, Coleman au seul total. Deux personnes."""
    year = governance.build_peo_years([
        _peo_fact(_TOTAL, "2023-12-31", 2574570, "trtx:DougBouquardMember"),
        _peo_fact(_PAID, "2023-12-31", 2902479, "trtx:DougBouquardMember"),
        _peo_fact(_TOTAL, "2023-12-31", 274299, "trtx:MattColemanMember"),
    ])["2023-12-31"]
    assert len(year["peos"]) == 2


_OTHERS = "ecd:NonPeoNeoMember"


def test_peo_years_do_not_count_the_standard_member_of_the_other_executives():
    """SINT 2025 : Olson, sa répétition sans membre, et le versé moyen des autres."""
    year = governance.build_peo_years([
        _peo_fact(_TOTAL, "2025-12-31", 1054010), _peo_fact(_PAID, "2025-12-31", 1048914),
        _peo_fact(_TOTAL, "2025-12-31", 1054010, "SINT:EricOlsonMember"),
        _peo_fact(_PAID, "2025-12-31", 1048914, "SINT:EricOlsonMember"),
        _peo_fact(_PAID, "2025-12-31", 733060, _OTHERS),
    ])["2025-12-31"]
    assert year == {"peo_total_comp": 1054010.0, "peo_actually_paid_comp": 1048914.0,
                    "peos": None, "peos_combined": None, "peo_unavailable_reason": None}


def test_peo_years_keep_the_two_directors_beside_the_other_executives():
    """QCLS 2024 : deux patrons restent deux."""
    year = governance.build_peo_years([
        _peo_fact(_TOTAL, "2024-12-31", 175833, "ecd:PeoMember"),
        _peo_fact(_PAID, "2024-12-31", 175833, "ecd:PeoMember"),
        _peo_fact(_TOTAL, "2024-12-31", 420231, "QCLS:FormerPeoMember"),
        _peo_fact(_PAID, "2024-12-31", -1100241, "QCLS:FormerPeoMember"),
        _peo_fact(_PAID, "2024-12-31", 188331, _OTHERS),
    ])["2024-12-31"]
    assert [p["executive_member"] for p in year["peos"]] == ["QCLS:FormerPeoMember", "ecd:PeoMember"]


def _phun(end, total, paid, people):
    return [_peo_fact(_TOTAL, end, total), _peo_fact(_PAID, end, paid),
            *(_peo_fact(_TOTAL, end, value, member) for member, value in people.items())]


_PHUN_2025 = _phun("2025-12-31", 485369, 485369,
                   {"phun:JeremyKrolMember": 307417, "phun:StephenChenMember": 177952})


_PHUN_2023_PEOPLE = {"phun:MichaelSnavelyMember": 282551, "phun:RussellBuyseMember": 495700}


def test_peo_years_move_a_paid_amount_tagged_as_total():
    """PHUN (D219-3) : 2023 prouve la mauvaise colonne, 2025 la suit."""
    facts = _phun("2023-12-31", 691361, 778251, _PHUN_2023_PEOPLE)
    years = governance.build_peo_years(_PHUN_2025 + facts)
    assert years["2023-12-31"]["peos"] == [
        {"executive_member": "phun:MichaelSnavelyMember", "peo_total_comp": None, "peo_actually_paid_comp": 282551.0},
        {"executive_member": "phun:RussellBuyseMember", "peo_total_comp": None, "peo_actually_paid_comp": 495700.0},
    ]
    assert years["2023-12-31"]["peos_combined"] == {
        "peo_total_comp": 691361.0, "peo_actually_paid_comp": 778251.0}
    assert [p["peo_actually_paid_comp"] for p in years["2025-12-31"]["peos"]] == [307417.0, 177952.0]


def test_peo_years_leave_the_column_when_nothing_proves_it():
    """PHUN 2025 seul : le total et le versé communs sont égaux, la somme ne tranche pas."""
    year = governance.build_peo_years(_PHUN_2025)["2025-12-31"]
    assert [p["peo_total_comp"] for p in year["peos"]] == [307417.0, 177952.0]


def _halves(end, people):
    return [fact for total, granted, paid, received in people
            for fact in (_peo_fact(_TOTAL, end, granted, total), _peo_fact(_PAID, end, received, paid))]


_CUTT = ("gpor:SummaryCompensationTableTotalForPEO1CuttMember", 385141,
         "gpor:CompensationActuallyPaidToPEO1CuttMember", 9977442)
_REINHART = ("gpor:SummaryCompensationTableTotalForPEO32ReinhartMember", 5522209,
             "gpor:CompensationActuallyPaidToPEO3ReinhartMember", 10022502)


@pytest.mark.parametrize("total, paid", [
    _REINHART[::2],
    ("cxai:CompensationTableforPEOMember", "cxai:CompensationActuallyPaidtoPEOMember"),
    ("AEI:ChanTungMoeBTwoMember", "AEI:ChanTungMoeCTwoMember"),
])
def test_peo_years_join_a_person_tagged_under_two_names(total, paid):
    """GPOR, CXAI, Alset (D219-3) : un membre par colonne pour une seule personne."""
    year = governance.build_peo_years(_halves("2025-12-31", [(total, 7320257, paid, 14436146)]))["2025-12-31"]
    assert year == {"peo_total_comp": 7320257.0, "peo_actually_paid_comp": 14436146.0,
                    "peos": None, "peos_combined": None, "peo_unavailable_reason": None}


def test_peo_years_join_each_of_two_people_with_their_own_half():
    """GPOR 2023 : Cutt et Reinhart, quatre membres."""
    year = governance.build_peo_years(_halves("2023-12-31", [_CUTT, _REINHART]))["2023-12-31"]
    assert [(p["peo_total_comp"], p["peo_actually_paid_comp"]) for p in year["peos"]] == [
        (385141.0, 9977442.0), (5522209.0, 10022502.0)]


def test_peo_years_drop_the_untagged_difference_of_a_joined_person():
    """SOWG 2023 : 6 741 086 + 878 002 = 7 619 088, la troisième ligne est l'écart."""
    facts = _halves("2023-12-31", [("x:CompensationTableforPEOMember", 6741086,
                                    "x:CompensationActuallyPaidtoPEOMember", 7619088)])
    year = governance.build_peo_years([*facts, _peo_fact(_PAID, "2023-12-31", 878002)])["2023-12-31"]
    assert (year["peo_total_comp"], year["peo_actually_paid_comp"]) == (6741086.0, 7619088.0)
    kept = governance.build_peo_years([*facts, _peo_fact(_PAID, "2023-12-31", 900000)])["2023-12-31"]
    assert len(kept["peos"]) == 2


@pytest.mark.parametrize("paid", ["x:JaneDoeMember", "x:JohnSmithsonMember"])
def test_peo_years_never_join_two_different_names(paid):
    year = governance.build_peo_years(
        _halves("2025-12-31", [("x:JohnSmithMember", 500000, paid, 400000)]))["2025-12-31"]
    assert year["peo_unavailable_reason"] == "several_peos" and len(year["peos"]) == 2


def _whole(end, people):
    return [fact for member, total, paid in people for fact in (
        _peo_fact(_TOTAL, end, total, member), _peo_fact(_PAID, end, paid, member))]


@pytest.mark.parametrize("kept, repeated", [
    ("fis:StephaineL.FerrisMember", "fis:Ms.FerrisMember"),
    ("XAIR:StevenALisiMember", "XAIR:PeoS.LisiMember"),
    ("asrt:MarkL.ReisenauerMember", "asrt:MarkReisenauerMember"),
    ("KOPN:MMurrayMember", "KOPN:M.MurrayMember"),
    ("NTRP:WilliamKerbyMember", "NTRP:PeoAMember"),
    ("ABAT:RyanMelsertMember", "ecd:PeoMember"),
    ("ENOV:Peo2Member", "ecd:PeoMember"),
])
def test_peo_years_count_a_repeated_person_once(kept, repeated):
    """FIS 2025 et les autres (D219-4) : deux écritures d'un nom, ou un rôle à côté du nom."""
    end = "2025-12-31"
    norcross = ("fis:GaryA.NorcrossMember", 45321374, 19650428)
    year = governance.build_peo_years(_whole(end, [
        norcross, (repeated, 22928412, 21626368), (kept, 22928412, 21626368)]))[end]
    assert {p["executive_member"] for p in year["peos"]} == {kept, norcross[0]}


@pytest.mark.parametrize("one, other", [
    ("iren:MrDanielRobertsMember", "iren:MrWilliamRobertsMember"),
    ("rexr:FrankelMember", "rexr:SchwimmerMember"),
    ("CCLD:PeoOneMember", "CCLD:PeoTwoMember"),
])
def test_peo_years_keep_two_directors_paid_to_the_same_dollar(one, other):
    """IREN : deux frères, le même nom de famille et les mêmes montants."""
    end = "2025-06-30"
    year = governance.build_peo_years(_whole(end, [(one, 72647744, 116262163), (other, 72647744, 116262163)]))[end]
    assert len(year["peos"]) == 2


def test_peo_years_keep_a_repeated_name_whose_amounts_differ():
    year = governance.build_peo_years(_whole("2025-12-31", [
        ("x:Ms.FerrisMember", 500000, 400000), ("x:StephanieFerrisMember", 500000, 300000)]))["2025-12-31"]
    assert len(year["peos"]) == 2


def test_peo_years_drop_a_repeated_half():
    """BLNK 2025 : deux personnes, quatre membres. BOC : un membre commun au versé de Peterson."""
    end = "2025-12-31"
    blink = governance.build_peo_years([
        *_whole(end, [("BLNK:BrendanSJonesMember", 222465, 62872), ("BLNK:MichaelBattagliaMember", 805635, 813214)]),
        _peo_fact(_TOTAL, end, 805635, "BLNK:MrBattagliaMember"), _peo_fact(_TOTAL, end, 222465, "BLNK:MrJonesMember"),
    ])[end]
    assert [p["executive_member"] for p in blink["peos"]] == [
        "BLNK:BrendanSJonesMember", "BLNK:MichaelBattagliaMember"]
    omaha = governance.build_peo_years([
        *_whole(end, [("boc:MrPetersonMember", 671164, 671164)]),
        _peo_fact(_PAID, end, 671164, "boc:AdamPetersonAndAlexRozekABoardMemberAndEmployeeMember"),
    ])[end]
    assert omaha["peos"] is None and omaha["peo_total_comp"] == 671164.0


def test_peo_years_join_an_untagged_line_one_dollar_away():
    """CCI 2023 : 6 046 843 sans membre, 6 046 842 sous Brown."""
    end = "2023-12-31"
    year = governance.build_peo_years(
        _whole(end, [(None, 14676171, 6046843), ("cci:JayABrownMember", 14676171, 6046842)]))[end]
    assert year["peos"] is None and year["peo_actually_paid_comp"] == 6046842.0


def test_peo_years_do_not_count_the_untagged_average():
    """RUN 2025 : la moyenne des autres, balisée une seconde fois comme la paie du directeur général."""
    end = "2025-12-31"
    facts = _whole(end, [("run:MsPowellMember", 8336194, 25500516)]) + [_peo_fact(_TOTAL, end, 4739619)]
    year = governance.build_peo_years([*facts, _peo_fact(_AVG_TOTAL, end, 4739619)])[end]
    assert year["peos"] is None and year["peo_total_comp"] == 8336194.0
    assert len(governance.build_peo_years([*facts, _peo_fact(_AVG_TOTAL, end, 4000000)])[end]["peos"]) == 2


def _circular(main, detail, end="2023-12-31"):
    """Une circulaire en iXBRL : la ligne principale porte le rendement, le détail du calcul non."""
    people = {who: f"c{i}" for i, who in enumerate(dict.fromkeys([w for w, *_ in [*main, *detail]]))}
    contexts = "".join(
        f'<xbrli:context id="{cid}"><xbrli:entity><xbrli:segment><xbrldi:explicitMember '
        f'dimension="ecd:IndividualAxis">{who}</xbrldi:explicitMember></xbrli:segment></xbrli:entity>'
        f"<xbrli:period><xbrli:startDate>x</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>"
        "</xbrli:period></xbrli:context>" for who, cid in people.items())

    def cells(rows):
        return "".join(
            f'<td><ix:nonFraction name="{concept}" contextRef="{people[who]}">{value}</ix:nonFraction></td>'
            for who, *amounts in rows for concept, value in zip((_TOTAL, _PAID), amounts) if value is not None)

    tsr = '<td><ix:nonFraction name="ecd:TotalShareholderRtnAmt" contextRef="t">22.86</ix:nonFraction></td>'
    return lxml.html.fromstring(
        f"<html><body><div>{contexts}</div><table><tr><td>2023</td>{cells(main)}{tsr}</tr></table>"
        f"<table><tr><td>2023</td>{cells(detail)}</tr></table></body></html>")


_GARDNER, _MILOTICH, _KHALAF = "mq:JasonGardnerMember", "mq:MichaelMilotichMember", "mq:SimonKhalafMember"
_MQ_PAY = [{"name": "Mike Milotich", "year": 2023, "total": 3576606.0},
           {"name": "Simon Khalaf", "year": 2023, "total": 16294313.0}]


def _served_once(people, tree, pay=(), end="2023-12-31"):
    years = governance.build_peo_years(
        [f for who, *amounts in people for f in (
            _peo_fact(c, end, v, who) for c, v in zip((_TOTAL, _PAID), amounts) if v is not None)])
    return governance.drop_borrowed_names(years, tree, list(pay))[end]


def test_a_pay_tagged_under_two_names_counts_once():
    """MQ 2023 (D219-5) : Milotich dans le tableau principal, Gardner dans le détail ; le tableau
    de paie donne 3 576 606 $ à Milotich, donc les 600 764 $ sont à Gardner."""
    khalaf, gardner, milotich = ((_KHALAF, 16294313, 21985328), (_GARDNER, 600764, -12590198),
                                 (_MILOTICH, 600764, -12590198))
    tree = _circular([khalaf, milotich], [khalaf, gardner])
    year = _served_once([khalaf, gardner, milotich], tree, _MQ_PAY)
    assert [(p["executive_member"], p["peo_total_comp"]) for p in year["peos"]] == [
        (_GARDNER, 600764.0), (_KHALAF, 16294313.0)]
    # Sans tableau de paie, une seule paie encore, mais personne n'est désigné.
    unnamed = _served_once([khalaf, gardner, milotich], tree)
    assert [p["executive_member"] for p in unnamed["peos"]] == [None, _KHALAF]


def test_a_january_year_end_does_not_rename_the_peo():
    """CTRN, clôture du 29/01/2022 : le tableau date cet exercice de 2021, et 2022 est le suivant."""
    makuen, sachse, other = (("ctrn:Mr.MakuenMember", 2979581, 2882746), ("ctrn:Mr.SachseMember", 2979581, 2882746),
                             ("ctrn:Mr.OtherMember", 500000, 400000))
    end = "2022-01-29"
    pay = [{"name": "David N. Makuen", "year": y, "total": t} for y, t in ((2022, 1730016.0), (2021, 2979581.0))]
    year = _served_once([makuen, sachse, other], _circular([makuen, other], [sachse], end), pay, end)
    assert [p["executive_member"] for p in year["peos"]] == ["ctrn:Mr.MakuenMember", "ctrn:Mr.OtherMember"]


def test_a_single_pay_left_is_served_as_the_peo():
    """UA 2025 : Linnartz ne porte que le total, Plank les deux montants."""
    plank, linnartz = "ua:KevinPlankMember", "ua:StephanieLinnartzMember"
    tree = _circular([(linnartz, 10964002), (plank, None, 6932085)], [(plank, 10964002, 6932085)])
    year = _served_once([(plank, 10964002, 6932085), (linnartz, 10964002)], tree)
    assert year == {"peo_total_comp": 10964002.0, "peo_actually_paid_comp": 6932085.0,
                    "peos": None, "peos_combined": None, "peo_unavailable_reason": None}


def test_two_directors_on_the_main_row_stay_two():
    """REXR : deux cases au même montant sur la ligne principale, deux personnes."""
    both = [("rexr:FrankelMember", 13850545, 12928929), ("rexr:SchwimmerMember", 13850545, 12928929)]
    assert len(_served_once(both, _circular(both, both))["peos"]) == 2


@pytest.mark.parametrize("pay, tree", [
    # Le tableau de paie imprime ce total pour deux personnes : le second nom n'est pas une erreur.
    ([{"name": n, "year": 2023, "total": 600764.0} for n in ("Jason Gardner", "Mike Milotich")], True),
    # Aucune ligne principale lue : rien ne prouve l'erreur.
    ([], False),
])
def test_a_shared_pay_without_proof_stays_two(pay, tree):
    people = [(_GARDNER, 600764, -12590198), (_MILOTICH, 600764, -12590198)]
    circular = _circular(people[1:], people[:1]) if tree else None
    assert len(_served_once(people, circular, pay)["peos"]) == 2


def test_a_shared_total_is_not_enough():
    """REAL 2023 : le même total, deux versés, et chacun sa case."""
    people = [(_GARDNER, 2045929, 1450802), (_MILOTICH, 2045929, 2427264)]
    assert len(_served_once(people, _circular(people[:1], people[1:]))["peos"]) == 2


def _departure(facts, rows):
    """Une circulaire dont chaque ligne est (clôture du rendement ou None, [(membre, date, total, versé)])."""
    contexts, body = {}, ""
    for tsr_end, cells in rows:
        body += "<tr>"
        for who, end, *amounts in cells:
            cid = contexts.setdefault((who, end), f"c{len(contexts)}")
            body += "".join(f'<td><ix:nonFraction name="{c}" contextRef="{cid}">{v}</ix:nonFraction></td>'
                            for c, v in zip((_TOTAL, _PAID), amounts))
        if tsr_end:
            cid = contexts.setdefault((None, tsr_end), f"c{len(contexts)}")
            body += f'<td><ix:nonFraction name="ecd:TotalShareholderRtnAmt" contextRef="{cid}">1</ix:nonFraction></td>'
        body += "</tr>"
    heads = "".join(
        f'<xbrli:context id="{cid}">'
        + (f'<xbrldi:explicitMember dimension="ecd:IndividualAxis">{who}</xbrldi:explicitMember>' if who else "")
        + f"<xbrli:endDate>{end}</xbrli:endDate></xbrli:context>" for (who, end), cid in contexts.items())
    tree = lxml.html.fromstring(f"<html><body><div>{heads}</div><table>{body}</table></body></html>")
    records = [_peo_fact(c, end, v, who) for who, end, *amounts in facts for c, v in zip((_TOTAL, _PAID), amounts)]
    closes = {end for end, _ in rows if end}
    settled, emptied = governance.settle_departures(
        records + [_peo_fact(_AVG_TOTAL, end, 7573910) for end in closes], tree)
    return governance.build_peo_years(settled), emptied


def test_a_copy_at_the_departure_date_is_not_a_year():
    """CAT 2025 (D219-6) : Umpleby au 31/12 sur la ligne principale, et au 30/04 dans le détail."""
    close, left = "2025-12-31", "2025-04-30"
    creed, umpleby = ("CAT:Mr.CreedMember", close, 17008077, 49423389), ("CAT:Mr.UmplebyMember", close, 22191496, 82309936)
    copy = (umpleby[0], left, *umpleby[2:])
    years, emptied = _departure([creed, umpleby, copy], [(close, [umpleby, creed]), (None, [copy])])
    assert emptied == {left} and list(years) == [close]
    assert [p["peo_total_comp"] for p in years[close]["peos"]] == [17008077.0, 22191496.0]
    rows = governance.build_pvp_years(
        [{"fiscal_year_end": left, "peo_actually_paid_comp": 82309936},
         {"fiscal_year_end": close, "total_shareholder_return": 346.12}], None, years, emptied)
    assert [r["fiscal_year_end"] for r in rows] == [close]


def test_a_pay_dated_at_the_departure_returns_to_its_year():
    """CACC 2025 : la ligne principale porte Booth au 12/11 ; le détail lui prête la paie de Hegde."""
    close, left = "2025-12-31", "2025-11-12"
    hegde, booth = "cacc:VinayakR.HegdeMember", "cacc:KennethSBoothMember"
    main = [(hegde, close, 62567647, 62851930), (booth, left, 27416214, 26271243)]
    wrong = (booth, close, 62567647, 62851930)
    years, emptied = _departure([*main, wrong], [(close, main), (None, [wrong, main[1]])])
    assert emptied == {left} and list(years) == [close]
    assert [(p["executive_member"], p["peo_total_comp"], p["peo_actually_paid_comp"]) for p in years[close]["peos"]] == [
        (booth, 27416214.0, 26271243.0), (hegde, 62567647.0, 62851930.0)]


def test_an_untagged_copy_follows_the_pay_that_moved():
    """TALK 2021 : le détail redonne sans nom la paie de Frank, au même jour."""
    close, left = "2021-12-31", "2021-11-15"
    main = [("talk:MrOrenFrankMember", left, 12208580, -2149844), ("talk:MrBraunsteinMember", close, 398628, 103730)]
    copy = (None, left, 12208580, -2149844)
    years, emptied = _departure([*main, copy], [(close, main), (None, [copy])])
    assert emptied == {left} and len(years[close]["peos"]) == 2


@pytest.mark.parametrize("main, stray", [
    # SMTI 2024 : la ligne principale imprime un autre montant, rien ne prouve où va le détail.
    (("smti:FormerPEOMember", "2024-12-31", 1693865, 1168356), ("smti:FormerPEOMember", "2024-05-31", 838107, 291731)),
    # EXC 2021 : la paie de Butler sous le nom de Dominguez n'est pas une copie de la sienne.
    (("exc:MrButlerMember", "2021-12-31", 4596942, 8334991), ("exc:MrDominguezMember", "2021-11-14", 4596942, 8334991)),
])
def test_an_unproven_departure_stays_where_it_is(main, stray):
    years, emptied = _departure([main, stray], [(main[1], [main]), (None, [stray])])
    assert emptied == set() and set(years) == {main[1], stray[1]}


def test_a_year_with_a_return_is_not_a_departure():
    """BNCWW : un exercice de transition de quatre mois a son propre rendement."""
    who = "bncww:AnthonyK.McDonaldMember"
    rows = [("2025-04-30", [(who, "2025-04-30", 129202, 129202)]), ("2026-04-30", [(who, "2026-04-30", 539000, 539000)])]
    years, emptied = _departure([c for _, cells in rows for c in cells], rows)
    assert emptied == set() and len(years) == 2


def test_peo_years_serve_the_sum_of_two_directors_apart():
    """PHUN 2025 (D219-2) : la ligne sans nom vaut Krol + Chen, et porte le seul versé."""
    year = governance.build_peo_years(_PHUN_2025)["2025-12-31"]
    assert [p["executive_member"] for p in year["peos"]] == ["phun:JeremyKrolMember", "phun:StephenChenMember"]
    assert year["peos_combined"] == {"peo_total_comp": 485369.0, "peo_actually_paid_comp": 485369.0}
    assert year["peo_unavailable_reason"] == "several_peos" and year["peo_total_comp"] is None


def test_peo_years_carry_a_proven_sum_to_the_other_years():
    """La même ligne sans nom, une année où elle ne retombe sur aucune colonne (COCP 2023)."""
    facts = _phun("2023-12-31", 691361, 778000, _PHUN_2023_PEOPLE)
    assert len(governance.build_peo_years(facts)["2023-12-31"]["peos"]) == 3
    year = governance.build_peo_years(_PHUN_2025 + facts)["2023-12-31"]
    assert len(year["peos"]) == 2
    assert year["peos_combined"] == {"peo_total_comp": 691361.0, "peo_actually_paid_comp": 778000.0}


def test_peo_years_keep_the_untagged_person_of_a_year_with_one_other():
    """Une somme prouvée ailleurs ne retire personne quand une seule autre ligne reste."""
    year = governance.build_peo_years(
        _PHUN_2025 + _phun("2022-12-31", 900000, 800000, {"phun:RussellBuyseMember": 495700})
    )["2022-12-31"]
    assert len(year["peos"]) == 2 and year["peos_combined"] is None


def test_peo_years_keep_a_named_person_whose_amount_was_a_sum_another_year():
    """TCRT balise la somme de 2025 sous « Boyle » : ailleurs, ce nom reste une personne."""
    def facts(end, boyle):
        return [_peo_fact(_TOTAL, end, value, f"tcrt:{who}Member")
                for who, value in (("Mrboyle", boyle), ("MrWeis", 152044), ("Mrhogue", 143492))]
    years = governance.build_peo_years(facts("2025-12-31", 295536) + facts("2024-12-31", 800000))
    assert len(years["2025-12-31"]["peos"]) == 2 and len(years["2024-12-31"]["peos"]) == 3


def test_peo_years_join_the_two_halves_of_a_published_sum():
    """COCP 2025 : le total commun sous un membre, le versé commun sans membre."""
    end, both = "2025-12-31", "COCP:PrincipalExecutiveOfficersMember"
    year = governance.build_peo_years([
        _peo_fact(_TOTAL, end, 513672, both), _peo_fact(_PAID, end, 513677),
        _peo_fact(_TOTAL, end, 265000, "COCP:JamesMartinMember"), _peo_fact(_PAID, end, 265005, "COCP:JamesMartinMember"),
        _peo_fact(_TOTAL, end, 248672, "COCP:SamLeeMember"), _peo_fact(_PAID, end, 248672, "COCP:SamLeeMember"),
    ])[end]
    assert len(year["peos"]) == 2
    assert year["peos_combined"] == {"peo_total_comp": 513672.0, "peo_actually_paid_comp": 513677.0}


def test_a_published_sum_still_vouches_for_the_pay_ratio():
    """Le règlement laisse additionner deux dirigeants pour le ratio : le témoin reste."""
    years = governance.build_peo_years(_PHUN_2025)
    assert sorted(governance.latest_peo_totals(years)) == [177952.0, 307417.0, 485369.0]


def test_peo_years_accept_a_rounded_double_and_refuse_a_contradiction():
    """AVGO 2025 : le tableau dit 2 268 M$, la note 2 267 505 200 $."""
    rounded = governance.build_peo_years([
        _peo_fact(_PAID, "2025-11-02", 2268000000), _peo_fact(_PAID, "2025-11-02", 2267505200),
    ])["2025-11-02"]
    assert rounded["peo_actually_paid_comp"] == 2268000000.0
    conflict = governance.build_peo_years([
        _peo_fact(_PAID, "2025-11-02", 2268000000), _peo_fact(_PAID, "2025-11-02", 50000000),
    ])["2025-11-02"]
    assert conflict["peo_actually_paid_comp"] is None
    assert conflict["peo_unavailable_reason"] == "ambiguous_peo"


def test_pay_ratio_refuses_the_median_served_as_the_ceo_pay_of_podd():
    """94 703 $ ne recoupe aucun des deux dirigeants de 2025."""
    totals = governance.latest_peo_totals(governance.build_peo_years(PODD_PEO_FACTS))
    assert sorted(totals) == [13224270.0, 18858968.0]
    result = governance.build_pay_ratio(213, 94703, None, 0.0, totals)
    assert result["ceo_compensation"] is None
    assert result["degraded_reason"] == "ceo_comp_mismatch"
    # L'un des deux suffit à confirmer.
    assert governance.build_pay_ratio(213, 18858968, None, 0.0, totals)[
        "ceo_compensation"] == 18858968.0


def test_pvp_years_take_the_reading_by_person():
    records = [{"fiscal_year_end": "2024-12-31", "peo_actually_paid_comp": 0}]
    totals = [{"fiscal_year_end": "2024-12-31", "peo_total_comp": 0, "neo_avg_total_comp": 3341659}]
    year = governance.build_pvp_years(
        records, totals, governance.build_peo_years(PODD_PEO_FACTS))[0]
    assert year["peo_total_comp"] == 13302350.0
    assert year["peo_actually_paid_comp"] == 32707769.0
    assert year["neo_avg_total_comp"] == 3341659.0


def test_fetch_governance_sync_reads_the_peo_person_by_person(monkeypatch):
    """Le chemin réel, de l'instance au payload : les zéros d'edgartools n'y sont plus."""
    statement = SimpleNamespace(
        peo_total_comp=0.0,
        ceo_pay_ratio=SimpleNamespace(
            ratio=213, ceo_compensation=94703, median_employee_compensation=None),
        pay_vs_performance=_Frame([
            {"fiscal_year_end": "2024-12-31", "peo_actually_paid_comp": 0},
            {"fiscal_year_end": "2025-12-31", "peo_actually_paid_comp": 0},
        ]),
        executive_compensation=_Frame([
            {"fiscal_year_end": "2024-12-31", "peo_total_comp": 0},
            {"fiscal_year_end": "2025-12-31", "peo_total_comp": 0},
        ]),
        peo_name="Ashley McEvoy", company_selected_measure=None, performance_measures=[],
        summary_compensation_table=None, director_compensation_table=None,
        voting_proposals=[], _facts_dataframe=_Frame(PODD_PEO_FACTS),
    )
    _patch_edgar(monkeypatch, statement)
    payload = _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    years = payload["pay_vs_performance"]["years"]
    assert [y["peo_total_comp"] for y in years] == [13302350.0, None]
    assert len(years[1]["peos"]) == 2
    assert payload["pay_ratio"]["ceo_compensation"] is None
    # D213 : un ratio sans médiane est compté, il ne l'était pas.
    assert payload["counters"]["degraded_fields"] == [
        "ceo_compensation", "median_employee_compensation"]


@pytest.mark.parametrize(
    "symbol, table, name, column, expected",
    [
        ("TTAN", "directors", "Michael Brown", "stock_awards", 199765),  # « Stockawards($)(2) »
        ("PODD", "directors", "Luciana Borio", "stock_awards", 249738),  # « StockAwards(1) »
        # D174 : servi « George KurtzChief Executive Officer » avant la coupe.
        ("CRWD", "executives", "George Kurtz", "stock_awards", 31850681),
    ],
)
def test_collated_proxy_headers_are_read_as_published_columns(
    monkeypatch, symbol, table, name, column, expected
):
    """D172 : les grilles RÉELLES gelées, lues par le vrai lecteur d'edgartools."""
    from edgar.proxy import html_extractor

    frozen = json.loads(
        Path("docs/phase0/actions-administrateurs-brut.json").read_text(encoding="utf-8")
    )
    grid = frozen["symbols"][symbol]["grids"][table]
    governance.relax_proxy_headers(html_extractor)
    governance.read_people_names(html_extractor)
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    extract =(html_extractor.extract_director_compensation if table == "directors"
               else html_extractor.extract_summary_compensation)
    row = next(r for r in extract(True) if r.name == name)
    assert getattr(row, column) == expected


def test_relaxing_proxy_headers_twice_changes_nothing():
    from edgar.proxy import html_extractor

    governance.relax_proxy_headers(html_extractor)
    once = [p.pattern for _, p in html_extractor._DIR_COMP_COLUMN_PATTERNS]
    governance.relax_proxy_headers(html_extractor)
    assert [p.pattern for _, p in html_extractor._DIR_COMP_COLUMN_PATTERNS] == once
    assert not any(r"\s+" in pattern for pattern in once)


@pytest.mark.parametrize("header, expected", [
    ("RestrictedStock Units(1)", "stock_awards"),  # CAT
    ("Restricted Stock Unit Awards ($)", "stock_awards"),
    # Ni un nombre d'unités détenues, ni des honoraires pris en unités (PG).
    ("Restricted Stock Units (#)", None),
    ("Restricted Stock Units Outstanding", None),
    ("Grant Date Fair Value of RSUs($)", None),
])
def test_a_restricted_stock_units_header_is_a_stock_award(header, expected):
    """D179."""
    from edgar.proxy import html_extractor

    governance.relax_proxy_headers(html_extractor)
    governance.read_restricted_units(html_extractor)
    governance.read_restricted_units(html_extractor)  # rejouer ne change rien
    assert html_extractor._classify_dir_comp_column(header) == expected
    assert html_extractor._classify_sct_column(header) == expected


@pytest.mark.parametrize("gel, symbol, name, options", [
    ("montants-decales-brut", "CAT", "JAMES C. FISH, JR.", None),
    # RMD : la même valeur sortait en OPTIONS, la colonne d'options est vide.
    ("unites-restreintes-brut", "RMD", "Carol Burt", None),
])
def test_restricted_stock_units_are_served_as_stock_awards(
    monkeypatch, gel, symbol, name, options
):
    from edgar.proxy import html_extractor

    frozen = json.loads(Path(f"docs/phase0/{gel}.json").read_text(encoding="utf-8"))
    grid = frozen["symbols"][symbol]["grids"]["directors"]
    governance.relax_proxy_headers(html_extractor)
    governance.read_offset_amounts(html_extractor)
    governance.read_restricted_units(html_extractor)
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    rows = html_extractor.extract_director_compensation(True)
    row = next(r for r in rows if r.name.startswith(name.split(",")[0]))
    assert row.stock_awards and row.option_awards == options


@pytest.mark.parametrize("header, expected", [
    ("StockOptions(2)", "option_awards"),  # UTHR
    ("Non-QualifiedStockOptions(3)", "option_awards"),  # LH
    ("Option/SARAwards ($)(2)", "option_awards"),  # HCA
    ("StockOptions(3)($)", "option_awards"),  # GEHC
    # Ni un nombre de titres, ni une colonne mêlée.
    ("Stock Options (#)", None),
    ("Stock Options Outstanding", None),
    ("RSUs/Options", None),
])
def test_a_stock_options_header_is_an_option_award(header, expected):
    """D184."""
    from edgar.proxy import html_extractor

    governance.relax_proxy_headers(html_extractor)
    governance.read_option_headers(html_extractor)
    governance.read_option_headers(html_extractor)  # rejouer ne change rien
    assert html_extractor._classify_dir_comp_column(header) == expected
    assert html_extractor._classify_sct_column(header) == expected


def test_stock_options_of_directors_are_served_and_tie_to_the_total(monkeypatch):
    from edgar.proxy import html_extractor

    frozen = json.loads(
        Path("docs/phase0/unites-restreintes-brut.json").read_text(encoding="utf-8"))
    grid = frozen["symbols"]["UTHR"]["grids"]["directors"]
    governance.relax_proxy_headers(html_extractor)
    governance.read_offset_amounts(html_extractor)
    governance.read_restricted_units(html_extractor)
    governance.read_option_headers(html_extractor)
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    rows = [r for r in html_extractor.extract_director_compensation(True) if r.option_awards]
    assert rows
    for row in rows:
        parts = sum(getattr(row, c) or 0 for c in governance._DIRECTOR_COLUMNS[:-1])
        assert abs(parts - row.total) <= 2


def test_fetch_governance_sync_relaxes_the_headers_before_reading(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "relax_proxy_headers", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def _frozen_executives(monkeypatch, symbol, gel="actions-administrateurs-brut.json"):
    """Les dirigeants qu'edgartools tire de la grille RÉELLE gelée (D174)."""
    from edgar.proxy import html_extractor

    frozen = json.loads(Path(f"docs/phase0/{gel}").read_text(encoding="utf-8"))
    grid = frozen["symbols"][symbol]["grids"]["executives"]
    governance.relax_proxy_headers(html_extractor)
    governance.read_people_names(html_extractor)
    governance.read_people_names(html_extractor)  # rejouer ne change rien
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    return html_extractor.extract_summary_compensation(True)


@pytest.mark.parametrize("gel, symbol, names", [
    # D177 : la fin d'un intitulé sur la ligne d'un exercice antérieur.
    ("brut", "PGR", ["Susan Patricia Griffith", "John P. Sauerland",
                     "Patrick K. Callahan", "Karen B. Bailo", "John Murphy"]),
    ("c-brut", "FAST", ["Daniel L. Florness", "Max H. Tunnicliff", "Sheryl A. Lisowski",
                        "Jeffery M. Watts", "Charles S. Miller", "John L. Soderberg",
                        "Holden Lewis"]),
    ("c-brut", "HCA", ["Samuel N. Hazen", "Michael A. Marks", "Jon M. Foster",
                       "Michael R. McAlevey", "Michael S. Cuffe, M.D."]),
    # D177 : « Group President » et « Retired » collés au nom.
    ("c-brut", "APD", ["Eduardo Menezes", "Melissa N. Schaeffer", "Kurt Lefevere",
                       "Matthew Lepore", "Francesco Maione"]),
    ("c-brut", "CSX", ["Stephen F. Angel", "Kevin S. Boone", "Michael A. Cory",
                       "Stephen Fortune", "Diana B. Sorfleet", "Joseph R. Hinrichs",
                       "Sean R. Pelkey"]),
])
def test_the_end_of_a_title_is_never_served_as_a_person(monkeypatch, gel, symbol, names):
    rows = _frozen_executives(monkeypatch, symbol, f"noms-dirigeants-{gel}.json")
    assert list(dict.fromkeys(r.name for r in rows)) == names


@pytest.mark.parametrize("symbol, served, person", [
    # D181 : la troisième ligne d'un intitulé, sans mot de fonction.
    ("EXPD", "Geographies", "Kelly K. Blacker"),
    ("TER", "Test", "Shannon Poulin"),
])
def test_the_third_line_of_a_title_is_never_a_person(monkeypatch, symbol, served, person):
    rows = _frozen_executives(monkeypatch, symbol, "intitules-restants-d-brut.json")
    names = [r.name for r in rows]
    assert served not in names
    assert [r.year for r in rows if r.name == person] == [2025, 2024, 2023]


@pytest.mark.parametrize("gel, symbol, names", [
    # D187 : FHN servait quatre paies 2025 sous le nom du directeur général.
    ("intitules-exec-brut", "FHN", ["D.B. Jordan", "H. Dmuchowski", "A.J. Restel",
                                    "T.S. LoCascio", "D.T. Popwell"]),
    ("intitules-exec-brut", "CVLT", ["Sanjay Mirchandani", "Gary Merrill",
                                     "Danielle Abrahamsen", "Jen DiRico"]),
    # L'intitulé au-dessus finit par une virgule : « Bruker BioSpin Group » le suit.
    ("exercices-manquants-brut", "BRKR", [
        "Frank H. Laukien, Ph.D.", "Gerald N. Herman", "Falko Busse, Ph.D.",
        "Mark R. Munch, Ph.D.", "Juergen W. Srega"]),
    # « Wilsonb » : la note « b » cite « Mr. Wilson ».
    ("cases-voisines-brut", "MKL", ["Thomas S. Gayner", "Michael R. Heaton", "Simon Wilson",
                                    "Richard R. Grinnan", "Brian J. Costanzo"]),
    ("intitules-suite-brut", "WSBC", [
        "Jeffrey H. Jackson", "Daniel K. Weiss, Jr.", "Jayson M. Zatta", "Michael L. Perkins",
        "Jan M. Pattishall-Krupinski", "Brent E. Richmond"]),
    ("intitules-suite-brut", "APPN", [
        "Matthew Calkins", "Srdjan Tanjga", "Mark Lynch", "Robert Kramer", "Mark Dorsey",
        "Pavel Zamudio-Ramirez"]),
    ("intitules-suite-brut", "ARQT", [
        "Todd Franklin Watanabe", "Latha Vairavan", "Patrick E. Burnett", "L. Todd Edwards",
        "Masaru Matsuda, J.D.", "David Topper"]),
])
def test_every_name_served_is_a_person(monkeypatch, gel, symbol, names):
    rows = _frozen_executives(monkeypatch, symbol, f"{gel}.json")
    assert list(dict.fromkeys(r.name for r in rows)) == names


def test_a_colleague_s_pay_is_not_read_under_the_name_above(monkeypatch):
    # D181 : « CHERECWICHChief Operating Officer » passait pour la suite de
    # l'intitulé du dirigeant d'avant, qui recevait sa rémunération.
    rows = _frozen_executives(monkeypatch, "NTRS", "intitules-restants-d-brut.json")
    assert list(dict.fromkeys(r.name for r in rows)) == [
        "MICHAEL G. O’GRADY", "DAVID W. FOX, JR.", "PETER B. CHERECWICH",
        "JASON J. TYLER", "THOMAS A. SOUTH"]


@pytest.mark.parametrize("grid", [
    # Rangé du plus ancien au plus récent : un nom sur un exercice antérieur
    # est bien une autre personne.
    [["Ann Lee, President", "2024"], ["", "2025"], ["Bob Ray, President", "2024"]],
    # La première ligne de la personne suivante porte le dernier exercice.
    [["Ann Lee, President", "2025"], ["Bob Ray, President", "2025"]],
    # Le nom est sur une ligne sans exercice lisible : la cellule n'est pas
    # celle de la ligne chiffrée, rien n'est rattaché à la personne d'avant.
    [["Ann Lee, President", "2025"], ["Bob Ray, President", ""], ["", "2024"]],
])
def test_a_person_is_not_merged_into_the_one_above(monkeypatch, grid):
    money = ["1,000", "2,000", "3,000", "6,000"]
    full = [["Name", "Year", "Salary", "Bonus", "Stock Awards", "Total"]]
    full += [row + money for row in grid]
    from edgar.proxy import html_extractor

    governance.read_people_names(html_extractor)
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: full)
    rows = html_extractor.extract_summary_compensation(True)
    assert rows[-1].name == "Bob Ray"


def test_a_job_title_below_a_name_stays_with_that_person(monkeypatch):
    rows = _frozen_executives(monkeypatch, "MPWR")
    assert [r.name for r in rows[::3]] == [
        "Michael Hsing", "Bernie Blegen", "Deming Xiao", "Maurice Sciammas", "Saria Tseng"]
    assert {r.name for r in rows[:3]} == {"Michael Hsing"}
    assert {r.title for r in rows[:3]} == {
        "Chairman of the Board, President and Chief Executive Officer"}
    assert [r.year for r in rows[:3]] == [2025, 2024, 2023]


def test_a_name_printed_on_a_line_without_amounts_is_kept(monkeypatch):
    rows = _frozen_executives(monkeypatch, "AMD")  # tous les noms perdus avant D174
    assert rows[0].name == "Lisa T. Su"
    assert rows[0].title == "Chair, President and Chief Executive Officer"
    assert "Jean Hu" in {r.name for r in rows}


@pytest.mark.parametrize("symbol, names", [
    ("CRWD", ["George Kurtz", "Michael Sentonas", "Burt Podbere", "Shawn Henry"]),
    ("JPM", ["James Dimon", "Mary Callahan Erdoes", "Troy Rohrbaugh", "Douglas Petno",
             "Jeremy Barnum", "Daniel Pinto"]),
])
def test_a_title_glued_to_the_name_is_cut_off(monkeypatch, symbol, names):
    rows = _frozen_executives(monkeypatch, symbol)
    assert list(dict.fromkeys(r.name for r in rows)) == names


@pytest.mark.parametrize("cell, name", [
    # Formes vues sur le panel B, lu après l'écriture de la première règle.
    ("TED SARANDOS co-Chief Executive Officer and", "TED SARANDOS"),
    ("Hugh F. Johnston3Senior", "Hugh F. Johnston"),
    ("Sowmyanarayan Sampath** Former", "Sowmyanarayan Sampath"),
    ("Philip P. Boudreau,Executive", "Philip P. Boudreau"),
    ("Ernesto Torres Cantú(8)Head of International", "Ernesto Torres Cantú"),
    ("Walter W. Bettinger II Co-Chairman", "Walter W. Bettinger II"),
    # L'appel de note au MILIEU d'un nom reste : seul un appel final est retiré.
    ("Samit Hirawat(8), M.D.Former", "Samit Hirawat(8), M.D."),
    ("Maria Franco-Lopez", "Maria Franco-Lopez"),
    ("Jane Fraser", "Jane Fraser"),
    ("Co-President and", ""),
    ("2025", ""),  # RTX, ACN : l'exercice, dans la colonne du nom
    ("Restaurant Experience Officer", ""),
    # D181 : « VP », « Founder », « Co- » après une virgule, noms en capitales.
    ("VP and CFO", ""),
    ("Stephanie N. WilliamsVP and Controller", "Stephanie N. Williams"),
    ("Jeffrey P. Bezos Founder and Executive Chair", "Jeffrey P. Bezos"),
    ("Jitendra Mohan,Co-Founder,Chief Executive Officer", "Jitendra Mohan"),
    ("MICHAEL G. O’GRADYChairman and", "MICHAEL G. O’GRADY"),
    # D181 : l'appel de note suivi d'une virgule, ou fait de deux numéros.
    ("John W. Ketchum(2), Chairman, President and CEO", "John W. Ketchum"),
    ("Bradley D. Kohn10, 11 Former Senior Vice President", "Bradley D. Kohn"),
    # D185 : « Exec VP » (EQT), parenthèse (AR), chiffre romain collé (COO).
    ("J.E.B. BolenExec VP Operations", "J.E.B. Bolen"),
    ("Michael N. Kennedy (Chief Executive Officer)", "Michael N. Kennedy"),
    ("Gerard H. Warner IIIPresident, CooperVision, Inc.", "Gerard H. Warner III"),
    ("Paul M. Rady (Chairman Emeritus, Former Chairman)", "Paul M. Rady"),
    ("Robert (Chip) Smith", "Robert (Chip) Smith"),
    # D187 : SEVP, (Sr., Special Advisor, Business Group, Director, Corporate, former.
    ("H. DmuchowskiSEVP—Chief Financial Officer", "H. Dmuchowski"),
    ("Yvette K. Schultz (Sr. Vice President—Legal, Director)", "Yvette K. Schultz"),
    ("Gary D. FieldsSpecial Advisor to the Board", "Gary D. Fields"),
    ("Alvin C. Collins Business Group President,Mission Solutions", "Alvin C. Collins"),
    ("Jason MurrayDirector, Co-Founder, Chief Executive Officer", "Jason Murray"),
    ("James P. Winters(9)Corporate Vice President, Manufacturing", "James P. Winters"),
    ("Michael R. Heatonformer Executive Vice President", "Michael R. Heaton"),
    ("CCO", ""),
    ("CAO and Treasurer", ""),
    ("Head of Corporate M&A", ""),
    ("Cao Wei", "Cao Wei"),  # un nom, pas le sigle
    ("Ann Lee Sr.", "Ann Lee Sr."),
    # D190 : « Sr. », un tiret ou des diplômes en tête ; « Principal », « General
    # Manager », « GM », « Global », « Director, » collés ; appel « 5/ ».
    ("Sr. Executive Vice", ""),
    ("–President and Chief Executive Officer", ""),
    ("– Senior Vice President,", ""),
    ("M.D., Ph.D.", ""),
    ("Kevin D. Chapman(1) Principal Executive Officer", "Kevin D. Chapman"),
    ("Robert Kramer(5)General Manager", "Robert Kramer"),
    ("Ilene R. BaylinsonGM U.S. Services", "Ilene R. Baylinson"),
    ("ANDREW MCDONALD,Global President & COO", "ANDREW MCDONALD"),
    ("J. Shannon Slocum Director, Executive Vice President", "J. Shannon Slocum"),
    ("Heng W. Chen 5/ Former Executive Vice President", "Heng W. Chen"),
    ("Michele Weisbaum (General Counsel)", "Michele Weisbaum"),
    ("Masaru Matsuda, J.D.", "Masaru Matsuda, J.D."),
    # D197-2 : la suite d'un nom ou d'un poste n'est pas une personne.
    ("Jr., VP/General", ""),
    ("of the Company and State Bank", ""),
    # Séparateurs, appels de note en liste, points de conduite, signes invisibles.
    ("Bradley S. Paulsen – Chief Executive Officer", "Bradley S. Paulsen"),
    ("Wes Powell —", "Wes Powell"),
    ("Derek J. Leathers –Chairman", "Derek J. Leathers"),
    ("Lior Golan;CTO", "Lior Golan"),
    ("Scott A. Minder: Former Senior Vice President", "Scott A. Minder"),
    ("Jeffrey A. Stopko, age 63President and CEO", "Jeffrey A. Stopko"),
    ("Charles Lyon (a), (d)", "Charles Lyon"),
    ("Robert M. Robuck (6, 7)", "Robert M. Robuck"),
    ("Jay C. Horgen ..........", "Jay C. Horgen"),
    ("Phenix Q. Kiamilev†", "Phenix Q. Kiamilev"),
    ("Ellen M. Cotter \u200eChief Executive Officer", "Ellen M. Cotter"),
    # Un poste collé à une majuscule, ou dont le début n'était pas reconnu.
    ("William E. Matthews VChief Financial Officer", "William E. Matthews V"),
    ("William J. Lynn IIIFormer Chairman and CEO", "William J. Lynn III"),
    ("GEORGE L. HOLMExecutive Chair", "GEORGE L. HOLM"),
    ("ERIKA T. DAVISEVP & Chief Human Resources Officer", "ERIKA T. DAVIS"),
    ("Oguzhan Atay, PhDChief Executive Officer", "Oguzhan Atay, PhD"),
    ("Jon AddisonCRO", "Jon Addison"),
    ("Birgit Girshick Corporate Executive Vice President", "Birgit Girshick"),
    ("Greg Gates Group Managing Director", "Greg Gates"),
    ("Alan T. Roth East Region President", "Alan T. Roth"),
    ("Timothy J. RogelstadSr. Vice President", "Timothy J. Rogelstad"),
    ("Elaine Sanders, Vice", "Elaine Sanders"),
    ("Max P. Bowman, VP/", "Max P. Bowman"),
    ("James H. Walter Co‑Chief Executive Officer", "James H. Walter"),
    # Ce qui ressemble à un poste ou à un séparateur et n'en est pas un.
    ("David Vice", "David Vice"),
    ("Dean General", "Dean General"),
    ("Ji-Yeun Lee", "Ji-Yeun Lee"),
    ("Tae‑Sik Yoon", "Tae‑Sik Yoon"),
    ("Andy (Kuo-Ting) Tsong", "Andy (Kuo-Ting) Tsong"),
    ("Melissa Kapity (formerly Aquino)", "Melissa Kapity (formerly Aquino)"),
    ("Randall Forner", "Randall Forner"),
    # D211.
    ("PFO Gerald S. Blaskie", "Gerald S. Blaskie"),
    ("Statutory Manager (10)", ""),
    ("Jane Doe Manager", "Jane Doe Manager"),
])
def test_one_name_cell(cell, name):
    from edgar.proxy import html_extractor

    governance.read_people_names(html_extractor)
    html_extractor._split_name_title("Ann Smith")  # une personne est en cours
    assert html_extractor._split_name_title(cell)[0] == name


def test_the_title_read_for_one_table_does_not_leak_into_the_next(monkeypatch):
    _frozen_executives(monkeypatch, "MPWR")
    rows = _frozen_executives(monkeypatch, "CRWD")
    assert not any("Chairman of the Board" in r.title for r in rows)


def test_fetch_governance_sync_reads_the_names_before_the_table(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_people_names", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


@pytest.mark.parametrize("symbol, table, name, year, column, expected", [
    # D175 : montant à plusieurs cellules de son en-tête, derrière un « $ ».
    ("GE", "directors", "Margaret Billson", None, "stock_awards", 201925),
    ("JNJ", "directors", "M. C. Beckerle", None, "fees_earned", 150000),
    # Ligne entière perdue : aucun des trois montants n'était sous son en-tête.
    ("AVGO", "directors", "Diane M. Bryant", None, "stock_awards", 262568),
    # Prime à une cellule à GAUCHE de son en-tête.
    ("AVGO", "executives", "Kirsten M. Spears", 2024, "non_equity_incentive", 612499),
    # Appel de note en lettre : « 44,541(d) ».
    ("PM", "directors", "André Calantzopoulos", None, "other_compensation", 44541),
])
def test_an_amount_shifted_from_its_header_is_read(
    monkeypatch, symbol, table, name, year, column, expected
):
    from edgar.proxy import html_extractor

    frozen = json.loads(
        Path("docs/phase0/actions-administrateurs-brut.json").read_text(encoding="utf-8")
    )
    grid = frozen["symbols"][symbol]["grids"][table]
    governance.relax_proxy_headers(html_extractor)
    governance.read_offset_amounts(html_extractor)
    governance.read_offset_amounts(html_extractor)  # rejouer ne change rien
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    extract = (html_extractor.extract_director_compensation if table == "directors"
               else html_extractor.extract_summary_compensation)
    row = next(r for r in extract(True)
               if r.name.startswith(name) and getattr(r, "year", None) == year)
    assert getattr(row, column) == expected


@pytest.mark.parametrize("row", [
    # La somme ne tombe pas sur le total publié : rien n'est rempli.
    ["Ann", "", "", "100", "", "", "200", "", "", "999"],
    # Deux montants dans le bloc d'une même colonne : ambigu, rien n'est rempli.
    ["Ann", "", "", "100", "", "200", "", "", "", "300"],
])
def test_a_shifted_amount_that_cannot_be_checked_stays_empty(row):
    from edgar.proxy import html_extractor

    governance.read_offset_amounts(html_extractor)
    col_map = {"name": 0, "fees_earned": 1, "stock_awards": 7, "total": 9}
    assert html_extractor._get_dollar_from_row(row, col_map, "fees_earned") is None


def test_fetch_governance_sync_reads_shifted_amounts(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_offset_amounts", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def test_a_year_shifted_from_its_header_keeps_the_row(monkeypatch):
    """D178 : la grille RÉELLE de TMDX, dont la ligne 2025 sortait de la réponse."""
    from edgar.proxy import html_extractor

    for name in ("_split_header_data", "extract_summary_compensation",
                 "_reads_shifted_years"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    governance.relax_proxy_headers(html_extractor)
    governance.read_offset_amounts(html_extractor)
    governance.read_shifted_years(html_extractor)
    governance.read_shifted_years(html_extractor)  # rejouer ne change rien
    rows = _frozen_executives(monkeypatch, "TMDX")
    assert [(r.total, r.salary) for r in rows if r.year == 2025][0] == (10915533, 776923)
    assert len([r for r in rows if r.year == 2025]) == 5  # quatre en poste, un parti


def test_a_recovered_row_reads_each_amount_under_its_own_header(monkeypatch):
    """D178 : AAPL 2024 est décalée d'une case à GAUCHE ; lue sans la remettre en
    place, les actions sortaient en salaire (58 088 946)."""
    from edgar.proxy import html_extractor

    for name in ("_split_header_data", "extract_summary_compensation",
                 "_reads_shifted_years"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    governance.relax_proxy_headers(html_extractor)
    governance.read_offset_amounts(html_extractor)
    governance.read_shifted_years(html_extractor)
    row = next(r for r in _frozen_executives(monkeypatch, "AAPL")
               if r.name == "Tim Cook" and r.year == 2024)
    assert (row.salary, row.stock_awards, row.total) == (3000000, 58088946, 74609802)


def _read_exercises(monkeypatch, symbol, gel):
    from edgar.proxy import html_extractor

    for name in ("_split_header_data", "extract_summary_compensation",
                 "_reads_shifted_years"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    governance.relax_proxy_headers(html_extractor)
    governance.read_offset_amounts(html_extractor)
    governance.read_shifted_years(html_extractor)
    return _frozen_executives(monkeypatch, symbol, gel)


def test_a_year_left_of_its_header_keeps_the_prior_exercises(monkeypatch):
    """D183 : chez JPM l'année 2024 et 2023 tombe dans la colonne du nom, et un
    appel de note sans parenthèses vidait les montants 2025 du directeur général."""
    rows = _read_exercises(monkeypatch, "JPM", "actions-administrateurs-brut.json")
    dimon = {r.year: (r.salary, r.total) for r in rows if r.name == "James Dimon"}
    assert dimon == {2025: (1500000, 40632724), 2024: (1500000, 37683462),
                     2023: (1500000, 35960259)}


def test_a_name_on_its_own_line_is_read_when_no_column_holds_names(monkeypatch):
    """D183 : IQV n'a pas de colonne de noms, et ne servait aucune ligne."""
    rows = _read_exercises(monkeypatch, "IQV", "annee-decalee-brut.json")
    assert len(rows) == 13
    assert (rows[0].name, rows[0].year, rows[0].total) == ("Ari Bousbib", 2025, 28128245)
    assert rows[-1].name == "Eric M. Sherbet"


def test_a_named_director_is_never_merged_into_the_one_above(monkeypatch):
    """D193 : chez FELE « Gregg C. Sengstack, … Chairperson » passait pour la fin
    de l'intitulé de Ruzynski, qui recevait sa paie 2024."""
    rows = _read_exercises(monkeypatch, "FELE", "salaire-decale-3-brut.json")
    paid = {(r.name, r.year): r.total for r in rows}
    assert paid["Gregg C. Sengstack", 2024] == 7926384
    # Ses propres années antérieures restent illisibles (deux colonnes d'actions,
    # D195) : absentes, jamais remplacées par celles d'un autre.
    assert paid.get(("Joseph A. Ruzynski", 2024)) is None


def test_a_transition_period_is_not_served_as_a_fiscal_year(monkeypatch):
    """D193 : SPHR servait « TP 2024 » comme l'exercice 2024."""
    rows = _read_exercises(monkeypatch, "SPHR", "salaire-decale-3-brut.json")
    paid = {(r.name, r.year): r.total for r in rows}
    assert paid["James L. Dolan", 2024] == 27441193
    assert paid["James L. Dolan", 2023] == 16310205
    assert 17997716 not in paid.values()


def test_a_bare_number_before_the_amount_stays_ambiguous():
    """D183 : seul un petit entier écrit APRÈS le montant est un appel de note."""
    columns = {"name": 0, "salary": 2, "total": 7}
    note = ["Ann", "", "100", "6", "", "", "", "100"]
    before = ["Ann", "6", "100", "", "", "", "", "100"]
    assert governance._block_amounts(note, columns)["salary"] == "100"
    assert governance._block_amounts(before, columns) is None


@pytest.mark.parametrize("cells", [
    # La somme ne tombe pas sur le total publié : la ligne reste écartée.
    ["", "", "", "", "2025", "", "100", "", "999"],
    # Deux années dans le bloc : on ne choisit pas.
    ["", "", "", "2024", "2025", "", "100", "", "100"],
])
def test_a_shifted_year_that_cannot_be_checked_drops_the_row(cells):
    columns = {"name": 0, "year": 2, "salary": 6, "total": 8}
    from edgar.proxy import html_extractor

    assert governance._unshifted_row(cells, columns, html_extractor._parse_comp_dollar) is None


@pytest.mark.parametrize("symbol, gel, name, year, salary, total", [
    # AM : le salaire « 200,075 » tombait sous « Year », servi comme l'exercice 2000.
    ("AM", "intitules-exec-brut.json", "Michael N. Kennedy", 2024, 200075, 4770609),
    ("TFX", "intitules-exec-brut.json", "Liam J. Kelly", 2024, 1106950, 9204397),
    ("MKL", "cases-voisines-brut.json", "Thomas S. Gayner", 2023, 1050000, 8068291),
    # MKL : un salaire suivi d'une lettre d'appel de note (« $859,896c »).
    ("MKL", "cases-voisines-brut.json", "Simon Wilson", 2025, 859896, 4772772),
])
def test_a_row_without_its_name_cell_keeps_the_prior_exercise(
    symbol, gel, name, year, salary, total
):
    """D189 : la case du nom n'est pas répétée, la ligne glisse à gauche."""
    from scripts.measure_salaire_decale import read  # la chaîne de production

    frozen = json.loads(Path(f"docs/phase0/{gel}").read_text(encoding="utf-8"))
    rows = read("executives", frozen["symbols"][symbol]["grids"]["executives"], True)
    row = next(r for r in rows if r["name"] == name and r["year"] == year)
    assert (row["salary"], row["total"]) == (salary, total)
    assert all(r["year"] != 2000 for r in rows)


@pytest.mark.parametrize("row", [
    # La somme ne tombe pas sur le total publié.
    ["2024", "", "100", "", "999"],
    # Aucune année ne tombe dans la colonne « Year » une fois la ligne reculée.
    ["", "2024", "100", "", "100"],
])
def test_a_short_row_that_cannot_be_checked_is_left_alone(row):
    from edgar.proxy import html_extractor

    columns = {"name": 0, "year": 2, "salary": 4, "total": 6}
    assert governance._indented_row(row, 7, columns, html_extractor._get_dollar_from_row) is None


def test_a_table_that_would_give_someone_two_rows_a_year_is_not_moved_back():
    """D189 : SPHR, une période de transition ; reculer ses lignes ferait un doublon."""
    from scripts.measure_intitules_colles import frozen
    from scripts.measure_salaire_decale import read

    grid = next(g for key, g in frozen().items() if key.endswith(" SPHR"))
    keys = [(r["name"], r["year"]) for r in read("executives", grid, True)]
    assert keys and len(keys) == len(set(keys))


def test_a_name_followed_by_principal_officer_recovers_the_earlier_years():
    """D190 : RNST, « Principal » collé ; D189 ne pouvait pas y reculer les lignes.

    Mabry recevait sa paie sous « Chapman ». Les huit lignes retrouvées retombent
    sur leur total publié (`docs/phase0/intitules-reste.md`).
    """
    from scripts.measure_salaire_decale import read

    frozen = json.loads(Path("docs/phase0/intitules-suite-brut.json").read_text(encoding="utf-8"))
    rows = read("executives", frozen["symbols"]["RNST"]["grids"]["executives"], True)
    pay = {(r["name"], r["year"]): r["salary"] for r in rows}
    assert pay["C. Mitchell Waycaster", 2024] == 765000
    assert pay["Kevin D. Chapman", 2024] == 630000
    assert pay["James C. Mabry IV", 2024] == 560000
    assert pay["James C. Mabry IV", 2023] == 560000


def test_an_amount_in_the_year_column_is_never_read_as_a_year():
    columns = {"name": 0, "year": 2, "salary": 4, "total": 6}
    row = ["Ann", "", "200,075", "", "100", "", "100"]
    assert governance._without_amount_years(row, columns)[2] == ""


def test_fetch_governance_sync_reads_shifted_years(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_shifted_years", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def test_pvp_years_sorts_out_of_order_input():
    years = governance.build_pvp_years(list(reversed(AAPL_PVP_ROWS)), AAPL_EXEC_COMP_ROWS)
    assert [y["fiscal_year_end"] for y in years] == ["2021-09-25", "2025-09-27"]


def test_pvp_missing_column_is_null_not_zero():
    years = governance.build_pvp_years([{"fiscal_year_end": "2025-12-31"}])
    assert years[0]["net_income"] is None
    assert years[0]["peer_group_tsr"] is None


def test_pvp_empty_input_yields_empty_list():
    assert governance.build_pvp_years(None) == []
    assert governance.build_pvp_years([]) == []


# ---------------------------------------------------------------------------
# Rémunérations nominatives
# ---------------------------------------------------------------------------


def test_compensation_rows_normalise_names_and_keep_zero_columns():
    rows, empty = governance.build_compensation_rows(AAPL_SCT_ROWS)
    assert rows[0]["name"] == "Tim Cook"
    assert rows[0]["total"] == 74294811.0
    assert rows[0]["bonus"] is None
    assert rows[1]["name"] == "Deirdre O'Brien Senior Vice"
    assert empty == 0


def test_compensation_row_without_any_amount_is_kept_but_counted():
    """JPM : le nom et la fonction sont eux-mêmes de l'information."""
    rows, empty = governance.build_compensation_rows(JPM_SCT_ROWS)
    assert len(rows) == 1
    assert rows[0]["name"] == "James DimonChairman and CEO"
    assert rows[0]["title"] is None
    assert all(rows[0][c] is None for c in ("salary", "total", "bonus"))
    assert empty == 1


def test_compensation_row_without_name_is_dropped():
    rows, _ = governance.build_compensation_rows([{"name": "  ", "total": 1}])
    assert rows == []


def test_compensation_rows_are_bounded():
    many = [{"name": f"Person {i}", "total": i} for i in range(200)]
    rows, _ = governance.build_compensation_rows(many)
    assert len(rows) == governance.MAX_COMPENSATION_ROWS


def test_director_rows_use_their_own_columns():
    rows, empty = governance.build_director_rows(AAPL_DIRECTOR_ROWS)
    assert rows[0]["name"] == "Wanda Austin"
    assert rows[0]["fees_earned"] == 100000.0
    assert rows[0]["total"] == 412850.0
    # Un administrateur n'a ni titre ni exercice dans cette table.
    assert "title" not in rows[0]
    assert "salary" not in rows[0]
    assert empty == 0


# ---------------------------------------------------------------------------
# Résolutions de vote
# ---------------------------------------------------------------------------


def test_proposals_count_recommendations_per_row_not_globally():
    rows, with_reco = governance.build_proposals(AAPL_PROPOSALS)
    assert len(rows) == 5
    assert with_reco == 1
    assert rows[0]["board_recommendation"] is None
    assert rows[3]["board_recommendation"] == "AGAINST"


def test_proposals_all_recommended():
    rows, with_reco = governance.build_proposals(JPM_PROPOSALS)
    assert with_reco == len(rows) == 2


def test_proposal_number_is_always_a_string():
    """Les proxies numérotent aussi en « 1A » : un type instable casse le tri."""
    rows, _ = governance.build_proposals(
        [proposal(1, "A", "director_election", "FOR"),
         proposal("4b", "B", "company_proposal", None)]
    )
    assert rows[0]["number"] == "1"
    assert rows[1]["number"] == "4b"


def test_proposals_empty_is_empty_list():
    assert governance.build_proposals(None) == ([], 0)


# ---------------------------------------------------------------------------
# Sélection du proxy dans `submissions`
# ---------------------------------------------------------------------------


def test_select_proxy_takes_the_most_recent_def14a():
    selection = governance.select_proxy(submissions_with_proxy())
    assert selection["accession_number"] == "0001308179-26-000008"
    assert selection["filed_date"] == "2026-01-08"
    assert selection["cik"] == 320193
    assert selection["form"] == "DEF 14A"


def test_select_proxy_ignores_defa14a_supplements():
    """`DEFA14A` sont des compléments : les parser rendrait un objet vide."""
    assert governance.select_proxy(submissions_jpm_out_of_window()) is None


def test_select_proxy_returns_none_when_no_proxy_at_all():
    assert governance.select_proxy(submissions_xom()) is None


def test_select_proxy_survives_a_malformed_index():
    assert governance.select_proxy(None) is None
    assert governance.select_proxy({}) is None
    assert governance.select_proxy({"filings": {"recent": {"form": ["DEF 14A"]}}}) is None


def _marked_index(*rows: tuple[str, str, str, int]) -> dict[str, Any]:
    """Index réduit : (forme, date, accession, `isInlineXBRL`), du plus récent au plus ancien."""
    forms, dates, accessions, marks = (list(column) for column in zip(*rows))
    return {"cik": 67347, "name": "MODINE MANUFACTURING CO", "filings": {"recent": {
        "form": forms, "filingDate": dates, "accessionNumber": accessions, "isInlineXBRL": marks}}}


def test_select_proxy_skips_a_special_meeting_for_the_annual_circular():
    """D203-18, MOD : la convocation du 13/10 cachait la circulaire annuelle du 10/07."""
    selection = governance.select_proxy(_marked_index(
        ("DEFA14A", "2026-12-09", "0001104659-26-135808", 0),
        ("DEF 14A", "2026-10-13", "0001104659-26-115309", 0),
        ("DEF 14A", "2026-07-10", "0001104659-26-082630", 1),
        ("DEF 14A", "2025-07-09", "0001104659-25-066000", 1)))
    assert selection["accession_number"] == "0001104659-26-082630"
    assert selection["filed_date"] == "2026-07-10"
    # La circulaire écartée n'est pas cachée : elle est nommée.
    assert selection["later_filing"] == {
        "form": "DEF 14A",
        "filed_date": "2026-10-13",
        "accession_number": "0001104659-26-115309",
        "edgar_url": governance.edgar_index_url(67347, "0001104659-26-115309"),
    }


def test_select_proxy_reads_a_marked_revision_over_a_bare_notice():
    """D203-18, LKFN : un avis en DEF 14A, la vraie circulaire le même jour en DEFR14A."""
    selection = governance.select_proxy(_marked_index(
        ("DEFR14A", "2026-03-05", "0000721994-26-000036", 1),
        ("DEF 14A", "2026-03-05", "0000721994-26-000022", 0),
        ("DEF 14A", "2025-02-27", "0000721994-25-000096", 1)))
    assert selection["accession_number"] == "0000721994-26-000036"
    assert selection["form"] == "DEFR14A"
    assert selection["later_filing"] is None


def test_select_proxy_never_goes_back_to_last_years_circular():
    """D203-18, FLNT : l'annuelle 2026 n'est pas balisée, celle de 2025 a 377 jours."""
    selection = governance.select_proxy(_marked_index(
        ("DEF 14A", "2026-05-07", "0001437749-26-015328", 0),
        ("DEF 14A", "2025-04-25", "0001437749-25-013159", 1)))
    assert selection["accession_number"] == "0001437749-26-015328"
    assert selection["later_filing"] is None


def test_select_proxy_stays_on_the_latest_once_another_year_is_closed():
    """D203-18, ELAB : 200 jours entre deux annuelles, la nouvelle sans balise ; un 10-K les sépare."""
    rows = (("DEF 14A", "2026-05-15", "B", 0), ("10-K", "2026-03-27", "K", 1),
            ("DEF 14A", "2025-10-27", "A", 1))
    assert governance.select_proxy(_marked_index(*rows))["accession_number"] == "B"
    # Le 10-K du même jour que l'annuelle est celui qu'elle couvre.
    same_day = (rows[0], ("10-K", "2026-04-01", "K", 1), ("DEF 14A", "2026-04-01", "A", 1))
    assert governance.select_proxy(_marked_index(*same_day))["accession_number"] == "A"


def test_select_proxy_leaves_funds_alone():
    """D203-18, OCSL : un fonds balise sa convocation extraordinaire, pas son annuelle."""
    index = _marked_index(("DEF 14A", "2026-01-16", "B", 0), ("DEF 14A", "2026-01-08", "A", 1))
    index["filings"]["recent"]["fileNumber"] = ["814-00755", "814-00755"]
    assert governance.select_proxy(index)["accession_number"] == "B"


def test_select_proxy_keeps_the_latest_when_it_is_marked_or_nothing_is():
    marked = governance.select_proxy(_marked_index(
        ("DEF 14A", "2026-10-13", "B", 1), ("DEF 14A", "2026-07-10", "A", 1)))
    unmarked = governance.select_proxy(_marked_index(
        ("DEF 14A", "2026-10-13", "B", 0), ("DEF 14A", "2026-07-10", "A", 0)))
    assert marked["accession_number"] == unmarked["accession_number"] == "B"
    assert marked["later_filing"] is unmarked["later_filing"] is None


_PAY = " Summary Compensation Table "


def test_circular_kind_reads_the_meeting_and_the_pay_table():
    assert governance.circular_kind("Notice of Annual Meeting of Stockholders" + _PAY) == "annual"
    assert governance.circular_kind("Notice of Special Meeting of Stockholders") == "special"
    # LEXX : l'assemblée annuelle est aussi extraordinaire.
    assert governance.circular_kind("2025 ANNUAL & SPECIAL MEETING" + _PAY) == "annual"
    # D203-27 : une convocation qui cite la paie (ATYR), une lettre (FLNT).
    assert governance.circular_kind("Special Meeting" + _PAY) == "special"
    assert governance.circular_kind("Notice of Annual Meeting") == "partial"
    # Un long avis sans paie, un texte vide : rien n'est tranché.
    assert governance.circular_kind("Notice of Annual Meeting" + " vote" * 5_000) is None
    assert governance.circular_kind("") is None
    assert governance.document_text("<p>Special&nbsp;<b>Meeting</b></p>") == "Special Meeting"
    hidden = "<ix:header><ix:hidden>ecd:PeoMember</ix:hidden></ix:header><p>Meeting</p>"
    assert governance.document_text(hidden) == "Meeting"


# BENF : un rapport annuel sépare l'annuelle de la convocation, l'index garde la convocation.
_BENF = (("DEF 14A", "2026-10-19", "C", 0), ("10-K", "2026-06-30", "K", 1),
         ("DEF 14A", "2026-03-13", "A", 1))


def _readable(*rows: tuple[str, str, str, int]) -> dict[str, Any]:
    index = _marked_index(*rows)
    index["filings"]["recent"]["primaryDocument"] = [f"{row[2]}.htm" for row in rows]
    return index


def test_select_proxy_follows_the_documents_when_the_index_is_not_enough():
    """D203-26, BENF."""
    index = _readable(*_BENF)
    assert governance.select_proxy(index)["accession_number"] == "C"
    assert [r["accession_number"] for r in governance.circulars_to_read(index)] == ["C", "A"]
    assert governance.circulars_to_read(index)[1]["document_url"].endswith("/data/67347/A/A.htm")
    found = governance.select_proxy(index, {"C": "special", "A": "annual"})
    assert found["accession_number"] == "A"
    assert found["later_filing"]["accession_number"] == "C"
    # La dernière est la nouvelle annuelle, ou son texte ne tranche pas : rien ne change.
    for kind in ("annual", None):
        assert governance.select_proxy(index, {"C": kind, "A": "annual"})["accession_number"] == "C"
    assert governance.select_proxy(index, {"C": "special", "A": None})["accession_number"] == "C"


def test_select_proxy_passes_over_a_letter_or_a_marked_notice():
    """D203-27 : FLNT, une lettre le lendemain de l'annuelle ; YEXT, une convocation balisée."""
    letter = _readable(("DEF 14A", "2026-05-07", "L", 0), ("DEF 14A", "2026-05-06", "A", 0))
    notice = _readable(("DEF 14A", "2026-11-13", "L", 1), ("DEF 14A", "2026-04-27", "A", 1))
    for index, kind in ((letter, "partial"), (notice, "special")):
        assert [r["accession_number"] for r in governance.circulars_to_read(index)] == ["L", "A"]
        assert governance.select_proxy(index)["accession_number"] == "L"
        found = governance.select_proxy(index, {"L": kind, "A": "annual"})
        assert found["accession_number"] == "A"
        assert found["later_filing"]["accession_number"] == "L"
        # Aucune annuelle trouvée : la dernière reste.
        assert governance.select_proxy(index, {"L": kind, "A": None})["accession_number"] == "L"


def test_select_proxy_keeps_the_marked_revision_of_the_same_annual():
    """D203-26, INTC : l'annuelle, puis le lendemain sa révision balisée."""
    index = _readable(("DEFR14A", "2026-03-24", "R", 1), ("DEF 14A", "2026-03-23", "D", 0))
    assert governance.select_proxy(index, {"D": "annual", "R": "annual"})["accession_number"] == "R"
    # OPK en 2024 : ce qui suit l'annuelle n'est qu'un complément balisé.
    assert governance.select_proxy(index, {"D": "annual", "R": None})["accession_number"] == "D"


def test_circulars_to_read_is_empty_when_the_index_is_enough():
    # Balisée, elle n'est relue que si une autre la précède : ici, sa seule révision la suit.
    marked = _readable(("DEFR14A", "2026-03-20", "R", 1), ("DEF 14A", "2026-03-13", "A", 1))
    alone = _readable(("DEF 14A", "2026-05-07", "C", 0), ("DEF 14A", "2025-04-25", "A", 1))
    fund = _readable(*_BENF)
    fund["filings"]["recent"]["fileNumber"] = ["814-00755"] * 3
    for index in (marked, alone, fund, _marked_index(*_BENF), submissions_xom(), None):
        assert governance.circulars_to_read(index) == []


def test_has_extra_pages_separates_the_two_causes_of_an_empty_selection():
    """Sans ce discriminant, on paierait le repli coûteux pour rien sur XOM."""
    assert governance.has_extra_pages(submissions_jpm_out_of_window()) is True
    assert governance.has_extra_pages(submissions_xom()) is False


def test_edgar_index_url_always_resolves():
    url = governance.edgar_index_url(320193, "0001308179-26-000008")
    assert url == (
        "https://www.sec.gov/Archives/edgar/data/320193/"
        "0001308179-26-000008-index.html"
    )
    assert governance.edgar_index_url(None, "x") is None
    assert governance.edgar_index_url(1, "") is None


# ---------------------------------------------------------------------------
# Payload
# ---------------------------------------------------------------------------


def test_payload_blocks_carry_independent_depths():
    payload = governance.build_payload(
        "aapl",
        proxy={"form": "DEF 14A", "filed_date": "2026-01-08",
               "accession_number": "x", "entity_name": "Apple Inc.",
               "edgar_url": "https://example.invalid"},
        pay_ratio=governance.build_pay_ratio(**AAPL_PAY_RATIO),
        pay_vs_performance={"peo_name": "Mr. Cook", "company_selected_measure": "Net Sales",
                            "performance_measures": [],
                            "years": governance.build_pvp_years(AAPL_PVP_ROWS, AAPL_EXEC_COMP_ROWS)},
        compensation_rows=governance.build_compensation_rows(AAPL_SCT_ROWS)[0],
        director_rows=governance.build_director_rows(AAPL_DIRECTOR_ROWS)[0],
        proposals=governance.build_proposals(AAPL_PROPOSALS)[0],
        proposals_with_recommendation=1,
    )
    assert payload["symbol"] == "AAPL"
    assert payload["source"] == "sec_edgar_def14a"
    coverage = payload["coverage"]
    assert coverage["pay_ratio"] is True
    assert coverage["pay_vs_performance_years"] == 2
    assert coverage["executive_compensation_rows"] == 2
    assert coverage["director_compensation_rows"] == 1
    assert coverage["voting_proposals"] == 5
    assert coverage["proposals_with_recommendation"] == 1
    assert payload["executive_compensation"]["years"] == [2025]
    assert payload["unavailable_reason"] is None
    assert payload["disclaimer"]


def test_payload_without_proxy_is_empty_but_honest():
    """Une holding sans proxy est un fait, pas une erreur."""
    payload = governance.build_payload(
        "XOM", proxy=None, unavailable_reason="no_proxy_filed"
    )
    assert payload["proxy"] is None
    assert payload["pay_ratio"] is None
    assert payload["voting_proposals"] == []
    assert payload["coverage"]["pay_vs_performance_years"] == 0
    assert payload["coverage"]["pay_ratio"] is False
    assert payload["unavailable_reason"] == "no_proxy_filed"


def _director(name: str, fees: float | None, stock: float | None, total: float | None,
              equity: float | None = None) -> dict[str, Any]:
    return {"name": name, "fees_earned": fees, "stock_awards": stock, "option_awards": None,
            "non_equity_incentive": None, "pension_change": None, "other_compensation": None,
            "total": total, "equity_awards": equity}


def test_the_payload_counts_the_rows_whose_cells_miss_the_published_total():
    """D210-7 : PODD publie 14 443 + 149 306 pour un total de 149 306 (Huffines), servi tel quel.

    Le compte dit que la somme ne tombe pas, sans dire qui se trompe. Mesures :
    `docs/phase0/lignes-hors-total.md`.
    """
    directors = [
        _director("Robert L. Huffines", 14443, 149306, 149306),
        _director("Luciana Borio", 92500, 249738, 342238),
        _director("Above", 100, 100, 150),  # au-dessus du total : compté aussi
        _director("No total", 100, None, None),  # sans total publié : rien à comparer
        _director("Equity", 100, None, 400, equity=300),  # `equity_awards` est une case servie
        _director("Rounded", 100, 101, 203),  # 2 $ d'écart : dans la tolérance
    ]
    executives = [{"name": "Ana Chadwick", "title": None, "year": 2024, "salary": 411923,
                   "bonus": 125000, "stock_awards": 3499900, "option_awards": None,
                   "non_equity_incentive": 544155, "pension_change": None,
                   "other_compensation": None, "total": 4580979, "equity_awards": None}]
    payload = governance.build_payload(
        "PODD", proxy=None, compensation_rows=executives, director_rows=directors)
    assert payload["director_compensation"]["rows_off_total"] == 2
    assert payload["executive_compensation"]["rows_off_total"] == 0  # 1 $ d'écart
    assert payload["director_compensation"]["rows"] == directors  # aucun montant récrit


def test_rows_off_total_reads_the_tolerance_in_the_published_unit():
    """Publié en milliers et servi en dollars : 2 000 $ d'écart sont un arrondi de 2 unités."""
    rows = [_director("Rounded", 100_000, 201_000, 303_000),
            _director("Off", 100_000, 200_000, 303_000)]
    in_dollars = governance.build_payload("ENTX", proxy=None, director_rows=rows)
    in_thousands = governance.build_payload(
        "ENTX", proxy=None, director_rows=rows, directors_in_thousands=True)
    assert in_dollars["director_compensation"]["rows_off_total"] == 2
    assert in_thousands["director_compensation"]["rows_off_total"] == 1


def test_no_served_row_is_zero_rows_off_total():
    payload = governance.build_payload("XOM", proxy=None, unavailable_reason="no_proxy_filed")
    assert payload["executive_compensation"]["rows_off_total"] == 0
    assert payload["director_compensation"]["rows_off_total"] == 0


def test_payload_never_exposes_the_three_excluded_fields():
    """Garde-fou contre une réintroduction : mesures dans le docstring du module."""
    payload = governance.build_payload("AAPL", proxy=None)
    for banned in ("beneficial_ownership", "audit_fees", "named_executives"):
        assert banned not in payload


# ---------------------------------------------------------------------------
# Robustesse du bloc synchrone : un champ illisible ne tue pas la réponse
# ---------------------------------------------------------------------------


class _Frame:
    """Substitut minimal de DataFrame, pour `_records` sans pandas."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self.shape = (len(rows), 0)

    def to_dict(self, orient: str) -> list[dict[str, Any]]:
        assert orient == "records"
        return list(self._rows)


class _Statement:
    """ProxyStatement factice. `exploding` liste les champs qui lèvent."""

    def __init__(self, exploding: set[str] | None = None) -> None:
        self._exploding = exploding or set()

    def __getattr__(self, name: str) -> Any:
        if name in self._exploding:
            # C'est la forme réelle : une pièce XBRL en 503 remonte en
            # HTTPStatusError nue depuis `.obj()`.
            import httpx

            raise httpx.HTTPStatusError(
                "Server error '503 Service Unavailable'",
                request=httpx.Request("GET", "https://www.sec.gov/x_def.xml"),
                response=httpx.Response(503),
            )
        return {
            "peo_total_comp": 74294811.0,
            "ceo_pay_ratio": SimpleNamespace(
                ratio=533, ceo_compensation=74294811,
                median_employee_compensation=139483,
            ),
            "pay_vs_performance": _Frame(AAPL_PVP_ROWS),
            "executive_compensation": _Frame(AAPL_EXEC_COMP_ROWS),
            "peo_name": "Mr.\xa0Cook",
            "company_selected_measure": "Net Sales",
            "performance_measures": ["Net\xa0Sales", "Relative TSR"],
            "summary_compensation_table": _Frame(AAPL_SCT_ROWS),
            "director_compensation_table": _Frame(AAPL_DIRECTOR_ROWS),
            "voting_proposals": AAPL_PROPOSALS,
        }.get(name)


class _Filing:
    def __init__(self, statement: _Statement) -> None:
        self._statement = statement

    def obj(self) -> _Statement:
        return self._statement


class _Limiter:
    def __init__(self) -> None:
        self.calls = 0

    def acquire_sync(self) -> None:
        self.calls += 1

    async def acquire(self) -> None:
        self.calls += 1


SELECTION = {
    "form": "DEF 14A",
    "filed_date": "2026-01-08",
    "accession_number": "0001308179-26-000008",
    "cik": 320193,
    "entity_name": "Apple Inc.",
}


def _patch_edgar(monkeypatch: pytest.MonkeyPatch, statement: _Statement) -> None:
    """Substitue le module `edgar` importé localement dans le bloc sync."""
    import sys

    module = SimpleNamespace(
        Company=lambda symbol: (_ for _ in ()).throw(AssertionError("listing inattendu")),
        Filing=lambda **kwargs: _Filing(statement),
    )
    monkeypatch.setitem(sys.modules, "edgar", module)
    # D172 : le bloc sync importe aussi le lecteur de tableaux ; des listes vides
    # suffisent, la règle elle-même est jugée sur le vrai module plus haut.
    extractor = SimpleNamespace(
        _SCT_COLUMN_PATTERNS=[], _DIR_COMP_COLUMN_PATTERNS=[],
        _split_name_title=None, extract_summary_compensation=None,  # D174
        _get_dollar_from_row=None,  # D175
        _split_header_data=None,  # D177
        _find_section_table=None,  # D188
        _extract_table_grid=None, extract_director_compensation=None,  # D191
        _classify_sct_column=None,  # D192
        _parse_comp_dollar=None,  # D196
        _classify_dir_comp_column=None,  # D195-1
        _build_column_map=None,  # D198
        extract_voting_proposals=None,  # D212-2
    )
    monkeypatch.setitem(sys.modules, "edgar.proxy", SimpleNamespace(html_extractor=extractor))
    monkeypatch.setitem(sys.modules, "edgar.proxy.html_extractor", extractor)


def test_fetch_governance_sync_builds_a_full_payload(monkeypatch):
    _patch_edgar(monkeypatch, _Statement())
    limiter = _Limiter()
    payload = _fetch_governance_sync("AAPL", dict(SELECTION), limiter)

    assert payload["proxy"]["accession_number"] == "0001308179-26-000008"
    assert payload["proxy"]["edgar_url"].endswith("-index.html")
    assert payload["pay_ratio"]["ratio"] == 533
    assert payload["pay_ratio"]["consistent"] is True
    # Normalisation appliquée jusqu'au bout de la chaîne.
    assert payload["pay_vs_performance"]["peo_name"] == "Mr. Cook"
    assert payload["pay_vs_performance"]["performance_measures"][0] == "Net Sales"
    assert payload["pay_vs_performance"]["years"][-1]["peo_total_comp"] == 74294811.0
    assert payload["counters"]["parse_failed"] == 0
    assert payload["counters"]["degraded_fields"] == []
    # Le limiteur est sollicité : construction du Filing, puis .obj().
    assert limiter.calls >= 2


def test_fetch_governance_sync_names_the_circular_it_passed_over(monkeypatch):
    """D203-18 : sans ce champ, une assemblée extraordinaire à venir disparaîtrait sans un mot."""
    _patch_edgar(monkeypatch, _Statement())
    later = {"form": "DEF 14A", "filed_date": "2026-10-13"}
    payload = _fetch_governance_sync("MOD", {**SELECTION, "later_filing": later}, _Limiter())
    assert payload["proxy"]["later_filing"] == later
    assert _fetch_governance_sync("MOD", dict(SELECTION), _Limiter())["proxy"]["later_filing"] is None


def test_fetch_governance_sync_survives_a_503_on_one_field(monkeypatch):
    """Une pièce XBRL en 503 dégrade UN champ, jamais la réponse entière."""
    _patch_edgar(monkeypatch, _Statement(exploding={"voting_proposals"}))
    payload = _fetch_governance_sync("AAPL", dict(SELECTION), _Limiter())

    assert payload["voting_proposals"] == []
    assert payload["counters"]["parse_failed"] == 1
    assert "voting_proposals" in payload["counters"]["degraded_fields"]
    # Le reste est intact.
    assert payload["pay_ratio"]["ratio"] == 533
    assert payload["coverage"]["pay_vs_performance_years"] == 2


def test_fetch_governance_sync_degraded_field_is_named_for_ceo_mismatch(monkeypatch):
    statement = _Statement()
    monkeypatch.setattr(
        statement, "_exploding", set(), raising=False
    )
    import sys

    module = SimpleNamespace(
        Company=lambda symbol: None,
        Filing=lambda **kwargs: _Filing(
            SimpleNamespace(
                peo_total_comp=36343830.0,
                ceo_pay_ratio=SimpleNamespace(
                    ratio=129, ceo_compensation=282050,
                    median_employee_compensation=None,
                ),
                pay_vs_performance=None,
                executive_compensation=None,
                peo_name="Jen-Hsun Huang",
                company_selected_measure="Non-GAAP Operating Income",
                performance_measures=[],
                summary_compensation_table=None,
                director_compensation_table=None,
                voting_proposals=[],
            )
        ),
    )
    # D305 : le faux `edgar` n'est pas un paquet ; sans le vrai `edgar.proxy` en cache,
    # ce test seul dans son processus sortait « 'edgar' is not a package ».
    from edgar.proxy import html_extractor  # noqa: F401

    monkeypatch.setitem(sys.modules, "edgar", module)

    payload = _fetch_governance_sync("NVDA", dict(SELECTION), _Limiter())
    assert payload["pay_ratio"]["ceo_compensation"] is None
    assert payload["pay_ratio"]["degraded_reason"] == "ceo_comp_mismatch"
    assert "ceo_compensation" in payload["counters"]["degraded_fields"]


def test_records_returns_none_on_empty_or_broken_frames():
    assert _records(None) is None
    assert _records(_Frame([])) is None
    assert _records(_Frame(AAPL_SCT_ROWS)) == AAPL_SCT_ROWS


# ---------------------------------------------------------------------------
# Service : cache versionné, court-circuit sans proxy, mapping d'erreurs
# ---------------------------------------------------------------------------


def _sec_muette(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("test hors reseau", request=request)


def _sec_qui_repond(request: httpx.Request) -> httpx.Response:
    """La table des tickers servie : le cas ou la SEC accepte le client (D238)."""
    if request.url.path == "/files/company_tickers.json":
        return httpx.Response(
            200, json={"0": {"cik_str": 34088, "ticker": "XOM", "title": "EXXON"}}
        )
    return _sec_muette(request)


def _service(monkeypatch, sec=_sec_muette) -> EDGARService:
    """Aucun appel ne sort : D238, six tests appelaient `www.sec.gov`, et leur
    resultat dependait de ce que la SEC repondait ce jour-la."""
    monkeypatch.setenv("EDGAR_IDENTITY", "test test@example.invalid")
    service = EDGARService("test-agent", FakeCache(), limiter=_Limiter())
    service.client = httpx.AsyncClient(transport=httpx.MockTransport(sec))
    return service


def test_governance_cache_key_carries_a_shape_version(monkeypatch):
    """Même invariant que holders / smart_money / ownership."""
    assert EDGARService._GOVERNANCE_CACHE_VERSION.startswith("v")

    service = _service(monkeypatch, sec=_sec_qui_repond)
    seen: list[str] = []

    async def fake_set(key: str, value: Any, ttl: int) -> None:
        seen.append(key)

    async def fake_get(key: str) -> Any:
        return None

    monkeypatch.setattr(service.cache, "get", fake_get)
    monkeypatch.setattr(service.cache, "set", fake_set)
    monkeypatch.setattr(
        service, "get_submissions", lambda s: _async(submissions_xom())
    )

    run(service.get_governance("XOM"))
    # `Cache.build_key` majuscule les parts string. La cle de gouvernance ou
    # qu'elle soit : la table des tickers s'ecrit avant elle (D238).
    cles = [k for k in seen if k.startswith("edgar:GOVERNANCE:")]
    assert len(cles) == 1, seen
    assert cles[0].endswith(EDGARService._GOVERNANCE_CACHE_VERSION.upper())


def _async(value: Any) -> Any:
    async def _inner() -> Any:
        return value

    return _inner()


def test_governance_without_proxy_short_circuits_before_any_parse(monkeypatch):
    """XOM : 200 vide et honnête, sans jamais lancer de thread edgartools."""
    service = _service(monkeypatch)
    monkeypatch.setattr(
        service, "get_submissions", lambda s: _async(submissions_xom())
    )

    def explode(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("aucun parse ne doit être lancé")

    monkeypatch.setattr(service, "_run_metered", explode)

    payload = run(service.get_governance("XOM"))
    assert payload["proxy"] is None
    assert payload["unavailable_reason"] == "no_proxy_filed"
    assert payload["coverage"]["pay_ratio"] is False


def test_governance_falls_back_to_listing_only_for_large_filers(monkeypatch):
    """Le repli coûteux ne se déclenche que si `recent` a débordé."""
    service = _service(monkeypatch)
    monkeypatch.setattr(
        service, "get_submissions", lambda s: _async(submissions_jpm_out_of_window())
    )
    captured: list[Any] = []

    async def fake_metered(fn: Any, *args: Any) -> Any:
        captured.append(args)
        return governance.build_payload("JPM", proxy=None)

    monkeypatch.setattr(service, "_run_metered", fake_metered)

    run(service.get_governance("JPM"))
    # `selection` à None = « débrouille-toi, liste-les ».
    assert captured and captured[0][1] is None


@pytest.mark.parametrize(("status", "chosen", "cached"), [(200, "A", 1), (503, "C", 0)])
def test_governance_reads_the_circulars_the_index_cannot_tell_apart(
    monkeypatch, status, chosen, cached
):
    """D203-26, BENF. SEC muette : le choix de l'index, et rien n'est gardé sept jours."""
    import httpx

    service = _service(monkeypatch)
    monkeypatch.setattr(service, "get_submissions", lambda s: _async(_readable(*_BENF)))
    texts = {"C.htm": "<p>Special Meeting</p>", "A.htm": "<p>Annual Meeting</p>" + _PAY}

    class _Client:
        async def get(self, url: str) -> httpx.Response:
            return httpx.Response(status, text=texts[url.rsplit("/", 1)[1]])

    seen: list[Any] = []

    async def fake_metered(fn: Any, symbol: str, selection: Any) -> Any:
        seen.append(selection)
        return governance.build_payload(symbol, proxy=None)

    async def fake_set(key: str, value: Any, ttl: int) -> None:
        if ":GOVERNANCE:" in key.upper():
            stored.append(key)

    stored: list[str] = []
    service.client = _Client()
    monkeypatch.setattr(service, "_run_metered", fake_metered)
    monkeypatch.setattr(service.cache, "set", fake_set)
    run(service.get_governance("BENF"))
    assert seen[0]["accession_number"] == chosen
    assert len(stored) == cached


def test_governance_timeout_becomes_a_clean_503(monkeypatch):
    """Le plafond mural rend un 503 propre, jamais un TimeoutError nu."""
    service = _service(monkeypatch)
    monkeypatch.setattr(
        service, "get_submissions", lambda s: _async(submissions_with_proxy())
    )

    async def never(fn: Any, *args: Any) -> Any:
        await asyncio.sleep(3600)

    monkeypatch.setattr(service, "_run_metered", never)
    monkeypatch.setattr("app.services.edgar.GOVERNANCE_HARD_TIMEOUT_SECONDS", 0.01)

    with pytest.raises(SourceUnavailableError):
        run(service.get_governance("AAPL"))


def test_governance_maps_a_bare_http_error_to_source_unavailable(monkeypatch):
    """Le 503 SEC ne doit jamais remonter en exception nue jusqu'à la route."""
    import httpx

    service = _service(monkeypatch)
    monkeypatch.setattr(
        service, "get_submissions", lambda s: _async(submissions_with_proxy())
    )

    async def boom(fn: Any, *args: Any) -> Any:
        raise httpx.HTTPStatusError(
            "Server error '503 Service Unavailable'",
            request=httpx.Request("GET", "https://www.sec.gov/x_def.xml"),
            response=httpx.Response(503),
        )

    monkeypatch.setattr(service, "_run_metered", boom)

    with pytest.raises(SourceUnavailableError):
        run(service.get_governance("AAPL"))


def test_governance_propagates_ticker_not_found(monkeypatch):
    service = _service(monkeypatch)
    monkeypatch.setattr(
        service, "get_submissions", lambda s: _async(submissions_with_proxy())
    )

    async def boom(fn: Any, *args: Any) -> Any:
        raise TickerNotFoundError()

    monkeypatch.setattr(service, "_run_metered", boom)

    with pytest.raises(TickerNotFoundError):
        run(service.get_governance("NOPE"))


def test_governance_requires_edgar_identity(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    service = EDGARService("test-agent", FakeCache(), limiter=_Limiter())
    with pytest.raises(SourceUnavailableError):
        run(service.get_governance("AAPL"))


def test_governance_ttl_is_seven_days_not_ninety():
    """Le TTL se cale sur la fréquence de CHANGEMENT, pas de publication."""
    from app.config import CACHE_TTL

    assert CACHE_TTL["governance"] == 7 * 86400


def test_governance_family_is_registered_in_both_routing_plans():
    from app.routing import get_data_sources

    assert get_data_sources("AAPL")["governance"] == ["edgar"]
    assert get_data_sources("AIXA.DE")["governance"] == []


def test_an_empty_cell_does_not_copy_the_next_column(monkeypatch):
    """D182 : chez KR les colonnes se touchent, et la prime vide de 2025 reprenait
    les actions, la retraite vide les autres avantages."""
    from edgar.proxy import html_extractor

    for name in ("_get_dollar_from_row", "_reads_own_cells", "_reads_offset_amounts"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    frozen = json.loads(
        Path("docs/phase0/annee-decalee-brut.json").read_text(encoding="utf-8")
    )
    grid = frozen["symbols"]["KR"]["grids"]["executives"]
    governance.relax_proxy_headers(html_extractor)
    governance.read_own_cells(html_extractor)
    governance.read_own_cells(html_extractor)  # rejouer ne change rien
    governance.read_offset_amounts(html_extractor)
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    rows = html_extractor.extract_summary_compensation(True)
    row = next(r for r in rows if r.total == 6035094)
    assert (row.bonus, row.pension_change) == (None, None)
    assert (row.stock_awards, row.other_compensation) == (3399986, 173269)
    # Une prime réellement publiée reste servie.
    assert next(r for r in rows if r.total == 10353230).bonus == 850000


def test_fetch_governance_sync_reads_own_cells(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_own_cells", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def test_a_shifted_second_header_line_is_put_back(monkeypatch):
    """D186 : BRK-B servait en prime les 100 000 $ de salaire, sans total."""
    from edgar.proxy import html_extractor

    for name in ("_get_dollar_from_row", "_split_header_data", "_SCT_COLUMN_PATTERNS",
                 "_DIR_COMP_COLUMN_PATTERNS", "_reads_own_cells", "_reads_offset_amounts",
                 "_reads_rowspan_headers"):
        value = getattr(html_extractor, name, False)
        monkeypatch.setattr(html_extractor, name,
                            list(value) if isinstance(value, list) else value, raising=False)
    frozen = json.loads(
        Path("docs/phase0/actions-administrateurs-brut.json").read_text(encoding="utf-8")
    )
    grid = frozen["symbols"]["BRK-B"]["grids"]["executives"]
    governance.relax_proxy_headers(html_extractor)
    governance.read_own_cells(html_extractor)
    governance.read_offset_amounts(html_extractor)
    governance.read_rowspan_headers(html_extractor)
    governance.read_rowspan_headers(html_extractor)  # rejouer ne change rien
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    rows = html_extractor.extract_summary_compensation(True)
    abel = next(r for r in rows if r.total == 22017500)
    assert (abel.salary, abel.bonus, abel.other_compensation) == (22000000, None, 17500)
    assert all(r.salary and r.total for r in rows)


def test_a_glued_total_header_gives_back_the_directors_table(monkeypatch):
    """D186 : « TotalCompensation » collé, CRWD ne servait aucun administrateur."""
    from edgar.proxy import html_extractor

    for name in ("_split_header_data", "_SCT_COLUMN_PATTERNS",
                 "_DIR_COMP_COLUMN_PATTERNS", "_reads_rowspan_headers"):
        value = getattr(html_extractor, name, False)
        monkeypatch.setattr(html_extractor, name,
                            list(value) if isinstance(value, list) else value, raising=False)
    frozen = json.loads(
        Path("docs/phase0/actions-administrateurs-brut.json").read_text(encoding="utf-8")
    )
    grid = frozen["symbols"]["CRWD"]["grids"]["directors"]
    governance.relax_proxy_headers(html_extractor)
    governance.read_rowspan_headers(html_extractor)
    monkeypatch.setattr(html_extractor, "_find_section_table", lambda *a, **k: True)
    monkeypatch.setattr(html_extractor, "_extract_table_grid", lambda _table: grid)
    rows = html_extractor.extract_director_compensation(True)
    assert len(rows) == 8
    for row in rows:
        parts = sum(getattr(row, c) or 0 for c in governance._DIRECTOR_COLUMNS[:-1])
        assert abs(parts - row.total) <= 2


def test_a_header_that_does_not_tie_is_left_alone():
    """D186 : sans total qui tombe juste, rien n'est déplacé."""
    headers = ["Name", "", "Year", "", "Annual Compensation", "", "Total"]
    second = ["", "Salary", "", "Bonus", "", "", ""]
    placed = governance._realigned_headers(
        headers, second,
        lambda c: {"Name": "name", "Year": "year", "Salary": "salary",
                   "Bonus": "bonus", "Total": "total"}.get(c))
    assert placed is None  # « Bonus » tomberait sur « Total »


def test_fetch_governance_sync_reads_rowspan_headers(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_rowspan_headers", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def test_an_empty_salary_does_not_read_the_year(monkeypatch):
    """D182 : BRK-B servait `salary: 2025`, l'année lue dans la colonne voisine."""
    from edgar.proxy import html_extractor

    for name in ("_get_dollar_from_row", "_reads_own_cells"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    governance.read_own_cells(html_extractor)
    col_map = {"name": 0, "salary": 1, "year": 2, "bonus": 6}
    row = ["Ann", "", "2025", "", "", "$", "100,000"]
    assert html_extractor._get_dollar_from_row(row, col_map, "salary") is None


def _proxy_with_a_far_table(total: str = "1,000,100"):
    """La forme d'UTHR : une phrase cite le tableau bien avant son titre."""
    import lxml.html

    filler = "<table><tr><td>a</td></tr><tr><td>b</td></tr><tr><td>c</td></tr></table>" * 12
    row = ("<tr><td>Ann Smith</td><td>2025</td><td>1,000,000</td><td>100</td>"
           f"<td>{total}</td></tr>")
    return lxml.html.fromstring(
        "<html><body><div>See the Summary Compensation Table below.</div>"
        f"{filler}<div>Summary Compensation Table</div><table>"
        "<tr><td>Name and Principal Position</td><td>Year</td><td>Salary ($)</td>"
        "<td>Bonus ($)</td><td>Total ($)</td></tr>"
        f"{row}{row.replace('2025', '2024')}</table></body></html>")


@pytest.fixture
def far_extractor(monkeypatch):
    from edgar.proxy import html_extractor

    for name in ("_find_section_table", "extract_summary_compensation", "_reads_far_table"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    monkeypatch.setattr(html_extractor, "_reads_far_table", False)
    governance.read_far_table(html_extractor)
    return html_extractor


def test_a_table_far_from_the_first_mention_is_found_under_its_title(far_extractor):
    """D188 : UTHR servait `rows: []`, le tableau est 160 tableaux plus loin."""
    rows = far_extractor.extract_summary_compensation(_proxy_with_a_far_table())
    assert [(r.name, r.year, r.total) for r in rows] == [
        ("Ann Smith", 2025, 1000100), ("Ann Smith", 2024, 1000100)]


def test_a_far_table_that_does_not_tie_to_its_total_is_not_served(far_extractor):
    assert far_extractor.extract_summary_compensation(
        _proxy_with_a_far_table(total="2,000,000")) is None


def test_fetch_governance_sync_reads_the_far_table(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_far_table", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def _eog_page(total: str = "424,891") -> Any:
    """La forme d'EOG : six lignes d'en-tête, le sens sous la quatrième."""
    import lxml.html

    def table(*rows: list[str]) -> str:
        return "<table>" + "".join(
            "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows
        ) + "</table>"

    directors = table(
        [""] * 5, ["\u200b"] * 5, ["", "Fees", "", "", ""], ["", "Earned", "", "", ""],
        ["", "or Paid in", "Stock", "All Other", ""],
        ["", "Cash", "Awards", "Compensation", "Total"],
        ["Name", "($)(a)", "($)(b)", "($)(c)", "($)"],
        ["Janet F. Clark(d)", "115,000", "209,891", "100,000", total],
        ["Charles R. Crisp", "105,000", "209,891", "103,160", "418,051"])
    executives = table(
        [""] * 5, ["\u200b"] * 5, [""] * 5, ["", "", "", "Stock", ""],
        ["Name and", "Fiscal", "Salary", "Awards", "Total"],
        ["Principal Position", "Year", "($)(a)", "($)(b)", "($)"],
        ["EZRA Y. YACOB", "2025", "1,434,615", "12,729,628", "14,164,243"],
        ["Chairman of the Board and", "2024", "1,326,923", "11,439,317", "12,766,240"],
        ["Chief Executive Officer", "2023", "1,169,231", "10,496,402", "11,665,633"])
    return lxml.html.fromstring(
        f"<html><body><div>Director Compensation Table</div>{directors}"
        f"<div>Summary Compensation Table</div>{executives}</body></html>")


@pytest.fixture
def stacked_extractor(monkeypatch):
    from edgar.proxy import html_extractor

    for name, value in list(vars(html_extractor).items()):
        monkeypatch.setattr(html_extractor, name,
                            list(value) if name in governance._EXTRACTOR_PATTERNS else value)
    for name in ("_reads_people_names", "_reads_far_table", "_reads_stacked_headers"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    governance.relax_proxy_headers(html_extractor)
    governance.read_people_names(html_extractor)
    governance.read_far_table(html_extractor)
    governance.read_stacked_headers(html_extractor)
    governance.read_stacked_headers(html_extractor)  # rejouer ne change rien
    return html_extractor


def test_a_header_spread_over_six_lines_no_longer_hides_the_tables(stacked_extractor):
    """D191 : EOG (détenu) ne servait ni dirigeants ni administrateurs."""
    page = _eog_page()
    directors = stacked_extractor.extract_director_compensation(page)
    assert [(d.name, d.fees_earned, d.stock_awards, d.other_compensation, d.total)
            for d in directors] == [
        ("Janet F. Clark", 115000, 209891, 100000, 424891),
        ("Charles R. Crisp", 105000, 209891, 103160, 418051)]
    executives = stacked_extractor.extract_summary_compensation(page)
    assert [(e.name, e.year, e.salary, e.stock_awards, e.total) for e in executives] == [
        ("EZRA Y. YACOB", 2025, 1434615, 12729628, 14164243),
        ("EZRA Y. YACOB", 2024, 1326923, 11439317, 12766240),
        ("EZRA Y. YACOB", 2023, 1169231, 10496402, 11665633)]


def test_a_spread_header_that_does_not_tie_is_not_served(stacked_extractor):
    assert not stacked_extractor.extract_director_compensation(_eog_page(total="999,999"))


def test_a_table_already_read_is_never_read_again(monkeypatch):
    """D191 : la seconde lecture ne joue que sur un tableau vide."""
    served = [SimpleNamespace(name="Ann Smith")]
    extractor = SimpleNamespace(
        _find_section_table=None, _extract_table_grid=None,
        extract_summary_compensation=lambda tree: served,
        extract_director_compensation=lambda tree: served)
    monkeypatch.setattr(governance, "_titled_grids",
                        lambda *a: pytest.fail("relu alors qu'il est servi"))
    governance.read_stacked_headers(extractor)
    assert extractor.extract_summary_compensation(object()) is served
    assert extractor.extract_director_compensation(object()) is served


def test_fetch_governance_sync_reads_stacked_headers(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_stacked_headers", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def test_a_year_header_glued_into_one_word_is_still_the_year():
    """D192 : TTAN (détenu) titre « FiscalYear » et ne servait aucun dirigeant."""
    from scripts import measure_annee_collee as measure

    frozen = json.loads(
        (Path(__file__).parent.parent / "docs/phase0/entete-etale-brut.json").read_text("utf-8"))
    row = frozen["symbols"]["TTAN"]
    assert measure._rows(row, False) == []
    rows = measure._rows(row, True)
    assert len(rows) == 9
    assert [(r["name"], r["year"], r["total"]) for r in rows[:2]] == [
        ("Ara Mahdessian", 2026, 1629802), ("Ara Mahdessian", 2025, 133409208)]
    assert all(measure._ties(r) for r in rows)


def test_fetch_governance_sync_reads_a_glued_year(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_glued_year", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def _read_frozen(symbol: str, gel: str, table: str = "executives"):
    from scripts import measure_cases_multiples as measure

    frozen = json.loads(
        (Path(__file__).parent.parent / "docs/phase0" / gel).read_text("utf-8"))
    return measure.read(table, frozen["symbols"][symbol]["grids"][table])


def test_exercises_stacked_in_one_cell_are_split_not_glued_into_one_amount():
    """D196 : DNOW servait un salaire de 999 173 977 952 947 100 $."""
    rows = _read_frozen("DNOW", "intitules-reste-brut.json")
    paid = [(r["year"], r["salary"], r["total"]) for r in rows
            if r["name"] == "David Cherechinsky"]
    assert paid == [(2025, 999173, 7118605), (2024, 977952, 6081037),
                    (2023, 947116, 5580418)]


@pytest.mark.parametrize("cell, amount", [
    ("$999,173$977,952 $947,116", None),
    ("3,242,6673", None),  # KNX : appel de note collé, lu 32 426 673
    ("1,199,99", None),
    ("$  141,199", 141199),
    ("(1,234)", -1234),
    ("-1,234", -1234),
    ("142,500.00", 142500),
    ("$154,658(5)", 154658),
])
def test_only_a_well_formed_amount_is_a_number(monkeypatch, cell, amount):
    from edgar.proxy import html_extractor

    for name in ("_parse_comp_dollar", "_split_header_data",
                 "extract_summary_compensation", "_reads_stacked_cells"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    governance.read_stacked_cells(html_extractor)
    assert html_extractor._parse_comp_dollar(cell) == amount


def test_stacked_exercises_keep_their_decimal_and_skip_the_years_not_applicable():
    """D205 : WU servait cinq dirigeants sans aucun montant."""
    rows = _read_frozen("WU", "intitules-reste-brut.json")
    assert len(rows) == 13
    read = {(r["name"], r["year"]): r for r in rows}
    assert [read["Devin McGranahan", y]["total"] for y in (2025, 2024, 2023)] == [
        10697.8, 13272.7, 9966.9]
    assert read["Matt Cagwin", 2023]["stock_awards"] == 1386.9  # « 1.386.9 »
    assert [y for name, y in read if name == "Benjamin Hawksworth"] == [2025]


_PAY_COLUMNS = {"name": 0, "year": 1, "salary": 2, "stock_awards": 4, "total": 6}


@pytest.mark.parametrize("salary, stock, total, expected", [
    ("N/A 450.6", "N/A 868.3", "N/A 1,318.9", ["2024"]),  # le nom suit la ligne servie
    ("529.0 N/A", "829.8 868.3", "1,358.8 868.3", ["2025", "2024"]),
    ("529.0 450.6", "829.8 868.3", "1,360.0 1,318.9", None),  # 1,2 millier d'écart
    ("529.0 450.6", "1,749.963 868.3", "2,279.0 1,318.9", None),  # SBCF
    ("N/A N/A", "N/A N/A", "N/A N/A", None),
])
def test_a_stacked_decimal_row_is_split_only_when_each_year_ties(salary, stock, total, expected):
    row = ["Ann Lee", "2025 2024", salary, "", stock, "", total]
    rows = governance._unstacked_rows(
        row, _PAY_COLUMNS, lambda c: float(c.replace(",", "")) if c[:1].isdigit() else None)
    if expected is None:
        assert rows == [row]
        return
    assert [r[1] for r in rows] == expected
    assert rows[0][0] == "Ann Lee"


def test_fetch_governance_sync_reads_stacked_cells(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_stacked_cells", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


_STACKED = [["Name and Principal Position", "Year", "Salary", "Bonus", "Total"]]


def test_a_name_alone_on_its_line_is_not_part_of_the_header():
    """D191 : RDN et CEG, le premier dirigeant est seul sur la ligne sous l'en-tête."""
    grid = [*_STACKED, ["Ann Smith", "", "", "", ""],
            ["", "2025", "1,000,000", "2,000", "1,002,000"]]
    assert governance._stacked_grid(grid, directors=False) == grid


@pytest.mark.parametrize("rows, line", [
    # Une ligne payée du tableau n'est pas servie (RDN, MCHP) : tout ou rien.
    ([("Ann Smith", 1000000, 2000, 1002000)], ["Bob Lee", "2025", "900,000", "1,000", "901,000"]),
    # Un intitulé à la place du nom (UNM).
    ([("President and Chief", 1000000, 2000, 1002000)], []),
    # Un total qui ne tombe pas.
    ([("Ann Smith", 1000000, 2000, 1500000)], []),
])
def test_a_stacked_table_is_served_whole_or_not_at_all(rows, line):
    read = [dict(zip(("name", "salary", "bonus", "total"), r)) for r in rows]
    grid = [*_STACKED, ["Ann Smith", "2025", "1,000,000", "2,000", f"{rows[0][3]:,}"], line]
    assert not governance._stacked_rows_hold(read, grid, governance._COMPENSATION_COLUMNS)
    whole = [{"name": "Ann Smith", "salary": 1000000, "bonus": 2000, "total": 1002000}]
    assert governance._stacked_rows_hold(
        whole, [*_STACKED, ["Ann Smith", "2025", "1,000,000", "2,000", "1,002,000"]],
        governance._COMPENSATION_COLUMNS)


@pytest.mark.parametrize("header, expected", [
    ("Salary1($)", "salary"),  # QMCO
    ("Bonus1($)", "bonus"),  # WFC
    ("Bonus3, 4, 5 ($)", "bonus"),  # BB
    ("SALARY1", "salary"),  # CCC
    ("Total1 ($)", "total"),
    ("Total Without Change inPensionValue(6)", None),  # CAT : servi en retraite
    ("TotalWithoutChange inPension($)", None),  # DOW
    ("Total ExcludingChange in Pension Value($)(8)", None),  # AWR
    ("Change in Pension Value", "pension_change"),
    ("Total ($)", "total"),
    ("401(k) Total", "total"),
])
def test_a_footnote_or_a_total_without_pension_does_not_move_a_column(
    monkeypatch, header, expected
):
    """D195-1 (`docs/phase0/entetes-marques.md`)."""
    from edgar.proxy import html_extractor

    for name in ("_classify_sct_column", "_classify_dir_comp_column",
                 "extract_summary_compensation", "_reads_marked_headers"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    governance.relax_proxy_headers(html_extractor)
    governance.read_marked_headers(html_extractor)
    governance.read_marked_headers(html_extractor)  # rejouer ne change rien
    assert html_extractor._classify_sct_column(header) == expected


@pytest.mark.parametrize("gel, symbol, total", [
    ("tableau-lointain-brut", "CAT", 22191496),
    ("tableau-lointain-brut", "WFC", 94522642),
])
def test_marked_headers_let_the_row_tie_to_its_total(gel, symbol, total):
    from scripts.measure_entetes_marques import read

    frozen = json.loads(Path(f"docs/phase0/{gel}.json").read_text(encoding="utf-8"))
    grid = frozen["symbols"][symbol]["grids"]["executives"]
    row = next(r for r in read("executives", grid, True) if r["total"] == total)
    parts = [row[c] or 0 for c in governance._COMPENSATION_COLUMNS if c != "total"]
    assert sum(parts) == total


@pytest.mark.parametrize("salary, existed, served", [
    (100, False, True),  # neuf et juste : servi
    (90, False, False),  # neuf et faux d'une ligne : rien (BB)
    (90, True, True),  # existait sans la règle : on le garde
])
def test_a_table_the_rule_creates_is_served_whole_or_not_at_all(salary, existed, served):
    """D195-1 : BB rendait la paie d'une personne sous le nom d'une autre."""
    row = SimpleNamespace(name="Ann Smith", salary=salary, total=100, **{
        c: None for c in governance._COMPENSATION_COLUMNS if c not in ("salary", "total")})

    def extract(tree):
        read = extractor._classify_sct_column("Salary1") == "salary"
        return [row] if read or existed else []

    extractor = SimpleNamespace(
        _classify_sct_column=lambda h: "salary" if h == "Salary" else None,
        _classify_dir_comp_column=lambda h: None,
        extract_summary_compensation=extract,
    )
    governance.read_marked_headers(extractor)
    assert extractor.extract_summary_compensation(True) == ([row] if served else [])


def test_fetch_governance_sync_reads_marked_headers(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_marked_headers", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


@pytest.mark.parametrize("symbol, printed", [
    ("KALU", "Blain A. Tiffany"),("BL", "Therese Tucker"), ("QCRH", "Larry J. Helling"),
    ("RDW", "Jonathan E. Baliff"), ("RXRX", "Najat Khan"), ("WEN", "Kirk Tanner"),
    ("ONDS", "Patrick Huston"), ("DXPE", "Kent Yee"), ("TRMK", "Thomas C. Owens"),
    ("TRMK", "Granville Tate, Jr."), ("NWN", "Megan H. Berge"), ("DNOW", "Raymond Chang"),
    ("VIR", "Jason O’Byrne, MBA"), ("TBBK", "Martin Egan"), ("CBL", "Stephen D. Lebovitz"),
    ("EFOR", "Theodore S. Hanson"),
])
def test_a_function_is_no_longer_served_as_part_of_a_name(symbol, printed):
    """D194-1 : seize noms sur des tableaux gelés (`docs/phase0/noms-colles-d194.md`)."""
    from scripts.measure_intitules_colles import frozen
    from scripts.measure_salaire_decale import read

    grid = next(g for key, g in frozen().items() if key.endswith(f" {symbol}"))
    names = {r["name"] for r in read("executives", grid, True)}
    assert printed in names
    assert not {n for n in names if n != printed and n.startswith(printed)}
    assert not {n for n in names if n.startswith(("Advisor to", "Founder"))}


@pytest.mark.parametrize("symbol, total, person, served_before", [
    ("CALM", 1128904, "Robert L. Holladay", "Jr., VP/General"),
    ("CALM", 780058, "Robert L. Holladay", "Jr., VP/General"),
    ("SSB", 2547283, "William E. Matthews V", "John C. Corbett"),
    ("SSB", 1701809, "William E. Matthews V", "John C. Corbett"),
    ("SSB", 7628421, "John C. Corbett", "John C. Corbett"),
    # Un nom mal coupé faisait refuser tout le tableau.
    ("ORCL", 627472419, "Clayton M. Magouyrk", None),
    ("ORCL", 10141063, "Safra A. Catz", None),
    ("OKTA", 12035425, "Larissa Schwartz", None),
])
def test_a_pay_is_not_served_under_a_badly_cut_name(symbol, total, person, served_before):
    """D197-2, sur les tableaux gelés (`docs/phase0/noms-mal-coupes.md`)."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_noms_mal_coupes import read

    # Une lecture déjà posée par un test voisin (flags `_reads_*`) sauterait des étapes.
    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grids = [g for s, t, g in cases._seen() if s == symbol and t == "executives"]

    def holder(rule):
        rows = [r for g in grids for r in read("executives", g, rule)]
        return next((r["name"] for r in rows if r["total"] == total), None)

    assert (holder(False), holder(True)) == (served_before, person)


def _read_without_and_with(symbol, table):
    """Les tableaux gelés d'un titre, sans puis avec les règles de D211."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_noms_restants import read

    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grids = [g for s, t, g in cases._seen() if s == symbol and t == table]
    assert grids
    return [[r for g in grids for r in read(table, g, rule)] for rule in (False, True)]


@pytest.mark.parametrize("symbol, total, person, served_before", [
    ("UG", 232872, "Peter A. Hiltunen", "Production Manager"),
    ("REA", 36109, "Renato Aureo de Paula Gonzaga", "Statutory Manager"),
    ("REA", 14563, "João Paulo Agapito da Veiga", "Statutory Manager"),
    ("UFI", 1096117, "Hongjun Ning", "Hongjun"),
    ("LOAR", 3890915, "Dirkson Charles", "Charles"),
    ("LOAR", 1441365, "Glenn D’Alessandro", "D’Alessandro"),
    ("AP", 2065460, "J. Brett McBrayer", "PEO—J. Brett McBrayer"),
    ("THFF", 885295, "Rodger A. McHargue", "First Financial CorporationRodger A. McHargue"),
])
def test_a_position_or_half_a_name_no_longer_holds_a_pay(symbol, total, person, served_before):
    """D211, sur les tableaux gelés (`docs/phase0/noms-restants.md`)."""
    before, after = _read_without_and_with(symbol, "executives")
    assert [next(r["name"] for r in rows if r["total"] == total)
            for rows in (before, after)] == [served_before, person]


def test_surnames_alone_are_not_joined_into_one_person():
    """FOSL ne publie que des noms de famille : Fogliato et Greben sont deux personnes."""
    before, after = _read_without_and_with("FOSL", "executives")
    assert before == after


def test_a_column_is_kept_when_the_issuer_rows_exceed_their_total():
    """SSB : trois administrateurs sur quatorze dépassent leur total publié."""
    before, after = _read_without_and_with("SSB", "directors")
    assert before[0]["fees_earned"] is None
    assert (after[0]["name"], after[0]["fees_earned"], after[0]["other_compensation"]) == (
        "David R. Brooks", 60000, 12800000)
    assert [r["total"] for r in before] == [r["total"] for r in after]


def test_a_column_left_out_is_still_refused():
    """VNOM : 1 095 400 $ d'actions seraient servis en laissant 504 307 $ de côté."""
    before, after = _read_without_and_with("VNOM", "executives")
    assert before == after


@pytest.mark.parametrize("header, expected", [
    ("SARsAwards2", "option_awards"),
    ("SARs Awards ($)", "option_awards"),
    ("Stock-basedAwards(2)", "stock_awards"),
    ("Total asAdjusted forAlternativeStock AwardValues($)(5)", None),
    ("Total($)", "total"),
    ("SARs Granted (#)", None),
    ("Stockand RSUAwards1", "stock_awards"),
])
def test_named_headers_of_the_pay_columns(monkeypatch, header, expected):
    """D195-2 (`docs/phase0/entetes-actions.md`)."""
    from edgar.proxy import html_extractor

    for name in ("_classify_sct_column", "_classify_dir_comp_column", "_reads_named_headers"):
        monkeypatch.setattr(html_extractor, name,
                            getattr(html_extractor, name, False), raising=False)
    for name in governance._EXTRACTOR_PATTERNS:
        monkeypatch.setattr(html_extractor, name, list(getattr(html_extractor, name)))
    governance.relax_proxy_headers(html_extractor)
    governance.read_named_headers(html_extractor)
    governance.read_named_headers(html_extractor)  # rejouer ne change rien
    assert html_extractor._classify_sct_column(header) == expected


@pytest.mark.parametrize("gel, symbol, total", [
    ("intitules-reste-brut", "AGM", 4025608),
    ("tableau-lointain-brut", "CSCO", 48527813),
    ("tableau-lointain-brut", "PCTY", 23473564),
])
def test_named_headers_fill_an_empty_pay_table(gel, symbol, total):
    """D195-2 : ces trois tableaux sortaient sans aucune ligne."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts.measure_entetes_actions import read

    # Une lecture déjà posée par un test voisin (flags `_reads_*`) sauterait des étapes.
    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    frozen = json.loads(Path(f"docs/phase0/{gel}.json").read_text(encoding="utf-8"))
    rows = read("executives", frozen["symbols"][symbol]["grids"]["executives"], True)
    row = next(r for r in rows if r["total"] == total)
    assert sum(row[c] or 0 for c in governance._COMPENSATION_COLUMNS if c != "total") == total


def test_fetch_governance_sync_reads_named_headers(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_named_headers", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def _raised(*rows):
    columns = {"name": 0, "year": 1, "total": 2}
    return [row[0] for row in governance._raised_names([list(r) for r in rows], columns)]


def test_a_name_under_its_latest_year_is_raised():
    """D194-2 : TIPT, PARR et GS centrent le nom dans son bloc."""
    assert _raised(
        ("", "", ""), ("", "2025", "8"), ("Ann Smith(4)", "2024", "7"), ("Chairman", "2023", "6"),
        ("", "", ""), ("", "2025(1)", "5"), ("Bob Lee", "2024", "4"), ("Cy Roe", "2025", "3"),
    ) == ["", "Ann Smith(4)", "", "Chairman", "", "Bob Lee", "", "Cy Roe"]


@pytest.mark.parametrize("rows", [
    # MRVL, NBIX : du plus ancien au plus récent, 2025 est la paie d'Ann.
    [("Ann Smith", "2024", "7"), ("", "2025", "8"), ("Bob Lee", "2024", "4"), ("", "2025", "5")],
    # HD, AES : le nom est sur une ligne à part, au-dessus.
    [("Ann Smith", "", ""), ("", "2025", "8"), ("Bob Lee", "2024", "7")],
    # Un intitulé sous la ligne sans nom n'est pas une personne.
    [("", "2025", "8"), ("President and Chief", "2024", "7")],
    # La ligne du dessous est déjà le dernier exercice de quelqu'un d'autre.
    [("", "2025", "8"), ("Bob Lee", "2025", "7")],
])
def test_a_name_is_not_raised_from_another_layout(rows):
    assert _raised(*rows) == [row[0] for row in rows]


@pytest.mark.parametrize("symbol, total, person, served_before", [
    ("TIPT", 8215284, "Michael G. Barnes", None),
    ("TIPT", 10278460, "Jonathan Ilany", "Michael G. Barnes"),
    ("TIPT", 1761583, "Scott McKinney", "Randy Maultsby"),
    ("PARR", 4414054, "William Monteleone", None),
    ("PARR", 1643992, "Richard Creamer", "Refining and Logistics"),
    ("GS", 118891684, "David Solomon", None),
    ("GS", 118135674, "John Waldron", "David Solomon"),
])
def test_a_pay_is_served_under_the_name_of_its_block(symbol, total, person, served_before):
    """D194-2, sur les tableaux gelés (`docs/phase0/nom-sous-annee.md`)."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_nom_sous_annee import read

    # Une lecture déjà posée par un test voisin (flags `_reads_*`) sauterait des étapes.
    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grid = next(g for s, t, g in cases._seen() if s == symbol and t == "executives")

    def holder(rule):
        rows = read("executives", grid, rule)
        return next((r["name"] for r in rows if r["total"] == total), None)

    assert (holder(False), holder(True)) == (served_before, person)


def test_fetch_governance_sync_reads_names_below(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_names_below", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


@pytest.mark.parametrize("symbol, total, person, title", [
    ("APLE", 2487743, "Elizabeth S. Perkins", "Senior Vice President and Chief Financial Officer"),
    ("APLE", 2707458, "Nelson G. Knight", "President, Real Estate and Investments"),
    ("R", 3050250, "Cristina Gallo-Aquino", "EVP and CFO"),
    ("R", 4056137, "John J. Diez", "President and COO"),
    ("ABX", 1536192, "Sean McNealy", "President"),
    ("VERX", 25615909, "Christopher Young", "President and Chief Executive Officer"),
    ("ACAD", 2517513, "Mark C. Schneyer", "Executive Vice President, Chief Financial Officer"),
    ("CLBK", 1254850, "E. Thomas Allen, Jr.", "SEVP, Chief Operating Officer"),
    ("CLBK", 701521, "Allyson Schlesinger", "SEVP, Head of Consumer Banking"),
    ("KRNY", 788571, "Keith Suchodolski", "SEVP and COO"),
    ("TXCP", 2993479, "J. Matthew Scurlock",
     "MD & CFO of the Company and Texas Capital Bank"),
    ("ARVN", 4219660, "Ian Taylor, Ph.D.", "Former President of Research and Development (8)"),
])
def test_a_position_is_not_served_as_a_person(symbol, total, person, title):
    """D197-1, sur les tableaux gelés (`docs/phase0/poste-a-part.md`)."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_poste_a_part import read

    # Une lecture déjà posée par un test voisin (flags `_reads_*`) sauterait des étapes.
    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grids = [g for s, t, g in cases._seen() if s == symbol and t == "executives"]

    def holder(rule):
        return {(r["name"], r["title"]) for g in grids for r in read("executives", g, rule)
                if r["total"] == total}

    assert holder(True) == {(person, title)}
    assert holder(False) != {(person, title)}


@pytest.mark.parametrize("headers, found", [
    (["Name", "", "Principal Position", "Year"], (0, 2)),
    (["Name", "PrincipalPosition", "Year"], (0, 1)),
    (["Name", "Title", "Year"], (0, 1)),
    (["Name and Principal Position", "", "Year"], None),
    # L'en-tête fusionné est recopié sur deux cases : une seule colonne de noms.
    (["Name and Principal Position", "Name and Principal Position", "Year"], None),
    (["Name", "Year"], None),
])
def test_the_position_column_is_only_found_when_apart(headers, found):
    assert governance._position_column(headers, headers.index("Year")) == found


def test_a_person_with_one_word_only_continues_an_unfinished_name():
    rows = [["Ann B.", "Chief", "2025"], ["Lee (1)", "Officer", "2024"],
            ["Cher", "President", "2025"], ["Bo Ray", "Former CFO", "2024"]]
    placed, positions = governance._person_blocks(rows, 0, 1, 2)
    assert [r[0] for r in placed] == ["Ann B. Lee", "", "Cher", "Bo Ray"]
    assert positions == {"Ann B. Lee": "Chief Officer", "Cher": "President",
                         "Bo Ray": "Former CFO"}


def test_fetch_governance_sync_reads_the_position_column(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_position_column", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def _award_columns(headers, rows=()):
    """Les colonnes lues par la chaîne, posée puis retirée."""
    from edgar.proxy import html_extractor

    saved = {n: getattr(html_extractor, n, None)
             for n in ("_build_column_map", "_reads_award_synonyms")}
    html_extractor._reads_award_synonyms = False
    try:
        governance.read_award_synonyms(html_extractor)
        governance.read_award_synonyms(html_extractor)  # rejouer ne change rien
        return html_extractor._build_column_map(
            headers, list(rows), html_extractor._classify_sct_column, min_columns=1)
    finally:
        for name, value in saved.items():
            setattr(html_extractor, name, value)


@pytest.mark.parametrize("header, column", [
    ("ShareAwards (1)", "stock_awards"),
    ("Shareawards ($)3", "stock_awards"),
    ("LTIP Share Awards (1)($)", "stock_awards"),
    ("RESTRICTED SHARE AWARDS(1) ($)", "stock_awards"),
    ("Share-BasedAwards($)(2)", "stock_awards"),
    ("RSUAWARD(5)(6)($)", "stock_awards"),
    ("RSUsAward(s)($)(2)", "stock_awards"),
    ("DSU AWARDS(2)(3)", "stock_awards"),
    ("Deferred StockUnit Awards($)(1)", "stock_awards"),
    ("Stock/RSUAwards$(2)", "stock_awards"),
    ("Stock  & RSUAwards ($)(1)(2)", "stock_awards"),
    ("Stock/ UnitAwards(2) ($)", "stock_awards"),
    ("Share/Unit Awards(2)($)", "stock_awards"),
    ("Restricted Stock Units (RSUs)($)(1)(2)", "stock_awards"),
    ("Option-BasedAwards(2)", "option_awards"),
    ("Share Awards (#)", None),
    ("Equity Awards ($)(1)", None),
    ("Non-Share-Based Awards ($)", None),
    ("Fees taken as RSUs", None),
])
def test_award_synonyms(header, column):
    """D198 (`docs/phase0/actions-autres-intitules.md`)."""
    assert _award_columns(["Year", header]) == {"year": 0, **({column: 1} if column else {})}


@pytest.mark.parametrize("headers, rows", [
    (["Year", "Share Awards", "RSU Awards"], []),  # FTAI
    (["Year", "RSU Award", "PSU Award(4)"], []),  # FOXF
    (["Year", "Share Awards (3)"], [["", "#"]]),  # GDRZF
])
def test_a_part_of_the_awards_is_never_served_as_the_whole(headers, rows):
    assert _award_columns(headers, rows) == {"year": 0}


def test_a_stock_awards_column_keeps_its_place():
    assert _award_columns(["Year", "Stock Awards ($)", "RSU Awards ($)"]) == {
        "year": 0, "stock_awards": 1}


@pytest.mark.parametrize("symbol, table, total, stock", [
    ("APLE", "executives", 5075148, 3800578),
    ("APLE", "directors", 214996, 114996),
    ("SKT", "directors", 251262, 175025),
    ("CBRL", "executives", 6928561, 3476187),
    ("FLEX", "executives", 44391138, 38446348),
])
def test_share_awards_are_served_on_frozen_tables(symbol, table, total, stock):
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_actions_autres_intitules import read

    # Une lecture déjà posée par un test voisin (flags `_reads_*`) sauterait des étapes.
    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grid = next(g for s, t, g in cases._seen() if s == symbol and t == table)

    def served(rule):
        return {r["stock_awards"] for r in read(table, grid, rule) if r["total"] == total}

    assert served(True) == {stock}
    assert served(False) != {stock}


def test_fetch_governance_sync_reads_award_synonyms(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_award_synonyms", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def _two_totals(headers, rows):
    """La colonne de paie retenue, sur une copie neuve du lecteur d'edgartools."""
    import importlib.util

    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    governance.read_two_totals(h)
    governance.read_two_totals(h)  # rejouer ne change rien
    return h._build_column_map(headers, rows, h._classify_dir_comp_column)


@pytest.mark.parametrize("headers, row, total", [
    # HGV : la seconde compte des actions.
    (["Name", "Fees Earned ($)", "Stock Awards ($)", "Total($)", "Total Number of Awards"],
     ["Leonard A. Potter", "$240,000", "$175,334", "$415,334", "5,256"], 3),
    # PPL : la première n'est qu'un sous-total.
    (["Name", "Fees Earned", "Total", "Stock Awards", "Total"],
     ["Raja Rajamannar", "125,000", "", "170,000", "295,000"], 4),
    # Rien ne retombe sur la somme : le choix d'edgartools reste.
    (["Name", "Fees Earned", "Stock Awards", "Total", "Total"],
     ["A B", "1,000", "2,000", "4,000", "5,000"], 4),
])
def test_of_two_totals_the_one_that_adds_up_is_the_pay(headers, row, total):
    """D204 (`docs/phase0/second-total.md`)."""
    assert _two_totals(headers, [row])["total"] == total


@pytest.mark.parametrize("symbol, table, total, wrong", [
    ("HGV", "directors", 415334, 5256),
    ("ES", "executives", 13578154, 11389421),
])
def test_the_published_pay_is_served_on_frozen_tables(symbol, table, total, wrong):
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_second_total import read

    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grid = next(g for s, t, g in cases._seen() if s == symbol and t == table)
    served = {r["total"] for r in read(table, grid, True)}
    assert total in served and wrong not in served
    assert wrong in {r["total"] for r in read(table, grid, False)}


def test_fetch_governance_sync_reads_two_totals(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_two_totals", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


@pytest.mark.parametrize("symbol, rows, total, before, after", [
    ("GS", 14,118891684, 25287776, 105287875),  # le total publié des sous-colonnes
    ("GEN", 9, 83582308, None, 80495844),  # idem, ligne d'en-tête glissée
    ("FELE", 18, 5072064, 1749954, 2624984),  # 875 030 + 1 749 954
    ("IONS", 18, 13350777, 4297208, 8444838),
])
def test_awards_on_several_columns_are_served_whole(symbol, rows, total, before, after):
    """D195-3 (`docs/phase0/actions-plusieurs-colonnes.md`)."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_actions_plusieurs_colonnes import read

    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grid = next(g for s, t, g in cases._seen() if s == symbol and t == "executives")

    def stock(served):
        return next((r["stock_awards"] for r in served if r["total"] == total), None)

    assert stock(read("executives", grid, False)) == before
    served = read("executives", grid, True)
    assert len(served) == rows and stock(served) == after
    assert all(cases._ties(r, cases.TABLES["executives"]) for r in served)


_SPLIT_HEADERS = ["Name", "Year", "Salary", "Time Stock Awards", "PSU Stock Awards", "Total"]


def _split_reading(rows):
    """La lecture d'un petit tableau par la seule règle, avant et après, remise à nu."""
    from edgar.proxy import html_extractor as h

    saved = dict(vars(h))
    try:
        h._reads_split_awards = False
        h._find_section_table = lambda *a, **k: True
        h._extract_table_grid = lambda _table: [_SPLIT_HEADERS, *rows]
        before = h.extract_summary_compensation(True)
        governance.read_split_awards(h)
        governance.read_split_awards(h)  # rejouer ne change rien
        return before, h.extract_summary_compensation(True)
    finally:
        for name in set(vars(h)) - set(saved):
            delattr(h, name)
        for name, value in saved.items():
            setattr(h, name, value)


def test_a_sum_that_misses_one_published_total_changes_nothing():
    rows = [["Ann Lee", "2025", "100", "20", "30", "150"],
            ["Bo Ray", "2025", "100", "20", "30", "999"]]
    before, after = _split_reading(rows)
    assert after == before
    assert [e.stock_awards for e in _split_reading(rows[:1])[1]] == [50]


def test_dash_years_of_a_right_table_stay_served():
    rows = [["Ann Lee", "2025", "100", "—", "30", "130"], ["", "2024", "—", "—", "—", "—"]]
    before, after = _split_reading(rows)
    assert after == before and [e.year for e in after] == [2025, 2024]


@pytest.mark.parametrize("row, kept", [
    (["", "2024", "(8)", "—", "", "—"], False),  # MRK
    (["", "2024", "", "—", "0", "—"], True),  # un zéro publié est une mesure
    (["Ann Lee", "2024", "", "—", "", "—"], True),  # la ligne porte un nom
    (["", "2024", "", "", "", ""], True),  # rien n'y est publié, pas même un tiret
])
def test_only_a_nameless_year_of_dashes_is_left_out(row, kept):
    assert governance._without_dash_years([row]) == ([row] if kept else [])


def test_fetch_governance_sync_reads_split_awards(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_split_awards", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


@pytest.mark.parametrize("symbol, table, rows, total, gained", [
    ("ZBRA", "directors", 10, 335257, ("stock_awards", 220257)),
    ("GVA", "executives", 16, 9861425, ("stock_awards", 7178777)),  # 6 lignes avant
    ("AGX", "executives", 8, 2668098, ("option_awards", 86500)),
])
def test_a_column_named_over_two_header_lines_is_served(symbol, table, rows, total, gained):
    """D199 (`docs/phase0/entete-deux-lignes.md`)."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_entete_deux_lignes import read

    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grid = next(g for s, t, g in cases._seen() if s == symbol and t == table)
    column, amount = gained

    def value(served):
        return next(r[column] for r in served if r["total"] == total)

    assert value(read(table, grid, False)) is None
    served = read(table, grid, True)
    assert len(served) == rows and value(served) == amount


_TWO_LINES = [["", "Fees", "Stock", "All Other", ""],
              ["", "Earned", "Awards", "Compensation", "Total"],
              ["Name", "($)", "($)(1)", "($)", "($)"]]


def _two_line_reading(rows):
    """La lecture d'un petit tableau par la seule règle, avant et après, remise à nu."""
    from edgar.proxy import html_extractor as h

    saved = dict(vars(h))
    try:
        h._reads_header_lines = False
        h._find_section_table = lambda *a, **k: True
        h._extract_table_grid = lambda _table: [*_TWO_LINES, *rows]
        before = h.extract_director_compensation(True)
        governance.read_header_lines(h)
        governance.read_header_lines(h)  # rejouer ne change rien
        return before, h.extract_director_compensation(True)
    finally:
        for name in set(vars(h)) - set(saved):
            delattr(h, name)
        for name, value in saved.items():
            setattr(h, name, value)


def test_one_gained_amount_off_its_total_leaves_the_whole_table_as_it_was():
    rows = [["Ann Lee", "100,000", "20,000", "5,000", "125,000"],
            ["Bo Ray", "100,000", "20,000", "5,000", "999,000"]]
    before, after = _two_line_reading(rows)
    assert before and after == before
    assert [e.stock_awards for e in _two_line_reading(rows[:1])[1]] == [20000]


def test_fetch_governance_sync_reads_header_lines(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_header_lines", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def _stock_titles_reading(symbol, table):
    """Le tableau gelé d'un titre, sans puis avec D208."""
    import importlib

    from edgar.proxy import html_extractor
    from scripts import measure_cases_voisines as cases
    from scripts.measure_actions_intitules_restants import read

    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    importlib.reload(html_extractor)
    grid = next(g for s, t, g in cases._seen() if s == symbol and t == table)
    return read(table, grid, False), read(table, grid, True)


@pytest.mark.parametrize("symbol, table, total, fees, stock", [
    ("VTRS", "directors", 395007, 150000, 225007),  # « RSUs »
    ("RXO", "executives", 7589549, None, 6339646),  # « Stock Grants »
    ("FTAI", "directors", 201972, None, 201972),  # deux colonnes, leur somme
    ("ULH", "directors", 73333, 58346, 14987),  # « Fees Earned or Paid in Stock »
    ("WNEB", "directors", 51296, 31000, 20000),  # « Equity Retainer Stock Grant »
    ("FENC", "executives", 1722154, None, 887100),  # en-tête sur deux lignes
])
def test_a_stock_column_under_another_title_is_served(symbol, table, total, fees, stock):
    """D208 (`docs/phase0/actions-intitules-restants.md`)."""
    before, after = _stock_titles_reading(symbol, table)

    def amounts(rows):
        row = next(r for r in rows if r["total"] == total)
        return row.get("fees_earned"), row["stock_awards"]

    assert amounts(before) != (fees, stock)
    assert amounts(after) == (fees, stock)


@pytest.mark.parametrize("symbol, table", [
    ("ORI", "directors"),  # « Equity Awards » peut mêler actions et options (D208-2)
    ("NWBI", "executives"),  # 999 848 $ publiés hors du total : jamais tus
    ("CPHI", "executives"),
    ("VNOM", "executives"),  # une colonne laissée de côté
])
def test_a_table_the_titles_do_not_settle_is_left_as_it_was(symbol, table):
    before, after = _stock_titles_reading(symbol, table)
    assert before and after == before


@pytest.mark.parametrize("title, stock", [
    ("RSUs($)4", True), ("Stock Grants($)(1)", True), ("Restricted Shares (2)", True),
    ("Fees Paid in Stock ($)2", True), ("Stock A wards ($)(2)", True),
    ("Performance Share Unit Awards ($)", True),
    ("Equity Awards($)", False), ("Stock Options", False), ("Stock Awards (#)", False),
    ("Option Awards", False), ("Profits Units Awards ($)", False), ("Stock Compensation", False),
    ("Fees Paid in Cash ($)1", False), ("Performance-Based Awards ($)(2)", False),
    ("Stock", False), ("Shares", False),
])
def test_only_a_title_that_says_stock_is_a_stock_column(title, stock):
    bare = governance._TITLE_NOTES.sub("", title).strip()
    assert bool(governance._STOCK_TITLE.fullmatch(bare)) is stock


def test_fetch_governance_sync_reads_stock_titles(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_stock_titles", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


def test_median_equal_to_an_executive_total_is_withdrawn():
    """D202, TIPT : sans ratio publie, la mediane etait la paie de Barnes (8 215 284)."""
    result = governance.build_pay_ratio(
        None, 10278460, 8215284, None, [10278460.0],
        executive_totals=[8215284, 10278460, 2361583],
    )
    assert result["median_employee_compensation"] is None
    assert result["median_unavailable_reason"] == "executive_total"
    assert result["ceo_compensation"] == 10278460


def test_median_close_to_but_not_equal_to_a_total_is_kept():
    result = governance.build_pay_ratio(
        None, 10278460, 8215000, None, [10278460.0], executive_totals=[8215284],
    )
    assert result["median_employee_compensation"] == 8215000
    assert result["median_unavailable_reason"] is None


def _page_with_targets(*rows, title="Summary Compensation Table", inside=False):
    """CRUS : les salaires CIBLES suivent une phrase qui cite le tableau de paie."""
    import lxml.html

    def table(*lines):
        return "<table>" + "".join(
            "<tr>" + "".join(f"<td>{c}</td>" for c in line) + "</tr>" for line in lines
        ) + "</table>"

    targets = table(["Named Executive Officer", "Base Salary (FY26)", "Target Bonus",
                     "Target Total Cash"],
                    ["Ann Lee", "100,000", "50,000", "150,000"],
                    ["Bo Ray", "100,000", "50,000", "150,000"])
    heading = f"<div>{title}</div>"
    pay = table(*([[heading]] if inside else []),
                ["Name and Principal Position", "Year", "Salary", "Bonus", "Total"], *rows)
    return lxml.html.fromstring(
        "<html><body><div>See the Summary Compensation Table below.</div>"
        f"{targets * 10}{'' if inside else heading}{pay}</body></html>")


_ANN_2026 = ["Ann Lee", "2026", "100,000", "2,000", "102,000"]


@pytest.mark.parametrize("rows, options, served", [
    # SAIL : un exercice de tirets ne fait plus refuser les autres.
    ([_ANN_2026, ["Chief Legal Officer", "2025", "—", "—", "—"]], {}, [102000, None]),
    # CRUS : « (6) » seul dans la case du nom.
    ([_ANN_2026, ["(6)", "2025", "90,000", "1,000", "91,000"]], {}, [102000, 91000]),
    # NRG.
    ([_ANN_2026], {"title": "Summary Compensation Table for Fiscal Year Ended December 31, 2025"},
     [102000]),
    # ISTR : le titre est dans le tableau.
    ([_ANN_2026], {"inside": True}, [102000]),
])
def test_the_pay_table_is_served_when_another_was_read(stacked_extractor, rows, options, served):
    """D201 (`docs/phase0/tableau-de-cibles.md`)."""
    entries = stacked_extractor.extract_summary_compensation(_page_with_targets(*rows, **options))
    assert [(e.name, e.total) for e in entries] == [("Ann Lee", t) for t in served]


@pytest.mark.parametrize("rows", [
    [_ANN_2026, ["", "2025", "90,000", "1,000", "99,000"]],  # ne tombe pas sur son total
    [["Ann Lee", "2026", "—", "—", "—"]],  # que des tirets : rien n'est démontré
])
def test_targets_are_never_served_as_pay(stacked_extractor, rows):
    assert not stacked_extractor.extract_summary_compensation(_page_with_targets(*rows))


def test_a_table_split_under_two_titles_keeps_the_half_already_served(stacked_extractor):
    """BCAL : le titre écrit dans un tableau ne passe pas devant ceux qui le suivent."""
    import lxml.html

    def half(name):
        return ("<table><tr><td><div>Summary Compensation Table</div></td></tr>"
                "<tr><td>Name</td><td>Year</td><td>Salary</td><td>Bonus</td><td>Total</td></tr>"
                f"<tr><td>{name}</td><td>2025</td><td>100,000</td><td>2,000</td>"
                "<td>102,000</td></tr></table>")

    page = lxml.html.fromstring(f"<html><body>{half('Ann Lee')}{half('Bo Ray')}</body></html>")
    grids = list(governance._titled_grids(stacked_extractor, page, False))
    assert [g[2][0] for g in grids] == ["Bo Ray", "Ann Lee"]


def test_amounts_that_were_not_read_still_refuse_the_table():
    """Une ligne lue vide alors que la page y publie des montants n'est pas « de tirets »."""
    grid = [*_STACKED, ["Ann Lee", "2026", "100,000", "2,000", "102,000"],
            ["", "2025", "90,000", "1,000", "91,000"]]
    rows = [{"name": "Ann Lee", "salary": 100000, "bonus": 2000, "total": 102000},
            {"name": "Ann Lee", "salary": None, "bonus": None, "total": None}]
    assert not governance._stacked_rows_hold(rows, grid, governance._COMPENSATION_COLUMNS)


def _pay(name, total, **amounts):
    return {"name": name, "title": None, "year": 2025, "salary": None, **amounts, "total": total}


_ENTX_TEXT = (
    "The below figures are represented in thousands.\n Name and PrincipalPosition Year "
    "Salary ($) Total ($) Miranda\n        Toledano 2025 490 - 590 330 72 1,482"
)


@pytest.mark.parametrize("text", [
    _ENTX_TEXT,
    "2023 (dollar amounts in thousands): Name Total Miranda Toledano 2025 $ 1,482",
    "Name Fees($000s) Total($000s) Miranda Toledano $ 1,482",
    "Name SALARY ($000)(1) Miranda Toledano 2025 1,482",
])
def test_a_table_published_in_thousands_is_recognised(text):
    """D200 : ENTX, EPRT (deux ecritures), WU."""
    assert governance.published_in_thousands([_pay("Miranda Toledano", 1482.0)], text)


@pytest.mark.parametrize("total, text", [
    (13220.0, "Name ($) Miranda Toledano 13,220"),  # PTBS : une vraie petite paie
    (1482.0, "Audit fees (in thousands) $ 359 Miranda Toledano, director"),  # sans son total
    (1482.0, "in thousands Miranda Toledano 21,482"),
    (1482.0, "our loss was $1,898 thousand. Miranda Toledano 1,482"),
    (350000.0, "(in thousands) Miranda Toledano 350,000"),
    (1482.0, "(in thousands) " + "x" * 1000 + " Miranda Toledano 1,482"),
    (1482.0, None),
    (None, _ENTX_TEXT),
])
def test_a_small_amount_alone_is_never_multiplied(total, text):
    assert not governance.published_in_thousands([_pay("Miranda Toledano", total)], text)


def test_the_tagged_total_settles_the_unit_both_ways():
    """FF dit son unite 19 500 caracteres plus haut ; son total balise suffit."""
    rows = [_pay("Roeland Polet", 531.0)]
    assert governance.published_in_thousands(rows, None, [699000.0, 531000.0])
    assert governance.published_in_thousands(rows, None, [531412.0])
    assert not governance.published_in_thousands(rows, None, [699000.0])
    rows = [_pay("Miranda Toledano", 1482.0)]
    assert not governance.published_in_thousands(rows, _ENTX_TEXT, [1482.0])


def test_fetch_governance_sync_serves_thousands_in_dollars(monkeypatch):
    """Du tableau au payload : dirigeants convertis, administrateurs en dollars intacts."""
    statement = _Statement()
    statement._html_tree = SimpleNamespace(
        text_content=lambda: _ENTX_TEXT, itertext=lambda: [_ENTX_TEXT])
    statement.summary_compensation_table = _Frame(
        [_pay("Miranda Toledano", 1482, salary=490, stock_awards=330)])
    statement.director_compensation_table = _Frame(
        [{"name": "Keith Berkeley", "fees_earned": 13220, "total": 13220}])
    _patch_edgar(monkeypatch, statement)
    payload = _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    pay = payload["executive_compensation"]
    assert pay["published_in_thousands"] is True
    assert (pay["rows"][0]["salary"], pay["rows"][0]["total"]) == (490000, 1482000)
    assert pay["rows"][0]["bonus"] is None and pay["rows"][0]["year"] == 2025
    directors = payload["director_compensation"]
    assert directors["published_in_thousands"] is False
    assert directors["rows"][0]["total"] == 13220


@pytest.mark.parametrize("text, total", [
    ("(in thousands) Miranda Toledano 2025 10,697.8", 10697800),  # WU, au dollar balisé près
    ("Miranda Toledano 2025 $ 10,697.8", 10698),  # en dollars : servi à l'unité
])
def test_a_decimal_is_kept_until_the_unit_is_known(monkeypatch, text, total):
    """D205 : 10 697,8 milliers arrondis avant conversion feraient 10 698 000 $."""
    statement = _Statement()
    statement._html_tree = SimpleNamespace(text_content=lambda: text, itertext=lambda: [text])
    statement.summary_compensation_table = _Frame([_pay("Miranda Toledano", 10697.8)])
    _patch_edgar(monkeypatch, statement)
    payload = _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert payload["executive_compensation"]["rows"][0]["total"] == total


def _board_sentence(text):
    """Les résolutions lues sur une copie neuve du lecteur d'edgartools."""
    import importlib.util

    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    governance.read_board_sentence(h)
    governance.read_board_sentence(h)  # rejouer ne change rien
    return {p.number: p.board_recommendation for p in h.extract_voting_proposals(text)}


_EFFECT = (
    "Abstentions will have the same effect as a vote “against” this proposal. "
    "Proxies will be voted FOR this proposal unless a vote AGAINST the proposal is indicated. "
)
_CARD = "For Against Abstain For Against Abstain 2. To approve the plan."


def test_a_recommendation_is_a_sentence_of_the_board():
    """D207 (`docs/phase0/recommandation-conseil.md`) : GME servait cinq « contre »."""
    text = (
        "Proposal 1: Election of five directors to serve one year.\n"
        "The Board of Directors unanimously recommends a vote FOR each nominee.\n"
        "Proposal 2: Advisory vote on executive compensation.\n" + _EFFECT +
        "The Board recommends that stockholders vote FOR the following resolution.\n"
        "Proposal 3: Stockholder proposal on a report on lobbying.\n" + _EFFECT +
        "Our Board recommends AGAINST this proposal. "
    )
    assert _board_sentence(text) == {1: "FOR", 2: "FOR", 3: "AGAINST"}


def test_a_sentence_naming_other_proposals_is_not_lent_to_this_one():
    """Power Integrations : « contre 5 » était lu comme l'avis du conseil sur la 4."""
    text = (
        "Proposal 1: Election of five directors to serve one year.\n"
        "The Board recommends a vote FOR each nominee.\n"
        "Proposal 4: Amend the incentive award plan to increase the shares reserved.\n"
        "The Board recommends that you vote FOR Proposals 1, 2, 3, and 4 identified above. "
        "The Board recommends that you vote AGAINST Proposal 5.\n"
        "Proposal 5: Stockholder proposal on a report on lobbying.\n"
        "The Board recommends that you vote AGAINST Proposal 5.\n"
    )
    assert _board_sentence(text) == {1: "FOR", 4: "FOR", 5: "AGAINST"}


@pytest.mark.parametrize("sentence, named", [
    ("vote FOR Proposals 1, 2 through 4 and 6", {1, 2, 3, 4, 6}),
    ("FOR ALL in Proposal 1, and FOR Proposals 2, 3, and 4", {1, 2, 3, 4}),
    ("A VOTE FOR PROPOSALS 2 THROUGH 5:", {2, 3, 4, 5}),
    ("vote FOR each nominee", set()),
    ("vote for proposals 2, 3 and 5 and 1 year on the last one", {2, 3, 5}),
    ("FOR Proposal Two and Proposal No. 4", {2, 4}),
])
def test_the_proposals_a_sentence_names(sentence, named):
    assert governance._named_proposals(sentence) == named


def test_a_sentence_with_two_verdicts_gives_each_number_its_own():
    """D207 n'en tirait rien ; D212-2 rend à chaque numéro le mot qui le précède."""
    text = (
        "Proposal 1: Election of five directors to serve one year.\n"
        "Proposal 2: Stockholder proposal on a report on lobbying.\n"
        "The Board recommends that you vote FOR Proposal 1 and AGAINST Proposal 2.\n"
    )
    assert _board_sentence(text) == {1: "FOR", 2: "AGAINST"}


def test_the_auditors_of_ko_are_not_lent_the_verdict_on_shareowner_proposals():
    """D212-2 (`docs/phase0/avis-conseil-numero.md`) : « contre » ses auditeurs."""
    text = (
        "Item 1 Elect as Directors the 12 Director nominees named\n"
        "Item 3 Ratify the appointment of Ernst & Young LLP as Independent Auditors\n"
        "Item 4 Vote on a shareowner proposal requesting a by-law amendment\n" + "x " * 3000 +
        "\nITEM 3\n\n\n  Ratification of the Appointment of Ernst & Young LLP\n"
        "  Our Board recommends a vote FOR this item\n\n"
        "  Items 4-8\n  Our Board recommends a vote AGAINST each of the shareowner proposals\n\n"
        + "x " * 3000 +
        "\nThe Board of Directors recommends a vote FOR all the nominees listed in Proposal 1 "
        "and FOR Proposals 2 and 3:\n3. Ratify the appointment of Ernst &\nYoung LLP\n"
        "The Board of Directors recommends a vote AGAINST Proposals 4 through 8:\n"
    )
    assert _board_sentence(text) == {1: "FOR", 3: "FOR", 4: "AGAINST"}


@pytest.mark.parametrize("sentence", [
    "The Board recommends a vote AGAINST each of the shareholder proposals.\n",
    "The Board recommends a vote FOR this item.\nItem 1\n"
    "The Board recommends a vote AGAINST this item.\n",
    "x " * 3000 + "\nThe Board recommends a vote FOR each of the nominees.\n",
    "x " * 200 + "\nItem 1 Ratification\nItem 2 Election of directors\n"
    "The Board recommends a vote AGAINST the following.\n",
])
def test_a_verdict_without_a_sure_number_is_not_served(sentence):
    """Pluriel sans numéro, avis contraires, autre sujet loin du titre, sommaire."""
    text = "Item 1: Ratification of the appointment of the auditors.\n" + sentence
    assert set(_board_sentence(text).values()) == {None}


def test_a_number_the_verdict_does_not_aim_at_gets_nothing():
    """IPOWER : l'ajournement « pour approuver la 1 ». ELUTIA : une fréquence n'est pas un « pour »."""
    text = (
        "Proposal 1: Approval of the issuance of common stock.\n" + "x " * 200 +
        "\nProposal 4: Approval of the adjournment of the meeting.\n"
        "The Board recommends a vote FOR the adjournment in the event that the number of shares "
        "present or represented by proxy at the meeting is insufficient to approve Proposal No. 1\n"
        + "x " * 200 + "\nProposal 5: Frequency of the advisory vote on compensation.\n"
        "The Board recommends a vote “FOR” Proposal 4 and “ONE YEAR” FOR Proposal 5.\n"
    )
    assert _board_sentence(text) == {1: None, 4: "FOR", 5: None}


def test_the_card_header_inside_a_sentence_is_not_the_verdict():
    """WHIRLPOOL : « FOR For Against Abstain proposals 2 and 3 »."""
    text = (
        "Proposal 1: Election of five directors to serve one year.\n" + "x " * 200 +
        "\nProposal 2: Advisory vote on executive compensation.\n"
        "The Board recommends you vote FOR For Against Abstain proposals 1 and 2.\n"
    )
    assert _board_sentence(text) == {1: "FOR", 2: "FOR"}


def test_a_summary_without_numbers_is_lent_to_no_title():
    """PRUDENTIAL : le résumé « FOR … FOR … » contredisait le « contre » de la 4."""
    text = (
        "Proposal 1: Shareholder proposal on an independent chair.\n"
        "The Board recommends a vote AGAINST this proposal.\n"
        "The Board recommends that you vote “FOR” each nominee, “FOR” the auditor.\n"
    )
    assert _board_sentence(text) == {1: "AGAINST"}


def test_the_list_of_the_voting_card_is_not_lent_to_the_last_title():
    """TTAN, détenu : « FOR the following: 1. To elect » allait au vote de fréquence."""
    text = (
        "Proposal 3: Advisory vote on the frequency of future votes on directors.\n"
        + "x " * 200 + "The Board recommends you vote FOR the following:!!!1. To elect directors\n"
        + "\nProposal 1: Election of three directors.\n"
    )
    assert _board_sentence(text) == {1: None, 3: None}


def test_a_regulation_item_names_no_proposal_and_a_split_title_is_read():
    """BSX : « pursuant to Item 402 ». TTAN : « PRO POSAL NO. 2 ». ADBE : « this proposal »."""
    text = (
        "Proposal 1: Advisory vote to approve executive compensation.\n" + "x " * 4000 +
        "\nThe Board recommends a vote FOR this proposal pursuant to Item 402 of Regulation S-K.\n"
        "Proposal 2: Ratification of the appointment of the auditors.\n" + "x " * 4000 +
        "\nPRO POSAL NO. 2 — RATIFICATION\nThe Board recommends a vote FOR it.\n"
    )
    assert _board_sentence(text) == {1: "FOR", 2: "FOR"}


def test_a_verdict_far_below_its_title_is_read_by_its_subject():
    """ORAMED : 38 000 caractères entre le titre et l'avis ; titres en toutes lettres."""
    text = (
        "Proposal 1: Election of five directors to serve one year.\n" + "x " * 4000 +
        "\nThe Board recommends a vote FOR ALL of the nominees in Proposal No. 1, as listed.\n"
        "Proposal 2: Approval of the 2026 incentive plan of the Company.\n" + "x " * 200 +
        "\nPROPOSAL TWO: THE INCENTIVE PLAN\n" + "x " * 4000 +
        "\nThe Board recommends a vote FOR the adoption of the incentive plan.\n"
    )
    assert _board_sentence(text) == {1: "FOR", 2: "FOR"}


def test_the_effect_of_an_abstention_and_the_card_header_recommend_nothing():
    text = "Proposal 1: Election of five directors to serve one year. " + _EFFECT + _CARD
    assert _board_sentence(text) == {1: None}


def _every_proposal(text):
    """Les intitulés servis par une copie neuve du lecteur d'edgartools."""
    import importlib.util

    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    governance.read_every_proposal(h)
    governance.read_every_proposal(h)  # rejouer ne change rien
    return {p.number: p.description for p in h.extract_voting_proposals(text)}


_FILL = "\n\n" + "x " * 200 + "\n\n"


def test_ko_serves_the_skipped_proposal_and_the_one_under_a_rule():
    """D212-3 (`docs/phase0/resolutions-sautees.md`) : la 7 manquait, la 8 était un filet."""
    six = "SHAREOWNER PROPOSAL REQUESTING A REPORT ON DIVERSITY EFFORTS"
    seven = "SHAREOWNER PROPOSAL REQUESTING A REPORT ON RISKS RELATED TO INGREDIENTS"
    eight = "SHAREOWNER PROPOSAL requesting a report on sustainability disclosure"
    against = "\n\nOur Board recommends a vote AGAINST this item.\n"
    text = "".join(f"\nITEM {n}: {t}\n" for n, t in enumerate((
        "Election of Directors", "Advisory Vote on Compensation", "Ratification of Auditors",
        "Bylaw Amendment Request", "Plastics Packaging Report"), start=1))
    text += (f"\nITEM 6:\n{six}{against}\nITEM 7:\n{seven}{against}"
             f"\nITEM 8:\n{'─' * 300}\n{eight}{against}")
    served = _every_proposal(text)
    assert list(served) == [1, 2, 3, 4, 5, 6, 7, 8]
    assert (served[7], served[8]) == (seven, eight)


def test_a_number_written_in_letters_is_read():
    """NEM, TRGP, AR : « PROPOSAL ONE » ne rendait aucune résolution."""
    text = ("\nPROPOSAL ONE\n\nELECTION\nOF DIRECTORS" + _FILL +
            "PROPOSAL TWO\n\nRATIFICATION OF APPOINTMENT OF INDEPENDENT\n\n"
            "REGISTERED PUBLIC ACCOUNTING FIRM" + _FILL)
    assert _every_proposal(text) == {
        1: "ELECTION OF DIRECTORS",
        2: "RATIFICATION OF APPOINTMENT OF INDEPENDENT REGISTERED PUBLIC ACCOUNTING FIRM"}


def _in_digits(text):
    """Intitulés et avis, lus par une copie neuve d'edgartools comme dans la route."""
    import importlib.util

    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    governance.read_every_proposal(h)
    governance.read_board_sentence(h)
    return {p.number: (p.description, p.board_recommendation)
            for p in h.extract_voting_proposals(text)}


@pytest.mark.parametrize("numbers", [
    ("PROPOSAL I.", "PROPOSAL II.", "PROPOSAL III.", "PROPOSAL IV."),  # KMT
    ("ITEM I\n\n", "ITEM II\n\n", "ITEM III\n\n", "ITEM IV\n\n"),  # THG
    ("PROPOSAL NUMBER ONE -", "PROPOSAL NUMBER TWO -\n\n",  # LSTR
     "PROPOSAL NUMBER THREE -", "PROPOSAL NUMBER FOUR -"),
])
def test_a_number_in_roman_figures_or_after_number_is_read(numbers):
    """D212-5 (`docs/phase0/chiffres-romains.md`) : aucune résolution n'était servie."""
    titles = ("ELECTION OF DIRECTORS", "RATIFICATION OF THE INDEPENDENT AUDITORS",
              "ADVISORY VOTE ON EXECUTIVE COMPENSATION", "APPROVAL OF THE 2026 INCENTIVE PLAN")
    text = "".join(f"\n{n} {t}{_FILL}The Board recommends a vote FOR this proposal.\n"
                   for n, t in zip(numbers, titles, strict=True))
    assert _in_digits(text) == {n: (t, "FOR") for n, t in enumerate(titles, start=1)}


def test_a_line_that_names_no_subject_gives_way_to_the_title():
    """NHI n° 3 : le renvoi « IN PROPOSAL III. » était suivi de « How We Count the Votes »."""
    text = ("\nPROPOSAL 1\n\nELECTION OF DIRECTORS" + _FILL +
            "The Board recommends a vote FOR the election, AS PROVIDED IN PROPOSAL 1.\n\n"
            "How We Count the Votes\n")
    assert _every_proposal(text) == {1: "ELECTION OF DIRECTORS"}
    # Un titre nu n'en dit pas plus : l'intitulé servi reste.
    text = ("\nProposal 1: Transparency and Minimization of Animal Testing\n" + _FILL)
    assert _every_proposal(text) == {1: "Transparency and Minimization of Animal Testing"}


def test_the_tick_of_the_summary_is_not_in_the_title():
    text = "\nPROPOSAL 1     FOR ü\n\n\nElection of Directors\n" + _FILL  # LSTR
    assert _every_proposal(text) == {1: "Election of Directors"}


@pytest.mark.parametrize(("title", "served", "kept"), [
    ("ELECTION OF DIRECTORS", "C of our Annual Report", False),  # INSE
    ("ELECTION OF DIRECTORS", "Election of Directors - Business Background,” and for Mr.", False),
    ("Election of Directors", "Election of Directors Page", False),  # KRNY
    ("RATIFICATION OF APPOINTMENT", "Ratification of Appointment of KPMG LLP", True),
    ("SUBMITTED FOR YOUR VOTE ADVISORY VOTE", "SUBMITTED FOR YOUR VOTE -", False),  # IBCP
    ("The Plan", "Approval of the 2026 Plan", True),
])
def test_the_title_of_the_body_wins_under_a_number_edgartools_cannot_read(title, served, kept):
    assert governance._prefers(title, served) is not kept


@pytest.mark.parametrize(("lines", "title"), [
    ("ADVISORY VOTE ON APPROVAL\n\nOF EXECUTIVE COMPENSATION",  # CRI
     "ADVISORY VOTE ON APPROVAL OF EXECUTIVE COMPENSATION"),
    ("APPROVAL OF THE COMPANY’S\nAMENDED AND RESTATED\nEQUITY INCENTIVE PLAN",
     "APPROVAL OF THE COMPANY’S AMENDED AND RESTATED EQUITY INCENTIVE PLAN"),
    ("ELECTION OF DIRECTORS\nOUR NOMINEES", "ELECTION OF DIRECTORS"),
    ("APPROVAL OF THE 2005 PLAN, AS AMENDED AND RESTATED\nBACKGROUND",  # CATY
     "APPROVAL OF THE 2005 PLAN, AS AMENDED AND RESTATED"),
    ("ELECTION OF DIRECTORS\n\nIn accordance with our bylaws", "ELECTION OF DIRECTORS"),
])
def test_a_title_in_capitals_goes_on_under_its_first_line(lines, title):
    text = f"\nPROPOSAL I\n\n{lines}\n{_FILL}PROPOSAL II\n\nRATIFICATION OF AUDITORS\n{_FILL}"
    assert _in_digits(text)[1][0] == title


def test_the_item_of_the_annual_report_is_not_a_title():
    assert governance._names_no_subject("C of our Annual Report")


def _four(*titles):
    return "".join(f"\nProposal {n} {t}\n{_FILL}" for n, t in enumerate(titles, start=1))


def test_tmdx_serves_the_name_of_the_plan_and_the_advice_of_the_list():
    """D212-10 (`docs/phase0/avis-en-liste.md`) : « … TransMedics Group, Inc. », sans avis."""
    plan = "Amendment to the TransMedics Group, Inc. Amended and Restated 2019 Stock Incentive Plan"
    text = ("Our Board recommends that you vote:\n\n  FOR the election of each of the nominees (Proposal 1);\n\n"
            "  FOR the approval of the compensation of our named executive officers (Proposal 2); and\n\n"
            "  FOR the approval of the amendment to the 2019 Plan (Proposal 3).\n\n"
            + _four("Election of Directors", "Advisory Vote on Executive Compensation", plan))
    assert _in_digits(text) == {
        1: ("Election of Directors", "FOR"), 2: ("Advisory Vote on Executive Compensation", "FOR"),
        3: (plan, "FOR")}


_TITLES = ("ELECTION OF DIRECTORS", "RATIFICATION OF THE INDEPENDENT AUDITORS")


@pytest.mark.parametrize(("items", "advice"), [
    (("“FOR” the election of the nominees for director; and", "“FOR” the ratification of our independent auditors."),
     ["FOR", "FOR"]),
    # Une ligne de trop, ou dans un autre ordre : on ne sait plus laquelle vaut pour qui.
    (("FOR the election of the director;", "FOR the ratification of the auditors;", "FOR the adjournment."),
     [None, None]),
    (("FOR the ratification of the auditors;", "FOR the election of the director."), [None, None]),
    # HBIO : le numéro d'une condition.
    (("FOR the adjournment, if there are not sufficient votes in favor of Proposal 1.",), [None, None]),
    # Une fréquence n'est ni pour ni contre.
    (("FOR the election of each director;", "FOR the auditors every ONE YEAR."), ["FOR", None]),
    # Les cases du bulletin.
    (("FOR AGAINST ABSTAIN 1. the election of the director", "FOR AGAINST ABSTAIN 2. the auditors"), [None, None]),
])
def test_a_list_without_numbers_holds_only_line_for_line(items, advice):
    text = ("The Board recommends that you vote as follows:\n\n" + "\n\n".join(items) + "\n\n" + _four(*_TITLES))
    assert [said for _, said in _in_digits(text).values()] == advice


@pytest.mark.parametrize("opening", [
    "The Audit Committee of the Board recommends that you vote:", "Our founder recommends that you vote:",
    "How does the Board recommend that I vote:"])
def test_the_list_of_anyone_else_is_not_the_advice_of_the_board(opening):
    text = f"{opening}\n\nFOR the election (Proposal 1);\n\nFOR the auditors (Proposal 2).\n\n" + _four(*_TITLES)
    assert [said for _, said in _in_digits(text).values()] == [None, None]


def test_the_sentence_of_the_board_wins_over_the_list():
    text = ("The Board recommends that you vote:\n\nFOR the proposal on lobbying (Proposal 1).\n\n"
            "Proposal 1: Stockholder proposal on a report on lobbying.\n"
            "The Board recommends that you vote AGAINST Proposal 1.\n")
    assert _in_digits(text)[1][1] == "AGAINST"


def test_the_advice_at_the_end_of_a_summary_line_leaves_the_title():
    """ABBV : huit résolutions, un seul avis, et « FOR » au bout des intitulés."""
    text = ("\nProposal 1: Election of Directors  FOR\nThe nominees are named below.\n"
            "\nProposal 2: Say on Pay – Advisory Vote on Executive Compensation  12  FOR\nSee page 12.\n"
            "\nProposal 3: Stockholder Proposal on Lobbying  AGAINST\nSee page 80.\n")
    assert _in_digits(text) == {
        1: ("Election of Directors", "FOR"),
        2: ("Say on Pay – Advisory Vote on Executive Compensation", "FOR"),
        3: ("Stockholder Proposal on Lobbying", "AGAINST")}


@pytest.mark.parametrize(("title", "served"), [
    ("Election of Directors (page: 1) FOR", "Election of Directors"),
    ("Ratification of KPMG LLP for 2024 ü FOR", "Ratification of KPMG LLP for 2024"),
    ("AMENDMENT TO INCREASE THE SHARES AUTHORIZED FOR", "AMENDMENT TO INCREASE THE SHARES AUTHORIZED FOR"),
    ("Number of shares reserved for", "Number of shares reserved for"),
])
def test_only_an_advice_is_taken_off_a_title(title, served):
    assert governance._without_verdict(title) == served


def test_two_plans_that_start_alike_keep_their_own_name():
    """QRVO n° 3 et 4 : la n° 4 prenait le nom du premier plan."""
    three = "Approval of the Qorvo, Inc. 2022 Stock Incentive Plan"
    four = "Approval of the Qorvo, Inc. Amended and Restated 2007 Employee Stock Purchase Plan"
    text = f"\nPROPOSAL 3 – {three}  56\nPROPOSAL 4 – {four}  65\n"
    assert governance._after_the_company(text, 3, "Approval of the Qorvo, Inc.") == three
    assert governance._after_the_company(text, 4, "Approval of the Qorvo, Inc.") == four
    # Sans numéro devant, deux noms possibles : on garde l'intitulé coupé.
    assert governance._after_the_company(f"{three}.\n{four}.\n", 4, "Approval of the Qorvo, Inc.") is None


def test_a_page_number_never_enters_the_name_of_the_plan():
    text = "\nApproval of Splunk Inc. Amended 81\nand Restated 2022 Equity Incentive Plan\n"
    assert governance._after_the_company(text, 4, "Approval of Splunk Inc.") == (
        "Approval of Splunk Inc. Amended and Restated 2022 Equity Incentive Plan")


def test_the_name_of_the_auditor_is_not_a_cut_title():
    assert not governance._CUT_AT_COMPANY.search("RATIFICATION OF THE APPOINTMENT OF BRIGHTMAN ZOHAR & CO.")


def test_reliance_serves_the_whole_proposal_of_the_stockholder():
    """D212-11 (`docs/phase0/intitules-coupes.md`) : le sommaire coupait la ligne à « Requiring »."""
    whole = ("STOCKHOLDER PROPOSAL REQUIRING DIRECTORS TO DEPART THE BOARD WITHIN NINE MONTHS OF FAILING"
             " TO RECEIVE A MAJORITY VOTE")
    text = ("\n  Proposal No. 1 – Election of Directors      11\n"
            "  Proposal No. 2 – Stockholder Proposal Requiring      15\n\n\n  Directors to Depart the Board\n"
            + _FILL + "\nPROPOSAL NO. 1\u2009 - \u2009ELECTION OF DIRECTORS\n\n" + _FILL
            + f"\nPROPOSAL NO. 2\u2009 - \u2009{whole}\n\n"
            "  THE BOARD UNANIMOUSLY RECOMMENDS THAT STOCKHOLDERS VOTE “AGAINST” PROPOSAL NO. 2.\n")
    assert _in_digits(text)[2] == (whole, "AGAINST")


@pytest.mark.parametrize(("title", "body", "whole"), [
    ("Approve the 2026", "Approve the 2026 Omnibus Equity Plan", "Approve the 2026 Omnibus Equity Plan"),
    ("Shareholder Proposal", "SHAREHOLDER PROPOSAL: POLICY ON LOBBYING", None),
    ("Shareholder Proposal", "SHAREHOLDER PROPOSAL - POLICY ON LOBBYING", "SHAREHOLDER PROPOSAL - POLICY ON LOBBYING"),
    ("Advisory Vote on Say-on-Pay", "Advisory Vote on Say-on-Pay Frequency", "Advisory Vote on Say-on-Pay Frequency"),
    # Le titre du corps déborde lui-même.
    ("Election of Directors", "Election of Directors See page", None),
    ("Election of Directors", "Election of Directors FOR Each Nominee", None),
    ("Election of Directors", "Election of Directors (page 18)", None),
    ("Election of Directors", "Election of Directors The Board of Directors", None),
    ("Election of Directors", "Ratification of the Auditors", None),
    ("Election of Directors", None, None),
])
def test_the_title_of_the_body_goes_on_only_where_the_served_one_is_cut(title, body, whole):
    assert governance._continued(title, body) == whole


@pytest.mark.parametrize(("title", "body", "served"), [
    ("Election of Directors” beginning on page 24 of this Proxy Statement.", None, "Election of Directors"),
    ("Election of Directors 7 Stock Ownership Guidelines", "ELECTION OF DIRECTORS", "Election of Directors"),
    ("Election of Directors 7 Stock Ownership Guidelines", None, "Election of Directors 7 Stock Ownership Guidelines"),
    ("The Reverse Split Proposal The affirmative vote of at least a majority of the votes", None,
     "The Reverse Split Proposal"),
    ("Election of Nine Director Nominees See pages 17 to 26 ✓ FOR Each Director Nominee", None,
     "Election of Nine Director Nominees"),
    ("ELECTION OF DIRECTORS (ITEM NO. 1 ON THE PROXY CARD)", None, "ELECTION OF DIRECTORS"),
    ("- ADVISORY VOTE ON EXECUTIVE COMPENSATION", None, "ADVISORY VOTE ON EXECUTIVE COMPENSATION"),
])
def test_what_follows_a_title_in_the_page_leaves_it(title, body, served):
    assert governance._without_overflow(title, body) == served


@pytest.mark.parametrize("title", [
    "Approval of 2022 Omnibus Stock and Performance Incentive Plan of Phillips 66",
    "Establish a Scope 3 Target and Reduce Hydrocarbon Sales", "Election of 13 Directors",
    "Approval of the Amendment of the Articles to Adopt a Majority of Votes Cast Standard",
    "Extension of the Commitment Period for Each Stockholder until December 31, 2028",
    "APPROVAL OF A MODIFIED “MANAGER-OF-MANAGERS” STRUCTURE FOR THE PORTFOLIOS",
    "Approval of the Compensation of the Named Executive Officers (“Say-on-Pay”)",
    "Stockholder Proposal to Elect by Majority Vote For All Director Nominees",
    "RATIFICATION OF THE AUDITORS FOR THE FISCAL YEAR ENDING DECEMBER 31,",
])
def test_a_title_that_does_not_overflow_stays(title):
    assert governance._without_overflow(title, "Election of") == title


def test_tetra_never_continues_a_title_with_the_next_column():
    """D212-13 : « Advisory Vote to Approve Executive AUDIT COMMITTEE REPORT »."""
    gap = " " * 40
    text = (f"\n  Proposal No. 1: Election of Directors{gap}10{gap}Communications with Directors    35\n"
            f"  Proposal No. 2: Advisory Vote to Approve Executive{gap}AUDIT COMMITTEE REPORT{gap}39\n"
            f"  Compensation{gap}18{gap}Fees Paid    40\n"
            f"  Proposal No. 3: Ratification of Amendment No. 1 to{gap}II.{gap}Compensation Philosophy    46\n"
            "  our Tax Benefits Preservation Plan\n" + _FILL
            + "\nPROPOSAL NO. 1 - ELECTION OF DIRECTORS\n\n" + _FILL
            + "\nPROPOSAL NO. 2 - ADVISORY VOTE TO APPROVE EXECUTIVE COMPENSATION\n\n" + _FILL
            + "\nPROPOSAL NO. 3 - APPROVE AMENDMENT NO. 1 TO TAX BENEFITS PRESERVATION PLAN\n\n" + _FILL)
    assert {n: title for n, (title, _) in _in_digits(text).items()} == {
        1: "Election of Directors", 2: "ADVISORY VOTE TO APPROVE EXECUTIVE COMPENSATION",
        3: "APPROVE AMENDMENT NO. 1 TO TAX BENEFITS PRESERVATION PLAN"}


@pytest.mark.parametrize(("line", "body", "served"), [
    ("Extension Amendment Proposal      FOR AGAINST ABSTAIN", None, "Extension Amendment Proposal"),
    # Le titre du corps est la même ligne du bulletin.
    ("Extension Amendment Proposal      FOR AGAINST ABSTAIN",
     "Extension Amendment Proposal FOR AGAINST ABSTAIN", "Extension Amendment Proposal"),
    ("Approval of the Tax Benefits      Other Matters", "Approval of the Tax Benefits Preservation Plan",
     "Approval of the Tax Benefits Preservation Plan"),
    # Coupé sans titre du corps : rien d'inventé.
    ("Advisory Vote on the Frequency of      Page 39", None, None),
    ("Advisory Vote to Approve      28 Voting Information", None, None),
    ("Approval of Certain Additional Non-      COMPENSATION RISK",
     "Approval of Certain Additional, Non-Substantive Amendments", "Approval of Certain Additional, Non-Substantive Amendments"),
    ("(All Funds)      Election of Board Members", None, None),
    ("Election      Page", "Election Page FOR EACH NOMINEE", None),
    ("Election of Directors and Trustees", None, None),
])
def test_the_first_column_is_the_title(line, body, served):
    assert governance._first_column(f"\n{line}\n", " ".join(line.split()), body) == served


def test_a_title_written_once_in_one_go_is_whole():
    text = "\nElection of Directors      and Trustees\n\nElection of Directors and Trustees\n"
    assert governance._first_column(text, "Election of Directors and Trustees", None) is None


def test_a_title_beside_the_advice_of_the_board_is_read():
    """D212-14, Mastercard : la n° 2 sortait sans intitulé, la n° 4 manquait."""
    gap = " " * 6
    said = f"{gap}The Board unanimously recommends that stockholders vote"
    text = (f"\n  Our Way{gap}Proposal 1: Election of directors{gap}Committee members{gap}"
            "Proposal 2: Advisory approval of our executive compensation\n"
            f"  Proposal 3: Ratification of the appointment of the auditors for 2026{gap}"
            f"Proposal 4: Consideration of a stockholder proposal regarding written consent\n" + _FILL
            + f"\n  Proposal 1: Election of directors{said} FOR each nominee to serve as director.\n" + _FILL
            + f"\n  Proposal 2: Advisory approval of our executive compensation{said} FOR the advisory"
            " approval of our executive compensation.\n" + _FILL
            + f"\n  Proposal 3: Ratification of the appointment of the auditors for 2026{said} FOR"
            " ratification of the appointment.\n" + _FILL
            + f"\n  Proposal 4: Consideration of a stockholder proposal regarding written consent{said}"
            " AGAINST this proposal.\n" + _FILL)
    assert {n: tuple(row) for n, row in _in_digits(text).items()} == {
        1: ("Election of directors", "FOR"),
        2: ("Advisory approval of our executive compensation", "FOR"),
        3: ("Ratification of the appointment of the auditors for 2026", "FOR"),
        4: ("Consideration of a stockholder proposal regarding written consent", "AGAINST")}


@pytest.mark.parametrize("line", [
    "Proposal 2: Approval of the      Our Board recommends a vote FOR",  # coupé
    "Proposal 2: Why you should vote      The Board recommends a vote FOR",  # aucun sujet
    "Proposal 2: Approval of the Plan The Board recommends a vote FOR",  # pas de colonne
    "Proposals 2 and 3: Approval of the Plans      The Board recommends a vote FOR",
])
def test_only_a_whole_title_is_read_beside_the_advice(line):
    assert governance._titles_beside_advice(f"\n{line}\n", str) == {}


def test_a_title_cut_after_its_first_word_is_read_in_a_list():
    """AFL-CIO : la n° 2 manquait entre la 1 et la 3, sans que rien ne le dise."""
    text = ("\nPROPOSAL I: TO ELECT THE CHAIR\n(Discussed under Proposal II)\n\nPROPOSAL II: TO\n"
            "ELECT FIVE CLASS I UNION TRUSTEES\n" + _FILL + "PROPOSAL III: TO RATIFY THE AUDITORS\n"
            + _FILL)
    assert [t for t, _ in _in_digits(text).values()] == [
        "TO ELECT THE CHAIR", "TO ELECT FIVE CLASS I UNION TRUSTEES", "TO RATIFY THE AUDITORS"]


def test_the_board_names_its_proposals_in_roman_figures():
    """NWFL : « FOR Proposals I, II and III » ; le « I » d'une phrase reste un pronom."""
    text = ("\nPROPOSAL I\nELECTION OF DIRECTORS" + _FILL + "PROPOSAL II\nRATIFICATION OF AUDITORS"
            + _FILL + "PROPOSAL III\nADVISORY VOTE ON COMPENSATION" + _FILL +
            "The Board recommends a vote FOR Proposals I and II and AGAINST Proposal III.\n")
    assert [advice for _, advice in _in_digits(text).values()] == ["FOR", "FOR", "AGAINST"]


@pytest.mark.parametrize("text", [
    "\nProposal 1: Election\nPROPOSAL I: A\nPROPOSAL II: B\n",  # déjà numérotée en chiffres
    "\nPROPOSAL I\nELECTION OF DIRECTORS\nthe proposal I made\n",  # « II » n'est titré nulle part
    "\nvote for Proposals X – X and for every X YEARS on Proposal X.\n",
    "\nProposal Number      Proposal Description\n1   Election\n",
])
def test_figures_that_number_no_proposal_are_left_alone(text):
    assert governance._in_digits(text) == text


def test_the_template_of_a_proxy_card_is_not_a_tenth_proposal():
    """GLBZ : « FOR Proposals X – X » d'un bulletin jamais rempli donnait une n° 10."""
    head = "\nPROPOSAL I: A\nPROPOSAL II: B\n"
    card = "vote FOR Proposals X – X and for every X YEARS on Proposal X.\n"
    assert governance._in_digits(head + card) == "\nPROPOSAL 1: A\nPROPOSAL 2: B\n" + card
    ten = governance._in_digits(head + "PROPOSAL X: J\nvote FOR Proposal X.\n")
    assert ten.endswith("PROPOSAL 10: J\nvote FOR Proposal 10.\n")


def test_only_the_word_of_the_titles_is_put_in_digits():
    text = "\nPROPOSAL I: A\nPROPOSAL II: B\nItem V of the report, Class II directors\n"
    assert governance._in_digits(text) == (
        "\nPROPOSAL 1: A\nPROPOSAL 2: B\nItem V of the report, Class II directors\n")


def test_a_list_with_a_hole_is_refused_when_nothing_was_served():
    text = ("\nPROPOSAL ONE\n\nELECTION OF DIRECTORS" + _FILL +
            "PROPOSAL THREE\n\nADVISORY VOTE ON COMPENSATION\n"
            "The Board recommends a vote FOR Proposal Three.\n")
    assert _every_proposal(text) == {}


def test_an_item_of_the_annual_report_is_not_a_proposal():
    """ALGN, RBLX, APH servaient la rubrique 7 du rapport annuel comme une résolution."""
    text = ("\nProposal 1: Election of Directors of the Company\n" + _FILL +
            "Proposal 2: Ratification of Independent Auditors\n" + _FILL +
            "See Part II, Item 7, Management’s Discussion and Analysis of Financial Condition\n")
    assert list(_every_proposal(text)) == [1, 2]


def test_a_real_proposal_after_a_hole_stays():
    """SITE Centers : la 3 n'est pas lisible, la 4 est vraie."""
    text = ("\nProposal 1: Election of Directors of the Company\n" + _FILL +
            "Proposal 2: Ratification of Independent Auditors\n" + _FILL +
            "Proposal 4: Approval of the Equity Incentive Plan\n")
    assert list(_every_proposal(text)) == [1, 2, 4]


def test_a_cut_title_is_completed_and_a_whole_one_is_left_alone():
    text = ("\nProposal 1: Election of five directors for one year\n" + _FILL +
            "Proposal 2: Ratification of Appointment of\nIndependent Auditors\n" + _FILL)
    assert _every_proposal(text) == {
        1: "Election of five directors for one year",
        2: "Ratification of Appointment of Independent Auditors"}


def test_the_neighbour_of_a_page_number_is_not_a_title():
    """FIBK, sommaire en deux colonnes : la 3 recevait « Non-GAAP Financial Measures »."""
    text = ("\nProposal One ....... 9 48\nProposal Two ....... 44 A-1\n\n"
            "Non-GAAP Financial Measures\n" + _FILL +
            "Proposal One\n\nElection of Directors" + _FILL +
            "Proposal Two\n\nAdvisory Resolution on Executive\n\nCompensation" + _FILL)
    assert _every_proposal(text) == {
        1: "Election of Directors", 2: "Advisory Resolution on Executive Compensation"}


def test_item_no_is_a_proposal_and_a_plain_item_needs_an_advice():
    """IMAX écrit « Item No. 2 ». « Item Two » sans avis peut être une rubrique : liste refusée."""
    body = "\n{} - ELECTION OF DIRECTORS" + _FILL + "{} - APPOINTMENT OF AUDITORS" + _FILL
    assert list(_every_proposal(body.format("Item No. 1", "Item No. 2"))) == [1, 2]
    plain = body.format("Item One", "Item Two") + "\nThe Board recommends a vote FOR Item {}.\n"
    assert _every_proposal(plain.format("One")) == {}
    assert list(_every_proposal(plain.format("1 and 2"))) == [1, 2]


def test_a_condition_on_another_proposal_stays_in_the_title():
    """Permian : « IF PROPOSAL 1 IS APPROVED » finit l'intitulé."""
    title = "ELECTION OF ELEVEN DIRECTORS, IF PROPOSAL 1 IS APPROVED"
    text = ("\nProposal 1: Approval of the Declassification\n" + _FILL +
            f"Proposal 2: {title}\n" + _FILL + "Proposal 2\n\nElection of Directors" + _FILL)
    assert _every_proposal(text)[2] == title


_NON_VOTE = ("Abstentions will have no effect on Proposal 1. Broker non-votes occur when a "
             "nominee holding shares for a beneficial owner does not vote.\n\n")


def test_a_sentence_of_the_instructions_gives_way_to_the_title():
    """D212-4, MPWR n° 1 (`docs/phase0/intitules-phrases.md`)."""
    assert _every_proposal(_NON_VOTE + "PROPOSAL ONE\n\nELECTION OF DIRECTORS" + _FILL) == {
        1: "ELECTION OF DIRECTORS"}


def test_a_title_written_before_its_number_is_read():
    """PRK : « ELECTION OF DIRECTORS (Proposal 1) »."""
    assert _every_proposal(_NON_VOTE + "ELECTION OF DIRECTORS (Proposal 1)" + _FILL) == {
        1: "ELECTION OF DIRECTORS"}


def test_every_number_written_after_its_title_is_read():
    """D212-6, CHDN (`docs/phase0/numero-apres-titre.md`) : une résolution servie sur trois."""
    text = _FILL.join(("", "Election of Directors (Proposal No. 1)",
                       "PROPOSAL TO RATIFY THE APPOINTMENT OF AUDITORS (Proposal No. 2)",
                       "Advisory Vote to Approve Executive Compensation (Proposal No. 3)", ""))
    assert _every_proposal(text) == {
        1: "Election of Directors", 2: "PROPOSAL TO RATIFY THE APPOINTMENT OF AUDITORS",
        3: "Advisory Vote to Approve Executive Compensation"}


@pytest.mark.parametrize("above, title", [
    ("52\n\n\nRATIFICATION OF INDEPENDENT REGISTERED PUBLIC\nACCOUNTING FIRM",  # AMSC
     "RATIFICATION OF INDEPENDENT REGISTERED PUBLIC ACCOUNTING FIRM"),
    ("AMENDMENTS TO THE AMENDED AND RESTATED\n\n2007 DIRECTOR STOCK PLAN",
     "AMENDMENTS TO THE AMENDED AND RESTATED 2007 DIRECTOR STOCK PLAN"),
    ("EACH OF THE NOMINEES.\n\nRatification of Appointment of\n\nIndependent Public Accountants",
     "Ratification of Appointment of Independent Public Accountants"),  # IDCC
    ("PROPOSALS TO BE VOTED ON\n\nElection of Directors", "Election of Directors"),
    ("AMENDMENTS TO OUR CERTIFICATE TO 1\n\nDECLASSIFY THE BOARD OF DIRECTORS",  # BW : la page
     "AMENDMENTS TO OUR CERTIFICATE TO DECLASSIFY THE BOARD OF DIRECTORS"),
])
def test_the_title_may_sit_on_the_lines_above_its_number(above, title):
    assert _every_proposal(_FILL + above + "\n\n(Proposal 1)" + _FILL) == {1: title}


def test_a_reference_at_the_end_of_a_sentence_is_not_a_title():
    text = _FILL + "The Board asks for your vote on the election of directors (Proposal 1)" + _FILL
    assert _every_proposal(text) == {}


def test_nothing_is_served_when_one_title_above_its_number_is_unread():
    text = _FILL + "ELECTION OF DIRECTORS (Proposal 1)" + _FILL + "─────\n(Proposal 2)" + _FILL
    assert _every_proposal(text) == {}


def test_the_board_is_quoted_under_a_title_followed_by_its_number():
    text = ("ELECTION OF DIRECTORS\n\n(Proposal 1)\n\nThe Board recommends a vote FOR each "
            "nominee." + _FILL + "STOCKHOLDER PROPOSAL ON POLITICAL SPENDING\n\n(Proposal 2)\n\n"
            "The Board recommends a vote AGAINST this proposal." + _FILL)
    advice = governance.board_advice(text)
    assert {n: {verdict for verdict, _ in said} for n, said in advice.items()} == {
        1: {"FOR"}, 2: {"AGAINST"}}


def test_the_line_of_the_proxy_card_numbers_the_proposal():
    """D212-7, HD et DG (`docs/phase0/numero-du-bulletin.md`) : trois résolutions sur douze."""
    text = _FILL.join((
        "", "ELECTION OF DIRECTORS\n\n(ITEM 1 ON THE PROXY CARD)",
        "RATIFICATION OF THE APPOINTMENT OF KPMG LLP\n\n(ITEM 2 ON THE PROXY CARD)\n\n"
        "The Audit Committee is directly responsible for the appointment",
        "Advisory Vote to Approve Named Executive Officer\n\nCompensation\u2007(ITEM 3 ON THE BALLOT)",
        "The Home Depot 2026 Proxy Statement 33\n\n\nSHAREHOLDER PROPOSAL REGARDING "
        "INDEPENDENT BOARD CHAIR (ITEM 4 ON THE PROXY CARD)", ""))
    assert _every_proposal(text) == {
        1: "ELECTION OF DIRECTORS", 2: "RATIFICATION OF THE APPOINTMENT OF KPMG LLP",
        3: "Advisory Vote to Approve Named Executive Officer Compensation",
        4: "SHAREHOLDER PROPOSAL REGARDING INDEPENDENT BOARD CHAIR"}


def test_the_number_may_touch_the_title_of_a_card_item():
    """Singularity : « PROPOSAL TWORATIFICATION OF … (ITEM 2 ON THE PROXY CARD) »."""
    text = _FILL.join((
        "", "PROPOSAL ONE\n\nELECTION OF ONE CLASS III DIRECTOR (ITEM 1 ON THE PROXY CARD)",
        "PROPOSAL TWORATIFICATION OF THE APPOINTMENT OF AUDIT ALLIANCE LLP(ITEM 2 ON THE PROXY CARD)",
        ""))
    assert _every_proposal(text)[2] == "RATIFICATION OF THE APPOINTMENT OF AUDIT ALLIANCE LLP"


@pytest.mark.parametrize("chosen", ["the option of once every year", "THE OPTION OF “EVERY YEAR”"])
def test_a_chosen_frequency_is_neither_for_nor_against(chosen):
    """TDC, TUSK : le conseil choisit une fréquence, il n'approuve pas une résolution."""
    text = ("Advisory Vote on Frequency of Say-on-Pay Vote\n\n(Item 1 on Proxy Card)\n\nThe Board of "
            f"Directors recommends that you vote FOR {chosen} as the preferred frequency." + _FILL)
    assert governance.board_advice(text) == {}


@pytest.mark.parametrize("said", [
    "FOR this resolution",  # PBF
    "for a three-year interval between the say-on-pay votes",  # TriSalus
    "FOR ANNUAL submission of the vote on compensation",  # NovaGold
])
def test_the_vote_on_a_frequency_gets_no_verdict(said):
    """D212-8 (`docs/phase0/vote-de-frequence.md`) : 36 « pour » faux sur 118 votes."""
    text = ("Proposal 1: Advisory vote to approve executive compensation.\n"
            "The Board recommends that you vote FOR this proposal.\n" + "x " * 200 +
            "\nProposal 2: Advisory vote on the frequency of future votes on compensation.\n"
            f"The Board recommends that you vote {said}.\n")
    assert _board_sentence(text) == {1: "FOR", 2: None}


@pytest.mark.parametrize("said", [
    "The Audit Committee and the Board of Directors recommend that the shareholders of Park vote FOR",  # PRK
    "The Board unanimously recommends that the stockholders vote “FOR”",
    "The Board of Directors recommends voting “FOR”",
    "Our Board of Trustees recommends a vote “ FOR ”",
    "The Board of Directors recommends a vote \x93FOR\x94",
    "The Board has approved the plan, declared it advisable and recommends that you vote or give "
    "instruction to vote “FOR”",
    "WE RECOMMEND THAT YOU VOTE “FOR”",  # HD
])
def test_the_board_recommends_in_many_wordings(said):
    """D212-9 (`docs/phase0/avis-tournures.md`) : l'avis sortait vide."""
    text = f"Proposal 1: Ratification of the appointment of KPMG LLP.\n{said} this proposal.\n"
    assert _board_sentence(text) == {1: "FOR"}


@pytest.mark.parametrize("said", [
    "Our Compensation Committee recommends that the stockholders vote FOR",
    "The Audit Committee of the Board of Directors recommends voting FOR",
    "The Board did not meet. Glass Lewis recommends that the stockholders vote FOR",
    "Why does the Board of Directors not recommend voting FOR",
    "The Trustees considered whether to recommend that shareholders vote FOR",
])
def test_whoever_is_not_the_board_recommends_nothing(said):
    text = f"Proposal 1: Ratification of the appointment of KPMG LLP.\n{said} this proposal.\n"
    assert _board_sentence(text) == {1: None}


@pytest.mark.parametrize("said", [
    "The Board of Directors recommends a vote to approve the appointment of KPMG LLP",  # PTOS
    "The Board unanimously recommends that stockholders ratify the appointment of KPMG LLP",
    "OUR BOARD UNANIMOUSLY RECOMMENDS A VOTE IN FAVOR OF THE RATIFICATION",
    "The Trustees recommend that you vote in favor of this proposal",
    "The Board of Directors recommends a vote in favor of Proposal No. 1",
])
def test_the_board_recommends_to_approve(said):
    """D212-12 (`docs/phase0/avis-approuver.md`) : aucun « FOR » écrit, l'avis sortait vide."""
    text = f"Proposal 1: Ratification of the appointment of KPMG LLP.\n{said}.\n"
    assert _board_sentence(text) == {1: "FOR"}


@pytest.mark.parametrize("said", [
    "The Board recommends that stockholders approve the 2026 Equity Incentive Plan",  # un rappel
    "The Audit Committee recommends that stockholders ratify the appointment of KPMG LLP",
    "The Board must recommend that stockholders vote in favor of this proposal",
    "a statement to the effect that the Board recommends a vote to approve this proposal",
    "The Board recommends a vote to approve or disapprove this proposal",
    "The Board considers candidates that stockholders recommend for election",
])
def test_what_is_not_an_advice_to_approve(said):
    text = f"Proposal 1: Ratification of the appointment of KPMG LLP.\n{said}.\n"
    assert _board_sentence(text) == {1: None}


def test_a_written_verdict_wins_over_an_advice_to_approve():
    text = ("Proposal 1: Stockholder proposal on a report on lobbying.\n"
            "The Board recommends a vote in favor of this proposal. "
            "The Board recommends a vote AGAINST this proposal.\n")
    assert _board_sentence(text) == {1: "AGAINST"}


def test_a_frequency_in_favor_of_one_year_is_not_an_approval():
    """PEN : « A VOTE IN FAVOR OF ONE YEAR ON PROPOSAL NO. 4 »."""
    text = ("Proposal 1: Advisory vote on executive compensation.\n"
            "The Board recommends a vote in favor of one year on Proposal No. 1.\n")
    assert _board_sentence(text) == {1: None}


def test_an_annual_vote_is_chosen_not_approved():
    """APLS : « in favor of proposals two and three, and in favor of annual voting for proposal four »."""
    text = ("The Board recommends that you vote in favor of proposals one and two, and in favor of annual "
            "voting for proposal three.\nProposal 1: Election of three directors.\n" + "x " * 200
            + "\nProposal 2: Ratification of the appointment of KPMG LLP.\n" + "x " * 200
            + "\nProposal 3: Advisory vote on executive compensation.\nOur Board recommends that "
            "stockholders vote in favor of conducting the vote on compensation annually.\n")
    assert _board_sentence(text) == {1: "FOR", 2: "FOR", 3: None}


def test_the_advice_on_a_lettered_proposal_is_not_lent_to_the_one_above():
    """CRH 2025 : l'avis de la résolution 11(a) allait à la n° 10, qui amende les mêmes statuts."""
    text = ("Proposal 1: Approval of Amendments to the Articles on Advance Notice.\n" + "x " * 200
            + "\nProposal 2(a) - Approval of Amendments to the Articles on Plurality Voting\n\n"
            "The Board recommends that shareholders approve the amendment to the Articles.\n")
    assert _board_sentence(text)[1] is None


def test_a_nomination_is_not_a_vote():
    """PTSI : « a person it recommends for nomination as a director »."""
    text = ("Proposal 1: Election of five directors to serve one year.\n"
            "The Board has no minimum criteria for a person it recommends for nomination.\n")
    assert _board_sentence(text) == {1: None}


def test_the_advice_on_the_auditor_is_not_lent_to_a_holder_proposal():
    """ABBV 2026 : « pour » servi sur la proposition d'un actionnaire, seul titre numéroté."""
    text = ("Proposal 1: Stockholder Proposal on Independent Board Chair.\n"
            "The Board therefore recommends you vote “FOR” ratification of the independent auditor.\n")
    assert _board_sentence(text) == {1: None}


@pytest.mark.parametrize("named, numbers", [
    ("proposals 2 and 3: shareholder proposals", {2, 3}), ("proposal 2", {2})])
def test_the_names_of_the_proposals_may_start_the_next_line(named, numbers):
    """LUV : « a vote “AGAINST” », puis « proposals 5 and 6 » à la ligne ; CBOE au singulier."""
    text = ("Proposal 1: Ratification of the selection of independent auditors.\n"
            f"The Board recommends a vote “AGAINST”\n{named}.\n")
    assert governance.board_advice(text).keys() == numbers


def test_a_blank_line_may_cut_the_sentence_of_the_board():
    text = ("Proposal 1: Ratification of the appointment of KPMG LLP.\n"
            "The Board of Directors unanimously\n\nrecommends that shareholders vote FOR Proposal 1.\n")
    assert _board_sentence(text) == {1: "FOR"}


def test_the_holder_who_recommends_its_own_proposal_is_not_the_board():
    text = ("Proposal 1: Stockholder proposal on a report on lobbying.\n"
            "We recommend that you vote FOR this proposal.\n")
    assert _board_sentence(text) == {1: None}
    assert _board_sentence(text + "The Board recommends voting AGAINST this proposal.\n") == {
        1: "AGAINST"}


def test_a_shareholder_proposal_on_a_frequency_keeps_its_verdict():
    text = ("Proposal 1: Stockholder proposal on the frequency of lobbying reports.\n"
            "The Board recommends that you vote AGAINST this proposal.\n")
    assert _board_sentence(text) == {1: "AGAINST"}


def test_the_argument_of_the_board_is_not_the_title_of_a_card_item():
    """DG 2026 : « Proposal 1 Incorrectly Posits That… », sous la résolution."""
    text = (_FILL + "SHAREHOLDER PROPOSAL: Report on Feasibility of Adopting\n\nComprehensive Human "
            "Rights Policy (ITEM 1 ON THE BALLOT)" + _FILL + "Proposal 1 Incorrectly Posits That We "
            "Do Not Already Have Comprehensive Human Rights Policies.\n" + _FILL)
    assert governance._proposal_titles(text, str)[0] == {
        1: "SHAREHOLDER PROPOSAL: Report on Feasibility of Adopting Comprehensive Human Rights Policy"}


def test_a_title_in_small_letters_above_its_card_number_is_read():
    """CVX : six résolutions servies sans intitulé."""
    text = _FILL.join((
        "", "election of directors\n\n(item 1 on the proxy card)",
        "board proposal to ratify\n\nPricewaterhouseCoopers LLP as the independent registered public"
        "\n\naccounting firm for 2026\n\n(Item 2 on the proxy card)",
        "stockholder proposal\n\nregarding independent chair\n\n(item 3 on the proxy card)", ""))
    assert _every_proposal(text) == {
        1: "election of directors",
        2: "board proposal to ratify PricewaterhouseCoopers LLP as the independent registered public "
           "accounting firm for 2026",
        3: "stockholder proposal regarding independent chair"}


def test_a_card_that_numbers_otherwise_is_never_read():
    """FITB : « Company Proposal 1 » est la deuxième ligne du bulletin."""
    text = _FILL.join((
        "", "Election of Directors (Item 1 on Proxy Card)",
        "Company Proposal 1: Ratification of the Audit Firm (Item 2 on Proxy Card)", ""))
    assert governance._titles_before_number(text) == []


def test_the_opening_list_names_the_proposal():
    """IESC : la liste d'ouverture dit le sujet, en phrase. SLDB : tiret cp1252 non décodé."""
    for sep in (": ", "\x97"):
        text = _NON_VOTE + f"• Proposal 1{sep}The election of eight directors;" + _FILL
        assert _every_proposal(text) == {1: "The election of eight directors"}


@pytest.mark.parametrize("line", [
    "How do I change or revoke my proxy?",  # POSH
    "Please mark votes as indicated in this example",  # VCKA
    "Proposal 2: Ratification of Independent Auditors",  # INFN : le texte d'une autre
    "─" * 60,
])
def test_a_line_without_any_subject_is_not_a_title(line):
    assert governance._names_no_subject(line)


def test_an_item_of_the_card_does_not_name_the_proposal_of_the_same_number():
    """FITB : « Proposal 1 » est l'« Item 2 » du bulletin, et son sujet suffit.

    D212-11 : le renvoi au bulletin n'est pas de l'intitulé ; le sujet, gardé ici, ne bouge pas.
    """
    title = "Independent External Audit Firm"
    text = f"\nProposal 1: {title} (Item 2 on Proxy Card)\n" + _FILL + "Election of Directors (Item 1)" + _FILL
    assert _every_proposal(text) == {1: title}
    assert governance._title_elsewhere(text, 1, str) is None


def test_the_parenthesis_that_names_the_proposal_is_served():
    """TDC n° 5 : le sujet n'est écrit que dans la parenthèse."""
    text = ("\nProposal 1 (the approval of the Stock Purchase Plan), the affirmative vote of a "
            "majority is required.\n" + _FILL)
    assert _every_proposal(text) == {1: "the approval of the Stock Purchase Plan"}


def test_without_any_title_the_sentence_is_null_and_the_number_stays():
    import importlib.util

    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    governance.read_every_proposal(h)
    governance.read_board_sentence(h)
    rows, _ = governance.build_proposals(h.extract_voting_proposals(_NON_VOTE + _FILL))
    assert rows == [{"number": "1", "description": None, "proposal_type": None,
                     "board_recommendation": None}]


@pytest.mark.parametrize("title", [
    "Election of directors Majority of votes cast FOR EACH NOMINEE",  # BBWI
    "To elect two directors, each to serve until their successors have been duly elected",
    "If necessary, to adjourn the Meeting to permit further solicitation of proxies",
    "Election of Board Members, under which shareholders are being asked to elect nominees",
    "Ratification of the appointment of auditors for the year ending May 31, 2027",
])
def test_a_title_in_a_sentence_is_left_alone(title):
    assert _every_proposal(f"\nProposal 1: {title}\n" + _FILL) == {1: title}


@pytest.mark.parametrize("line", [
    "The affirmative vote of the holders of a majority of the shares",
    "Election of Directors requires Majority Approval",
    "ELECTION OF DIRECTORS 7 CORPORATE GOVERNANCE 13",
    "Election of Directors 21 Proposal Two Amendment of the Plan",
    "Table of Contents and Definitions",
    "The Board Recommends This Proposal",
])
def test_a_sentence_or_a_contents_line_is_not_a_title(line):
    assert not governance._is_title(line)


def test_fetch_governance_sync_reads_every_proposal_before_the_advice(monkeypatch):
    seen: list[str] = []
    for step in ("read_every_proposal", "read_board_sentence"):
        monkeypatch.setattr(governance, step, lambda _, step=step: seen.append(step))
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen == ["read_every_proposal", "read_board_sentence"]


def test_fetch_governance_sync_reads_the_board_sentence(monkeypatch):
    seen: list[Any] = []
    monkeypatch.setattr(governance, "read_board_sentence", seen.append)
    _patch_edgar(monkeypatch, _Statement())
    _fetch_governance_sync("PODD", dict(SELECTION), _Limiter())
    assert seen


@pytest.fixture
def untitled_extractor():
    """Une copie neuve d'edgartools avec la chaîne de l'application, dans son ordre."""
    import importlib.util
    import inspect
    import re

    spec = importlib.util.find_spec("edgar.proxy.html_extractor")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    source = inspect.getsource(_fetch_governance_sync)
    for step in re.findall(r"governance\.(\w+)\(html_extractor\)", source):
        getattr(governance, step)(h)
    governance.read_untitled_tables(h)  # rejouer ne change rien
    return h


def _pay_page(header, *rows, title="Summary Compensation Table"):
    import lxml.html

    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>"
                   for row in (*header, *rows))
    return lxml.html.fromstring(
        "<html><body><div>See the Summary Compensation Table on page 69.</div>"
        f"{'<table></table>' * 10}<div>{title}</div><table>{body}</table></body></html>")


_PLAIN = ["Name and Principal Position", "Year", "Salary ($)", "Bonus ($)", "Total ($)"]


def test_published_subtotals_are_one_incentive_column(untitled_extractor):
    """D203, PEP : deux sous-totaux et leur total ; le total publié est lu, rien n'est sommé."""
    header = [
        ["", "", "", "", "Non-Equity Incentive Plan Compensation ($)", "", "", ""],
        ["Name and Principal Position", "Year", "Salary ($)", "Stock Awards ($)",
         "Subtotalfor Annual Payouts ($)", "Subtotalfor Long-Term Payouts ($)",
         "Total forAnnual and Long-Term Payouts ($)", "Total ($)"],
    ]
    rows = [["Ann Lee Chief Executive Officer", "2025", "1,000,000", "2,000,000",
             "300,000", "200,000", "500,000", "3,500,000"],
            ["Bo Ray Chief Financial Officer", "2025", "500,000", "600,000",
             "100,000", "—", "100,000", "1,200,000"]]
    found = untitled_extractor.extract_summary_compensation(_pay_page(header, *rows))
    assert [(e.name, e.stock_awards, e.non_equity_incentive, e.total) for e in found] == [
        ("Ann Lee", 2000000, 500000, 3500000), ("Bo Ray", 600000, 100000, 1200000)]


@pytest.mark.parametrize("header", [
    ["NAME", "", "SALARY", "BONUS", "TOTAL"],  # KEX
    ["", "Fiscal", "Salary", "Bonus", "Total"],  # PBH
    ["", "Year", "Salary ($)", "Bonus ($)", "Total ($)"],  # SRI
])
def test_a_column_without_its_title_is_found_by_what_it_holds(untitled_extractor, header):
    rows = [["Ann Lee", "2026", "100,000", "2,000", "102,000"],
            ["", "2025", "90,000", "1,000", "91,000"]]
    found = untitled_extractor.extract_summary_compensation(_pay_page([header], *rows))
    assert [(e.name, e.year, e.salary, e.bonus, e.total) for e in found] == [
        ("Ann Lee", 2026, 100000, 2000, 102000), ("Ann Lee", 2025, 90000, 1000, 91000)]


_IN_NAME = ["Name,Principal Position andYear", "Salary ($)", "Bonus ($)", "Total ($)"]
_TWO_PEOPLE = [("Ann Lee", 2025, 100000, 2000, 102000), ("Ann Lee", 2024, 90000, 1000, 91000),
               ("Bo Ray", 2025, 80000, None, 80000)]


def _year_in_name(*names):
    """HD : le nom seul sur sa ligne, puis l'exercice dans la même colonne."""
    ann, bo = names
    return [*[[n, "", "", ""] for n in ann], ["2025", "100,000", "2,000", "102,000"],
            ["2024", "90,000", "1,000", "91,000"],
            *[[n, "", "", ""] for n in bo], ["2025", "80,000", "—", "80,000"]]


@pytest.mark.parametrize("names", [
    (["Ann LeeChair and Chief Executive Officer"], ["Bo Ray, Chief Financial Officer"]),  # HD, IBM
    (["Ann Lee", "Founder and Senior Chairman"], ["Bo Ray", "Chief Financial Officer"]),  # EVR
])
def test_a_year_in_the_name_column_is_read(untitled_extractor, names):
    page = _pay_page([_IN_NAME], *_year_in_name(*names))
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.name, e.year, e.salary, e.bonus, e.total) for e in found] == _TWO_PEOPLE
    assert found[-1].title == "Chief Financial Officer"


def test_a_year_title_under_the_name_title_is_read(untitled_extractor):
    """LMT, NGS : « Year » et les exercices antérieurs glissent en première case."""
    header = [["Name and Principal Position", "", "", "", "Salary", "", "Bonus", "", "Total"],
              ["Year", "", "($)", "", "($)"]]
    rows = [["Ann Lee Chief Executive Officer", "", "2025", "", "100,000", "", "2,000", "", "102,000"],
            ["2024", "", "90,000", "", "1,000", "", "91,000"],
            ["Bo Ray Chief Financial Officer", "", "2025", "", "80,000", "", "—", "", "80,000"]]
    found = untitled_extractor.extract_summary_compensation(_pay_page(header, *rows))
    assert [(e.name, e.year, e.salary, e.bonus, e.total) for e in found] == _TWO_PEOPLE


@pytest.mark.parametrize("rows", [
    _year_in_name(["Ann Lee"], []),  # un exercice déjà servi revient : un nom manque
    _year_in_name([], ["Bo Ray"]),  # aucun nom devant le premier exercice
    # une section, puis un nom : sans la garde, la paie de Bo Ray va à Ann Lee
    _year_in_name(["Ann Lee"], ["Former Officers", "Bo Ray"]),
])
def test_a_year_without_its_person_is_refused(untitled_extractor, rows):
    assert not untitled_extractor.extract_summary_compensation(_pay_page([_IN_NAME], *rows))


def test_columns_of_one_regulation_letter_are_one(untitled_extractor):
    """IBM : retraite, retenue et intérêts portent tous « (h) », et leur total les compte."""
    header = ["Name and principal position(a)Year(b)", "Salary($)(c)", "Change in retention plan value($)(h)",
              "Change in pension value($)(h)", "Nonqualified deferred compensation earnings($)(h)", "Total($)(j)"]
    rows = [["A. Lee, Chairman and CEO", "", "", "", "", ""],
            ["2025", "$1,500,000", "N/A", "$42,970", "$0", "$1,542,970"],
            ["2024", "1,400,000", "3,543", "37,946", "0", "1,441,489"]]
    found = untitled_extractor.extract_summary_compensation(_pay_page([header], *rows))
    assert [(e.name, e.year, e.salary, e.pension_change, e.total) for e in found] == [
        ("A. Lee", 2025, 1500000, 42970, 1542970), ("A. Lee", 2024, 1400000, 41489, 1441489)]


_OTHER_TITLES = [
    "Summary Executive Compensation Table",  # RPAY
    "The following summary compensation table sets forth information about our NEOs",  # PATK
    "2025 Summary compensation table and related narrative",  # IBM
]


@pytest.mark.parametrize("title", _OTHER_TITLES)
def test_another_wording_of_the_title_is_read(untitled_extractor, title):
    page = _pay_page([_PLAIN], _ANN_2026, title=title)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.name, e.total) for e in found] == [("Ann Lee", 102000)]


@pytest.mark.parametrize("row", [
    ["Ann Lee", "2026", "100,000", "2,000", "999,000"],  # ne tombe pas sur son total
    ["Vitas", "2026", "100,000", "2,000", "102,000"],  # CHE : une filiale, pas une personne
])
def test_an_untitled_table_is_served_whole_or_not_at_all(untitled_extractor, row):
    page = _pay_page([["", "Fiscal", "Salary", "Bonus", "Total"]],
                     ["Bo Ray", "2026", "90,000", "1,000", "91,000"], row)
    assert not untitled_extractor.extract_summary_compensation(page)


def test_untitled_tables_are_only_read_when_nothing_is_served(monkeypatch):
    served = [SimpleNamespace(name="Ann Lee")]
    extractor = SimpleNamespace(_find_section_table=None, _extract_table_grid=None,
                                extract_summary_compensation=lambda tree: served)
    monkeypatch.setattr(governance, "_titled_grids",
                        lambda *a, **k: pytest.fail("relu alors qu'il est servi"))
    governance.read_untitled_tables(extractor)
    assert extractor.extract_summary_compensation(object()) is served


def _slid(shift, *cells):
    """Une ligne dont chaque valeur est trois cases apres la precedente, glissee d'un bloc."""
    row = [""] * 16
    for i, cell in enumerate(cells):
        row[3 + 3 * i + shift] = cell
    return row


_WIDE = [c for title in ["Name", "Year", "Salary ($)", "Bonus ($)", "Total ($)"]
         for c in (title, "", "")]


def test_a_row_sliding_with_its_year_is_read_under_its_header(untitled_extractor):
    """D203-2, CWT : la premiere ligne glisse a droite, les suivantes a gauche."""
    first = _slid(2, "2025", "100,000", "2,000", "102,000")
    first[0] = "Ann Lee"
    rows = [first, _slid(-2, "2024", "90,000", "1,000", "91,000"),
            _slid(-2, "2023", "80,000", "—", "80,000")]
    found = untitled_extractor.extract_summary_compensation(_pay_page([_WIDE], *rows))
    assert [(e.name, e.year, e.salary, e.bonus, e.total) for e in found] == [
        ("Ann Lee", 2025, 100000, 2000, 102000), ("Ann Lee", 2024, 90000, 1000, 91000),
        ("Ann Lee", 2023, 80000, None, 80000)]


def test_a_row_already_under_its_year_does_not_move():
    grid = [_WIDE, ["Ann Lee", "", "", "2025", "", "", "100,000"],
            ["", "note", "2024", "", "", "", "90,000"]]
    placed = governance._rows_under_year(grid)
    assert placed[:2] == grid[:2]
    assert placed[2][:4] == ["", "note", "", "2024"]
    assert governance._rows_under_year([["Name"], ["Ann Lee", "2025"]]) == [["Name"], ["Ann Lee", "2025"]]


def test_a_missing_salary_is_read_when_the_row_then_ties(untitled_extractor):
    """CHDN, IT : « BaseSalary » en un mot ; le tableau sortait sans salaire."""
    header = ["Name and Principal Position", "Year", "BaseSalary($)", "Bonus ($)",
              "All Other Compensation ($)", "Total ($)"]
    page = _pay_page([header], ["Ann Lee", "2026", "100,000", "2,000", "500", "102,500"],
                     ["Bo Ray", "2026", "90,000", "1,000", "400", "91,400"])
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.name, e.salary, e.bonus, e.total) for e in found] == [
        ("Ann Lee", 100000, 2000, 102500), ("Bo Ray", 90000, 1000, 91400)]


@pytest.mark.parametrize(("title", "column"), [
    ("Years", "year"), ("FiscalYear", "year"), ("FISCALYEAR", "year"),
    ("Year_____(b)", "year"), ("YearEndedMarch 31", "year"), ("Years Ended March 31,", "year"),
    ("BASESALARY ($)", "salary"), ("PaidSalary($)", "salary"),
    ("SalaryPaid ($)", "salary"), ("Salary Paid in Stock ($)", None), ("Salary Payable", None),  # VUZI
    ("Non-QualifiedDeferredCompensationEarnings($)(4)", "pension_change"),
    ("Change inNon-qualifiedDeferredCompensationEarnings(6)", "pension_change"),
    ("Yearly Retainer ($)", None), ("Multi-Year Award ($)", None), ("Change in retention plan value", None),
    ("Deferred Cash Awards($)3", None),
    ("SEC Total($)", "total"), ("Totals ($)", "total"), ("TotalsWithoutPension", None),
    ("Other3($)", "other_compensation"), ("Other($)(5)", "other_compensation"),
    ("Other Equity Awards ($)", None), ("Options ($)", "option_awards"), ("Options (#)", None),
    ("Option/Share Appreciation Right Awards($)(3)", "option_awards"),
    # D203-13, NUTX : « Stock » nu, la note avant « ($) » ; un nombre d'actions n'en est pas.
    ("Stock (8) ($)", "stock_awards"), ("Stock", "stock_awards"), ("Stocks($)(2)", "stock_awards"),
    ("Stock (#)", None), ("Stock Options ($)", None), ("Stock Price ($)", None),
])
def test_near_titles(title, column):
    assert next((c for c, t in governance._NEAR_TITLES if t.match(title)), None) == column


def _years_page(*rows, header=("Name", "Years", "Salary ($)", "Bonus ($)", "Total ($)")):
    """Le tableau suit son titre : loin de lui, D188 exige que chaque ligne tombe juste."""
    import lxml.html

    rows = (header, *rows)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return lxml.html.fromstring(
        f"<html><body><p>Summary Compensation Table</p><table>{body}</table></body></html>")


def test_a_year_of_dashes_does_not_lose_the_table(untitled_extractor):
    """GLOO, FLY : un exercice sans paie est servi vide, les autres restent."""
    found = untitled_extractor.extract_summary_compensation(_years_page(
        ["Ann Lee", "2026", "100,000", "2,000", "102,000"], ["", "2025", "—", "—", "—"]))
    assert [(e.year, e.salary, e.total) for e in found] == [(2026, 100000, 102000), (2025, None, None)]


_TYING = [["Ann Lee" if y == 2026 else "", str(y), "100,000", "2,000", "102,000"]
          for y in range(2026, 2018, -1)]


@pytest.mark.parametrize(("total", "before", "count"), [
    ("101,940", _TYING, 9),  # BARK : l'emetteur additionne mal, huit lignes prouvent les colonnes
    # D203-11 (OFIX) : sept suffisent quand la ligne remplit les cases d'une ligne juste et que
    # chacun de ses montants est servi (`_read_as_published`, D203-4) ; c'est la preuve qu'un
    # tableau deja servi exigeait seule. Sans elle, sept ne suffisent toujours pas (test suivant).
    ("101,940", _TYING[:7], 8),
    # D203-15 : refusé jusque-là (« il manque de l'argent, donc peut-être une colonne », GERN). Relu :
    # GERN imprime toutes ses colonnes, c'est son total qui est trop haut. La garde : test suivant.
    ("150,000", _TYING, 9),
])
def test_a_miscounted_total_among_proven_rows(untitled_extractor, total, before, count):
    page = _years_page(*before, ["Bo Ray", "2026", "100,000", "2,000", total])
    assert len(untitled_extractor.extract_summary_compensation(page) or []) == count


def test_money_missing_under_an_unread_title_refuses_the_table(untitled_extractor):
    """48 000 $ imprimés sous un intitulé inconnu : la colonne non lue, pas l'émetteur."""
    page = _years_page(*([*row[:4], "—", row[4]] for row in _TYING),
                       ["Bo Ray", "2026", "100,000", "2,000", "48,000", "150,000"],
                       header=("Name", "Years", "Salary ($)", "Bonus ($)", "Tax Gross-Ups", "Total ($)"))
    assert not untitled_extractor.extract_summary_compensation(page)


def test_seven_proven_rows_do_not_carry_a_misadded_row_in_other_cells(untitled_extractor):
    """Sans salaire publie, la ligne ne remplit pas les cases des lignes justes : refus."""
    page = _years_page(*_TYING[:7], ["Bo Ray", "2026", "", "2,000", "1,940"])
    assert not untitled_extractor.extract_summary_compensation(page)


def test_a_table_where_a_paid_row_is_not_read_is_refused(untitled_extractor):
    page = _years_page(["Ann Lee", "2026", "100,000", "2,000", "102,000"],
                       ["Bo Ray", "Former", "90,000", "1,000", "91,000"])
    assert not untitled_extractor.extract_summary_compensation(page)


def test_a_tying_table_is_not_read_again(monkeypatch, untitled_extractor):
    monkeypatch.setattr(governance, "_rows_under_year",
                        lambda grid: pytest.fail("relu alors que tout tombe juste"))
    page = _pay_page([_PLAIN], ["Ann Lee", "2026", "100,000", "2,000", "102,000"])
    assert len(untitled_extractor.extract_summary_compensation(page)) == 1


def _named(shift, name, *cells):
    row = _slid(shift, *cells)
    row[0] = name
    return row


def _omitting(*earlier, header=_WIDE):
    """EL : la premiere ligne de chacun est a sa place, les exercices anterieurs glissent a gauche."""
    return _years_page(_named(0, "Ann Lee", "2025", "100,000", "2,000", "102,000"),
                       _named(0, "Bo Ray", "2025", "90,000", "1,000", "91,000"),
                       *[_slid(-3, *cells) for cells in earlier], header=header)


@pytest.mark.parametrize("title", ["Year", "FiscalYear", "Year" + " \n" * 20 + "(b)"])
def test_earlier_years_that_slide_are_served(untitled_extractor, title):
    """D203-4, EL, CAKE, WTFC : seul le dernier exercice sortait, et il tombait juste."""
    header = [title if c == "Year" else c for c in _WIDE]
    page = _omitting(("2024", "80,000", "—", "80,000"), ("2023", "70,000", "500", "70,500"), header=header)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.name, e.year, e.salary, e.bonus, e.total) for e in found] == [
        ("Ann Lee", 2025, 100000, 2000, 102000), ("Bo Ray", 2025, 90000, 1000, 91000),
        ("Bo Ray", 2024, 80000, None, 80000), ("Bo Ray", 2023, 70000, 500, 70500)]


@pytest.mark.parametrize(("bonus", "served"), [
    ("700", True),  # EAF : l'emetteur additionne mal, les cases sont celles des autres lignes
    ("", False),  # une case de moins : rien ne prouve les colonnes
    ("1,575.000", False),  # NEE : montant mal ecrit
])
def test_a_row_its_issuer_miscounts_does_not_lose_the_others(untitled_extractor, bonus, served):
    page = _omitting(("2024", "80,000", "—", "80,000"), ("2023", "70,000", bonus, "99,000"))
    found = {e.year: (e.salary, e.bonus, e.total)
             for e in untitled_extractor.extract_summary_compensation(page) if e.name == "Bo Ray"}
    assert found[2024] == (80000, None, 80000)
    assert found.get(2023) == ((70000, 700, 99000) if served else None)


_CINF = [c for title in ["Name", "Year", "Salary ($)", "Stock Awards ($)", "Option Awards ($)",
                         "All Other Compen-sation ($)", "Total Compen-sation ($)"]
         for c in (title, "", "")]


def _widening(name, *cells):
    """CINF : les deux derniers montants sont un puis deux blocs trop à droite."""
    row = [""] * 27
    row[0] = name
    for i, cell in enumerate(cells):
        row[3 + 3 * i + 3 * max(0, i - len(cells) + 3)] = cell
    return row


_SPRAY = ("2025", "100,000", "20,000", "30,000", "4,000", "154,000")


def test_a_total_below_the_salary_is_read_by_rank(untitled_extractor):
    """D216, CINF : « Autres avantages » était servi comme la paie totale."""
    earlier = ["2024", "", "", "90,000", "", "", "—", "", "", "10,000", "", "", "", "", "",
               "5,000", "", "", "105,000"]
    page = _years_page(_widening("Ann Lee", *_SPRAY), earlier,
                       _widening("Bo Ray", "2025", "80,000", "—", "7,000", "1,000", "88,000"), header=_CINF)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.name, e.year, e.salary, e.stock_awards, e.option_awards, e.other_compensation, e.total)
            for e in found] == [
        ("Ann Lee", 2025, 100000, 20000, 30000, 4000, 154000),
        ("Ann Lee", 2024, 90000, None, 10000, 5000, 105000),
        ("Bo Ray", 2025, 80000, None, 7000, 1000, 88000)]


def test_a_total_whose_last_comma_is_a_point_is_read(untitled_extractor):
    """D216, HY : « $3,484.122 » sous des cases qui font 3 484 122."""
    page = _years_page(["Ann Lee", "2025", "$3,000,000", "$484,122", "$3,484.122"],
                       ["", "2024", "$90,000", "$1,000", "$91,000"], header=_PLAIN)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.year, e.salary, e.bonus, e.total) for e in found] == [
        (2025, 3000000, 484122, 3484122), (2024, 90000, 1000, 91000)]


@pytest.mark.parametrize("row", [
    ["Ann Lee", "2025", "100,000", "—", "10,000"],  # WLKP : une quote-part, publiée ainsi
    ["Ann Lee", "2025", "100,000", "20,000", "20,000"],  # ONMD : l'émetteur oublie le salaire
    ["Ann Lee", "2025", "$3,000,000", "$484,122", "$3,999.122"],  # le point ne se prouve pas
])
def test_a_low_total_that_nothing_proves_wrong_stays_as_published(untitled_extractor, row):
    page = _years_page(row, ["Bo Ray", "2025", "90,000", "1,000", "91,000"], header=_PLAIN)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [e.total for e in found] == [int(row[-1].replace("$", "").replace(",", "").split(".")[0]), 91000]


def test_a_row_with_another_count_of_amounts_is_not_ranked():
    """Un montant sans intitulé, ou une case laissée vide : le rang ne dit plus rien."""
    grid = [_PLAIN, ["Ann Lee", "2025", "1,000", "2,000", "3,000", "6,000"], ["", "2024", "1,000", "1,000"]]
    assert governance._rows_by_rank(grid) == grid
    assert governance._rows_by_rank([["Name"], ["Ann Lee", "2025"]]) == [["Name"], ["Ann Lee", "2025"]]


def test_stock_served_as_a_bonus_is_read_by_rank(untitled_extractor):
    """D216, ASAN : l'exercice antérieur glisse d'un bloc."""
    header = [c for title in ["Name", "Year", "Salary ($)", "Bonus ($)", "Stock Awards ($)", "Total ($)"]
              for c in (title, "", "")]
    rows = [["Ann Lee", "", "", "2025", "", "", "—", "", "", "6,000", "", "", "50,000", "", "", "56,000"],
            ["2024", "", "", "—", "", "", "5,000", "", "", "20,000", "", "", "25,000"]]
    found = untitled_extractor.extract_summary_compensation(_years_page(*rows, header=header))
    assert [(e.year, e.salary, e.bonus, e.stock_awards, e.total) for e in found] == [
        (2025, None, 6000, 50000, 56000), (2024, None, 5000, 20000, 25000)]


def test_a_reading_by_rank_never_undoes_a_tying_row(monkeypatch):
    from types import SimpleNamespace

    def entry(year, **amounts):
        return SimpleNamespace(name="Ann Lee", year=year,
                               **dict.fromkeys(governance._COMPENSATION_COLUMNS) | amounts)

    monkeypatch.setattr(governance, "_proven_table", lambda entries, grids: True)
    right, wrong = entry(2025, salary=5, total=5), entry(2024, salary=9, total=4)
    fixed = entry(2024, salary=4, total=4)
    assert governance._corrects_pay([right, wrong], [right, fixed], [])
    assert not governance._corrects_pay([right, wrong], [entry(2025, bonus=5, total=5), fixed], [])
    assert not governance._corrects_pay([right, wrong], [fixed, entry(2023, salary=4, total=4)], [])
    assert not governance._corrects_pay([right, wrong], [right, wrong, entry(2023)], [])


def test_a_year_of_dashes_does_not_read_the_table_again(monkeypatch, untitled_extractor):
    """KXIN : chaque relecture coûte huit secondes, pour un plafond de dix-huit."""
    monkeypatch.setattr(governance, "_rows_by_rank", lambda grid: pytest.fail("relu sans raison"))
    page = _years_page(["Ann Lee", "2025", "100,000", "2,000", "102,000"],
                       ["", "2024", "—", "—", "—"], header=_PLAIN)
    assert len(untitled_extractor.extract_summary_compensation(page)) == 2


def test_a_tying_table_is_not_read_by_rank(monkeypatch, untitled_extractor):
    monkeypatch.setattr(governance, "_rows_by_rank", lambda grid: pytest.fail("relu sans raison"))
    page = _years_page(["Ann Lee", "2025", "100,000", "2,000", "102,000"],
                       ["", "2024", "90,000", "1,000", "91,000"], header=_PLAIN)
    assert len(untitled_extractor.extract_summary_compensation(page)) == 2


def test_a_published_amount_left_unread_refuses_the_row():
    """CERT : les actions ne sont pas lues ; servir la ligne les cacherait."""
    from types import SimpleNamespace

    def entry(year, **amounts):
        return SimpleNamespace(year=year, **dict.fromkeys(governance._COMPENSATION_COLUMNS) | amounts)

    grids = [[["Ann Lee", "2025", "100,000", "2,000", "102,000"], ["", "2024", "90,000", "5,000", "99,000"]]]
    tying = [entry(2025, salary=100000, bonus=2000, total=102000)]
    assert governance._read_as_published(entry(2024, salary=90000, bonus=5000, total=99000), tying, grids)
    assert not governance._read_as_published(entry(2024, salary=90000, total=99000), tying, grids)


def test_a_note_on_a_served_total_is_not_an_omission():
    """VIRT, TBN : « 102,000 (3) » est le total servi."""
    from types import SimpleNamespace

    grids = [[["Ann Lee", "2025", "100,000", "102,000 (3)"], ["", "2024", "90,000", "91,000"]]]
    both = [SimpleNamespace(total=102000), SimpleNamespace(total=91000)]
    assert not governance._omits_paid_row(both, grids)
    assert governance._omits_paid_row(both[:1], grids)


@pytest.mark.parametrize(("bonus", "served"), [("700", True), ("", False)])
def test_a_far_table_proves_each_row_alone(untitled_extractor, bonus, served):
    """D203-5, HWM et AZZ : une ligne mal additionnée cachait aussi toutes les justes."""
    page = _pay_page([_WIDE], _named(0, "Ann Lee", "2025", "100,000", "2,000", "102,000"),
                     _named(0, "Bo Ray", "2025", "90,000", "1,000", "91,000"),
                     _slid(-3, "2024", "80,000", "—", "80,000"), _slid(-3, "2023", "70,000", bonus, "99,000"))
    found = {e.year: e.total for e in untitled_extractor.extract_summary_compensation(page)
             if e.name == "Bo Ray"}
    assert found == {2025: 91000, 2024: 80000} | ({2023: 99000} if served else {})
    assert governance.unread_pay_rows(
        [vars(e) for e in untitled_extractor.extract_summary_compensation(page)],
        untitled_extractor, page) == (0 if served else 1)


def test_the_far_table_is_looked_for_once_per_reading(monkeypatch, untitled_extractor):
    """D203-5 : quarante recherches du même tableau coûtaient cinq secondes à HWM."""
    looked: list[Any] = []
    search = governance._titled_sct_table
    monkeypatch.setattr(governance, "_titled_sct_table",
                        lambda extractor, tree: looked.append(tree) or search(extractor, tree))
    rows = [_named(0, "Ann Lee", "2025", "100,000", "2,000", "102,000"),
            _slid(-3, "2024", "80,000", "500", "80,500")]
    pages = [_pay_page([_WIDE], *rows), _pay_page([_WIDE], rows[0])]
    found = [untitled_extractor.extract_summary_compensation(page) for page in pages]
    assert [len(entries) for entries in found] == [2, 1]  # un tableau ne sert pas pour l'autre page
    assert looked == pages


def test_the_passages_of_a_page_are_read_once_and_freed_with_it(untitled_extractor):
    """D203-22, FOCL : 4,6 Mo reparcourus près de cinq cents fois, quatorze secondes."""
    import gc

    import lxml.html

    page = _pay_page([_WIDE], _named(0, "Ann Lee", "2025", "100,000", "2,000", "999,000"))
    untitled_extractor.extract_summary_compensation(page)
    passages = governance._PASSAGES[page]
    assert governance._short_passages(untitled_extractor, page) is passages
    assert "summary compensation table" in {text for _, text in passages}
    gc.collect()
    held = len(governance._PASSAGES)
    del page, passages
    gc.collect()
    assert len(governance._PASSAGES) < held
    # Une racine qui est elle-même un passage ne se garde pas en vie.
    root = lxml.html.fromstring("<div><p>Summary Compensation Table</p></div>")
    assert [el.tag for el, _ in governance._short_passages(untitled_extractor, root)] == ["p"]


_UNREAD = (["Ann Lee", "2025 (1)", "100,000", "2,000", "102,000 (3)"],
           ["", "2024", "90,000", "1,000", "91,000.00"],
           ["", "2023", "—", "—", "—"])


@pytest.mark.parametrize(("served", "count"), [
    ([(2025, 102000), (2024, 91000)], 0),  # une ligne de tirets n'est pas une paie omise
    ([(2025, 102000)], 1),
    ([], 2),  # PHM : le tableau est là, rien n'est servi
    ([(2019, 5)], None),  # un autre tableau a été lu
])
def test_the_pay_rows_left_unread_are_counted(untitled_extractor, served, count):
    rows = [{"year": year, "salary": None, "total": total} for year, total in served]
    page = _pay_page([_PLAIN], *_UNREAD)
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == count


def test_a_served_row_without_its_total_is_not_unread(untitled_extractor):
    """NIXX : le total est une case trop à gauche, la ligne est servie sans lui."""
    rows = [{"year": 2025, "salary": 100000, "total": None}, {"year": 2024, "salary": 90000, "total": 91000}]
    page = _pay_page([_PLAIN], *_UNREAD)
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


def test_an_empty_served_row_matches_no_other_table(untitled_extractor):
    """D203-16, CMTL : Traub 2024 n'a que des tirets, et un tableau de dilution passait pour sa paie."""
    import lxml.html

    def table(*rows):
        return "<table>" + "".join(
            "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</table>"

    page = lxml.html.fromstring(
        "<html><body><p>Summary Compensation Table</p>"
        + table(["Fiscal Year", "Options Granted", "Full Value Awards", "Shares"],
                ["2025", "—", "905,524", "29,405,000"], ["2024", "—", "1,025,996", "28,799,000"],
                ["2023", "—", "644,598", "28,002,000"])
        + table(_PLAIN, ["Ann Lee", "2025", "100,000", "2,000", "102,000"], ["", "2024", "—", "—", "—"])
        + "</body></html>")
    rows = [{"year": 2025, "salary": 100000, "total": 102000}, {"year": 2024, "salary": None, "total": None}]
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


def test_a_row_served_by_another_amount_is_not_unread(untitled_extractor):
    """Ni salaire ni total lus : l'attribution suffit à dire que la ligne est servie."""
    page = _pay_page([_PLAIN], *_UNREAD)
    rows = [{"year": 2025, "salary": None, "total": None, "bonus": 2000},
            {"year": 2024, "salary": None, "total": 91000}]
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


def test_a_salary_that_is_the_whole_pay_is_counted(untitled_extractor):
    """D203-16, BB et TXMD : le salaire est aussi le total, la ligne n'était pas comptée."""
    page = _pay_page([_PLAIN], *_UNREAD, ["Bo Ray", "2025", "50,000", "—", "50,000"])
    assert governance.unread_pay_rows([], untitled_extractor, page) == 3


def test_no_pay_table_is_not_a_complete_one(untitled_extractor):
    import lxml.html

    page = lxml.html.fromstring("<html><body><p>Summary Compensation Table</p></body></html>")
    assert governance.unread_pay_rows([], untitled_extractor, page) is None
    assert governance.unread_pay_rows([], untitled_extractor, None) is None


_GAPPED = [c for title in ["Name", "Year", "Salary ($)", "Bonus ($)", "Benefits ($)", "Total ($)"]
           for c in (title, "", "")]


def _gapped(*earlier, header=_GAPPED):
    """NRXS : « Benefits » n'est rangé nulle part, et les exercices antérieurs glissent à gauche."""
    def row(shift, name, *cells):
        placed = [""] * 19
        for i, cell in enumerate(cells):
            placed[3 + 3 * i + shift] = cell
        placed[0] = placed[0] or name
        return placed

    return _years_page(row(0, "Ann Lee", "2025", "100,000", "2,000", "500", "102,500"),
                       *[row(-3, "", *cells) for cells in earlier], header=header)


@pytest.mark.parametrize(("cells", "served"), [
    (("2024", "90,000", "1,000", "400", "91,400"), (90000, 1000, 91400)),
    (("2024", "90,000", "—", "400", "90,400"), (90000, None, 90400)),
    (("2024", "90,000", "1,000", "400", "99,000"), None),  # ce qui est imprimé ne tombe pas juste
    (("2024", "90,000", "1,00", "400", "91,400"), None),  # montant mal écrit
    # D203-23 : refusé jusque-là comme mal écrit ; le point est une virgule, et la ligne tombe juste.
    (("2024", "90,000", "1.000", "400", "91,400"), (90000, 1000, 91400)),
])
def test_a_row_is_proven_by_what_is_printed(untitled_extractor, cells, served):
    """D203-6 : la première ligne sortait avec ce trou, les autres étaient tues."""
    page = _gapped(cells)
    found = {e.year: (e.salary, e.bonus, e.total)
             for e in untitled_extractor.extract_summary_compensation(page)}
    assert found == {2025: (100000, 2000, 102500)} | ({2024: served} if served else {})


def test_two_titles_in_one_column_prove_nothing(untitled_extractor):
    """D203-6 : de deux colonnes rangées en prime une seule est servie, on ne recopie pas.

    Écrit sur « Equity Bonus Awards » (PWP), qui n'est plus une prime depuis D203-7.
    """
    header = ["Retention Bonus ($)" if c == "Benefits ($)" else c for c in _GAPPED]
    page = _gapped(("2024", "90,000", "1,000", "400", "91,400"), header=header)
    assert [e.year for e in untitled_extractor.extract_summary_compensation(page)] == [2025]


def test_a_table_in_thousands_does_not_break_the_reading(untitled_extractor):
    """D203-6, CMMB : des montants sans séparateur (« 192 ») faisaient échouer toute la lecture."""
    page = _years_page(["Dale Pfost", "2021", "192", "—", "300", "492"], ["Adi Mor", "2021", "313", "167", "8", "519"],
                       header=["Name", "Year", "Salary", "Bonus", "Equity-Based Compensation", "Total"])
    assert [e.year for e in untitled_extractor.extract_summary_compensation(page)] == [2021, 2021]


def test_an_amount_in_another_cell_proves_nothing():
    """CERT : une prime laissée vide, et l'attribution d'à côté est lue à sa place."""
    from types import SimpleNamespace

    def entry(year, **amounts):
        return SimpleNamespace(name="Ann Lee", year=year,
                               **dict.fromkeys(governance._COMPENSATION_COLUMNS) | amounts)

    grids = [[["", "2025", "100", "20", "30", "150"], ["", "2024", "90", "", "40", "130"]]] * 2
    served = [entry(2025, salary=100, bonus=20, total=150)]
    assert governance._ties_as_printed(entry(2024, salary=90, total=130), served, grids)
    assert not governance._ties_as_printed(entry(2024, salary=90, bonus=40, total=130), served, grids)
    assert not governance._ties_as_printed(entry(2024, salary=90, option_awards=40, total=130), served, grids)
    assert not governance._ties_as_printed(entry(2024, salary=90), served, grids)
    assert not governance._ties_as_printed(entry(2024, salary=90, total=130), [], grids)


def test_an_empty_twin_does_not_lose_the_other_rows(untitled_extractor):
    """EMN : la même personne deux fois sur un exercice, la seconde sans aucun montant."""
    twin = _named(0, "Bo Ray", "2025")
    page = _years_page(_named(0, "Ann Lee", "2025", "100,000", "2,000", "102,000"),
                       _slid(-3, "2024", "80,000", "—", "80,000"),
                       _named(0, "Bo Ray", "2025", "90,000", "1,000", "91,000"), twin, header=_WIDE)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.name, e.year, e.total) for e in found] == [
        ("Ann Lee", 2025, 102000), ("Ann Lee", 2024, 80000), ("Bo Ray", 2025, 91000)]


def test_a_year_of_dashes_alone_is_not_a_twin():
    from types import SimpleNamespace

    blank = dict.fromkeys(governance._COMPENSATION_COLUMNS)
    rows = [SimpleNamespace(name="Ann Lee", year=2025, **blank | {"total": 5}),
            SimpleNamespace(name="Ann Lee", year=2024, **blank)]
    assert governance._without_empty_twins(rows) == rows


@pytest.mark.parametrize(("total", "served"), [("102,500", 2), ("150,000", 0)])
def test_rows_whose_year_is_not_at_the_distance_of_the_header(untitled_extractor, total, served):
    """D203-6, PHM : six cases de « Year » à « Salary » dans l'en-tête, deux dans les lignes."""
    header = ["Name", "", "", "Year", "", "", "", "", "", "Salary ($)", "", "", "Bonus ($)", "", "",
              "Total ($)", "", ""]
    first = ["Ann Lee", "2025", "", "100,000", "", "2,500", "", total]
    earlier = ["", "2024", "", "90,000", "", "1,000", "", "91,000"]
    found = untitled_extractor.extract_summary_compensation(_years_page(first, earlier, header=header)) or []
    assert [(e.year, e.salary, e.bonus, e.total) for e in found] == [
        (2025, 100000, 2500, 102500), (2024, 90000, 1000, 91000)][:served]


def test_a_missing_row_is_read_even_when_every_served_row_ties(untitled_extractor):
    """D203-6, EPC : « $0 » est une case plus à gauche que les montants, 2024 était tu."""
    def row(cells):
        return [cells.get(i, "") for i in range(33)]

    header = row({2: "Name", 6: "Year", 13: "Salary ($)", 20: "Bonus ($)", 27: "Stock Awards ($)", 31: "Total ($)"})
    first = row({2: "Ann Lee", 8: "2025", 14: "$", 15: "100,000", 20: "$0", 28: "$", 29: "50,000",
                 31: "$", 32: "150,000"})
    earlier = row({3: "2024", 9: "$", 10: "90,000", 15: "$0", 23: "$", 24: "40,000", 26: "$", 27: "130,000"})
    found = untitled_extractor.extract_summary_compensation(_years_page(first, earlier, header=header)) or []
    assert [(e.year, e.salary, e.bonus, e.stock_awards, e.total) for e in found] == [
        (2025, 100000, 0, 50000, 150000), (2024, 90000, 0, 40000, 130000)]


def _equity_table(*rows, third="Equity Awards ($)(2)(3)"):
    """CERT : chaque montant est deux cases après son intitulé, les exercices antérieurs une avant."""
    header = [c for title in ["Name", "Year(1)", "Salary ($)", "Bonus ($)", third,
                              "All Other Compensation ($)", "Total ($)"] for c in (title, "", "", "", "", "")]

    def row(shift, name, cells):
        placed = [""] * 44
        for i, cell in enumerate(cells):
            placed[6 + 6 * i + shift] = cell
        placed[0] = name
        return placed

    return _years_page(*[row(2 if name else -1, name, cells) for name, *cells in rows], header=header)


def _served(extractor, page):
    rows = [dict(vars(e)) for e in extractor.extract_summary_compensation(page) or []]
    rows, titles = governance.add_unsettled_awards(rows, extractor, page, False)
    return [tuple(r[c] for c in ("year", "salary", "bonus", "equity_awards", "other_compensation", "total"))
            for r in rows], titles


def test_an_empty_bonus_does_not_take_the_awards_next_to_it(untitled_extractor):
    """D203-7, CERT : 1 799 603 $ d'« Equity Awards » étaient servis en prime, et la somme tombait juste."""
    page = _equity_table(
        ("Ann Lee", "2025", "606,315", "", "1,799,603", "16,890", "2,422,808"),
        ("", "2024", "592,250", "—", "2,123,846", "13,372", "2,729,468"),
        ("", "2023", "431,250", "435,750", "3,173,290", "17,854", "4,058,144"))
    assert _served(untitled_extractor, page) == ([
        (2025, 606315, None, 1799603, 16890, 2422808),
        (2024, 592250, None, 2123846, 13372, 2729468),
        (2023, 431250, 435750, 3173290, 17854, 4058144)], ["Equity Awards"])


@pytest.mark.parametrize("title", ["Equity Bonus Awards ($)", "Stock Bonus ($)", "EquityBonus in lieu of Cash (2)"])
def test_a_bonus_paid_in_shares_is_not_the_cash_bonus(untitled_extractor, title):
    """D203-7, PWP, SXTP, BEAT : de deux colonnes « bonus », la dernière gagnait."""
    page = _years_page(["Ann Lee", "2025", "500,000", "1,000,000", "3,636,553", "5,136,553"],
                       header=["Name", "Year", "Salary ($)", "Cash Bonus ($)", title, "Total ($)"])
    (row,), titles = _served(untitled_extractor, page)
    assert row == (2025, 500000, 1000000, 3636553, None, 5136553)
    assert len(titles) == 1


@pytest.mark.parametrize(("title", "column"), [
    ("Bonus ($)", "bonus"), ("Cash Bonus ($)", "bonus"), ("Bonus (cash and stock)", "bonus"),
    ("Stock Bonus ($)", None), ("Equity Bonus Awards", None), ("Stock Awards", "stock_awards"),
])
def test_bonus_titles(untitled_extractor, title, column):
    assert untitled_extractor._classify_sct_column(title) == column


def test_a_second_column_of_the_same_awards_proves_nothing(untitled_extractor):
    """RGR : deux colonnes « Stock Awards » ; la moitié servie seule ne doit pas gagner d'exercices."""
    header = ["Name", "Year", "Salary", "Performance Based Stock Awards", "Time Based Stock Awards", "Total"]
    page = _years_page(["Ann Lee", "2024", "$825,000", "$1,031,300", "$1,031,300", "$2,887,600"],
                       ["2023", "$793,750", "$968,800", "$968,800", "$2,731,350"], header=header)
    assert all(r[0] == 2024 or r[5] == 2731350 for r in _served(untitled_extractor, page)[0])
    columns = untitled_extractor._build_column_map(header, [], untitled_extractor._classify_sct_column)
    assert columns.unread == ()


def test_a_column_known_by_its_synonym_is_not_unread(untitled_extractor):
    """WING : « Stock/ UnitAwards » comptée deux fois, l'exercice d'un dirigeant disparaissait."""
    header = ["Name", "Year", "Salary ($)", "Stock/ UnitAwards(2) ($)", "Retention Grant ($)", "Total ($)"]
    columns = untitled_extractor._build_column_map(header, [], untitled_extractor._classify_sct_column)
    assert (columns["stock_awards"], columns.unread) == (3, (4,))


def test_a_table_with_equity_awards_is_proven_with_them(untitled_extractor):
    """D203-7, THRY : sans la colonne, aucune ligne ne tombe sur son total, et rien n'était servi."""
    header = [c for title in ["Name and Principal Position", "FiscalYear", "Salary(1)($)", "EquityAwards($)(3)",
                              "All OtherCompensation($)(4)", "Total($)"] for c in (title, "", "", "", "", "")]

    def row(*cells):
        return [c for cell in cells for c in (cell, "", "", "", "", "")]

    page = _years_page(row("Ann Lee", "2025", "1,060,900", "3,000,000", "41,495", "4,102,395"),
                       row("2024", "1,060,909", "3,000,000", "54,058", "4,114,967"),
                       row("Bo Ray", "2025", "521,673", "2,500,000", "8,800", "3,030,473"), header=header)
    assert _served(untitled_extractor, page) == ([
        (2025, 1060900, None, 3000000, 41495, 4102395),
        (2024, 1060909, None, 3000000, 54058, 4114967),
        (2025, 521673, None, 2500000, 8800, 3030473)], ["EquityAwards"])


def test_a_row_lost_with_its_equity_awards_serves_nothing_new():
    """BB : un nom collé (« JenniferArmstrong-Owen ») rangeait sa paie sous la personne d'avant."""
    from types import SimpleNamespace

    blank = dict.fromkeys(governance._COMPENSATION_COLUMNS)
    before = [SimpleNamespace(name="Ann Lee", year=2025, **blank | {"salary": 5, "total": 9})]
    twice = [*before, SimpleNamespace(name="Ann Lee", year=2025, **blank | {"salary": 7, "total": 7})]
    assert governance._keeps_amounts(before, before)
    assert not governance._keeps_amounts(before, twice)
    assert not governance._keeps_amounts(before, [])
    changed = [SimpleNamespace(name="Ann Lee", year=2025, **blank | {"salary": 6, "total": 9})]
    assert not governance._keeps_amounts(before, changed)


def test_a_row_right_by_chance_moves_with_the_wrong_ones(untitled_extractor):
    """D203-7, NDSN : l'intéressement vide était rempli par la retraite d'à côté, somme inchangée."""
    header = ["Name", "", "Year", "", "", "", "Salary $", "", "", "", "Non-Equity Incentive Plan Compensation $", "",
              "Change in Pension Value $", "", "All Other Compensation $", "", "Total $", ""]

    def row(name, *cells):
        placed = [""] * 18
        placed[0] = name
        for i, cell in zip((2, 6, 9, 11, 13, 16), cells):
            placed[i] = cell
        return placed

    first = ["Ann Lee", "", "", "2025", "", "", "", "1,000,000", "", "", "300,000", "", "60,000", "",
             "5,000", "", "", "1,365,000"]
    page = _years_page(first, row("", "2024", "900,000", "200,000", "50,000", "4,000", "1,154,000"),
                       row("", "2023", "800,000", "—", "40,000", "3,000", "843,000"),
                       row("", "2022", "700,000", "100,000", "30,000", "2,000", "832,000"), header=header)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.year, e.non_equity_incentive, e.pension_change, e.other_compensation) for e in found] == [
        (2025, 300000, 60000, 5000), (2024, 200000, 50000, 4000), (2023, None, 40000, 3000),
        (2022, 100000, 30000, 2000)]


def _amounts(extractor, page):
    return [(e.year, e.salary, e.stock_awards, e.other_compensation, e.total)
            for e in extractor.extract_summary_compensation(page)]


_TWO_AWARDS = ["Name", "Year", "Salary ($)", "Stock Awards (2)($)", "Performance Stock Awards (3)($)",
               "All Other Compensation ($)", "Total ($)"]
_TWO_AWARDS_ROWS = (
    ["Ann Lee", "2025", "394,125", "—", "630,851", "5,214", "1,030,190"],
    ["Bo Ray", "2025", "830,000", "307,080", "169,920", "27,010", "1,334,010"],
    ["Cy Orr", "2025", "416,925", "238,840", "132,155", "17,855", "805,775"],
    ["Di Fox", "2025", "416,925", "204,720", "113,280", "15,030", "749,955"])


def test_two_columns_of_shares_are_served_whole_despite_a_miscounted_row(untitled_extractor):
    """D203-8, UEIC : 66 085 $ d'actions servis pour 119 420 + 66 085, l'émetteur se trompant de 740 $."""
    page = _years_page(*_TWO_AWARDS_ROWS, ["Ed Poe", "2025", "326,925", "119,420", "66,085", "11,250", "522,940"],
                       header=_TWO_AWARDS)
    assert _amounts(untitled_extractor, page) == [
        (2025, 394125, 630851, 5214, 1030190), (2025, 830000, 477000, 27010, 1334010),
        (2025, 416925, 370995, 17855, 805775), (2025, 416925, 318000, 15030, 749955),
        (2025, 326925, 185505, 11250, 522940)]


def test_two_columns_of_shares_beside_a_column_nobody_reads(untitled_extractor):
    """D203-8, RGR : « Profit Sharing » manque à la somme, la ligne publiée tombe juste."""
    header = ["Name", "Year", "Salary", "Profit Sharing (1)", "Performance Based Stock Awards (3)",
              "Time Based Stock Awards (4)", "All Other Compensation (5)", "Total Compensation"]
    page = _years_page(
        ["Ann Lee", "2024", "$825,000", "$39,379", "$1,031,300", "$1,031,300", "$38,574", "$2,965,553"],
        ["2023", "$793,750", "$58,247", "$968,800", "$968,800", "$37,956", "$2,827,553"], header=header)
    assert _amounts(untitled_extractor, page) == [
        (2024, 825000, 2062600, 38574, 2965553), (2023, 793750, 1937600, 37956, 2827553)]


def test_a_third_award_left_aside_refuses_the_sum():
    """D203-8, FOXF : deux colonnes sur trois seraient de nouveau un morceau servi comme le tout."""
    extractor = _fresh_extractor()
    header = ["Name", "Year", "Salary ($)", "Elective Cash-to-PSU Conversion", "RSU Award", "PSU Award(4)", "Total ($)"]
    rows = [["Ann Lee", "2025", "1,000", "10", "20", "30", "1,060"]]

    def whole(titles):
        return governance._with_whole_awards(
            [titles, *rows], extractor._classify_sct_column, extractor._parse_comp_dollar)

    assert whole(header) is None
    grid = whole(["Profit Sharing" if "Elective" in c else c for c in header])
    assert grid[1] == ["Ann Lee", "2025", "1,000", "10", "50", "", "1,060"]


def test_share_based_awards_beside_stock_awards_are_not_shares(untitled_extractor):
    """D203-8, UNF nomme ainsi ses droits à la plus-value : servis à part, jamais additionnés."""
    header = ["Name", "Year", "Salary", "Bonus", "Share-BasedAwards(2)", "StockAwards(3)", "Total"]
    page = _years_page(["Ann Lee", "2024", "$941,545", "$125,000", "$350,040", "$1,249,997", "$2,666,582"],
                       ["Bo Ray", "2024", "$447,320", "$50,000", "$125,027", "$500,360", "$1,122,707"],
                       header=header)
    assert [e.stock_awards for e in untitled_extractor.extract_summary_compensation(page)] == [1249997, 500360]
    rows, titles = _served(untitled_extractor, page)
    assert ([row[3] for row in rows], titles) == ([350040, 125027], ["Share-BasedAwards"])


def test_totals_with_and_without_cancelled_awards_are_not_awards(untitled_extractor):
    """D203-8, PTRN : le total « sans » les actions annulées sortait sous « actions », le total vide."""
    header = ["Name", "Year", "Salary($)(1)", "Stock Awards($)(2)", "All Other Compensation ($)",
              "With All Cancelled Stock Awards($)", "Without Any Cancelled Stock Awards($)"]
    page = _years_page(header, ["Ann Lee", "2025", "835,000", "43,517,460(4)", "488", "44,352,948(4)", "835,488"],
                       ["Bo Ray", "2025", "731,000", "12,278,488", "2,925", "13,012,413", "13,012,413"],
                       header=["", "", "", "", "", "Total", ""])
    assert _amounts(untitled_extractor, page) == [
        (2025, 835000, 43517460, 488, 44352948), (2025, 731000, 12278488, 2925, 13012413)]


def _entry(**amounts):
    from types import SimpleNamespace

    return SimpleNamespace(**{"name": "Ann Lee", "year": 2025, "title": None}
                           | dict.fromkeys(governance._COMPENSATION_COLUMNS) | amounts)


@pytest.mark.parametrize("after", [
    [],  # une ligne perdue
    [_entry(salary=9, stock_awards=11, total=20)],  # un autre montant change
    [_entry(salary=5, stock_awards=12, total=20)],  # rien ne prouve la somme
    [_entry(salary=5, stock_awards=15, total=20), _entry(year=2024, salary=8, total=8)],  # la ligne juste bouge
])
def test_what_completing_the_awards_refuses(after):
    before = [_entry(salary=5, stock_awards=7, total=20)]
    if len(after) == 2:
        before.append(_entry(year=2024, salary=6, stock_awards=2, total=8))
    assert governance._with_completed_awards(before, after, []) is None


def test_a_zero_between_dashes_is_an_amount():
    """D203-8, FCNCA « -0- » : la lecture par le rang était refusée, la retraite sortait en intéressement."""
    assert list(governance._published_amounts(["", "2024", "1,040,000", "-0-", "9,706,250"]).values()) == [
        "1,040,000", "-0-", "9,706,250"]


def test_two_columns_under_a_common_title_are_summed(untitled_extractor):
    """D203-9, FANG : « Performance-based » et « Time Vested » sous « Stock Awards », rien n'était servi."""
    page = _years_page(
        ["Name", "Year", "Salary ($)", "Performance- based(2)", "Time Vested(3)", "Compensation ($)(4)", "Total ($)"],
        ["Ann Lee", "2025", "1,128,600", "11,242,400", "5,358,383", "44,111", "17,773,494"],
        ["2024", "1,391,667", "12,491,394", "4,066,518", "42,500", "17,992,079"],
        header=["", "", "", "Stock Awards ($)(1)", "", "All Other", ""])
    assert _amounts(untitled_extractor, page) == [
        (2025, 1128600, 16600783, 44111, 17773494), (2024, 1391667, 16557912, 42500, 17992079)]


def test_subtitles_alone_on_their_line_fall_under_their_title(untitled_extractor):
    """D203-9, ROL : « RSA » et « PSU » en première case, sous « Equity Awards » : ce sont des actions."""
    page = _years_page(
        ["RSA", "PSU"],
        ["Ann Lee", "2025", "600,000", "603,128", "240,990", "457,500", "47,756", "1,949,374"],
        ["", "2024", "400,000", "806,130", "242,161", "275,000", "32,707", "1,755,998"],
        header=["Name and Principal Position", "Year", "Salary($)", "EquityAwards($)(1)", "",
                "Non-Equity Incentive Plan Compensation($)", "All Other Compensation($)", "Total($)"])
    assert _amounts(untitled_extractor, page) == [
        (2025, 600000, 844118, 47756, 1949374), (2024, 400000, 1048291, 32707, 1755998)]


def test_two_groups_over_three_lines(untitled_extractor):
    """D203-9, CW : la deuxième ligne commence sous « Stock Awards », elle ne porte pas que des sous-titres."""
    page = _years_page(
        ["", "", "", "Performance", "Restricted", "Plan Compensation", ""],
        ["Name", "Year", "Salary (a)", "Share Units (b)", "Stock Units (c)", "Annual Plan (d)", "Long-Term Plan (e)"],
        ["Ann Lee", "2025", "1,090,385", "2,288,000", "1,716,000", "2,559,700", "2,580,000", "49,434", "10,283,519"],
        ["2024", "1,042,308", "1,995,000", "1,496,250", "2,387,700", "2,092,500", "45,483", "9,059,241"],
        header=["", "", "", "Stock Awards ($)", "", "Non-Equity Incentive", "", "All Other Compensation (g)", "Total (h)"])
    assert [(e.year, e.stock_awards, e.non_equity_incentive, e.total)
            for e in untitled_extractor.extract_summary_compensation(page)] == [
        (2025, 4004000, 5139700, 10283519), (2024, 3491250, 4480200, 9059241)]


def test_half_an_incentive_is_no_longer_served_as_the_whole(untitled_extractor):
    """D203-9, WS : 1 805 347 $ d'intéressement servis pour 3 005 347 ; l'exercice d'avant n'en a qu'un."""
    page = _years_page(
        ["Annual IncentiveBonus($) (1)", "PerformanceAward ($) (5)"],
        ["Ann Lee", "2026", "1,082,077", "-", "1,805,347", "1,200,000", "131,024", "4,218,448"],
        ["", "2025", "800,000", "50,000", "776,000", "-", "97,307", "1,723,307"],
        header=["Name", "Fiscal Year", "Salary($) (1)", "DiscretionaryBonus ($) (2)",
                "Non-Equity Incentive Plan Compensation", "", "All Other Compensation($)", "Total ($)"])
    assert [(e.year, e.bonus, e.non_equity_incentive, e.total)
            for e in untitled_extractor.extract_summary_compensation(page)] == [
        (2026, None, 3005347, 4218448), (2025, 50000, 776000, 1723307)]


@pytest.mark.parametrize(("top", "below", "columns"), [
    (["", "Stock Awards", "", "", "Total"], ["Name", "PSUs", "RSUs", "Option Awards", ""], [1, 2]),  # CW
    (["", "Stock Awards", "", ""], ["Name", "Annual Awards", "One-Time Retention Award", "Total"], [1, 2]),  # MC
    (["", "Stock Awards", "", ""], ["Name", "PSUs", "Profit Sharing", "Total"], [1]),  # rien ne borne le groupe
    (["", "Stock Awards", "", "Total"], ["Name", "PSUs", "Options", ""], [1]),  # une option n'est pas une action
    (["", "Equity Awards", "", "Total"], ["Name", "Annual", "One-Time", ""], []),  # actions ou options : on ne sait pas
    (["", "", "Stock Awards", "", "Total", ""], ["RSA", "PSU", "Annual"], []),  # deux groupes sur la même ligne
    (["", "Stock Awards", "", "Total"], ["", "(e)", "(f)", "(j)"], []),  # les lettres du règlement
])
def test_where_a_common_title_ends(top, below, columns):
    extractor = _fresh_extractor()
    assert governance._grouped_columns(
        [top, below, []], 2, 0, top.index(next(filter(None, top))), extractor._classify_sct_column) == columns


@pytest.mark.parametrize("after", [
    [],  # une ligne perdue
    [_entry(salary=6, stock_awards=14, total=20)],  # un autre montant change
])
def test_what_grouping_refuses(after):
    assert not governance._completes_groups([_entry(salary=5, stock_awards=7, total=20)], after)


def test_grouping_does_not_move_a_right_row():
    assert not governance._completes_groups(
        [_entry(salary=5, stock_awards=7, total=12)], [_entry(salary=5, stock_awards=8, total=12)])


@pytest.mark.parametrize(("title", "column"), [
    ("Options (2)", "option_awards"),  # LMND
    ("Option / Warrant Awards ($)(1)", "option_awards"),  # TOMZ
    ("RSUs and PSUs Awards ($)(3)", "stock_awards"),  # ORMP
    ("Long-Term Restricted Units(1)(2)", "stock_awards"),  # KRP
    ("STIP Incentive Cash Compensation (2)($)", "non_equity_incentive"),  # CSR
    ("Non-Qualified Deferred Compensation Earnings ($)", "pension_change"),  # LCNB
    ("Benefits($)(4)", "other_compensation"),  # NRXS
    ("Bonus Payments($)(2)", "bonus"),  # ALG
])
def test_a_plain_title_fills_its_column(untitled_extractor, title, column):
    """D208-3 : le tableau était servi sans cette colonne, et rien ne le disait."""
    page = _years_page(["Ann Lee", "2025", "500,000", "84,607", "584,607"],
                       ["", "2024", "470,000", "—", "470,000"], header=["Name", "Year", "Salary ($)", title, "Total ($)"])
    assert [(e.year, e.salary, getattr(e, column), e.total)
            for e in untitled_extractor.extract_summary_compensation(page)] == [
        (2025, 500000, 84607, 584607), (2024, 470000, None, 470000)]


def test_a_cash_salary_lets_the_equity_based_awards_be_served(untitled_extractor):
    """D208-3, EPD : sans salaire, la ligne ne tombait pas juste et les attributions étaient tues."""
    page = _years_page(
        ["Ann Lee", "2025", "987,500", "3,200,000", "5,197,500", "1,031,514", "10,416,514"],
        ["", "2024", "937,572", "3,000,000", "5,796,000", "915,797", "10,649,369"],
        header=["Name", "Year", "CashSalary($)", "Bonus($)", "Equity-BasedAwards($) (1)",
                "All OtherCompensation($) (2)", "Total($)"])
    rows, _ = governance.build_compensation_rows(
        [vars(e) for e in untitled_extractor.extract_summary_compensation(page)])
    rows, titles = governance.add_unsettled_awards(rows, untitled_extractor, page, False)
    assert [(r["salary"], r["equity_awards"]) for r in rows] == [(987500, 5197500), (937572, 5796000)]
    assert titles == ["Equity-BasedAwards"]


def test_the_value_of_equity_based_awards_of_directors(untitled_extractor):
    """D208-3, EPD : l'en-tête ne dit ni « Name » ni « Year », et 90 000 $ manquaient sous chaque total."""
    page = _board_page(["Independent Voting Director", "Fees Earned or Paid in Cash($)",
                        "Value ofEquity-BasedAwards($)", "Total($)"],
                       ["Ann Lee", "90,000", "90,000", "180,000"], ["Bo Ray", "105,000", "90,000", "195,000"],
                       title="Director Compensation")
    rows, _ = governance.build_director_rows(
        [vars(e) for e in untitled_extractor.extract_director_compensation(page)])
    rows, titles = governance.add_unsettled_awards(rows, untitled_extractor, page, True)
    assert [(r["fees_earned"], r["equity_awards"], r["total"]) for r in rows] == [
        (90000, 90000, 180000), (105000, 90000, 195000)]
    assert titles == ["Value ofEquity-BasedAwards"]


@pytest.mark.parametrize("header", [
    ["Name", "Year", "Salary ($)", "Options (#)", "Total ($)"],  # un nombre, pas un montant
    ["Name", "Year", "Salary ($)", "Option Awards ($)", "Options ($)", "Total ($)"],  # deux colonnes d'options
    ["Name", "Year", "Salary ($)", "Annual Incentive Compensation ($)", "Total ($)"],  # PRK : prime ou intéressement
    ["Name", "Year", "Salary ($)", "Awards ($)", "Total ($)"],  # GRML
])
def test_a_title_that_leaves_a_doubt_is_not_read(header):
    assert governance._with_plain_titles(
        [header, ["Ann Lee", "2025", "1,000", *["2,000"] * (len(header) - 4), "3,000"]],
        _fresh_extractor()._classify_sct_column) is None


@pytest.mark.parametrize("after", [
    [_entry(salary=5, stock_awards=7, total=20)],  # la ligne reste loin de son total, rien ne la prouve
    [_entry(salary=5, stock_awards=25, total=20)],  # elle s'en éloigne
    [_entry(salary=5, stock_awards=15, total=20), _entry(name="Bo Ray", stock_awards=9, total=9)],  # un montant tu
])
def test_what_filling_a_column_refuses(after):
    from dataclasses import make_dataclass

    entry = make_dataclass("Entry", ["name", "year", "title", *governance._COMPENSATION_COLUMNS])
    before, after = ([entry(**vars(e)) for e in rows] for rows in ([_entry(salary=5, total=20)], after))
    assert governance._with_filled_columns(before, after, ["stock_awards"], []) is None


def test_a_lone_subtotal_changes_no_header():
    header = ["Name", "Incentive Plan Subtotal ($)", "Total for the Year ($)"]
    assert governance._with_one_incentive(header) == header


def _board_page(*rows, title="Compensation of Directors"):
    import lxml.html

    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return lxml.html.fromstring(
        f"<html><body><div>{title}</div><table>{body}</table></body></html>")


_BOARD = ["Name", "Fees Earned or Paid in Cash ($)", "Stock Awards ($)", "Total ($)"]


def _board(extractor, page):
    return [(e.name, e.fees_earned, e.stock_awards, e.total)
            for e in extractor.extract_director_compensation(page) or []]


@pytest.mark.parametrize("title", [
    "2025 Compensation of Directors",  # ON
    "Fiscal Year 2025 Trustee Compensation",  # SEVN
    "",  # VAC : aucun titre
])
def test_the_directors_table_is_known_by_its_header_not_its_title(untitled_extractor, title):
    """D210 : l'en-tête est fixé par le règlement, le titre ne l'est pas."""
    page = _board_page(_BOARD, ["Alan Campbell (3)", "262,500", "225,004", "487,504"],
                       ["Christina Lampe", "180,451", "—", "180,451"], title=title)
    assert _board(untitled_extractor, page) == [
        ("Alan Campbell", 262500, 225004, 487504), ("Christina Lampe", 180451, None, 180451)]


def test_a_table_bearing_its_own_title_in_thousands_is_read_in_its_unit(untitled_extractor):
    """D210, WU : titre DANS le tableau, montants en milliers à une décimale."""
    page = _board_page(
        ["2025 Director Compensation", "", "", ""],
        ["NAME", "FEES EARNED OR PAID IN CASH ($000)(1)", "STOCK AWARDS ($000)(2)", "TOTAL ($000)"],
        ["Martin I. Cole", "105.0", "200.0", "305.0"], ["Jan Siegmund", "130.0", "200.5", "330.5"])
    rows = _board(untitled_extractor, page)
    assert rows == [("Martin I. Cole", 105.0, 200.0, 305.0), ("Jan Siegmund", 130.0, 200.5, 330.5)]
    served = [{"name": name, "total": total} for name, _, _, total in rows]
    assert governance.published_in_thousands(served, " ".join(page.itertext()))


def test_thousands_are_recognised_even_when_the_cells_touch(monkeypatch):
    """D210 : sans cela, 305 000 $ sortaient à 305 $."""
    import pandas as pd

    page = _board_page(
        ["NAME", "FEES EARNED OR PAID IN CASH ($000)", "STOCK AWARDS ($000)", "TOTAL ($000)"],
        ["Martin I. Cole", "105.0", "200.0", "305.0"])
    statement = _Statement()
    statement._html_tree = page
    statement.director_compensation_table = pd.DataFrame([{
        "name": "Martin I. Cole", "fees_earned": 105.0, "stock_awards": 200.0, "total": 305.0}])
    _patch_edgar(monkeypatch, statement)
    payload = _fetch_governance_sync("WU", dict(SELECTION), _Limiter())
    directors = payload["director_compensation"]
    assert directors["published_in_thousands"] is True
    assert [r["total"] for r in directors["rows"]] == [305000]


def test_a_header_of_seven_lines_under_two_blank_ones_is_read(untitled_extractor):
    """D210, KO : l'en-tête finit à la dixième ligne."""
    blank = ["", "", "", ""]
    page = _board_page(
        blank, blank, ["", "", "Change in", ""], ["", "", "Pension Value", ""],
        ["", "", "and Nonqualified", ""], ["", "Fees", "Deferred", ""],
        ["", "Earned or", "Compensation", ""], ["", "Paid in Cash", "Earnings", "Total"],
        ["Name(1)", "($)", "($)", "($)"], ["(a)", "(b)", "(f)", "(h)"],
        ["Herb Allen", "110,000", "1,229", "111,229"], ["Ana Lee", "90,000", "0", "90,000"])
    found = untitled_extractor.extract_director_compensation(page)
    assert [(e.name, e.fees_earned, e.pension_change, e.total) for e in found] == [
        ("Herb Allen", 110000, 1229, 111229), ("Ana Lee", 90000, 0, 90000)]


def test_fee_in_the_singular_and_a_lone_other_column_are_read(untitled_extractor):
    page = _board_page(["Name", "Fee Earned ($)", "Other ($)(2)", "Total ($)"],  # LFCR, PHIO
                       ["Ann Lee", "50,000", "1,200", "51,200"])
    found = untitled_extractor.extract_director_compensation(page)
    assert [(e.fees_earned, e.other_compensation, e.total) for e in found] == [(50000, 1200, 51200)]


@pytest.mark.parametrize("row", [
    ["Bo Ray", "90,000", "100,000", "125,800"],  # BIRD : l'émetteur additionne mal
    ["Lead Director", "90,000", "100,000", "190,000"],  # un barème, pas une personne
    # D210-4 : « Ray » ÉTAIT ici, pour dire qu'un seul mot ne prouve pas une personne.
    # La mesure a démenti la règle, pas le test : sur les cinq panels, trois tableaux
    # publient de VRAIS noms de famille seuls (`SYF`, `SR`, `IPAR`) et quatre des débris
    # de lecture. « Ray » est désormais servi, et
    # `test_a_lone_surname_is_a_person_but_parse_debris_is_not` tient les deux bouts.
    # Ce qu'il fallait vraiment refuser est ici : un agrégat, qui n'est pas une personne.
    ["Average", "90,000", "100,000", "190,000"],
])
def test_a_directors_table_is_served_whole_or_not_at_all(untitled_extractor, row):
    page = _board_page(_BOARD, ["Ann Lee", "50,000", "100,000", "150,000"], row)
    assert _board(untitled_extractor, page) == []


def test_a_severance_table_is_not_the_directors_pay(untitled_extractor):
    page = _board_page(["Name", "Cash Severance ($)", "Stock Awards ($)", "Total ($)"],
                       ["Ann Lee", "50,000", "100,000", "150,000"])
    assert _board(untitled_extractor, page) == []


def _board_html(*rows):
    import lxml.html

    return lxml.html.fromstring(
        "<html><body><table>" + "".join(f"<tr>{r}</tr>" for r in rows) + "</table></body></html>")


def test_fees_in_several_columns_under_merged_cells_are_read_by_their_total(untitled_extractor):
    """D210-2, PG : les cases fusionnées de l'en-tête faisaient glisser « Stock Awards »."""
    cell = "<td colspan='3'>{}</td>".format
    page = _board_html(
        "<td colspan='20'>Director Compensation</td>",
        "<td></td><td></td><td colspan='9'>Fees</td><td colspan='9'></td>",
        "<td></td><td></td><td colspan='3'></td><td colspan='3' rowspan='3'>CommitteeChair Fees</td>"
        "<td colspan='3' rowspan='3'>Total FeesEarned orPaid inCash1</td><td colspan='9'></td>",
        "<td></td><td></td><td colspan='3' rowspan='2'>AnnualRetainer</td>"
        "<td colspan='3' rowspan='2'>StockAwards2</td><td colspan='3' rowspan='2'>All OtherCompensation3</td>"
        "<td colspan='3'></td>",
        "<td></td><td></td><td colspan='3'>Total</td>",
        "<td>Name</td><td></td>" + cell("($)") * 6,
        "<td>Amy L. Chang</td><td></td>" + "".join(
            map(cell, ("120,000", "20,000", "140,000", "220,000", "—", "360,000"))),
        "<td>Terry J. Lundgren*</td><td></td>" + "".join(
            map(cell, ("34,565", "4,959", "39,524", "—", "—", "39,524"))))
    assert _board(untitled_extractor, page) == [
        ("Amy L. Chang", 140000, 220000, 360000), ("Terry J. Lundgren", 39524, None, 39524)]


def test_fees_without_a_published_total_are_summed(untitled_extractor):
    """D210-2, PPG : retraite annuelle et présidence de comité, 160 000 $ d'honoraires."""
    page = _board_page(
        ["NAME", "ANNUALRETAINER FEES ($)", "COMMITTEECHAIRPERSONFEES", "STOCKAWARDS ($)(2)", "TOTAL ($)"],
        ["M. L. Healey", "135,000", "25,000", "185,074", "345,074"])
    assert _board(untitled_extractor, page) == [("M. L. Healey", 160000, 185074, 345074)]


_NO_NAME = ["", "Fees Earned or Paid in Cash ($)(1)", "Stock Awards ($)(2)", "Total ($)"]


def test_a_column_of_names_without_a_title_is_still_names(untitled_extractor):
    """D210-2, BRT : rien n'est écrit au-dessus des noms, la note est collée au montant."""
    page = _board_page(_NO_NAME, ["Carol Cicero", "31,675", "72,335", "104,010"],
                       ["Israel Rosenzweig", "282,225(3)", "155,866(4)", "438,090"])
    assert _board(untitled_extractor, page) == [
        ("Carol Cicero", 31675, 72335, 104010), ("Israel Rosenzweig", 282225, 155866, 438090)]


@pytest.mark.parametrize("label", ["Audit Committee", "Annual Retainer", "Preferred Income Fund", "Board Member"])
def test_a_fee_schedule_is_not_a_list_of_people(untitled_extractor, label):
    page = _board_page(_NO_NAME, ["Ann Lee", "50,000", "100,000", "150,000"],
                       [label, "50,000", "100,000", "150,000"])
    assert _board(untitled_extractor, page) == []


def test_the_same_person_twice_is_not_served(untitled_extractor):
    """NNE publie deux exercices par personne : on ne choisit pas."""
    page = _board_page(_NO_NAME, ["Ann Lee", "50,000", "100,000", "150,000"],
                       ["Ann Lee", "40,000", "90,000", "130,000"])
    assert _board(untitled_extractor, page) == []


@pytest.mark.parametrize("published, name", [
    ("David Stinnett, Chairman2", "David Stinnett"),  # KRMN
    ("Linda Pace, Director(2)", "Linda Pace"),  # CGBD
    ("Darren Throop (Board Chair)", "Darren Throop"),  # IMAX
    ("General Janet C. Wolfenbarger", "Janet C. Wolfenbarger"),  # ACM
    ("Guoquan (Paul) Huang", "Guoquan (Paul) Huang"),  # MSGM
    ("General Counsel", "General Counsel"),
])
def test_a_role_written_with_the_name_is_removed(published, name):
    assert governance._person_name(published) == name


def test_nothing_is_read_after_the_total(untitled_extractor):
    """D210-2, RGCO : « Total Fees » est le total, et les actions détenues n'en sont pas."""
    page = _board_page(
        ["Name", "Fees paid in cash", "Fees paid in Restricted Stock1", "Total Fees",
         "Shares of Restricted Stock as of 9/30/26"],
        ["T. Joe Crawford", "45,480", "30,320", "75,800", "20,214"])
    assert _board(untitled_extractor, page) == [("T. Joe Crawford", 45480, 30320, 75800)]


def test_words_glued_in_capitals_are_still_fees_and_stock(untitled_extractor):
    """D210-2, FDX : deux colonnes d'actions, et « FEESEARNEDOR » en un mot."""
    page = _board_page(
        ["NAME", "FEESEARNEDOR PAIDIN CASH($)(1)", "STOCKAWARDSIN LIEUOF CASHRETAINER($)(2)",
         "RSUAWARDS($)(3)(4)", "ALL OTHERCOMPENSATION($)(5)", "TOTAL($)"],
        ["S. Davila(6)", "70,468", "69,881", "194,956", "10,798", "346,103"])
    assert _board(untitled_extractor, page) == [("S. Davila", 70468, 264837, 346103)]


def test_equity_awards_are_served_apart_when_they_complete_the_table(untitled_extractor):
    """D210-2, KSS et VIRT : ni actions ni options, et les montants à droite de l'intitulé."""
    import lxml.html

    head = "".join(f"<td colspan='3'>{c}</td>" for c in (
        "Name", "Fees Earned or Paid in Cash ($)(1)", "Equity Award(s)(2)(3)", "Total ($)"))
    paid = "<td colspan='3'>John D. Nixon</td>" + "".join(
        f"<td></td><td></td><td>{c}</td>" for c in ("185,000", "150,000", "335,000"))
    page = lxml.html.fromstring(
        f"<html><body><table><tr>{head}</tr><tr>{paid}</tr></table></body></html>")
    assert _board(untitled_extractor, page) == [("John D. Nixon", 185000, None, 335000)]
    rows, _ = governance.build_director_rows([
        vars(e) for e in untitled_extractor.extract_director_compensation(page)])
    served, titles = governance.add_unsettled_awards(rows, untitled_extractor, page, True)
    assert [r["equity_awards"] for r in served] == [150000]
    assert titles == ["Equity Award"]


def test_fees_a_director_waived_are_never_served_as_paid(untitled_extractor):
    """D210-2, NESR : 50 000 $ auxquels l'administrateur a renoncé, comptés dans le total."""
    page = _board_page(
        ["Name", "Fees Earned", "Waived Fees Earned", "Stock Awards", "Total (Earned or Awarded)"],
        ["Yousef Al Nowais(1)", "-", "50,000", "68,900", "118,900"],
        ["Lisa Pollina(4)", "25,000", "-", "34,450", "59,450"])
    assert _board(untitled_extractor, page) == []


def test_two_note_calls_behind_a_name_do_not_lose_the_row(untitled_extractor):
    """D210-3, RHEP : « C. Christian Winkle (1) (4) ».

    Avec deux appels de note, edgartools laisse tomber la LIGNE ENTIÈRE — six payées
    pour sept publiées, donc tableau refusé. Le nom servi est le même qu'avec un seul
    appel : la note était déjà retirée en sortie (critère C8).
    """
    page = _board_page(
        _BOARD,
        ["Kenneth W. Taylor", "49,708", "—", "49,708"],
        ["C. Christian Winkle (1) (4)", "22,917", "—", "22,917"])
    assert _board(untitled_extractor, page) == [
        ("Kenneth W. Taylor", 49708, None, 49708),
        ("C. Christian Winkle", 22917, None, 22917)]


def test_non_qualified_written_with_a_hyphen_is_still_the_pension_column(untitled_extractor):
    """D210-3, BCTF : le motif du fournisseur s'écrit `nonqualified\\s*deferred`, sans tiret.

    Sans elle, les 3 105 $ de Randal Rabon manquent et son total ne tombe plus sur ses
    cases, donc le tableau entier est refusé.
    """
    page = _board_page(
        ["Name", "Fees earned or paid in cash ($)",
         "Non-qualified deferred compensation earnings ($) (1)",
         "All other compensation ($) (2)", "Total ($)"],
        ["Randal Rabon", "36,000", "3,105", "1,056", "40,161"],
        ["William Burt", "36,000", "—", "1,830", "37,830"])
    found = untitled_extractor.extract_director_compensation(page) or []
    assert [(e.name, e.fees_earned, e.pension_change, e.other_compensation, e.total)
            for e in found] == [
        ("Randal Rabon", 36000, 3105, 1056, 40161),
        ("William Burt", 36000, None, 1830, 37830)]


def test_a_note_glued_to_an_amount_is_never_taken_for_a_digit_of_it(untitled_extractor):
    """D210-3, FG « 89,0003 » et « —3 », BFST « 25,024² » — et le critère C7 qui borne la règle.

    Un chiffre nu n'est une note que s'il ne peut pas appartenir au montant : au-delà
    d'un groupe de trois complet, ou derrière un tiret. Un montant sans virgule n'est
    JAMAIS raccourci, sans quoi « 1234 » perdrait son 4 — un faux chiffre plausible,
    exactement ce que le dépôt proscrit.
    """
    assert [governance._CELL_NOTES.sub("", c)
            for c in ("89,0003", "—3", "25,024\u00b2", "137,0753")] == [
        "89,000", "—", "25,024", "137,075"]
    assert [governance._CELL_NOTES.sub("", c)
            for c in ("1234", "12345", "2024", "1,234", "1,234,567")] == [
        "1234", "12345", "2024", "1,234", "1,234,567"]
    page = _board_page(
        _BOARD,
        ["Carol M. Calkins", "32,994", "25,024\u00b2", "58,018"],
        ["William Hall", "33,750", "—", "33,750"])
    assert _board(untitled_extractor, page) == [
        ("Carol M. Calkins", 32994, 25024, 58018),
        ("William Hall", 33750, None, 33750)]


def test_a_total_column_written_Totals_is_still_the_total(untitled_extractor):
    """D210-3, LUCD : `\\btotal\\b` ne voit pas le pluriel.

    Aucune colonne n'étant le total, la grille n'est pas bâtie DU TOUT : le tableau
    n'est pas « servi à moitié », il est absent.
    """
    page = _board_page(
        ["Name", "Fees Earned or Paid in Cash ($)", "Stock Awards ($)", "Totals"],
        ["Stanley N. Lapidus", "62,500", "168,072", "230,572"],
        ["Debra J. White", "80,000", "168,072", "248,072"])
    assert _board(untitled_extractor, page) == [
        ("Stanley N. Lapidus", 62500, 168072, 230572),
        ("Debra J. White", 80000, 168072, 248072)]


def test_a_lone_surname_is_a_person_but_parse_debris_is_not(untitled_extractor):
    """D210-4 : `SYF` « Aguirre », `SR` « Borer », `IPAR` « Kappauf ».

    La garde exigeait deux mots parce qu'un INTITULÉ n'en porte qu'un. Mesuré sur les
    cinq panels, sept tableaux portent un nom d'un seul mot et ils se séparent en deux
    familles : trois vrais noms de famille, et quatre DÉBRIS de lecture (« $ », « $— »,
    la chaîne vide chez `PG` et `RMNI`). Lever la garde en bloc ferait entrer les
    quatre — et `PG` comme `RMNI` sont déjà servis par un AUTRE candidat, retenu APRÈS
    le refus de celui-là. C'est ce test-ci qui dit que la garde n'a pas été ouverte.
    """
    assert [governance._is_person_name(n) for n in
            ("Aguirre", "Borer", "Kappauf", "Naylor", "Jane Doe")] == [True] * 5
    assert [governance._is_person_name(n) for n in
            ("$", "$—", "", "—", "(1)", "2024")] == [False] * 6
    assert [governance._is_person_name(n) for n in
            ("Total", "Totals", "Subtotal", "Average", "Median", "Nonemployee")] == [False] * 6
    page = _board_page(
        ["Name of Director", "Fees Earned or Paid in Cash ($)", "Stock Awards ($)", "Total"],
        ["Aguirre", "$155,000", "$220,193", "$375,193"],
        ["Naylor (Chair)", "$245,000", "$345,330", "$590,330"])
    assert _board(untitled_extractor, page) == [
        ("Aguirre", 155000, 220193, 375193),
        ("Naylor", 245000, 345330, 590330)]


def test_a_role_glued_by_a_dash_leaves_the_name_whole(untitled_extractor):
    """D210-4, `NRT` : « Ahron H. Haspel - Trustee, Audit Committee Chairperson ».

    La fonction restait dans le nom, donc `_FUNCTION_WORD` refusait la ligne. Les
    ESPACES autour du tiret sont exigées : sans elles, « Gabai-Pinsky » et
    « Bousquet-Chavanne » (`IPAR`) perdraient leur seconde moitié, et « McCollister, Jr. »
    son suffixe.
    """
    assert [governance._person_name(n) for n in (
        "Ahron H. Haspel - Trustee, Audit Committee Chairperson",
        "Nancy J. Floyd Prue - Managing Trustee",
        "Veronique Gabai-Pinsky", "Patrick Bousquet-Chavanne",
        "Rolfe H. McCollister, Jr.", "James J. Buquet, III")] == [
        "Ahron H. Haspel", "Nancy J. Floyd Prue",
        "Veronique Gabai-Pinsky", "Patrick Bousquet-Chavanne",
        "Rolfe H. McCollister, Jr.", "James J. Buquet, III"]
    page = _board_page(
        ["Name", "Trustee Fees Paid ($)", "All Other Compensation ($)", "Total Compensation ($)"],
        ["Ahron H. Haspel - Trustee, Audit Committee Chairperson", "$32,683", "$0", "$32,683"],
        ["Richard P. Howard - Trustee", "$11,763", "$0", "$11,763"])
    assert [(n, f, t) for n, f, _, t in _board(untitled_extractor, page)] == [
        ("Ahron H. Haspel", 32683, 32683), ("Richard P. Howard", 11763, 11763)]


def test_an_option_column_with_a_word_between_is_still_option_awards(untitled_extractor):
    """D210-4, `VENU` : « Option or Warrant Awards » — `option\\s*award` exige les deux mots
    collés, donc la colonne n'était pas lue et aucune ligne ne tombait sur son total."""
    page = _board_page(
        ["Name", "Fees Earned or Paid in Cash ($)", "Option or Warrant Awards ($)", "Total ($)"],
        ["Steve Cominsky", "$5,000", "$57,388", "$62,388"],
        ["Dave Lavigne", "$5,000", "$56,880", "$61,880"])
    found = untitled_extractor.extract_director_compensation(page) or []
    assert [(e.name, e.fees_earned, e.option_awards, e.total) for e in found] == [
        ("Steve Cominsky", 5000, 57388, 62388),
        ("Dave Lavigne", 5000, 56880, 61880)]


def test_options_held_are_not_the_options_received(untitled_extractor):
    """D210-5, VTVT : 13 555 options détenues étaient servies pour 50 296 $ reçus."""
    import lxml.html

    cells = (["Name", "Fees Earned or Paid in Cash ($)", "Option Awards (1)($)", "Total ($)",
              "Option Awards Outstanding"],
             ["Fahed Al Marzooqi", "45,558", "50,296", "95,854", "13,555"],
             ["Srinivas Akkaraju", "47,500", "50,296", "97,796", "10,983"])
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in cells)
    page = lxml.html.fromstring(
        f"<html><body><p>Director Compensation Table</p><table>{body}</table></body></html>")
    found = untitled_extractor.extract_director_compensation(page)
    assert [(e.name, e.option_awards, e.total) for e in found] == [
        ("Fahed Al Marzooqi", 50296, 95854), ("Srinivas Akkaraju", 50296, 97796)]


@pytest.mark.parametrize("header, rows, expected", [
    (["Name", "Fees Earned or Paid in Cash ($)", "Stock Awards (#)(3)", "Stock Awards($)(3)",
      "Total Compensation ($)"],  # GLPI
     [["E. Scott Urdang", "156,250", "4,153", "200,008", "356,258"],
      ["Joseph W. Marshall, III", "—", "8,203", "395,056", "395,056"]],
     [("E. Scott Urdang", 156250, 200008, None, 356258),
      ("Joseph W. Marshall, III", None, 395056, None, 395056)]),
    (["Name", "Fees Earned or Paid in Cash ($)", "Number of Shares Underlying Stock Awards (#)",
      "Stock Awards (2)($)", "Other Compensation ($)", "Total Director Compensation (3)($)"],  # RGR
     [["Ronald C. Whitaker", "$125,333", "2,944", "$127,667", "—", "$253,000"]],
     [("Ronald C. Whitaker", 125333, 127667, None, 253000)]),
])
def test_a_number_of_securities_is_never_served_as_dollars(untitled_extractor, header, rows, expected):
    """D210-5 : une colonne qui COMPTE des titres n'est pas une paie."""
    for title in ("Director Compensation", ""):
        found = untitled_extractor.extract_director_compensation(
            _board_page(header, *rows, title=title)) or []
        assert [(e.name, e.fees_earned, e.stock_awards, e.option_awards, e.total)
                for e in found] == expected


@pytest.mark.parametrize("title", [
    "2025 Director CompensationTotal", "Total Director Compensation ($)", "Total DirectorCompensation"])
def test_the_total_of_a_director_is_not_a_column_of_names(untitled_extractor, title):
    """D210-5 : AROW et ISBA servaient « 116,465 » pour nom d'administrateur."""
    page = _board_page(["Director", "Fees Earned or Paid in Cash (a)", "Stock Awards(b)", title],
                       ["Tenée R. Casaccio", "45,000", "45,000", "90,000"],
                       ["Mark L. Behan", "31,250", "31,250", "62,500"], title="Director Compensation")
    assert _board(untitled_extractor, page) == [
        ("Tenée R. Casaccio", 45000, 45000, 90000), ("Mark L. Behan", 31250, 31250, 62500)]


@pytest.mark.parametrize("headers, read", [
    (["Name", "Director's Restricted Stock Awards ($)"], ["Name", " Restricted Stock Awards ($)"]),  # DXYN
    (["Name of Director (total of nine)", "Total ($)"], ["Name of Director (total of nine)", "Total ($)"]),
    (["Year", "Director", "Fees Paid ($)"], ["Year", "Director", "Fees Paid ($)"]),
])
def test_only_the_first_column_of_directors_holds_their_names(headers, read):
    assert governance._with_one_people_column(headers) == read


def test_a_table_already_on_its_totals_is_never_reread(untitled_extractor):
    """D210-5, ARR : deux « Directors Retainer », et les honoraires étaient déjà justes."""
    page = _board_page(
        ["Name", "Directors Retainer Earned or Paid in Cash (1)",
         "Directors Retainer Earned or Paid inStock (2)", "Stock Awards (3)", "Total"],
        ["Marc H. Bell", "132,000", "—", "216,898", "348,898"], title="Director Compensation")
    assert _board(untitled_extractor, page) == [("Marc H. Bell", 132000, 216898, 348898)]


@pytest.mark.parametrize("titles, cells, read", [
    # JBHT : les jetons payés en actions étaient servis comme du numéraire.
    (["Fees Paid in Cash ($)", "Fees Paid in Stock ($)"], ["108,500", "201,465"], (108500, 201465)),
    (["Fees Paid in Cash ($)", "Fees Paid in Stock ($)"], ["—", "314,897"], (None, 314897)),
    # DLTH : « asStock » collé, et « Cash » dans « in Lieu of Cash ».
    (["Fees Earned or Paidin Cash($)", "Fees Earned or Paid asStock in Lieu of Cash($)"],
     ["72,000", "60,006"], (72000, 60006)),
    (["Fees Earned and Paid in Cash(1) ($)", "Cash Fees Elected to be Paid in Stock(2) ($)"],
     ["41,940", "41,875"], (41940, 41875)),  # CVS
    # C : la seconde colonne est vide, aucun jeton n'était servi.
    (["Fees Earned or Paid in Cash ($)(1)", "Other Fees Earned or Paid in Cash ($)"],
     ["$210,833", "—"], (210833, None)),
    (["Fees Earned or Paid in Cash by the Company", "Fees Earned or Paid in Cash by West Bank"],
     ["$32,504", "$13,505"], (46009, None)),  # WTBA
])
def test_two_columns_of_fees_are_both_served(untitled_extractor, titles, cells, read):
    """D208-5 : edgartools ne garde que la dernière des deux."""
    total = f"{sum(int(c.strip('$').replace(',', '')) for c in cells if c != '—'):,}"
    page = _board_page(["Board Member", *titles, "All Other Compensation ($)", "Total ($)"],
                       ["Brett Biggs", *cells, "—", total], ["Bryan Hunt", "285,000", "—", "—", "285,000"],
                       title="Director Compensation")
    assert _board(untitled_extractor, page) == [
        ("Brett Biggs", *read, int(total.replace(",", ""))), ("Bryan Hunt", 285000, None, 285000)]


@pytest.mark.parametrize("headers, below", [
    (["Name", "Cash Retainer", "Total Fees Earned Paid in Cash or Stock Retainer"], []),  # CUZ
    (["Name", "Fees Earned", "Waived Fees Earned", "Total"], []),  # NESR : il y a renoncé
    (["Name", "Fees Earned or Paid in Cash", "Equity Retainer", "Total"], []),  # actions ou options ?
    (["Name", "Fees Earned or Paid in Cash", "Stock Awards", "Total"], []),  # une seule colonne
])
def test_fees_that_do_not_say_their_kind_are_left_alone(untitled_extractor, headers, below):
    assert governance._with_whole_fees(
        headers, [below, ["Ann Lee", "1,000", "2,000", "3,000"]],
        untitled_extractor._classify_dir_comp_column, untitled_extractor._parse_comp_dollar) is None


def test_an_equity_retainer_is_stock_when_the_line_below_says_so(untitled_extractor):
    """D208-5, GTE : 138 444 $ d'actions étaient servis comme des jetons en numéraire."""
    headers, _ = governance._with_whole_fees(
        ["", "Fees Earned orPaid in Cash($) (1)", "Equity Retainer", "Total ($)"],
        [["", "Stock Awards (2)"], ["Ann Lee", "1,000", "2,000", "3,000"]],
        untitled_extractor._classify_dir_comp_column, untitled_extractor._parse_comp_dollar)
    assert headers == ["", "Fees Earned orPaid in Cash($) (1)", "Stock Awards ($)", "Total ($)"]


def test_a_reread_board_changes_only_when_every_line_ties(untitled_extractor):
    """D208-5 : une colonne laissée de côté, et rien n'est réuni."""
    page = _board_page(["Name", "Fees Paid in Cash ($)", "Fees Paid in Stock ($)", "Perks ($)", "Total ($)"],
                       ["Ann Lee", "10,000", "20,000", "500", "30,500"],
                       ["Bo Ray", "15,000", "20,000", "500", "35,500"], title="Director Compensation")
    assert _board(untitled_extractor, page) == [("Ann Lee", 20000, None, 30500), ("Bo Ray", 20000, None, 35500)]


@pytest.mark.parametrize("header, rows, expected", [
    ('<tr><td>Name</td><td colspan="2">Fees Earned orPaid in Cash ($)</td></tr><tr><td></td><td>Cash1 ($)</td>'
     "<td>DeferredintoRestrictedStockUnits orOptions2, 5($)</td><td>StockAwards3, 5($)</td>"
     "<td>OptionAwards4, 5($)</td><td>Total ($)</td></tr>",  # SCHW
     [["Marianne C. Brown", "35,000", "150,000", "129,065", "86,009", "400,074"],
      ["Stephen A. Ellis", "—", "135,000", "129,065", "86,009", "350,074"]],
     [("Marianne C. Brown", 185000, 129065, 400074), ("Stephen A. Ellis", 135000, 129065, 350074)]),
    ("<tr><td>Name</td><td>Fees earnedor paid in cash($)</td><td>CommonStock($)</td>"
     "<td>TotalCompensation($)</td></tr>",  # MSEX
     [["Kim C. Hanemann", "80,000", "45,000", "125,000"], ["Amy B. Mansue", "81,667", "45,000", "126,667"]],
     [("Kim C. Hanemann", 80000, 45000, 125000), ("Amy B. Mansue", 81667, 45000, 126667)]),
    ("<tr><td></td><td>Fees earned or paid in cash $’000</td><td>Share Awards (i) $’000</td>"
     "<td>All Other Compensation (ii)$’000</td><td>Total$’000</td></tr>",  # CRH, rendu dans son unité
     [["R. Boucher", "478", "300", "28", "806"], ["S. Kelly", "168", "180", "–", "348"]],
     [("R. Boucher", 478, 300, 806), ("S. Kelly", 168, 180, 348)]),
])
def test_a_board_under_its_total_is_reread_by_groups(untitled_extractor, header, rows, expected):
    """D210-6 : une colonne tue laissait chaque administrateur sous son total."""
    import lxml.html

    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    page = lxml.html.fromstring(
        f"<html><body><p>Director Compensation</p><table>{header}{body}</table></body></html>")
    assert _board(untitled_extractor, page) == expected


def test_a_total_the_issuer_gets_wrong_changes_nothing(untitled_extractor):
    """D210-6, PODD : 14 443 + 149 306 publiés, et un total de 149 306."""
    page = _board_page(["Name", "Fees Earnedor Paid inCash", "StockAwards(1)", "Total"],
                       ["Luciana Borio", "$92,500", "$249,738", "$342,238"],
                       ["Katharin S. Dyer", "$62,500", "$165,000", "$277,500"],  # LQDT
                       ["Robert L. Huffines", "$14,443", "$149,306", "$149,306"], title="Director Compensation")
    assert _board(untitled_extractor, page) == [
        ("Luciana Borio", 92500, 249738, 342238), ("Katharin S. Dyer", 62500, 165000, 277500),
        ("Robert L. Huffines", 14443, 149306, 149306)]


def test_a_dollar_sign_before_three_zeros_is_a_unit():
    """D208-5, SDOT : « $’000 » sous chaque intitulé, et 65 $ servis pour 65 000."""
    rows = [{"name": "Stephen A. Spanos", "total": 65}]
    assert governance.published_in_thousands(rows, "Total $’000 $’000 Stephen A. Spanos 27 4 — 65 Jeff Carl")
    assert not governance.published_in_thousands(rows, "Total ($) $1,000 Stephen A. Spanos 27 4 — 65 Jeff Carl")


@pytest.mark.parametrize("before, after, kept", [
    ((4315, None), (43750, 87163), True),  # CHRW : le total manquait aussi
    ((4315, 87163), (43750, 87163), True),
    ((4315, 87163), (43750, 90000), False),  # un total servi ne change jamais
    ((4315, 87163), (40000, 87163), False),  # la ligne relue ne tombe pas sur son total
    ((43750, 87163), (43750, 87163), False),
])
def test_a_reread_table_must_fall_on_the_total_already_served(untitled_extractor, before, after, kept):
    def row(values):
        return [untitled_extractor.DirectorCompEntry(
            name="James J. Barber, Jr.", fees_earned=43413, stock_awards=values[0], total=values[1])]

    assert governance._corrects_directors(row(before), row(after)) is kept


def test_the_second_line_of_a_person_is_not_a_director(untitled_extractor):
    """D210-5, AIM : la fonction est écrite sous le nom, devant l'exercice précédent."""
    page = _board_page(
        ["Name and Title of Director", "Fees Earned or Paid in Cash $", "Stock Award $",
         "All Other Compensation As Director $", "Total $"],
        ["W. Mitchell", "41,666", "26,036", "—", "67,702"],
        ["Chairman of the Board", "109,375", "15,625", "—", "125,000"], title="Director Compensation")
    assert _board(untitled_extractor, page) == []


def test_an_amount_is_never_served_as_a_name(untitled_extractor):
    """D210-5, METC : « Name » est écrit deux cases à droite des noms."""
    import lxml.html

    cells = (["", "", "Name", "", "Fees Earned or Paid in Cash ($)", "", "Stock Awards ($)", "", "Total ($)"],
             ["Patrick C. Graney III(3)", "", "$112,500", "", "$160,832", "", "$273,332", "", ""],
             ["Richard M. Whiting(2)", "", "$150,000", "", "$103,594", "", "$253,594", "", ""])
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in cells)
    page = lxml.html.fromstring(
        f"<html><body><p>Director Compensation Table</p><table>{body}</table></body></html>")
    assert not [e.name for e in untitled_extractor.extract_director_compensation(page) or []
                if "$" in e.name]


@pytest.mark.parametrize("headers, counted", [
    (["Stock Awards (#)", "Stock Awards ($)"], {0}),
    (["Stock Awards(2)(3) #", "Total ($)"], set()),  # SGI : la seule colonne, en dollars
    (["Stock Awards ($)", "Total(#)"], set()),  # MHK : « # » par erreur, c'est bien le total
    (["Stock Awards", "Total Number of Outstanding Equity Awards ($)"], set()),  # HGV : D204
    (["Stock Awards", "Aggregate Number of Stock Awards Outstanding"], {1}),  # CTSH
    (["Stock Awards ($) (number of shares in note 2)", "Total"], set()),
])
def test_only_a_title_that_counts_is_set_aside(untitled_extractor, headers, counted):
    classify = untitled_extractor._classify_dir_comp_column
    assert governance._counted_columns(headers, classify) == counted


def test_directors_already_served_are_never_read_again(monkeypatch):
    served = [SimpleNamespace(name="Ann Lee")]
    # D210-3 : le lecteur ajoute aussi deux motifs de colonne ; une liste vide
    # suffit, les motifs eux-mêmes sont jugés sur le vrai module plus bas.
    extractor = SimpleNamespace(_DIR_COMP_COLUMN_PATTERNS=[],
                                _find_section_table=None, _extract_table_grid=None,
                                extract_director_compensation=lambda tree: served)
    monkeypatch.setattr(governance, "_director_grid",
                        lambda *a: pytest.fail("relu alors qu'il est servi"))
    governance.read_director_tables(extractor)
    assert extractor.extract_director_compensation(object()) is served


def _fresh_extractor():
    import importlib

    from edgar.proxy import html_extractor

    for name in [n for n in vars(html_extractor) if n.startswith("_reads_")]:
        delattr(html_extractor, name)
    return importlib.reload(html_extractor)


def _unsettled_reading(symbol, table):
    """Le tableau gelé d'un titre : lignes d'avant, d'après, intitulés (D208-2)."""
    from scripts import measure_cases_voisines as cases
    from scripts.measure_attributions_non_precisees import read

    _fresh_extractor()
    return read(table, next(g for s, t, g in cases._seen() if s == symbol and t == table))


@pytest.mark.parametrize("symbol, table, total, amount, titles", [
    ("ORI", "directors", 270000, 75000, ["Equity Awards"]),
    ("BRKR", "directors", 258449, 165032, ["Equity Awards"]),
    ("NMRK", "executives", 27659664, 20000000, ["Equity Awards"]),  # « (e)Equity Awards »
    ("GLPI", "executives", 14853214, 9034850,  # deux colonnes, leur somme
     ["Service-Based Awards", "Performance-BasedAwards"]),
])
def test_an_unsettled_award_has_its_own_field(symbol, table, total, amount, titles):
    """`docs/phase0/attributions-non-precisees.md` : ni actions ni options."""
    before, after, found = _unsettled_reading(symbol, table)
    row = next(r for r in after if r["total"] == total)
    assert (row["equity_awards"], found) == (amount, titles)
    assert row["stock_awards"] is None
    assert [{k: v for k, v in r.items() if k != "equity_awards"} for r in after] == before


def test_an_award_that_does_not_settle_the_total_is_not_served():
    """EPD : le salaire « CashSalary » n'est pas lu, rien ne prouve l'attribution."""
    _, after, titles = _unsettled_reading("EPD", "executives")
    assert after and not any(r["equity_awards"] for r in after) and titles == []
    _, after, _ = _unsettled_reading("USNA", "executives")  # total imprimé faux de 100 $
    amounts = {(r["name"], r["year"]): r["equity_awards"] for r in after}
    assert amounts["G. Douglas Hekking", 2025] is None
    assert amounts["G. Douglas Hekking", 2024] == 830787


@pytest.mark.parametrize("title, unsettled", [
    ("Equity Awards", True), ("Equity-Based Awards", True), ("Equity Grant", True),
    ("Stock- Based Compensation", True), ("Service-Based Awards", True),
    ("Option and Equity Awards", True),
    ("Awards", False), ("Stock Awards", False), ("Option Awards", False),
    ("Non-Equity Incentive Plan Compensation", False), ("Equity Awards (#)", False),
    ("All Other Compensation", False), ("Performance-Based Non-Equity Compensation", False),
])
def test_only_a_title_that_settles_nothing_is_unsettled(title, unsettled):
    assert bool(governance._UNSETTLED_TITLE.fullmatch(title)) is unsettled


def test_the_payload_carries_the_award_in_dollars_and_its_title(monkeypatch):
    """D208-2, de la page au payload, dans un tableau publié en milliers."""
    import sys

    import pandas as pd

    extractor = _fresh_extractor()
    page = _board_page(
        ["Name", "Fees Earned or Paid in Cash ($)", "Equity Awards ($)(1)", "Total ($)"],
        ["Ann Lee", "105", "200", "305"], ["Bo Ray", "130", "—", "130"],
        title="Director Compensation (in thousands)")
    statement = _Statement()
    statement._html_tree = page
    statement.director_compensation_table = pd.DataFrame([
        {"name": "Ann Lee", "fees_earned": 105, "total": 305},
        {"name": "Bo Ray", "fees_earned": 130, "total": 130}])
    _patch_edgar(monkeypatch, statement)
    monkeypatch.setitem(sys.modules, "edgar.proxy", SimpleNamespace(html_extractor=extractor))
    monkeypatch.setitem(sys.modules, "edgar.proxy.html_extractor", extractor)
    try:
        payload = _fetch_governance_sync("ORI", dict(SELECTION), _Limiter())
    finally:
        monkeypatch.undo()  # `reload` veut le vrai paquet
        _fresh_extractor()
    directors = payload["director_compensation"]
    assert directors["published_in_thousands"] is True
    assert [r["equity_awards"] for r in directors["rows"]] == [200000, None]
    assert directors["equity_awards_titles"] == ["Equity Awards"]
    executives = payload["executive_compensation"]
    assert executives["equity_awards_titles"] == []
    assert executives["rows_not_read"] is None  # D203-5 : la page n'a pas de tableau de paie
    assert {r["equity_awards"] for r in executives["rows"]} == {None}


_TALL_HEADER = [  # LHX : « Change in / Pension / Value and / Nonqualified / Deferred / Compensation / Earnings »
    ["", "", "", "", "", "", "", "Change in", "", ""],
    ["", "", "", "", "", "", "", "Pension", "", ""],
    ["", "", "", "", "", "", "", "Value and", "", ""],
    ["", "", "", "", "", "", "Non-Equity", "Nonqualified", "", ""],
    ["", "", "", "", "", "", "Incentive", "Deferred", "", ""],
    ["", "", "", "", "Stock", "Option", "Plan", "Compensation", "All Other", ""],
    ["Name and", "", "Salary", "Bonus", "Awards", "Awards", "Compensation", "Earnings", "Compensation", "Total"],
    ["Principal Position*", "Year", "$(1)", "$(2)", "$(3)", "$(4)", "$(5)", "$", "$(6)", "$"],
]


def _tall_page(*rows: list[str], blanks: int, gap: bool = True) -> Any:
    import lxml.html

    empty = [[""] * 10] * blanks
    grid = [*empty, *_TALL_HEADER, *[[""] * 10] * gap, *rows]
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in grid)
    return lxml.html.fromstring(
        f"<html><body><p>Summary Compensation Table</p><table>{body}</table></body></html>")


_KUBASIK = [["Christopher Kubasik", "2025", "1,550,000", "—", "11,028,701", "3,543,778", "6,200,000", "—",
             "3,295,111", "25,617,590"],
            ["Chairman and Chief Executive Officer", "2024", "1,582,788", "—", "10,454,281", "3,375,010",
             "4,185,000", "—", "1,242,144", "20,839,223"]]


def test_a_header_eleven_lines_tall_no_longer_hides_the_pay_table(untitled_extractor):
    """D203-10, LHX : deux lignes vides, huit d'intitulés, une vide ; la première ligne chiffrée est la douzième."""
    entries = untitled_extractor.extract_summary_compensation(_tall_page(*_KUBASIK, blanks=2))
    assert [(e.name, e.year, e.stock_awards, e.total) for e in entries or []] == [
        ("Christopher Kubasik", 2025, 11028701, 25617590), ("Christopher Kubasik", 2024, 10454281, 20839223)]


def test_a_name_alone_on_its_line_under_a_tall_header_is_read(untitled_extractor):
    """D203-10, ANDE : une ligne vide, l'en-tête, le nom seul, le poste dessous, puis les exercices sans nom."""
    rows = [["William E. Krueger", *[""] * 9], ["President and Chief Executive Officer", *[""] * 9],
            ["", "2025", "1,000,000", "—", "3,063,337", "—", "1,183,800", "—", "225,402", "5,472,539"],
            ["", "2024", "961,346", "—", "2,089,787", "—", "1,109,937", "—", "674,129", "4,835,199"]]
    entries = untitled_extractor.extract_summary_compensation(_tall_page(*rows, blanks=1, gap=False))
    assert [(e.name, e.year, e.total) for e in entries or []] == [
        ("William E. Krueger", 2025, 5472539), ("William E. Krueger", 2024, 4835199)]


def test_a_header_taller_than_the_limit_is_still_not_read(untitled_extractor):
    """La limite reste une limite : trois lignes vides de plus, et la grille n'est plus vue."""
    assert not untitled_extractor.extract_summary_compensation(_tall_page(*_KUBASIK, blanks=5))


_YEAR_FIRST = ["Fiscal Year", "Salary ($)", "Stock Awards ($)", "All Other Compensation ($)", "Total ($)"]
_AVRIL = (["Matthew E. Avril Chief Executive Officer", "", "", "", ""],
          ["2025", "115,385", "2,552,725", "1,326,306", "3,994,416"],
          ["John E. Geller, Jr. Former President", "", "", "", ""],
          ["2025", "888,462", "5,599,984", "7,855,686", "14,344,132"],
          ["2024", "990,266", "4,800,012", "1,647,483", "7,437,761"])


def test_a_far_table_headed_by_the_year_is_found_without_a_name_column(untitled_extractor):
    """D203-11, VAC : « Fiscal Year » en première colonne, le nom seul sur sa ligne au-dessus."""
    found = untitled_extractor.extract_summary_compensation(_pay_page([_YEAR_FIRST], *_AVRIL))
    assert [(e.name, e.year, e.stock_awards, e.total) for e in found or []] == [
        ("Matthew E. Avril", 2025, 2552725, 3994416), ("John E. Geller, Jr.", 2025, 5599984, 14344132),
        ("John E. Geller, Jr.", 2024, 4800012, 7437761)]


def test_a_far_table_without_a_name_column_nor_the_year_first_is_still_not_read(untitled_extractor):
    """La garde de D201 reste : sans « Name », seul l'exercice en première colonne ouvre le tableau."""
    header = [_YEAR_FIRST[1], _YEAR_FIRST[0], *_YEAR_FIRST[2:]]
    rows = [[r[1], r[0], *r[2:]] for r in _AVRIL]
    assert not untitled_extractor.extract_summary_compensation(_pay_page([header], *rows))


_OFIX = [["Massimo Calafiore - President and", "2025", "848,322", "—", "6,445,576", "16,141", "7,310,039"],
         ["Chief Executive Officer", "2024", "793,269", "—", "9,498,774", "337,911", "10,629,954"],
         ["Julie Andrews - Chief Financial Officer", "2025", "488,428", "—", "2,513,265", "16,151", "3,017,844"],
         ["", "2024", "447,596", "—", "2,396,964", "323,051", "3,167,611"],
         ["J. Andrés Cedrón - Chief Legal Officer", "2025", "483,287", "—", "1,361,547", "213,130", "2,057,964"],
         ["", "2024", "325,385", "—", "2,038,386", "879", "2,364,650"],
         ["Patrick Fisher - President, Global", "2025", "462,721", "150,000", "1,154,659", "29,526", "1,796,906"]]
_OFIX_HEADER = ["Name and Principal Position", "Year", "Salary ($)", "Bonus ($)", "Stock Awards ($)",
                "All Other Compensation ($)", "Total ($)"]


@pytest.mark.parametrize(("other", "unread", "served"), [
    ("15,104", None, True),  # 1 811 918 imprimés sous 1 811 906 : l'émetteur additionne mal, de 12 $
    # D203-15 : 1 811 814 sous 1 811 906, refusé jusque-là comme une colonne non lue. Il n'y en a
    # aucune ici, chaque montant imprimé est servi (HCAT) ; la garde tient quand il y en a une :
    ("15,000", None, True),
    ("15,000", "92", False),
])
def test_a_far_table_with_one_row_misadded_by_the_issuer_is_served_as_published(
        untitled_extractor, other, unread, served):
    """D203-11, OFIX : sept lignes justes sur huit ; le tableau lointain était refusé en bloc."""
    mcpherron = ["Aviva McPherron - President, Global", "2025", "447,297", "—", "1,349,517", other,
                 "1,811,906"]
    header, rows = _OFIX_HEADER, [*_OFIX, mcpherron]
    if unread:
        header = [*header[:6], "Tax Gross-Ups", header[6]]
        rows = [[*row[:6], unread if row is mcpherron else "—", row[6]] for row in rows]
    page = _pay_page([header], *rows)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert len(found) == (8 if served else 0)
    if served:
        assert (found[-1].name, found[-1].other_compensation, found[-1].total) == (
            "Aviva McPherron", int(other.replace(",", "")), 1811906)
        assert governance.unread_pay_rows([vars(e) for e in found], untitled_extractor, page) == 0


@pytest.mark.parametrize(("tying", "served"), [(4, True), (3, False)])
def test_misadded_rows_are_one_in_three_at_most_in_a_far_table(untitled_extractor, tying, served):
    """Une ligne sur trois au plus : quatre justes portent deux lignes fausses, trois non.

    C'était une sur quatre avant D203-21. La limite vidait SYBT (cinq totaux de 2025 mal additionnés
    sur quinze lignes) et CBNK, alors que chaque montant imprimé y est servi ; elle ne cède que
    quand TOUTES les lignes hors total sont prouvées telles qu'imprimées.
    """
    off = [["Aviva McPherron - President", "2025", "447,297", "—", "1,349,517", "15,104", "1,811,906"],
           ["Max Reinhardt - Senior Officer", "2025", "400,000", "—", "100,000", "10,012", "510,000"]]
    found = untitled_extractor.extract_summary_compensation(
        _pay_page([_OFIX_HEADER], *_OFIX[:tying], *off)) or []
    assert len(found) == (tying + 2 if served else 0)


def _targets_then_pay_page(targets):
    """ALNT : la phrase qui cite le tableau, le tableau des cibles de prime, puis le vrai, loin."""
    import lxml.html

    def table(grid):
        return "<table>" + "".join(
            "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in grid) + "</table>"

    return lxml.html.fromstring(
        "<html><body><div>See the Summary Compensation Table below.</div>"
        f"{table(targets)}{'<table></table>' * 10}<div>Summary Compensation Table</div>"
        f"{table([_PLAIN, *_WARZALA])}</body></html>")


_ALNT_TARGETS = [["Name", "Percentage of Base Salary", "Service-Based Awards (#)"],
                 ["Richard S. Warzala", "75.0%", "23,370"], ["James A. Michaud", "22.5%", "3,649"]]
_WARZALA = (["Richard S. Warzala President", "2025", "740,000", "2,790,820", "3,530,820"],
            ["James A. Michaud Chief Financial Officer", "2025", "385,000", "541,819", "926,819"])


def _table_read(extractor, page):
    table = extractor._find_section_table(
        page, ["summary compensation table"], [], extractor._score_sct_table)
    return table is not None and "3,530,820" in table.text_content()


def test_a_targets_table_without_year_nor_total_does_not_hide_the_pay_table(untitled_extractor):
    """D203-12, ALNT : edgartools retenait les cibles de prime, qui ne rendent aucune ligne.

    Chez ALNT, la relecture de D191 perd une ligne de Michaud et refuse le tableau : c'est la
    recherche par titre de D188 qui le sert (13 lignes). Le test porte sur le tableau choisi.
    """
    page = _targets_then_pay_page(_ALNT_TARGETS)
    assert _table_read(untitled_extractor, page)
    assert [(e.name, e.total) for e in untitled_extractor.extract_summary_compensation(page)] == [
        ("Richard S. Warzala", 3530820), ("James A. Michaud", 926819)]


def test_a_found_table_that_names_a_total_is_still_the_one_read(untitled_extractor):
    """La règle ne joue que sans « year » ni « total » : un tableau qui en porte un reste celui lu."""
    targets = [[*_ALNT_TARGETS[0], "Total"], *(row + ["1"] for row in _ALNT_TARGETS[1:])]
    assert not _table_read(untitled_extractor, _targets_then_pay_page(targets))


# NUTX, circulaire 2026, recopiée : les intitulés AU-DESSUS de « Name / Year ».
_NUTX_TITLES = ["", "", "Salary", "Stock (8)", "Bonus", "Option Awards", "All Other Compensation (7)", "Total"]
_NUTX_UNITS = ["Name and Principal Position", "Year", "($)", "($)", "($)", "($)", "($)", "($)"]
_NUTX = (["Thomas T. Vo", "2025", "1,000,000", "669,950", "504,880", "—", "22,590", "2,197,420"],
         ["Chief Executive Officer(1)", "2024", "557,692", "81,000", "—", "—", "23,522", "662,214"],
         ["", "2023", "1,000,000", "—", "—", "—", "20,395", "1,020,395"],
         ["Warren Hosseinion", "2025", "755,100", "505,905", "382,430", "—", "61,986", "1,705,421"],
         ["President (2)", "2024", "755,100", "61,163", "—", "—", "49,669", "865,932"],
         ["", "2023", "711,537", "—", "—", "—", "24,489", "736,026"],
         ["Jon Bates", "2025", "350,000", "239,669", "279,880", "", "54,656", "923,205"],
         ["Chief Financial Officer(3)", "2024", "324,677", "29,746", "—", "—", "53,156", "407,579"],
         ["", "2023", "300,000", "69,505", "—", "—", "49,241", "418,746"],
         ["Michael Chang", "2025", "394,231", "167,488", "129,880", "—", "24,986", "716,585"],
         ["Chief Medical Officer 6)", "2024", "250,000", "20,250", "—", "—", "28,626", "298,876"],
         ["", "2023", "250,000", "—", "—", "—", "22,809", "272,809"])


def _titled_page(*rows):
    """Le tableau suit son titre, comme chez NUTX."""
    import lxml.html

    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return lxml.html.fromstring(
        f"<html><body><div>Summary Compensation Table</div><table>{body}</table></body></html>")


def test_titles_above_name_and_year_are_stacked_when_nothing_is_served(untitled_extractor):
    """D203-13, NUTX : edgartools prenait la ligne des intitulés, sans l'exercice ; rien n'était servi.

    Jon Bates 2025 est imprimée 923 205 sous des cases qui font 924 205 : servie telle que
    publiée, onze lignes justes prouvant les colonnes.
    """
    page = _titled_page(_NUTX_TITLES, _NUTX_UNITS, *_NUTX)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.stock_awards, e.total) for e in found][:4] == [
        ("Thomas T. Vo", 2025, 669950, 2197420), ("Thomas T. Vo", 2024, 81000, 662214),
        ("Thomas T. Vo", 2023, None, 1020395), ("Warren Hosseinion", 2025, 505905, 1705421)]
    assert len(found) == 12
    rows = [vars(e) for e in found]
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 1
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


def test_a_share_count_above_name_and_year_is_not_read_as_awards(untitled_extractor):
    """« Stock (#) » compte des actions : la colonne reste non lue, et le tableau n'est pas servi."""
    titles = [c.replace("Stock (8)", "Stock (#)") for c in _NUTX_TITLES]
    assert not untitled_extractor.extract_summary_compensation(_titled_page(titles, _NUTX_UNITS, *_NUTX))


# BB, circulaire 2026, recopiée : une case par « colspan=3 », le nom absent des exercices antérieurs.
def _bb_row(*cells):
    return [c for cell in cells for c in (cell, "", "")]


_BB_TITLES = _bb_row("Name andPrincipal Position", "Year2", "Salary ($)", "Bonus3, 4, 5 ($)", "Equity Awards6 ($)",
                     "Non-equity Incentive Plan Compensation ($)", "All Other Compensation7 ($)", "Total ($)")
_BB = (_bb_row("John GiamatteoChief Executive Officer and President, Secure Communications", "2026", "700,000", "–",
               "6,699,999", "887,723", "10,023", "8,297,745"),
       _bb_row("2025", "700,000", "–", "–", "706,051", "11,154", "1,417,205"),
       _bb_row("2024", "600,328", "–", "7,499,993", "304,0868", "12,926", "8,417,333"),
       _bb_row("Phil KurtzChief Legal Officer and Head of Government Affairs", "2026", "385,354", "–", "619,972",
               "366,522", "11,836", "1,383,685"),
       _bb_row("2025", "331,753", "148,876", "–", "250,966", "12,673", "744,268"),
       _bb_row("2024", "326,951", "200,000", "395,623", "132,931", "11,444", "1,066,950"),
       _bb_row("JenniferArmstrong-OwenChief People Officer", "2026", "397,569", "–", "499,998", "335,921", "17,071",
               "1,250,559"),
       _bb_row("2025", "383,467", "129,058", "1,249,995", "205,571", "7,785", "1,975,876"),
       _bb_row("2024", "33,224", "–", "–", "–", "–", "33,224"))


def test_a_first_name_glued_to_the_surname_is_a_person(untitled_extractor):
    """D203-14, BB : prise pour la suite d'un poste, elle vidait le tableau entier."""
    page = _years_page(*_BB, header=_BB_TITLES)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.non_equity_incentive, e.total) for e in found] == [
        ("John Giamatteo", 2026, 887723, 8297745), ("John Giamatteo", 2025, 706051, 1417205),
        ("John Giamatteo", 2024, 304086, 8417333), ("Phil Kurtz", 2026, 366522, 1383685),
        ("Phil Kurtz", 2025, 250966, 744268), ("Phil Kurtz", 2024, 132931, 1066950),
        ("Jennifer Armstrong-Owen", 2026, 335921, 1250559), ("Jennifer Armstrong-Owen", 2025, 205571, 1975876),
        ("Jennifer Armstrong-Owen", 2024, None, 33224)]
    assert found[6].title == "Chief People Officer"
    rows, titles = governance.add_unsettled_awards([dict(vars(e)) for e in found], untitled_extractor, page, False)
    assert titles == ["Equity Awards"]
    assert [r["equity_awards"] for r in rows] == [6699999, None, 7499993, 619972, None, 395623, 499998, 1249995, None]
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


@pytest.mark.parametrize(("word", "above", "own", "name"), [
    ("JenniferArmstrong-Owen", "2024", "2026", "Jennifer Armstrong-Owen"),
    ("JenniferArmstrong-Owen", "2026", "2026", "Jennifer Armstrong-Owen"),
    ("JenniferArmstrong-Owen", None, "2026", "Jennifer Armstrong-Owen"),
    ("BlackRock", "2026", "2025", None),  # la suite du poste, sur un exercice plus ancien
    ("AlloVir’s", "2024", "2026", None),  # KLRS
    ("McDonald", "2024", "2026", None), ("Armstrong", "2024", "2026", None),
])
def test_glued_first_name(word, above, own, name):
    cell = f"{word}Chief People Officer"
    rows = [["Ann Lee", above, "1,000"]] if above else []
    assert governance._unglued_name(word, cell, [*rows, [cell, own, "1,000"]]) == name


def test_a_glued_word_without_its_year_is_not_a_person():
    """Le poste sur sa propre ligne, sans exercice : rien ne dit que c'est quelqu'un d'autre."""
    cell = "BlackRockPresident"
    assert governance._unglued_name("BlackRock", cell, [["Ann Lee", "2026", "1,000"], [cell, "", ""]]) is None


# HCAT, circulaire 2026, recopiée : Alger 2023 est imprimée 823 615 sous des cases qui font 769 615.
_HCAT_HEADER = ["Name and Principal Position", "Year", "Salary", "Bonus(1)", "Stock Awards(2)",
                "Nonequity Incentive Plan Compensation(3)", "All Other Compensation(4)", "Total"]
_HCAT = (["Daniel Burton(4), Chief Executive Officer", "2025", "525,000", "—", "3,444,040", "—", "22,119",
          "3,991,159"],
         ["", "2024", "525,000", "—", "4,685,318", "267,388", "16,435", "5,494,141"],
         ["Jason Alger, Chief Financial Officer", "2025", "353,125", "—", "1,623,106", "—", "12,241", "1,988,472"],
         ["", "2024", "338,333", "—", "826,581", "108,441", "13,800", "1,287,155"],
         ["", "2023", "217,250", "—", "495,014", "36,026", "21,325", "823,615"])


def test_a_row_the_issuer_totals_too_high_is_served_as_published(untitled_extractor):
    """D203-15, HCAT : chaque montant imprimé est servi, c'est l'émetteur qui additionne mal.

    Le tableau est loin de son titre, comme chez l'émetteur : juste dessous, il était déjà servi.
    """
    page = _pay_page([_HCAT_HEADER], *_HCAT)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.stock_awards, e.total) for e in found] == [
        ("Daniel Burton", 2025, 3444040, 3991159), ("Daniel Burton", 2024, 4685318, 5494141),
        ("Jason Alger", 2025, 1623106, 1988472), ("Jason Alger", 2024, 826581, 1287155),
        ("Jason Alger", 2023, 495014, 823615)]
    rows = [vars(e) for e in found]
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 1
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


def test_a_row_under_its_total_with_an_unread_column_still_refuses_the_table(untitled_extractor):
    """GERN : 54 000 $ imprimés sous un intitulé inconnu ; la ligne n'est pas servie comme entière."""
    rows = [[*row[:7], "54,000" if row[1] == "2023" else "—", row[7]] for row in _HCAT]
    page = _pay_page([[*_HCAT_HEADER[:7], "Tax Gross-Ups", "Total"]], *rows)
    assert not untitled_extractor.extract_summary_compensation(page)


# SMR, circulaire 2026, recopiée : « RSUs », et l'appel de note devant le montant.
_SMR_HEADER = ["Name and Principal Position", "Year", "Salary ($)", "Option Awards ($)(1)", "RSUs ($) (2)",
               "Non-equity Incentive plan compensation ($)(3)", "One-time bonus ($)(4)",
               "All other Compensation ($)(5)", "Total ($)"]
_SMR = (["John L. Hopkins", "2025", "632,615", "—", "2,899,987", "512,785", "—", "(6) 38,686", "4,084,073"],
        ["President and Chief", "2024", "613,817", "1,375,000", "1,000,000", "402,457", "—", "36,797", "3,428,071"],
        ["Executive Officer", "2023", "600,000", "—", "1,219,789", "425,700", "—", "34,731", "2,280,220"],
        ["", "2022", "600,000", "—", "1,576,472", "568,800", "450,000", "15,355", "3,210,627"],
        ["Clayton Scott", "2025", "426,172", "—", "1,200,000", "138,138", "—", "(9) 61,427", "1,825,737"],
        ["Chief Commercial", "2024", "414,390", "343,750", "250,000", "144,745", "—", "53,753", "1,206,638"],
        ["Officer", "2023", "401,905", "—", "591,637", "153,432", "—", "38,941", "1,185,915"],
        ["", "2022", "375,000", "—", "700,000", "192,322", "—", "37,456", "1,304,778"])


def test_restricted_units_are_read_when_nothing_is_served(untitled_extractor):
    """D203-15, SMR : D208 ne lisait « RSUs » que dans un tableau déjà servi."""
    page = _pay_page([_SMR_HEADER], *_SMR)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.bonus, e.stock_awards, e.other_compensation, e.total) for e in found] == [
        ("John L. Hopkins", 2025, None, 2899987, 38686, 4084073),
        ("John L. Hopkins", 2024, None, 1000000, 36797, 3428071),
        ("John L. Hopkins", 2023, None, 1219789, 34731, 2280220),
        ("John L. Hopkins", 2022, 450000, 1576472, 15355, 3210627),
        ("Clayton Scott", 2025, None, 1200000, 61427, 1825737),
        ("Clayton Scott", 2024, None, 250000, 53753, 1206638),
        ("Clayton Scott", 2023, None, 591637, 38941, 1185915),
        ("Clayton Scott", 2022, None, 700000, 37456, 1304778)]
    assert governance.unread_pay_rows([vars(e) for e in found], untitled_extractor, page) == 0


def test_a_count_of_restricted_units_is_not_read_as_awards(untitled_extractor):
    header = [c.replace("RSUs ($) (2)", "RSUs (#)") for c in _SMR_HEADER]
    assert not untitled_extractor.extract_summary_compensation(_pay_page([header], *_SMR))


@pytest.mark.parametrize(("cell", "amount"), [
    ("(6) 38,686", 38686), ("(12) $ 30,870", 30870), ("(6) 1,200,000", 1200000),
    ("38,686 (6)", 38686), ("(38,686)", -38686),
    ("(6)", None), ("(8) —", None), ("(6) 38,686 12,000", None),
])
def test_a_note_before_the_amount(untitled_extractor, cell, amount):
    assert untitled_extractor._parse_comp_dollar(cell) == amount


# VUZI, circulaire 2026, recopiée : « SalaryPaid ». Russell 2024 est imprimé 100 $ sous ses cases.
_VUZI_HEADER = ["Name and Principal Position", "Year", "SalaryPaid ($)", "Bonus or Commission (5) ($)",
                "OptionAward (6)(8) ($)", "StockAward (7)(8) ($)", "All Other Compensation ($)", "Total ($)"]
_VUZI = (["Paul Travers, President", "2025", "471,064", "28,750", "—", "919,416", "30,625", "1,449,855"],
         ["and Chief Executive Officer", "2024", "376,761", "21,563", "618,125", "—", "19,979", "1,036,428"],
         ["Grant Russell, Chief Financial", "2025", "435,340", "18,630", "—", "372,362", "31,912", "858,244"],
         ["Officer and Executive Vice President", "2024", "386,872", "13,736", "306,923", "—", "25,301", "732,732"],
         ["Peter Jameson, Chief Operating", "2025", "101,695", "21,994", "—", "—", "7,770", "131,459"],
         ["Officer (former)", "2024", "308,076", "16,216", "357,938", "—", "11,289", "693,519"],
         ["Chris Parkinson, President Enterprise Solutions", "2025", "103,844", "—", "—", "2,472,500", "5,525",
          "2,581,869"])


def test_a_salary_paid_is_the_salary(untitled_extractor):
    """D203-16, VUZI : chaque ligne manquait de son seul salaire, et rien n'était servi."""
    page = _pay_page([_VUZI_HEADER], *_VUZI)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.salary, e.total) for e in found] == [
        ("Paul Travers", 2025, 471064, 1449855), ("Paul Travers", 2024, 376761, 1036428),
        ("Grant Russell", 2025, 435340, 858244), ("Grant Russell", 2024, 386872, 732732),
        ("Peter Jameson", 2025, 101695, 131459), ("Peter Jameson", 2024, 308076, 693519),
        ("Chris Parkinson", 2025, 103844, 2581869)]
    rows = [vars(e) for e in found]
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 1
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


# ESCA, circulaire 2026, recopiée : Glazer a touché des jetons d'administrateur avant d'être dirigeant.
_ESCA_HEADER = ["Name and Principal Position", "Year", "Salary ($)", "Director Fees Earned or Paid in Cash ($)(1)",
                "Cash Bonus ($)", "Stock Awards ($)", "Non-Equity Incentive Plan Compensation ($)",
                "All Other Compensation($)", "Total ($)"]
_ESCA = (["Walter P. Glazer, Jr.", "2025", "140,635", "118,000", "-", "191,938", "100,000", "-", "550,573"],
         ["Former President & Chief Executive Officer", "2024", "515,000", "-", "-", "736,509", "414,469", "-",
          "1,665,978"],
         ["Patrick J. Griffin", "2025", "234,044", "-", "-", "82,690", "162,185", "9,242", "488,161"],
         ["Interim President & Chief Executive Officer", "2024", "200,318", "-", "-", "80,766", "123,814", "12,808",
          "417,706"])


def test_director_fees_paid_to_an_executive_do_not_empty_the_table(untitled_extractor):
    """D203-16, ESCA : les jetons ne sont rangés nulle part, `rows_off_total` compte la ligne."""
    page = _titled_page(_ESCA_HEADER, *_ESCA)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.salary, e.other_compensation, e.total) for e in found] == [
        ("Walter P. Glazer, Jr.", 2025, 140635, None, 550573), ("Walter P. Glazer, Jr.", 2024, 515000, None, 1665978),
        ("Patrick J. Griffin", 2025, 234044, 9242, 488161), ("Patrick J. Griffin", 2024, 200318, 12808, 417706)]
    rows = [vars(e) for e in found]
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 1
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


@pytest.mark.parametrize(("title", "fees"), [
    ("Tax Gross-Ups ($)", "118,000"),  # intitulé inconnu : D203-15 refuse, et refuse encore
    (_ESCA_HEADER[3], "117,000"),  # les jetons n'expliquent pas tout le manque
])
def test_money_the_director_fees_do_not_explain_still_refuses(untitled_extractor, title, fees):
    page = _pay_page([[*_ESCA_HEADER[:3], title, *_ESCA_HEADER[4:]]],
                     [*_ESCA[0][:3], fees, *_ESCA[0][4:]], *_ESCA[1:])
    assert not untitled_extractor.extract_summary_compensation(page)


# IP, circulaire 2026, recopiée : seule Roman a une indemnité. Sans la case du nom, la ligne glisse à gauche.
_IP_HEADER = ["Name and Principal Position", "Year", "Salary($)", "Bonus($)(1)", "StockAwards($)(2)",
              "Non-EquityIncentiveCompensation($)(3)",
              "Change inPension Value andNonqualifiedDeferredCompensationEarnings($)(4)", "Severance ($)",
              "All OtherCompensation($)(5)", "Total($)"]
_IP = (["Andrew K. Silvernail(6)CEO and Chairman of the Board (Principal Executive Officer)", "2025", "1,000,000", "—",
        "12,174,818", "1,318,500", "—", "—", "345,006", "14,838,324"],
       ["2024", "666,667", "—", "17,193,607", "1,791,000", "—", "—", "1,081,296", "20,732,570"],
       ["2023", "—", "—", "—", "—", "—", "—", "—", "—"],
       ["Joy N. Roman(6)Former Senior Vice President, Chief People and Strategy Officer", "2025", "259,423",
        "500,000", "3,199,295", "216,667", "—", "1,635,000", "206,167", "6,016,552"],
       ["2024", "—", "—", "—", "—", "—", "—", "—", "—"])


def test_a_severance_column_is_other_compensation(untitled_extractor):
    """D203-17, IP : l'article 402(c)(2)(ix)(D) met l'indemnité de départ dans « All Other Compensation »."""
    page = _pay_page([_IP_HEADER], *_IP)
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.bonus, e.other_compensation, e.total) for e in found if e.total] == [
        ("Andrew K. Silvernail", 2025, None, 345006, 14838324),
        ("Andrew K. Silvernail", 2024, None, 1081296, 20732570),
        ("Joy N. Roman", 2025, 500000, 1841167, 6016552)]
    rows = [vars(e) for e in found]
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 0
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


@pytest.mark.parametrize(("title", "amount"), [
    ("Severance Tax Refund ($)", "1,635,000"),  # une taxe pétrolière, pas une indemnité
    ("Bonus Under Severance Plan ($)", "1,635,000"),
    (_IP_HEADER[7], "1,600,000"),  # l'indemnité n'explique pas tout le manque
])
def test_money_the_severance_does_not_explain_still_refuses(untitled_extractor, title, amount):
    roman = [*_IP[3][:7], amount, *_IP[3][8:]]
    page = _pay_page([[*_IP_HEADER[:7], title, *_IP_HEADER[8:]]], *_IP[:3], roman, _IP[4])
    assert not untitled_extractor.extract_summary_compensation(page)


def test_two_severance_columns_are_left_alone():
    """Deux colonnes : rien ne dit laquelle est comprise dans l'autre."""
    grid = [["Name", "Year", "Severance ($)", "Severance Payments ($)", "All Other Compensation ($)", "Total ($)"],
            ["Ann Lee", "2025", "1,000", "2,000", "3,000", "6,000"]]
    def classify(title):
        return "other_compensation" if "Other" in title else None
    assert governance._with_severance(grid, classify, None) is grid


@pytest.mark.parametrize("title", [
    "2025 Summary Compensation",  # PCAR
    "Summary Compensation",  # RBC
    "Summary of Executive Compensation",  # COFS
    "Summary of Compensation Table",  # DOMH
    '2025 Summary Compensation Table ("SCT")',  # CVGI
    "Summary Compensation Table (“SCT”)",
])
def test_a_title_without_the_word_table_is_read(untitled_extractor, title):
    """D203-19 : le compte des lignes non lues voit le même tableau."""
    page = _pay_page([_PLAIN], _ANN_2026, title=title)
    found = untitled_extractor.extract_summary_compensation(page)
    assert [(e.name, e.total) for e in found] == [("Ann Lee", 102000)]
    assert governance.unread_pay_rows([], untitled_extractor, page) == 1


@pytest.mark.parametrize("title", [
    "Executive Summary of Company Performance and Compensation Practices",  # PCAR
    "These amounts are included in the “Salary” column in the Summary Compensation table.",  # RBC
    "Narrative Disclosure to Summary of Compensation Table",  # DOMH
    "Summary Compensation Table Total for CEO",
    "Summary of Director Compensation",
])
def test_a_sentence_that_cites_the_table_is_not_its_title(title):
    assert not governance._LOOSE_TITLE.fullmatch(title.lower())


# CVGI, circulaire 2026, recopiée : la prime de Cheung 2025 est sous un intitulé collé.
_CVGI_HEADER = ["Name and Principal Position", "Year", "Salary ($)", "StockAwards ($) (2)",
                "Incentive PlanCompensation($) (3)", "DiscretionaryBonus($) (4)",
                "Change in Pension Value and Nonqualified Deferred Compensation Earnings ($) (5)",
                "All Other Compensation ($) (6)", "Total ($)"]
_CVGI = (["Andy Cheung (1)", "2025", "468,923", "208,302", "—", "90,833", "—", "10,367", "778,425"],
         ["Chief Financial Officer", "2024", "479,424", "368,420", "—", "—", "—", "13,800", "861,644"],
         ["", "2023", "450,000", "388,199", "506,903", "—", "—", "13,200", "1,358,302"])


def test_a_glued_discretionary_bonus_does_not_empty_the_table(untitled_extractor):
    page = _pay_page([['<div>2025 Summary Compensation Table ("SCT")</div>'], _CVGI_HEADER], *_CVGI, title="")
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.bonus, e.total) for e in found] == [
        ("Andy Cheung", 2025, 90833, 778425), ("Andy Cheung", 2024, None, 861644),
        ("Andy Cheung", 2023, None, 1358302)]
    rows = [vars(e) for e in found]
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 0
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


# NTRB, circulaire du 19/12/2025, recopiée : aucun titre ; l'émetteur additionne mal Sheridan 2024.
_NTRB_HEADER = ["Name and Principal Position", "Year", "Salary $", "Bonus Awards $", "Stock Awards $",
                "Option/ Awards(1)$", "Incentive Plan Compensation $", "Nonqualified Deferred Earnings $",
                "All Other Compensation $", "Total $"]
_NTRB = (["Gareth Sheridan,", "2025", "150,000", "—", "—", "203,368", "—", "—", "5,000", "358,368"],
         ["CEO(1)", "2024", "150,000", "—", "38,000", "82,110", "—", "—", "25,000", "285,110"],
         ["Serguei Melnik", "2025", "150,000", "—", "—", "203,368", "—", "—", "5,000", "358,368"],
         ["President", "2024", "150,000", "—", "—", "82,110", "—", "—", "25,000", "257,110"],
         ["Alan Smith", "2025", "154,000", "—", "—", "142,004", "—", "—", "5,000", "301,004"],
         ["Chief Operating Officer", "2024", "154,000", "—", "—", "42,720", "—", "—", "5,000", "201,720"],
         ["Gerald Goodman", "2025", "110,000", "—", "—", "147,584", "—", "—", "5,000", "262,584"],
         ["Chief Financial Officer", "2024", "110,000", "—", "—", "52,866", "—", "—", "30,000", "192,866"])
_NTRB_SENTENCE = "whom we refer to collectively as our “named executive officers”;"


def test_a_pay_table_announced_by_a_sentence_is_read(untitled_extractor):
    """D203-20 : aucun titre dans la circulaire, le tableau se reconnaît à ses intitulés."""
    page = _pay_page([_NTRB_HEADER], *_NTRB, title=_NTRB_SENTENCE)
    rows = [vars(e) for e in untitled_extractor.extract_summary_compensation(page) or []]
    assert len(rows) == 8
    assert [(r["name"], r["option_awards"], r["total"]) for r in rows[:2]] == [
        ("Gareth Sheridan", 203368, 358368), ("Gareth Sheridan", 82110, 285110)]
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 1  # tel que publié
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


@pytest.mark.parametrize("sentence", [
    "BOARD OF DIRECTORS COMPENSATION The following table sets forth a summary of compensation paid to our directors:",
    "The following table shows the target compensation of our named executive officers:",
    "The realized pay of our named executive officers was:",
])
def test_the_sentence_says_the_table_is_another_one(untitled_extractor, sentence):
    """ITP donne à ses administrateurs les intitulés de ses dirigeants."""
    page = _pay_page([_PLAIN], _ANN_2026, title=sentence)
    assert not untitled_extractor.extract_summary_compensation(page)
    assert governance.unread_pay_rows([], untitled_extractor, page) is None


# RMCO, circulaire du 15/05/2026, recopiée : chacun n'a que son salaire.
_RMCO_HEADER = ["Name and Principal Position", "Year", "Salary ($)", "Bonus ($)", "Stock Awards ($)",
                "Option Awards ($)", "All Other Compensation ($)", "Total ($)"]
_RMCO = (["Thomas Sauve", "2025", "100,000", "-0-", "-0-", "-0-", "-0-", "100,000"],
         ["Chief Executive Officer", "2024", "100,000", "-0-", "-0-", "-0-", "-0-", "100,000"],
         ["Amanda Kruse (1)", "2025", "100,000", "-0-", "-0-", "-0-", "-0-", "100,000"],
         ["Chief Financial Officer", "2024", "-0-", "-0-", "-0-", "-0-", "-0-", "-0-"])


def _spaced(row):
    """Une case vide entre deux colonnes, comme l'émetteur les publie."""
    return [c for cell in row for c in (cell, "")]


def _served_pay(extractor, page):
    return [vars(e) for e in extractor.extract_summary_compensation(page) or []]


def test_a_table_of_lone_salaries_is_read_by_rank(untitled_extractor):
    """D203-21 : aucune somme ne prouve les colonnes, le rang de chaque case les dit."""
    page = _pay_page([_spaced(_RMCO_HEADER)], *map(_spaced, _RMCO))
    rows = _served_pay(untitled_extractor, page)
    assert [(r["name"], r["year"], r["salary"], r["total"]) for r in rows if r["total"]] == [
        ("Thomas Sauve", 2025, 100000, 100000), ("Thomas Sauve", 2024, 100000, 100000),
        ("Amanda Kruse", 2025, 100000, 100000)]
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


@pytest.mark.parametrize("header, rows", [
    # Une case de moins que d'intitulés : le rang ne dit plus rien.
    (_RMCO_HEADER, [[*row[:3], "", *row[4:]] for row in _RMCO]),
    # Le seul montant est sous un intitulé qu'on ne reconnaît pas.
    (["Name and Principal Position", "Year", "Salary ($)", "Bonus ($)", "Stock Awards ($)", "Option Awards ($)",
      "Perquisites of the Spouse ($)", "Total ($)"],
     [[row[0], row[1], "-0-", "-0-", "-0-", "-0-", row[2], row[7]] for row in _RMCO]),
    # Le montant n'est pas le total.
    (_RMCO_HEADER, [[*row[:7], row[7].replace("100", "120")] for row in _RMCO]),
])
def test_lone_amounts_are_refused_when_the_rank_proves_nothing(untitled_extractor, header, rows):
    assert not _served_pay(untitled_extractor, _pay_page([_spaced(header)], *map(_spaced, rows)))


def test_other_annual_compensation_is_the_other_column(untitled_extractor):
    """D203-21 : CAPS, dont le directeur général n'est payé en 2024 que par cette colonne."""
    page = _pay_page(
        [["Name and Principal Position", "Year", "Salary(1)", "Bonus(2)", "Other Annual Compensation",
          "Nonqualified deferred compensation earnings", "Total Compensation"]],
        ["Matthew Lipman", "2025", "198,077", "-", "8,774", "-", "206,851"],
        ["CEO", "2024", "-", "-", "48,000", "-", "48,000"],
        ["Edward Schultz(3)", "2025", "238,760", "27,808", "-", "-", "266,568"],
        ["CFO", "2024", "216,161", "-", "-", "-", "216,161"])
    assert [(r["name"], r["other_compensation"], r["total"]) for r in _served_pay(untitled_extractor, page)] == [
        ("Matthew Lipman", 8774, 206851), ("Matthew Lipman", 48000, 48000),
        ("Edward Schultz", None, 266568), ("Edward Schultz", None, 216161)]


_ZEO = (["Timothy Bridgewater", "2025", "390,000", "—", "—", "—", "390,000"],
        ["Chairman, CEO", "2024", "260,000", "6,806,272", "—", "215,000", "7,281,272"],
        ["Cannon Holbrook CFO", "2025", "225,000", "578,250", "—", "25,000", "828,250"],
        ["", "2024", "135,577", "26,250", "—", "—", "161,827"],
        ["Stirling Adams GC", "2025", "290,000", "732,450", "—", "—", "957,450"],
        ["", "2024", "225,308", "26,250", "—", "119,785", "371,373"])
_ZEO_HEADER = ["Name and Principal Position", "Year", "Salary ($)", "Stock Awards ($)(1)",
               "Non-Equity Incentive Plan Compensation ($)", "All Other Compensation ($)", "Total ($)"]


def test_one_row_in_three_may_be_badly_added_when_all_are_printed_so(untitled_extractor):
    """D203-21 : ZEO additionne mal les deux lignes d'Adams ; elles sont servies telles quelles et comptées."""
    rows = _served_pay(untitled_extractor, _pay_page([_ZEO_HEADER], *_ZEO))
    assert len(rows) == 6
    assert (rows[4]["name"], rows[4]["salary"], rows[4]["stock_awards"], rows[4]["total"]) == (
        "Stirling Adams", 290000, 732450, 957450)
    assert governance.rows_off_total(rows, governance._COMPENSATION_COLUMNS) == 2


def test_half_the_rows_badly_added_empties_the_table(untitled_extractor):
    wrong = [*_ZEO[:3], ["", "2024", "135,577", "26,250", "—", "—", "171,827"], *_ZEO[4:]]
    assert not _served_pay(untitled_extractor, _pay_page([_ZEO_HEADER], *wrong))


def test_a_titled_table_keeps_the_others_out(untitled_extractor):
    """Une circulaire qui titre son tableau ne sert jamais un tableau sans titre à sa place."""
    import lxml.html

    page = _pay_page([_PLAIN], _ANN_2026, title="Our named executive officers:")
    page.body.append(lxml.html.fromstring("<div>Summary Compensation Table</div>"))
    page.body.append(lxml.html.fromstring("<table><tr><td>Reserved</td></tr></table>"))
    assert not untitled_extractor.extract_summary_compensation(page)


def test_shares_is_a_stock_column_when_the_table_proves_it(untitled_extractor):
    """MDBH, en milliers : « Shares » et « Options Awards »."""
    header = ["Name and Principal Position", "Year", "Salary", "Bonus", "Shares", "Options Awards",
              "All Other Compensation", "Total"]
    page = _pay_page([header], ["Mo Hayat,", "2025", "300", "-", "-", "1,000", "-", "1,300"],
                     ["Chief Legal Officer", "2024", "300", "-", "681", "152", "-", "1,133"],
                     title="Our named executive officers are (in thousands):")
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.stock_awards, e.option_awards, e.total) for e in found] == [
        ("Mo Hayat", 2025, None, 1000, 1300), ("Mo Hayat", 2024, 681, 152, 1133)]


def test_a_table_sorted_by_year_keeps_each_name(untitled_extractor):
    """NNVC : les deux dirigeants de 2026, puis les mêmes en 2025 ; titré ou non."""
    rows = (["Anil Diwan    President, Director, and CEO", "2026", "400,000", "40,052", "440,052"],
            ["Meeta Vyas    Chief Finacial Officer", "2026", "129,600", "5,845", "135,445"],
            ["Anil Diwan    President, Director, and CEO", "2025", "400,000", "49,834", "449,834"],
            ["Meeta Vyas    Chief Financial Officer", "2025", "129,600", "6,322", "135,922"])
    for title in ("Summary Compensation Table", "The following table reflects all forms of compensation:"):
        found = untitled_extractor.extract_summary_compensation(_pay_page([_PLAIN], *rows, title=title)) or []
        assert [(e.name, e.year, e.total) for e in found] == [
            ("Anil Diwan", 2026, 440052), ("Meeta Vyas", 2026, 135445),
            ("Anil Diwan", 2025, 449834), ("Meeta Vyas", 2025, 135922)]


def test_in_thousand_without_an_s_is_a_unit():
    """ROLR : « each element of compensation (in thousand) »."""
    rows = [{"name": "Ben Clemes", "total": 1669}]
    said = "each element of compensation (in thousand) paid to the named executive officers: Ben Clemes 2024 246 1,423 1,669"
    assert governance.published_in_thousands(rows, said)
    assert not governance.published_in_thousands(rows, said.replace("(in thousand)", ""))

def test_an_advisor_is_not_a_person(untitled_extractor):
    """REKR : « Strategic Advisor (3) » sous McCarthy est son poste."""
    page = _pay_page([_PLAIN], ["James K. McCarthy", "2018", "328,628", "11,000", "339,628"],
                     ["Strategic Advisor (3)", "2017", "293,231", "8,931", "302,162"], title="Our named executive officers:")
    found = untitled_extractor.extract_summary_compensation(page) or []
    assert [(e.name, e.year, e.total) for e in found] == [
        ("James K. McCarthy", 2018, 339628), ("James K. McCarthy", 2017, 302162)]


# ── D203-23 : un point tapé à la place de la virgule ────────────────

_BOARD_HEADER = ["Name", "Fees Earned or Paid in Cash ($)", "Stock Awards ($)", "All Other Compensation ($)", "Total ($)"]


def test_a_point_typed_for_the_comma_is_a_thousand(untitled_extractor):
    """SYBT : « 71.400 » était servi 71 $, pour un total de 126 565."""
    page = _pay_page([_BOARD_HEADER], ["Arvin", "71.400", "54,000", "1,165", "126,565"],
                     ["Bickel", "73,125", "54,000", "1,165", "128,290"], title="Director Compensation Table")
    found = untitled_extractor.extract_director_compensation(page)
    assert [(e.name, e.fees_earned, e.total) for e in found] == [("Arvin", 71400, 126565), ("Bickel", 73125, 128290)]


def test_a_total_typed_with_a_point_is_a_thousand_too(untitled_extractor):
    """CSBB : c'est le total qui est mal écrit, et l'émetteur l'additionne à 10 $ près."""
    page = _pay_page([_PLAIN], ["Ann Lee", "2025", "330,000", "47,500", "377,500"],
                     ["", "2024", "330,000", "47,500", "377.490"], ["", "2023", "300,000", "40,000", "340,000"],
                     ["", "2022", "300,000", "30,000", "330,000"])
    found = untitled_extractor.extract_summary_compensation(page)
    assert [e.total for e in found] == [377500, 377490, 340000, 330000]


@pytest.mark.parametrize(("row", "read"), [
    (["Arvin", "$ 71.400", "54,000"], ["Arvin", "$ 71,400", "54,000"]),
    (["Arvin", "71.400", "54.000"], ["Arvin", "71.400", "54.000"]),  # rien ne dit la virgule
    (["Arvin", "71.40", "54,000"], ["Arvin", "71.40", "54,000"]),  # des centimes
    (["Arvin", "0.400", "54,000"], ["Arvin", "0.400", "54,000"]),
])
def test_only_a_row_that_writes_commas_is_read_so(row, read):
    assert governance._with_typed_commas(row) == read


# ── D203-24 : des tableaux reconnus mais vides ──────────────────────

def test_retention_joins_the_bonus(untitled_extractor):
    """EVFM : 493 747 de prime et 450 000 de fidélisation en 2023, deux colonnes de numéraire."""
    page = _pay_page(
        [["Name and Principal Position", "Year Ended December 31,", "Salary", "Retention", "Bonus(1)",
          "All Other Compensation(2)", "Total"]],
        ["Saundra Pelletier", "2024", "579,828", "-", "579,828", "18,182", "1,177,838"],
        ["Chief Executive Officer", "2023", "560,338", "450,000", "493,747", "16,370", "1,520,455"])
    assert [(r["name"], r["bonus"], r["total"]) for r in _served_pay(untitled_extractor, page)] == [
        ("Saundra Pelletier", 579828, 1177838), ("Saundra Pelletier", 943747, 1520455)]


@pytest.mark.parametrize("title", ["Equity Bonus Awards", "Stock Bonus", "Performance Bonus", "Retention Awards", ""])
def test_only_cash_bonuses_are_added(title):
    """PWP : une prime en actions n'est pas du numéraire."""
    grid = [["Name", "Year", "Bonus ($)", title, "Total ($)"], ["Ann Lee", "2025", "10,000", "5,000", "15,000"]]
    assert governance._with_one_bonus(grid, None) is grid


_WARRANT_HEADER = ["Name and Principal Position", "Year", "Salary", "Bonus", "Stock Awards", "Option/ Warrant Awards", "Total"]
_WARRANT_ROWS = (["Brian R. Balbirnie", "2016", "185,000", "93,883", "-", "-", "278,883"],
                 ["Chief Executive Officer", "2015", "185,000", "-", "-", "-", "185,000"],
                 ["", "2014", "180,345", "-", "-", "-", "180,345"], ["", "", "", "", "", "", ""],
                 ["Steven Knerr", "2016", "151,000", "59,601", "-", "-", "210,601"],
                 ["Chief Financial Officer(1)", "2015", "139,037", "-", "84,800", "57,900", "281,737"])
_POLLARD = ["2014", "155,345", "9,939", "-", "-", "165,284"]


def test_who_left_earlier_keeps_his_own_pay(untitled_extractor):
    """ACCS : Pollard n'a que 2014, et sa paie sortait sous le nom de Knerr."""
    page = _pay_page([_WARRANT_HEADER], *_WARRANT_ROWS, [""] * 7, ["Wesley Pollard", *_POLLARD],
                     ["Chief Financial Officer(1)", *[""] * 6])
    rows = _served_pay(untitled_extractor, page)
    assert [(r["name"], r["year"], r["option_awards"], r["total"]) for r in rows[-2:]] == [
        ("Steven Knerr", 2015, 57900, 281737), ("Wesley Pollard", 2014, None, 165284)]
    assert len(rows) == 6


def test_a_title_after_a_gap_is_not_a_person():
    rows = [["Ann Lee", "2025"], ["", "2024"], ["", ""], ["Strategic Advisor", "2023"]]
    assert governance._names_after_a_gap(rows) == set()
    # Une ligne vide entre tous les exercices ne sépare pas les personnes.
    spaced = [["Ann Lee", "2025"], ["", ""], ["", "2024"], ["", ""], ["Claims North", "2023"]]
    assert governance._names_after_a_gap(spaced) == set()


def test_a_group_title_over_the_year_hides_nothing(untitled_extractor):
    """SURG : « Annual Compensation » au-dessus de « Year », et « -1 » pour l'appel de note (1)."""
    header = [["", "Annual Compensation", "", "", "", "Long-Term Compensation", "", ""],
              ["Name and", "", "", "", "Other Annual", "Restricted", "Securities", ""],
              ["Principal", "", "Salary", "Bonus", "Compensation", "Stock", "Underlying", "Total"],
              ["Position", "Year", "-1", "-2", "-3", "Awards", "Options", "Compensation"]]
    page = _pay_page(header, ["Kevin Brian Cox", "2022", "548,139", "375,250", "160,491", "-", "-", "1,083,880"],
                     ["CEO and Chairman", "2021", "733,862", "-", "38,231", "-", "-", "772,093"])
    assert [(r["name"], r["year"], r["salary"], r["bonus"], r["other_compensation"], r["total"])
            for r in _served_pay(untitled_extractor, page)] == [
        ("Kevin Brian Cox", 2022, 548139, 375250, 160491, 1083880),
        ("Kevin Brian Cox", 2021, 733862, None, 38231, 772093)]


def test_a_first_person_of_dashes_is_not_a_header(untitled_extractor):
    """TSGB : Teo n'est pas payé en 2025, son nom passait dans l'en-tête ; Chai gagne 710 $."""
    page = _pay_page([["Name and Principal Position", "Fiscal Year Ended June 30,", "", "Salary(1) ($)", "", "Total ($)"]],
                     ["Chong Teo(2)", "2025", "$", "—", "$", "—"],
                     ["Former Chief Executive Officer", "2024", "$", "46,022", "$", "46,022"],
                     ["Henry Chai(3)", "2025", "$", "—", "$", "—"],
                     ["Former Chief Operating Officer", "2024", "$", "710", "$", "710"])
    assert [(r["name"], r["year"], r["total"]) for r in _served_pay(untitled_extractor, page)] == [
        ("Chong Teo", 2025, None), ("Chong Teo", 2024, 46022), ("Henry Chai", 2025, None), ("Henry Chai", 2024, 710)]


# ── D203-25 : des montants coupés en deux cases, et « Options » seul ────────

def test_a_negative_cut_in_two_cells_is_read(untitled_extractor):
    """JAKK : « (15,949 » puis « ) », une baisse de retraite que l'émetteur compte dans son total."""
    page = _pay_page(
        [["Name and Principal Position", "Year", "Salary ($)", "Bonus ($)", "Stock Awards ($)",
          "Change in Pension Value ($)", "", "All Other Compensation ($)", "Total ($)"]],
        ["John L. Kimble", "2025", "608,326", "870,841", "1,518,941", "(15,949", ")", "67,535", "3,049,694"],
        ["Chief Financial Officer", "2024", "584,929", "757,018", "877,410", "124,289", "", "54,505", "2,398,151"])
    assert [(r["name"], r["year"], r["pension_change"], r["total"])
            for r in _served_pay(untitled_extractor, page)] == [
        ("John L. Kimble", 2025, -15949, 3049694), ("John L. Kimble", 2024, 124289, 2398151)]


@pytest.mark.parametrize(("row", "read"), [
    # DYNR : un tiret collé au montant, les appels de note ne comptent pas.
    (["2024", "64,875", "20,000-", "-", "317,250(8)", "7,208", "409,333"],
     ["2024", "64,875", "20,000", "-", "317,250(8)", "7,208", "409,333"]),
    (["2025", "$", "400,000", "$ (1,500", "", ")", "398,500"], ["2025", "$", "400,000", "(1,500)", "", "", "398,500"]),
    # La baisse de retraite est hors du total, comme le veut le règlement : la ligne ne change pas.
    (["2025", "400,000", "50,000", "(1,500", ")", "450,000"], None),
    # GTHP : deux exercices empilés dans la case, pas un tiret final.
    (["2020\n2019", "12,000\n-", "193,200\n-", "205,200\n-"], None),
    # Le tiret final peut dire « moins ».
    (["2025", "400,000", "20,000-", "380,000"], None),
    # Un appel de note coupé en deux n'est pas un montant, même à 2 $ près du total.
    (["2025", "400,000", "50,000", "(1", ")", "450,000"], None),
    # Rien ne ferme la parenthèse.
    (["2025", "400,000", "50,000", "(1,500", "448,500"], None),
])
def test_an_amount_is_mended_only_when_the_row_then_adds_up(row, read):
    assert governance._with_mended_amounts(row) == (read or row)


@pytest.mark.parametrize(("title", "served"), [
    ("Option and Warrant Awards (1)", 260000), ("Options", 260000), ("Options (2)", 260000), ("Options (#)", None)])
def test_options_alone_and_warrants_are_the_option_column(untitled_extractor, title, served):
    """VENU, EDVA ; « Options (#) » compte des titres."""
    page = _pay_page([["Name and Principal Position", "Year", "Salary ($)", title, "Total ($)"]],
                     ["Ann Lee", "2025", "325,000", "260,000", "585,000"],
                     ["Bob Ray", "2025", "300,000", "100,000", "400,000"])
    rows = _served_pay(untitled_extractor, page)
    assert (rows[0]["option_awards"] if rows else None) == served


# ── D208-4 : un montant qu'on ne range pas, sous l'intitulé de l'émetteur ──

_UNCLASSIFIED_HEADER = ["Name", "Year", "Salary ($)", "Stock Awards ($)", "Profit Sharing (1)", "BonusAwards($)", "Total ($)"]
_UNCLASSIFIED_ROW = {"name": "Ann Lee", "year": 2025, "salary": 400000, "bonus": None, "stock_awards": 200000,
                     "option_awards": None, "non_equity_incentive": None, "pension_change": None,
                     "other_compensation": None, "total": 650000}


def test_an_amount_without_a_column_keeps_its_published_title(untitled_extractor):
    """PRK : prime ou intéressement, l'émetteur ne le dit pas ; 2023 est décalé d'une case."""
    page = _pay_page(
        [["Name and Principal Position", "Year", "Salary ($)", "Annual Incentive Compensation ($)(1)",
          "Stock Awards ($)(2)", "All Other Compensation ($)", "Total ($)"]],
        ["David L. Trautman", "2025", "770,833", "758,000", "900,036", "100,898", "2,529,767"],
        ["Chairman and Chief Executive Officer", "2024", "750,000", "—", "766,792", "102,111", "1,618,903"],
        ["2023", "750,000", "364,000", "552,751", "103,397", "1,770,148"])
    rows = [_UNCLASSIFIED_ROW | dict(zip(("year", "salary", "stock_awards", "other_compensation", "total"), amounts))
            for amounts in ((2025, 770833, 900036, 100898, 2529767), (2024, 750000, 766792, 102111, 1618903),
                            (2023, 750000, 552751, 103397, 1770148))]
    served = governance.add_unclassified(rows, untitled_extractor, page)
    title = "Annual Incentive Compensation"
    assert [r["unclassified"] for r in served] == [
        [{"title": title, "amount": 758000}], None, [{"title": title, "amount": 364000}]]
    assert [{k: v for k, v in r.items() if k != "unclassified"} for r in served] == rows  # rien d'autre ne bouge


@pytest.mark.parametrize(("cells", "row", "found"), [
    (["400,000", "200,000", "30,000", "20,000", "650,000"], {},
     [{"title": "Profit Sharing", "amount": 30000}, {"title": "Bonus Awards", "amount": 20000}]),
    # L'émetteur additionne mal : on ne sait pas.
    (["400,000", "200,000", "30,000", "10,000", "650,000"], {}, None),
    # Un montant servi que la ligne imprimée ne porte pas sous son intitulé.
    (["200,000", "400,000", "30,000", "20,000", "650,000"], {}, None),
    # `equity_awards` a déjà expliqué l'écart.
    (["400,000", "200,000", "30,000", "20,000", "650,000"], {"equity_awards": 50000}, None),
])
def test_amounts_are_served_only_when_the_printed_row_adds_up(untitled_extractor, cells, row, found):
    page = _pay_page([_UNCLASSIFIED_HEADER], ["Ann Lee", "2025", *cells])
    served, = governance.add_unclassified([_UNCLASSIFIED_ROW | row], untitled_extractor, page)
    assert served["unclassified"] == found


def test_two_stock_columns_served_as_one_do_not_hide_the_rest(untitled_extractor):
    """RGR : deux colonnes d'actions réunies, et « Profit Sharing » à côté."""
    page = _pay_page([["Name", "Year", "Salary", "Profit Sharing", "Performance Based Stock Awards",
                       "Time Based Stock Awards", "Total"]],
                     ["Ann Lee", "2025", "400,000", "50,000", "120,000", "80,000", "650,000"])
    served, = governance.add_unclassified([_UNCLASSIFIED_ROW], untitled_extractor, page)
    assert served["unclassified"] == [{"title": "Profit Sharing", "amount": 50000}]


def test_unclassified_amounts_survive_the_rows_of_the_route(untitled_extractor):
    """D208-4b : la route sert des décimaux, et « 650,000.0 » n'est écrit dans aucune circulaire."""
    page = _pay_page([_UNCLASSIFIED_HEADER], ["Ann Lee", "2025", "400,000", "200,000", "30,000", "20,000", "650,000"])
    rows, _ = governance.build_compensation_rows([_UNCLASSIFIED_ROW])
    assert isinstance(rows[0]["total"], float)
    served, = governance.add_unclassified(rows, untitled_extractor, page)
    assert served["unclassified"] == [
        {"title": "Profit Sharing", "amount": 30000}, {"title": "Bonus Awards", "amount": 20000}]


@pytest.mark.parametrize(("titles", "cells", "filled", "left"), [
    # NVTS, BKYI : les intitulés du règlement, notes et retours à la ligne compris.
    (["Option Awards ($)(1)", "All Other Compensation ($)"], ["30,000", "20,000"],
     {"option_awards": 30000, "other_compensation": 20000}, None),
    # WOR, KLC : reconnus par edgartools, mais l'intitulé ne tranche pas.
    (["Bonus Awards", "All Other Compensation"], ["50,000", "—"], {}, [("Bonus Awards", 50000)]),
    # Tout ou rien : « Awards » peut être l'autre moitié de « Option Awards ».
    (["Option Awards", "Awards"], ["30,000", "20,000"], {}, [("Option Awards", 30000), ("Awards", 20000)]),
    # Deux montants pour une seule case.
    (["Option Awards", "Option Awards"], ["30,000", "20,000"], {},
     [("Option Awards", 30000), ("Option Awards", 20000)]),
    # La case est déjà servie : le montant de plus n'y entre pas.
    (["Stock Awards", "All Other Compensation"], ["50,000", "—"], {}, [("Stock Awards", 50000)]),
])
def test_an_amount_under_a_title_of_the_rule_goes_to_its_column(untitled_extractor, titles, cells, filled, left):
    page = _pay_page([["Name", "Year", "Salary ($)", "Stock Awards ($)", *titles, "Total ($)"]],
                     ["Ann Lee", "2025", "400,000", "200,000", *cells, "650,000"])
    rows, _ = governance.build_compensation_rows([_UNCLASSIFIED_ROW])
    served, = governance.add_unclassified(rows, untitled_extractor, page)
    assert served == rows[0] | filled | {
        "unclassified": left and [{"title": title, "amount": amount} for title, amount in left]}


def test_unclassified_amounts_follow_the_unit_and_stay_out_of_the_count():
    rows = [_UNCLASSIFIED_ROW | {"total": 650, "salary": 600, "stock_awards": None,
                                 "unclassified": [{"title": "Profit Sharing", "amount": 50}]}]
    row, = governance.in_dollars(rows, governance._COMPENSATION_COLUMNS)
    assert row["unclassified"] == [{"title": "Profit Sharing", "amount": 50000}]
    # L'écran tire son avertissement de ce compte : il ne baisse pas.
    assert governance.rows_off_total([row], governance._COMPENSATION_COLUMNS, 1000) == 1


# ── D210-8 : les administrateurs aussi, et les appels de note sur leurs noms ──

def _directors(*amounts):
    return [{"name": name, "stock_awards": None, "option_awards": None, "non_equity_incentive": None,
             "pension_change": None, "other_compensation": None, "fees_earned": fees, "total": total, "equity_awards": None}
            for name, fees, total in amounts]


def test_a_director_keeps_the_amount_under_its_published_title(untitled_extractor):
    """FEMY : « Awards », actions ou options, l'émetteur ne le dit pas."""
    page = _board_page(["Name", "Fees Earned or Paid in Cash ($)", "Awards(1) ($)", "All Other Compensation ($)", "Total ($)"],
                       ["Ann Lee (2)", "45,000", "12,813", "—", "57,813"], ["Bo Ray", "66,875", "12,813", "—", "79,688"])
    rows = _directors(("Ann Lee", 45000.0, 57813.0), ("Bo Ray", 66875.0, 79688.0))
    served = governance.add_unclassified(rows, untitled_extractor, page, directors=True)
    awards = [{"title": "Awards", "amount": 12813}]
    assert served == [r | {"unclassified": awards} for r in rows]


def _arct_page(*rows):
    return _board_page(["", "Fees Earned", "", "", ""], ["", "or Paid in", "Option", "All Other", ""],
                       ["Name", "Cash ($)", "Awards ($) (1)", "Compensation ($)", "Total ($)"], *rows)


def test_a_row_the_issuer_misadds_is_served_once_its_table_is_proven(untitled_extractor):
    """ARCT : 80 500 + 154 000 sous un total de 234 000 ; les deux autres lignes prouvent les colonnes."""
    page = _arct_page(["Ann Lee", "80,500", "154,000", "—", "234,000"], ["Bo Ray", "80,000", "154,000", "—", "234,000"],
                      ["Cy Poe", "67,500", "154,000", "—", "221,500"])
    rows = _directors(("Ann Lee", None, 234000.0), ("Bo Ray", None, 234000.0), ("Cy Poe", None, 221500.0))
    served = governance.add_unclassified(rows, untitled_extractor, page, directors=True)
    assert [(r["fees_earned"], r["option_awards"], r["total"]) for r in served] == [
        (80500, 154000, 234000), (80000, 154000, 234000), (67500, 154000, 221500)]
    assert governance.rows_off_total(served, governance._DIRECTOR_COLUMNS) == 1


def test_a_misadded_row_alone_proves_nothing(untitled_extractor):
    """Autant de lignes fausses que de justes : les colonnes ne sont pas prouvées pour elles."""
    page = _arct_page(["Ann Lee", "80,500", "154,000", "—", "234,000"], ["Bo Ray", "80,000", "154,000", "—", "234,000"])
    rows = _directors(("Ann Lee", None, 234000.0), ("Bo Ray", None, 234000.0))
    served = governance.add_unclassified(rows, untitled_extractor, page, directors=True)
    assert [r["fees_earned"] for r in served] == [None, 80000]


def test_one_director_never_takes_the_amount_of_another(untitled_extractor):
    page = _board_page(["Name", "Fees Earned or Paid in Cash ($)", "Awards ($)", "Total ($)"],
                       ["Bo Ray", "45,000", "12,813", "57,813"])
    served, = governance.add_unclassified(
        _directors(("Ann Lee", 45000.0, 57813.0)), untitled_extractor, page, directors=True)
    assert served["unclassified"] is None


@pytest.mark.parametrize(("printed", "served"), [
    ("Brian M. Levitt6", "Brian M. Levitt"), ("Penny S. Pritzker10", "Penny S. Pritzker"),
    ("Dennis W. Doll*", "Dennis W. Doll"), ("Mark H. Rachesky, M.D.**", "Mark H. Rachesky, M.D."),
    ("P. Decker (iii)", "P. Decker"), ("Alex M. Azar II (a)", "Alex M. Azar II"), ("Carol Webb (3)", "Carol Webb"),
    ("Cynthia (CJ) Warner6", "Cynthia (CJ) Warner"),
    # Rien à retirer : un rang, un surnom, un grade.
    ("Andrew F. Hetzel, Jr.", None), ("James Smith III", None), ("Robert (Bob) Ray", None), ("General (Retired)", None),
])
def test_a_note_call_is_not_part_of_a_name(printed, served):
    row, = governance.without_name_notes([{"name": printed, "total": 1}])
    assert row == {"name": served or printed, "total": 1}


def test_the_payload_serves_the_directors_amounts_in_dollars_and_bare_names(monkeypatch):
    """De la page au payload, dans un tableau publié en milliers."""
    import sys

    import pandas as pd

    extractor = _fresh_extractor()
    statement = _Statement()
    statement._html_tree = _board_page(
        ["Name", "Fees Earned or Paid in Cash ($)", "Awards ($)", "Total ($)"],
        ["Ann Lee6", "1,105", "200", "1,305"], ["Bo Ray", "130", "—", "130"], title="Director Compensation (in thousands)")
    statement.director_compensation_table = pd.DataFrame([
        {"name": "Ann Lee6", "fees_earned": 1105, "total": 1305}, {"name": "Bo Ray", "fees_earned": 130, "total": 130}])
    _patch_edgar(monkeypatch, statement)
    monkeypatch.setitem(sys.modules, "edgar.proxy", SimpleNamespace(html_extractor=extractor))
    monkeypatch.setitem(sys.modules, "edgar.proxy.html_extractor", extractor)
    try:
        payload = _fetch_governance_sync("FEMY", dict(SELECTION), _Limiter())
    finally:
        monkeypatch.undo()  # `reload` veut le vrai paquet
        _fresh_extractor()
    directors = payload["director_compensation"]
    assert [(r["name"], r["fees_earned"], r["total"], r["unclassified"]) for r in directors["rows"]] == [
        ("Ann Lee", 1105000, 1305000, [{"title": "Awards", "amount": 200000}]), ("Bo Ray", 130000, 130000, None)]
    assert directors["rows_off_total"] == 1  # l'écran en tire son avertissement


def test_without_a_page_nothing_is_added():
    assert governance.add_unclassified([_UNCLASSIFIED_ROW], None, None) == [_UNCLASSIFIED_ROW | {"unclassified": None}]


# D210-9 (`docs/phase0/administrateurs-derniers-vides.md`).
_BOARD_PAID = (["Ann Lee", "50,000", "100,000", "150,000"], ["Bo Ray", "60,000", "100,000", "160,000"],
               ["Cy Fox", "70,000", "100,000", "170,000"])
_BOARD_PAID_ROWS = [("Ann Lee", 50000, 100000, 150000), ("Bo Ray", 60000, 100000, 160000),
                    ("Cy Fox", 70000, 100000, 170000)]


def test_a_total_taken_from_the_stock_column_is_corrected(untitled_extractor):
    """TTI : 135 426 $ d'actions servis pour un total de 240 426 $."""
    def wide(cells):
        return [cells.get(i, "") for i in range(30)]

    page = _board_page(
        wide({0: "Name", 9: "Fees Earned or Paid in Cash", 12: "Stock Awards (1) (2)", 18: "Total (3)"}),
        wide({9: "$", 12: "$", 18: "$"}), wide({0: "Current Directors"}),
        wide({0: "Thomas R. Bates, Jr.", 15: "$", 16: "105,000", 18: "$", 19: "135,426", 27: "$", 28: "240,426"}),
        wide({0: "Christian A. Garcia", 15: "100,989", 18: "135,426", 27: "236,415"}),
        title="Director Compensation Table")
    assert _board(untitled_extractor, page) == [
        ("Thomas R. Bates, Jr.", 105000, 135426, 240426), ("Christian A. Garcia", 100989, 135426, 236415)]


@pytest.mark.parametrize("header", [
    ["Board Members", "Fees Paid(1)", "Stock Awards ($)(1)", "Total"],  # MRVL
    ["Name", "Fees Earned or Paid in Cash ($)",  # PARR
     "Restricted Stock or Restricted Stock Unit Awards ($) (1)", "Total ($) (2)"],
    ["Name", "Fees Earned or Paid in Cash(1)", "Stock Awards(2)",  # SLRC
     "Total Compensation from the Company"],
])
def test_titles_close_to_those_of_the_rule_are_read(untitled_extractor, header):
    assert _board(untitled_extractor, _board_page(header, *_BOARD_PAID)) == _BOARD_PAID_ROWS


def test_the_total_of_the_whole_fund_complex_is_not_the_pay(untitled_extractor):
    """SLRC : 202 000 $ reçus de tous les fonds du groupe, 127 000 $ de la société."""
    page = _board_page(
        ["Name", "Fees Earned or Paid in Cash(1)", "Stock Awards(2)", "Total Compensation from the Company",
         "Total Compensation from the Fund Complex"],
        ["Independent Directors", "", "", "", ""],
        ["Steven Hochberg", "127,000", "—", "127,000", "202,000"],
        ["David S. Wachter", "118,500", "—", "118,500", "193,500"])
    assert _board(untitled_extractor, page) == [
        ("Steven Hochberg", 127000, None, 127000), ("David S. Wachter", 118500, None, 118500)]


@pytest.mark.parametrize("printed, served", [
    ("Fay West(1),(3)", "Fay West"),  # ATRO : la ligne se perdait, donc le tableau
    ("Janice Chaffin | Board Chair", "Janice Chaffin"),  # PTC
    ("Greg Cash(3)", "Greg Cash"),  # PETV : un nom de famille
])
def test_a_name_never_empties_the_table(untitled_extractor, printed, served):
    page = _board_page(_BOARD, *_BOARD_PAID, [printed, "40,000", "100,000", "140,000"])
    assert _board(untitled_extractor, page) == [*_BOARD_PAID_ROWS, (served, 40000, 100000, 140000)]


def test_a_note_in_superscript_does_not_hide_the_fees(untitled_extractor):
    page = _board_page(_BOARD, ["Ernest N. Csiszar", "56,863⁽¹⁾", "48,842", "105,705"],  # AII
                       ["Steven Smathers", "57,678⁽³⁾", "48,842", "106,520"], title="Director Compensation Table")
    assert _board(untitled_extractor, page) == [
        ("Ernest N. Csiszar", 56863, 48842, 105705), ("Steven Smathers", 57678, 48842, 106520)]


def test_one_line_the_issuer_misadds_is_served_as_published(untitled_extractor):
    """DAR : 86 241 + 181 230 imprimés pour 267 454 ; tout le tableau était refusé."""
    page = _board_page(_BOARD, *_BOARD_PAID, ["Soren Schroder", "86,241", "181,230", "267,454"])
    assert _board(untitled_extractor, page) == [*_BOARD_PAID_ROWS, ("Soren Schroder", 86241, 181230, 267454)]


@pytest.mark.parametrize("header, rows", [
    # Deux lignes justes pour une fausse : les colonnes ne sont pas prouvées.
    (_BOARD, [*_BOARD_PAID[:2], ["Soren Schroder", "86,241", "181,230", "267,454"]]),
    # Un montant imprimé n'est pas servi : c'est notre lecture qui manque une colonne.
    ([*_BOARD[:3], "Matching Gifts Program", "Total ($)"],
     [*[[*r[:3], "—", r[3]] for r in _BOARD_PAID], ["Di Poe", "50,000", "100,000", "9,000", "159,000"]]),
])
def test_a_line_off_its_total_needs_proof(untitled_extractor, header, rows):
    assert _board(untitled_extractor, _board_page(header, *rows)) == []


def test_a_table_the_issuer_misadds_everywhere_stays_as_published(untitled_extractor):
    """WTRG : 125 000 + 135 011 imprimés pour 260 111 chez chacun."""
    page = _board_page(_BOARD, ["Ann Lee", "125,000", "135,011", "260,111"],
                       ["Bo Ray", "130,000", "135,011", "265,111"], title="Director Compensation Table")
    assert _board(untitled_extractor, page) == [
        ("Ann Lee", 125000, 135011, 260111), ("Bo Ray", 130000, 135011, 265111)]


def test_a_number_of_shares_beside_the_dollars_is_dropped(untitled_extractor):
    """PTC : « Stock Awards (#) » puis « Stock Awards ($) »."""
    page = _board_page(
        ["Name(1)", "Fees Earned or Paid in Cash ($)", "Stock Awards (#)", "Stock Awards(2)(6) ($)", "Total ($)"],
        ["Janice Chaffin | Board Chair", "153,750", "1,801", "299,993", "453,743"],
        ["Mark Benjamin", "92,500", "1,500", "249,855", "342,355"])
    assert _board(untitled_extractor, page) == [
        ("Janice Chaffin", 153750, 299993, 453743), ("Mark Benjamin", 92500, 249855, 342355)]


def test_a_just_table_is_not_read_again(monkeypatch):
    just = [SimpleNamespace(**dict.fromkeys(governance._DIRECTOR_COLUMNS) | {
        "name": "Ann Lee", "fees_earned": 5, "total": 5})]
    extractor = SimpleNamespace(extract_director_compensation=lambda tree: just)
    monkeypatch.setattr(governance, "_mended_board_grid", lambda *a: pytest.fail("relu alors qu'il est juste"))
    governance.read_last_directors(extractor)
    assert extractor.extract_director_compensation(_board_page(_BOARD, *_BOARD_PAID)) is just


# D210-10 (`docs/phase0/administrateurs-deux-exercices.md`).
_TWO_YEARS = ["Name", "Year", "Fees Earned or Paid in Cash ($)", "Stock Awards ($)", "Total ($)"]


def test_a_function_under_the_name_is_not_a_second_director(untitled_extractor):
    """GRUSF : « Independent Director », 157 234 $, est la paie 2024 de Stephen Gledhill."""
    page = _board_page(
        _TWO_YEARS,
        ["Stephen Gledhill", "2025", "46,000", "85,313", "131,313"],
        ["Independent Director", "2024", "78,000", "79,234", "157,234"],
        ["Ryan Kee", "2025", "15,289", "85,313", "100,602"],
        ["Director(3)", "2024", "-", "45,951", "45,951"],
    )
    governance.read_latest_year_directors(untitled_extractor)
    rows = untitled_extractor.extract_director_compensation(page)
    assert [(r.name, r.fees_earned, r.stock_awards, r.total) for r in rows] == [
        ("Stephen Gledhill", 46000, 85313, 131313), ("Ryan Kee", 15289, 85313, 100602)]


def test_the_latest_year_takes_the_name_written_on_the_older_row():
    grid = governance._latest_year_rows([
        _TWO_YEARS,
        ["Ann Lee", "2024", "50,000", "10,000", "60,000"],
        ["Director", "2025", "55,000", "10,000", "65,000"],
        ["Bo Ray", "2024", "40,000", "10,000", "50,000"],
        ["", "2025", "45,000", "10,000", "55,000"],
    ])
    assert grid[1:] == [["Ann Lee", "", "55,000", "10,000", "65,000"], ["Bo Ray", "", "45,000", "10,000", "55,000"]]


def test_one_year_or_the_executives_perks_are_not_reduced():
    one = [_TWO_YEARS, ["Ann Lee", "2025", "50,000", "10,000", "60,000"], ["Bo Ray", "2025", "40,000", "-", "40,000"]]
    assert governance._latest_year_rows(one) is None
    perks = [["Name", "Year", "Director Fees", "Company Contributions to Retirement Plans", "Total"],  # Mercury General
             ["George Joseph", "2022", "56,000", "20,841", "76,841"], ["", "2021", "56,000", "43,809", "99,809"]]
    assert governance._latest_year_rows(perks) is None


@pytest.mark.parametrize("name, function", [
    ("Independent Director", True), ("Executive Chairman", True), ("Director(3)", True),
    ("Thomas M. Sauve, Director", False), ("Ryan Kee", False)])
def test_a_function_is_told_from_a_person(name, function):
    assert governance._is_function(name) is function


def test_a_served_person_never_changes_amount():
    def entry(name, total):
        return SimpleNamespace(name=name, **{**dict.fromkeys(governance._DIRECTOR_COLUMNS), "total": total})

    before = [entry("Ann Lee", 60000), entry("Director", 50000)]
    assert governance._corrects_functions(before, [entry("Ann Lee", 60000)])
    assert not governance._corrects_functions(before, [entry("Ann Lee", 50000)])
    assert not governance._corrects_functions(before, [entry("Bo Ray", 60000)])
    assert not governance._corrects_functions([entry("Ann Lee", 60000)], [entry("Ann Lee", 60000)])


# D210-11 (`docs/phase0/fonction-sous-le-nom.md`).
def _served_board(extractor, *lines, header=_BOARD):
    governance.read_latest_year_directors(extractor)
    rows = extractor.extract_director_compensation(_board_page(header, *lines, title="Director Compensation"))
    return [(r.name, r.fees_earned, r.stock_awards, r.total) for r in rows or []]


def test_the_name_above_the_function_is_served(untitled_extractor):
    """QTI servait « Director (Class II) », 129 188 $, pour Ross Taylor."""
    assert _served_board(
        untitled_extractor,
        ["Dr. Avi S. Katz(2)", "", "", ""], ["Chairman of the Board", "65,000", "129,442", "194,442"],
        ["Ross Taylor(4)", "", "", ""], ["Director (Class II)", "62,250", "66,938", "129,188"],
        ["Ann Lee", "", "", ""], ["Former Director", "30,000", "—", "30,000"],
    ) == [("Dr. Avi S. Katz", 65000, 129442, 194442), ("Ross Taylor", 62250, 66938, 129188), ("Ann Lee", 30000, None, 30000)]


def _paid_director(name, **amounts):
    return SimpleNamespace(name=name, **{**dict.fromkeys(governance._DIRECTOR_COLUMNS), **amounts})


def test_without_a_total_only_the_names_may_change():
    """INNID : trois « Director », et aucun total publié."""
    before = [_paid_director("Director", stock_awards=3350), _paid_director("Director", stock_awards=3350)]
    assert governance._only_names_change(
        before, [_paid_director("Mark Berset", stock_awards=3350), _paid_director("John Micek III", stock_awards=3350)])
    assert not governance._only_names_change(
        before, [_paid_director("Mark Berset", stock_awards=3350), _paid_director("John Micek III", stock_awards=41927)])
    assert not governance._only_names_change(before, [_paid_director("Mark Berset", stock_awards=3350)])
    assert not governance._only_names_change([], [])


@pytest.mark.parametrize("lines", [
    # NL Industries : la paie d'une filiale, une partie seulement du total.
    [["Loretta J. Feehan", "", "", ""], ["CompX Director Services", "80,000", "20,475", "100,475"]],
    # Un barème de comités.
    [["Audit Committee:", "", "", ""], ["Chair", "10,000", "10,000", "20,000"]],
    # Une fonction sans nom au-dessus : on ne sait pas à qui elle est.
    [["Ann Lee", "", "", ""], ["Director", "50,000", "10,000", "60,000"], ["Director", "40,000", "10,000", "50,000"]],
    # Rien à rendre.
    [["Ann Lee", "50,000", "10,000", "60,000"]],
])
def test_a_function_alone_takes_only_a_person_just_above(lines):
    assert governance._names_above_functions([_BOARD, *lines]) is None


# ── D203-28 : l'exercice écrit en toutes lettres ────────────────────

_MIR_TITLES = ["Name and Principal Position", "Period", "Salary ($)", "Bonus ($)", "Stock Awards (1) ($)",
               "Non-Equity Incentive Plan Compensation (2) ($)", "All Other Compensation (4) ($)", "Total ($)"]


def _mir(first, second, title="Period"):
    header = [title if c == "Period" else c for c in _MIR_TITLES]
    return _pay_page([header],
                     ["Brian SchopferChief Financial Officer", first, "535,000", "250,000 (5)", "1,549,987",
                      "439,575", "15,303", "2,789,865"],
                     ["", second, "515,000", "250,000 (5)", "1,199,981", "389,139", "18,337", "2,372,457"])


@pytest.mark.parametrize(("first", "second", "title"), [
    ("Fiscal Year 2025", "Fiscal Year 2024", "Period"),  # MIR
    ("FY 2025", "FY 2024", "Period"),  # HTB, CZWI
    ("FY25", "FY24(3)", "Year"),  # AGYS, CHWY
])
def test_a_year_in_words_is_the_year(untitled_extractor, first, second, title):
    page = _mir(first, second, title)
    rows = _served_pay(untitled_extractor, page)
    assert [(r["name"], r["year"], r["salary"], r["bonus"], r["stock_awards"], r["total"]) for r in rows] == [
        ("Brian Schopfer", 2025, 535000, 250000, 1549987, 2789865),
        ("Brian Schopfer", 2024, 515000, 250000, 1199981, 2372457)]
    assert governance.unread_pay_rows(rows, untitled_extractor, page) == 0


def test_a_closing_date_is_not_turned_into_a_year(untitled_extractor):
    """PBFS publie deux clôtures, et « 1/31/2026 » est l'exercice 2025 d'un distributeur."""
    for first, second in (("December 31, 2025", "June 30, 2025"), ("1/31/2026", "1/31/2025")):
        assert _served_pay(untitled_extractor, _mir(first, second)) == []


def test_bare_years_leave_the_grid_alone():
    grid = [["Name", "Period", "Salary", "Total"], ["Ann Lee", "2025", "100,000", "100,000"],
            ["", "FY 2024", "90,000", "90,000"]]
    assert governance._with_lettered_years(grid) is grid


def test_a_table_with_years_in_words_still_refused_is_counted(untitled_extractor):
    """Un total qui n'est pas la somme : rien n'est servi, et le compte le dit au lieu de se taire."""
    page = _pay_page([_MIR_TITLES], ["Ann Lee", "FY 2025", "100,000", "—", "—", "—", "—", "900,000"],
                     ["", "FY 2024", "90,000", "—", "—", "—", "—", "800,000"])
    assert _served_pay(untitled_extractor, page) == []
    assert governance.unread_pay_rows([], untitled_extractor, page) == 2


def test_a_partial_year_beside_the_whole_one_converts_nothing(untitled_extractor):
    """MIR en 2023 : deux lignes 2021 par personne, avant et après son rachat."""
    page = _pay_page([_MIR_TITLES],
                     ["Thomas LoganChief Executive Officer", "Fiscal Year 2022", "700,000", "—", "2,901,854", "377,163", "96,082", "4,075,099"],
                     ["", "Partial Fiscal Year 2021", "325,763", "—", "100,000", "—", "—", "425,763"],
                     ["", "Fiscal Year 2021", "632,262", "—", "100,000", "—", "—", "732,262"])
    assert _served_pay(untitled_extractor, page) == []


def test_a_title_cut_after_the_is_not_a_person(untitled_extractor):
    """HTB en 2023 : « Company and the Bank » sortait avec la paie 2022 de Stonestreet."""
    page = _pay_page([_PLAIN], ["Dana L. Stonestreet,", "TP", "171,231", "—", "171,231"],
                     ["Former Chairman of the", "2023", "449,130", "—", "449,130"],
                     ["Company and the Bank(1)", "2022", "558,485", "—", "558,485"],
                     ["", "2021", "542,207", "—", "542,207"])
    assert [(r["name"], r["year"]) for r in _served_pay(untitled_extractor, page)] == [
        ("Dana L. Stonestreet", 2023), ("Dana L. Stonestreet", 2022), ("Dana L. Stonestreet", 2021)]


def test_a_name_cell_read_in_a_fresh_thread_does_not_need_a_previous_case():
    # D305 : l'état d'une lecture est propre à son fil. Un fil neuf n'a ni
    # `titles` ni `rows` : le découpeur ne doit pas en dépendre (avant, un
    # AttributeError sur `Statutory Manager (10)` quand le cas passait seul).
    from edgar.proxy import html_extractor

    governance.read_people_names(html_extractor)
    out: list[Any] = []

    def run():
        html_extractor._split_name_title("Ann Smith")
        out.append(html_extractor._split_name_title("Statutory Manager (10)")[0])

    import threading
    worker = threading.Thread(target=run)
    worker.start()
    worker.join()
    assert out == [""]
