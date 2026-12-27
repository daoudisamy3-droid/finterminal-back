"""Orchestration et cache des trois blocs « cher ou pas cher ».

La logique est PURE et vit dans `relative_valuation`. Ce module ne fait que
rassembler ses entrées — toutes déjà servies ailleurs — et les cacher :

1. **`EDGARService.get_fundamentals_long`** — même gate de couverture, même
   devise de présentation, mêmes déduplications. Aucune série n'est recalculée.
2. **yfinance**, par le chemin déjà éprouvé par `/quality` : `quality.load_market`
   est APPELÉE, pas recopiée. C'est elle qui rend la clôture `auto_adjust=False`
   (ajustée des splits, pas des dividendes — une capitalisation est un prix
   coté, pas un rendement total) et le plan de splits.
3. **la table `universe`** pour les pairs et le secteur — aucun appel externe.
4. **l'API SEC `frames`** pour les percentiles sectoriels, via `sec_frames`.

Trois caches, trois TTL, trois raisons
--------------------------------------
Les deux durées de 24 h tombent à dix minutes quand un prix ou des comptes ont
manqué pour une cause passagère (`input_unavailable`, D136).

- `relative_valuation` (24 h) porte les blocs 1 ET 2 dans UNE entrée : ils
  lisent exactement les mêmes entrées (fondamentaux + série de clôtures +
  splits), et deux entrées auraient payé deux fois la série `period="max"`.
  24 h et pas 7 jours pour la raison de `/quality` : **deux caches qui se
  superposent MULTIPLIENT leurs retards**, et celui-ci se pose sur les 7 jours
  de `fundamentals_long`. Le payload porte `price_date`, donc la fraîcheur du
  cours est lisible et jamais devinée.
- `relative_valuation_peers` (24 h) : dix pairs à charger, 15,1 s à froid
  mesurées. Le contenu ne bouge qu'avec les cours, à la même cadence que le
  bloc courant qu'il compare.
- `sector_frames` (7 jours) : un cadre annuel ne change que quand de nouveaux
  10-K arrivent, et un quartile sectoriel calculé sur 200 à 700 sociétés ne
  bouge pas d'une poignée de dépôts. Sept jours, c'est aussi ce qui évite de
  retélécharger 4 Mo de cadres à chaque consultation.

`_relative_valuation_payload` remplit les deux premiers blocs et les deux
routes le découpent : le payload complet est caché, la coupe `years` se fait à
la SORTIE, comme `/quality`, pour ne pas multiplier les clés.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

from sqlalchemy import select

from app.cache import Cache
from app.config import CACHE_TTL
from app.db.database import release_session
from app.db.models import Universe
from app.exceptions import OutOfCoverageError, TickerNotFoundError
from app.services import quality, relative_valuation, sec_frames, xbrl_facts

logger = logging.getLogger(__name__)

# Version de FORME des payloads `/shareholder-returns` et `/valuation-bands`,
# dans la clé de cache. Toute évolution de forme OU de contenu servi (formule,
# garde de signe, concept d'actions retenu) la bumpe : sans ça, un ticker déjà
# chaud servirait l'ancien calcul pendant tout le TTL.
# `v2` : `cik_source` entre dans le payload — le CIK servi peut ne plus être
# celui de `company_tickers.json` (cf. `app/services/cik_resolution.py`), et un
# multiple qui ne nomme pas son entité est inutilisable. Même raison que
# `/quality`. La PR #123 avait laissé cette constante à `v1` faute de
# changement de contenu ; ici la FORME change pour tous les émetteurs.
# `v3` : le PRIX servi change. Le multiple courant était calculé sur
# `closes[-1]`, c'est-à-dire la dernière LIGNE de la série — donc la barre en
# cours pendant une séance — sous les étiquettes `price_series:
# "close_split_adjusted_only"` et `price_date`. Il est désormais borné à la
# dernière séance CLOSE (`relative_valuation.price_cutoff`), et `price_basis`
# gagne `session_boundary` et `price_cutoff` : forme ET contenu changent.
# **Le bump est obligatoire ici et pas facultatif** : cette clé ne porte
# AUCUNE date de séance, contrairement à `portfolio:risk` et
# `ticker:volatility*`, et le TTL vaut 24 h. Sans bump, tout ticker déjà chaud
# aurait servi l'ancien prix pendant toute cette durée — la leçon #158 -> #159.
# `v4` : les fondamentaux lus passent en v10 (D72) : les bandes de `KEX`
# avaient pour minimum un P/E de 0,038 (2019), et la dilution d'`AXGN` sortait
# −99,9 % puis +111 316 %.
# `v5` : les fondamentaux lus passent en v11 (D73) : l'exercice 2025 de `MPWR`
# était daté du 31/03/2025 et valorisé au cours de ce jour (579,98 $).
# `v6` : une réponse sans prix ne vit plus 24 h et nomme l'amputation (D136).
# `v7` : une série divisée avant de porter sa division est refusée (D144) : la
# capitalisation de `RC` est sortie à 725 M$ pour 80 M$ le 08/12, gardée 24 h.
# `v8` : les fondamentaux lus passent en v14 (D160) : la capitalisation de Boeing
# est prise sur la moyenne diluée, plus sur ses actions émises.
# `v9` : `current.market_cap_check` entre (D163).
# `v10` : les fondamentaux lus passent en v15 (D166) : `BSX` a ses multiples.
# `v11` : les deux ratios ne nomment plus que les postes qu'ils lisent (D168).
# `v12` : les fondamentaux lus passent en v16 (D224), la dette entre dans l'EV.
# `v13` : les fondamentaux lus passent en v17 (D226), des exercices effacés reviennent.
# `v14` : les fondamentaux lus passent en v18 (D224-2), la dette entre dans l'EV.
# `v15` : le multiple sur douze mois et son percentile entrent (D228).
# `v16` : `earnings_check` entre sur l'exercice et sur douze mois (D228-3).
# `v17` : les fondamentaux lus passent en v20 (D234), PepsiCo a ses douze mois.
# `v18` : le plan de divisions n'est plus chargé quand la base de prix est
#         inutilisable (D277) — ligne ajoutée après coup, D277 avait bumpé sans.
# `v19` : la limite de `shares_change_pct` est nommée à côté du percentile (D278)
#         — ligne ajoutée après coup elle aussi.
# `v20` : le décompte des dénominateurs minuscules est ventilé PAR SECTEUR, et le
#         caveat porte l'ampleur MESURÉE de leur effet sur le rang (D283).
RELATIVE_VALUATION_CACHE_VERSION = "v20"
# `v2` : `/peers` ne choisit plus ses pairs par ordre alphabétique mais par
# proximité de capitalisation, donc la LISTE change, donc les médianes et les
# primes changent. Sans ce bump, tout ticker déjà chaud aurait servi l'ancienne
# comparaison pendant les 24 h du TTL — le P/B d'AAPL est passé de +3 769,7 % à
# +702,9 % sur la mesure du 2026-09-19, et c'est exactement le genre d'écart
# qu'un cache non bumpé rend invisible.
# `v3` : même raison, portée aux ONZE émetteurs du bloc. `current_multiples`
# borne désormais son prix, donc les quatre multiples de la cible, ceux de
# chaque pair, les médianes et les primes en % changent tous.
# Pas de bump pour D72 : un multiple courant lit le DERNIER exercice, et un
# redépôt est toujours postérieur à l'exercice qu'il redépose.
# `v4` : chaque multiple porte `target_reason` (D94) ; une entrée chaude `v3`
# serait restée muette 24 h.
# `v5` : même raison que `v6` ci-dessus, et `peers_not_comparable` entre (D136).
# `v6` : même raison que `v7` ci-dessus (D144).
# `v7` : même raison que `v8` ci-dessus, le dernier exercice étant touché (D160).
# `v8` : `market_cap_checks` entre (D163).
# `v9` : même raison que `v10` ci-dessus, pour la cible et pour chaque pair (D166).
# `v10` : même raison que `v12` ci-dessus, pour la cible et pour chaque pair (D224).
# `v11` : même raison que `v13` ci-dessus, pour la cible et pour chaque pair (D226).
# `v12` : même raison que `v14` ci-dessus, pour la cible et pour chaque pair (D224-2).
# `v13` : la comparaison sur douze mois entre, dans `ttm` (D228-2).
# `v14` : `ttm.earnings_checks` entre, cible et pairs (D228-3).
# `v15` : même raison que `v17` ci-dessus, pour la cible et pour chaque pair (D234).
PEERS_CACHE_VERSION = "v15"

# Plafond de pairs chargés. `/peers` en rend dix au maximum ; on les prend
# tous, mais le nombre est ici pour que le coût soit borné par une constante
# nommée et pas par un effet de bord de l'autre module.
PEERS_MAX_LOADED = 10

# Les cadres SEC nécessaires aux percentiles sectoriels. **Un cadre par TAG,
# et les tags sont les CHAÎNES d'`xbrl_facts`, coalescées dans le même ordre
# de priorité sémantique.** Ce n'est pas du zèle : mesuré le 2026-09-18,
# `PaymentsOfDividends` seul ne couvre que 944 sociétés sur CY2024 parce que
# la majorité des émetteurs tague `PaymentsOfDividendsCommonStock`. Un
# percentile sectoriel bâti sur le seul premier tag aurait été calculé sur un
# dixième du secteur, sans que rien ne le dise.
#
# Les chaînes sont IMPORTÉES de `CONCEPTS`, jamais recopiées : le jour où un
# tag entre dans une chaîne, il entre ici aussi.
SECTOR_CONCEPTS: tuple[tuple[str, str, str, str], ...] = (
    ("dividends_paid", "dividends", "USD", "annual"),
    ("net_income", "net_income", "USD", "annual"),
    ("operating_cash_flow", "operating_cash_flow", "USD", "annual"),
    ("capex", "capex", "USD", "annual"),
    ("shares_outstanding_end", "shares", "shares", "instant"),
)


async def _load_inputs(symbol: str, edgar: Any, yfsvc: Any) -> tuple[dict, dict]:
    """Fondamentaux + bloc de marché. `load_market` de `/quality`, pas une copie."""
    fundamentals = await edgar.get_fundamentals_long(symbol)
    market = await _load_market(symbol.upper(), fundamentals, yfsvc)
    return fundamentals, market


async def _load_market(symbol: str, fundamentals: dict, yfsvc: Any) -> dict:
    """Bloc de marché, sans les deux court-circuits de `/quality`.

    `quality.load_market` saute le chargement pour un bilan NON CLASSÉ, parce
    qu'aucun de ses scores n'est servi à une banque. Ici c'est faux : JPM a un
    P/E, un P/B et un rendement pour l'actionnaire parfaitement définis. On
    garde donc le second court-circuit (déposant non domestique — pas de ratio
    d'ADR, donc aucun multiple possible) et on retire le premier.
    """
    if not relative_valuation.is_domestic_filer(fundamentals):
        # D277 : le plan des divisions se charge QUAND MÊME. Il ne dépend
        # d'aucun prix, et sans lui la dilution sort `null` sur les 20
        # déposants 20-F/40-F du panel de 50. Le statut reste distinct de
        # `loaded`, donc aucun multiple ne devient calculable au passage ;
        # `reason` garde ADR_BASIS_UNKNOWN, la raison que les multiples
        # servent déjà, pour que le refus ne change pas de nom.
        plan = await quality.load_splits_only(symbol, yfsvc)
        return {**plan, "reason": relative_valuation.ADR_BASIS_UNKNOWN}
    return await quality.load_prices(symbol, yfsvc)


async def _core(symbol: str, edgar: Any, yfsvc: Any) -> dict[str, Any]:
    """Blocs 1 et 2, cachés ensemble sous une clé versionnée."""
    cache: Cache = edgar.cache
    key = Cache.build_key(
        "relative_valuation", symbol.upper(), RELATIVE_VALUATION_CACHE_VERSION
    )
    payload = await cache.get(key)
    if payload is None:
        fundamentals, market = await _load_inputs(symbol, edgar, yfsvc)
        payload = {
            "entity_name": fundamentals.get("entity_name"),
            "cik": fundamentals.get("cik"),
            # Provenance du CIK — cf. `app/services/cik_resolution.py`.
            "cik_source": fundamentals.get("cik_source"),
            "taxonomy": fundamentals.get("taxonomy"),
            "shareholder_returns": relative_valuation.compute_shareholder_returns(
                fundamentals, market
            ),
            "valuation_bands": relative_valuation.compute_valuation_bands(
                fundamentals, market
            ),
            "computed_at": date.today().isoformat(),
        }
        await cache.set(key, payload, quality.market_ttl(market, "relative_valuation"))
    return payload


def _cut(block: dict[str, Any], years: int | None, key: str) -> dict[str, Any]:
    if years is None:
        return block
    served = block[key][: max(years, 0)]
    coverage = {**block["coverage"], "years_served": len(served)}
    return {**block, key: served, "coverage": coverage}


async def get_shareholder_returns(
    symbol: str, edgar: Any, yfsvc: Any, years: int | None = None
) -> dict[str, Any]:
    """Payload `/shareholder-returns` d'un ticker."""
    core = await _core(symbol, edgar, yfsvc)
    return {
        "entity_name": core["entity_name"],
        "cik": core["cik"],
        "cik_source": core.get("cik_source"),
        "taxonomy": core["taxonomy"],
        "computed_at": core["computed_at"],
        **_cut(core["shareholder_returns"], years, "years"),
    }


async def get_valuation_bands(
    symbol: str, edgar: Any, yfsvc: Any, years: int | None = None
) -> dict[str, Any]:
    """Payload `/valuation-bands` d'un ticker.

    `years` coupe l'HISTORIQUE servi, jamais la distribution : les quartiles et
    le percentile courant restent ceux de l'histoire COMPLÈTE. Couper les deux
    rendrait un « percentile sur 10 ans » qui change de sens avec un paramètre
    d'affichage — le pire des deux mondes.
    """
    core = await _core(symbol, edgar, yfsvc)
    return {
        "entity_name": core["entity_name"],
        "cik": core["cik"],
        "cik_source": core.get("cik_source"),
        "taxonomy": core["taxonomy"],
        "computed_at": core["computed_at"],
        **_cut(core["valuation_bands"], years, "history"),
    }


# ---------------------------------------------------------------------------
# Bloc 3 — pairs
# ---------------------------------------------------------------------------


async def _current_blocks(
    symbol: str, edgar: Any, yfsvc: Any
) -> tuple[
    dict[str, dict[str, Any]], int, dict[str, Any],
    tuple[dict[str, Any], str | None, dict[str, Any]],
]:
    """Multiples courants d'un émetteur, la durée de cache qu'ils autorisent, sa
    capitalisation confrontée à celle de la cotation (D163), et ses multiples sur
    douze mois avec la fin de leur fenêtre (D228-2) et le contrôle du bénéfice (D228-3).

    Ne lève jamais : quatre `null` sur échec. Un émetteur sans comptes XBRL
    (`CBRS`) l'est encore demain et garde 24 h ; une SEC muette, dix minutes.
    """
    family = "relative_valuation_peers"
    try:
        fundamentals, market = await _load_inputs(symbol, edgar, yfsvc)
    except Exception as e:  # noqa: BLE001
        logger.info("Pair %s non chargeable : %s", symbol, e)
        lasting = isinstance(e, (OutOfCoverageError, TickerNotFoundError))
        missing = {"value": None, "reason": relative_valuation.ISSUER_DATA_UNAVAILABLE}
        return (
            {name: missing for name in relative_valuation.MULTIPLE_DEFINITIONS},
            CACHE_TTL[family if lasting else "input_unavailable"],
            relative_valuation.current_market_cap_check({}, None),
            (
                {name: missing for name in relative_valuation.TTM_INPUTS},
                None,
                relative_valuation.earnings_check(None, None, missing["reason"]),
            ),
        )
    return (
        relative_valuation.current_multiple_blocks(fundamentals, market),
        quality.market_ttl(market, family),
        relative_valuation.current_market_cap_check(fundamentals, market),
        relative_valuation.current_ttm_blocks(fundamentals, market),
    )


def _ttm_comparison(
    selected: list[str], loaded: list[tuple[dict[str, Any], str | None, dict[str, Any]]],
    fiscal: list[dict[str, dict[str, Any]]],
) -> dict[str, Any]:
    """La même comparaison, cible ET pairs sur douze mois (D228-2).

    `peers_left_out` nomme les pairs présents dans la médiane de l'exercice et
    absents de celle-ci : les deux médianes ne portent pas toujours sur la même liste.
    """
    (target, target_end, target_check), peers = loaded[0], dict(zip(selected, loaded[1:]))
    return {
        "window_ends": {"target": target_end, "peers": {s: end for s, (_, end, _) in peers.items()}},
        # Un P/E flatté l'est aussi dans la médiane : le drapeau suit chaque pair (D228-3).
        "earnings_checks": {
            "target": target_check,
            "peers": {
                s: {k: check[k] for k in ("net_exceeds_operating", "reason")}
                for s, (_, _, check) in peers.items()
            },
        },
        "multiples": {
            name: {
                **block,
                "peers_left_out": {
                    s: peers[s][0][name]["reason"]
                    for s, year in zip(selected, fiscal[1:])
                    if year[name]["value"] is not None and peers[s][0][name]["value"] is None
                },
            }
            for name, block in relative_valuation.peer_comparison(
                {name: b["value"] for name, b in target.items()},
                {s: {name: b["value"] for name, b in r.items()} for s, (r, _, _) in peers.items()},
                {name: b["reason"] for name, b in target.items()},
                relative_valuation.TTM_INPUTS,
            ).items()
        },
    }


async def load_peer_block(
    symbol: str,
    peers: list[str],
    edgar: Any,
    yfsvc: Any,
    selection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Médiane des pairs sur les quatre multiples, et prime ou décote.

    Les pairs sont chargés EN PARALLÈLE : le budget SEC reste tenu par
    `SEC_LIMITER`, qui sérialise les appels quoi qu'il arrive, et les appels
    yfinance passent par `asyncio.to_thread`. Mesuré à froid en séquentiel :
    15,1 s pour dix pairs, dont 2,6 s de SEC et 12,4 s de yfinance.

    `selection` est le bloc que `/peers` a servi : il est RECOPIÉ ici, sans être
    recalculé. Une prime face à une médiane de pairs ne se lit pas sans savoir
    comment la liste a été bâtie — critère, effectif avant et après filtrage,
    candidats écartés faute de capitalisation connue. C'est la même raison qui
    fait passer `peers_requested` dans le payload depuis la v1, poussée jusqu'au
    bout : le nombre servi devient auditable sans relire le dépôt.
    """
    cache: Cache = edgar.cache
    key = Cache.build_key("relative_valuation_peers", symbol.upper(), PEERS_CACHE_VERSION)
    cached = await cache.get(key)
    if cached is not None:
        return cached

    selected = peers[:PEERS_MAX_LOADED]
    loaded = await asyncio.gather(
        *(_current_blocks(s, edgar, yfsvc) for s in (symbol, *selected))
    )
    results = [blocks for blocks, _, _, _ in loaded]
    values = [{name: b["value"] for name, b in r.items()} for r in results]
    target, peer_values = values[0], dict(zip(selected, values[1:]))

    comparison = relative_valuation.peer_comparison(
        target, peer_values, {name: b["reason"] for name, b in results[0].items()}
    )
    served = sum(1 for b in comparison.values() if b["peer_median"] is not None)
    peer_checks = {s: check for s, (_, _, check, _) in zip(selected, loaded[1:])}
    block = {
        "status": (
            relative_valuation.COMPUTED if served == len(comparison)
            else relative_valuation.PARTIAL if served
            else relative_valuation.MISSING_INPUTS
        ),
        "peers_requested": selected,
        "peers_comparable": sorted(
            s for s, v in peer_values.items() if any(x is not None for x in v.values())
        ),
        # Un pair sans aucun multiple sort des médianes : il dit pourquoi (D136).
        "peers_not_comparable": {
            s: {name: b["reason"] for name, b in r.items()}
            for s, r in zip(selected, results[1:])
            if all(b["value"] is None for b in r.values())
        },
        # Notre capitalisation sur celle de la cotation, pour la cible et chaque pair :
        # aucun pair n'en sort des médianes (D163).
        "market_cap_checks": {
            "target": loaded[0][2],
            "peers": {
                s: {k: c[k] for k in ("ratio", "reason")} for s, c in peer_checks.items()
            },
        },
        "selection": selection,
        "multiples": comparison,
        "multiples_basis": relative_valuation.LAST_FISCAL_YEAR,
        "ttm": _ttm_comparison(selected, [ttm for _, _, _, ttm in loaded], results),
    }
    await cache.set(key, block, min(ttl for _, ttl, _, _ in loaded))
    return block


# ---------------------------------------------------------------------------
# Bloc 3 — percentiles sectoriels via `frames`
# ---------------------------------------------------------------------------


def _ratios_by_cik(frames: dict[str, dict[int, float]]) -> dict[str, dict[int, float]]:
    """Les trois métriques sectorielles, par CIK, depuis les cadres coalescés.

    Mêmes gardes de signe que le bloc 1 — un taux de distribution sur une
    perte n'est pas « très négatif », il n'existe pas.
    """
    dividends = frames["dividends"]
    net_income = frames["net_income"]
    ocf = frames["operating_cash_flow"]
    capex = frames["capex"]
    shares = frames["shares"]
    shares_prev = frames["shares_previous"]

    payout: dict[int, float] = {}
    for cik, div in dividends.items():
        ni = net_income.get(cik)
        if ni is not None and ni > 0:
            payout[cik] = div / ni

    coverage: dict[int, float] = {}
    for cik, div in dividends.items():
        flow, spend = ocf.get(cik), capex.get(cik)
        if flow is not None and spend is not None and div > 0:
            coverage[cik] = (flow - spend) / div

    change: dict[int, float] = {}
    for cik, now in shares.items():
        before = shares_prev.get(cik)
        if before is not None and before > 0:
            change[cik] = 100.0 * (now - before) / before

    return {
        "payout_ratio": payout,
        "fcf_dividend_coverage": coverage,
        "shares_change_pct": change,
    }


async def _coalesced_frame(
    edgar: Any, concept: str, unit: str, period: str
) -> tuple[dict[int, float], int]:
    """La chaîne `us-gaap` d'un concept, coalescée comme dans `xbrl_facts`.

    **Le premier tag qui couvre un CIK gagne**, quel que soit l'ordre d'arrivée
    des cadres — exactement la règle inter-tags de `xbrl_facts` : l'ordre de la
    chaîne est une hiérarchie de SENS, pas une chronologie. Un tag moins
    prioritaire ne remplace jamais un tag plus prioritaire. Rend aussi le
    nombre d'appels réellement émis, pour que le coût soit mesurable.
    """
    merged: dict[int, float] = {}
    calls = 0
    for tag in xbrl_facts.CONCEPTS[concept].usgaap:
        frame = await sec_frames.fetch_frame(edgar, tag, unit, period)
        calls += 1
        for cik, value in frame.items():
            merged.setdefault(cik, value)
    return merged, calls


async def _sector_distributions(
    year: int, edgar: Any, session: Any
) -> dict[str, Any]:
    """Distributions par secteur des trois métriques, pour un exercice.

    **Le cadre brut n'entre jamais dans Redis** : jusqu'à 1 Mo pièce, cinq
    d'entre eux, et rien de tout cela n'a à traverser une réponse d'API. On
    cache le résultat RÉDUIT — douze secteurs, trois métriques, quelques
    centaines de valeurs — sous une clé sans symbole, partagée par tous les
    émetteurs du secteur.
    """
    cache: Cache = edgar.cache
    key = sec_frames.sector_cache_key(year)
    cached = await cache.get(key)
    if cached is not None:
        return cached

    frames: dict[str, dict[int, float]] = {}
    calls = 0
    for concept, key, unit, kind in SECTOR_CONCEPTS:
        period = (
            sec_frames.annual_period(year) if kind == "annual"
            else sec_frames.instant_period(year)
        )
        frames[key], used = await _coalesced_frame(edgar, concept, unit, period)
        calls += used
    frames["shares_previous"], used = await _coalesced_frame(
        edgar, "shares_outstanding_end", "shares", sec_frames.instant_period(year - 1)
    )
    calls += used

    ratios = _ratios_by_cik(frames)

    # CIK -> secteur, par le mapping CIK déjà caché et la table `universe`.
    # Aucun appel externe de plus : le mapping sert déjà à résoudre les tickers.
    cik_to_ticker = await _cik_to_ticker(edgar)
    needed = {
        cik_to_ticker[cik]
        for metric in ratios.values() for cik in metric
        if cik in cik_to_ticker
    }
    sectors: dict[str, str] = {}
    if session is not None and needed:
        rows = (
            await session.execute(
                select(Universe.symbol, Universe.sector).where(
                    Universe.symbol.in_(sorted(needed)),
                    Universe.sector.isnot(None),
                )
            )
        ).all()
        sectors = {symbol: sector for symbol, sector in rows}
        # D291 : cette lecture dépend des CIK que les cadres SEC renvoient, elle
        # ne se remonte pas avant eux. La connexion est donc reprise pour elle
        # seule et rendue aussitôt : sans cela, `/markets/sector-fundamentals`
        # gardait sa connexion pendant les cadres de l'exercice précédent et
        # l'écriture Redis — 10 appels réseau sur 18, mesuré.
        await release_session(session)

    out: dict[str, dict[str, list[float]]] = {}
    # D283 : le même décompte que `shares_change_population`, VENTILÉ par
    # secteur. Gratuit — les deux cadres d'actions sont déjà en mémoire et le
    # mapping sectoriel vient d'être lu. Mesuré sur le cadre 2024 : les 240
    # émetteurs à moins d'un million d'actions ne sont pas répartis également,
    # 75 d'entre eux sont dans la SEULE santé (849 émetteurs), d'où le besoin
    # de le dire là où ça mord et non seulement en global.
    petits: dict[str, int] = {}
    tailles: dict[str, int] = {}
    for metric, by_cik in ratios.items():
        for cik, value in by_cik.items():
            ticker = cik_to_ticker.get(cik)
            sector = sectors.get(ticker) if ticker else None
            if sector is None:
                continue
            if metric == "shares_change_pct":
                tailles[sector] = tailles.get(sector, 0) + 1
                avant = frames["shares_previous"].get(cik)
                if (avant is not None
                        and avant < relative_valuation.SMALL_DENOMINATOR_SHARES):
                    petits[sector] = petits.get(sector, 0) + 1
            out.setdefault(sector, {}).setdefault(metric, []).append(value)
    for sector in out.values():
        for values in sector.values():
            values.sort()

    # D278 : de quoi est faite la population sur laquelle le percentile est
    # calculé. Compté ICI, à chaque construction du cadre, et non recopié
    # depuis un document : un chiffre écrit dans `docs/` est vrai le jour où
    # il est écrit et faux au cadre suivant.
    population = relative_valuation.shares_change_population(
        frames["shares"], frames["shares_previous"]
    )

    payload = {
        "year": year,
        "taxonomy": sec_frames.USGAAP,
        "shares_change_population": population,
        # D283 : par secteur, pour que le lecteur d'un secteur sache de quoi SA
        # distribution est faite. Jamais un filtre, jamais un second percentile :
        # la mesure a REFUSÉ les deux (C1 et C3 tombent, cf. docs/phase0).
        "shares_change_small_by_sector": {
            s: {
                "issuers": tailles[s],
                "small_denominator": petits.get(s, 0),
                "small_denominator_pct": round(
                    100.0 * petits.get(s, 0) / tailles[s], 4
                ) if tailles[s] else None,
            }
            for s in sorted(tailles)
        },
        "period_annual": sec_frames.annual_period(year),
        "period_instant": sec_frames.instant_period(year),
        "frames_requested": calls,
        "issuers_in_frames": len(
            set().union(*(set(f) for f in frames.values())) if frames else set()
        ),
        "issuers_with_sector": len(sectors),
        "sectors": out,
    }
    await cache.set(key, payload, sec_frames.sector_ttl())
    return payload


async def _cik_to_ticker(edgar: Any) -> dict[int, str]:
    """`{cik: premier ticker}` depuis le mapping déjà chargé par `EDGARService`."""
    try:
        if getattr(edgar, "ticker_to_cik", None) is None:
            await edgar._load_cik_mapping()
    except Exception as e:  # noqa: BLE001
        logger.info("Mapping CIK indisponible : %s", e)
        return {}
    mapping = getattr(edgar, "ticker_to_cik", None) or {}
    out: dict[int, str] = {}
    for ticker, cik in mapping.items():
        try:
            key = int(str(cik))
        except (TypeError, ValueError):
            continue
        out.setdefault(key, ticker)
    return out


async def get_relative_valuation(
    symbol: str,
    peers: list[str],
    sector: str | None,
    edgar: Any,
    yfsvc: Any,
    session: Any,
    selection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Payload `/relative-valuation` : pairs et secteur.

    `selection` vient de `/peers` et n'est jamais recalculé ici : deux
    sélections calculées séparément divergeraient sans qu'aucun test ne casse,
    exactement comme les chaînes de sources d'`earnings_routes`.
    """
    core = await _core(symbol, edgar, yfsvc)
    bands = core["valuation_bands"]
    returns = core["shareholder_returns"]

    peer_block = await load_peer_block(symbol, peers, edgar, yfsvc, selection)

    year = returns["coverage"]["years_max"]
    latest = returns["years"][0] if returns["years"] else {}
    # L'exercice garde son nom ; seul le CADRE suit la règle de la SEC (D75).
    period_end = latest.get("period_end")
    frame = sec_frames.frame_year(period_end)
    sector_block: dict[str, Any] = {
        "status": relative_valuation.NOT_APPLICABLE,
        "sector": sector,
        "reason": None,
        "taxonomy": sec_frames.USGAAP,
        "year": year,
        "period_end": period_end,
        "metrics": {},
    }
    if core["taxonomy"] != sec_frames.USGAAP:
        sector_block["reason"] = "sector_frames_cover_us_gaap_only"
    elif sector is None:
        sector_block["reason"] = "sector_unknown_for_symbol"
    elif year is None:
        sector_block["reason"] = "no_fiscal_year_available"
    elif frame is None:
        sector_block["reason"] = "fiscal_period_end_unknown"
    else:
        distributions = await _sector_distributions(frame, edgar, session)
        values = (distributions.get("sectors") or {}).get(sector) or {}
        own = {
            "payout_ratio": (latest.get("payout_ratio") or {}).get("value"),
            "fcf_dividend_coverage": (latest.get("fcf_dividend_coverage") or {}).get("value"),
            "shares_change_pct": (latest.get("shares") or {}).get("change_pct"),
        }
        # Un poste non publié ou non lu ne porte pas de `reason`, seulement son
        # statut ; la variation d'actions n'a ni l'un ni l'autre.
        own_reasons = {
            name: (latest.get(name) or {}).get("reason")
            or (latest.get(name) or {}).get("status")
            for name in ("payout_ratio", "fcf_dividend_coverage")
        }
        own_reasons["shares_change_pct"] = relative_valuation.MISSING_INPUTS
        metrics = relative_valuation.sector_comparison(
            own, {k: {"values": v} for k, v in values.items()}, own_reasons
        )
        served = sum(1 for m in metrics.values() if m["percentile"] is not None)
        sector_block.update({
            "status": (
                relative_valuation.COMPUTED if served == len(metrics)
                else relative_valuation.PARTIAL if served
                else relative_valuation.MISSING_INPUTS
            ),
            "reason": None,
            "period_annual": distributions.get("period_annual"),
            "period_instant": distributions.get("period_instant"),
            "frames_requested": distributions.get("frames_requested"),
            "issuers_in_frames": distributions.get("issuers_in_frames"),
            "issuers_with_sector": distributions.get("issuers_with_sector"),
            # D278 : la limite de `shares_change_pct` est NOMMÉE à côté du
            # percentile, jamais appliquée comme un filtre — les valeurs
            # extrêmes de cette distribution sont RÉELLES.
            "shares_change_population": distributions.get("shares_change_population"),
            # D283 : et le même décompte pour LE secteur servi. Le global ne
            # suffit pas — les 240 émetteurs du cadre 2024 ne sont pas répartis
            # également : 8,83 % de la santé contre 0,00 % des services aux
            # collectivités. Un lecteur de la santé lit une queue dont un
            # émetteur sur onze porte un dénominateur minuscule.
            "shares_change_population_sector": (
                distributions.get("shares_change_small_by_sector") or {}
            ).get(sector),
            "metrics": metrics,
        })

    return {
        "entity_name": core["entity_name"],
        "cik": core["cik"],
        "cik_source": core.get("cik_source"),
        "taxonomy": core["taxonomy"],
        "currency": bands["currency"],
        "price_basis": bands["price_basis"],
        "computed_at": core["computed_at"],
        "peers": peer_block,
        "sector": sector_block,
        "definitions": {
            "premium_pct": (
                "(multiple de la cible / médiane des pairs − 1) × 100 ; positif = "
                "prime, négatif = décote"
            ),
            "percentile": (
                "part des sociétés du secteur dont la métrique est inférieure ou "
                "égale à celle de l'émetteur, en pourcentage"
            ),
            "source": relative_valuation.FORMULA_DOC,
        },
    }
