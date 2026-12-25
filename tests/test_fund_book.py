"""Le job du soir et les trois routes du livre fictif, sur un VRAI moteur.

Pas de mock de base : un moteur `sqlite+aiosqlite` en mémoire, les vraies
tables, les vraies requêtes. Ce qui est vérifié ici — l'écriture-une-seule-fois
portée par un `WHERE ... IS NULL`, l'idempotence portée par une contrainte
d'unicité, l'horodatage naïf que rend SQLite — ne survit à aucune simulation.

Les SOURCES, elles, sont des doubles : deux classes de quinze lignes qui
rendent des clôtures et un taux choisis pour exercer une règle. Aucun appel
réseau, et aucune des deux ne prétend être yfinance ou la BCE — elles n'en
portent que les deux méthodes que le service appelle.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import Base, FundPosition, FundProposal, FundValuation
from app.services.fund_book import (
    FundBookService,
    as_utc,
    benchmark_price_returns,
    build_book_payload,
    build_journal_payload,
    read_rows,
)
from app.services.fund_journal import (
    PENDING_REASON_FX_RATE_UNAVAILABLE,
    PENDING_REASON_FX_UNSUPPORTED,
    PENDING_REASON_NO_SESSION_YET,
)

UTC = timezone.utc


def run(coro: Any) -> Any:
    return asyncio.run(coro)


# --- Doubles de source ------------------------------------------------------


class FakeYF:
    """Les deux seules méthodes que le service appelle, et un compteur d'appels."""

    def __init__(
        self,
        closes: dict[date, float],
        currency: str = "USD",
        tz_name: str = "America/New_York",
        splits: dict[date, float] | None = None,
        porte_la_colonne_des_splits: bool = True,
    ) -> None:
        self.closes = closes
        self.currency = currency
        self.tz_name = tz_name
        self.splits = splits or {}
        # La vraie réponse yfinance porte TOUJOURS cette colonne : mesuré le
        # 2026-12-25 sur CRWD, AIXA.DE, TTAN et RIO (4 sur 4, et le 4:1 de
        # CRWD du 2026-07-02 s'y lit). Cette doublure ne la portait pas, et
        # c'est la garde de D239 qui l'a dit : quatre tests sont tombés parce
        # que le plan ressortait NON LU. Le drapeau existe pour pouvoir
        # REJOUER ce cas à dessein, pas pour s'en dispenser.
        self.porte_la_colonne_des_splits = porte_la_colonne_des_splits
        self.history_calls = 0

    async def get_history(
        self, symbol: str, period: str = "max", interval: str = "1d", *, auto_adjust: bool = True
    ) -> list[dict[str, Any]]:
        # Le service DOIT demander la série non ajustée des dividendes : le prix
        # d'entrée est ce que la ligne a coûté, pas un niveau de rendement total.
        assert auto_adjust is False, "le livre fictif lit la série ajustée des SPLITS seulement"
        self.history_calls += 1
        lignes = [
            {"Date": d.isoformat(), "Close": c} for d, c in sorted(self.closes.items())
        ]
        if self.porte_la_colonne_des_splits:
            for ligne in lignes:
                jour = date.fromisoformat(ligne["Date"])
                ligne["Stock Splits"] = float(self.splits.get(jour, 0.0))
        return lignes

    async def get_info(self, symbol: str) -> dict[str, Any]:
        return {"currency": self.currency, "exchangeTimezoneName": self.tz_name}


class FakeEcb:
    """Fixing EUR/USD : un taux unique, ou rien du tout."""

    def __init__(self, usd_per_eur: float | None = 1.25) -> None:
        self.usd_per_eur = usd_per_eur

    async def get_eurusd_reference_rates(self, start: date, end: date) -> dict[str, float] | None:
        if self.usd_per_eur is None:
            return None
        return {start.isoformat(): self.usd_per_eur}


SESSIONS = {
    date(2026, 10, 19): 100.0,
    date(2026, 10, 20): 110.0,
    date(2026, 10, 21): 121.0,
}


async def _fresh_db() -> Any:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def _add_proposal(
    factory: Any,
    *,
    recorded_at: datetime,
    action: str = "BUY",
    symbol: str = "MPWR",
    role: str = "FO",
    conviction: float = 4.0,
    horizon_days: int = 180,
    notional_eur: float = 1000.0,
    with_position: bool = True,
) -> int:
    async with factory() as session:
        result = await session.execute(
            insert(FundProposal).values(
                recorded_at=recorded_at,
                symbol=symbol,
                role=role,
                action=action,
                conviction=conviction,
                horizon_days=horizon_days,
                notional_eur=notional_eur,
                thesis="thèse",
            )
        )
        proposal_id = result.inserted_primary_key[0]
        if with_position:
            await session.execute(
                insert(FundPosition).values(
                    proposal_id=proposal_id,
                    symbol=symbol,
                    quote_symbol=symbol,
                    pending_reason=PENDING_REASON_NO_SESSION_YET,
                )
            )
        await session.commit()
    return proposal_id


async def _positions(factory: Any) -> list[dict[str, Any]]:
    async with factory() as session:
        rows = (
            await session.execute(select(FundPosition).order_by(FundPosition.id))
        ).scalars().all()
    return [r.to_dict() for r in rows]


async def _valuations(factory: Any) -> list[dict[str, Any]]:
    async with factory() as session:
        rows = (
            await session.execute(select(FundValuation).order_by(FundValuation.id))
        ).scalars().all()
    return [r.to_dict() for r in rows]


# --- L'entrée ---------------------------------------------------------------


def test_une_proposition_du_matin_entre_a_la_cloture_DU_JOUR():
    """Et la quantité se déduit du notionnel converti au fixing de la séance."""

    async def scenario() -> tuple[list[dict], list[dict]]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC))
            service = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await service.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
            return await _positions(factory), await _valuations(factory)
        finally:
            await engine.dispose()

    positions, valuations = run(scenario())
    position = positions[0]
    assert position["entry_date"] == "2026-10-20"
    assert position["entry_price"] == 110.0
    assert position["currency"] == "USD"
    # 1 USD vaut 0,8 € quand 1 EUR vaut 1,25 USD.
    assert position["entry_fx_rate_to_eur"] == pytest.approx(0.8)
    assert position["entry_fx_source"] == "ecb_reference_rate"
    assert position["quantity"] == pytest.approx(1000.0 / (110.0 * 0.8))
    assert position["pending_reason"] is None
    # La séance d'entrée porte sa propre valorisation : sans elle, le premier
    # rendement du livre couvrirait deux séances.
    assert [v["session_date"] for v in valuations] == ["2026-10-20"]
    assert valuations[0]["value_eur"] == pytest.approx(1000.0)
    assert valuations[0]["pnl_eur"] == pytest.approx(0.0)


def test_une_proposition_du_soir_entre_a_la_seance_SUIVANTE():
    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            # 21:00 UTC = 17:00 à New York, après la clôture.
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 21, 0, tzinfo=UTC))
            service = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await service.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    assert run(scenario())[0]["entry_date"] == "2026-10-21"


def test_un_prix_d_entree_deja_pose_n_est_JAMAIS_reecrit():
    """Le cœur de la garantie : deux passages ne révisent pas une entrée.

    La garde est dans la requête (`WHERE entry_price IS NULL`), pas dans une
    relecture préalable qui laisserait une fenêtre entre les deux. Ici le
    second soir sert une clôture DIFFÉRENTE pour la même séance — le cas est
    réel, une clôture déjà servie peut être révisée chez la source (−0,44 %
    mesuré sur le portefeuille du 2026-09-16).
    """

    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC))
            first = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await first.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
            revised = dict(SESSIONS)
            revised[date(2026, 10, 20)] = 999.0
            second = FundBookService(factory, FakeYF(revised), FakeEcb(1.25))
            await second.run_evening(now=datetime(2026, 10, 20, 23, 35, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    assert run(scenario())[0]["entry_price"] == 110.0


def test_une_devise_hors_du_livre_laisse_la_ligne_EN_ATTENTE_avec_sa_raison():
    """Le yen n'entre pas, et la proposition reste au journal.

    Le dépôt n'a qu'un seul chemin de change : accepter une devise de plus
    appliquerait le taux du dollar, en silence, à une monnaie qui n'est pas le
    dollar. La limite est nommée (`fx_unsupported_currency`), pas masquée.
    """

    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 10, 20, 1, 0, tzinfo=UTC), symbol="6525.T"
            )
            service = FundBookService(
                factory, FakeYF(SESSIONS, currency="JPY", tz_name="Asia/Tokyo"), FakeEcb(1.25)
            )
            await service.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    position = run(scenario())[0]
    assert position["entry_price"] is None
    assert position["pending_reason"] == PENDING_REASON_FX_UNSUPPORTED


def test_une_proposition_sans_seance_posterieure_ATTEND():
    """Vendredi soir, aucune séance servie après : rien n'est posé.

    `null` et pas la dernière clôture connue : une entrée datée AVANT sa propre
    proposition est exactement la connaissance du futur que ce lot interdit.
    """

    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 21, 21, 0, tzinfo=UTC))
            service = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await service.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    position = run(scenario())[0]
    assert position["entry_price"] is None
    assert position["pending_reason"] == PENDING_REASON_NO_SESSION_YET


def test_un_fixing_absent_n_invente_AUCUN_taux():
    """Pas de taux ce jour-là ⇒ pas d'entrée. Aucun report de la veille.

    Un euro converti au taux d'un autre jour est un chiffre faux qui ressemble
    à un chiffre juste — même contrat que les trous du short interest FINRA et
    du mercredi incomplet de la liquidité nette.
    """

    async def scenario() -> tuple[dict, dict, dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC))
            muette = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(None))
            report = await muette.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
            en_attente = (await _positions(factory))[0]
            revenue = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await revenue.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
            return report, en_attente, (await _positions(factory))[0]
        finally:
            await engine.dispose()

    report, en_attente, ensuite = run(scenario())
    assert en_attente["entry_price"] is None
    # D240 : le dollar EST une devise du livre. Un taux non lu n'est pas la
    # limite assumée du yen, et les deux ne portent pas la même raison.
    assert en_attente["pending_reason"] == PENDING_REASON_FX_RATE_UNAVAILABLE
    assert report["pending_reasons"] == {PENDING_REASON_FX_RATE_UNAVAILABLE: 1}
    # La BCE revenue, l'entrée se pose à SA séance, et la raison s'efface.
    assert ensuite["entry_date"] == "2026-10-20"
    assert ensuite["pending_reason"] is None


def test_une_ligne_en_EUROS_ne_demande_aucun_taux():
    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC), symbol="AIXA"
            )
            service = FundBookService(
                factory,
                FakeYF(SESSIONS, currency="EUR", tz_name="Europe/Berlin"),
                FakeEcb(None),  # aucun taux disponible : la ligne n'en a pas besoin
            )
            await service.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    position = run(scenario())[0]
    assert position["entry_fx_rate_to_eur"] == 1.0
    assert position["entry_fx_source"] == "eur_native"
    assert position["quantity"] == pytest.approx(1000.0 / 110.0)


def test_une_execution_EN_SEANCE_ne_gele_pas_une_bougie_PARTIELLE():
    """Le défaut que le job du soir n'aurait jamais révélé.

    yfinance sert une barre pour la séance en cours, qui grossit à chaque
    requête. Ici le script est lancé à 14:00 UTC le 21 — 10:00 à New York, la
    séance tourne encore — et la série porte déjà une « clôture » du 21. Sans
    borne à la dernière séance close, l'entrée aurait été gelée sur ce chiffre
    mouvant, définitivement, et rien dans la ligne écrite ne l'aurait dit.

    La bonne réponse est l'attente : la clôture du 21 n'a pas eu lieu.
    """

    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 21, 0, tzinfo=UTC))
            service = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await service.run_evening(now=datetime(2026, 10, 21, 14, 0, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    position = run(scenario())[0]
    assert position["entry_price"] is None
    assert position["pending_reason"] == PENDING_REASON_NO_SESSION_YET


# --- La sortie --------------------------------------------------------------


def test_une_sortie_se_pose_a_la_premiere_cloture_APRES_la_proposition_EXIT():
    """Et le rendement réalisé se lit sur les deux prix gelés.

    Une sortie datée de la clôture qui PRÉCÈDE l'ordre vendrait au prix
    d'hier, c'est-à-dire avec la connaissance de la séance qui a motivé la
    vente.
    """

    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 19, 13, 0, tzinfo=UTC))
            exit_id = await _add_proposal(
                factory,
                recorded_at=datetime(2026, 10, 20, 21, 0, tzinfo=UTC),
                action="EXIT",
                with_position=False,
            )
            async with factory() as session:
                position = (
                    await session.execute(select(FundPosition))
                ).scalar_one()
                position.exit_proposal_id = exit_id
                session.add(position)
                await session.commit()
            service = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await service.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    position = run(scenario())[0]
    assert position["entry_date"] == "2026-10-19"
    assert position["exit_date"] == "2026-10-21"
    assert position["exit_price"] == 121.0


# --- La valorisation --------------------------------------------------------


def test_deux_passages_le_meme_soir_n_ecrivent_QU_UNE_valorisation():
    """L'idempotence vient de la contrainte d'unicité, pas d'un drapeau."""

    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 19, 13, 0, tzinfo=UTC))
            service = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await service.run_evening(now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC))
            await service.run_evening(now=datetime(2026, 10, 20, 23, 45, tzinfo=UTC))
            return await _valuations(factory)
        finally:
            await engine.dispose()

    valuations = run(scenario())
    assert [v["session_date"] for v in valuations] == ["2026-10-19", "2026-10-20"]


def test_une_seance_sans_cloture_pour_ce_titre_n_est_PAS_valorisee():
    """Aucun report de la veille : la séance est écartée, pas comblée.

    Ici le 21 n'a pas de clôture pour cette ligne. Le livre n'écrit rien ce
    soir-là, et c'est la série de rendements qui portera le trou dans
    `sessions_skipped` — jamais une valeur recopiée.
    """

    async def scenario() -> tuple[dict, list[dict]]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 19, 13, 0, tzinfo=UTC))
            partielle = {d: c for d, c in SESSIONS.items() if d != date(2026, 10, 21)}
            service = FundBookService(factory, FakeYF(partielle), FakeEcb(1.25))
            report = await service.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
            return report, await _valuations(factory)
        finally:
            await engine.dispose()

    report, valuations = run(scenario())
    assert report["valuations_written"] == 1  # le 19, séance d'entrée
    assert [v["session_date"] for v in valuations] == ["2026-10-19"]
    # Et la ligne non valorisée est COMPTÉE : le trou se voit dans le
    # compte-rendu du job, en plus de `sessions_skipped` côté scorecard.
    assert report["positions_unvalued"] == 1


def test_une_ligne_soldee_n_est_plus_valorisee_apres_sa_sortie():
    """Et les trous d'une séance passée ne sont JAMAIS comblés après coup.

    Seule la séance d'ENTRÉE est rattrapée, et pour une raison précise : son
    prix vient de la même lecture de la série que le prix d'entrée gelé juste
    avant, donc les deux sont cohérents par construction. Rattraper une autre
    séance manquante utiliserait la lecture de CE SOIR pour une clôture
    ancienne — qui a pu être révisée — et réécrirait l'histoire du livre. Un
    trou reste un trou, visible dans `sessions_skipped`.
    """
    async def scenario() -> list[dict]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(factory, recorded_at=datetime(2026, 10, 19, 13, 0, tzinfo=UTC))
            async with factory() as session:
                position = (await session.execute(select(FundPosition))).scalar_one()
                position.entry_date = date(2026, 10, 19)
                position.entry_price = 100.0
                position.entry_fx_rate_to_eur = 0.8
                position.quantity = 12.5
                # Écrit dans le MÊME `UPDATE` que les quatre champs ci-dessus
                # par `_resolve_entry`, donc jamais absent d'une entrée posée.
                # Il date la BASE de `quantity` (D239) : sans lui, le facteur
                # de division est inconnu et la ligne n'est pas valorisée.
                position.entry_resolved_at = datetime(2026, 10, 19, 23, 30, tzinfo=UTC)
                position.currency = "USD"
                position.exit_date = date(2026, 10, 20)
                position.exit_price = 110.0
                position.exit_fx_rate_to_eur = 0.8
                session.add(position)
                await session.commit()
            service = FundBookService(factory, FakeYF(SESSIONS), FakeEcb(1.25))
            await service.run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
            return await _valuations(factory)
        finally:
            await engine.dispose()

    valuations = run(scenario())
    # La séance d'entrée est rattrapée, celle de la sortie non (le job de ce
    # soir-là l'aurait écrite), et rien n'est écrit pour le 21 : la ligne
    # n'était plus exposée.
    assert [v["session_date"] for v in valuations] == ["2026-10-19"]


# --- Le piège du fuseau naïf ------------------------------------------------


def test_un_horodatage_naif_de_SQLite_est_lu_en_UTC_et_pas_en_heure_locale():
    """Le piège qui aurait fait passer la règle en test et lever en production.

    Postgres rend un `timestamptz` conscient de son fuseau ; SQLite rend
    `CURRENT_TIMESTAMP` naïf, bien que ce soit de l'UTC. Sans normalisation,
    `entry_session` lèverait sur le moteur de test et pas sur celui de
    production — ou l'inverse, selon le fuseau de la machine.
    """
    naif = datetime(2026, 10, 20, 13, 0)
    assert as_utc(naif) == datetime(2026, 10, 20, 13, 0, tzinfo=UTC)
    deja = datetime(2026, 10, 20, 13, 0, tzinfo=UTC)
    assert as_utc(deja) is deja


def test_le_defaut_SERVEUR_fait_vraiment_son_travail_sur_ce_moteur():
    """Et l'horodatage obtenu suffit à la règle d'entrée.

    Le test précédent vérifie la normalisation ; celui-ci vérifie qu'il y a
    bien quelque chose à normaliser — une colonne sans défaut serveur
    laisserait `recorded_at` à `NULL` et la ligne serait rejetée par la
    contrainte, pas silencieusement datée.
    """

    async def scenario() -> Any:
        engine, factory = await _fresh_db()
        try:
            async with factory() as session:
                await session.execute(
                    insert(FundProposal).values(
                        symbol="MPWR", role="FO", action="BUY", conviction=4.0,
                        horizon_days=90, notional_eur=1000.0, thesis="t",
                    )
                )
                await session.commit()
            proposals, _, _ = await read_rows(factory)
            return proposals[0]["recorded_at"]
        finally:
            await engine.dispose()

    recorded_at = run(scenario())
    assert recorded_at is not None
    assert as_utc(datetime.fromisoformat(recorded_at)).tzinfo is not None


# --- Les payloads servis ----------------------------------------------------


def test_la_lecture_LEVE_quand_la_base_est_muette_au_lieu_de_rendre_un_livre_vide():
    """« Le livre est vide » et « je n'ai pas pu l'ouvrir » sont deux faits."""
    with pytest.raises(RuntimeError):
        run(read_rows(None))


def test_le_journal_dit_qu_il_n_a_ni_route_ni_outil_d_ecriture():
    """Un consommateur doit pouvoir le CONSTATER sans lire le dépôt."""
    chemin = build_journal_payload([])["write_path"]
    assert chemin["mcp_write_tool"] is None
    assert chemin["http_write_route"] is None
    assert chemin["timestamp_source"] == "database_server_clock"
    assert chemin["append_only"] is True


def test_le_journal_dit_ce_qu_il_CACHE_quand_il_tronque():
    proposals = [
        {"id": i, "recorded_at": f"2026-10-{i:02d}T12:00:00+00:00", "role": "FO",
         "symbol": "X", "action": "BUY"}
        for i in range(1, 6)
    ]
    payload = build_journal_payload(proposals, limit=2)
    assert payload["window"] == {
        "rows_available": 5,
        "rows_served": 2,
        "truncated": True,
        "role": None,
        "symbol": None,
    }
    # Du plus récent au plus ancien : un journal se lit par le haut.
    assert [p["id"] for p in payload["proposals"]] == [5, 4]


def test_le_livre_compte_les_lignes_NON_VALORISEES_a_cote_de_son_total():
    """Sans ce compteur, un total sur deux lignes de trois se lit comme complet."""
    proposals = [
        {"id": 1, "role": "FO", "notional_eur": 1000.0, "recorded_at": "x"},
        {"id": 2, "role": "FO", "notional_eur": 1000.0, "recorded_at": "x"},
    ]
    positions = [
        {"id": 1, "proposal_id": 1, "symbol": "A", "quote_symbol": "A", "currency": "USD",
         "entry_date": "2026-10-20", "entry_price": 100.0, "quantity": 10.0,
         "exit_date": None, "exit_price": None},
        {"id": 2, "proposal_id": 2, "symbol": "B", "quote_symbol": "B", "currency": "USD",
         "entry_date": "2026-10-20", "entry_price": 50.0, "quantity": 20.0,
         "exit_date": None, "exit_price": None},
    ]
    valuations = [
        {"position_id": 1, "session_date": "2026-10-21", "value_eur": 1100.0,
         "cost_eur": 1000.0, "pnl_eur": 100.0},
    ]
    totals = build_book_payload(proposals, positions, valuations)["totals"]
    assert totals["open"] == 2
    assert totals["unpriced_lines"] == 1
    assert totals["value_eur"] == pytest.approx(1100.0)


def test_les_rendements_de_la_reference_sont_des_rendements_de_PRIX():
    rows = [
        {"Date": "2026-10-19", "Close": 100.0},
        {"Date": "2026-10-20", "Close": 101.0},
        {"Date": "2026-10-21", "Close": 99.0},
    ]
    returns = benchmark_price_returns(rows, date(2026, 10, 21), _FX_FIXE)
    assert returns[date(2026, 10, 20)] == pytest.approx(0.01)
    assert returns[date(2026, 10, 21)] == pytest.approx(99.0 / 101.0 - 1.0)
    # Bornée : une clôture postérieure à la date de référence n'entre pas.
    assert benchmark_price_returns(rows, date(2026, 10, 20), _FX_FIXE) == {
        date(2026, 10, 20): pytest.approx(0.01)
    }


#: Un taux constant : le change ne bouge pas, le rendement en euros est celui
#: de la cotation.
_FX_FIXE = {date(2026, 10, 19): 1.10}


def test_D81_la_reference_est_convertie_en_EUR_comme_le_livre():
    """Le livre est en euros : un indice plat en dollars quand l'euro monte BAISSE."""
    rows = [
        {"Date": "2026-10-19", "Close": 100.0},
        {"Date": "2026-10-20", "Close": 100.0},
    ]
    fx = {date(2026, 10, 19): 1.00, date(2026, 10, 20): 1.25}  # USD pour 1 EUR
    returns = benchmark_price_returns(rows, date(2026, 10, 20), fx)
    assert returns == {date(2026, 10, 20): pytest.approx(-0.20)}


def test_D81_sans_taux_la_reference_est_ABSENTE_et_jamais_lue_en_dollars():
    rows = [
        {"Date": "2026-10-19", "Close": 100.0},
        {"Date": "2026-10-20", "Close": 101.0},
    ]
    assert benchmark_price_returns(rows, date(2026, 10, 20), {}) == {}


@pytest.mark.parametrize("taux", [{"2026-10-19": 1.00, "2026-10-20": 1.25}, None])
def test_D81_la_route_du_scorecard_demande_le_change_a_la_BCE(monkeypatch, taux):
    from types import SimpleNamespace

    from app.routes import fund

    async def lignes(_factory):
        return [], [], []

    recu: dict = {}

    def espion(proposals, positions, valuations, benchmark_returns, *, as_of):
        recu["returns"] = benchmark_returns
        return {}

    class Yahoo:
        async def get_history(self, *args, **kwargs):
            return [{"Date": "2026-10-19", "Close": 100.0},
                    {"Date": "2026-10-20", "Close": 100.0}]

    class Bce:
        async def get_eurusd_reference_rates(self, start, end):
            assert start < date(2026, 10, 19)  # une marge avant la première séance
            return taux

    monkeypatch.setattr(fund, "read_rows", lignes)
    monkeypatch.setattr(fund, "build_scorecard_payload", espion)
    state = SimpleNamespace(yfinance=Yahoo(), ecb=Bce())
    payload = run(fund.get_fund_scorecard(SimpleNamespace(app=SimpleNamespace(state=state))))

    assert payload["data"]["benchmark_available"] is bool(taux)
    assert recu["returns"] == (
        {date(2026, 10, 20): pytest.approx(-0.20)} if taux else {}
    )


# --- Aucune surface d'écriture ----------------------------------------------


def test_AUCUNE_route_d_ecriture_n_existe_sous_le_prefixe_du_fonds():
    """Le verrou structurel du lot, côté HTTP.

    La clé partagée part en clair dans le bundle du SPA : une route d'écriture
    derrière elle rendrait falsifiable, par quiconque ouvre les devtools, le
    journal qui sert précisément à juger ceux qui l'écrivent.
    """
    from app.routes.fund import router

    for route in router.routes:
        methods = getattr(route, "methods", set()) or set()
        assert methods <= {"GET", "HEAD", "OPTIONS"}, (
            f"{getattr(route, 'path', route)} accepte {methods}"
        )


def test_AUCUN_outil_MCP_du_fonds_n_evoque_une_ecriture():
    """Et le verrou côté MCP : quatre outils, tous en lecture.

    C'est l'ABSENCE d'outil, et non un contrôle d'accès, qui empêche un modèle
    de récrire son propre historique. Un outil nommé `record_*`, `set_*` ou
    `add_*` casserait ce test — c'est le but.

    Le quatrième, `fund_committee` (lot 11c-2c-2), a été ajouté à la liste
    PARCE QU'il relaie une route GET et rien d'autre : le comité s'inscrit
    par `scripts.record_claim` et se fige par `scripts.resolve_claims`, deux
    scripts locaux, et aucune route d'écriture n'existe pour lui
    (`test_aucune_route_d_ecriture_sur_le_comite`).

    Le sixième, `fund_committee_ranking` (lot 11c-3c-1c), pour la même raison :
    il relaie `GET /committee/ranking`, qui ne fait que LIRE les verdicts figés
    et les tirages ; un tirage s'inscrit par `scripts.record_draw`, en local.
    """
    from app.mcp_server import build_server

    tools = run(build_server().list_tools())
    fund = [t.name for t in tools if t.name.startswith("fund")]
    assert fund == ["fund_proposals", "fund_book", "fund_scorecard", "fund_committee",
                    "fund_committee_scores", "fund_committee_ranking"]
    interdits = ("record", "set_", "add_", "create", "write", "delete", "update")
    for name in fund:
        assert not any(mot in name for mot in interdits), name
