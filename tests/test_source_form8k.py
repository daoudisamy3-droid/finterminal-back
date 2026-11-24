"""La liste fermée d'événements du lot 12-1, relue dans le formulaire déposé.

Une transcription ne casse aucun test quand elle est fausse : ici chaque ligne
est rouverte dans le PDF, à la page qu'elle cite.
"""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

from pypdf import PdfReader

SOURCES = Path(__file__).resolve().parents[1] / "docs" / "sources"
PDF = SOURCES / "sec-form-8-k.pdf"
MD = (SOURCES / "sec-form-8-k.md").read_text(encoding="utf-8")

ROW = re.compile(r"^\| (\d\.\d\d) \| (.+?) \| (\d+) \| (événement|écartée[^|]*) \|$", re.M)


def _flat(text: str) -> str:
    # Les titres courent sur deux lignes dans le PDF, et le texte extrait y
    # sème des espaces ("satis fy") : on compare sans aucun espace.
    return re.sub(r"\s+", "", text)


@lru_cache(maxsize=1)
def _pages() -> tuple[str, ...]:
    return tuple(page.extract_text() for page in PdfReader(PDF).pages)


def test_le_document_depose_est_celui_que_la_transcription_nomme():
    assert hashlib.sha256(PDF.read_bytes()).hexdigest() in MD
    assert len(_pages()) == 40


def test_les_rubriques_du_formulaire_sont_toutes_transcrites_et_dans_l_ordre():
    # Un titre de rubrique est suivi d'un point puis du texte ; un renvoi
    # (« Item 3.01 where the delisting… ») ne commence pas par une majuscule.
    du_pdf = re.findall(r"^ *Item (\d\.\d\d) +[A-Z]", "\n".join(_pages()), re.M)
    assert [item for item, *_ in ROW.findall(MD)] == du_pdf
    assert len(du_pdf) == 33


def test_chaque_titre_se_lit_a_la_page_citee():
    pour_faux = [
        (item, page)
        for item, titre, page, _ in ROW.findall(MD)
        if _flat(f"Item {item} {titre}") not in _flat(_pages()[int(page) - 1])
    ]
    assert pour_faux == []


def test_la_liste_fermee_compte_24_evenements_et_nomme_les_9_ecartees():
    rows = ROW.findall(MD)
    retenues = [item for item, _, _, statut in rows if statut == "événement"]
    assert len(retenues) == 24
    assert {item[0] for item in retenues} == {"1", "2", "3", "4", "5"}
    assert [item for item, _, _, statut in rows if statut != "événement"] == [
        "6.01", "6.02", "6.03", "6.04", "6.05", "6.06", "7.01", "8.01", "9.01",
    ]


def test_les_regles_d_ecart_se_citent_du_formulaire_lui_meme():
    for page, citation in (
        (3, "upon the occurrence of any one or more of the events specified in "
            "the items in Sections 1–6 and 9 of this Form."),
        (34, "The Items in this Section 6 apply only to asset-backed securities."),
        (37, "List below the financial statements, pro forma financial information "
             "and exhibits, if any, filed as a part of this report."),
    ):
        assert citation in MD
        assert _flat(citation) in _flat(_pages()[page - 1])


def test_les_evenements_deja_servis_par_les_alertes_sont_dans_la_liste():
    from app.services.filing_alerts import ITEM_TO_TYPE

    retenues = {item for item, _, _, statut in ROW.findall(MD) if statut == "événement"}
    assert set(ITEM_TO_TYPE) <= retenues
