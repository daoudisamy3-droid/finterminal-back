"""R106 — le référentiel d'instruments hors ligne lu avec la bibliothèque standard.

Mesures : `docs/phase0/r106-referentiel-hors-ligne.md`.

Les fixtures sont **synthétiques et compressées dans le test** : la suite reste
hors ligne et les 23 Mo de la source ne sont pas versionnés. Les chiffres
mesurés sur les vrais fichiers, le 2026-12-27, sont épinglés ci-dessous comme
constantes — ils datent la mesure au lieu de la laisser dans un commentaire.
"""

import bz2
import csv
import io
import pathlib

import pytest

from app.services import instrument_reference as ref

RACINE = pathlib.Path(__file__).resolve().parents[1]

#: Mesuré le 2026-12-27 sur les sept `compression/*.bz2`.
LIGNES_MESUREES = {
    "equities": 123_555,
    "etfs": 32_534,
    "funds": 57_761,
    "indices": 82_455,
    "cryptos": 6_177,
    "currencies": 2_516,
    "moneymarkets": 1_225,
}
TOTAL_MESURE = 306_223
#: Actions radiées : 26 318 sur 123 555, soit 21,3 % du fichier.
ACTIONS_RADIEES_MESUREES = 26_318
#: ISIN des actions : 86,1 % des vivantes, 55,5 % des radiées, 79,6 % mélangées.
ISIN_ACTIONS_VIVANTES_PCT = 86.1


def _fabriquer(classe: str, lignes: list[dict[str, str]]) -> bytes:
    """Un `.bz2` minimal portant EXACTEMENT les colonnes mesurées de la classe."""
    colonnes = _COLONNES[classe]
    tampon = io.StringIO()
    graveur = csv.DictWriter(tampon, fieldnames=colonnes)
    graveur.writeheader()
    for ligne in lignes:
        graveur.writerow({c: ligne.get(c, "") for c in colonnes})
    return bz2.compress(tampon.getvalue().encode("utf-8"))


_COLONNES = {
    "equities": [
        "symbol", "name", "summary", "currency", "sector", "industry_group",
        "industry", "exchange", "mic", "market", "country", "state", "city",
        "zipcode", "website", "market_cap", "isin", "cusip", "figi",
        "composite_figi", "shareclass_figi", "cik", "lei", "delisted",
    ],
    "etfs": [
        "symbol", "name", "currency", "summary", "category_group", "category",
        "family", "exchange", "mic", "isin", "delisted",
    ],
    "funds": [
        "symbol", "name", "currency", "summary", "category_group", "category",
        "family", "exchange", "mic",
    ],
    "indices": [
        "symbol", "name", "currency", "summary", "category_group", "category",
        "exchange", "mic",
    ],
    "cryptos": [
        "symbol", "name", "cryptocurrency", "currency", "summary", "exchange",
        "website",
    ],
    "currencies": [
        "symbol", "name", "base_currency", "quote_currency", "summary",
        "exchange",
    ],
    "moneymarkets": ["symbol", "name", "currency", "summary", "family", "exchange"],
}


def test_les_colonnes_du_test_sont_CELLES_que_le_module_attend() -> None:
    """Garde-fou du garde-fou : sinon les fixtures prouveraient n'importe quoi."""
    assert set(_COLONNES) == set(ref.CLASSES)
    for classe, colonnes in _COLONNES.items():
        assert len(colonnes) == ref.COLONNES_ATTENDUES[classe], classe


def test_les_sept_classes_et_leurs_colonnes_sont_NOMMEES() -> None:
    assert len(ref.CLASSES) == 7
    assert set(ref.COLONNES_ATTENDUES) == set(ref.CLASSES)
    assert set(LIGNES_MESUREES) == set(ref.CLASSES)
    assert sum(LIGNES_MESUREES.values()) == TOTAL_MESURE


def test_l_ISIN_n_existe_que_dans_DEUX_classes() -> None:
    assert ref.CLASSES_AVEC_ISIN == frozenset({"equities", "etfs"})
    # et la liste des colonnes le confirme, classe par classe
    for classe, colonnes in _COLONNES.items():
        assert ("isin" in colonnes) == (classe in ref.CLASSES_AVEC_ISIN), classe


def test_les_deux_classes_que_la_source_N_A_PAS_sont_nommees() -> None:
    """R12 compte six classes ; FinanceDatabase en couvre quatre."""
    assert ref.CLASSES_ABSENTES_DE_LA_SOURCE == ("futures", "bonds")


def test_une_classe_sans_colonne_ISIN_rend_SA_raison_et_jamais_une_chaine_vide() -> None:
    octets = _fabriquer("indices", [{"symbol": "^GSPC", "name": "S&P 500"}])
    (ligne,) = ref.lire("indices", octets)
    assert ligne["isin"] is None
    assert ligne["isin_unavailable_reason"] == ref.ISIN_CLASSE_SANS_COLONNE


def test_un_symbole_sans_ISIN_rend_une_raison_DIFFERENTE_de_la_precedente() -> None:
    """Les trois raisons ne se confondent pas : c'est tout l'intérêt de les nommer."""
    octets = _fabriquer(
        "equities",
        [
            {"symbol": "AAA", "name": "Avec", "isin": "US0000000001", "delisted": "False"},
            {"symbol": "BBB", "name": "Sans", "isin": "", "delisted": "False"},
        ],
    )
    avec, sans = ref.lire("equities", octets)
    assert avec["isin"] == "US0000000001" and avec["isin_unavailable_reason"] is None
    assert sans["isin"] is None
    assert sans["isin_unavailable_reason"] == ref.ISIN_SYMBOLE_SANS_VALEUR
    assert ref.ISIN_SYMBOLE_SANS_VALEUR != ref.ISIN_CLASSE_SANS_COLONNE
    assert ref.ISIN_HORS_REFERENTIEL not in {
        ref.ISIN_SYMBOLE_SANS_VALEUR,
        ref.ISIN_CLASSE_SANS_COLONNE,
    }


def test_la_radiation_est_None_et_JAMAIS_False_quand_la_source_se_tait() -> None:
    """Déclarer vivantes cinq classes serait une affirmation que la source ne fait pas."""
    for classe in set(ref.CLASSES) - ref.CLASSES_AVEC_RADIATION:
        octets = _fabriquer(classe, [{"symbol": "X", "name": "X"}])
        (ligne,) = ref.lire(classe, octets)
        assert ligne["delisted"] is None, classe
        assert ligne["delisted"] is not False, classe


def test_la_radiation_est_lue_quand_la_source_la_porte() -> None:
    octets = _fabriquer(
        "equities",
        [
            {"symbol": "VIVANT", "name": "V", "isin": "US0000000001", "delisted": "False"},
            {"symbol": "RADIE", "name": "R", "isin": "US0000000002", "delisted": "True"},
        ],
    )
    vivant, radie = ref.lire("equities", octets)
    assert vivant["delisted"] is False
    assert radie["delisted"] is True


def test_la_devise_d_une_PAIRE_est_sa_devise_de_cotation() -> None:
    octets = _fabriquer(
        "currencies",
        [{"symbol": "AED=X", "name": "USD/AED", "base_currency": "USD", "quote_currency": "AED"}],
    )
    (ligne,) = ref.lire("currencies", octets)
    assert ligne["currency"] == "AED"


def test_un_fichier_qui_CHANGE_DE_COLONNES_est_refuse_et_pas_devine() -> None:
    tampon = io.StringIO()
    tampon.write("symbol,name\nAAA,Truc\n")
    octets = bz2.compress(tampon.getvalue().encode("utf-8"))
    with pytest.raises(ref.ContratAmontChange) as capture:
        ref.lire("equities", octets)
    assert "24" in str(capture.value)


def test_un_fichier_NON_UTF8_est_refuse_sans_repli_silencieux() -> None:
    """Un repli latin-1 rendrait des noms abîmés qui ressemblent à des noms justes."""
    octets = bz2.compress("symbol,name\nAAA,Caf\xe9\n".encode("latin-1"))
    with pytest.raises(ref.ContratAmontChange):
        ref.lire("equities", octets)


def test_la_couverture_ISIN_rend_None_et_PAS_zero_sur_une_classe_sans_colonne() -> None:
    """La doctrine `null ≠ 0`, appliquée à la MESURE et pas seulement à la donnée.

    Le module servait 0,0 % sur les cinq classes sans colonne : un zéro se lit
    comme une couverture mesurée à zéro, alors que la question n'a pas de sens.
    """
    octets = _fabriquer("funds", [{"symbol": "A", "name": "A"}, {"symbol": "B", "name": "B"}])
    couverture = ref.couverture_isin(ref.lire("funds", octets))
    assert couverture["isin_known"] is False
    assert couverture["isin_pct_live"] is None
    assert couverture["isin_pct_delisted"] is None
    assert couverture["delisted_known"] is False


def test_la_couverture_SEPARE_les_vivants_des_radies() -> None:
    octets = _fabriquer(
        "equities",
        [
            {"symbol": "A", "name": "A", "isin": "US0000000001", "delisted": "False"},
            {"symbol": "B", "name": "B", "isin": "", "delisted": "False"},
            {"symbol": "C", "name": "C", "isin": "", "delisted": "True"},
        ],
    )
    couverture = ref.couverture_isin(ref.lire("equities", octets))
    assert couverture["isin_known"] is True
    assert couverture["live_rows"] == 2 and couverture["delisted_rows"] == 1
    assert couverture["isin_pct_live"] == 50.0
    assert couverture["isin_pct_delisted"] == 0.0


def test_le_module_ne_RELEVE_PAS_csv_field_size_limit() -> None:
    """Mesuré : le champ le plus long fait 606 caractères, la limite 131 072.

    La précaution avait été prise d'avance ; la mesure dit qu'elle était
    inutile. Une précaution inutile cache le jour où elle deviendrait nécessaire.
    """
    source = (RACINE / "app" / "services" / "instrument_reference.py").read_text(
        encoding="utf-8"
    )
    code = [
        l for l in source.splitlines() if not l.lstrip().startswith(("#", '"', "'"))
    ]
    assert not [l for l in code if "field_size_limit(" in l]


def test_aucun_paquet_hors_bibliotheque_standard_n_est_importe() -> None:
    """Le cœur de C1 : zéro dépendance ajoutée, et `financedatabase` interdit."""
    import ast

    source = (RACINE / "app" / "services" / "instrument_reference.py").read_text(
        encoding="utf-8"
    )
    autorises = {"bz2", "csv", "io", "typing", "collections"}
    importes: set[str] = set()
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Import):
            importes |= {a.name.split(".")[0] for a in noeud.names}
        elif isinstance(noeud, ast.ImportFrom) and noeud.module:
            importes.add(noeud.module.split(".")[0])
    assert importes <= autorises, f"imports hors stdlib : {importes - autorises}"
    # Et le PAQUET pip reste absent des epingles : c'est la garde qui compte,
    # le nom de la source apparaissant legitimement dans la docstring.
    for fichier in ("requirements.txt", "requirements-dev.txt"):
        chemin = RACINE / fichier
        if chemin.exists():
            texte = chemin.read_text(encoding="utf-8").lower()
            assert "financedatabase" not in texte, fichier
