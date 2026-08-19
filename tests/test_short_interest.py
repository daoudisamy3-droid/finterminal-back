"""Logique pure du short interest FINRA — sans réseau, sans mock.

Les fixtures de `tests/fixtures/finra_short_interest.json` sont des lignes
RÉELLES du dataset `consolidatedShortInterest`, récupérées en phase 0. Chacune
porte un phénomène précis :

| ticker  | ce qu'il verrouille |
|---------|---------------------|
| `AAPL`  | cas nominal : 38 points, aucun trou, aucun clamp |
| `AMC`   | `days_to_cover` écrasé au plancher (vrai ratio 0,79) |
| `BRKA`  | `days_to_cover` légitimement à 1,00 (`SI == ADV == 161`) |
| `GORO`  | réattribution de ticker (Gold Resource → Goldgroup Mining) |
| `APRT`  | renommage + trou : ne DOIT PAS produire de `chain_mismatch` |
| `EMHLF` | révisions FINRA (`revisionFlag`), écart d'un facteur 10 |
| `AAEQ`  | quatre trous et des `changePercent = 100` à neutraliser |
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.services import short_interest as si

FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures" / "finra_short_interest.json").read_text(
        encoding="utf-8"
    )
)

TODAY = date(2026, 8, 19)


def build(ticker: str, *, today: date = TODAY) -> dict:
    return si.build_short_interest(
        FIXTURES[ticker],
        symbol=ticker,
        finra_symbol=si.to_finra_symbol(ticker),
        today=today,
    )


def point(payload: dict, settlement: str) -> dict:
    for p in payload["series"]:
        if p["settlement_date"] == settlement:
            return p
    raise AssertionError(f"point {settlement} absent de la série")


# ---------------------------------------------------------------------------
# Symboles
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "given,expected",
    [
        ("AAPL", "AAPL"),
        ("BRK-B", "BRKB"),
        ("BRK.B", "BRKB"),
        ("BF-A", "BFA"),
        ("brk-b", "BRKB"),
    ],
)
def test_to_finra_symbol_strips_separators(given: str, expected: str) -> None:
    assert si.to_finra_symbol(given) == expected


def test_finra_symbol_collision_is_real_and_documented() -> None:
    """`BCPC` et `BC-PC` se réduisent au même symbole FINRA.

    Balchem (`BCPC`) et la préférentielle Brunswick série C (`BC-PC`) sont deux
    titres distincts de notre univers US. C'est la seule collision mesurée sur
    les 9 497 symboles, mais elle suffit à interdire la conversion inverse :
    on part TOUJOURS de notre symbole vers FINRA, jamais l'inverse.

    Ce test est le garde-fou à faire échouer volontairement le jour où une
    gate FINRA propre (option B) ouvrirait les tickers à séparateur.
    """
    assert si.to_finra_symbol("BCPC") == si.to_finra_symbol("BC-PC") == "BCPC"


# ---------------------------------------------------------------------------
# Calendrier
# ---------------------------------------------------------------------------


def test_settlement_calendar_reproduces_every_measured_date() -> None:
    """Les 207 dates réellement servies par l'API, reproduites par la règle.

    La règle est « le 15 et le dernier jour du mois, reportés au jour ouvré
    précédent ». Mesuré en phase 0 sur l'historique intégral d'AAPL
    (2017-12-29 → 2026-07-31) : 207 dates. Ce test verrouille les deux sens —
    aucune date manquée, aucune date inventée.
    """
    mesurees = sorted({r["settlementDate"] for r in FIXTURES["AAPL"]})
    premiere = date.fromisoformat(mesurees[0])
    derniere = date.fromisoformat(mesurees[-1])

    calculees = [d.isoformat() for d in si.settlement_dates_between(premiere, derniere)]
    assert calculees == mesurees


def test_settlement_calendar_rolls_back_over_weekends_and_holidays() -> None:
    dates_2025 = {d.isoformat() for d in si.settlement_dates_for_year(2025)}
    # 15 juin 2025 = dimanche -> vendredi 13
    assert "2025-06-13" in dates_2025
    # 31 mai 2025 = samedi -> vendredi 30
    assert "2025-05-30" in dates_2025
    # 30 novembre 2025 = dimanche -> vendredi 28
    assert "2025-11-28" in dates_2025


@pytest.mark.parametrize(
    "settlement,published",
    [
        ("2026-01-15", "2026-01-27"),  # Martin Luther King Day dans la fenêtre
        ("2026-03-31", "2026-04-10"),  # Good Friday
        ("2026-05-15", "2026-05-27"),  # Memorial Day
        ("2026-06-15", "2026-06-25"),  # Juneteenth
        ("2026-07-31", "2026-08-11"),  # aucun férié
        ("2026-12-31", "2027-01-12"),  # bascule d'année + Jour de l'An
    ],
)
def test_publication_date_matches_official_finra_calendar(
    settlement: str, published: str
) -> None:
    """7ᵉ jour ouvré après le settlement, contre le calendrier officiel 2026."""
    assert si.publication_date(date.fromisoformat(settlement)) == date.fromisoformat(
        published
    )


def test_publication_date_is_null_outside_holiday_coverage() -> None:
    """Hors table des fériés, `None` — jamais une date décalée en silence.

    Une maintenance oubliée doit se voir comme un trou. Servir une date fausse
    serait pire : rien n'échouerait.
    """
    hors = date(si.HOLIDAY_CALENDAR_LAST_YEAR + 1, 6, 15)
    assert si.publication_date(hors) is None


# ---------------------------------------------------------------------------
# Days to cover
# ---------------------------------------------------------------------------


def test_amc_days_to_cover_escapes_the_finra_floor() -> None:
    """AMC 2026-07-31 : FINRA dit 1, la vraie valeur est 0,79.

    C'est le cas d'école du plancher — 40,1 % des lignes de marchés listés
    sont dans ce cas, avec un vrai ratio médian de 0,33.
    """
    p = point(build("AMC"), "2026-07-31")
    assert p["short_interest"] == 46_522_596
    assert p["average_daily_volume"] == 58_703_088
    assert p["days_to_cover_finra"] == 1.0
    assert p["days_to_cover"] == 0.79
    assert p["days_to_cover_is_clamped"] is True


def test_brka_days_to_cover_of_one_is_not_flagged_as_clamped() -> None:
    """BRKA : `SI == ADV`, donc 1,00 est le VRAI ratio.

    Le contre-exemple qui interdit la règle naïve « `days_to_cover_finra == 1`
    ⇒ écrasé ». Sans lui, un titre dont le ratio vaut réellement 1 serait
    signalé comme non fiable.
    """
    p = point(build("BRKA"), "2026-07-31")
    assert p["short_interest"] == p["average_daily_volume"] == 161
    assert p["days_to_cover_finra"] == 1.0
    assert p["days_to_cover"] == 1.0
    assert p["days_to_cover_is_clamped"] is False


def test_aapl_days_to_cover_matches_finra_when_unclamped() -> None:
    p = point(build("AAPL"), "2026-07-31")
    assert p["days_to_cover"] == p["days_to_cover_finra"] == 2.42
    assert p["days_to_cover_is_clamped"] is False


def test_days_to_cover_is_null_not_zero_when_volume_is_missing() -> None:
    """ADV nul ⇒ `null`. Un ratio indéfini n'est pas un ratio de zéro."""
    assert si.days_to_cover(1_000, 0) is None
    assert si.days_to_cover(1_000, None) is None
    assert si.days_to_cover(None, 1_000) is None


# ---------------------------------------------------------------------------
# Ruptures de série
# ---------------------------------------------------------------------------


def test_goro_ticker_reassignment_breaks_the_series() -> None:
    """GORO change d'émetteur entre le 2026-07-15 et le 2026-07-31.

    « Gold Resource Corporation » devient « Goldgroup Mining Inc. ». FINRA
    affiche un `changePercent` de +1 031 % qui ne mesure rien d'autre que la
    substitution. Les DEUX signaux tombent — le nom ET le chaînage — et c'est
    ce cumul qui distingue une réattribution d'un simple renommage.
    """
    payload = build("GORO")
    p = point(payload, "2026-07-31")

    assert p["series_break"] is True
    assert set(p["series_break_reasons"]) == {
        si.BREAK_ISSUER_CHANGED,
        si.BREAK_CHAIN_MISMATCH,
    }
    assert p["issue_name"] == "Goldgroup Mining Inc."

    # La variation de +1 031 % ne doit jamais sortir.
    assert p["change_percent"] is None
    assert p["change_shares"] is None
    assert p["change_unavailable_reason"] == si.CHANGE_SERIES_BREAK

    assert payload["coverage"]["series_breaks"] == [
        {
            "settlement_date": "2026-07-31",
            "reasons": p["series_break_reasons"],
            "issue_name": "Goldgroup Mining Inc.",
        }
    ]


def test_a_hole_in_the_series_never_produces_a_chain_mismatch() -> None:
    """APRT 2026-07-31 : le cycle précédent manque, l'écart est ATTENDU.

    Le cycle 2026-07-15 est absent de la série, donc FINRA compare à un cycle
    vide et met `previous = 0` — là où le dernier point stocké (2026-06-30)
    portait 3 573. Sans le contrôle de consécutivité, cet écart passerait pour
    une contradiction de chaînage, et **toute série trouée fabriquerait de
    fausses ruptures**.

    Le trou est signalé comme trou. Rien d'autre.
    """
    payload = build("APRT")
    p = point(payload, "2026-07-31")

    assert "2026-07-15" in payload["coverage"]["gaps"]
    assert p["previous_short_interest"] is None
    assert p["series_break"] is False
    assert p["series_break_reasons"] == []
    # La variation reste neutralisée, mais pour la bonne raison.
    assert p["change_unavailable_reason"] == si.CHANGE_NO_PREVIOUS_CYCLE


def test_a_rename_alone_is_flagged_without_inventing_a_chain_mismatch() -> None:
    """APRT 2025-12-31 : le fonds est renommé, le chaînage tient.

    « AllianzIM U.S. Large Cap Buffe » devient « AllianzIM U.S. Equity
    Buffer10 » — un renommage, pas une réattribution : le chaînage est intact
    (1 635 = 1 635). Un seul signal tombe donc, et c'est ce qui permet à
    l'appelant de distinguer ce cas de GORO, où les deux tombent ensemble.

    On ne cherche PAS à décider si c'est un renommage ou un nouvel émetteur :
    rapprocher deux noms tronqués à 30 caractères relèverait de l'impression,
    pas de la contradiction vérifiable. On nomme le signal, l'appelant tranche.
    """
    p = point(build("APRT"), "2025-12-31")

    assert p["series_break_reasons"] == [si.BREAK_ISSUER_CHANGED]
    assert si.BREAK_CHAIN_MISMATCH not in p["series_break_reasons"]
    assert p["issue_name"] == "AllianzIM U.S. Equity Buffer10"


def test_emhlf_revisions_are_not_series_breaks() -> None:
    """EMHLF : FINRA révise le cycle précédent, `revisionFlag = 'R'`.

    Un écart de chaînage EXPLIQUÉ par un `R` est une correction, pas une
    rupture — mesuré, 8 des 10 écarts d'un snapshot à l'autre sont dans ce cas.
    Les traiter comme des ruptures couperait la courbe à chaque correction.
    """
    payload = build("EMHLF")
    for settlement in ("2025-12-31", "2026-07-31"):
        p = point(payload, settlement)
        assert p["previous_cycle_revised"] is True
        assert si.BREAK_CHAIN_MISMATCH not in p["series_break_reasons"]


def test_aapl_series_has_no_break_at_all() -> None:
    payload = build("AAPL")
    assert payload["coverage"]["series_breaks"] == []
    assert all(p["series_break"] is False for p in payload["series"])


# ---------------------------------------------------------------------------
# Trous — null n'est pas 0
# ---------------------------------------------------------------------------


def test_gaps_are_listed_and_never_filled() -> None:
    """AAEQ a quatre trous mesurés. Ils sont nommés, pas comblés.

    Aucun point n'est créé pour une date absente : la série ne contient que
    des cycles réellement déclarés, et `coverage.gaps` dit lesquels manquent
    pour que le front interrompe la courbe.
    """
    payload = build("AAEQ")
    assert payload["coverage"]["gaps"] == [
        "2026-03-31",
        "2026-04-15",
        "2026-05-15",
        "2026-07-15",
    ]

    dates_servies = {p["settlement_date"] for p in payload["series"]}
    assert dates_servies.isdisjoint(payload["coverage"]["gaps"])
    assert payload["coverage"]["points"] == len(payload["series"]) == 11
    assert payload["coverage"]["expected_points"] == 15


def test_no_point_ever_carries_a_zero_short_interest() -> None:
    """FINRA ne publie jamais `currentShortPosition == 0` (0 ligne / 22 341).

    Corollaire : une absence signifie « aucune position déclarée », ce qui
    n'est pas « position nulle ». Si un 0 apparaissait un jour dans un
    payload, ce serait un bug de construction, pas une donnée.
    """
    for ticker in FIXTURES:
        for p in build(ticker)["series"]:
            assert p["short_interest"] is None or p["short_interest"] > 0


def test_empty_input_is_a_valid_answer_not_an_error() -> None:
    """Aucune ligne (HTTP 204) ⇒ structure vide et valide, jamais une erreur."""
    payload = si.build_short_interest(
        [], symbol="NOSUCH", finra_symbol="NOSUCH", today=TODAY
    )
    assert payload["latest"] is None
    assert payload["series"] == []
    assert payload["coverage"]["points"] == 0
    assert payload["coverage"]["range"] is None
    assert payload["coverage"]["gaps"] == []


# ---------------------------------------------------------------------------
# Neutralisation des variations
# ---------------------------------------------------------------------------


def test_change_percent_of_100_without_previous_cycle_is_neutralised() -> None:
    """`changePercent = 100` + `previous = 0` est une CONVENTION, pas une hausse.

    515 lignes sur 22 341 sont dans ce cas. Relayer le 100 afficherait un
    doublement imaginaire à chaque réapparition d'un titre.
    """
    payload = build("AAEQ")
    p = point(payload, "2026-04-30")

    assert p["previous_short_interest"] is None
    assert p["change_percent"] is None
    assert p["change_shares"] is None
    assert p["change_unavailable_reason"] == si.CHANGE_NO_PREVIOUS_CYCLE

    # La donnée brute portait bien le 100 trompeur.
    brut = next(
        r for r in FIXTURES["AAEQ"] if r["settlementDate"] == "2026-04-30"
    )
    assert brut["changePercent"] == 100


def test_change_percent_survives_on_a_normal_point() -> None:
    p = point(build("AAPL"), "2026-07-31")
    assert p["change_percent"] == -3.37
    assert p["change_shares"] is not None
    assert p["change_unavailable_reason"] is None


# ---------------------------------------------------------------------------
# Fraîcheur
# ---------------------------------------------------------------------------


def test_latest_carries_publication_date_and_age() -> None:
    """L'âge de la donnée est calculé, pas deviné.

    Au 2026-08-19, le dernier settlement publié est le 2026-07-31 (paru le
    2026-08-11) : la position affichée a 19 jours. C'est ce chiffre qui doit
    remonter jusqu'au front.
    """
    latest = build("AAPL")["latest"]
    assert latest["settlement_date"] == "2026-07-31"
    assert latest["published_date"] == "2026-08-11"
    assert latest["data_age_days"] == 19


def test_latest_is_the_last_point_of_the_series() -> None:
    payload = build("AAPL")
    latest, last = payload["latest"], payload["series"][-1]
    for key in last:
        assert latest[key] == last[key]


def test_rows_are_ordered_regardless_of_input_order() -> None:
    """L'API ne sait pas trier — l'ordre est notre responsabilité.

    Le tri côté serveur est refusé (HTTP 400) tant que les clés de partition
    ne sont pas figées par un filtre EQUAL.
    """
    payload = si.build_short_interest(
        list(reversed(FIXTURES["AAPL"])),
        symbol="AAPL",
        finra_symbol="AAPL",
        today=TODAY,
    )
    dates = [p["settlement_date"] for p in payload["series"]]
    assert dates == sorted(dates)
    assert payload["latest"]["settlement_date"] == "2026-07-31"
