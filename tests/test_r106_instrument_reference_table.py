"""R106 bis — la table du référentiel et son script d'ingestion.

Ces tests gardent trois décisions, et chacune est réfutable :

1. **les actions ne sont PAS ingérées ici** — `universe` les porte déjà ;
2. **`delisted` est NULLABLE** — quatre classes sur six n'en disent rien ;
3. **le script REFUSE plutôt qu'il n'ignore** — un refus se voit.
"""

import pathlib

import pytest

from app.db.models import InstrumentReference
from app.services import instrument_reference as ref
from scripts import refresh_instrument_reference as script

RACINE = pathlib.Path(__file__).resolve().parents[1]

#: Mesuré le 2026-12-27 par `--dry-run` : les six classes ingérées.
LIGNES_INGEREES_MESUREES = 182_668


def test_les_ACTIONS_ne_sont_pas_ingerees_dans_cette_table() -> None:
    """Deux sources de vérité pour les mêmes lignes divergeraient en silence."""
    assert "equities" not in script.CLASSES_INGEREES
    assert set(script.CLASSES_INGEREES) == set(ref.CLASSES) - {"equities"}
    assert len(script.CLASSES_INGEREES) == 6


def test_demander_les_actions_est_REFUSE_et_pas_ignore() -> None:
    with pytest.raises(SystemExit) as capture:
        script._classes_demandees("etfs,equities")
    assert "universe" in str(capture.value)


def test_une_classe_inconnue_est_refusee_en_nommant_les_connues() -> None:
    with pytest.raises(SystemExit) as capture:
        script._classes_demandees("futures")
    message = str(capture.value)
    assert "futures" in message and "etfs" in message


def test_sans_argument_le_script_prend_les_six_classes() -> None:
    assert script._classes_demandees(None) == script.CLASSES_INGEREES
    assert script._classes_demandees("") == script.CLASSES_INGEREES


def test_la_colonne_delisted_est_NULLABLE_contrairement_a_universe() -> None:
    """Déclarer vivantes quatre classes serait une affirmation de notre cru."""
    from app.db.models import Universe

    assert InstrumentReference.__table__.c.delisted.nullable is True
    assert Universe.__table__.c.delisted.nullable is False


def test_la_cle_est_COMPOSITE_symbole_et_classe() -> None:
    """Un même symbole peut vivre dans deux classes ; `universe` n'en a qu'une."""
    cle = [c.name for c in InstrumentReference.__table__.primary_key]
    assert cle == ["symbol", "asset_class"]


def test_les_deux_dates_repondent_a_DEUX_questions() -> None:
    colonnes = InstrumentReference.__table__.c
    assert colonnes.snapshot_date.nullable is False  # notre lecture
    assert colonnes.source_commit.nullable is True  # la source, parfois illisible


def test_l_ISIN_et_sa_raison_sont_tous_deux_portes_par_la_ligne() -> None:
    colonnes = InstrumentReference.__table__.c
    assert colonnes.isin.nullable is True
    assert colonnes.isin_unavailable_reason.nullable is True
    # Indexé : c'est la question que la table existe pour répondre.
    assert colonnes.isin.index is True


def test_le_script_n_ecrit_RIEN_en_dry_run() -> None:
    """Lu dans le code : aucune écriture ne précède le garde `dry_run`."""
    source = (RACINE / "scripts" / "refresh_instrument_reference.py").read_text(
        encoding="utf-8"
    )
    avant, _, apres = source.partition("if dry_run:")
    assert apres, "le garde dry_run a disparu"
    for interdit in ("session.add_all", "session.commit", "delete("):
        assert interdit not in avant, f"{interdit} s'exécute avant le garde dry_run"


def test_le_script_ne_porte_JAMAIS_une_adresse_personnelle_en_en_tete() -> None:
    source = (RACINE / "scripts" / "refresh_instrument_reference.py").read_text(
        encoding="utf-8"
    )
    assert script.AGENT == "FinTerminal-research/1.0"
    assert "@" not in script.AGENT
    assert "gmail" not in source.lower()


def test_le_remplacement_se_fait_PAR_CLASSE_et_non_en_bloc() -> None:
    """Purger les six d'abord laisserait un référentiel vide si la 3e échouait."""
    source = (RACINE / "scripts" / "refresh_instrument_reference.py").read_text(
        encoding="utf-8"
    )
    bloc = source.partition("for classe, lignes in lignes_par_classe.items():")[2]
    assert "delete(InstrumentReference)" in bloc
    assert "asset_class == classe" in bloc


def test_le_compte_ingere_mesure_est_la_somme_des_six_classes() -> None:
    """306 223 lignes à la source, 182 668 ici : l'écart, ce sont les actions."""
    from tests.test_r106_instrument_reference import LIGNES_MESUREES, TOTAL_MESURE

    somme = sum(LIGNES_MESUREES[c] for c in script.CLASSES_INGEREES)
    assert somme == LIGNES_INGEREES_MESUREES
    assert TOTAL_MESURE - somme == LIGNES_MESUREES["equities"]
