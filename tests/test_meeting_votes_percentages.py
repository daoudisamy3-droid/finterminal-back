"""D212 — un pourcentage n'est pas un nombre de voix.

Les lignes sont recopiées des 8-K gelés dans `docs/phase0/voix-pourcentages-brut.json`.
"""

from __future__ import annotations

from app.services import meeting_votes as mv

KO_HEADER = ["FOR", "% FOR", "AGAINST", "% AGAINST", "ABSTENTIONS", "BROKER NON-VOTES"]
KO_ALLEN = ["Herb Allen", "3,070,951,760", "95.76", "135,974,332", "4.24", "7,088,305", "463,652,223"]


def votes(rows: list[list[str]]) -> list[dict]:
    read = mv.read_table(rows)
    return read["results"] if read else []


def numbers(row: dict) -> tuple:
    return tuple(row[k] for k in (*mv._VOTE_KINDS, "pct_published"))


def test_a_percent_against_column_never_replaces_the_votes_against():
    allen = votes([KO_HEADER, KO_ALLEN])[0]
    assert numbers(allen) == (3070951760, 135974332, None, 7088305, 463652223, 95.76)


def test_the_published_percentage_is_the_one_of_the_votes_for():
    """AXTI : la seconde colonne « % » est celle des voix retenues."""
    young = votes([["Name of Director", "For", "%", "Withheld", "%", "Broker Non-Votes"],
                   ["Dr. Morris Young", "18,418,094", "98.26%", "326,349", "1.74%", "10,162,780"]])[0]
    assert numbers(young) == (18418094, None, 326349, None, 10162780, 98.26)


def test_a_single_percentage_against_is_not_served_as_the_published_one():
    row = votes([["Nominee", "For", "Against", "% Against"], ["A Person", "900,000", "100,000", "10.0%"]])[0]
    assert numbers(row) == (900000, 100000, None, None, None, None)


def test_a_repeated_vote_column_never_replaces_the_first():
    row = votes([["Nominee", "For", "Against", "For", "Against"],
                 ["A Person", "900,000", "100,000", "90.0", "10.0"]])[0]
    assert (row["for"], row["against"]) == (900000, 100000)


def test_a_resolution_number_is_not_a_vote():
    """HIW : « (2) » devant le libellé décalait toute la ligne d'un cran."""
    header = ["Matter", "For", "Against", "Abstain/ Withheld", "Broker Non-Votes"]
    auditor = ["(2)", "Ratification of appointment of Deloitte", "99,990,150", "785,813", "52,368"]
    read = mv.read_table([header, auditor])
    assert read["results"] == [] and read["unaligned"] == 1
    full = mv.read_table([header, [*auditor, "0"]])["results"][0]
    assert numbers(full) == (99990150, 785813, 52368, None, 0, None)
    assert full["label"] == "Ratification of appointment of Deloitte"


def test_one_row_per_kind_of_vote_with_its_percentage():
    """KO, résolutions 2 à 8 : sept résultats que rien ne signalait manquants."""
    row = votes([["Votes Cast For:", "2,906,500,165", "90.84", "%"],
                 ["Votes Cast Against:", "293,071,998", "9.16", "%"],
                 ["Abstentions:", "14,455,974"],
                 ["Broker Non-Votes:", "463,652,223"]])[0]
    assert numbers(row) == (2906500165, 293071998, None, 14455974, 463652223, 90.84)


def test_one_row_per_kind_of_vote_under_a_title_row():
    """AMC (deux pourcentages : le premier, celui des voix exprimées) et RBCAA."""
    amc = votes([["Shares", "% Votes Cast", "% Shares Outstanding"],
                 ["For", "336,901,222", "90.5%", "37.7%"],
                 ["Withheld", "35,524,516", "9.5%", "4.0%"],
                 ["Broker Non-Votes", "180,463,416", "20.2%"]])[0]
    assert numbers(amc) == (336901222, None, 35524516, None, 180463416, 90.5)
    rbcaa = votes([["​", "​", "​"],
                   ["Votes For", "​", "35,141,356"],
                   ["Votes Against", "​", "16,037"],
                   ["Votes Abstained", "​", "12,647"]])[0]
    assert (rbcaa["for"], rbcaa["against"]) == (35141356, 16037)


def test_a_percentage_of_all_outstanding_shares_is_not_the_published_one():
    """NEO la publie en premier ; ESE en second, sous un long intitulé."""
    neo = votes([["Number of Votes", "Outstanding %", "Voted %"],
                 ["For", "91,781,833", "70.52%", "83.19%"],
                 ["Against", "18,534,236", "14.24%", "16.80%"]])[0]
    assert neo["pct_published"] == 83.19
    untitled = votes([["For", "91,781,833", "70.52%", "83.19%"], ["Against", "18,534,236", "14.24%", "16.80%"]])[0]
    assert untitled["for"] == 91781833 and untitled["pct_published"] is None
    ese = votes([["Nominee", "For", "Withhold", "Percent of all Outstanding Shares Voting For"],
                 ["Patrick M. Dewar", "22,753,584", "840,225", "87.9%"]])[0]
    assert ese["pct_published"] is None


def test_two_resolutions_in_one_column_are_refused():
    """DIOD, PFE : plusieurs résolutions empilées, la dernière écraserait la première."""
    block = [["For:", "41,527,713"], ["Withhold:", "100,550"], ["Broker Non-Votes:", "2,168,205"]]
    assert votes(block + block) == []


def test_a_count_of_holders_before_the_count_of_shares_is_refused():
    """CCL, vote des porteurs : « 1,362 | 81.46 | 67,041,711 », on ne sait pas lequel servir."""
    assert votes([["FOR", "1,362", "81.46", "67,041,711", "94.97"],
                  ["AGAINST", "310", "18.54", "3,547,156", "5.03"]]) == []


def test_a_published_fraction_of_a_vote_is_kept():
    """KLAC publie des fractions de voix : la décimale n'est pas une erreur."""
    row = votes([["Name", "For", "Against", "Abstain", "Broker Non-Votes"],
                 ["Robert Calderoni", "984,937,183.204534", "87,208,160.052061", "6,146,265", "87,463,171"]])[0]
    assert row["against"] == 87208160.052061


def test_a_lone_comma_does_not_lose_the_document():
    """HOPE : la page de garde écrit l'adresse « Los Angeles | , | California »."""
    cover = "<table><tr><td>,</td><td>California</td></tr></table>"
    ballot = ("<table><tr><td>For:</td><td>109,712,291</td></tr>"
              "<tr><td>Against:</td><td>3,522,166</td></tr></table>")
    results = mv.parse_document(f"<html><body>{cover}{ballot}</body></html>")["results"]
    assert [r["for"] for r in results] == [109712291]
    assert mv._value(",") is None and mv._value(".%") is None
