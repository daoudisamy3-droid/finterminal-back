"""Alertes de dépôt SEC — logique pure, cache, route et vocabulaire.

Tout ce fichier tourne **hors réseau**, sur des extraits RÉELS de
`submissions/CIK….json` figés par `python -m scripts.extract_filing_alerts_fixtures`.
Chaque émetteur du dossier protège une décision nommée ; la liste est dans le
docstring du script, et `test_every_fixture_protects_a_named_decision` vérifie
qu'elle ne se vide pas en silence.

Les nombres attendus ci-dessous BOUGENT quand on ré-extrait. C'est voulu, comme
pour les fixtures risque : un nombre attendu qui ne bouge pas quand la donnée
bouge ne teste rien.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.services import filing_alerts as fa
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache

FIXTURES = Path(__file__).parent / "fixtures" / "filing_alerts"

# Date d'extraction des fixtures. Figée : un `date.today()` ferait glisser la
# fenêtre de 24 mois d'un jour par jour, et les comptes attendus avec elle.
TODAY = date(2026, 9, 18)


def _run(coro):
    return asyncio.run(coro)


def submissions(symbol: str) -> dict:
    return json.loads(
        (FIXTURES / f"submissions_{symbol}.json").read_text(encoding="utf-8")
    )


def payload(symbol: str, *, months: int = fa.DEFAULT_MONTHS, limit: int = fa.DEFAULT_LIMIT):
    return fa.build_payload(
        fa.extract_alerts(submissions(symbol)), today=TODAY, months=months, limit=limit
    )


# ---------------------------------------------------------------------------
# Ce que `submissions` contient vraiment
# ---------------------------------------------------------------------------

PANEL = ("QMCO", "SPWR", "IMMR", "RIO", "SPY", "WFC", "XOM")


def test_every_fixture_protects_a_named_decision():
    """Un dossier de fixtures sans sa liste, c'est du poids sans garde."""
    doc = (
        Path(__file__).parents[1] / "scripts" / "extract_filing_alerts_fixtures.py"
    ).read_text(encoding="utf-8")
    on_disk = {p.stem.replace("submissions_", "") for p in FIXTURES.glob("submissions_*.json")}
    assert on_disk == set(PANEL)
    for symbol in PANEL:
        assert f"**{symbol}**" in doc, symbol


def test_the_items_column_exists_and_is_filled_on_every_eight_k():
    """LA mesure qui a décidé du chantier : `items` est complet, à 100 %.

    C'était le point à trancher avant tout le reste. Si la colonne était
    partielle, un 8-K item 4.02 se serait lu comme un 8-K sans item, et il
    aurait fallu ouvrir chaque document — un appel réseau par dépôt. Mesuré le
    2026-09-18 sur 33 émetteurs et 3 631 8-K : 3 631 portent un `items` non
    vide. Les 7 émetteurs figés ici en portent 528.
    """
    total = filled = 0
    for symbol in PANEL:
        recent = submissions(symbol)["filings"]["recent"]
        for form, items in zip(recent["form"], recent["items"]):
            if str(form).strip().upper().startswith("8-K"):
                total += 1
                if str(items or "").strip():
                    filled += 1
    assert total == 528
    assert filled == total, "un 8-K sans items changerait toute la décision"


def test_the_document_description_never_disambiguates_an_amendment():
    """Pourquoi l'étiquette dit « modifié » et jamais « retraitement ».

    Un `10-K/A` peut être un retraitement de comptes — ou simplement la Partie
    III déposée par avenant quand le proxy sort tard. La seule colonne qui
    pourrait trancher, `primaryDocDescription`, ne le fait jamais : elle répète
    la forme. Le module ne la lit donc pas, et l'étiquette servie s'arrête au
    fait.
    """
    seen = set()
    for symbol in PANEL:
        recent = submissions(symbol)["filings"]["recent"]
        for form, desc in zip(recent["form"], recent["primaryDocDescription"]):
            if str(form).strip().upper() in {"10-K/A", "10-Q/A", "20-F/A"}:
                seen.add(str(desc or "").strip().upper())
    assert seen  # il y en a
    # Aucune description ne nomme un retraitement, ni quoi que ce soit d'autre
    # que la forme du document.
    for word in ("RESTAT", "PART III", "NON-RELIANCE", "ERROR"):
        assert not any(word in d for d in seen), word
    assert fa._columns(submissions("IMMR"))[0].keys() == {
        "form",
        "filingDate",
        "reportDate",
        "accessionNumber",
        "items",
    }


def test_parse_items_never_invents_one():
    assert fa.parse_items("2.02,9.01") == ["2.02", "9.01"]
    assert fa.parse_items(" 5.02 ") == ["5.02"]
    assert fa.parse_items("4.02,4.02") == ["4.02"]
    assert fa.parse_items("") == []
    assert fa.parse_items(None) == []


def test_an_eight_k_without_items_is_counted_but_never_served():
    """Un 8-K sans item identifiable n'est PAS une alerte.

    Le cas ne se produit sur aucun émetteur mesuré ; la branche existe parce
    qu'un émetteur sur les ~7 700 jamais testés peut la produire, et parce que
    la seule autre issue serait de deviner l'item.
    """
    raw = submissions("QMCO")
    recent = raw["filings"]["recent"]
    hits = [
        i
        for i, (f, it) in enumerate(zip(recent["form"], recent["items"]))
        if str(f).upper().startswith("8-K") and "4.02" in fa.parse_items(it)
    ]
    assert hits, "la fixture QMCO doit porter un 4.02"
    before = fa.extract_alerts(raw)
    assert any(a["item"] == "4.02" for a in before["alerts"])
    assert before["index"]["eight_k_without_items"] == 0

    for i in hits:
        recent["items"][i] = ""
    after = fa.extract_alerts(raw)
    assert not any(a["item"] == "4.02" for a in after["alerts"])
    assert after["index"]["eight_k_without_items"] == len(hits)


def test_misaligned_columns_never_pair_a_date_with_another_accession():
    """Colonnes de longueurs différentes : on tronque, on ne devine pas."""
    raw = submissions("XOM")
    raw["filings"]["recent"]["accessionNumber"] = raw["filings"]["recent"][
        "accessionNumber"
    ][:5]
    out = fa.extract_alerts(raw)
    assert out["index"]["filings_scanned"] == 5
    accessions = set(raw["filings"]["recent"]["accessionNumber"])
    assert all(a["accession_number"] in accessions for a in out["alerts"])


def test_an_index_that_is_not_one_yields_nothing_rather_than_raising():
    for garbage in (None, {}, {"filings": None}, {"filings": {"recent": []}}):
        out = fa.extract_alerts(garbage)
        assert out["alerts"] == []
        assert out["index"]["filings_scanned"] == 0


# ---------------------------------------------------------------------------
# Les types servis, sur données réelles
# ---------------------------------------------------------------------------


def test_quantum_carries_twelve_types_over_twenty_four_months():
    """L'émetteur complet : retard, retraitement annoncé, auditeur, dirigeants."""
    data = payload("QMCO")
    # D89 : six types de plus sur la même fixture (15 alertes que le périmètre à
    # neuf taisait), recomptés sur la colonne `items` brute.
    assert {k: v for k, v in data["counts_by_type"].items() if v} == {
        "accounts_declared_unreliable": 1,
        "late_financial_report": 3,
        "quarterly_report_amended": 1,
        "auditor_change": 1,
        "material_agreement": 4,
        "officer_or_director_change": 10,
        "material_agreement_terminated": 2,
        "financial_obligation_created": 3,
        "listing_notice": 3,
        "unregistered_equity_sale": 4,
        "charter_or_bylaw_amendment": 1,
        "shareholder_director_nominations": 2,
    }
    assert list(data["counts_by_type"]) == [s["type"] for s in fa.ALERT_TYPES]
    assert data["window"]["alerts_in_window"] == 35
    unreliable = [
        a for a in data["alerts"] if a["type"] == "accounts_declared_unreliable"
    ]
    assert unreliable[0]["form"] == "8-K"
    assert unreliable[0]["item"] == "4.02"
    assert unreliable[0]["filed_date"] == "2025-08-08"
    assert unreliable[0]["accession_number"] == "0000709283-25-000021"
    assert unreliable[0]["url"] == (
        "https://www.sec.gov/Archives/edgar/data/709283/000070928325000021/"
        "0000709283-25-000021-index.htm"
    )
    late = [a for a in data["alerts"] if a["type"] == "late_financial_report"]
    assert {a["form"] for a in late} == {"NT 10-K", "NT 10-Q"}
    assert all(a["item"] is None for a in late)


def test_an_amendment_and_a_non_reliance_notice_are_two_different_events():
    """IMMR les porte tous les deux, à des dates différentes.

    C'est la fixture qui interdit de déduire l'un de l'autre : un `10-K/A` sans
    4.02 reste « modifié », et un 4.02 sans `10-K/A` reste « déclaré non
    utilisable ». Les rapprocher serait une qualification qu'aucun champ de
    l'index ne porte.
    """
    alerts = fa.extract_alerts(submissions("IMMR"))["alerts"]
    amended = [a for a in alerts if a["type"] == "annual_report_amended"]
    unreliable = [a for a in alerts if a["type"] == "accounts_declared_unreliable"]
    assert len(amended) == 4
    assert len(unreliable) == 1
    assert unreliable[0]["filed_date"] == "2025-09-09"
    assert unreliable[0]["filed_date"] not in {a["filed_date"] for a in amended}
    assert all(a["label"] == "rapport annuel modifié après publication" for a in amended)


def test_one_eight_k_can_raise_several_alerts_and_keeps_its_accession():
    """XOM : un seul 8-K porte 1.01, 2.01, 2.03, 3.03, 5.02, 5.03, 9.01.

    Six de ces items sont dans le périmètre, `9.01` n'y est pas. Le dépôt
    produit donc six alertes qui partagent date, forme et accession — c'est
    la forme honnête : un item est un événement, pas un dépôt.
    """
    data = payload("XOM")
    assert data["window"]["alerts_in_window"] == 6
    assert len({a["accession_number"] for a in data["alerts"]}) == 1
    assert {a["item"] for a in data["alerts"]} == {
        "1.01", "2.01", "2.03", "3.03", "5.02", "5.03"
    }
    assert {a["filed_date"] for a in data["alerts"]} == {"2026-07-01"}


def test_excluded_items_are_named_in_the_payload_not_merely_absent():
    """Un périmètre fermé doit dire ce qu'il ferme."""
    data = payload("KO" if (FIXTURES / "submissions_KO.json").exists() else "QMCO")
    excluded = {row["item"] for row in data["excluded_items"]}
    assert excluded == {"2.02", "9.01", "5.07", "7.01", "8.01"} | {
        f"6.0{n}" for n in range(1, 7)
    }
    assert excluded.isdisjoint(fa.ITEM_TO_TYPE)
    assert all(row["reason"] for row in data["excluded_items"])
    # Aucun item écarté ne ressort comme alerte, sur tout le panel.
    for symbol in PANEL:
        served = {a["item"] for a in fa.extract_alerts(submissions(symbol))["alerts"]}
        assert served.isdisjoint(excluded), symbol


FORM_ROWS = re.findall(
    r"^\| (\d\.\d\d) \| (.+?) \| \d+ \| (événement|écartée[^|]*) \|$",
    (Path(__file__).parents[1] / "docs" / "sources" / "sec-form-8-k.md").read_text(
        encoding="utf-8"
    ),
    re.M,
)


def test_every_item_of_the_form_is_served_or_excluded_and_never_both():
    """D89 : le 8-K 2.05 d'ARDX ne donnait ni alerte ni motif d'écart.

    La règle de tri est celle du formulaire (`docs/sources/sec-form-8-k.md`) :
    tout événement est servi, sauf 2.02 et 5.07, servis par d'autres routes.
    """
    served = set(fa.ITEM_TO_TYPE)
    excluded = {row["item"] for row in fa.EXCLUDED_ITEMS}
    assert len(FORM_ROWS) == 33
    assert served | excluded == {item for item, _, _ in FORM_ROWS}
    assert not served & excluded
    events = {item for item, _, status in FORM_ROWS if status == "événement"}
    assert served == events - {"2.02", "5.07"}


def test_each_eight_k_type_carries_the_official_title_of_its_item():
    titles = {item: title for item, title, _ in FORM_ROWS}
    specs = {spec["type"]: spec for spec in fa.ALERT_TYPES}
    for item, alert_type in fa.ITEM_TO_TYPE.items():
        reference = specs[alert_type]["reference"].replace("'", "’")
        # 5.02 porte depuis l'origine un titre abrégé.
        if item != "5.02":
            assert reference == f"Item {item} — {titles[item]}".replace("'", "’"), item


def test_a_restructuring_filing_raises_an_alert():
    raw = {
        "cik": 1437402,
        "name": "ARDELYX, INC.",
        "filings": {
            "recent": {
                "form": ["8-K"],
                "filingDate": ["2026-12-03"],
                "reportDate": ["2026-12-03"],
                "accessionNumber": ["0000000000-26-000001"],
                "items": ["2.05,7.01,9.01"],
            }
        },
    }
    alerts = fa.extract_alerts(raw)["alerts"]
    assert [(a["type"], a["item"]) for a in alerts] == [("exit_or_disposal_costs", "2.05")]


def test_the_sixteen_new_types_are_read_after_the_nine_first_in_form_order():
    order = [spec["type"] for spec in fa.ALERT_TYPES]
    assert order[0] == "accounts_declared_unreliable"
    assert order[8] == "officer_or_director_change"
    items = {alert_type: item for item, alert_type in fa.ITEM_TO_TYPE.items()}
    later = [items[alert_type] for alert_type in order[9:]]
    assert len(later) == 16
    assert later == sorted(later)


def test_alerts_are_sorted_by_date_then_by_the_fixed_reading_order():
    data = payload("SPWR")
    dates = [a["filed_date"] for a in data["alerts"]]
    assert dates == sorted(dates, reverse=True)
    order = [spec["type"] for spec in fa.ALERT_TYPES]
    for earlier, later in zip(data["alerts"], data["alerts"][1:]):
        if earlier["filed_date"] == later["filed_date"]:
            assert order.index(earlier["type"]) <= order.index(later["type"])


# ---------------------------------------------------------------------------
# Absence d'alerte ≠ absence de risque
# ---------------------------------------------------------------------------


def test_a_foreign_private_issuer_files_no_eight_k_and_the_payload_says_so():
    """RIO passe la gate US, dépose en IFRS, et n'a AUCUN 8-K sur 1 001 dépôts.

    Zéro alerte y veut dire « aucun dépôt de ces formes-là », pas « rien à
    signaler » : il publie des 6-K, hors périmètre. Le payload sert la
    profondeur examinée et le nombre de 8-K vus, pour que l'écart soit lisible
    plutôt que déduit.
    """
    data = payload("RIO")
    assert data["window"]["alerts_in_window"] == 0
    assert data["coverage"]["eight_k_scanned"] == 0
    assert data["coverage"]["filings_scanned"] == 1001
    assert data["coverage"]["window_fully_covered"] is True
    # Au-delà de 24 mois il a bien déposé des amendements : le zéro est celui
    # de la fenêtre, pas celui de l'émetteur.
    assert data["coverage"]["alerts_total_in_index"] == 4
    assert "absence d'alerte n'est pas une absence de risque" in data["disclaimer"]


def test_the_disclaimer_counts_the_types_instead_of_naming_a_number():
    """Le nombre annoncé vient de `ALERT_TYPES`, il n'est plus écrit à la main.

    La v1 servait « fermé à sept types » quand le périmètre en portait neuf.
    Un périmètre fermé qui annonce mal sa taille invite à conclure sur ce
    qu'il n'a pas regardé — et c'est un défaut qu'aucun schéma ne trahit.
    """
    data = payload("RIO")
    assert f"fermé à {len(fa.ALERT_TYPES)} types" in data["disclaimer"]
    # Et le nombre annoncé est bien celui que `definitions` sert au lecteur.
    assert len(data["definitions"]) == len(fa.ALERT_TYPES)


def test_nothing_at_all_is_a_different_answer_from_nothing_in_the_window():
    """SPY : zéro alerte sur 367 mois. RIO : zéro sur 24, quatre au-delà."""
    spy = payload("SPY")
    assert spy["coverage"]["alerts_total_in_index"] == 0
    assert spy["coverage"]["depth_examined_months"] > 300
    assert payload("RIO")["coverage"]["alerts_total_in_index"] == 4


@pytest.mark.parametrize(
    "symbol,scanned,depth,pages",
    [("WFC", 1058, 12.0, 9), ("XOM", 29, 2.6, 0)],
)
def test_the_depth_examined_is_served_when_it_is_shorter_than_the_window(
    symbol, scanned, depth, pages
):
    """Deux causes opposées, la même sortie honnête.

    WFC dépose plus de mille fois par an : `recent` n'est plus « les 1 000
    derniers dépôts » mais une fenêtre glissante de 12 mois, avec 9 pages et
    16 297 dépôts derrière — que ce chantier ne télécharge JAMAIS. XOM
    (ExxonMobil Holdings Corp) est une holding neuve : 2,6 mois d'existence.
    Dans les deux cas, demander 24 mois n'en examine pas 24, et
    `window_fully_covered` le dit.
    """
    coverage = payload(symbol)["coverage"]
    assert coverage["filings_scanned"] == scanned
    assert coverage["depth_examined_months"] == pytest.approx(depth, abs=0.1)
    assert coverage["window_fully_covered"] is False
    assert coverage["extra_pages_not_fetched"] == pages


def test_a_window_the_index_covers_is_reported_as_covered():
    assert payload("QMCO", months=24)["coverage"]["window_fully_covered"] is True
    assert payload("QMCO", months=120)["coverage"]["window_fully_covered"] is True
    deepest = payload("QMCO", months=fa.MAX_MONTHS)
    assert deepest["window"]["months_requested"] == fa.MAX_MONTHS
    # 120 mois restent sous la profondeur de l'index de QMCO (159,4).
    assert deepest["coverage"]["depth_examined_months"] > fa.MAX_MONTHS


# ---------------------------------------------------------------------------
# Fenêtre, volume, plafond MCP
# ---------------------------------------------------------------------------


def test_the_window_is_applied_and_the_payload_says_what_it_hides():
    full = payload("SPWR", months=120, limit=fa.MAX_LIMIT)
    assert full["window"]["alerts_in_window"] == 169
    assert full["window"]["truncated"] is False
    assert full["window"]["alerts_hidden"] == 0

    capped = payload("SPWR", months=120, limit=10)
    assert capped["window"]["alerts_served"] == 10
    assert capped["window"]["alerts_in_window"] == 169
    assert capped["window"]["alerts_hidden"] == 159
    assert capped["window"]["truncated"] is True
    # Ce sont les plus RÉCENTES qui sont servies.
    assert capped["alerts"] == full["alerts"][:10]


def test_the_window_bounds_are_clamped_rather_than_raising():
    """Défense en profondeur : la route valide déjà en 422."""
    assert payload("QMCO", months=0)["window"]["months_requested"] == fa.MIN_MONTHS
    assert payload("QMCO", months=9999)["window"]["months_requested"] == fa.MAX_MONTHS
    assert payload("QMCO", limit=0)["window"]["limit"] == 1
    assert payload("QMCO", limit=99999)["window"]["limit"] == fa.MAX_LIMIT


def test_the_worst_real_payload_and_the_worst_possible_one_fit_under_200_kb():
    """Le plafond MCP est tenu par CONSTRUCTION, pas par chance.

    Pire cas réel du panel : SPWR sur 120 mois. Pire cas possible : `MAX_LIMIT`
    alertes portant l'étiquette la plus longue et un CIK à dix chiffres — 146
    Ko, soit 54 Ko de marge. À 500 il n'en resterait que 22, qu'un champ ajouté
    suffirait à manger.
    """

    def envelope(data, symbol="SPWR"):
        return len(
            json.dumps(
                {
                    "source": "edgar",
                    "data": data,
                    "symbol": symbol,
                    "family": "filing_alerts",
                },
                ensure_ascii=False,
            ).encode()
        )

    assert envelope(payload("SPWR", months=120, limit=fa.MAX_LIMIT)) < 70_000

    longest = max(fa.ALERT_TYPES, key=lambda s: len(s["label"]))
    one = {
        "type": longest["type"],
        "label": longest["label"],
        "form": "8-K12B/A",
        "item": "4.02",
        "filed_date": "2026-09-18",
        "report_date": "2026-09-17",
        "accession_number": "0001628280-26-059879",
        "url": fa.filing_url("1234567890", "0001628280-26-059879"),
    }
    synthetic = fa.build_payload(
        {
            "alerts": [dict(one) for _ in range(fa.MAX_LIMIT)],
            "entity_name": "X" * 120,
            "cik": 1234567890,
            "index": {"filings_scanned": 26173, "covers_from": "2015-01-01"},
        },
        today=TODAY,
        months=fa.MAX_MONTHS,
        limit=fa.MAX_LIMIT,
    )
    size = envelope(synthetic, "ZZZZZ")
    assert size < 200_000, size
    assert size > 140_000, "la marge doit rester mesurée, pas confortable par hasard"


def test_the_extraction_is_capped_before_any_window():
    raw = {
        "cik": 1,
        "name": "Serial Filer",
        "filings": {
            "recent": {
                "form": ["8-K"] * 4000,
                "filingDate": ["2026-01-02"] * 4000,
                "reportDate": [""] * 4000,
                "accessionNumber": [f"0000000001-26-{i:06d}" for i in range(4000)],
                "items": ["1.01,2.01,5.02"] * 4000,
            }
        },
    }
    out = fa.extract_alerts(raw)
    assert out["index"]["extraction_truncated"] is True
    assert len(out["alerts"]) <= fa.MAX_ALERTS_EXTRACTED


# ---------------------------------------------------------------------------
# Gravité, jamais verdict
# ---------------------------------------------------------------------------


def test_no_judgement_word_is_ever_served():
    """Cinquième vocabulaire du dépôt, et il ne juge rien du tout.

    Après `ACCUMULATION`/`DISTRIBUTION` (insiders), `BREADTH_*` (13F), la
    position ouverte du short interest et la position déclarée du COT. Celui-ci
    ne porte même pas de verdict : un type, une date, un lien, une étiquette.
    """
    text = json.dumps(
        [payload(s, months=120, limit=fa.MAX_LIMIT) for s in PANEL], ensure_ascii=False
    ).lower()
    # D89 : la rubrique 1.03 s'intitule « Bankruptcy or Receivership ». Servir un
    # événement sous son titre publié est une citation, pas un avis : seuls ses
    # trois libellés exacts sortent du texte relu, les mots restent interdits
    # partout ailleurs.
    spec = next(s for s in fa.ALERT_TYPES if s["type"] == "bankruptcy_or_receivership")
    for quoted in (spec["reference"], spec["label"], spec["type"]):
        text = text.replace(quoted.lower(), "")
    for word in (
        "danger",
        "fraud",
        "risqué",
        "alarm",
        "grave",
        "sévère",
        "critique",
        "suspect",
        "manipulat",
        "faillite",
        "bankrupt",
        "distress",
        "vendre",
        "acheter",
        "éviter",
        "warning",
        "red flag",
        "score",
        "note ",
        "extrême",
    ):
        assert word not in text, word
    # Et les vocabulaires des quatre autres familles ne fuient pas ici.
    for word in ("accumulation", "distribution", "breadth", "squeeze", "crowded"):
        assert word not in text, word


def test_the_module_source_itself_carries_no_judgement_label():
    """Le test précédent ne voit que les types présents dans le panel."""
    labels = " ".join(spec["label"] for spec in fa.ALERT_TYPES).lower()
    for word in ("danger", "grave", "alarm", "suspect", "frauduleux", "anormal"):
        assert word not in labels, word
    assert len(fa.ALERT_TYPES) == 25
    assert len({spec["type"] for spec in fa.ALERT_TYPES}) == 25


def test_definitions_name_the_field_each_type_is_read_from():
    """Une garantie n'est vérifiable que si sa source est nommée."""
    data = payload("QMCO")
    assert [d["type"] for d in data["definitions"]] == [
        s["type"] for s in fa.ALERT_TYPES
    ]
    for spec in data["definitions"]:
        assert spec["matched_on"] and spec["reference"] and spec["label"]
    matched = " ".join(d["matched_on"] for d in data["definitions"])
    for item in fa.ITEM_TO_TYPE:
        assert item in matched, item


def test_every_served_alert_carries_its_four_fields_and_nothing_else():
    for symbol in PANEL:
        for alert in payload(symbol, months=120, limit=fa.MAX_LIMIT)["alerts"]:
            assert set(alert) == {
                "type",
                "label",
                "form",
                "item",
                "filed_date",
                "report_date",
                "accession_number",
                "url",
            }
            assert alert["url"].startswith("https://www.sec.gov/Archives/edgar/data/")
            assert alert["url"].endswith("-index.htm")
            assert alert["label"] == dict(
                (s["type"], s["label"]) for s in fa.ALERT_TYPES
            )[alert["type"]]


def test_the_edgar_link_is_the_index_page_never_the_primary_document():
    """`primaryDocument` est parfois vide ; la page d'index existe toujours."""
    assert fa.filing_url("0000709283", "0000709283-25-000021") == (
        "https://www.sec.gov/Archives/edgar/data/709283/000070928325000021/"
        "0000709283-25-000021-index.htm"
    )
    assert fa.filing_url(None, "0000709283-25-000021") is None
    assert fa.filing_url("0000709283", "") is None


# ---------------------------------------------------------------------------
# Cache : versionné, dédié, et zéro appel de plus
# ---------------------------------------------------------------------------


def test_the_nominal_path_costs_no_extra_network_call():
    """L'index est DÉJÀ caché par `/filings` : le chantier ne coûte rien.

    C'est la contrainte qui a dessiné tout le reste. Un cache amorcé sur
    `EDGAR:SUBMISSIONS:…` suffit à servir la famille ; le transport httpx
    lève si quoi que ce soit part sur le réseau.
    """
    from app.services.edgar import EDGARService

    raw = submissions("QMCO")

    class _Primed(FakeCache):
        def __init__(self):
            self.written: dict[str, tuple] = {}

        async def get(self, key):
            if key.endswith("CIK_MAPPING"):
                return {"QMCO": "0000709283"}
            if "SUBMISSIONS" in key:
                return raw
            return self.written.get(key, (None,))[0]

        async def set(self, key, value, ttl):
            self.written[key] = (value, ttl)

    cache = _Primed()
    service = EDGARService(
        user_agent="FinTerminal test@example.com",
        cache=cache,
        limiter=RateLimiter(100_000),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"aucun appel réseau ne devait partir : {request.url}")

    service.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    extracted = _run(service.get_filing_alerts("QMCO"))
    assert len(extracted["alerts"]) == 158

    key = next(k for k in cache.written if "FILING_ALERTS" in k)
    value, ttl = cache.written[key]
    assert ttl == CACHE_TTL["filing_alerts"] == 21600
    assert value is extracted
    # Deuxième appel : servi par le cache dédié, sans même relire `submissions`.
    assert _run(service.get_filing_alerts("QMCO"))["alerts"] == extracted["alerts"]


def test_the_cache_key_carries_a_shape_version_and_its_own_namespace():
    from app.cache import Cache
    from app.services.edgar import EDGARService

    version = EDGARService._FILING_ALERTS_CACHE_VERSION
    assert version.startswith("v")
    key = Cache.build_key("edgar", "filing_alerts", "QMCO", version)
    assert key == f"edgar:FILING_ALERTS:QMCO:{version.upper()}"
    # Distincte de celle de `/filings`, qui porte le même index sous une autre
    # forme et un autre TTL.
    assert key != Cache.build_key("edgar", "submissions", "QMCO", "filings")


def test_the_dedicated_ttl_is_shorter_than_the_index_it_reads():
    """Deux caches superposés MULTIPLIENT leurs retards — règle de `/quality`.

    `submissions` vit 24 h. 24 h de plus feraient 48 h au pire sur la famille
    dont tout l'intérêt est la fraîcheur : un avis de dépôt tardif peut tomber
    n'importe quel jour ouvré.
    """
    assert CACHE_TTL["filing_alerts"] < CACHE_TTL["filings"]
    assert CACHE_TTL["filing_alerts"] == 21600


def test_the_window_parameters_stay_out_of_the_cache_key():
    """Élargir la fenêtre ne doit rien relire : même arbitrage qu'`/analyst-actions`."""
    import inspect

    from app.services.edgar import EDGARService

    source = inspect.getsource(EDGARService.get_filing_alerts)
    assert "months" not in source.split('"""')[2]
    assert "limit" not in source.split('"""')[2]


# ---------------------------------------------------------------------------
# La route
# ---------------------------------------------------------------------------


@pytest.fixture
def client():
    import app.main as main_module

    with TestClient(main_module.app) as test_client:
        yield test_client


class _EdgarStub:
    def __init__(self, symbol="QMCO"):
        self._extracted = fa.extract_alerts(submissions(symbol))
        self.calls = 0

    async def get_filing_alerts(self, symbol):
        self.calls += 1
        return self._extracted

    async def close(self):
        pass


def test_non_us_ticker_is_gated_404_with_a_flat_body(client):
    response = client.get("/api/v1/ticker/AIXA.DE/filing-alerts")
    assert response.status_code == 404
    body = response.json()
    assert body["error"] == "out_of_coverage"
    assert body["symbol"] == "AIXA.DE"


def test_the_route_wraps_the_payload_in_the_standard_envelope(client):
    import app.main as main_module

    main_module.app.state.edgar = _EdgarStub()
    response = client.get("/api/v1/ticker/QMCO/filing-alerts")

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "edgar"
    assert body["family"] == "filing_alerts"
    assert body["symbol"] == "QMCO"
    assert set(body["data"]) == {
        "window",
        "alerts",
        "counts_by_type",
        "coverage",
        "entity_name",
        "definitions",
        "excluded_items",
        "disclaimer",
        # Servi sur TOUS les émetteurs : « pas de fusion » est une information,
        # pas une absence. Ici la doublure ne porte pas de provenance, donc le
        # champ vaut `null` — la clé, elle, est toujours là.
        "cik_source",
    }
    assert "data" not in body["data"]


def test_the_route_bounds_its_parameters_in_422_before_any_work(client):
    import app.main as main_module

    stub = _EdgarStub()
    main_module.app.state.edgar = stub
    for query in ("months=0", "months=121", "limit=0", f"limit={fa.MAX_LIMIT + 1}"):
        assert client.get(f"/api/v1/ticker/QMCO/filing-alerts?{query}").status_code == 422
    assert stub.calls == 0, "un paramètre hors bornes ne doit rien coûter"


def test_the_route_applies_the_window_after_the_cache(client):
    import app.main as main_module

    stub = _EdgarStub("SPWR")
    main_module.app.state.edgar = stub
    wide = client.get("/api/v1/ticker/SPWR/filing-alerts?months=120&limit=400").json()
    narrow = client.get("/api/v1/ticker/SPWR/filing-alerts?months=120&limit=5").json()

    assert stub.calls == 2  # deux requêtes, mais le même jeu extrait
    assert wide["data"]["window"]["alerts_in_window"] == 169
    assert narrow["data"]["window"]["alerts_served"] == 5
    assert narrow["data"]["window"]["alerts_hidden"] == 164
    assert narrow["data"]["alerts"] == wide["data"]["alerts"][:5]


def test_an_unknown_us_ticker_is_a_frank_404_not_an_empty_200(client):
    import app.main as main_module
    from app.exceptions import TickerNotFoundError

    class _Missing:
        async def get_filing_alerts(self, symbol):
            raise TickerNotFoundError()

        async def close(self):
            pass

    main_module.app.state.edgar = _Missing()
    response = client.get("/api/v1/ticker/ZZZZ/filing-alerts")
    assert response.status_code == 404
    assert "error" not in response.json()


def test_a_source_failure_is_503_and_leaks_nothing(client):
    import app.main as main_module
    from app.exceptions import SourceUnavailableError

    class _Down:
        async def get_filing_alerts(self, symbol):
            raise SourceUnavailableError("edgar", "trace interne CompanyNotFoundError")

        async def close(self):
            pass

    main_module.app.state.edgar = _Down()
    response = client.get("/api/v1/ticker/QMCO/filing-alerts")
    assert response.status_code == 503
    assert "CompanyNotFoundError" not in response.json()["detail"]


def test_the_family_is_declared_in_both_routing_plans():
    from app.routing import _INTL_ROUTING, _US_ROUTING

    assert _US_ROUTING["filing_alerts"] == ["edgar"]
    assert _INTL_ROUTING["filing_alerts"] == []
