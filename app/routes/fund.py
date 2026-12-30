"""Portefeuille fictif de l'équipe du fonds — SIX ROUTES, toutes en LECTURE.

**Aucun POST, aucun PUT, aucun PATCH, aucun DELETE ici, et il ne faut pas en
ajouter.** L'écriture passe par deux scripts locaux :

    python -m scripts.record_proposal     # une proposition, à la main ou par
                                          # la session qui propose
    python -m scripts.value_fund_book     # le job du soir (cron Railway)

Le raisonnement est celui de `/halal`, et il est plus fort ici. La clé partagée
n'est pas une authentification : elle part en clair dans le bundle du SPA
(`app/middleware.py`). Une route d'écriture derrière elle serait ouverte à
quiconque ouvre les devtools — sur un journal dont **tout l'objet est de pouvoir
être opposé à ceux qui l'écrivent**. Un journal falsifiable ne mesure rien.

Et la seconde moitié de la garantie, mesurée en Phase 0 §6 : il n'existe aucun
relais en écriture dans les 81 outils MCP. C'est l'ABSENCE d'outil, et non un
contrôle d'accès, qui empêche un modèle de réécrire son propre historique.

Décision : `docs/portefeuille-fictif-note.md`, mesures :
`docs/phase0/portefeuille-fictif-note.md`.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Query, Request

from app.config_portfolio import PORTFOLIO_BENCHMARK
from app.db import database as db_module
from app.services.committee_ranking import read_ranking, serve_ranking
from app.services.committee_reading import read_committee
from app.services.committee_scoring import read_hit_rates, serve_hit_rates
from app.services.fund_book import (
    FAMILY,
    benchmark_price_returns,
    build_book_payload,
    build_decisions_payload,
    build_journal_payload,
    build_refusals_payload,
    build_attribution_payload,
    build_scorecard_payload,
    read_decisions,
    read_refusals,
    read_rows,
)
from app.services.risk import last_closed_session_date, parse_closes

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/fund", tags=["fund"])

#: Plafond du journal. 500 lignes de propositions tiennent largement sous les
#: 200 Ko du plafond MCP ; au-delà, `window.truncated` le dit plutôt que de
#: servir une liste coupée en silence.
_DEFAULT_LIMIT = 100
_MAX_LIMIT = 500

STORE_UNREACHABLE = "store_unreachable"


def _unavailable(reason: str = STORE_UNREACHABLE) -> dict[str, Any]:
    """Base muette : on dit qu'on n'a pas pu REGARDER, pas que c'est vide.

    Un livre vide et un livre illisible sont deux faits différents, et les
    confondre servirait un scorecard parfaitement nul à quelqu'un dont les
    lignes existent. 200 dans les deux cas, comme `/halal` : ne pas avoir de
    proposition est un fait sur notre propre travail, pas une ressource
    absente.
    """
    return {"source": "none", "data": {"unavailable_reason": reason}, "family": FAMILY}


@router.get("/proposals")
async def get_fund_proposals(
    role: str | None = Query(None, description="Filtre sur le poste qui a proposé"),
    symbol: str | None = Query(None, description="Filtre sur le symbole proposé"),
    limit: int = Query(_DEFAULT_LIMIT, ge=1, le=_MAX_LIMIT),
) -> dict[str, Any]:
    """Le JOURNAL des propositions — ajout seul, horodaté par la base.

    Une ligne par acte de proposition, de la plus récente à la plus ancienne.
    Rien n'est jamais modifié ni supprimé : solder une ligne n'altère pas la
    proposition qui l'a ouverte, c'est une proposition `EXIT` de plus.

    `write_path` est servi dans le payload, et ce n'est pas de la décoration :
    un consommateur doit pouvoir constater, sans lire le dépôt, qu'il n'existe
    ni route ni outil d'écriture et que l'horodatage vient de l'horloge du
    serveur de base.

    `refusals` : les achats que la porte de conformité a refusés (R90,
    `#1091`), avec leurs motifs et leur date. Un refus n'est pas une
    proposition : il n'ouvre aucune ligne et n'entre dans aucune note.

    `decisions` : le journal des verdicts (R121-2), une ligne par proposition
    inscrite et une par achat bloqué par la porte de limites — le verdict,
    les règles déclenchées, l'instantané qui les a produites, la version des
    règles et la prévision quand il y en a une. Écrit par le script, LU ici.
    """
    try:
        proposals, _, _ = await read_rows(db_module.AsyncSessionLocal)
        refusals = await read_refusals(db_module.AsyncSessionLocal)
        decisions = await read_decisions(db_module.AsyncSessionLocal)
    except Exception as e:  # noqa: BLE001
        logger.warning("fund/proposals : lecture impossible : %s", e)
        return _unavailable()
    data = build_journal_payload(proposals, role=role, symbol=symbol, limit=limit)
    data["refusals"] = build_refusals_payload(refusals, role=role, symbol=symbol, limit=limit)
    data["decisions"] = build_decisions_payload(decisions, role=role, symbol=symbol, limit=limit)
    return {"source": "fund_journal", "data": data, "family": FAMILY}


@router.get("/book")
async def get_fund_book(request: Request) -> dict[str, Any]:
    """Les LIGNES FICTIVES et leur dernière valorisation connue.

    `status` est DÉRIVÉ à la lecture, jamais stocké : `PENDING_ENTRY` tant que
    la première clôture postérieure à la proposition n'a pas eu lieu, `OPEN`
    ensuite, `CLOSED` une fois soldée.

    **Aucun ordre n'a jamais été passé.** Ces lignes n'existent que dans cette
    base ; elles servent à noter un dispositif, pas à décider à la place de
    son utilisateur.

    `totals.unpriced_lines` est le complément honnête de `totals.value_eur` :
    une ligne non valorisée sort de la somme, donc un total servi sans ce
    compteur se lirait comme un livre complet.
    """
    try:
        proposals, positions, valuations = await read_rows(db_module.AsyncSessionLocal)
    except Exception as e:  # noqa: BLE001
        logger.warning("fund/book : lecture impossible : %s", e)
        return _unavailable()
    data = build_book_payload(proposals, positions, valuations)
    return {"source": "fund_book", "data": data, "family": FAMILY}


@router.get("/scorecard")
async def get_fund_scorecard(request: Request) -> dict[str, Any]:
    """La NOTATION, par poste : taux de réussite, coefficient d'information, alpha.

    Les quatre grandeurs ne mesurent pas la même chose et ne se fusionnent
    pas : le taux de réussite juge ce qu'un poste a FAIT (propositions
    soldées), l'IC juge s'il a su CLASSER ses idées (rendement à l'horizon
    revendiqué), l'alpha et le bêta portent sur les séances du livre.

    **Tout est `null` tant que le seuil d'observations n'est pas atteint**, avec
    le compte servi à côté (`observations`, `observations_required`). C'est la
    bonne réponse et non un trou : un taux de réussite sur trois soldes et un
    alpha sur quinze séances ne sont pas des chiffres. Les seuils sont servis
    dans `convention`.

    Référence : l'ETF du portefeuille réel, lu **en prix** comme le livre —
    aucun dividende n'étant crédité d'aucun côté — et **convertie en euros** au
    fixing BCE, comme le livre. `caveats` nomme ce que cette symétrie laisse en
    dehors (frais, écart achat-vente, avantage d'un ETF de capitalisation).

    Référence muette → la régression sort en `null` avec sa raison, le reste du
    payload vit. 200 toujours.
    """
    try:
        proposals, positions, valuations = await read_rows(db_module.AsyncSessionLocal)
    except Exception as e:  # noqa: BLE001
        logger.warning("fund/scorecard : lecture impossible : %s", e)
        return _unavailable()

    as_of = last_closed_session_date()
    benchmark_returns: dict[date, float] = {}
    yfinance = getattr(request.app.state, "yfinance", None)
    if yfinance is not None:
        try:
            rows = await yfinance.get_history(
                PORTFOLIO_BENCHMARK["symbol"],
                period="10y",
                interval="1d",
                auto_adjust=False,
            )
            closes_days = parse_closes(rows or [], as_of)
            if closes_days:
                # Une semaine de marge : la première séance doit avoir un taux
                # à elle ou antérieur.
                rates = await request.app.state.ecb.get_eurusd_reference_rates(
                    min(closes_days) - timedelta(days=7), as_of
                )
                fx_series = {date.fromisoformat(d): r for d, r in (rates or {}).items()}
                benchmark_returns = benchmark_price_returns(rows, as_of, fx_series)
        except Exception as e:  # noqa: BLE001
            # La référence muette ne met pas le scorecard par terre : les
            # comptes, le taux de réussite et l'IC n'en dépendent pas. Seule la
            # régression sort en `null`, et elle le dit.
            logger.warning("fund/scorecard : référence indisponible : %s", e)

    data = build_scorecard_payload(
        proposals, positions, valuations, benchmark_returns, as_of=as_of
    )
    data["benchmark_available"] = bool(benchmark_returns)
    return {"source": "fund_scorecard", "data": data, "family": FAMILY}


#: Plafond de la lecture du comité. L'argument est un texte libre que la garde
#: de 11b ne borne pas, et c'est lui seul qui fait varier une ligne. Mesuré en
#: Phase 0 (`docs/phase0/comite-lecture.md`), au format servi : 1 047 octets
#: par ligne figée HORS argument, 512 d'enveloppe. À 50 lignes, chaque
#: argument dispose de ~3 000 caractères sous les 200 Ko du plafond MCP ; à
#: 100, de ~1 000 ; à 200, de MOINS QUE RIEN — 200 lignes figées débordent
#: même vides. D'où 100 au plus. Au-delà du budget, le relais refuse en le
#: disant plutôt que de couper.
_COMMITTEE_DEFAULT_LIMIT = 50
_COMMITTEE_MAX_LIMIT = 100


@router.get("/committee")
async def get_fund_committee(
    request: Request,
    symbol: str | None = Query(None, description="Filtre sur le symbole (forme portefeuille)"),
    agent: str | None = Query(None, description="Filtre sur l'agent qui a écrit"),
    side: str | None = Query(None, pattern="^(BULL|BEAR)$", description="BULL ou BEAR"),
    limit: int = Query(_COMMITTEE_DEFAULT_LIMIT, ge=1, le=_COMMITTEE_MAX_LIMIT),
) -> dict[str, Any]:
    """Le COMITÉ NOTÉ : chaque affirmation, et son verdict FIGÉ s'il existe.

    Lecture seule, comme les trois autres : une affirmation s'inscrit par
    `python -m scripts.record_claim`, un verdict se fige par le passage du soir
    (`scripts.resolve_claims`). **Seul `state: "frozen"` porte un verdict** ;
    `pending`, `unresolved`, `awaiting_pass` et `unknown` sont calculés à la
    lecture, avec leur raison, et `awaiting_pass` ne sert ni rendement ni
    `claim_holds` (`app/services/committee_reading.py` dit pourquoi).

    Base muette → `store_unreachable`, 200 : comme `/proposals`.
    """
    yfinance = getattr(request.app.state, "yfinance", None)
    try:
        data = await read_committee(
            db_module.AsyncSessionLocal, yfinance,
            symbol=symbol, agent=agent, side=side, limit=limit,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("fund/committee : lecture impossible : %s", e)
        return _unavailable()
    return {"source": "committee_claim", "data": data, "family": FAMILY}


#: Plafond de la liste des agents. L'agent est un texte libre et leur nombre
#: n'est pas borné. Mesuré en Phase 0 (`docs/phase0/comite-taux.md`), au format
#: servi : ~423 octets par agent au nom de 40 caractères, 548 d'enveloppe, donc
#: 482 agents sous le plafond MCP — et 1 000 le débordent. 200 tient sous la
#: MOITIÉ du plafond à 40 caractères, et encore à 200 caractères (~150 Ko).
_SCORES_DEFAULT_LIMIT = 100
_SCORES_MAX_LIMIT = 200


@router.get("/committee/scores")
async def get_fund_committee_scores(
    agent: str | None = Query(None, description="Un seul agent, nom exact tel qu'inscrit"),
    limit: int = Query(_SCORES_DEFAULT_LIMIT, ge=1, le=_SCORES_MAX_LIMIT),
) -> dict[str, Any]:
    """Le taux de réussite du COMITÉ NOTÉ : ensemble, par côté, par agent.

    Lecture seule. **Seul un verdict figé est un solde** (`committee_scoring`
    dit pourquoi) : rien ici ne relit une source de cours, donc pas de
    `yfinance`. `overall` et `by_side` portent sur TOUS les verdicts figés ;
    `agent` et `limit` ne coupent que `by_agent`.

    Base muette → `store_unreachable`, 200 : comme `/committee`.
    """
    try:
        rates = await read_hit_rates(db_module.AsyncSessionLocal)
    except Exception as e:  # noqa: BLE001
        logger.warning("fund/committee/scores : lecture impossible : %s", e)
        return _unavailable()
    data = serve_hit_rates(rates, agent=agent, limit=limit)
    return {"source": "committee_verdict", "data": data, "family": FAMILY}


#: Plafond de la liste du classement. Mesuré en Phase 0
#: (`docs/phase0/comite-classement.md`), au format servi : ~316 octets par agent
#: au nom de 40 caractères, 580 d'enveloppe, donc 646 agents sous le plafond MCP
#: — et 1 000 le débordent (316 Ko). 200 tient sous la MOITIÉ du plafond à 40
#: caractères (~64 Ko), et sous le plafond à 200 caractères (~128 Ko). La coupe
#: ne touche pas l'ajustement : 11 ms à 50 agents, 28 ms à 100, 2,3 s à 500.
_RANKING_DEFAULT_LIMIT = 100
_RANKING_MAX_LIMIT = 200


@router.get("/committee/ranking")
async def get_fund_committee_ranking(
    agent: str | None = Query(None, description="Un seul agent, nom exact tel qu'inscrit"),
    limit: int = Query(_RANKING_DEFAULT_LIMIT, ge=1, le=_RANKING_MAX_LIMIT),
) -> dict[str, Any]:
    """Le CLASSEMENT du comité noté : Bradley-Terry sur les parties tirées au sort.

    Lecture seule. Une partie est un tirage figé des deux côtés sur la même
    fenêtre (`committee_ranking` dit pourquoi) ; aucune source de cours n'est
    relue. `fit` et `games` portent sur TOUT le classement ; `agent` et
    `limit` ne coupent que `by_agent`.

    Base muette → `store_unreachable`, 200 : comme `/committee`.
    """
    try:
        ranking = await read_ranking(db_module.AsyncSessionLocal)
    except Exception as e:  # noqa: BLE001
        logger.warning("fund/committee/ranking : lecture impossible : %s", e)
        return _unavailable()
    data = serve_ranking(ranking, agent=agent, limit=limit)
    return {"source": "committee_verdict", "data": data, "family": FAMILY}


@router.get("/attribution")
async def get_fund_attribution(request: Request) -> dict[str, Any]:
    """D'où vient la variation de valeur : effet PRIX et effet CHANGE (S3-1).

    **Aucun verdict.** La décomposition dit d'où vient la variation, jamais si
    elle est bonne. Et elle ne corrige rien : `fund_valuation` reste ce qu'il
    est, ligne par ligne.

    `residual_eur` est servi **comme un champ**, et il doit être nul par
    construction sur ce livre, qui ne détient que des actions au comptant.
    L'identité est exacte — `effet_prix + effet_change = ΔV` — donc un résidu
    au-dessus de `residual_tolerance_eur` est un défaut de code ou de données,
    jamais une subtilité de marché. C'est pourquoi il est exposé plutôt que
    vérifié en silence : un contrôle qu'on ne peut pas lire n'en est pas un.

    **Le piège est dans la spécification, pas dans le code.** S3 écrit sa
    formule en divisant par `X` = unités de devise par euro ; la base stocke
    l'inverse (`fx_rate_to_eur` MULTIPLIE). Appliquée à la lettre, la formule
    inverserait le signe de l'effet de change sur toute ligne non-euro — et
    refermerait quand même la variation totale à peu près.

    Aucun prix reporté : une séance sans clôture n'a pas de décomposition et le
    dit (`unavailable_reason`), au lieu de porter des effets à zéro qui se
    seraient additionnés aux totaux.

    200 toujours. Livre vide ⇒ `lines: []`, ce qui est un fait et non une panne.
    """
    try:
        _, positions, valuations = await read_rows(db_module.AsyncSessionLocal)
    except Exception as e:  # noqa: BLE001
        logger.warning("fund/attribution : lecture impossible : %s", e)
        return _unavailable()

    data = build_attribution_payload(
        positions, valuations, as_of=last_closed_session_date()
    )
    return {"source": "fund_attribution", "data": data, "family": FAMILY}
