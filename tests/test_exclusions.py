"""Le rapprochement, l'ingestion et les trois routes de lecture du lot 2.

Les tests de base tournent sur un vrai moteur SQLite (`aiosqlite`), pas sur des
doubles : le chemin d'écriture lit puis insère le complément, et un double
n'aurait pas la contrainte d'unicité qui porte l'idempotence.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.database import Base
from app.db.models import ExclusionEntry, ExclusionMatch, ExclusionSourceState, Universe
from app.services import exclusion_sources as S
from app.services import exclusions as X
from app.services.exclusion_ingest import (
    OUTCOME_REFUSED,
    OUTCOME_UNCHANGED,
    OUTCOME_UNREACHABLE,
    OUTCOME_WRITTEN,
    ExclusionIngestService,
)

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


# ---------------------------------------------------------------------------
# Index et rapprochement — logique pure
# ---------------------------------------------------------------------------

# Les ISIN sont RÉELS et leur clé de contrôle est juste : un code inventé
# serait écarté par `normalise_isin` et le test passerait pour une mauvaise
# raison. ATCO-A.ST et ACOFN.MX partagent celui d'Atlas Copco — c'est le cas
# mesuré qui fait l'intérêt de la méthode.
_UNIVERSE = [
    {"symbol": "ABNB", "name": "Airbnb, Inc.", "isin": "US0090661010"},
    {"symbol": "ENEL.MI", "name": "Enel SpA", "isin": "IT0003128367"},
    {"symbol": "ENL.DE", "name": "Enel SpA"},
    {"symbol": "ADFJF", "name": "ADF Group Inc."},
    {"symbol": "BA", "name": "Boeing Co", "isin": "US0970231058"},
    {"symbol": "PM", "name": "Philip Morris International Inc."},
    {"symbol": "SVST.IL", "name": "PJSC Severstal"},
    {"symbol": "6971.T", "name": "Kyocera Corp."},
    {"symbol": "VIDE", "name": "", "isin": "SE0017486889"},
    {"symbol": "ATCO-A.ST", "name": "Atlas Copco AB", "isin": "SE0017486889"},
    {"symbol": "ACOFN.MX", "name": "Atlas Copco AB Class A", "isin": "SE0017486889"},
    {"symbol": "BIDON", "name": "Bidon SA", "isin": "N/A"},
]


def _index() -> X.UniverseIndex:
    return X.index_universe(_UNIVERSE)


def _entry(nom: str, **kwargs: Any) -> S.ParsedEntry:
    return S.ParsedEntry(company_name=nom, **kwargs)


def test_un_nom_d_univers_vide_ne_devient_pas_une_cle_de_rapprochement():
    index = _index()
    assert "VIDE" in index.by_symbol
    assert "" not in index.by_clean


def test_le_ticker_publie_gagne_sur_le_nom_nettoye():
    """Deux chemins vers le même symbole : on garde le plus fort."""
    matches, counts = X.derive_matches(
        "afsc", [_entry("Airbnb Inc.", ticker="ABNB")], _index()
    )
    assert [(m.symbol, m.method) for m in matches] == [("ABNB", X.METHOD_TICKER)]
    assert counts[X.METHOD_TICKER] == 1


def test_un_nom_nettoye_rapproche_TOUTES_les_lignes_de_la_societe():
    """Une société multi-cotée a plusieurs lignes d'univers, et c'est correct."""
    matches, _ = X.derive_matches("klp", [_entry("Enel S.p.A.")], _index())
    assert sorted(m.symbol for m in matches) == ["ENEL.MI", "ENL.DE"]
    assert all(m.fan_out == 2 for m in matches)
    # L'éventail est SERVI plutôt que refusé : les quatre noms de liste qui
    # dépassent 25 lignes d'univers sont Alphabet, Berkshire, Volkswagen et
    # POSCO, c'est-à-dire de vraies sociétés multi-cotées.
    assert all(m.as_row()["notes"] == "éventail 2" for m in matches)


def test_ENEL_LLC_ne_rapproche_RIEN_sur_une_liste_de_sanctions():
    """LE faux positif qui a imposé la politique par source.

    « ENEL LLC » (russe, sanctionnée) se nettoie en « enel » et rapprochait
    Enel SpA, l'électricien italien, sur 11 lignes de l'univers réel.
    """
    matches, counts = X.derive_matches("uk_fcdo", [_entry("ENEL LLC")], _index())
    assert matches == []
    assert counts["ecartes_par_la_politique_name_clean"] == 2
    assert counts["noms_sans_rapprochement"] == 1


def test_le_nom_EXACT_reste_autorise_sur_une_liste_de_sanctions():
    """Mesuré bon : Severstal, Rosneft, VTB, Tatneft sont réellement cotés."""
    matches, counts = X.derive_matches("uk_fcdo", [_entry("PJSC Severstal")], _index())
    assert [(m.symbol, m.method) for m in matches] == [("SVST.IL", X.METHOD_NAME)]
    assert counts[X.METHOD_NAME] == 1


def test_une_source_hors_registre_n_ecrit_AUCUN_rapprochement():
    """Un parseur neuf ne rapproche rien avant que sa politique soit décidée."""
    matches, _ = X.derive_matches("source_inventee", [_entry("Boeing Co")], _index())
    assert matches == []


def test_un_ISIN_atteint_TOUTES_les_cotations_du_meme_instrument():
    """Atlas Copco, le cas qui a décidé du lot 2 bis.

    AFSC publie « ATCO A » sans suffixe de place : le ticker n'atteignait
    aucune des trois lignes d'univers, l'ISIN les atteint toutes les trois.
    """
    matches, counts = X.derive_matches(
        "afsc",
        [_entry("Atlas Copco AB", ticker="ATCO A", isin="SE0017486889")],
        _index(),
    )
    assert sorted(m.symbol for m in matches) == ["ACOFN.MX", "ATCO-A.ST", "VIDE"]
    assert {m.method for m in matches} == {X.METHOD_ISIN}
    assert counts[X.METHOD_ISIN] == 3
    # Le ticker publié par la source n'existe pas dans l'univers : il ne
    # rapproche rien, et c'est tout l'écart mesuré (56,47 % contre 97,25 %).
    assert counts[X.METHOD_TICKER] == 0


def test_l_ISIN_gagne_sur_le_ticker_ET_sur_le_nom():
    """Un symbole atteint par trois chemins garde le plus fort des trois."""
    matches, _ = X.derive_matches(
        "afsc",
        [_entry("Boeing Co", ticker="BA", isin="US0970231058")],
        _index(),
    )
    assert [(m.symbol, m.method) for m in matches] == [("BA", X.METHOD_ISIN)]


def test_une_ligne_d_univers_SANS_NOM_garde_un_ISIN_joignable():
    """`VIDE` n'a pas de nom : aucune méthode de nom ne l'atteint, l'ISIN si."""
    index = _index()
    assert "VIDE" in index.by_isin["SE0017486889"]
    assert "" not in index.by_clean


def test_un_ISIN_BIDON_n_est_JAMAIS_une_cle_de_jointure():
    """Les deux côtés portent « N/A », et pourtant rien ne doit joindre.

    C'est la garde qui n'a RIEN retiré le jour où elle a été écrite — 95 192
    ISIN amont et 307 ISIN de liste passent tous la forme et le Luhn — et qui
    existe pour le jour où une source servira un trou déguisé en valeur. Sans
    elle, « N/A » rapprocherait toutes les lignes qui le portent.
    """
    index = _index()
    assert "N/A" not in index.by_isin
    assert index.by_isin.get("") is None
    # Le nom de l'entrée ne ressemble à RIEN de l'univers : s'il joint, ce ne
    # peut être que par le « N/A » que les deux côtés portent.
    matches, counts = X.derive_matches(
        "afsc", [_entry("Societe Introuvable SA", isin="N/A")], _index()
    )
    assert [m.symbol for m in matches] == []
    assert counts[X.METHOD_ISIN] == 0
    # Et un ISIN de forme juste mais de CLÉ fausse est écarté lui aussi : deux
    # chiffres intervertis passent toutes les autres gardes.
    assert X.normalise_isin("US0970231085") is None
    assert X.normalise_isin(" us0970231058 ") == "US0970231058"


def test_l_ISIN_rapproche_la_ou_name_clean_est_REFUSE():
    """Sur une liste de sanctions, c'est la SEULE méthode forte disponible.

    Mesuré sur l'instantané réel : OFAC NS-CMIC gagne 20 sociétés qu'aucun nom
    n'atteignait, et 49 de ses 82 rapprochements reposent sur un ISIN.
    """
    politique = S.BY_KEY["ofac_ns_cmic"].allowed_methods
    assert X.METHOD_ISIN in politique
    assert X.METHOD_CLEAN not in politique
    matches, counts = X.derive_matches(
        "ofac_ns_cmic", [_entry("ENEL LLC", isin="IT0003128367")], _index()
    )
    # Le nom nettoyé aurait rapproché Enel SpA sur ses DEUX lignes et c'est
    # refusé ; l'ISIN, lui, désigne l'instrument et n'atteint que la sienne.
    assert [(m.symbol, m.method) for m in matches] == [("ENEL.MI", X.METHOD_ISIN)]
    assert counts["ecartes_par_la_politique_name_clean"] == 2


def test_les_quatre_methodes_sont_rangees_de_la_plus_forte_a_la_plus_faible():
    """La hiérarchie est SERVIE dans le payload : elle fait partie du contrat."""
    assert list(X.METHOD_RANK) == [
        X.METHOD_ISIN,
        X.METHOD_TICKER,
        X.METHOD_NAME,
        X.METHOD_CLEAN,
        X.METHOD_HUMAN,
    ]
    assert X.METHOD_RANK[X.METHOD_ISIN] < X.METHOD_RANK[X.METHOD_TICKER]
    payload = X.build_check_payload(["BA"], {}, sources_ready=S.SOURCE_KEYS)
    assert payload["convention"]["match_methods"][0] == X.METHOD_ISIN


def test_isin_exact_est_autorisee_sur_LES_SEPT_sources():
    """Le refus de `name_clean` porte sur les NOMS, jamais sur un identifiant."""
    for key in S.SOURCE_KEYS:
        assert X.METHOD_ISIN in S.BY_KEY[key].allowed_methods, key


def test_un_nom_sans_rapprochement_n_est_pas_une_erreur():
    """L'essentiel des listes porte des sociétés NON COTÉES."""
    matches, counts = X.derive_matches(
        "ohchr", [_entry("A. Barkan and Partners Ltd.")], _index()
    )
    assert matches == []
    assert counts["noms_sans_rapprochement"] == 1


# ---------------------------------------------------------------------------
# Payloads
# ---------------------------------------------------------------------------


def test_un_verdict_non_exclu_dit_sur_combien_de_sources_il_s_appuie():
    """`excluded: false` ne se lit jamais seul."""
    payload = X.build_check_payload(
        ["ABNB"], {}, as_of=date(2026, 11, 1), sources_ready=["afsc", "klp"]
    )
    assert payload["symbols"][0]["excluded"] is False
    assert payload["coverage"]["sources_checked"] == ["afsc", "klp"]
    assert payload["coverage"]["verdict_is_complete"] is False
    assert len(payload["coverage"]["sources_missing"]) == 5


def test_un_verdict_complet_le_dit_aussi():
    payload = X.build_check_payload(["ABNB"], {}, sources_ready=list(S.SOURCE_KEYS))
    assert payload["coverage"]["verdict_is_complete"] is True
    assert payload["coverage"]["sources_missing"] == []


def test_le_payload_dit_qu_aucun_verdict_charia_n_est_rendu_ici():
    payload = X.build_check_payload(["ABNB"], {})
    assert payload["convention"]["no_llm_judgement"] is True
    assert "Musaffa" in payload["convention"]["halal_verdict"]


def test_l_age_n_est_calcule_que_sur_la_date_de_la_LISTE():
    """Sans date publiée par la source, l'âge est `null`."""
    payload = X.build_sources_payload(
        [
            {"source": "un_sc", "last_list_date": "2026-10-25", "last_outcome": "written"},
            {"source": "afsc", "last_list_date": None, "last_outcome": "unchanged"},
        ],
        today=date(2026, 11, 1),
    )
    par_source = {s["source"]: s for s in payload["sources"]}
    assert par_source["un_sc"]["list_age_days"] == 7
    assert par_source["afsc"]["list_date"] is None
    assert par_source["afsc"]["list_age_days"] is None
    assert par_source["afsc"]["dates_its_file"] is True  # l'en-tête existe, la date est figée


def test_le_jour_de_verification_est_servi_a_cote_du_jour_d_ecriture():
    """D66 : `unchanged` du 28/11 gardait le seul 08/11, nommé « jour de notre lecture »."""
    payload = X.build_sources_payload(
        [
            {
                "source": "afsc",
                "last_written_snapshot_date": "2026-11-08",
                "last_checked_on": "2026-11-28",
                "last_outcome": "unchanged",
            }
        ]
    )
    par_source = {s["source"]: s for s in payload["sources"]}
    assert par_source["afsc"]["snapshot_date"] == "2026-11-08"
    assert par_source["afsc"]["checked_on"] == "2026-11-28"
    # Jamais vérifiée : `null`, pas la date du jour.
    assert par_source["klp"]["checked_on"] is None
    regle = payload["convention"]["two_date_regimes"]
    assert "checked_on" in regle
    assert "jour de notre lecture" not in regle


def test_la_regle_des_dates_ne_porte_aucun_compte():
    """D58 : « quatre sources sur sept ne datent pas leur fichier » était servi
    à côté de sept dates, et d'un seul `dates_its_file: false` (KLP)."""
    regle = X.build_sources_payload([])["convention"]["two_date_regimes"]
    assert "sur sept" not in regle
    assert "nom du fichier" in regle


def test_les_sources_ecartees_sont_SERVIES_avec_leur_motif():
    payload = X.build_sources_payload([])
    refusees = {r["source"] for r in payload["refused"]}
    assert {"dbio", "nbim", "nz_super_fund", "gleif_isin_lei"} <= refusees


def test_la_fenetre_des_entrees_dit_ce_qu_elle_cache():
    payload = X.build_entries_payload([{"company_name": f"S{i}"} for i in range(10)], limit=3)
    assert payload["window"] == {
        "limit": 3,
        "rows_served": 3,
        "rows_available": 10,
        "truncated": True,
    }


# ---------------------------------------------------------------------------
# Ingestion — moteur SQLite réel et client HTTP double
# ---------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, content: bytes, *, status: int = 200, headers: dict | None = None):
        self.content = content
        self.status_code = status
        self.headers = headers or {}
        self.text = content.decode("utf-8", "replace")

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeClient:
    """Sert des octets par URL, et compte les appels."""

    def __init__(self, routes: dict[str, Any]):
        self.routes = routes
        self.calls: list[str] = []

    async def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append(url)
        value = self.routes.get(url)
        if value is None:
            raise RuntimeError(f"URL non servie : {url}")
        if isinstance(value, Exception):
            raise value
        return value


def _engine():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    return engine, async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def _seed_universe(factory: Any) -> None:
    async with factory() as session:
        for row in _UNIVERSE:
            session.add(
                Universe(
                    symbol=row["symbol"],
                    name=row["name"],
                    snapshot_date=date(2026, 10, 11),
                    snapshot_date_source="test",
                )
            )
        await session.commit()


def _un_sc_xml(nom: str = "AL RASHID TRUST", jour: str = "2026-10-31") -> bytes:
    return (
        f'<CONSOLIDATED_LIST dateGenerated="{jour}T23:00:00.000Z">'
        "<INDIVIDUALS/>"
        f"<ENTITIES><ENTITY><FIRST_NAME>{nom}</FIRST_NAME>"
        "<UN_LIST_TYPE>Al-Qaida</UN_LIST_TYPE></ENTITY></ENTITIES>"
        "</CONSOLIDATED_LIST>"
    ).encode()


def _service(routes: dict[str, Any], factory: Any) -> tuple[ExclusionIngestService, FakeClient]:
    client = FakeClient(routes)
    return ExclusionIngestService(factory, client), client


async def _ingest(factory: Any, routes: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    service, _ = _service(routes, factory)
    return await service.refresh(["un_sc"], **kwargs)


def test_une_liste_est_ecrite_avec_sa_date_son_instantane_et_son_URL_de_preuve():
    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        rapport = await _ingest(
            factory, {url: FakeResponse(_un_sc_xml())}, today=date(2026, 11, 1)
        )
        assert rapport["sources"]["un_sc"]["outcome"] == OUTCOME_WRITTEN
        async with factory() as session:
            rows = (await session.execute(__import__("sqlalchemy").select(ExclusionEntry))).scalars().all()
            assert len(rows) == 1
            entry = rows[0]
            assert entry.snapshot_date == date(2026, 11, 1)
            assert entry.list_date == date(2026, 10, 31)
            assert entry.evidence_url == url
            assert entry.name_clean == "al rashid trust"
            state = (
                await session.execute(__import__("sqlalchemy").select(ExclusionSourceState))
            ).scalars().all()[0]
            assert state.last_outcome == OUTCOME_WRITTEN
            assert state.last_checked_on == date(2026, 11, 1)
            assert state.last_rows == 1
        await engine.dispose()

    asyncio.run(run())


def test_un_fichier_INCHANGE_n_ecrit_aucun_instantane_mais_met_l_etat_a_jour():
    """L'empreinte remplace une décision d'âge : 1,8 million de lignes par an."""

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        routes = {url: FakeResponse(_un_sc_xml())}
        await _ingest(factory, routes, today=date(2026, 11, 1))
        rapport = await _ingest(factory, routes, today=date(2026, 11, 8))
        assert rapport["sources"]["un_sc"]["outcome"] == OUTCOME_UNCHANGED
        import sqlalchemy as sa

        async with factory() as session:
            jours = (
                await session.execute(sa.select(ExclusionEntry.snapshot_date).distinct())
            ).scalars().all()
            assert jours == [date(2026, 11, 1)]
            state = (await session.execute(sa.select(ExclusionSourceState))).scalars().all()[0]
            # On a REGARDÉ le 8, même si on n'a rien écrit : c'est cette date
            # que lit le seuil d'âge de `/health`.
            assert state.last_checked_on == date(2026, 11, 8)
            assert state.last_written_snapshot_date == date(2026, 11, 1)
        await engine.dispose()

    asyncio.run(run())


def test_une_source_MUETTE_garde_sa_derniere_liste_et_le_dit():
    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        await _ingest(factory, {url: FakeResponse(_un_sc_xml())}, today=date(2026, 11, 1))
        rapport = await _ingest(
            factory, {url: RuntimeError("timeout")}, today=date(2026, 11, 8)
        )
        assert rapport["sources"]["un_sc"]["outcome"] == OUTCOME_UNREACHABLE
        import sqlalchemy as sa

        async with factory() as session:
            rows = (await session.execute(sa.select(ExclusionEntry))).scalars().all()
            assert len(rows) == 1  # la liste précédente est INTACTE
            state = (await session.execute(sa.select(ExclusionSourceState))).scalars().all()[0]
            assert state.last_outcome == OUTCOME_UNREACHABLE
            assert "timeout" in (state.last_error or "")
            # On n'a PAS pu regarder : la date de vérification ne bouge pas,
            # donc le seuil d'âge finira par crier. C'est le but.
            assert state.last_checked_on == date(2026, 11, 1)
        await engine.dispose()

    asyncio.run(run())


def test_une_PAGE_DE_CONNEXION_servie_en_200_est_une_source_muette_pas_une_liste():
    """D242 : l'UE a mis sa liste derrière EU Login et rendait 200 `text/html`.

    Un socle qui ne lit que le code HTTP la prenait pour le fichier : « XML mal
    formé » ou « zéro ligne », deux issues qui ne disent pas que la porte s'est
    fermée. Elle sort en `unreachable` avec le motif nommé, et la dernière liste
    reste servie, date de vérification inchangée (le seuil d'âge finira par crier).
    """

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        await _ingest(factory, {url: FakeResponse(_un_sc_xml())}, today=date(2026, 11, 1))
        for page in (
            b"<!DOCTYPE html><html><body>EU Login<br></body></html>",
            b"\xef\xbb\xbf  \n<HTML lang='en'><body>Sign in</body></HTML>",
        ):
            rapport = await _ingest(
                factory,
                {url: FakeResponse(page, headers={"content-type": "text/html"})},
                today=date(2026, 11, 8),
            )
            ligne = rapport["sources"]["un_sc"]
            assert ligne["outcome"] == OUTCOME_UNREACHABLE
            assert "page HTML" in ligne["error"]
        import sqlalchemy as sa

        async with factory() as session:
            rows = (await session.execute(sa.select(ExclusionEntry))).scalars().all()
            assert len(rows) == 1  # la liste précédente est INTACTE
            state = (await session.execute(sa.select(ExclusionSourceState))).scalars().all()[0]
            assert state.last_outcome == OUTCOME_UNREACHABLE
            assert state.last_checked_on == date(2026, 11, 1)
        await engine.dispose()

    asyncio.run(run())


def test_un_fichier_qui_a_change_de_FORME_est_refuse_et_ne_vide_rien():
    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        await _ingest(factory, {url: FakeResponse(_un_sc_xml())}, today=date(2026, 11, 1))
        rapport = await _ingest(
            factory,
            {url: FakeResponse(b"<CONSOLIDATED_LIST><ENTITIES/></CONSOLIDATED_LIST>")},
            today=date(2026, 11, 8),
        )
        assert rapport["sources"]["un_sc"]["outcome"] == OUTCOME_REFUSED
        import sqlalchemy as sa

        async with factory() as session:
            assert len((await session.execute(sa.select(ExclusionEntry))).scalars().all()) == 1
        await engine.dispose()

    asyncio.run(run())


def test_une_relance_le_MEME_jour_ne_cree_pas_de_doublon():
    """Idempotence portée par la contrainte d'unicité, pas par une décision."""

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        await _ingest(factory, {url: FakeResponse(_un_sc_xml())}, today=date(2026, 11, 1))
        # Fichier différent (donc empreinte différente) mais même société :
        # la ligne existe déjà pour ce jour, elle n'est pas réécrite.
        await _ingest(
            factory,
            {url: FakeResponse(_un_sc_xml(jour="2026-11-01"))},
            today=date(2026, 11, 1),
        )
        import sqlalchemy as sa

        async with factory() as session:
            rows = (await session.execute(sa.select(ExclusionEntry))).scalars().all()
            assert len(rows) == 1
        await engine.dispose()

    asyncio.run(run())


def test_un_rapprochement_VALIDE_A_LA_MAIN_n_est_jamais_reecrit():
    """La seule information de cette table qu'aucune exécution ne reproduit."""

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        valide = datetime(2026, 10, 1, tzinfo=timezone.utc)
        async with factory() as session:
            session.add(
                ExclusionMatch(
                    source="un_sc",
                    name_clean="al rashid trust",
                    company_name="AL RASHID TRUST",
                    symbol="ABNB",
                    method=X.METHOD_HUMAN,
                    score=93.0,
                    validated_at=valide,
                    notes="validé par Daoudi",
                )
            )
            await session.commit()
        url = S.BY_KEY["un_sc"].url
        await _ingest(factory, {url: FakeResponse(_un_sc_xml())}, today=date(2026, 11, 1))
        import sqlalchemy as sa

        async with factory() as session:
            rows = (await session.execute(sa.select(ExclusionMatch))).scalars().all()
            assert len(rows) == 1
            assert rows[0].method == X.METHOD_HUMAN
            assert rows[0].score == 93.0
            assert rows[0].notes == "validé par Daoudi"
        await engine.dispose()

    asyncio.run(run())


def test_un_dry_run_n_ecrit_rien_du_tout():
    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        rapport = await _ingest(
            factory, {url: FakeResponse(_un_sc_xml())}, today=date(2026, 11, 1), dry_run=True
        )
        assert rapport["sources"]["un_sc"]["outcome"] == "dry_run"
        import sqlalchemy as sa

        async with factory() as session:
            assert (await session.execute(sa.select(ExclusionEntry))).scalars().all() == []
            assert (await session.execute(sa.select(ExclusionSourceState))).scalars().all() == []
        await engine.dispose()

    asyncio.run(run())


def test_le_lien_KLP_est_DECOUVERT_dans_la_page_a_chaque_execution():
    """Son URL porte une empreinte : la coder en dur gèlerait la liste."""
    from tests.test_exclusion_sources import _xlsx

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        page = S.BY_KEY["klp"].page
        fichier = (
            "https://www.klp.no/_/attachment/inline/uuid:sha/"
            "KLP%20List%20per%20October%202026.xlsx"
        )
        html = f'<a href="{fichier}">KLP-list</a>'.encode()
        classeur = _xlsx(
            [
                [
                    "Excluded companies",
                    "Re-included companies",
                    "Exclusion criteria",
                    "Comments",
                    "Excluded",
                    "Exclusion revoked",
                ],
                ["Boeing Co", None, "Controversial weapons", "", "2015", None],
            ]
        )
        service, client = _service(
            {page: FakeResponse(html), fichier: FakeResponse(classeur)}, factory
        )
        rapport = await service.refresh(["klp"], today=date(2026, 11, 1))
        assert client.calls == [page, fichier]
        ligne = rapport["sources"]["klp"]
        assert ligne["outcome"] == OUTCOME_WRITTEN
        # La date de la liste vient du NOM du fichier, seule date publiée.
        assert ligne["list_date"] == "2026-10-01"
        import sqlalchemy as sa

        async with factory() as session:
            match = (await session.execute(sa.select(ExclusionMatch))).scalars().all()
            assert [(m.symbol, m.method) for m in match] == [("BA", X.METHOD_NAME)]
        await engine.dispose()

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Les routes, et l'ABSENCE d'écriture
# ---------------------------------------------------------------------------


def test_aucune_route_d_exclusion_n_accepte_autre_chose_qu_un_GET():
    """C'est l'absence qui est la garantie, comme pour le lot 1."""
    from app.routes.exclusions import router

    for route in router.routes:
        assert set(getattr(route, "methods", set())) <= {"GET", "HEAD"}, route.path


def test_les_trois_outils_MCP_du_lot_sont_en_LECTURE_et_rien_d_autre():
    import asyncio as aio

    from app.mcp_server import build_server

    noms = [t.name for t in aio.run(build_server().list_tools())]
    exclusions = sorted(n for n in noms if n.startswith("exclusions"))
    assert exclusions == ["exclusions_check", "exclusions_list", "exclusions_sources"]
    interdits = ("write", "set_", "record", "delete", "update", "upsert", "validate")
    assert not [n for n in noms if any(mot in n for mot in interdits)]


def test_la_route_check_degrade_en_200_sans_base(monkeypatch):
    """Un agent doit lire un refus explicite, jamais un silence."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import database as db_module
    from app.routes.exclusions import router

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.get("/api/v1/exclusions/check", params={"symbols": "ABNB"})
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "none"
    assert body["data"]["unavailable_reason"] == "store_unreachable"
    assert body["family"] == "exclusions"


def _app_on(factory: Any, monkeypatch) -> Any:
    """Une app minimale dont les routes lisent le moteur SQLite du test."""
    from fastapi import FastAPI

    from app.db import database as db_module
    from app.routes.exclusions import router

    monkeypatch.setattr(db_module, "AsyncSessionLocal", factory)
    app = FastAPI()
    app.include_router(router)
    return app


def _seeded(monkeypatch):
    """Deux listes écrites, pour interroger les routes comme un agent le ferait."""
    import sqlalchemy as sa

    engine, factory = _engine()

    async def prepare():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        url = S.BY_KEY["un_sc"].url
        klp_page = S.BY_KEY["klp"].page
        from tests.test_exclusion_sources import _xlsx

        fichier = "https://www.klp.no/_/x/KLP%20List%20per%20October%202026.xlsx"
        classeur = _xlsx(
            [
                [
                    "Excluded companies",
                    "Re-included companies",
                    "Exclusion criteria",
                    "Comments",
                    "Excluded",
                    "Exclusion revoked",
                ],
                ["Boeing Co", None, "Controversial weapons", "", "2015", None],
                ["Philip Morris International Inc.", None, "Tobacco production", "", "2010", None],
            ]
        )
        service, _ = _service(
            {
                url: FakeResponse(_un_sc_xml()),
                klp_page: FakeResponse(f'<a href="{fichier}">x</a>'.encode()),
                fichier: FakeResponse(classeur),
            },
            factory,
        )
        await service.refresh(["un_sc", "klp"], today=date(2026, 11, 1))

    asyncio.run(prepare())
    return engine, factory


def test_la_route_check_sert_la_PREUVE_et_dit_sur_quoi_le_verdict_porte(monkeypatch):
    from fastapi.testclient import TestClient

    engine, factory = _seeded(monkeypatch)
    app = _app_on(factory, monkeypatch)
    with TestClient(app) as client:
        body = client.get(
            "/api/v1/exclusions/check", params={"symbols": "BA,ABNB"}
        ).json()
    data = body["data"]
    par_symbole = {s["symbol"]: s for s in data["symbols"]}

    boeing = par_symbole["BA"]
    assert boeing["excluded"] is True
    assert boeing["sources_hit"] == ["klp"]
    preuve = boeing["memberships"][0]
    assert preuve["reason"] == "Controversial weapons"
    assert preuve["match_method"] == X.METHOD_NAME
    assert preuve["list_date"] == "2026-10-01"
    assert preuve["evidence_url"].endswith(".xlsx")

    # Airbnb n'est sur aucune des deux listes chargées, et le payload dit que
    # le verdict ne porte que sur deux sources des sept.
    assert par_symbole["ABNB"]["excluded"] is False
    assert data["coverage"]["sources_checked"] == ["klp", "un_sc"]
    assert data["coverage"]["verdict_is_complete"] is False
    asyncio.run(engine.dispose())


def test_la_route_sources_sert_les_deux_dates_et_les_sources_ecartees(monkeypatch):
    from fastapi.testclient import TestClient

    engine, factory = _seeded(monkeypatch)
    app = _app_on(factory, monkeypatch)
    with TestClient(app) as client:
        data = client.get("/api/v1/exclusions/sources").json()["data"]
    par_source = {s["source"]: s for s in data["sources"]}
    assert len(data["sources"]) == 7
    assert par_source["klp"]["rows"] == 2
    assert par_source["klp"]["list_date"] == "2026-10-01"
    assert par_source["klp"]["snapshot_date"] == "2026-11-01"
    assert par_source["klp"]["checked_on"] == "2026-11-01"
    assert par_source["klp"]["last_outcome"] == OUTCOME_WRITTEN
    # Une source jamais ingérée n'invente rien.
    assert par_source["afsc"]["checked_on"] is None
    assert par_source["afsc"]["last_outcome"] is None
    assert par_source["afsc"]["rows"] is None
    assert {r["source"] for r in data["refused"]} >= {"dbio", "nbim"}
    asyncio.run(engine.dispose())


def test_la_route_sources_ne_compte_pas_un_ancien_releve_date_comme_une_autre_source(monkeypatch):
    """D52 : `un_sc` annonçait 548 noms pour 274 servis, `uk_fcdo` 3 350 pour 1 684.

    Un ancien relevé d'une source, daté du relevé COURANT d'une autre, était
    compté en plus. Ici l'ancien relevé ONU porte la date du relevé KLP courant.
    """
    from fastapi.testclient import TestClient

    engine, factory = _seeded(monkeypatch)
    asyncio.run(
        _ingest(
            factory,
            {S.BY_KEY["un_sc"].url: FakeResponse(_un_sc_xml("AL AKHTAR TRUST", "2026-11-07"))},
            today=date(2026, 11, 8),
        )
    )
    app = _app_on(factory, monkeypatch)
    with TestClient(app) as client:
        data = client.get("/api/v1/exclusions/sources").json()["data"]
        liste = client.get("/api/v1/exclusions", params={"source": "un_sc"}).json()["data"]
    par_source = {s["source"]: s for s in data["sources"]}
    assert par_source["un_sc"]["snapshot_date"] == "2026-11-08"
    assert par_source["un_sc"]["rows"] == liste["window"]["rows_available"] == 1
    assert par_source["klp"]["rows"] == 2
    asyncio.run(engine.dispose())


def test_la_route_liste_fenetre_et_filtre_sur_l_instantane_courant(monkeypatch):
    from fastapi.testclient import TestClient

    engine, factory = _seeded(monkeypatch)
    app = _app_on(factory, monkeypatch)
    with TestClient(app) as client:
        tout = client.get("/api/v1/exclusions").json()["data"]
        une = client.get("/api/v1/exclusions", params={"source": "klp", "limit": 1}).json()["data"]
        cherche = client.get("/api/v1/exclusions", params={"q": "boeing"}).json()["data"]
    assert tout["window"]["rows_available"] == 3  # 2 KLP + 1 ONU
    assert une["window"] == {
        "limit": 1,
        "rows_served": 1,
        "rows_available": 2,
        "truncated": True,
    }
    assert [e["company_name"] for e in cherche["entries"]] == ["Boeing Co"]
    asyncio.run(engine.dispose())


def test_un_changement_de_REGLE_ne_casse_pas_la_jointure_entre_entree_et_rapprochement(
    monkeypatch,
):
    """Le cas Boeing, et c'est le défaut le plus silencieux rencontré dans ce lot.

    KLP publie « Boeing Co/The », stocké sous la clé `boeing co the`. Après la
    correction de `clean_name` (l'article retiré DANS la boucle), un
    rapprochement recalculé portait la clé `boeing` : la route ne joignait plus
    rien et Boeing perdait sa ligne « Controversial weapons » **sans aucune
    erreur**. La clé de jointure est donc celle que l'ENTRÉE porte, et la règle
    courante ne sert qu'à CHERCHER dans l'univers.
    """
    import sqlalchemy as sa
    from fastapi.testclient import TestClient

    engine, factory = _engine()

    async def prepare():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as session:
            session.add(
                Universe(
                    symbol="BA",
                    name="Boeing Company (The)",
                    snapshot_date=date(2026, 10, 11),
                    snapshot_date_source="test",
                )
            )
            # L'entrée porte une clé écrite par une RÈGLE ANCIENNE : c'est le
            # cas réel, et c'est ce qui doit continuer de joindre.
            session.add(
                ExclusionEntry(
                    source="klp",
                    snapshot_date=date(2026, 11, 1),
                    list_date=date(2026, 10, 1),
                    company_name="Boeing Co/The",
                    name_clean="boeing co the",
                    reason="Controversial weapons",
                    evidence_url="https://www.klp.no/x.xlsx",
                )
            )
            await session.commit()
        service = ExclusionIngestService(factory, None)
        return await service.rematch(["klp"])

    rapport = asyncio.run(prepare())
    assert rapport["sources"]["klp"]["matches"] == 1

    app = _app_on(factory, monkeypatch)
    with TestClient(app) as client:
        data = client.get("/api/v1/exclusions/check", params={"symbols": "BA"}).json()["data"]
    membership = data["symbols"][0]["memberships"]
    assert data["symbols"][0]["excluded"] is True
    assert membership[0]["reason"] == "Controversial weapons"
    assert membership[0]["company_name"] == "Boeing Co/The"

    async def check_key():
        async with factory() as session:
            rows = (await session.execute(sa.select(ExclusionMatch))).scalars().all()
            # La clé gravée est celle de l'ENTRÉE, pas celle que la règle
            # courante recalculerait (`boeing`).
            assert [(m.name_clean, m.symbol) for m in rows] == [("boeing co the", "BA")]
        await engine.dispose()

    asyncio.run(check_key())


def test_rematch_ne_telecharge_rien_du_tout():
    """Le chemin de recalcul n'a même pas de client HTTP : il ne peut pas appeler."""

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_universe(factory)
        service = ExclusionIngestService(factory, None)
        rapport = await service.rematch(["klp"])
        # Aucun instantané : le recalcul le dit plutôt que d'inventer.
        assert rapport["sources"]["klp"]["outcome"] == "no_snapshot"
        await engine.dispose()

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Lot 2 bis — le surclassement d'une méthode déjà écrite
# ---------------------------------------------------------------------------


def _seed_boeing_klp(factory: Any, *, isin: str | None) -> Any:
    """Une entrée KLP sur Boeing, et l'univers qui porte (ou non) son ISIN."""

    async def run():
        async with factory() as session:
            session.add(
                Universe(
                    symbol="BA",
                    name="Boeing Co",
                    isin=isin,
                    snapshot_date=date(2026, 10, 11),
                    snapshot_date_source="test",
                )
            )
            session.add(
                ExclusionEntry(
                    source="klp",
                    snapshot_date=date(2026, 11, 1),
                    company_name="Boeing Co",
                    name_clean="boeing",
                    isin="US0970231058",
                    reason="Controversial weapons",
                    evidence_url="https://www.klp.no/x.xlsx",
                )
            )
            await session.commit()

    return run()


def test_un_rapprochement_par_NOM_est_SURCLASSE_quand_l_ISIN_le_resout():
    """Le défaut que le lot 2 bis a trouvé en se vérifiant lui-même.

    `_write_matches` n'insérait que les couples ABSENTS. À l'arrivée
    d'`isin_exact`, les 228 couples neufs entraient bien, mais **1 231 couples
    déjà écrits gardaient une méthode plus faible** (1 122 un nom, 109 un
    ticker) alors que l'ISIN les résolvait exactement. `match_method` étant une hiérarchie servie, un
    rapprochement sous-évalué fait écarter une certitude.
    """
    import sqlalchemy as sa

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_boeing_klp(factory, isin="US0970231058")
        async with factory() as session:
            session.add(
                ExclusionMatch(
                    source="klp",
                    name_clean="boeing",
                    company_name="Boeing Co",
                    symbol="BA",
                    method=X.METHOD_CLEAN,
                    notes="éventail 1",
                )
            )
            await session.commit()

        service = ExclusionIngestService(factory, None)
        premier = await service.rematch(["klp"])
        assert premier["sources"]["klp"]["rapprochements_ecrits"] == 0
        assert premier["sources"]["klp"]["rapprochements_surclasses"] == 1
        async with factory() as session:
            rows = (await session.execute(sa.select(ExclusionMatch))).scalars().all()
            # AUCUN couple de plus : le surclassement change la force servie,
            # pas la liste des symboles exclus.
            assert len(rows) == 1
            assert rows[0].method == X.METHOD_ISIN

        # IDEMPOTENT : un second recalcul ne surclasse plus rien. Vérifié aussi
        # sur la base réelle (4 155 rapprochements, 0 écrit, 0 surclassé).
        second = await service.rematch(["klp"])
        assert second["sources"]["klp"]["rapprochements_surclasses"] == 0
        await engine.dispose()

    asyncio.run(run())


def test_un_rapprochement_FORT_n_est_JAMAIS_retrograde():
    """Le surclassement ne va que dans un sens.

    L'univers ne porte plus l'ISIN (ligne écrite avant la colonne, ou amont
    qui a cessé de le servir) : le recalcul ne rend plus qu'un `name_clean`.
    La force déjà acquise reste — sinon une ingestion dégradée ferait perdre en
    silence une certitude que personne n'a contestée.
    """
    import sqlalchemy as sa

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_boeing_klp(factory, isin=None)
        async with factory() as session:
            session.add(
                ExclusionMatch(
                    source="klp",
                    name_clean="boeing",
                    company_name="Boeing Co",
                    symbol="BA",
                    method=X.METHOD_ISIN,
                )
            )
            await session.commit()
        service = ExclusionIngestService(factory, None)
        rapport = await service.rematch(["klp"])
        assert rapport["sources"]["klp"]["rapprochements_surclasses"] == 0
        async with factory() as session:
            rows = (await session.execute(sa.select(ExclusionMatch))).scalars().all()
            assert [r.method for r in rows] == [X.METHOD_ISIN]
        await engine.dispose()

    asyncio.run(run())


def test_un_lien_VALIDE_A_LA_MAIN_n_est_pas_surclasse_non_plus():
    """`approx_human` est le rang le plus faible, et pourtant il ne bouge pas.

    Le surclassement lirait `METHOD_RANK` et remplacerait `approx_human` par
    `isin_exact` sur le même couple : ce serait effacer un arbitrage humain
    sous prétexte de le renforcer, et perdre `validated_at` avec lui.
    """
    import sqlalchemy as sa

    async def run():
        engine, factory = _engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_boeing_klp(factory, isin="US0970231058")
        valide = datetime(2026, 10, 1, tzinfo=timezone.utc)
        async with factory() as session:
            session.add(
                ExclusionMatch(
                    source="klp",
                    name_clean="boeing",
                    company_name="Boeing Co",
                    symbol="BA",
                    method=X.METHOD_HUMAN,
                    score=93.0,
                    validated_at=valide,
                    notes="validé par Daoudi",
                )
            )
            await session.commit()
        service = ExclusionIngestService(factory, None)
        rapport = await service.rematch(["klp"])
        assert rapport["sources"]["klp"]["rapprochements_surclasses"] == 0
        async with factory() as session:
            row = (await session.execute(sa.select(ExclusionMatch))).scalars().one()
            assert row.method == X.METHOD_HUMAN
            assert row.score == 93.0
            assert row.notes == "validé par Daoudi"
        await engine.dispose()

    asyncio.run(run())
