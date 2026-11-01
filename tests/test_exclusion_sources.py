"""Les sept parseurs de listes d'exclusion, et les pièges qu'ils ont payés.

Chaque test porte un piège MESURÉ, pas une hypothèse : les noms de test disent
lequel. Les fichiers sont synthétiques mais leur FORME est celle des vrais —
en-têtes, attributs et conventions de date relevés sur les fichiers servis le
2026-10-31 (`docs/phase0/liste-exclusion-ethique.md`).
"""

from __future__ import annotations

import io
import zlib
from datetime import date

import pytest

from app.services import exclusion_sources as S


# ---------------------------------------------------------------------------
# Fabriques de fichiers minimaux
# ---------------------------------------------------------------------------


def _xlsx(rows: list[list[object]]) -> bytes:
    """Un classeur d'une feuille, écrit par openpyxl : même lecteur qu'en prod."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _pdf(lines: list[str]) -> bytes:
    """Un PDF d'une page, assemblé à la main, dont pypdf extrait le texte.

    Écrit ici plutôt que téléchargé : embarquer le rapport OHCHR (563 Ko)
    rendrait la suite dépendante d'un document de 18 pages pour vérifier une
    règle de bornage qui tient en trois lignes de texte.
    """
    contenu = b"BT /F1 10 Tf 12 TL 40 760 Td\n"
    for line in lines:
        echappe = line.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        contenu += b"(" + echappe.encode("latin-1", "replace") + b") Tj T*\n"
    contenu += b"ET"
    flux = zlib.compress(contenu)

    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(flux)).encode() + b" /Filter /FlateDecode >>\nstream\n" + flux + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objets, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    debut_xref = len(out)
    out += f"xref\n0 {len(objets) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{debut_xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


# ---------------------------------------------------------------------------
# clean_name — LA règle, et elle est unique dans le dépôt
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "brut, attendu",
    [
        ("Airbnb Inc.", "airbnb"),
        ("Airbnb, Inc.", "airbnb"),
        ("AIRBNB INC", "airbnb"),
        ("Enel SpA", "enel"),
        ("ENEL LLC", "enel"),  # deux sociétés différentes, même nom nettoyé
        ("Heidelberg Materials AG", "heidelberg materials"),
        ("Alstom Holdings", "alstom"),
        ("3M", "3m"),
        ("Bank of China Limited", "bank of china"),
    ],
)
def test_clean_name_retire_les_formes_juridiques_et_rien_de_plus(brut, attendu):
    assert S.clean_name(brut) == attendu


def test_clean_name_ne_diverge_de_la_mesure_du_lot_0_que_sur_l_ARTICLE():
    """Une seule divergence connue, et elle est épinglée plutôt que subie.

    `scripts/measure_equipe_fonds._clean_name` est la règle avec laquelle la
    Phase 0 commune a mesuré ses taux : **elle reste gelée**, sinon rejouer
    cette mesure ne redonnerait plus les chiffres que son document publie. La
    règle de production, elle, retire en plus l'ARTICLE INITIAL — mesuré à
    +3 noms rapprochés, dont la ligne KLP de Boeing (« The Boeing Company » dans
    l'univers).

    Ce test existe pour que la divergence reste **une** et **voulue** : tout
    autre écart le fait rougir.
    """
    from scripts.measure_equipe_fonds import _clean_name as gelee

    corpus = [
        "Airbnb Inc.",
        "Caterpillar Inc.",
        "Heidelberg Materials AG",
        "Alstom Holdings",
        "Motorola Solutions, Inc.",
        "ENEL LLC",
        "POSCO Holdings Inc.",
        "3M",
    ]
    assert [S.clean_name(n) for n in corpus] == [gelee(n) for n in corpus]

    # La seule divergence : l'article initial.
    assert gelee("The Boeing Company") == "the boeing"
    assert S.clean_name("The Boeing Company") == "boeing"
    assert S.clean_name("Boeing Co") == "boeing"


def test_une_forme_juridique_SEULE_n_est_pas_retiree_et_c_est_voulu():
    """C'est ce qui explique qu'AUCUN nom ne se nettoie en chaîne vide.

    Mesuré sur les 127 143 lignes d'univers et les 5 040 lignes de liste : zéro
    nom vide de part et d'autre. La raison est ici — le retrait n'opère que sur
    un suffixe PRÉCÉDÉ d'un mot, donc « Holdings Ltd » garde « holdings » au
    lieu de devenir une clé vide qui rapprocherait tout.
    """
    assert S.clean_name("Holdings Ltd") == "holdings"
    assert S.clean_name("Group plc") == "group"
    # Seule une entrée sans lettre ni chiffre rend la chaîne vide, et l'index
    # du rapprochement l'écarte explicitement.
    assert S.clean_name(" ... ") == ""
    assert S.clean_name("   ") == ""


# ---------------------------------------------------------------------------
# AFSC
# ---------------------------------------------------------------------------

_AFSC_HEADER = [
    "Company Standard Name",
    "Company Short Name",
    "Primary Symbol",
    "Primary ISIN",
    "Primary Exchange Short",
    "Industry",
    "Divestment Shortlist",
    "Occupations",
    "Prisons",
    "Borders",
]


def test_afsc_lit_isin_et_ticker_et_le_ticker_NUMERIQUE_ne_tombe_pas():
    """Les codes de Tokyo et Hong Kong sont des ENTIERS dans le classeur."""
    data = _xlsx(
        [
            _AFSC_HEADER,
            ["Airbnb Inc.", "Airbnb", "ABNB", "US0090661010", "NASDAQ", "Tech", 1, 1, 0, 0],
            ["Kyocera Corp.", "Kyocera", 6971, "JP3249600002", "Tokyo", "Tech", 0, 1, 0, 0],
        ]
    )
    result = S.parse_afsc(data)
    assert [e.company_name for e in result.entries] == ["Airbnb Inc.", "Kyocera Corp."]
    assert result.entries[1].ticker == "6971"
    assert result.entries[0].isin == "US0090661010"
    assert result.entries[0].reason == "Divestment Shortlist; Occupations"


def test_afsc_refuse_un_classeur_qui_a_change_de_forme():
    """Une colonne absente est un refus, jamais une liste devinée."""
    data = _xlsx([["Nom", "Ticker"], ["Airbnb Inc.", "ABNB"]])
    with pytest.raises(S.ExclusionSourceError):
        S.parse_afsc(data)


# ---------------------------------------------------------------------------
# KLP — les deux colonnes de noms
# ---------------------------------------------------------------------------

_KLP_HEADER = [
    "Excluded companies",
    "Re-included companies",
    "Exclusion criteria",
    "Comments",
    "Excluded",
    "Exclusion revoked",
    "Rationale (NO)",
    "Rationale (EN)",
]


def test_klp_ne_prend_PAS_les_societes_reintegrees_pour_des_exclues():
    """785 exclues et 155 réintégrées cohabitent dans la MÊME feuille."""
    data = _xlsx(
        [
            _KLP_HEADER,
            ["Philip Morris Intl Inc", None, "Tobacco production", "", "2010-01-01", None, "", ""],
            ["Boeing Co", None, "Controversial weapons", "", "2015-01-01", None, "", ""],
            [None, "Heidelberg Materials AG", "Conduct based", "", "2016-01-01", "2026-09-01", "", ""],
        ]
    )
    result = S.parse_klp(data)
    assert [e.company_name for e in result.entries] == ["Philip Morris Intl Inc", "Boeing Co"]
    assert result.discarded["reintegrees"] == 1
    assert "Heidelberg" not in " ".join(e.company_name for e in result.entries)


def test_klp_sert_le_motif_publie_par_ligne():
    data = _xlsx(
        [_KLP_HEADER, ["Betsson AB", None, "Gambling", "", "2019-01-01", None, "", ""]]
    )
    assert S.parse_klp(data).entries[0].reason == "Gambling"


def test_klp_refuse_une_feuille_sans_la_colonne_des_exclues():
    data = _xlsx([["Re-included companies", "Exclusion criteria"], ["Alstom", "Conduct based"]])
    with pytest.raises(S.ExclusionSourceError):
        S.parse_klp(data)


def test_klp_compte_une_reintegration_sans_date_de_revocation():
    """155 noms réintégrés pour 155 dates : l'écart est compté, pas tu."""
    data = _xlsx(
        [
            _KLP_HEADER,
            ["Boeing Co", None, "Controversial weapons", "", "2015-01-01", None, "", ""],
            [None, "Alstom SA", "Conduct based", "", "2016-01-01", None, "", ""],
        ]
    )
    result = S.parse_klp(data)
    assert result.discarded["reintegrees"] == 1
    assert result.discarded["reintegrees_sans_date_de_revocation"] == 1


def test_la_date_de_la_liste_KLP_se_lit_dans_le_NOM_du_fichier():
    """Ni le fichier ni la page ne servent `Last-Modified` : mesuré."""
    assert S.klp_list_date("KLP%20List%20per%20October%202026.xlsx") == date(2026, 10, 1)
    assert S.klp_list_date("KLP List per March 2025.xlsx") == date(2025, 3, 1)
    # Pas de mois dans le nom : `None`, jamais une date fabriquée.
    assert S.klp_list_date("klp-list.xlsx") is None


def test_le_lien_KLP_se_decouvre_dans_la_page_parce_que_son_URL_porte_une_empreinte():
    html = (
        '<a href="/en/corporate-responsibility/_/attachment/inline/'
        'f1f3be45-fe2f-472e-8ddc-4984b135455b:679b5b6f10f33bcae6c619597bafc702b30657aa/'
        'KLP%20List%20per%20October%202026.xlsx">KLP-list</a>'
    )
    url = S.discover_klp_file(html)
    assert url.startswith("https://www.klp.no/")
    assert url.endswith("KLP%20List%20per%20October%202026.xlsx")


def test_une_page_KLP_sans_classeur_est_un_refus():
    with pytest.raises(S.ExclusionSourceError):
        S.discover_klp_file("<p>la liste est désormais sur demande</p>")


# ---------------------------------------------------------------------------
# OHCHR — les DEUX annexes
# ---------------------------------------------------------------------------


def _ohchr_pdf() -> bytes:
    return _pdf(
        [
            "A/HRC/63/20",
            "18. OHCHR continued to engage with business enterprises.",
            "23. In preparation for the update, OHCHR completed the review of 215 enterprises.",
            "Annex I",
            "List A: Business enterprises involved in listed activities",
            "No. Business enterprise Listed activity Home State Type of involvement",
            "1 A. Barkan and Partners Ltd. (a), (g) Israel Contribution",
            "2 Airbnb Inc. (e) United States of",
            "America Direct linkage",
            "3 Motorola Solutions Inc. (b) United States of America Contribution",
            "Annex II",
            "List B: Business enterprises no longer involved in listed activities",
            "1 Heidelberg Materials AG (a) Germany Contribution",
        ]
    )


def test_ohchr_ne_lit_que_la_liste_A_et_laisse_la_liste_B_dehors():
    """L'annexe II porte les sociétés qui ne sont PLUS impliquées.

    C'est le piège le plus grave du lot : balayer le document entier exclurait
    une société PARCE QU'ELLE EST SORTIE de la base.
    """
    result = S.parse_ohchr(_ohchr_pdf())
    noms = [e.company_name for e in result.entries]
    assert "Heidelberg Materials AG" not in noms
    assert noms == ["A. Barkan and Partners Ltd.", "Airbnb Inc.", "Motorola Solutions Inc."]


def test_ohchr_recolle_une_ligne_qui_DEBORDE_sur_la_suivante():
    """46 lignes sur 212 débordent : un motif par ligne en perdrait un quart."""
    result = S.parse_ohchr(_ohchr_pdf())
    airbnb = next(e for e in result.entries if e.company_name == "Airbnb Inc.")
    assert "United States" in (airbnb.country or "")
    assert airbnb.reason is not None and airbnb.reason.startswith("Direct linkage")


def test_ohchr_ne_prend_PAS_un_paragraphe_numerote_pour_une_societe():
    """« 18. OHCHR continued… » n'est pas une société : le point les trahit."""
    result = S.parse_ohchr(_ohchr_pdf())
    assert all("OHCHR continued" not in e.company_name for e in result.entries)
    assert all("In preparation" not in e.company_name for e in result.entries)


def test_ohchr_se_verifie_contre_la_NUMEROTATION_du_tableau():
    """Aucune phrase du rapport n'annonce de total : le témoin est le numéro."""
    result = S.parse_ohchr(_ohchr_pdf())
    assert result.announced_count == 3
    assert len(result.entries) == 3
    assert "non_extraites_vs_numerotation" not in result.discarded


def test_ohchr_refuse_un_document_sans_annexe_I():
    """Sans le titre de la liste A, on refuse plutôt que de lire tout le PDF."""
    with pytest.raises(S.ExclusionSourceError):
        S.parse_ohchr(_pdf(["A/HRC/63/20", "1 Airbnb Inc. (e) United States Contribution"]))


# ---------------------------------------------------------------------------
# OFAC NS-CMIC
# ---------------------------------------------------------------------------


def _ofac_csv() -> bytes:
    lignes = [
        '1,"CHINA MOBILE LIMITED","-0- ","CMIC-EO13959","","","","","","","","ISIN HK0941009539."',
        '2,"SOME PERSON","individual","SDGT","","","","","","","","Born 1970."',
        '3,"AEROSUN CORPORATION","-0- ","CMIC-EO13959","","","","","","","","No ISIN."',
        '4,"ACME BANK","-0- ","UKRAINE-EO13662","","","","","","","","Not CMIC."',
    ]
    return ("\n".join(lignes) + "\n").encode("utf-8")


def test_ofac_ne_garde_que_le_programme_NS_CMIC_et_lit_l_ISIN_dans_les_remarques():
    """Le fichier n'a PAS d'en-tête : colonnes 1 nom, 2 type, 3 programmes, 11 remarques."""
    result = S.parse_ofac_ns_cmic(_ofac_csv())
    assert [e.company_name for e in result.entries] == [
        "CHINA MOBILE LIMITED",
        "AEROSUN CORPORATION",
    ]
    assert result.entries[0].isin == "HK0941009539"
    assert result.entries[1].isin is None
    assert result.discarded["hors_programme_ns_cmic"] == 2


def test_ofac_ecarte_les_personnes_physiques_du_programme():
    lignes = '5,"UN DIRIGEANT","individual","CMIC-EO13959","","","","","","","","."'
    result = S.parse_ofac_ns_cmic((lignes + "\n").encode())
    assert result.entries == []
    assert result.discarded["personnes_physiques"] == 1


# ---------------------------------------------------------------------------
# Les trois listes XML
# ---------------------------------------------------------------------------


def test_un_sc_lit_les_ENTITES_dans_FIRST_NAME_et_date_la_liste():
    xml = (
        '<CONSOLIDATED_LIST dateGenerated="2026-10-31T23:00:07.052Z">'
        "<INDIVIDUALS><INDIVIDUAL><FIRST_NAME>Quelqu'un</FIRST_NAME></INDIVIDUAL></INDIVIDUALS>"
        "<ENTITIES><ENTITY><FIRST_NAME>AL RASHID TRUST</FIRST_NAME>"
        "<UN_LIST_TYPE>Al-Qaida</UN_LIST_TYPE></ENTITY></ENTITIES>"
        "</CONSOLIDATED_LIST>"
    ).encode()
    result = S.parse_un_sc(xml)
    assert [e.company_name for e in result.entries] == ["AL RASHID TRUST"]
    assert result.list_date == date(2026, 10, 31)
    assert result.discarded["personnes_physiques"] == 1


def test_eu_choisit_l_alias_ANGLAIS_et_non_le_premier_qui_passe():
    """Une entité porte jusqu'à 23 alias, et le premier est en tchèque."""
    xml = (
        '<export generationDate="2026-10-23T17:05:43.888+02:00">'
        '<sanctionEntity><regulation programme="TERR"/>'
        '<subjectType classificationCode="E"/>'
        '<nameAlias nameLanguage="CS" wholeName="Černé září"/>'
        '<nameAlias nameLanguage="EN" wholeName="Abu Nidal Organisation"/>'
        "</sanctionEntity>"
        '<sanctionEntity><regulation programme="TERR"/>'
        '<subjectType classificationCode="P"/>'
        '<nameAlias nameLanguage="EN" wholeName="Quelqu\'un"/>'
        "</sanctionEntity>"
        "</export>"
    ).encode()
    result = S.parse_eu_fsf(xml)
    assert [e.company_name for e in result.entries] == ["Abu Nidal Organisation"]
    assert result.entries[0].reason == "TERR"
    assert result.list_date == date(2026, 10, 23)
    assert result.discarded["personnes_physiques"] == 1


def test_eu_prend_un_alias_LATIN_quand_aucun_n_est_anglais():
    """440 entités n'ont aucun alias EN, et le premier peut être en grec."""
    xml = (
        "<export>"
        '<sanctionEntity><subjectType classificationCode="E"/>'
        '<nameAlias nameLanguage="EL" wholeName="Ταξιαρχία Μαρτύρων"/>'
        '<nameAlias nameLanguage="FR" wholeName="Brigade des martyrs"/>'
        "</sanctionEntity></export>"
    ).encode()
    result = S.parse_eu_fsf(xml)
    assert [e.company_name for e in result.entries] == ["Brigade des martyrs"]
    assert result.discarded["entites_sans_alias_anglais"] == 1
    assert result.discarded["noms_en_ecriture_non_latine"] == 0


def test_le_programme_de_l_UE_est_un_ATTRIBUT_pas_un_element():
    """Lu comme un élément, le motif sortait vide sur 1 779 entités."""
    xml = (
        "<export><sanctionEntity>"
        '<regulation programme="UKR" numberTitle="269/2014"/>'
        '<subjectType classificationCode="E"/>'
        '<nameAlias nameLanguage="EN" wholeName="PJSC Rosneft"/>'
        "</sanctionEntity></export>"
    ).encode()
    assert S.parse_eu_fsf(xml).entries[0].reason == "UKR"


def test_uk_ecarte_les_NAVIRES_autant_que_les_personnes():
    """`IndividualEntityShip` a TROIS valeurs : un navire n'est pas une société."""
    xml = (
        "<Designations><DateGenerated>30/10/2026</DateGenerated>"
        "<Designation><IndividualEntityShip>Individual</IndividualEntityShip>"
        "<Names><Name><Name6>Quelqu'un</Name6></Name></Names></Designation>"
        "<Designation><IndividualEntityShip>Ship</IndividualEntityShip>"
        "<Names><Name><Name6>MV SOMETHING</Name6></Name></Names></Designation>"
        "<Designation><IndividualEntityShip>Entity</IndividualEntityShip>"
        "<RegimeName>Russia</RegimeName>"
        "<Names><Name><Name6>PJSC Severstal</Name6></Name></Names></Designation>"
        "</Designations>"
    ).encode()
    result = S.parse_uk_fcdo(xml)
    assert [e.company_name for e in result.entries] == ["PJSC Severstal"]
    assert result.entries[0].reason == "Russia"
    assert result.discarded["navires"] == 1
    assert result.discarded["personnes_physiques"] == 1


def test_le_FCDO_date_sa_liste_en_JJ_MM_AAAA_et_non_en_ISO():
    """Trois émetteurs, trois endroits, trois FORMATS de date."""
    xml = (
        "<Designations><DateGenerated>30/10/2026</DateGenerated>"
        "<Designation><IndividualEntityShip>Entity</IndividualEntityShip>"
        "<Names><Name><Name6>X</Name6></Name></Names></Designation></Designations>"
    ).encode()
    assert S.parse_uk_fcdo(xml).list_date == date(2026, 10, 30)
    # Une date illisible rend `None`, jamais la date du jour.
    xml2 = xml.replace(b"30/10/2026", b"le 30 octobre")
    assert S.parse_uk_fcdo(xml2).list_date is None


# ---------------------------------------------------------------------------
# Le registre
# ---------------------------------------------------------------------------


def test_les_sept_sources_ont_toutes_un_parseur_et_reciproquement():
    assert set(S.SOURCE_KEYS) == set(S.PARSERS)
    assert len(S.SOURCE_KEYS) == 7


def test_name_clean_est_REFUSE_sur_les_listes_a_acronymes():
    """Mesuré : « ENEL LLC » rapprochait Enel SpA sur 11 lignes d'univers."""
    for key in ("ofac_ns_cmic", "un_sc", "eu_fsf", "uk_fcdo"):
        assert "name_clean" not in S.BY_KEY[key].allowed_methods, key
    for key in ("afsc", "ohchr", "klp"):
        assert "name_clean" in S.BY_KEY[key].allowed_methods, key


def test_les_sources_ecartees_portent_toutes_leur_motif():
    """Une absence expliquée vaut mieux qu'une absence muette."""
    assert "dbio" in S.REFUSED_SOURCES
    assert "nbim" in S.REFUSED_SOURCES
    assert all(len(motif) > 40 for motif in S.REFUSED_SOURCES.values())
    # Et aucune source écartée ne doit avoir de parseur : ce serait une porte
    # ouverte à son ingestion sans que la décision soit revue.
    assert not set(S.REFUSED_SOURCES) & set(S.PARSERS)
