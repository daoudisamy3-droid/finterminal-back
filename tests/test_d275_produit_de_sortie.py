"""D275, point de tete : le produit d'une ligne soldee, apres une division.

`fund_snapshot` recalculait `quantity × exit_price × fx` pour une ligne soldee :
une quantite gelee a l'entree croisee avec un prix de sortie lu dans une serie
deja retro-ajustee des divisions. Mesure sur un 4:1 a cours inchange — une
operation qui ne fait ni gagner ni perdre un centime :

  produit servi        250,00 EUR   au lieu de  1 000,00 EUR
  tresorerie servie  9 237,50 EUR   au lieu de  9 987,50 EUR
  rendement realise    -75,0000 %   au lieu de       0,0000 %

Le correctif ne donne PAS de plan de division a ces fonctions. La valorisation
de la seance de sortie porte deja les deux nombres justes depuis D239, et
`exposed_on` inclut la seance de sortie des deux cotes : le produit se LIT.
C'est la regle que la docstring de `cash_impact_eur` invoque trois paragraphes
plus haut, appliquee a la ligne d'a cote — deux calculs de la valeur d'une ligne
divergeraient sur le cas limite sans qu'aucun test ne casse.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

import pytest
from sqlalchemy import insert, select

from app.db.models import FundPosition, FundProposal
from app.services.fund_book import FundBookService
from app.services.fund_limits import LIMITS, fund_snapshot
from app.services.fund_scorecard import realized_return
from tests.test_fund_book import (
    FakeEcb,
    FakeYF,
    _add_proposal,
    _fresh_db,
    _positions,
    _valuations,
    run,
)

UTC = timezone.utc

AVANT = {date(2026, 10, 19): 100.0, date(2026, 10, 20): 110.0}
# 4:1 le 21, cours inchange : 110 / 4 = 27,5, et tout ce qui precede est divise.
APRES = {date(2026, 10, 19): 25.0, date(2026, 10, 20): 27.5, date(2026, 10, 21): 27.5}
SPLIT = {date(2026, 10, 21): 4.0}

# 1 000 EUR de notionnel au prix de 110 USD et au fixing 0,8 EUR/USD.
QUANTITE = 1000.0 / (110.0 * 0.8)


async def _entree_puis_sortie(
    *, splits: dict[date, float] | None = None
) -> tuple[list[dict], list[dict], list[dict]]:
    """Entree le 20 (serie d'avant), sortie le 21 (serie relue, division comprise)."""
    engine, factory = await _fresh_db()
    try:
        await _add_proposal(factory, recorded_at=datetime(2026, 10, 20, 13, 0, tzinfo=UTC))
        await FundBookService(factory, FakeYF(AVANT), FakeEcb(1.25)).run_evening(
            now=datetime(2026, 10, 20, 23, 30, tzinfo=UTC)
        )
        async with factory() as session:
            resultat = await session.execute(
                insert(FundProposal).values(
                    recorded_at=datetime(2026, 10, 21, 13, 0, tzinfo=UTC),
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
        serie = APRES if splits else {**AVANT, date(2026, 10, 21): 110.0}
        await FundBookService(
            factory, FakeYF(serie, splits=splits), FakeEcb(1.25)
        ).run_evening(now=datetime(2026, 10, 21, 23, 30, tzinfo=UTC))
        async with factory() as session:
            props = [r.to_dict() for r in (await session.execute(select(FundProposal))).scalars()]
        return props, await _positions(factory), await _valuations(factory)
    finally:
        await engine.dispose()


# --- Le produit de sortie ---------------------------------------------------


def test_le_produit_d_une_ligne_soldee_est_SA_VALORISATION_de_seance_de_sortie():
    """LE test du point. 4:1 a cours inchange : la ligne rend ce qu'elle a coute."""
    props, positions, valuations = run(_entree_puis_sortie(splits=SPLIT))
    (position,) = positions
    assert str(position["exit_date"]) == "2026-10-21"
    assert position["exit_price"] == pytest.approx(27.5)

    marque = [v for v in valuations if str(v["session_date"]) == "2026-10-21"]
    assert len(marque) == 1, "la seance de sortie est valorisee, bornes incluses"
    assert marque[0]["value_eur"] == pytest.approx(1000.0)

    etat = fund_snapshot(props, positions, valuations)
    frais = LIMITS["assumed_fee_rate"]
    (sortie,) = [f for f in etat["cash_flows"] if f["kind"] == "exit"]
    assert sortie["notional_eur"] == pytest.approx(1000.0)
    assert sortie["cash_impact_eur"] == pytest.approx(1000.0 * (1 - frais))
    assert etat["cash_eur"] == pytest.approx(
        10_000.0 - 1000.0 * (1 + frais) + 1000.0 * (1 - frais)
    )


def test_le_defaut_valait_EXACTEMENT_le_rapport_de_la_division():
    """Ce que l'ancien calcul servait, epingle a cote du bon chiffre.

    Sans ce test, << c'est corrige >> reposerait sur la relecture du diff.
    """
    props, positions, valuations = run(_entree_puis_sortie(splits=SPLIT))
    (position,) = positions
    naif = (
        float(position["quantity"])
        * float(position["exit_price"])
        * float(position["exit_fx_rate_to_eur"])
    )
    assert naif == pytest.approx(250.0)
    assert 1000.0 / naif == pytest.approx(4.0)

    frais = LIMITS["assumed_fee_rate"]
    tresorerie_fausse = 10_000.0 - 1000.0 * (1 + frais) + naif * (1 - frais)
    assert tresorerie_fausse == pytest.approx(9237.5)
    etat = fund_snapshot(props, positions, valuations)
    assert etat["cash_eur"] == pytest.approx(9980.0)
    # 742,50 et non 750 : le frais de vente de 1 % porte sur le montant
    # vendu, donc l'ecart de produit arrive diminue du frais.
    assert etat["cash_eur"] - tresorerie_fausse == pytest.approx(742.5)
    assert 1000.0 - naif == pytest.approx(750.0), "750 EUR de produit BRUT"


def test_sans_division_la_tresorerie_est_CELLE_D_AVANT_le_correctif():
    """Un correctif qui change aussi les lignes justes est une seconde source."""
    props, positions, valuations = run(_entree_puis_sortie(splits=None))
    (position,) = positions
    naif = (
        float(position["quantity"])
        * float(position["exit_price"])
        * float(position["exit_fx_rate_to_eur"])
    )
    assert naif == pytest.approx(1000.0), "sortie a 110, le prix d'entree"
    etat = fund_snapshot(props, positions, valuations)
    frais = LIMITS["assumed_fee_rate"]
    assert etat["cash_eur"] == pytest.approx(
        10_000.0 - 1000.0 * (1 + frais) + naif * (1 - frais)
    )


def test_une_ligne_soldee_SANS_marque_rend_la_tresorerie_INCONNUE():
    """Le seul trou reellement atteignable : la seance de sortie non valorisee.

    Ni `exit_price` ni `exit_fx_rate_to_eur` ne peuvent manquer sur une ligne
    soldee — la porte d'etat ecarte le premier, et `_resolve_exit` rend `False`
    avant l'`UPDATE` quand le second manque. Reste le cas ou la seance de sortie
    n'a pas de cloture servie, ou dont le plan de divisions n'a pas ete lu
    (D239) : la ligne est soldee et son produit est inconnu.
    """
    props, positions, _ = run(_entree_puis_sortie(splits=SPLIT))
    etat = fund_snapshot(props, positions, [])
    assert etat["cash_eur"] is None
    assert etat["value_eur"] is None
    assert [u["reason"] for u in etat["unvalued"]] == ["exit_proceeds_unknown"]


# --- Le rendement realise, que la dette ne citait PAS ------------------------


def test_le_rendement_realise_d_une_ligne_a_cours_inchange_vaut_ZERO():
    """Trouve en traitant le point de tete : un SECOND consommateur du defaut.

    `realized_return` divisait deux prix geles dans deux bases differentes. Sur
    un 4:1 a cours inchange il servait **-75,000000 %** — le chiffre de tete de
    la notation, pour un titre qui n'a pas bouge d'un centime.
    """
    _, positions, valuations = run(_entree_puis_sortie(splits=SPLIT))
    (position,) = positions
    marque = [v for v in valuations if str(v["session_date"]) == "2026-10-21"][0]
    assert realized_return(position, 0.0, marque) == pytest.approx(0.0, abs=1e-12)


def test_le_rapport_des_deux_prix_geles_SERT_bien_moins_75_pour_cent():
    """Le defaut, epingle. Sans la marque, la formule garde sa limite — et c'est
    pourquoi les deux chemins de la notation passent desormais la marque.
    """
    _, positions, _ = run(_entree_puis_sortie(splits=SPLIT))
    (position,) = positions
    assert realized_return(position) == pytest.approx(-0.75)
    assert position["exit_price"] / position["entry_price"] == pytest.approx(0.25)


def test_sans_division_les_DEUX_chemins_donnent_le_meme_rendement():
    """Le controle qui prouve que l'ecart vient des divisions et de rien d'autre."""
    _, positions, valuations = run(_entree_puis_sortie(splits=None))
    (position,) = positions
    marque = [v for v in valuations if str(v["session_date"]) == "2026-10-21"][0]
    assert realized_return(position, 0.0, marque) == pytest.approx(
        realized_return(position), abs=1e-12
    )


def test_une_marque_sans_cout_ne_FABRIQUE_pas_un_rendement():
    """`cost_eur` a zero ou absent : `None`, jamais une division par presque rien."""
    position = {"entry_price": 100.0, "entry_fx_rate_to_eur": 1.0,
                "exit_price": 120.0, "exit_fx_rate_to_eur": 1.0}
    assert realized_return(position, 0.0, {"value_eur": 1200.0, "cost_eur": 0.0}) is None
    assert realized_return(position, 0.0, {"value_eur": 1200.0}) is None
    assert realized_return(position, 0.0, {"cost_eur": 1000.0}) is None


def test_le_frais_s_applique_aux_DEUX_jambes_comme_avant():
    """La convention de `#1317` ne bouge pas : le chemin change, pas la regle."""
    marque = {"value_eur": 1200.0, "cost_eur": 1000.0}
    position = {"entry_price": 100.0, "entry_fx_rate_to_eur": 1.0,
                "exit_price": 120.0, "exit_fx_rate_to_eur": 1.0}
    attendu = 1200.0 * 0.99 / (1000.0 * 1.01) - 1.0
    assert realized_return(position, 0.01, marque) == pytest.approx(attendu)
    # Et le chemin sans marque rend le meme nombre quand aucune division n'est
    # tombee : c'est le meme rapport, ecrit avec les quantites simplifiees.
    assert realized_return(position, 0.01) == pytest.approx(attendu)


def test_la_NOTATION_SERVIE_porte_le_bon_rendement_moyen():
    """Le defi qui est tombe a ZERO : la fonction etait testee, pas son CABLAGE.

    `realized_return` recevait bien la marque dans ses tests unitaires, mais rien
    ne verifiait que `_role_block` la lui PASSE. Supprimer l'argument aux deux
    appels de la notation ne faisait donc tomber aucun test, alors que c'est
    exactement par la que le -75 % arrive a l'ecran. Meme famille que le defi 7 de
    D239 : l'unite est verrouillee, le branchement ne l'est pas.

    25 lignes parce que `MIN_CLOSED_FOR_HIT_RATE` vaut 25 : en dessous, la
    notation retient la mesure et sert `None`, donc un seul scenario de bout en
    bout ne peut PAS prouver le cablage. Les lignes sont donc synthetiques et la
    fonction appelee directement — elle est pure.
    """
    from app.services.fund_scorecard import MIN_CLOSED_FOR_HIT_RATE, _role_block

    assert MIN_CLOSED_FOR_HIT_RATE == 25, (
        "si le seuil bouge, ce test doit construire autant de lignes"
    )
    props: list[dict[str, Any]] = []
    positions: list[dict[str, Any]] = []
    valuations: list[dict[str, Any]] = []
    for i in range(1, MIN_CLOSED_FOR_HIT_RATE + 1):
        props.append(
            {"id": i, "symbol": "MPWR", "role": "FO", "notional_eur": 1000.0,
             "conviction": 4.0, "horizon_days": 180,
             "recorded_at": datetime(2026, 10, 20, 13, 0, tzinfo=UTC)}
        )
        positions.append(
            {"id": i, "proposal_id": i, "symbol": "MPWR", "quote_symbol": "MPWR",
             "currency": "USD", "entry_date": date(2026, 10, 20), "entry_price": 110.0,
             "entry_fx_rate_to_eur": 0.8, "quantity": QUANTITE,
             "entry_resolved_at": datetime(2026, 10, 20, 23, 30, tzinfo=UTC),
             # Le 4:1 : le prix de sortie gele est dans la base d'APRES.
             "exit_proposal_id": 1000 + i, "exit_date": date(2026, 10, 21),
             "exit_price": 27.5, "exit_fx_rate_to_eur": 0.8,
             "exit_resolved_at": datetime(2026, 10, 21, 23, 30, tzinfo=UTC)}
        )
        valuations.append(
            {"position_id": i, "session_date": date(2026, 10, 21),
             "close_native": 27.5, "currency": "USD", "fx_rate_to_eur": 0.8,
             # La quantite REMISE A L'ECHELLE (D239) : 4 x la quantite gelee.
             "value_eur": 1000.0, "cost_eur": 1000.0, "pnl_eur": 0.0}
        )

    bloc_note = _role_block("FO", props, positions, valuations, {})
    moyen = bloc_note["mean_realized_return_pct_gross"]["value"]
    assert moyen is not None, "25 lignes soldees passent le seuil"
    assert moyen == pytest.approx(0.0, abs=1e-9), (
        "un 4:1 a cours inchange ne rapporte rien ; -75 % serait le defaut"
    )
    # Et le defaut, epingle : sans la marque, la notation servirait ceci.
    assert realized_return(positions[0]) == pytest.approx(-0.75)


# --- L'horloge de la sortie -------------------------------------------------


def test_exit_resolved_at_est_l_INSTANT_DU_JOB_et_pas_l_horloge_murale():
    """Meme defaut qu'a l'entree, sur l'autre jambe, et mesure avant correctif :
    `exit_date` au 2026-10-21 pendant que `exit_resolved_at` disait 2026-12-25.
    Le meme enregistrement portait deux horloges.
    """
    _, positions, _ = run(_entree_puis_sortie(splits=SPLIT))
    (position,) = positions
    pose = str(position["exit_resolved_at"] or "")
    assert pose, "la sortie est posee"
    assert pose[:10] == "2026-10-21", (
        "l'instant du job, celui qui a aussi donne la seance"
    )


def test_les_deux_jambes_datent_leur_base_de_la_MEME_horloge():
    _, positions, _ = run(_entree_puis_sortie(splits=SPLIT))
    (position,) = positions
    assert str(position["entry_resolved_at"])[:10] == "2026-10-20"
    assert str(position["exit_resolved_at"])[:10] == "2026-10-21"
