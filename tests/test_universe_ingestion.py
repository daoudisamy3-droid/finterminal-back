"""Tests hors ligne de l'ingestion universe, sur la fixture réelle.

`tests/fixtures/universe_sample.csv` = 54 lignes extraites telles quelles des
CSV réels de FinanceDatabase (aucune donnée inventée), choisies pour couvrir
les cas limites du dataset : ticker « NA », champs nuls, sociétés délistées,
multi-cotations d'une même société, places hors whitelist US.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from app.db.models import Universe
from app.models.universe import (
    EXPECTED_COLUMNS,
    SNAPSHOT_SOURCE_COMMIT,
    SNAPSHOT_SOURCE_NEVER_UPDATED,
)
from scripts.refresh_universe import (
    QUARANTINED_SYMBOLS,
    FileSnapshot,
    SchemaError,
    build_rows,
    build_upsert,
    parse_csv,
    validate_columns,
)

FIXTURE = Path(__file__).parent / "fixtures" / "universe_sample.csv"
SNAPSHOT = date(2026, 8, 1)


def load_fixture_text() -> str:
    return FIXTURE.read_text(encoding="utf-8")


@pytest.fixture
def frame() -> pd.DataFrame:
    return parse_csv(load_fixture_text(), "universe_sample.csv")


def rows_of(frame: pd.DataFrame) -> list[dict]:
    rows, _ = build_rows([("universe_sample.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT)
    return rows


# ---------------------------------------------------------------------------
# Validation de schéma
# ---------------------------------------------------------------------------


def test_fixture_porte_toutes_les_colonnes_attendues(frame):
    for column in EXPECTED_COLUMNS:
        assert column in frame.columns


def test_colonne_manquante_fait_echouer_avant_toute_insertion(frame):
    ampute = frame.drop(columns=["market_cap"])
    with pytest.raises(SchemaError) as exc:
        validate_columns(ampute, "NYQ.csv")
    assert "market_cap" in str(exc.value)
    assert "aucune ligne n'a été insérée" in str(exc.value)


def test_schema_valide_ne_leve_pas(frame):
    validate_columns(frame, "universe_sample.csv")


# ---------------------------------------------------------------------------
# Pièges du dataset
# ---------------------------------------------------------------------------


def test_le_ticker_NA_survit_au_parsing(frame):
    """Sans keep_default_na=False, pandas transforme « NA » en NaN et perd la ligne."""
    assert "NA" in set(frame["symbol"])
    ligne = frame[frame["symbol"] == "NA"].iloc[0]
    assert ligne["name"] == "Nano Labs Ltd Class A Ordinary Shares"


def test_valeurs_manquantes_deviennent_null_jamais_vide_ni_zero(frame):
    rows = rows_of(frame)
    tait = next(r for r in rows if r["symbol"] == "TAIT")
    assert tait["sector"] is None
    assert tait["industry"] is None
    assert tait["market_cap"] is None
    for row in rows:
        for key, value in row.items():
            assert value != "", f"{row['symbol']}.{key} vaut la chaîne vide"


def test_l_ISIN_de_l_amont_est_INGERE_et_c_est_tout_le_lot_2_bis(frame):
    """La Phase 0 commune disait « un appel `/profile` par titre, FMP seul le sert ».

    Mesuré le 2026-11-01 : l'ISIN est dans les CSV que ce script télécharge
    déjà, sur 95 192 des 121 559 lignes amont. Il ne coûte ni appel réseau ni
    fournisseur — il coûtait une colonne.
    """
    rows = {r["symbol"]: r for r in rows_of(frame)}
    assert rows["EOG"]["isin"] == "US26875P1012"
    # Une ligne sans ISIN reste à `null`, jamais à la chaîne vide : un quart de
    # l'univers est dans ce cas, et `""` deviendrait une clé de jointure
    # partagée par 32 371 symboles.
    for row in rows.values():
        assert row["isin"] != ""


def test_une_colonne_isin_DISPARUE_fait_echouer_l_ingestion(frame):
    """Et c'est le seul comportement acceptable, parce que l'inverse est muet.

    Si l'amont cessait de servir `isin` sans que la colonne soit exigée,
    `build_rows` écrirait `null` sur les 127 143 lignes et le recalcul des
    rapprochements ferait disparaître 1 459 liens d'exclusion **sans aucune
    erreur** : un titre exclu redeviendrait proposable en silence.
    """
    ampute = frame.drop(columns=["isin"])
    with pytest.raises(SchemaError) as exc:
        validate_columns(ampute, "NYQ.csv")
    assert "isin" in str(exc.value)
    assert "aucune ligne n'a été insérée" in str(exc.value)


def test_le_DDL_rendu_dans_le_refus_porte_les_DEUX_colonnes_manuelles():
    """`create_all` n'ajoute jamais une colonne à une table qui existe.

    `isin` n'a PAS d'index là où `upstream_confirmed_at` en a un, et
    l'asymétrie est mesurée : le seul lecteur de l'ISIN balaie la table entière
    pour bâtir un index en mémoire, et aucune route ne filtre par ISIN.
    """
    from scripts.refresh_universe import REQUIRED_COLUMNS, REQUIRED_DDL

    assert set(REQUIRED_COLUMNS) == {"upstream_confirmed_at", "isin"}
    assert set(REQUIRED_COLUMNS) <= {c.name for c in Universe.__table__.columns}
    for colonne in REQUIRED_COLUMNS:
        assert colonne in REQUIRED_DDL, colonne
    assert "ADD COLUMN isin varchar;" in REQUIRED_DDL
    assert REQUIRED_DDL.count("CREATE INDEX") == 1
    assert "ix_universe_isin" not in REQUIRED_DDL


def test_l_upsert_NOMME_isin_sinon_il_ecraserait_un_ISIN_deja_ecrit(frame):
    """Troisième fois la même raison : une clé absente du lot sort du `set_`.

    `build_upsert` construit son `set_` depuis TOUTES les colonnes de la table.
    Une ligne dont le lot ne porterait pas `isin` recevrait
    `excluded.isin`, c'est-à-dire le défaut de la colonne — `null` par-dessus
    un ISIN déjà écrit.
    """
    rows = rows_of(frame)
    assert all("isin" in row for row in rows)
    assert "isin" in {c.name for c in Universe.__table__.columns}


def test_delisted_est_un_booleen(frame):
    rows = {r["symbol"]: r for r in rows_of(frame)}
    assert rows["BCEI"]["delisted"] is True
    assert rows["EOG"]["delisted"] is False


def test_snapshot_reporte_sur_chaque_ligne(frame):
    for row in rows_of(frame):
        assert row["snapshot_date"] == SNAPSHOT
        assert row["snapshot_date_source"] == SNAPSHOT_SOURCE_COMMIT


# ---------------------------------------------------------------------------
# Rejets : comptés ET nommés
# ---------------------------------------------------------------------------


def test_symbole_absent_est_rejete_nominativement(frame):
    ampute = frame.copy()
    ampute.loc[ampute["symbol"] == "AAPL", "symbol"] = None
    rows, rejets = build_rows([("f.csv", ampute)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT)
    assert "AAPL" not in {r["symbol"] for r in rows}
    assert len(rejets) == 1
    assert "symbole absent" in rejets[0]
    assert "Apple Inc." in rejets[0]


def test_symbole_en_double_est_rejete_nominativement(frame):
    rows, rejets = build_rows(
        [("A.csv", frame), ("B.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT
    )
    assert len(rows) == len(frame)
    assert len(rejets) == len(frame)
    assert all("doublon ignoré" in r for r in rejets)
    assert any("'EOG'" in r and "A.csv" in r for r in rejets)


def test_fixture_ne_produit_aucun_rejet(frame):
    rows, rejets = build_rows(
        [("universe_sample.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT
    )
    assert rejets == []
    assert len(rows) == 54


# ---------------------------------------------------------------------------
# Quarantaine : une ligne de l'amont attribuée au MAUVAIS émetteur
# ---------------------------------------------------------------------------


def test_un_symbole_en_quarantaine_est_rejete_nominativement(frame):
    """La ligne n'entre pas, et le rejet dit LEQUEL et POURQUOI."""
    pollue = frame.copy()
    pollue.loc[pollue["symbol"] == "AAPL", "symbol"] = "EMBR3.SA"
    rows, rejets = build_rows([("sao.csv", pollue)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT)

    assert "EMBR3.SA" not in {r["symbol"] for r in rows}
    assert len(rows) == len(frame) - 1
    assert len(rejets) == 1
    assert "EMBR3.SA" in rejets[0]
    assert "quarantaine" in rejets[0]
    # La RAISON voyage avec le rejet : un refus muet serait indiscernable d'un
    # symbole absent, et c'est précisément ce qu'on veut pouvoir distinguer.
    assert QUARANTINED_SYMBOLS["EMBR3.SA"] in rejets[0]


def test_la_quarantaine_NOMME_EMBR3_et_dit_de_qui_le_code_est(frame):
    """Épingle l'entrée : la retirer doit être un geste DÉLIBÉRÉ, pas un oubli.

    Mesuré le 2026-10-03 en production : `universe` portait `EMBR3.SA` sous le
    nom « Embraer S.A. », et `cvm_financial_metrics` portait `EMBJ3.SA` — le
    code réel d'Embraer. `EMBR3.SA` est inconnu de la CVM (0 ligne).
    """
    raison = QUARANTINED_SYMBOLS["EMBR3.SA"]
    assert "EMBJ3" in raison
    assert "EMBRAST" in raison


def test_la_quarantaine_agit_AVANT_la_deduplication(frame):
    """Deux fichiers, deux rejets nommés — pas un rejet puis un doublon.

    L'ordre compte : si la déduplication passait d'abord, le second fichier
    sortirait en « doublon ignoré » et la vraie raison disparaîtrait du journal.
    """
    pollue = frame.copy()
    pollue.loc[pollue["symbol"] == "AAPL", "symbol"] = "EMBR3.SA"
    _, rejets = build_rows(
        [("sao.csv", pollue), ("sao_bis.csv", pollue)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT
    )

    quarantaine = [r for r in rejets if "quarantaine" in r]
    assert len(quarantaine) == 2
    assert any("sao.csv" in r for r in quarantaine)
    assert any("sao_bis.csv" in r for r in quarantaine)


# ---------------------------------------------------------------------------
# Idempotence de l'upsert
# ---------------------------------------------------------------------------


def test_transformation_deterministe(frame):
    """Deux passes sur la même source produisent exactement les mêmes lignes."""
    assert rows_of(frame) == rows_of(frame)


def test_upsert_est_un_on_conflict_do_update_sur_symbol(frame):
    from sqlalchemy.dialects import postgresql

    sql = str(
        build_upsert(rows_of(frame)[:2]).compile(dialect=postgresql.dialect())
    )
    assert "ON CONFLICT (symbol) DO UPDATE" in sql
    # Toute colonne non-PK doit être rafraîchie, sinon une relance laisse des
    # valeurs périmées en base.
    for column in Universe.__table__.columns:
        if column.name == "symbol":
            continue
        assert f"{column.name} = excluded.{column.name}" in sql


# ---------------------------------------------------------------------------
# L'âge servi est celui de la donnée servie, pas celui du dossier
#
# Mesuré le 2026-09-20 : les 85 CSV amont s'étalent de 7 à 110 jours d'âge, et
# `refresh_universe` posait la date du DOSSIER sur les 85. `SAO.csv` (tranche
# brésilienne, servie par le screener depuis la PR #136) n'avait pas bougé
# depuis le 2026-08-02 et était annoncée au 2026-09-13 : 42 jours trop jeune.
# ---------------------------------------------------------------------------

DOSSIER = date(2026, 9, 13)
VIEUX = date(2026, 8, 2)


def _deux_fichiers(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Coupe la fixture en deux « fichiers amont » aux symboles disjoints."""
    milieu = len(frame) // 2
    recent = frame.iloc[:milieu].copy()
    ancien = frame.iloc[milieu:].copy()
    return recent, ancien


def test_chaque_ligne_porte_la_date_de_SON_fichier_amont(frame):
    """Le verrou du défaut : deux fichiers d'âges différents, deux dates."""
    recent, ancien = _deux_fichiers(frame)
    rows, _ = build_rows(
        [("NYQ.csv", recent), ("SAO.csv", ancien)],
        DOSSIER,
        SNAPSHOT_SOURCE_COMMIT,
        {"NYQ.csv": FileSnapshot(DOSSIER, SNAPSHOT_SOURCE_COMMIT),
         "SAO.csv": FileSnapshot(VIEUX, SNAPSHOT_SOURCE_COMMIT)},
    )
    par_symbole = {r["symbol"]: r["snapshot_date"] for r in rows}
    symboles_recents = {s for s in recent["symbol"] if isinstance(s, str) and s}
    symboles_anciens = {s for s in ancien["symbol"] if isinstance(s, str) and s}

    assert symboles_anciens, "la fixture doit porter des lignes du second fichier"
    assert all(par_symbole[s] == DOSSIER for s in symboles_recents if s in par_symbole)
    assert all(par_symbole[s] == VIEUX for s in symboles_anciens if s in par_symbole)


def test_la_tranche_ancienne_n_est_JAMAIS_rajeunie_par_la_date_du_dossier(frame):
    """Le défaut mesuré, formulé comme une interdiction.

    Avant ce chantier, les deux fichiers sortaient à `DOSSIER` : la tranche du
    2026-08-02 était annoncée 42 jours trop jeune. Aucune ligne ne doit porter
    une date POSTÉRIEURE à celle du commit de son propre fichier.
    """
    recent, ancien = _deux_fichiers(frame)
    rows, _ = build_rows(
        [("NYQ.csv", recent), ("SAO.csv", ancien)],
        DOSSIER,
        SNAPSHOT_SOURCE_COMMIT,
        {"NYQ.csv": FileSnapshot(DOSSIER, SNAPSHOT_SOURCE_COMMIT),
         "SAO.csv": FileSnapshot(VIEUX, SNAPSHOT_SOURCE_COMMIT)},
    )
    dates = {r["snapshot_date"] for r in rows}
    assert dates == {DOSSIER, VIEUX}, "les deux âges doivent survivre à l'ingestion"
    assert min(dates) == VIEUX
    # 42 jours, le chiffre exact du défaut.
    assert (DOSSIER - VIEUX).days == 42


def test_un_fichier_sans_date_individuelle_retombe_sur_celle_du_dossier(frame):
    """Le repli est l'ANCIEN comportement, donc jamais une régression."""
    recent, ancien = _deux_fichiers(frame)
    rows, _ = build_rows(
        [("NYQ.csv", recent), ("SAO.csv", ancien)],
        DOSSIER,
        SNAPSHOT_SOURCE_COMMIT,
        {"SAO.csv": FileSnapshot(VIEUX, SNAPSHOT_SOURCE_COMMIT)},  # NYQ.csv absent
    )
    par_fichier = {r["symbol"]: r["snapshot_date"] for r in rows}
    symboles_recents = {s for s in recent["symbol"] if isinstance(s, str) and s}
    assert all(par_fichier[s] == DOSSIER for s in symboles_recents if s in par_fichier)


def test_sans_table_de_dates_le_comportement_est_celui_d_avant(frame):
    """`file_snapshots=None` doit rendre exactement l'ancien résultat."""
    avant, _ = build_rows([("f.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT)
    apres, _ = build_rows([("f.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT, None)
    assert avant == apres
    assert {r["snapshot_date"] for r in apres} == {SNAPSHOT}


# ---------------------------------------------------------------------------
# `resolve_file_snapshots` — la forme est dictée par le quota MESURÉ
#
# API GitHub anonyme : 60 req/h (mesuré le 2026-09-20 sur `/rate_limit`). Un
# appel par fichier en coûterait 85, donc au-dessus du quota. La marche
# descendante dans le journal du dossier en coûte 21 pour les mêmes 85 dates.
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class _FakeGitHub:
    """Un dépôt amont en dur : commits du dossier, détails, et par fichier."""

    def __init__(self, log, details, par_fichier=None, fail_on=()):
        self.log = log
        self.details = details
        self.par_fichier = par_fichier or {}
        self.fail_on = fail_on
        self.calls: list[str] = []

    def get(self, url, headers=None):
        self.calls.append(url)
        if any(token in url for token in self.fail_on):
            raise RuntimeError("API GitHub indisponible")
        if "per_page=100" in url:
            return _FakeResponse(self.log)
        if "/commits/" in url:
            return _FakeResponse(self.details[url.rsplit("/", 1)[-1]])
        name = url.split("database/equities/")[1].split("&")[0]
        return _FakeResponse(self.par_fichier.get(name, []))


def _il_y_a(jours: int, heure: str = "T15:08:25Z") -> str:
    """Un horodatage relatif à AUJOURD'HUI. **D259.**

    Les fixtures de ce fichier portaient des dates FIGÉES, dont `2026-09-13`.
    Le seuil d'abandon valant 100 jours, `2026-09-13 + 100 j` tombe le
    **2026-12-22** — et c'est le jour exact où la suite est devenue rouge :
    le fichier le plus récent de la marche a franchi le seuil, ce qui
    déclenche un appel d'API de plus, d'où `assert 4 == 3`. Le test ne
    mesurait pas ce qu'il croyait : il mesurait le temps écoulé depuis
    l'écriture de sa fixture.

    **C'est une FONCTION, et c'est tout l'enjeu.** `tests/test_clock_at_collection.py`
    refuse une lecture d'horloge au niveau MODULE ou dans un DÉCORATEUR —
    les deux sont évalués à la COLLECTE — et laisse passer une lecture
    faite à l'EXÉCUTION. Poser `AUJOURD_HUI = date.today()` en tête de
    fichier corrigerait le rouge d'aujourd'hui en rallumant la sonde
    structurelle, qui garde trois bombes à retardement déjà explosées dans
    ce dépôt. Le motif ci-dessous est d'ailleurs DÉJÀ celui de
    `test_un_fichier_jamais_mis_a_jour_mais_RECENT_n_est_pas_signale`,
    quelques lignes plus bas : il calcule sa date dans le corps du test.
    """
    return (date.today() - timedelta(days=jours)).isoformat() + heure


def _commit(sha, iso):
    return {"sha": sha, "commit": {"committer": {"date": iso}}}


def _detail(fichiers):
    return {"files": [{"filename": f"database/equities/{n}"} for n in fichiers]}


def test_la_marche_date_chaque_fichier_par_SON_commit():
    from scripts.refresh_universe import resolve_file_snapshots

    gh = _FakeGitHub(
        log=[
            _commit("aaa", "2026-09-13T15:08:25Z"),
            _commit("bbb", "2026-08-02T17:21:02Z"),
        ],
        details={
            "aaa": _detail(["NYQ.csv", "NMS.csv"]),
            "bbb": _detail(["SAO.csv", "NYQ.csv"]),
        },
    )
    dates, stats = resolve_file_snapshots(
        gh, ["NYQ.csv", "NMS.csv", "SAO.csv"], DOSSIER
    )
    assert dates["NYQ.csv"].date == date(2026, 9, 13)
    assert dates["NMS.csv"].date == date(2026, 9, 13)
    # Le commit le PLUS RÉCENT gagne : NYQ est touché deux fois.
    assert dates["SAO.csv"].date == date(2026, 8, 2)
    assert stats["fell_back_to_folder_date"] == []


def test_un_fichier_que_la_marche_n_atteint_pas_est_interroge_nominativement():
    """Mesuré : 5 fichiers sur 85 ont un seul commit, hors de portée de la marche."""
    from scripts.refresh_universe import resolve_file_snapshots

    gh = _FakeGitHub(
        log=[_commit("aaa", "2026-09-13T15:08:25Z")],
        details={"aaa": _detail(["NYQ.csv"])},
        par_fichier={"BTS.csv": [_commit("zzz", "2026-06-02T10:00:00Z")]},
    )
    dates, stats = resolve_file_snapshots(gh, ["NYQ.csv", "BTS.csv"], DOSSIER)
    assert dates["NYQ.csv"].date == date(2026, 9, 13)
    assert dates["BTS.csv"].date == date(2026, 6, 2)
    assert stats["fell_back_to_folder_date"] == []
    assert any("path=database/equities/BTS.csv" in c for c in gh.calls)


def test_le_budget_d_appels_borne_le_cout_et_le_repli_est_NOMME():
    """Le quota anonyme est de 60/h : le run ne doit jamais le dépasser."""
    from scripts.refresh_universe import resolve_file_snapshots

    gh = _FakeGitHub(
        log=[_commit("aaa", "2026-09-13T15:08:25Z")],
        details={"aaa": _detail(["NYQ.csv"])},
        par_fichier={"BTS.csv": [_commit("zzz", "2026-06-02T10:00:00Z")]},
    )
    dates, stats = resolve_file_snapshots(
        gh, ["NYQ.csv", "BTS.csv"], DOSSIER, budget=2
    )
    assert stats["api_calls"] <= 2
    assert "BTS.csv" not in dates
    assert stats["fell_back_to_folder_date"] == ["BTS.csv"]


def test_une_API_en_panne_ne_tue_pas_le_run_et_le_dit():
    """L'observabilité ne doit jamais faire échouer l'ingestion elle-même."""
    from scripts.refresh_universe import resolve_file_snapshots

    gh = _FakeGitHub(log=[], details={}, fail_on=("per_page=100", "per_page=1"))
    dates, stats = resolve_file_snapshots(gh, ["NYQ.csv", "SAO.csv"], DOSSIER)
    assert dates == {}
    assert stats["fell_back_to_folder_date"] == ["NYQ.csv", "SAO.csv"]


def test_une_liste_de_fichiers_TRONQUEE_ne_rajeunit_jamais_un_fichier():
    """L'API plafonne `files` à 300 par commit, sans le dire.

    Un fichier absent d'une liste tronquée n'est pas daté par ce commit-là : il
    tombe sur un commit PLUS ANCIEN ou sur l'appel nominatif. La troncature
    dégrade donc vers le trop vieux et vers le coût, jamais vers le mensonge.
    """
    from scripts.refresh_universe import GITHUB_COMMIT_FILES_CAP, resolve_file_snapshots

    bourrage = [f"X{i}.csv" for i in range(GITHUB_COMMIT_FILES_CAP)]
    gh = _FakeGitHub(
        log=[
            _commit("aaa", "2026-09-13T15:08:25Z"),
            _commit("bbb", "2026-08-02T17:21:02Z"),
        ],
        details={
            # SAO.csv a bien été touché le 13/09 mais tombe hors des 300.
            "aaa": _detail(bourrage),
            "bbb": _detail(["SAO.csv"]),
        },
    )
    dates, stats = resolve_file_snapshots(gh, ["SAO.csv"], DOSSIER)
    assert stats["commits_truncated"] == 1
    assert dates["SAO.csv"].date == date(2026, 8, 2)  # plus vieux, jamais plus jeune


# ---------------------------------------------------------------------------
# « Jamais mis à jour en amont » — le FAIT que le verdict d'abandon croisera
#
# Mesuré le 2026-09-20 : 5 fichiers sur 85 n'ont qu'un seul commit dans tout
# leur historique (`BTS`, `NAE`, `OBB`, `OEM`, `OQX`, créés le 2026-06-02).
# `SAP.csv`, né dans le MÊME lot, a reçu un second commit le 2026-07-12 : c'est
# l'historique amont qui sépare, pas la taille ni la date de création.
# ---------------------------------------------------------------------------

SEUIL = 100


def test_un_fichier_a_commit_UNIQUE_est_marque_jamais_mis_a_jour():
    from scripts.refresh_universe import resolve_file_snapshots

    gh = _FakeGitHub(
        log=[_commit("aaa", _il_y_a(5))],
        details={"aaa": _detail(["NYQ.csv"])},
        par_fichier={"BTS.csv": [_commit("zzz", _il_y_a(300, "T10:00:00Z"))]},
    )
    dates, stats = resolve_file_snapshots(
        gh, ["NYQ.csv", "BTS.csv"], DOSSIER, abandon_after_days=SEUIL
    )
    assert dates["BTS.csv"].source == SNAPSHOT_SOURCE_NEVER_UPDATED
    assert stats["never_updated_upstream"] == ["BTS.csv"]
    # La marche ne prouve jamais l'unicité : le doute va vers « entretenu ».
    assert dates["NYQ.csv"].source == SNAPSHOT_SOURCE_COMMIT


def test_un_fichier_a_DEUX_commits_reste_entretenu_meme_tres_vieux():
    """`SAP.csv` : même lot de création, un second commit, donc entretenu."""
    from scripts.refresh_universe import resolve_file_snapshots

    gh = _FakeGitHub(
        log=[_commit("aaa", _il_y_a(5))],
        details={"aaa": _detail(["NYQ.csv"])},
        par_fichier={
            "SAP.csv": [
                _commit("yyy", _il_y_a(290, "T10:00:00Z")),
                _commit("zzz", _il_y_a(300, "T10:00:00Z")),
            ]
        },
    )
    dates, stats = resolve_file_snapshots(
        gh, ["NYQ.csv", "SAP.csv"], DOSSIER, abandon_after_days=SEUIL
    )
    assert dates["SAP.csv"].source == SNAPSHOT_SOURCE_COMMIT
    assert stats["never_updated_upstream"] == []


def test_le_constat_d_unicite_ne_coute_AUCUN_appel_de_plus():
    """`per_page=2` au lieu de 1 : la page est plus grande, pas plus nombreuse.

    La phase 2 vise déjà exactement les fichiers candidats — les plus vieux,
    ceux que la marche n'atteint pas.
    """
    from scripts.refresh_universe import resolve_file_snapshots

    def _gh():
        return _FakeGitHub(
            log=[_commit("aaa", _il_y_a(5))],
            details={"aaa": _detail(["NYQ.csv"])},
            par_fichier={"BTS.csv": [_commit("zzz", _il_y_a(300, "T10:00:00Z"))]},
        )

    sans, stats_sans = resolve_file_snapshots(_gh(), ["NYQ.csv", "BTS.csv"], DOSSIER)
    avec, stats_avec = resolve_file_snapshots(
        _gh(), ["NYQ.csv", "BTS.csv"], DOSSIER, abandon_after_days=SEUIL
    )
    assert stats_avec["api_calls"] == stats_sans["api_calls"]
    assert avec["BTS.csv"].date == sans["BTS.csv"].date


def test_un_fichier_jamais_mis_a_jour_mais_RECENT_n_est_pas_signale():
    """Les deux moitiés du critère sont nécessaires ; celle-ci est mesurée ici,
    l'autre (l'âge) est appliquée à la lecture dans `/health`."""
    from scripts.refresh_universe import resolve_file_snapshots

    frais = (date.today() - timedelta(days=3)).isoformat() + "T10:00:00Z"
    gh = _FakeGitHub(
        log=[_commit("aaa", _il_y_a(5))],
        details={"aaa": _detail(["NYQ.csv"])},
        par_fichier={"NEW.csv": [_commit("zzz", frais)]},
    )
    dates, stats = resolve_file_snapshots(
        gh, ["NYQ.csv", "NEW.csv"], DOSSIER, abandon_after_days=SEUIL
    )
    # Un fichier neuf n'a qu'un commit par construction : on l'enregistre,
    # mais c'est `/health` qui refuse de le déclarer abandonné, sur son âge.
    assert dates["NEW.csv"].source == SNAPSHOT_SOURCE_NEVER_UPDATED
    assert (date.today() - dates["NEW.csv"].date).days < SEUIL


def test_le_repli_sur_la_date_du_dossier_garde_la_source_du_dossier(frame):
    """Budget épuisé : la ligne retombe sur l'ANCIEN comportement, entretenue."""
    recent, ancien = _deux_fichiers(frame)
    rows, _ = build_rows(
        [("NYQ.csv", recent), ("SAO.csv", ancien)],
        DOSSIER,
        SNAPSHOT_SOURCE_COMMIT,
        {"SAO.csv": FileSnapshot(VIEUX, SNAPSHOT_SOURCE_NEVER_UPDATED)},
    )
    par_symbole = {r["symbol"]: r["snapshot_date_source"] for r in rows}
    symboles_recents = {s for s in recent["symbol"] if isinstance(s, str) and s}
    assert all(
        par_symbole[s] == SNAPSHOT_SOURCE_COMMIT
        for s in symboles_recents
        if s in par_symbole
    )
    assert SNAPSHOT_SOURCE_NEVER_UPDATED in set(par_symbole.values())


def test_d259_les_dates_des_fixtures_encadrent_le_seuil_PAR_CONSTRUCTION():
    """Ce qui rend les quatre tests ci-dessus insensibles au calendrier.

    Avant D259, la relation « le commit de la marche est DANS le seuil » tenait
    à une coïncidence entre une date écrite à la main et la date du jour. Elle
    tient désormais à une soustraction, donc elle est vraie tous les jours.

    Ce test tombe si quelqu'un resserre `SEUIL` sous 5 jours ou l'élargit au-delà
    de 300 sans revenir ici : les deux casseraient l'encadrement en silence, et
    un test qui ne mesure plus rien reste vert.
    """
    recent = date.fromisoformat(_il_y_a(5)[:10])
    ancien = date.fromisoformat(_il_y_a(300, "T10:00:00Z")[:10])

    assert (date.today() - recent).days < SEUIL, (
        "le commit de la marche doit rester DANS le seuil : c'est lui qui ne "
        "devait coûter aucun appel de plus"
    )
    assert (date.today() - ancien).days > SEUIL, (
        "le commit unique doit rester AU-DELÀ du seuil : sinon le test de "
        "l'abandon ne teste plus l'abandon"
    )
