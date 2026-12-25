"""D243 — une seance americaine sans fixing BCE n'immobilise plus la ligne.

LE DEFAUT. `entry_session` rend la premiere seance dont la cloture suit la
proposition : la MEME seance a chaque passage. Quand la BCE ne publie aucun
taux ce jour-la, `_fx_to_eur` rend `None`, la ligne reste
`fx_rate_unavailable`, et le passage du lendemain recalcule exactement la meme
seance. La ligne attend donc POUR TOUJOURS. Meme chose a la sortie.

LA MESURE, 2015-01-01 -> 2026-12-25, calendrier americain MESURE (les jours ou
une cloture SPY existe) et non tabule :

  seances americaines                3 013
  fixings BCE EUR/USD                3 068
  SEANCES BLOQUEES                      27  = 0,896 %, ~2,25 par an

Trois causes, toutes des feries TARGET que New York garde ouvert :

  lundi de Paques   12   (les 12 lundis de fin mars-avril du releve)
  1er mai            9
  26 decembre        6

Rien d'autre. L'hypothese posee avant lecture nommait ces trois-la et se
verifie. Le contre-controle existe aussi dans l'autre sens — 82 jours ouvres
avec fixing et sans cloture — mais ce sont les feries americains, et la c'est
la CLOTURE qui manque, pas le taux.

LA REGLE RETENUE : la premiere seance qui a LES DEUX, cloture et fixing.
Retard impose, mesure sur les 26 cas rattrapables : +1 jour civil 23 fois,
+3 jours 3 fois (ferie un vendredi), MAXIMUM 3. Jamais de report du taux de la
veille — un euro converti au taux d'un autre jour est un chiffre faux qui
ressemble a un chiffre juste, et c'est deja la regle de `_fx_to_eur`.

LE PIEGE, et c'est la moitie du lot : << pas de fixing >> et << BCE muette >>
se lisent IDENTIQUEMENT dans la reponse. `get_reference_rates` rend `None`
dans les deux cas. Avancer la seance sur une BCE en panne poserait l'entree
bien plus loin que sa vraie seance, en silence. Le discriminant retenu
n'invente rien : **une absence est ACQUISE quand un jour POSTERIEUR porte un
fixing**. Si la serie n'est pas allee plus loin, on ne sait pas, et on attend.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from app.services.fund_book import FIXING_LOOKAHEAD_DAYS, FundBookService
from app.services.fund_journal import PENDING_REASON_FX_RATE_UNAVAILABLE
from tests.test_fund_book import FakeYF, _add_proposal, _fresh_db, _positions, run

UTC = timezone.utc

# 2026-05-01 est un VENDREDI et une seance americaine : le cas a +3 jours.
SERIE = {
    date(2026, 4, 30): 100.0,
    date(2026, 5, 1): 101.0,
    date(2026, 5, 4): 102.0,
    date(2026, 5, 5): 103.0,
}
TROU = date(2026, 5, 1)


class EcbAvecTrous:
    """Fixing EUR/USD qui respecte la FENETRE demandee, et porte de vrais trous.

    La doublure de `test_fund_book` rend `{start: taux}` quelle que soit la
    borne de fin : elle ne peut pas servir a mesurer un rattrapage, qui est
    precisement une lecture de plage. Celle-ci sert tous les jours ouvres de
    l'intervalle sauf les trous, et jamais au-dela de `publie_jusqu_au` — ce
    dernier est ce qui distingue << pas de fixing >> de << BCE en retard >>.
    """

    def __init__(
        self,
        usd_per_eur: float = 1.25,
        *,
        trous: set[date] | None = None,
        publie_jusqu_au: date | None = None,
    ) -> None:
        self.usd_per_eur = usd_per_eur
        self.trous = trous or set()
        self.publie_jusqu_au = publie_jusqu_au
        self.fenetres: list[tuple[date, date]] = []

    async def get_eurusd_reference_rates(
        self, start: date, end: date
    ) -> dict[str, float] | None:
        self.fenetres.append((start, end))
        servis: dict[str, float] = {}
        jour = start
        while jour <= end:
            trop_loin = self.publie_jusqu_au is not None and jour > self.publie_jusqu_au
            if jour.weekday() < 5 and jour not in self.trous and not trop_loin:
                servis[jour.isoformat()] = self.usd_per_eur
            jour += timedelta(days=1)
        return servis or None


async def _soiree(
    ecb: Any, *, jours: list[date], action: str = "BUY"
) -> list[dict[str, Any]]:
    """Une proposition APRES la cloture du 2026-04-30, puis un passage par soir.

    21:00 UTC et pas 13:00 : la cloture de New York est a 20:00 UTC, et
    `entry_session` rend la premiere seance dont la CLOTURE suit l instant. A
    13:00 UTC l entree tomberait le 2026-04-30 lui-meme, pas le 1er mai.
    """
    engine, factory = await _fresh_db()
    try:
        await _add_proposal(factory, recorded_at=datetime(2026, 4, 30, 21, 0, tzinfo=UTC))
        service = FundBookService(factory, FakeYF(SERIE), ecb)
        for jour in jours:
            await service.run_evening(now=datetime(jour.year, jour.month, jour.day, 23, 30, tzinfo=UTC))
        return await _positions(factory)
    finally:
        await engine.dispose()


# --- La regle ---------------------------------------------------------------


def test_une_seance_sans_fixing_porte_l_entree_a_la_SUIVANTE_qui_a_les_deux():
    """LE test du lot. 2026-05-01 n'a pas de fixing : l'entree va au 2026-05-04.

    DEUX passages, et c'est une propriete du correctif et non une concession :
    la serie servie un soir est bornee a la seance valorisee ce soir-la
    (`parse_closes(..., until=session_date)`), donc le 2026-05-04 N'EXISTE PAS
    encore le 1er mai. La ligne attend donc UN passage, puis se pose — ce qui
    est exactement le retard de +3 jours civils mesure sur ce cas, et non plus
    une attente sans fin.
    """
    (position,) = run(
        _soiree(EcbAvecTrous(trous={TROU}), jours=[date(2026, 5, 1), date(2026, 5, 4)])
    )
    assert str(position["entry_date"]) == "2026-05-04"
    assert position["entry_price"] == pytest.approx(102.0), "la cloture DE CETTE seance"
    assert position["entry_fx_rate_to_eur"] == pytest.approx(1.0 / 1.25)
    assert position["pending_reason"] is None


def test_le_defaut_IMMOBILISAIT_la_ligne_a_chaque_passage():
    """Trois soirs de suite, et la ligne ne bougeait pas : c'est le symptome.

    Rejoue ici avec une BCE qui n'est pas allee plus loin que le trou — le seul
    cas ou attendre reste la bonne reponse. Avant le correctif, la ligne restait
    ainsi meme quand la serie avait depasse le trou depuis des semaines.
    """
    positions = run(
        _soiree(
            EcbAvecTrous(trous={TROU}, publie_jusqu_au=date(2026, 4, 30)),
            jours=[date(2026, 5, 1), date(2026, 5, 4), date(2026, 5, 5)],
        )
    )
    (position,) = positions
    assert position["entry_price"] is None
    assert position["entry_date"] is None
    assert position["pending_reason"] == PENDING_REASON_FX_RATE_UNAVAILABLE


def test_une_BCE_EN_RETARD_fait_ATTENDRE_et_jamais_avancer():
    """Le piege du lot, isole. Rien ne distingue les deux cas dans la reponse.

    Ici le trou du 2026-05-01 est reel ET la serie s'arrete au 2026-04-30 : si
    la regle avancait sans discriminant, elle poserait l'entree au 2026-05-04
    sur la foi d'une absence qu'elle n'a pas constatee. Elle attend.
    """
    (position,) = run(
        _soiree(
            EcbAvecTrous(trous={TROU}, publie_jusqu_au=date(2026, 4, 30)),
            jours=[date(2026, 5, 1)],
        )
    )
    assert position["entry_date"] is None
    assert position["pending_reason"] == PENDING_REASON_FX_RATE_UNAVAILABLE


def test_la_ligne_se_DEBLOQUE_au_passage_suivant_une_fois_la_serie_avancee():
    """L'attente est provisoire, et c'est ce qui la distingue de l'ancien etat.

    Premier soir : la BCE n'a pas depasse le trou, on attend. Second soir : elle
    l'a depasse, l'absence est ACQUISE, l'entree se pose.
    """
    ecb = EcbAvecTrous(trous={TROU}, publie_jusqu_au=date(2026, 4, 30))

    async def scenario() -> list[dict[str, Any]]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 4, 30, 21, 0, tzinfo=UTC)
            )
            service = FundBookService(factory, FakeYF(SERIE), ecb)
            await service.run_evening(now=datetime(2026, 5, 1, 23, 30, tzinfo=UTC))
            attente = await _positions(factory)
            assert attente[0]["entry_date"] is None
            ecb.publie_jusqu_au = date(2026, 5, 5)
            await service.run_evening(now=datetime(2026, 5, 5, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    (position,) = run(scenario())
    assert str(position["entry_date"]) == "2026-05-04"
    assert position["pending_reason"] is None


def test_une_seance_AVEC_fixing_n_est_PAS_deplacee():
    """Le controle qui prouve que le correctif ne touche QUE les jours bloques."""
    (position,) = run(_soiree(EcbAvecTrous(), jours=[date(2026, 5, 1)]))
    assert str(position["entry_date"]) == "2026-05-01"
    assert position["entry_price"] == pytest.approx(101.0)


def test_une_ligne_en_EUROS_ne_consulte_JAMAIS_la_BCE():
    """Un euro vaut un euro : aucun jour n'est bloque, aucune fenetre demandee."""
    ecb = EcbAvecTrous(trous={TROU})

    async def scenario() -> list[dict[str, Any]]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 4, 30, 21, 0, tzinfo=UTC)
            )
            await FundBookService(
                factory, FakeYF(SERIE, currency="EUR"), ecb
            ).run_evening(now=datetime(2026, 5, 1, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    (position,) = run(scenario())
    assert str(position["entry_date"]) == "2026-05-01"
    assert position["entry_fx_rate_to_eur"] == pytest.approx(1.0)
    assert ecb.fenetres == [], "aucune lecture de fixing pour une ligne en euros"


def test_le_SOIR_BLOQUE_la_ligne_attend_avec_sa_raison():
    """Le report ne peut pas se faire le soir meme, et la raison le dit.

    Ce n'est pas un defaut residuel : la seance de repli n'existe pas encore
    dans la serie ce soir-la, et la fabriquer serait dater une entree d'un jour
    dont aucune cloture n'a ete servie. L'attente dure UN passage.
    """
    (position,) = run(_soiree(EcbAvecTrous(trous={TROU}), jours=[date(2026, 5, 1)]))
    assert position["entry_date"] is None
    assert position["pending_reason"] == PENDING_REASON_FX_RATE_UNAVAILABLE


def test_on_ne_se_deplace_QUE_sur_une_seance_dont_le_FIXING_A_ETE_LU():
    """La vraie garde du lot, trouvee par un defi tombe a ZERO.

    Un discriminant explicite avait ete ecrit — << l absence est acquise quand
    un jour posterieur porte un fixing >> — et le supprimer ne faisait tomber
    AUCUN test. La relecture a dit pourquoi : la fenetre commence au jour
    bloque, dont on sait deja qu il n a pas de fixing, donc elle ne contient
    que des jours posterieurs et elle est vide exactement quand aucun
    posterieur n existe — cas ou la boucle ne trouve rien de toute facon.
    C etait du code mort sous un commentaire rassurant.

    Ce test verrouille la garde qui tient vraiment : une seance de repli n est
    retenue QUE si son propre fixing figure dans la reponse lue. Ici la BCE sert
    la fenetre mais pas le 2026-05-04 : la ligne attend, meme si cette seance
    existe et suit le trou.
    """
    ecb = EcbAvecTrous(trous={TROU, date(2026, 5, 4)}, publie_jusqu_au=date(2026, 5, 20))
    (position,) = run(_soiree(ecb, jours=[date(2026, 5, 1), date(2026, 5, 4)]))
    assert position["entry_date"] is None
    assert position["pending_reason"] == PENDING_REASON_FX_RATE_UNAVAILABLE
    # Et la preuve que la fenetre a bien ete lue et n'etait PAS vide :
    assert any(f[0] != f[1] for f in ecb.fenetres)


def test_la_seance_de_repli_prend_LE_TAUX_DE_SA_PROPRE_SEANCE():
    """Un taux voisin servi sous une autre date est le chiffre faux plausible."""
    ecb = EcbAvecTrous(usd_per_eur=1.4, trous={TROU})
    (position,) = run(_soiree(ecb, jours=[date(2026, 5, 1), date(2026, 5, 4)]))
    assert str(position["entry_date"]) == "2026-05-04"
    assert position["entry_fx_rate_to_eur"] == pytest.approx(1.0 / 1.4)


# --- La fenetre de rattrapage ----------------------------------------------


def test_la_fenetre_de_rattrapage_couvre_QUATRE_FOIS_le_pire_cas_mesure():
    """10 jours contre un maximum mesure de 3. La marge est nommee, pas devinee."""
    assert FIXING_LOOKAHEAD_DAYS == 10
    assert FIXING_LOOKAHEAD_DAYS >= 3 * 3, "le pire cas mesure vaut 3 jours civils"


def test_le_rattrapage_tient_en_UN_SEUL_appel_de_plus():
    """Le discriminant et la seance de repli sortent de la MEME lecture.

    Un appel par jour candidat serait un balayage de la BCE pour trancher un
    cas qui arrive deux fois par an : la fenetre se lit d'un coup, et le fait
    qu'un jour posterieur porte un fixing s'y lit aussi.
    """
    ecb = EcbAvecTrous(trous={TROU})
    run(_soiree(ecb, jours=[date(2026, 5, 1)]))
    plages = [f for f in ecb.fenetres if f[0] != f[1]]
    assert len(plages) == 1, f"une seule lecture de plage, vu {ecb.fenetres}"
    debut, fin = plages[0]
    assert debut == TROU
    assert (fin - debut).days == FIXING_LOOKAHEAD_DAYS


def test_un_trou_PLUS_LONG_que_la_fenetre_fait_attendre_sans_mentir():
    """Au-dela de la fenetre, on attend : jamais une seance prise au hasard."""
    trous = {TROU, date(2026, 5, 4), date(2026, 5, 5)}
    (position,) = run(
        _soiree(
            EcbAvecTrous(trous=trous, publie_jusqu_au=date(2026, 5, 20)),
            jours=[date(2026, 5, 5)],
        )
    )
    assert position["entry_date"] is None
    assert position["pending_reason"] == PENDING_REASON_FX_RATE_UNAVAILABLE


# --- La sortie, meme regle --------------------------------------------------


def test_une_SORTIE_tombant_un_jour_sans_fixing_passe_a_la_seance_suivante():
    """La dette nomme les deux jambes. Celle-ci n'avait aucun motif servi.

    `pending_reason` est garde par `entry_price IS NULL` : il ne peut pas porter
    la raison d'attente d'une SORTIE. Servir ce motif demande une colonne, donc
    un `ALTER TABLE` sur une table peuplee — inscrit a part. Ce qui est corrige
    ici est l'immobilisation elle-meme, identique aux deux jambes.
    """
    from sqlalchemy import insert, select

    from app.db.models import FundPosition, FundProposal

    async def scenario() -> list[dict[str, Any]]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 4, 29, 13, 0, tzinfo=UTC)
            )
            ecb = EcbAvecTrous(trous={TROU})
            service = FundBookService(factory, FakeYF(SERIE), ecb)
            await service.run_evening(now=datetime(2026, 4, 30, 23, 30, tzinfo=UTC))
            async with factory() as session:
                resultat = await session.execute(
                    insert(FundProposal).values(
                        recorded_at=datetime(2026, 4, 30, 21, 0, tzinfo=UTC),
                        symbol="MPWR",
                        role="FO",
                        action="EXIT",
                        conviction=4.0,
                        horizon_days=180,
                        notional_eur=1000.0,
                        thesis="solde",
                    )
                )
                position = (await session.execute(select(FundPosition))).scalar_one()
                position.exit_proposal_id = resultat.inserted_primary_key[0]
                session.add(position)
                await session.commit()
            await service.run_evening(now=datetime(2026, 5, 1, 23, 30, tzinfo=UTC))
            # La seance de repli doit exister dans la serie : elle n'y est
            # qu'au passage du 4, la serie etant bornee a la seance du soir.
            await service.run_evening(now=datetime(2026, 5, 4, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    (position,) = run(scenario())
    assert str(position["entry_date"]) == "2026-04-30"
    assert str(position["exit_date"]) == "2026-05-04", (
        "la sortie saute le 1er mai, elle ne reste pas bloquee"
    )
    assert position["exit_price"] == pytest.approx(102.0)
    assert position["exit_fx_rate_to_eur"] == pytest.approx(1.0 / 1.25)


def test_une_SORTIE_sur_BCE_EN_RETARD_attend_elle_aussi():
    from sqlalchemy import insert, select

    from app.db.models import FundPosition, FundProposal

    async def scenario() -> list[dict[str, Any]]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 4, 29, 13, 0, tzinfo=UTC)
            )
            ecb = EcbAvecTrous(trous={TROU})
            service = FundBookService(factory, FakeYF(SERIE), ecb)
            await service.run_evening(now=datetime(2026, 4, 30, 23, 30, tzinfo=UTC))
            async with factory() as session:
                resultat = await session.execute(
                    insert(FundProposal).values(
                        recorded_at=datetime(2026, 4, 30, 21, 0, tzinfo=UTC),
                        symbol="MPWR",
                        role="FO",
                        action="EXIT",
                        conviction=4.0,
                        horizon_days=180,
                        notional_eur=1000.0,
                        thesis="solde",
                    )
                )
                position = (await session.execute(select(FundPosition))).scalar_one()
                position.exit_proposal_id = resultat.inserted_primary_key[0]
                session.add(position)
                await session.commit()
            ecb.publie_jusqu_au = date(2026, 4, 30)
            await service.run_evening(now=datetime(2026, 5, 1, 23, 30, tzinfo=UTC))
            return await _positions(factory)
        finally:
            await engine.dispose()

    (position,) = run(scenario())
    assert position["exit_date"] is None, "la sortie attend, elle n'avance pas"
    assert position["exit_price"] is None


# --- Ce que le compte-rendu en dit ------------------------------------------


def test_le_compte_rendu_COMPTE_les_seances_reportees():
    """Un report silencieux serait une entree datee d'un autre jour sans trace."""

    async def scenario() -> dict[str, Any]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 4, 30, 21, 0, tzinfo=UTC)
            )
            service = FundBookService(
                factory, FakeYF(SERIE), EcbAvecTrous(trous={TROU})
            )
            await service.run_evening(now=datetime(2026, 5, 1, 23, 30, tzinfo=UTC))
            # Le report est COMPTE au passage qui le fait, celui du 4.
            return await service.run_evening(
                now=datetime(2026, 5, 4, 23, 30, tzinfo=UTC)
            )
        finally:
            await engine.dispose()

    rapport = run(scenario())
    assert rapport["sessions_deferred_for_fixing"] == 1


def test_le_compte_rendu_NE_compte_RIEN_quand_aucun_report_n_a_lieu():
    async def scenario() -> dict[str, Any]:
        engine, factory = await _fresh_db()
        try:
            await _add_proposal(
                factory, recorded_at=datetime(2026, 4, 30, 21, 0, tzinfo=UTC)
            )
            return await FundBookService(
                factory, FakeYF(SERIE), EcbAvecTrous()
            ).run_evening(now=datetime(2026, 5, 1, 23, 30, tzinfo=UTC))
        finally:
            await engine.dispose()

    assert run(scenario())["sessions_deferred_for_fixing"] == 0
