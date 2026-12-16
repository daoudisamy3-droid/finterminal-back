"""D214 — des tableaux de votes entiers n'étaient pas lus.

Les lignes sont recopiées des 8-K gelés dans `docs/phase0/voix-pourcentages-brut.json`.
"""

from __future__ import annotations

from app.services import meeting_votes as mv

Z = "​"


def votes(rows: list[list[str]]) -> list[dict]:
    read = mv.read_table(rows)
    return read["results"] if read else []


def numbers(row: dict) -> tuple:
    return tuple(row[k] for k in (*mv._VOTE_KINDS, "pct_published"))


def document(body: str) -> dict:
    return mv.parse_document(f"<html><body>{body}</body></html>")


def html(rows: list[list[str]]) -> str:
    return "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>"


def test_invisible_spacer_cells_are_not_values():
    """C, ORLY, UDR : un caractère invisible entre deux colonnes."""
    row = votes([[f"{Z} {Z}"],
                 ["Nominees", f"{Z} {Z}", "FOR", f"{Z} {Z}", "AGAINST", f"{Z} {Z}", "ABSTAINED", f"{Z} {Z}", "BROKER NON-VOTES"],
                 ["Titi Cole", Z, "1,244,689,777", Z, "20,880,382", Z, "2,908,737", Z, "162,993,405"]])[0]
    assert row["label"] == "Titi Cole"
    assert numbers(row) == (1244689777, 20880382, None, 2908737, 162993405, None)


def test_a_spacer_never_shifts_a_row_whose_value_is_missing():
    read = mv.read_table([["For", "Against", "Abstain", "Broker Non-Votes"],
                          ["15,981,644", Z, "30,035", "6,628"]])
    assert read["results"] == [] and read["unaligned"] == 1


def test_percentages_between_the_votes():
    """SHOP (intitulé sur deux étages), ACN, CP et APD."""
    shop = votes([["Votes For", "Votes Against", "Broker Non-Votes"],
                  ["Number", "Percentage", "Number", "Percentage", "Number"],
                  ["235,153,526", "13.86%", "1,460,922,955", "86.14%", "76,273,736"]])[0]
    assert numbers(shop) == (235153526, 1460922955, None, None, 76273736, 13.86)
    acn = votes([["Proposals", "For", "Against", "Abstained", "Broker Non-Votes"],
                 ["Alan Jope", "452,499,353", "98.69", "%", "6,003,912", "1.31", "%", "841,077", "45,621,294"]])[0]
    assert numbers(acn) == (452499353, 6003912, None, 841077, 45621294, 98.69)
    cp = votes([["Name", "For", "Against", "Withheld/Abstained", "Broker Non-Votes"],
                ["Keith Creel", "705,982,913 (99.66%", ")", "2,430,186 (0.34%", ")", "0", "(0%)", "20,897,212"]])[0]
    assert numbers(cp) == (705982913, 2430186, 0, None, 20897212, 99.66)
    apd = votes([["Votes For", "Votes Against", "Votes Abstained", "Broker Non-Votes"],
                 ["180,121,816 (96.25% of the votes cast)", "7,002,770", "438,188", "15,064,481"]])[0]
    assert numbers(apd) == (180121816, 7002770, None, 438188, 15064481, 96.25)


def test_two_tier_header_without_a_percent_sign_in_the_cells():
    """TGT : « 97.5 » n'est un pourcentage que par son intitulé. BPRE en publie deux."""
    tgt = votes([["For", "Against", "Broker"],
                 ["Nominee", "Shares", "%", "Shares", "%", "Abstain", "Non-Votes"],
                 ["David P. Abney", "327,624,367", "97.5", "8,496,692", "2.5", "871,117", "55,551,812"]])[0]
    assert numbers(tgt) == (327624367, 8496692, None, 871117, 55551812, 97.5)
    three = ["Shares Voted", "% of Voted Shares", "% of Outstanding Shares"]
    bpre = votes([["FOR", "WITHHOLD"], three * 2,
                  ["Romano Tio", "97,819,936", "90.07%", "68.38%", "10,785,196", "9.93%", "7.54%"]])[0]
    assert numbers(bpre) == (97819936, None, 10785196, None, None, 90.07)


def test_broker_non_votes_named_on_the_row_above():
    """CDP."""
    row = votes([["Votes Cast", "Broker Non-Votes"], ["For", "Against", "Abstain"],
                 ["Proposal 2: Advisory Vote", "102,933,753", "3,358,289", "50,096", "1,640,004"]])[0]
    assert numbers(row) == (102933753, 3358289, None, 50096, 1640004, None)


def test_a_column_that_is_not_a_kind_of_vote_keeps_its_place():
    """SYY (« Votes Cast » au milieu), SPXC (fin de mandat), MRVL (« BNV », total)."""
    syy = votes([["Votes For", "Votes Against", "Votes Cast", "Abstentions", "Broker Non-Votes"],
                 ["331,098,763", "39,773,150", "370,871,913", "1,045,451", "50,128,581"]])[0]
    assert numbers(syy) == (331098763, 39773150, None, 1045451, 50128581, None)
    spxc = votes([["Director Nominee", "Term Expiring", "For", "Against", "Abstain", "Broker Non-Votes"],
                  ["Ricky D. Puckett", "2027", "46,077,470", "471,357", "35,502", "1,711,274"]])[0]
    assert (spxc["label"], spxc["for"], spxc["broker_non_votes"]) == ("Ricky D. Puckett", 46077470, 1711274)
    total = [["FOR", "AGAINST", "ABSTAIN", "BNV", "TOTAL"],
             ["Sara Andrews", "587,110,703", "404,366", "477,816", "122,479,860", "710,472,745"]]
    assert numbers(votes(total)[0]) == (587110703, 404366, None, 477816, 122479860, None)


def test_a_total_never_becomes_the_broker_non_votes():
    """Une colonne vide de moins : la ligne est comptée, pas décalée d'un cran."""
    read = mv.read_table([["FOR", "AGAINST", "ABSTAIN", "BNV", "TOTAL"], ["700", "20", "10", "730"]])
    assert read["results"] == [] and read["unaligned"] == 1


def test_a_dashed_zero_is_a_zero_and_dashes_are_an_absence():
    """SCI, CVBF : « -0- ». UNF : « -- ». SBUX : « —— ». DAL : « Not Applicable »."""
    assert mv._value("-0-") == ("n", 0)
    for cell in ("--", "---", "——", "Not Applicable", "̶"):
        assert mv._value(cell) == ("null", None), cell


def test_column_titles_written_as_sentences():
    """DE, DTE, WTS."""
    de = votes([["Shares Voted For Proposal", "Shares Voted Against Proposal", "Abstain", "Broker Non-Votes"],
                ["2,065,023", "202,929,899", "2,185,643", "30,832,733"]])[0]
    assert (de["for"], de["against"]) == (2065023, 202929899)
    dte = votes([["Total Votes For Each Director", "Total Votes Withheld From Each Director", "Broker Non-Votes"],
                 ["Nicholas K. Akins", "154,583,005", "1,034,061", "20,539,866"]])[0]
    assert (dte["for"], dte["withheld"]) == (154583005, 1034061)
    wts = votes([[Z, Z, Z],
                 [Z, "Number of votes cast for the proposal:", "82,418,117"],
                 [Z, "Number of votes cast against the proposal:", "1,393,242"],
                 [Z, "Number of broker non-votes:", "996,522"]])[0]
    assert numbers(wts) == (82418117, 1393242, None, None, 996522, None)


def test_a_long_title_in_the_header_is_the_name_not_the_for_column():
    """SYF : « … Firm of the Company for 2026 | FOR | AGAINST »."""
    title = "Ratification of Selection of KPMG LLP as Independent Registered Public Accounting Firm for 2026"
    row = votes([[title, "FOR", "AGAINST", "ABSTAIN", "BROKER NON-VOTES"],
                 ["305,208,523", "4,899,874", "116,965", "0"]])[0]
    assert (row["for"], row["against"], row["label"]) == (305208523, 4899874, title)


def test_stacked_resolutions_are_separated_by_their_title():
    """PFE, DIOD et VLO : jamais deux résolutions dans une."""
    pfe = votes([["2. The proposal to ratify the selection of KPMG LLP was approved based upon the following votes:"],
                 ["Votes for approval", "4,160,827,231"], ["Votes against", "321,979,096"], ["Broker non-votes", "n/a"],
                 ["3. The proposal to approve the Pfizer Plan was approved based upon the following votes:"],
                 ["Votes for approval", "3,227,692,578"], ["Votes against", "305,428,376"]])
    assert [(r["label"], r["for"], r["against"]) for r in pfe] == [
        ("2. The proposal to ratify the selection of KPMG LLP", 4160827231, 321979096),
        ("3. The proposal to approve the Pfizer Plan", 3227692578, 305428376)]
    diod = votes([["Elizabeth Bull", "For:", "41,527,713.36"], ["Withhold:", "100,550.00"],
                  ["Gary Yu", "For:", "41,508,262.36"], ["Withhold:", "120,001.00"]])
    assert [(r["label"], r["withheld"]) for r in diod] == [("Elizabeth Bull", 100550.0), ("Gary Yu", 120001.0)]
    vlo = votes([["Fred M. Diaz", "shares voted", "required vote *", "vote received"],
                 ["for", "235,395,943", ">50.0", "%", "99.17", "%"], ["against", "1,968,115"]])[0]
    assert (vlo["label"], vlo["pct_published"]) == ("Fred M. Diaz", 99.17)


def test_one_column_per_nominee():
    """PEGA."""
    rows = votes([["Rohit Ghai", "Peter Gyenes"], ["FOR", "150,432,891", "146,066,850"],
                  ["AGAINST", "2,135,048", "6,492,055"], ["NON VOTES", "7,091,361", "7,091,361"]])
    assert [(r["label"], r["for"], r["against"]) for r in rows] == [
        ("Rohit Ghai", 150432891, 2135048), ("Peter Gyenes", 146066850, 6492055)]


def test_a_percentage_or_a_comment_on_its_own_row():
    """TGT, NWSA, DXPE et EME."""
    tgt = votes([["For:", "Shares", "128,544,372"], ["%", "38.1"], ["Against:", "Shares", "206,796,796"], ["%", "61.4"]])[0]
    assert numbers(tgt) == (128544372, 206796796, None, None, None, 38.1)
    nwsa = votes([["For:", "145,814,371"], ["98.8%"], ["Against:", "1,731,964"], ["1.2%"]])[0]
    assert (nwsa["against"], nwsa["pct_published"]) == (1731964, 98.8)
    dxpe = votes([["For", "13,230,682"], ["% For", "97.6%"], ["Against", "313,927"], ["Vote Results", "Approved"]])[0]
    assert (dxpe["label"], dxpe["pct_published"]) == (None, 97.6)
    eme = votes([["Shares For", "36,270,830"], ["Shares Against", "3,248,493"],
                 ["There were no broker non-votes on this proposal."]])[0]
    assert (eme["for"], eme["broker_non_votes"]) == (36270830, None)


def test_a_row_of_percentages_is_not_a_second_resolution():
    """BNY : sous les voix, la même ligne en pourcentages."""
    rows = votes([["For", "Against", "Abstained"], ["317,099,734", "253,650,298", "1,796,676"],
                  ["55.39%", "44.30%", "0.31%"]])
    assert len(rows) == 1 and numbers(rows[0]) == (317099734, 253650298, None, 1796676, None, 55.39)


def test_the_outcome_is_never_part_of_the_label():
    """MSFT : « John Collison | … | Elected »."""
    rows = votes([["Nominee", "For", "Against", "Outcome"],
                  ["John Collison", "5,300,000,000", "40,000,000", "Elected"]])
    assert rows[0]["label"] == "John Collison"


def test_the_text_before_names_without_judging():
    """PEP, ZS, ORI : l'objet du vote, jamais son sens."""
    ballot = html([["For", "Against"], ["900,000", "100,000"]])

    def label(text: str) -> str | None:
        return document(f"<p>{text}</p>{ballot}")["results"][0]["label"]

    assert label("(4) The shareholders voted against a shareholder proposal regarding an independent board chair") \
        == "a shareholder proposal regarding an independent board chair"
    assert label("2. Advisory Vote on Executive Compensation. The stockholders voted to approve the compensation.") \
        == "2. Advisory Vote on Executive Compensation"
    assert label("The shareholders voted to approve this proposal as follows:") is None


def test_one_text_does_not_name_several_results():
    """LEA, BIO : trois résultats sans nom prenaient tous la phrase d'introduction."""
    rows = html([["For", "Against"], ["900,000", "100,000"], ["800,000", "200,000"]])
    read = document(f"<p>Lear Corporation held its Annual Meeting of Shareholders on May 14</p>{rows}")
    assert [r["label"] for r in read["results"]] == [None, None]


def test_a_refused_ballot_is_counted():
    """CCL : porteurs et titres mêlés. Rien n'est servi, et le bloc le dit."""
    read = document(html([["FOR", "1,362", "81.46", "67,041,711"], ["AGAINST", "310", "18.54", "3,547,156"]]))
    assert read["results"] == [] and read["tables_not_read"] == 1
    # ERAS : tout sur une seule ligne, lue comme un intitulé sans rien dessous.
    eras = [["For", "264,569,118", "Withheld", "1,434,485", "Against", "70,303"]]
    assert document(html(eras))["tables_not_read"] == 1
    assert document(html([["Revenue", "1,362"], ["Costs", "310"]]))["tables_not_read"] == 0


def test_a_number_before_the_title_and_the_count_before_the_word():
    """CVX : « (4) | The stockholder proposal … ». BFH : « 34,147,196 | For »."""
    cvx = votes([["(4)", "The stockholder proposal regarding an independent chair was not approved based upon the following votes:"],
                 ["Votes For", "203,629,621", "14.5%"], ["Votes Against", "1,202,445,396", "85.5%"]])[0]
    assert (cvx["label"], cvx["for"], cvx["pct_published"]) == (
        "The stockholder proposal regarding an independent chair", 203629621, 14.5)
    bfh = votes([["34,147,196", "For"], ["133,556", "Against"], ["7,681", "Abstain"], ["3,552,752", "Broker Non-Votes"]])[0]
    assert numbers(bfh) == (34147196, 133556, None, 7681, 3552752, None)


def test_a_total_row_is_accepted_only_when_it_is_the_sum():
    """SSB."""
    rows = [["Voting For", "76,476,826"], ["Voting Against", "3,844,185"], ["Abstain from Voting", "93,479"],
            ["Non-Votes", "8,698,131"]]
    assert numbers(votes([*rows, [Z, "89,112,621"]])[0]) == (76476826, 3844185, None, 93479, 8698131, None)
    assert votes([*rows, [Z, "89,112,622"]]) == []


def test_two_nominees_in_one_row_are_counted_not_served():
    """TR : « Ellen R. Gordon Virginia L. Gordon | 340,344,987 340,634,747 »."""
    read = mv.read_table([["", "Votes For", "Votes Withheld"],
                          ["Ellen R. Gordon Virginia L. Gordon", "340,344,987 340,634,747", "5,047,407 4,757,647"],
                          ["Karen G. Mills", "340,952,078", "4,440,316"]])
    assert [r["label"] for r in read["results"]] == ["Karen G. Mills"] and read["unaligned"] == 1


def test_a_percentage_of_all_shares_hidden_in_a_footnote_is_not_served():
    """ULTA : 69,77 % des actions émises, quand 86 % des voix exprimées sont pour."""
    ulta = votes([["For", "Against", "Abstain", "Broker Non-Votes"],
                  ["Votes", "Percentage (3)", "Votes", "Percentage (3)", "Votes", "Percentage (3)", "Votes", "Percentage"],
                  ["30,394,172", "69.77%", "4,878,646", "11.20%", "43,103", "0.10%", "2,765,202", "N/A"]])[0]
    assert numbers(ulta) == (30394172, 4878646, None, 43103, 2765202, None)
