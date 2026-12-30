"""Livre fictif — lecture des trois tables, et le travail du soir.

Ce module est le SEUL endroit qui écrit dans `fund_position` et
`fund_valuation`, et il n'écrit jamais dans `fund_proposal` (c'est le script de
saisie qui le fait). Deux moitiés, séparées exprès :

- **lire** (`read_rows`, `build_journal_payload`, `build_book_payload`,
  `build_scorecard_payload`) — ce que servent les trois routes et les trois
  outils MCP ;
- **résoudre** (`FundBookService.run_evening`) — ce que fait le job planifié :
  poser les entrées que la proposition de la veille a rendues possibles, poser
  les sorties, et ajouter une valorisation par ligne exposée.

## Trois règles d'écriture, et aucune n'est négociable

1. **Écriture UNE SEULE FOIS.** Une entrée déjà posée n'est jamais réécrite,
   une sortie non plus. Les `UPDATE` émis portent une clause `IS NULL` sur la
   colonne qu'ils remplissent : deux exécutions concurrentes ne peuvent pas se
   marcher dessus, et une relance ne peut pas réviser un prix d'entrée.
2. **Aucune suppression, aucune modification de proposition.** Il n'y a pas de
   chemin, pas d'argument, pas de drapeau.
3. **La valorisation est ajoutée, jamais mise à jour.** L'unicité
   `(position_id, session_date)` porte l'idempotence : une relance le même soir
   heurte la contrainte, et c'est le comportement voulu.

## Pourquoi une seule date de séance pour tout le livre

Même arbitrage que `/portfolio/risk` : une `as_of` unique, horloge de New York,
plutôt qu'une date par place. Une ligne XETRA est donc valorisée avec un jour
de retard entre 17:30 et 22:00 CET, et ce retard est LISIBLE dans
`session_date`. Le prix de l'inverse serait une somme de valeurs prises à des
jours différents, c'est-à-dire un livre qui n'a jamais existé.

Conséquence assumée : une ligne sans clôture EXACTEMENT à cette date n'est pas
valorisée ce soir-là — **aucun report de la veille**, comme partout ailleurs
dans le dépôt. La séance est alors écartée de la série de rendements et
listée dans `sessions_skipped`, plutôt que de servir un total partiel qui se
lirait comme une baisse du livre.

**Une seule séance passée est rattrapée : celle de l'ENTRÉE**, parce que son
prix vient de la même lecture de la série que le prix d'entrée gelé dans la
même passe — les deux sont donc cohérents par construction, et sans elle la
ligne commencerait à exister une séance trop tard. Aucun autre trou n'est
comblé après coup : utiliser la lecture de ce soir pour une clôture ancienne,
qui a pu être révisée chez la source, réécrirait l'histoire du livre.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

from sqlalchemy import insert, select, update

from app.config_portfolio import PORTFOLIO_BENCHMARK
from app.db.models import DecisionLog, FundPosition, FundProposal, FundRefusal, FundValuation
from app.services.decision_log import RULES_VERSION
from app.services.fund_journal import (
    BOOK_CURRENCIES,
    PENDING_REASON_FX_RATE_UNAVAILABLE,
    PENDING_REASON_FX_UNSUPPORTED,
    PENDING_REASON_NO_SESSION_YET,
    PENDING_REASON_PRICE_UNAVAILABLE,
    entry_session,
    position_status,
    quantity_for,
)
from app.services.pnl_attribution import (
    Attribution,
    attribute_series,
    summarise,
)
from app.services.fund_scorecard import build_scorecard, exposed_on
from app.services.portfolio_engine import parse_splits, split_factor
from app.services.portfolio_performance import benchmark_eur_levels
from app.services.risk import last_closed_session_date, parse_closes

logger = logging.getLogger(__name__)

__all__ = [
    "FAMILY",
    "FundBookService",
    "as_utc",
    "benchmark_price_returns",
    "build_book_payload",
    "build_journal_payload",
    "build_refusals_payload",
    "build_scorecard_payload",
    "read_refusals",
    "read_rows",
]

FAMILY = "fund"

#: Profondeur demandée à la source pour une ligne du livre. Deux ans suffisent
#: largement à retrouver la séance d'entrée d'une proposition d'hier, et
#: `max` ferait transiter des mégaoctets par ligne et par soir.
_HISTORY_PERIOD = "2y"

#: Profondeur de la référence. Elle sert une régression sur cinq ans de
#: séances, donc elle est chargée sur dix ans comme `risk_metrics`.
_BENCHMARK_PERIOD = "10y"


def as_utc(value: datetime | None) -> datetime | None:
    """Un horodatage de base rendu TOUJOURS conscient de son fuseau.

    Postgres rend un `timestamptz` conscient ; SQLite — le moteur des tests —
    rend `CURRENT_TIMESTAMP` **naïf**, bien que ce soit de l'UTC. Sans cette
    normalisation, la même règle d'entrée lèverait en test et passerait en
    production, ce qui est le pire des deux mondes : on croirait la règle
    vérifiée.
    """
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


# --- Lecture ---------------------------------------------------------------------


async def read_rows(session_factory: Any) -> tuple[list[dict], list[dict], list[dict]]:
    """Les trois tables, en dictionnaires, triées. Lève si la base est muette.

    Lève plutôt que de rendre des listes vides : « le livre est vide » et « je
    n'ai pas pu ouvrir le livre » sont deux faits différents, et les confondre
    servirait un scorecard parfaitement nul à quelqu'un dont les lignes
    existent. Même distinction que `_read_row` dans la route halal.
    """
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    async with session_factory() as session:
        proposals = (
            await session.execute(select(FundProposal).order_by(FundProposal.id))
        ).scalars().all()
        positions = (
            await session.execute(select(FundPosition).order_by(FundPosition.id))
        ).scalars().all()
        valuations = (
            await session.execute(
                select(FundValuation).order_by(
                    FundValuation.session_date, FundValuation.position_id
                )
            )
        ).scalars().all()
    return (
        [row.to_dict() for row in proposals],
        [row.to_dict() for row in positions],
        [row.to_dict() for row in valuations],
    )


async def read_refusals(session_factory: Any) -> list[dict]:
    """Les achats refusés par la porte de conformité (R90). Lève si la base est muette."""
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    async with session_factory() as session:
        rows = (await session.execute(select(FundRefusal).order_by(FundRefusal.id))).scalars().all()
    return [row.to_dict() for row in rows]


#: La page du journal des verdicts servie par `/fund/proposals` (R121-2).
DECISIONS_MAX_ROWS = 25


async def read_decisions(session_factory: Any) -> list[dict]:
    """Le journal des verdicts (R121-2). Lève si la base est muette."""
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    async with session_factory() as session:
        rows = (await session.execute(select(DecisionLog).order_by(DecisionLog.id))).scalars().all()
    return [row.to_dict() for row in rows]


def build_decisions_payload(
    decisions: Sequence[Mapping[str, Any]],
    *,
    role: str | None = None,
    symbol: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Les verdicts, du plus récent au plus ancien, sous les filtres du journal.

    `rules_version_current` est servi à côté : une ligne dont la version
    diffère a été jugée sous d'autres règles, et ça se voit sans relire le code.

    Au plus `DECISIONS_MAX_ROWS` lignes, quel que soit `limit` : mesuré au pire
    cas (six raisons, instantané complet, prévision), 100 verdicts pèsent
    213 759 octets en JSON compact, au-dessus du plafond MCP à eux seuls, et
    25 en pèsent 53 481 (`python -m scripts.measure_r121_2_decision_log`).
    `truncated` et `rows_available` disent ce qui n'est pas servi ; un filtre
    `symbol` resserre la fenêtre.
    """
    cap = DECISIONS_MAX_ROWS if limit is None else min(limit, DECISIONS_MAX_ROWS)
    page = build_refusals_payload(decisions, role=role, symbol=symbol, limit=cap)
    page["max_rows"] = DECISIONS_MAX_ROWS
    page["rules_version_current"] = RULES_VERSION
    return page


def build_refusals_payload(
    refusals: Sequence[Mapping[str, Any]],
    *,
    role: str | None = None,
    symbol: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Les refus, du plus récent au plus ancien, sous les mêmes filtres que le journal."""
    rows = [
        r
        for r in refusals
        if (role is None or r["role"] == role) and (symbol is None or r["symbol"] == symbol.upper())
    ]
    rows.sort(key=lambda r: r["id"], reverse=True)
    served = rows if limit is None else rows[:limit]
    return {
        "rows": served,
        "rows_available": len(rows),
        "rows_served": len(served),
        "truncated": len(served) < len(rows),
    }


def _as_date(raw: Any) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def _typed_positions(positions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Les dates en `date` plutôt qu'en chaînes ISO, pour le module pur.

    `to_dict` sérialise en ISO parce que c'est ce que l'API sert ; le scorecard
    fait de l'arithmétique de dates. La conversion a lieu ICI, une fois, et pas
    dans le module pur qui aurait alors deux formes d'entrée à accepter.
    """
    typed: list[dict[str, Any]] = []
    for row in positions:
        copy = dict(row)
        copy["entry_date"] = _as_date(row.get("entry_date"))
        copy["exit_date"] = _as_date(row.get("exit_date"))
        typed.append(copy)
    return typed


def _typed_valuations(valuations: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    typed: list[dict[str, Any]] = []
    for row in valuations:
        copy = dict(row)
        copy["session_date"] = _as_date(row.get("session_date"))
        typed.append(copy)
    return typed


def build_journal_payload(
    proposals: Sequence[Mapping[str, Any]],
    *,
    role: str | None = None,
    symbol: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Le journal, du plus récent au plus ancien, avec ce qu'il cache.

    `truncated` et `rows_available` sont servis à côté de `rows_served` :
    une liste tronquée en silence est le défaut que `/analyst-actions`
    documente déjà, et un journal tronqué sans le dire ferait croire à un
    comité moins actif qu'il n'est.
    """
    rows = list(proposals)
    if role is not None:
        rows = [r for r in rows if r.get("role") == role]
    if symbol is not None:
        rows = [r for r in rows if r.get("symbol") == symbol.upper()]
    rows.sort(key=lambda r: (str(r.get("recorded_at") or ""), r.get("id") or 0), reverse=True)
    available = len(rows)
    served = rows if limit is None else rows[:limit]
    return {
        "proposals": served,
        "window": {
            "rows_available": available,
            "rows_served": len(served),
            "truncated": len(served) < available,
            "role": role,
            "symbol": symbol.upper() if symbol else None,
        },
        "write_path": {
            "script": "python -m scripts.record_proposal",
            "mcp_write_tool": None,
            "http_write_route": None,
            "timestamp_source": "database_server_clock",
            "append_only": True,
        },
    }


def build_book_payload(
    proposals: Sequence[Mapping[str, Any]],
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Les lignes fictives, leur état DÉRIVÉ, et leur dernière valorisation.

    `unpriced_lines` est le complément honnête des totaux : une ligne non
    valorisée sort de la somme, donc un total servi sans ce compteur se lirait
    comme un livre complet. C'est la leçon de `totals.unpriced_lines` dans
    `/portfolio/summary`.
    """
    by_proposal = {p.get("id"): p for p in proposals}
    latest: dict[Any, Mapping[str, Any]] = {}
    for row in sorted(valuations, key=lambda r: str(r.get("session_date") or "")):
        latest[row.get("position_id")] = row

    lines: list[dict[str, Any]] = []
    value_total = 0.0
    cost_total = 0.0
    unpriced = 0
    for position in _typed_positions(positions):
        proposal = by_proposal.get(position.get("proposal_id")) or {}
        mark = latest.get(position.get("id"))
        status = position_status(position)
        value_eur = mark.get("value_eur") if mark else None
        cost_eur = (mark.get("cost_eur") if mark else None) or proposal.get("notional_eur")
        if status == "OPEN":
            if value_eur is None or cost_eur is None:
                unpriced += 1
            else:
                value_total += float(value_eur)
                cost_total += float(cost_eur)
        lines.append(
            {
                "position_id": position.get("id"),
                "proposal_id": position.get("proposal_id"),
                "symbol": position.get("symbol"),
                "quote_symbol": position.get("quote_symbol"),
                "currency": position.get("currency"),
                "role": proposal.get("role"),
                "conviction": proposal.get("conviction"),
                "horizon_days": proposal.get("horizon_days"),
                "thesis": proposal.get("thesis"),
                "proposed_at": proposal.get("recorded_at"),
                "status": status,
                "pending_reason": position.get("pending_reason"),
                "entry_date": position.get("entry_date").isoformat()
                if position.get("entry_date")
                else None,
                "entry_price": position.get("entry_price"),
                "quantity": position.get("quantity"),
                "exit_date": position.get("exit_date").isoformat()
                if position.get("exit_date")
                else None,
                "exit_price": position.get("exit_price"),
                "last_session": mark.get("session_date") if mark else None,
                "value_eur": value_eur,
                "cost_eur": cost_eur,
                "pnl_eur": mark.get("pnl_eur") if mark else None,
            }
        )

    open_lines = [line for line in lines if line["status"] == "OPEN"]
    return {
        "lines": lines,
        "totals": {
            "lines": len(lines),
            "open": len(open_lines),
            "unpriced_lines": unpriced,
            "value_eur": value_total if open_lines and unpriced < len(open_lines) else None,
            "cost_eur": cost_total if open_lines and unpriced < len(open_lines) else None,
            "pnl_eur": (value_total - cost_total)
            if open_lines and unpriced < len(open_lines)
            else None,
        },
        "book_currencies": list(BOOK_CURRENCIES),
    }


def build_scorecard_payload(
    proposals: Sequence[Mapping[str, Any]],
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
    benchmark_returns: Mapping[date, float],
    *,
    as_of: date,
) -> dict[str, Any]:
    """Enveloppe de `fund_scorecard.build_scorecard` avec les types de la base."""
    return build_scorecard(
        proposals,
        _typed_positions(positions),
        _typed_valuations(valuations),
        benchmark_returns,
        as_of=as_of,
        benchmark_symbol=PORTFOLIO_BENCHMARK["symbol"],
    )


def build_attribution_payload(
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
    *,
    as_of: date,
) -> dict[str, Any]:
    """Décomposition du P&L par ligne — enveloppe avec les types de la base.

    Même raison d'être que `build_scorecard_payload` : les helpers de typage
    sont privés à ce module, et la route n'a pas à les importer. Une couche qui
    emprunte le privé d'une autre finit par diverger de lui sans qu'aucun test
    ne casse.
    """
    par_position: dict[Any, list[dict[str, Any]]] = {}
    for row in _typed_valuations(valuations):
        par_position.setdefault(row.get("position_id"), []).append(row)

    lignes: list[dict[str, Any]] = []
    toutes: list[Attribution] = []
    for position in _typed_positions(positions):
        serie = par_position.get(position.get("id")) or []
        if not serie:
            continue
        attributions = attribute_series(serie, position.get("quantity"))
        toutes.extend(attributions)
        lignes.append(
            {
                "position_id": position.get("id"),
                "symbol": position.get("symbol"),
                "currency": serie[0].get("currency"),
                "summary": summarise(attributions),
                "sessions": [a.to_dict() for a in attributions],
            }
        )

    return {
        "as_of": as_of.isoformat(),
        "lines": lignes,
        "totals": summarise(toutes),
        "convention": {
            # L'asymétrie est un CHOIX de S3, servi pour rester lisible.
            "price_effect": "quantite x (P(t) - P(t-1)) x R(t-1)",
            "fx_effect": "quantite x P(t) x (R(t) - R(t-1))",
            "fx_rate_meaning": "euros par unite de devise (il MULTIPLIE)",
            "cross_term_belongs_to": "fx_effect",
            "residual_is_zero_by_construction": True,
        },
    }


def benchmark_price_returns(
    rows: Sequence[Mapping[str, Any]], until: date, fx_series: Mapping[date, float]
) -> dict[date, float]:
    """Rendements quotidiens de la référence, **en PRIX** et **en EUR**.

    `auto_adjust=False` en amont : le livre fictif ne crédite aucun dividende,
    donc la référence est lue en prix elle aussi. C'est la règle de
    `/ticker/{s}/risk-metrics` — régression sur le prix des deux côtés — et pas
    celle de `/portfolio/benchmark`, qui rejoue de vrais flux et doit donc
    compter les coupons.

    Convertie parce que le livre est tenu en euros (dette D81) : sur 252
    séances au 2026-11-27, ISDW.L fait +11,02 % en dollars et +17,19 % en euros
    (`docs/phase0/reference-livre-eur.md`). `fx_series` est le fixing BCE (USD
    pour 1 EUR), celui qui valorise le livre. Sans taux, aucun rendement : la
    référence n'est jamais lue en dollars par repli.
    """
    closes = parse_closes(rows, until)
    levels, _, _, _ = benchmark_eur_levels(
        sorted(closes), closes, fx_series, currency=PORTFOLIO_BENCHMARK["currency"]
    )
    days = sorted(levels)
    return {b: levels[b] / levels[a] - 1.0 for a, b in zip(days, days[1:])}


# --- Le travail du soir ----------------------------------------------------------


def _plan_de_divisions(rows: Any) -> list[tuple[date, float]] | None:
    """Le plan porté par la série ELLE-MÊME. `None` : plan NON LU (D239).

    Lu dans la colonne `Stock Splits` de l'historique que `_series` vient de
    charger — donc **zéro appel sortant de plus**, et la source que le dépôt
    préfère : `get_splits` rend un plan vide pendant une panne et partiel le
    jour d'une division (D136), gardé 24 h. `load_split_map` lit encore
    `get_splits` ; ce n'est pas une seconde implémentation de l'AJUSTEMENT —
    celui-là reste `split_factor`, partagé — seulement une autre lecture du
    plan, la seule gratuite ici puisque la série est déjà en main.

    **Colonne absente ⇒ `None`, jamais « aucune division ».** D137 a mesuré ce
    que coûte le contraire sur le portefeuille réel : un facteur inconnu pris
    pour 1,0 a servi 1 294 $ là où la ligne en valait 12 942. Un plan non lu
    doit empêcher la valorisation, pas la laisser passer à l'échelle d'hier.
    """
    if not rows:
        return []
    try:
        brut = {rec["Date"]: rec["Stock Splits"] for rec in rows if rec["Stock Splits"]}
    except (KeyError, TypeError):
        return None
    return parse_splits(brut)


def base_de_la_quantite(position: Mapping[str, Any]) -> date | None:
    """Le jour où la BASE de `quantity` a été figée. `None` : base inconnue.

    **`entry_resolved_at`, et surtout PAS `entry_date`.** La distinction a
    coûté un test faux de ×4 avant d'être vue, et elle est la moitié du lot.
    `entry_price` est la clôture lue par le job du soir *au moment où il l'a
    lue* : si une division est tombée entre la séance d'entrée et cette
    lecture, la série était DÉJÀ rétro-ajustée, donc `entry_price` et la
    `quantity` qui en est tirée sont déjà dans la base d'aujourd'hui. Compter
    la division depuis `entry_date` l'aurait appliquée une seconde fois.

    Les deux colonnes sont écrites dans le MÊME `UPDATE`, sous un
    `WHERE entry_price IS NULL` : elles ne peuvent pas diverger. Une entrée
    posée sans son horodatage est donc une ligne qu'on n'a pas écrite, et sa
    base est inconnue — jamais supposée.
    """
    pose = position.get("entry_resolved_at")
    if isinstance(pose, datetime):
        return pose.date()
    if isinstance(pose, date):
        return pose
    if isinstance(pose, str) and pose:
        try:
            return datetime.fromisoformat(pose.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return None


def quantite_a_l_echelle(
    quantity: Any, plan: list[tuple[date, float]] | None, depuis: date | None
) -> float | None:
    """La quantité figée, REMISE à l'échelle de la série servie. `None` si on ignore.

    Le livre fige `quantity` à l'entrée ; la série, elle, est rétro-ajustée
    jusqu'à AUJOURD'HUI. Les deux ajustements se composent en UN SEUL facteur,
    et c'est ce qui rend le correctif court : pour une division de rapport r à
    la séance S, la clôture servie vaut `prix / r` avant S et `prix` à partir
    de S, tandis que la vraie quantité vaut `q` avant S et `q × r` après — donc
    `vraie valeur = q × r × clôture servie` **des deux côtés de S**. Le facteur
    ne dépend donc PAS de la séance valorisée, seulement du jour où la base de
    la quantité a été figée, et aucune borne haute n'est à poser (en poser une
    aurait été le réflexe, et aurait sous-valorisé du rapport entier toute
    séance antérieure à la division).

    `depuis` vient de `base_de_la_quantite`, jamais de `entry_date` : lire sa
    docstring avant de « simplifier » l'appelant.

    `split_factor` vient de `portfolio_engine`, partagé avec le portefeuille
    réel et `/portfolio/history` : la dette interdisait d'en écrire un second,
    deux implémentations du même ajustement divergeant sur le cas limite sans
    qu'aucun test ne casse — la leçon de `total_return.py`.
    """
    if quantity is None or depuis is None:
        return None
    if plan is None:
        return None
    return float(quantity) * split_factor(plan, depuis)


#: Fenêtre de rattrapage d'un jour de séance sans fixing BCE (D243).
#: Mesuré du 2015-01-01 au 2026-12-25, calendrier américain MESURÉ (les
#: jours où une clôture SPY existe) et non tabulé : **27 séances bloquées
#: sur 3 013**, soit 0,896 % et ~2,25 par an, toutes des fériés TARGET que
#: New York garde ouvert — lundi de Pâques (12), 1er mai (9), 26 décembre
#: (6), et rien d'autre. Le retard imposé par la règle « la séance suivante
#: qui a les deux » vaut **+1 jour civil dans 23 cas sur 26 et +3 au pire**
#: (férié un vendredi). Dix jours laissent trois fois cette marge, pour un
#: coût d'UN appel de plage par séance bloquée.
FIXING_LOOKAHEAD_DAYS = 10


class FundBookService:

    """Résout les entrées, les sorties, et ajoute une valorisation par ligne.

    Les dépendances sont INJECTÉES (fabrique de session, service yfinance,
    client BCE) : le script les prend sur `app.state`-équivalent, les tests
    passent des doubles. Aucune n'est importée en dur ici.
    """

    def __init__(self, session_factory: Any, yfinance: Any, ecb: Any) -> None:
        self.session_factory = session_factory
        self.yfinance = yfinance
        self.ecb = ecb

    # -- sources ------------------------------------------------------------

    async def _series(
        self, quote_symbol: str, until: date
    ) -> tuple[dict[date, float], str | None, str | None, list[tuple[date, float]] | None]:
        """Clôtures ajustées des SPLITS SEULEMENT, devise, fuseau, et le PLAN.

        `auto_adjust=False` : `entry_price` doit être ce que la ligne a COÛTÉ,
        pas un niveau de rendement total qui se réécrit à chaque détachement.
        Même convention que `/portfolio/history`, et le contraire de celle du
        benchmark — les deux sont volontairement opposées
        (cf. `CLAUDE.md`, « deux séries de prix opposées »).

        **`until` BORNE la série à la dernière séance close, et ce n'est pas une
        optimisation.** yfinance sert une barre pour la séance EN COURS, qui
        grossit à chaque requête. Sans cette borne, une exécution lancée à la
        main en pleine séance aurait gelé une **bougie partielle** comme prix
        d'entrée — un prix définitif tiré d'un chiffre qui bougeait encore, et
        rien dans la ligne écrite ne l'aurait dit. C'est le même piège que
        l'`as_of` de `/portfolio/risk`, rencontré sur un autre chemin ; le job
        du soir tourne après la clôture et ne l'aurait jamais révélé.
        """
        rows = await self.yfinance.get_history(
            quote_symbol, period=_HISTORY_PERIOD, interval="1d", auto_adjust=False
        )
        info = await self.yfinance.get_info(quote_symbol)
        currency = (info or {}).get("currency")
        tz_name = (info or {}).get("exchangeTimezoneName")
        return parse_closes(rows or [], until), currency, tz_name, _plan_de_divisions(rows)

    async def _fx_to_eur(self, currency: str | None, day: date) -> tuple[float | None, str | None]:
        """Combien d'euros vaut UNE unité de `currency` à la séance `day`.

        Le taux est le **fixing de référence de la BCE**, pas le spot : le livre
        fictif doit être reproductible pour une séance donnée, et c'est le même
        arbitrage que `/portfolio/risk` contre `/portfolio/summary` — un taux
        figé une fois publié, au prix d'un écart de fixing documenté.

        Aucun report de la veille : pas de taux ce jour-là ⇒ `None`. Un euro
        converti au taux d'un autre jour est un chiffre faux qui ressemble à un
        chiffre juste.
        """
        if currency is None:
            return None, None
        if currency.upper() == "EUR":
            return 1.0, "eur_native"
        if currency.upper() != "USD":
            return None, None
        rates = await self.ecb.get_eurusd_reference_rates(day, day)
        usd_per_eur = (rates or {}).get(day.isoformat())
        if not usd_per_eur:
            return None, None
        return 1.0 / float(usd_per_eur), "ecb_reference_rate"

    async def _seance_convertible(
        self, currency: str | None, day: date, sessions: Iterable[date]
    ) -> tuple[date | None, float | None, str | None]:
        """La séance à retenir pour `day` : elle-même, ou la suivante qui a LES DEUX.

        Rend `(séance, taux, source)`, ou `(None, None, None)` quand aucune
        séance servie n'est convertible — l'appelant met alors la ligne en
        attente, et elle se débloquera d'elle-même au passage suivant.

        **Le piège, et c'est la moitié du lot : « ce jour n'a pas de fixing » et
        « la BCE ne répond pas » se lisent IDENTIQUEMENT** — `get_reference_rates`
        rend `None` dans les deux cas. Avancer la séance sur une panne poserait
        l'entrée bien plus loin que sa vraie séance, en silence, et c'est
        exactement le chiffre faux qui ressemble à un chiffre juste que
        `_fx_to_eur` refuse déjà de fabriquer par report de la veille.

        **La protection est STRUCTURELLE, et c'est mieux qu'un discriminant.**
        Un discriminant explicite a été écrit ici — « l'absence est acquise
        quand un jour postérieur porte un fixing » — puis RETIRÉ, parce qu'un
        défi a montré qu'il ne tenait rien : le supprimer ne faisait tomber
        aucun test, et la relecture a dit pourquoi. La fenêtre commence à `day`,
        dont on sait déjà qu'il n'a pas de fixing ; elle ne peut donc contenir
        que des jours POSTÉRIEURS, et elle est vide exactement quand aucun
        postérieur n'est publié — cas où la boucle ne trouve rien de toute
        façon. Le discriminant était du code mort portant un commentaire
        rassurant, ce qui est pire que pas de code du tout.

        Ce qui protège réellement est ailleurs et tient en une phrase : **on ne
        se déplace que sur une séance dont le fixing a été LU**, jamais sur la
        séance suivante au prétexte qu'elle suit. Une BCE muette rend une
        fenêtre vide, donc aucune séance ne qualifie, donc on attend.
        """
        taux, source = await self._fx_to_eur(currency, day)
        if taux is not None:
            return day, taux, source
        if currency is None or currency.upper() not in BOOK_CURRENCIES:
            return None, None, None
        if currency.upper() == "EUR":  # pragma: no cover - `_fx_to_eur` l'a rendu
            return None, None, None

        fin = day + timedelta(days=FIXING_LOOKAHEAD_DAYS)
        publies = await self.ecb.get_eurusd_reference_rates(day, fin) or {}
        for suivante in sorted(j for j in sessions if day < j <= fin):
            cours = publies.get(suivante.isoformat())
            if cours:
                return suivante, 1.0 / float(cours), "ecb_reference_rate"
        # Aucune séance servie n'atterrit dans la fenêtre avec un fixing lu :
        # on attend, plutôt que d'élargir au hasard. C'est aussi le chemin que
        # prend une BCE muette, et c'est voulu — les deux cas se lisent
        # identiquement dans la réponse, et la réponse prudente est la même.
        return None, None, None

    # -- le job --------------------------------------------------------------

    async def run_evening(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Une passe du soir. Rend un compte-rendu, ne lève que si la base est muette.

        L'ordre compte : entrées d'abord, sorties ensuite, valorisation en
        dernier. Une ligne entrée ce soir doit porter sa première valorisation
        le même soir, sinon sa séance d'entrée manquerait dans la série et le
        premier rendement du livre couvrirait deux séances.
        """
        moment = now or datetime.now(tz=timezone.utc)
        session_date = last_closed_session_date(moment)
        proposals, positions, valuations = await read_rows(self.session_factory)
        by_id = {p["id"]: p for p in proposals}

        report: dict[str, Any] = {
            "session_date": session_date.isoformat(),
            "entries_resolved": 0,
            "entries_pending": 0,
            "exits_resolved": 0,
            "valuations_written": 0,
            "positions_unvalued": 0,
            "positions_without_split_plan": 0,
            "split_factors_applied": {},
            "pending_reasons": {},
            "symbols_without_series": [],
            # D243 : une séance sans fixing BCE reporte l'entrée (ou la sortie)
            # sur la suivante qui a les deux. Un report SILENCIEUX serait une
            # entrée datée d'un autre jour que celui que la règle annonce.
            "sessions_deferred_for_fixing": 0,
        }

        _Serie = tuple[dict[date, float], str | None, str | None, list[tuple[date, float]] | None]
        series_cache: dict[str, _Serie] = {}

        async def series_for(quote_symbol: str) -> _Serie:
            if quote_symbol not in series_cache:
                try:
                    series_cache[quote_symbol] = await self._series(quote_symbol, session_date)
                except Exception as e:  # noqa: BLE001
                    logger.warning("livre fictif : série %s indisponible (%s)", quote_symbol, e)
                    # Plan `None` et non `[]` : la série n'a pas été lue, donc le
                    # plan non plus. `[]` dirait « aucune division » (D137).
                    series_cache[quote_symbol] = ({}, None, None, None)
            return series_cache[quote_symbol]

        for position in _typed_positions(positions):
            quote_symbol = position.get("quote_symbol") or ""
            closes, currency, tz_name, plan = await series_for(quote_symbol)
            if not closes and quote_symbol not in report["symbols_without_series"]:
                report["symbols_without_series"].append(quote_symbol)

            # 1. l'entrée, si elle n'est pas déjà posée
            if position.get("entry_price") is None:
                reason = await self._resolve_entry(
                    position,
                    by_id.get(position.get("proposal_id")),
                    closes,
                    currency,
                    tz_name,
                    moment,
                    report,
                )
                if reason is None:
                    report["entries_resolved"] += 1
                    position = await self._reread(position["id"]) or position
                else:
                    report["entries_pending"] += 1
                    report["pending_reasons"][reason] = (
                        report["pending_reasons"].get(reason, 0) + 1
                    )
                    continue

            # 2. la sortie, si une proposition EXIT l'attend
            if position.get("exit_proposal_id") and position.get("exit_price") is None:
                if await self._resolve_exit(
                    position,
                    by_id.get(position["exit_proposal_id"]),
                    closes,
                    currency,
                    tz_name,
                    moment,
                    report,
                ):
                    report["exits_resolved"] += 1
                    position = await self._reread(position["id"]) or position

            # 3. la valorisation de la SÉANCE D'ENTRÉE, quand elle n'est pas
            #    celle du jour. Elle vaut le coût de la ligne, donc elle
            #    n'apporte aucun rendement — mais c'est le POINT DE DÉPART de
            #    la série, et sans elle la ligne commence à exister la séance
            #    suivante. Le cas arrive dès qu'une proposition est faite un
            #    soir et valorisée le lendemain, c'est-à-dire tout le temps.
            entry_date = position.get("entry_date")
            if entry_date is not None and entry_date != session_date:
                if (
                    await self._append_valuation(
                        position, closes, currency, entry_date, plan, report
                    )
                    == "written"
                ):
                    report["valuations_written"] += 1

            # 4. la valorisation de la séance du jour
            outcome = await self._append_valuation(
                position, closes, currency, session_date, plan, report
            )
            if outcome == "written":
                report["valuations_written"] += 1
            elif outcome == "no_split_plan":
                # Exposée, clôture servie, mais le facteur de division est
                # INCONNU : la ligne n'est pas valorisée plutôt que valorisée
                # à l'échelle d'avant la division (D137).
                report["positions_without_split_plan"] += 1
                report["positions_unvalued"] += 1
            elif outcome == "no_close":
                # Exposée, mais sans clôture servie à cette date : la ligne est
                # NOMMÉE comme non valorisée plutôt que comblée par la veille.
                report["positions_unvalued"] += 1

        return report

    async def _reread(self, position_id: int) -> dict[str, Any] | None:
        async with self.session_factory() as session:
            row = (
                await session.execute(
                    select(FundPosition).where(FundPosition.id == position_id)
                )
            ).scalar_one_or_none()
        if row is None:
            return None
        return _typed_positions([row.to_dict()])[0]

    async def _resolve_entry(
        self,
        position: Mapping[str, Any],
        proposal: Mapping[str, Any] | None,
        closes: Mapping[date, float],
        currency: str | None,
        tz_name: str | None,
        moment: datetime | None = None,
        report: dict[str, Any] | None = None,
    ) -> str | None:
        """Pose l'entrée, ou rend la RAISON pour laquelle elle attend encore.

        Les quatre raisons sont disjointes et servies telles quelles : une
        attente normale (la clôture n'a pas eu lieu), un défaut de données (pas
        de série), un taux non lu et une limite assumée (devise non
        convertible) ne se lisent pas de la même façon, et un seul `pending`
        les confondrait.
        """
        if currency is None or currency.upper() not in BOOK_CURRENCIES:
            await self._set_pending(position["id"], PENDING_REASON_FX_UNSUPPORTED)
            return PENDING_REASON_FX_UNSUPPORTED
        if not closes:
            await self._set_pending(position["id"], PENDING_REASON_PRICE_UNAVAILABLE)
            return PENDING_REASON_PRICE_UNAVAILABLE

        recorded_at = as_utc(
            _parse_instant(proposal.get("recorded_at")) if proposal else None
        )
        if recorded_at is None:
            await self._set_pending(position["id"], PENDING_REASON_PRICE_UNAVAILABLE)
            return PENDING_REASON_PRICE_UNAVAILABLE

        day = entry_session(recorded_at, closes.keys(), tz_name)
        if day is None:
            await self._set_pending(position["id"], PENDING_REASON_NO_SESSION_YET)
            return PENDING_REASON_NO_SESSION_YET

        # D243 : une séance américaine sans fixing BCE (27 sur 3 013 mesurées,
        # toutes des fériés TARGET que New York garde ouvert) immobilisait la
        # ligne POUR TOUJOURS — `entry_session` rendant la même séance à chaque
        # passage, le lendemain reposait exactement la même question.
        retenue, fx_rate, fx_source = await self._seance_convertible(
            currency, day, closes.keys()
        )
        if retenue is None or fx_rate is None:
            # La devise est déjà dans `BOOK_CURRENCIES` : seul le taux manque
            # (D240). `get_reference_rates` rend `None` pour une BCE muette
            # comme pour un jour sans fixing, la raison ne dit que ce qu'on sait.
            await self._set_pending(position["id"], PENDING_REASON_FX_RATE_UNAVAILABLE)
            return PENDING_REASON_FX_RATE_UNAVAILABLE
        if retenue != day and report is not None:
            report["sessions_deferred_for_fixing"] += 1
        day = retenue

        price = closes[day]
        notional = (proposal or {}).get("notional_eur")
        quantity = quantity_for(float(notional or 0.0), price, fx_rate)
        if quantity is None:
            await self._set_pending(position["id"], PENDING_REASON_PRICE_UNAVAILABLE)
            return PENDING_REASON_PRICE_UNAVAILABLE

        async with self.session_factory() as session:
            # `entry_price IS NULL` dans le WHERE : c'est l'écriture-une-seule-fois,
            # portée par la requête et non par une relecture préalable — deux
            # passes concurrentes ne peuvent pas réviser un prix d'entrée.
            await session.execute(
                update(FundPosition)
                .where(FundPosition.id == position["id"], FundPosition.entry_price.is_(None))
                .values(
                    currency=currency.upper(),
                    entry_date=day,
                    entry_price=price,
                    entry_fx_rate_to_eur=fx_rate,
                    entry_fx_source=fx_source,
                    quantity=quantity,
                    # L'INSTANT DU JOB, pas l'horloge murale (D239). Ce champ
                    # date la BASE de `quantity` : c'est lui que
                    # `base_de_la_quantite` relit pour savoir quelles divisions
                    # la série a absorbées depuis. Le prendre sur l'horloge
                    # pendant que la séance vient de `now` ferait porter au
                    # même enregistrement deux horloges différentes — et
                    # rendrait le facteur de division intestable. En
                    # production les deux coïncident (`now` vaut `None`).
                    entry_resolved_at=moment or datetime.now(tz=timezone.utc),
                    pending_reason=None,
                )
            )
            await session.commit()
        return None

    async def _resolve_exit(
        self,
        position: Mapping[str, Any],
        proposal: Mapping[str, Any] | None,
        closes: Mapping[date, float],
        currency: str | None,
        tz_name: str | None,
        moment: datetime | None = None,
        report: dict[str, Any] | None = None,
    ) -> bool:
        """Pose la sortie à la première clôture APRÈS la proposition `EXIT`.

        La même règle que l'entrée, et pour la même raison : une sortie datée
        de la clôture qui précède l'ordre vendrait au prix d'hier, c'est-à-dire
        avec la connaissance de la séance qui a motivé la vente.
        """
        recorded_at = as_utc(
            _parse_instant(proposal.get("recorded_at")) if proposal else None
        )
        if recorded_at is None or not closes:
            return False
        day = entry_session(recorded_at, closes.keys(), tz_name)
        if day is None:
            return False
        # D243, même règle qu'à l'entrée : un jour sans fixing BCE ne doit pas
        # immobiliser la sortie. La jambe de sortie ne sert AUCUN motif
        # d'attente — `pending_reason` est gardé par `entry_price IS NULL` et ne
        # peut pas en porter un second ; servir ce motif demande une colonne,
        # donc un `ALTER TABLE` sur une table peuplée, inscrit à part.
        retenue, fx_rate, _ = await self._seance_convertible(
            currency, day, closes.keys()
        )
        if retenue is None or fx_rate is None:
            return False
        if retenue != day and report is not None:
            report["sessions_deferred_for_fixing"] += 1
        day = retenue
        async with self.session_factory() as session:
            await session.execute(
                update(FundPosition)
                .where(FundPosition.id == position["id"], FundPosition.exit_price.is_(None))
                .values(
                    exit_date=day,
                    exit_price=closes[day],
                    exit_fx_rate_to_eur=fx_rate,
                    # L'INSTANT DU JOB (D275), même raison qu'à l'entrée : ce
                    # champ date la base de `exit_price`, et le prendre sur
                    # l'horloge murale pendant que la séance vient de `now`
                    # faisait porter au même enregistrement deux horloges.
                    # Mesuré avant correctif : `exit_date` au 2026-10-21 et
                    # `exit_resolved_at` au 2026-12-25.
                    exit_resolved_at=moment or datetime.now(tz=timezone.utc),
                )
            )
            await session.commit()
        return True

    async def _set_pending(self, position_id: int, reason: str) -> None:
        """Écrit la raison d'attente, et SEULEMENT sur une position sans entrée."""
        async with self.session_factory() as session:
            await session.execute(
                update(FundPosition)
                .where(FundPosition.id == position_id, FundPosition.entry_price.is_(None))
                .values(pending_reason=reason)
            )
            await session.commit()

    async def _append_valuation(
        self,
        position: Mapping[str, Any],
        closes: Mapping[date, float],
        currency: str | None,
        session_date: date,
        plan: list[tuple[date, float]] | None = None,
        report: dict[str, Any] | None = None,
    ) -> str:
        """Ajoute la valorisation de `session_date`, et DIT ce qu'elle a fait.

        Quatre issues, et les quatre comptent différemment dans le
        compte-rendu — un booléen les aurait confondues, et « déjà valorisée »
        se serait lu comme « n'a pas pu l'être » à chaque relance :

        - `not_exposed` — la ligne n'est pas encore entrée, ou est sortie avant
          cette séance. Normal.
        - `no_close` — exposée, mais aucune clôture servie à cette date. C'est
          le seul cas qui mérite d'être compté : **aucun report de la veille**,
          et la séance sera écartée de la série de rendements.
        - `exists` — déjà valorisée. Normal, et c'est l'idempotence.
        - `written` — une ligne de plus.

        **Cinq depuis D239**, et la cinquième ne pouvait pas se replier sur une
        des quatre : `no_split_plan` — exposée, clôture servie, mais le facteur
        de division inconnu. La compter en `no_close` aurait dit « pas de prix »
        là où le prix est là et c'est son ÉCHELLE qu'on ignore.
        """
        # La règle d'exposition vient de `fund_scorecard.exposed_on` — celle
        # qui décide aussi quelles lignes une séance doit porter pour que son
        # total soit complet. En écrire une seconde ici ferait divergier le job
        # et la série sur le cas limite (la séance de SORTIE, incluse des deux
        # côtés) sans qu'aucun test ne casse.
        if not exposed_on(position, session_date):
            return "not_exposed"
        close = closes.get(session_date)
        if close is None:
            return "no_close"

        # D239 : la quantité est figée à l'entrée, la clôture est rétro-ajustée
        # des divisions. Les croiser telles quelles rend un P&L faux DU RAPPORT —
        # un facteur dix sur un 10:1 — et `pnl_eur` reste plausible. C'est mot
        # pour mot le piège que `CLAUDE.md` nomme deux fois. Rien n'était faux
        # au moment du correctif, le livre étant vide : c'est ce qui en faisait
        # le bon moment, puisqu'aucune ligne déjà écrite n'est à reprendre.
        quantity = position.get("quantity")
        a_l_echelle = quantite_a_l_echelle(quantity, plan, base_de_la_quantite(position))
        if quantity is not None and a_l_echelle is None:
            return "no_split_plan"
        if report is not None and a_l_echelle is not None and quantity is not None:
            facteur = a_l_echelle / float(quantity) if float(quantity) else 1.0
            if abs(facteur - 1.0) > 1e-9:
                # Un facteur appliqué en silence serait un P&L divisé par dix
                # sans trace. Le rapport du job le NOMME, par symbole.
                report["split_factors_applied"][position.get("quote_symbol") or "?"] = facteur

        fx_rate, _ = await self._fx_to_eur(currency, session_date)
        value_eur = (
            a_l_echelle * close * fx_rate
            if a_l_echelle is not None and fx_rate is not None
            else None
        )
        entry_price = position.get("entry_price")
        entry_fx = position.get("entry_fx_rate_to_eur")
        cost_eur = (
            float(quantity) * float(entry_price) * float(entry_fx)
            if quantity is not None and entry_price is not None and entry_fx is not None
            else None
        )
        pnl = value_eur - cost_eur if value_eur is not None and cost_eur is not None else None

        async with self.session_factory() as session:
            exists = (
                await session.execute(
                    select(FundValuation.id).where(
                        FundValuation.position_id == position["id"],
                        FundValuation.session_date == session_date,
                    )
                )
            ).scalar_one_or_none()
            if exists is not None:
                return "exists"
            await session.execute(
                insert(FundValuation).values(
                    position_id=position["id"],
                    session_date=session_date,
                    close_native=close,
                    currency=(currency or "").upper() or "UNKNOWN",
                    fx_rate_to_eur=fx_rate,
                    value_eur=value_eur,
                    cost_eur=cost_eur,
                    pnl_eur=pnl,
                )
            )
            await session.commit()
        return "written"


def _parse_instant(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw
    try:
        return datetime.fromisoformat(str(raw))
    except ValueError:
        return None
