"""Endpoints REST de la watchlist (préfixe /api/v1/portfolio/watchlist).

Trois routes, et pas une de plus : lister, ajouter, retirer.

## Une route d'ÉCRITURE derrière la clé partagée — et pourquoi c'est justifié ici

`app/routes/halal.py` refuse toute écriture derrière `FINTERMINAL_API_KEY`, et
l'argument y est juste : la clé part en clair dans le bundle du front, elle
n'est donc pas une authentification, et le coût d'une écriture fausse sur
`halal_status` serait un **verdict religieux faux**.

Le coût d'une écriture fausse ici est une **ligne de trop dans une liste de
favoris**, effaçable en un clic, sans conséquence sur aucun chiffre servi
ailleurs. Ce ne sont pas deux réponses contradictoires à la même question,
ce sont deux réponses à deux questions.

Le précédent exact est `PUT /api/v1/portfolio/dca/target` : écriture derrière la
clé partagée, **volontairement hors MCP**. Cette route suit la même règle, et
pour la même raison — un agent ne décide pas de ce que l'utilisateur suit.

## Ce que ces routes NE FONT PAS

- Elles ne lisent ni n'écrivent `transactions`, et ne la joignent jamais.
  Mesuré en Phase 0 (`docs/phase0/watchlist.md` §2.4) : `AIXA`, une position
  réellement détenue, n'existe pas dans `universe`. Les deux espaces de tickers
  ne se rencontrent pas, et un marquage « déjà détenu » serait faux sur cette
  ligne sans que rien ne le signale.
- Elles ne servent AUCUNE colonne halal. Le champ existe en base, il n'est pas
  rendu : `halal_status` contient 0 ligne en production, et une colonne
  « jamais vérifié » sur 100 % des lignes serait du bruit.
- Elles n'exposent aucun outil MCP, en lecture comme en écriture. La lecture
  viendra avec la PR qui aura une colonne de plus à montrer.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db, release_session
from app.db.models import Universe, WatchlistItem
from app.models.universe import SEARCH_MAX_LENGTH
from app.services.watchlist import (
    WATCHLIST_MAX_SYMBOLS,
    build_payload,
    build_row,
    load_series,
    sector_snapshot_date,
)
from app.services.watchlist_metrics import build_payload as build_metrics_payload
from app.services.watchlist_metrics import empty_metrics as empty_metrics_row
from app.services.watchlist_metrics import load_metrics
from app.services.watchlist_calendar import build_payload as build_calendar_payload
from app.services.watchlist_calendar import empty_item as empty_calendar_item
from app.services.watchlist_calendar import load_calendar
from app.services.watchlist_chart import BENCHMARK_KEY, MAX_SERIES, build_chart
from app.services import watchlist_filings as filings_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/portfolio/watchlist", tags=["watchlist"])

# Longueur maximale d'un symbole accepté. `SEARCH_MAX_LENGTH` (64) est celle de
# la barre de recherche ; le plus long symbole RÉEL de l'univers fait
# **19 caractères** (mesuré le 2026-09-13 sur 112 671 lignes). On garde la borne
# large de la recherche plutôt qu'une borne serrée à 19 : l'univers est un
# instantané rafraîchi à la main, et refuser demain un symbole de 20 caractères
# ferait dépendre la saisie de la fraîcheur d'un CSV.
SYMBOL_MAX_LENGTH = SEARCH_MAX_LENGTH

# Longueur maximale d'une note. Du texte libre borné, parce qu'une colonne
# `Text` sans borne applicative accepte un fichier entier par `POST`.
NOTES_MAX_LENGTH = 2000


class WatchlistItemIn(BaseModel):
    """Corps du `POST`. Le symbole est normalisé en MAJUSCULES à la saisie.

    C'est la même normalisation que `Cache.build_key` et que le reste du
    dépôt : sans elle, `aixa.de` et `AIXA.DE` seraient deux favoris distincts
    et la contrainte d'unicité ne verrait rien à refuser.
    """

    symbol: str = Field(..., min_length=1, max_length=SYMBOL_MAX_LENGTH)
    notes: str | None = Field(None, max_length=NOTES_MAX_LENGTH)

    @field_validator("symbol")
    @classmethod
    def _normalise(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("le symbole ne peut pas être vide")
        return cleaned

    @field_validator("notes")
    @classmethod
    def _blank_note_is_absent(cls, value: str | None) -> str | None:
        """Une note vide est `null`, jamais `""`.

        `null` ≠ chaîne vide, exactement comme `null` ≠ 0 : une note absente et
        une note effacée sont la même chose, et en garder deux écritures ferait
        deux états pour un seul fait.
        """
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


async def _read_items(db: AsyncSession) -> list[dict[str, Any]]:
    """Les favoris, du plus récemment ajouté au plus ancien.

    `added_at DESC` puis `symbol` : le départage par symbole n'est pas
    décoratif. Deux favoris ajoutés dans la même transaction partagent
    l'horodatage à la microseconde près, et sans départage stable l'ordre
    changerait d'un appel à l'autre — le même défaut que `SYMBOL_ORDER` corrige
    sur la pagination du screener.
    """
    rows = (
        (
            await db.execute(
                select(WatchlistItem).order_by(
                    WatchlistItem.added_at.desc(), WatchlistItem.symbol.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    return [row.to_dict() for row in rows]


async def _read_universe(db: AsyncSession, symbols: list[str]) -> dict[str, dict[str, Any]]:
    """L'identité d'univers des symboles suivis, en UNE requête.

    `IN (...)` et non une requête par symbole : la Phase 0 a mesuré 43 ms pour
    une page du screener, et vingt-cinq allers-retours coûteraient plus que
    l'appel réseau qu'on cherche à amortir.

    Un symbole absent de l'univers n'a simplement pas de clé. L'appelant en
    déduit `in_universe: false`, ce qui est un fait — pas un trou.
    """
    if not symbols:
        return {}
    rows = (
        (
            await db.execute(
                select(
                    Universe.symbol,
                    Universe.name,
                    Universe.mic,
                    Universe.exchange,
                    # `sector` et `snapshot_date` voyagent dans CETTE requête,
                    # à côté des trois champs d'identité déjà lus. Deux
                    # colonnes de plus sur six symboles : le secteur ne coûte
                    # ni un aller-retour, ni un appel réseau. C'est ce que
                    # `test_the_sector_costs_zero_extra_query_and_zero_extra_network_call`
                    # vérifie en comptant, plutôt qu'en le supposant.
                    Universe.sector,
                    Universe.snapshot_date,
                ).where(Universe.symbol.in_(symbols))
            )
        )
        .mappings()
        .all()
    )
    return {row["symbol"]: dict(row) for row in rows}


@router.get("")
async def list_watchlist(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """La watchlist et ses six colonnes, un appel réseau par titre.

    **200 avec `items: []` quand elle est vide, jamais 404** : une watchlist
    sans titre n'est pas une ressource absente, c'est l'état du premier jour.
    Même règle que `/portfolio/history`, qui rend `points: []` et une raison.

    Une ligne dont la source est muette sort quand même, avec ses six colonnes
    à `null` et `unavailable_reason: "no_price_series"`. Elle ne disparaît pas :
    un favori qu'on ne voit plus est indiscernable d'un favori qu'on a perdu.
    Mesuré le 2026-09-13, **12 symboles sur 60 tirés de l'univers** ne rendent
    aucune séance — ce n'est pas un cas de bord.

    La séance EN COURS est écartée par une règle calendaire, nommée dans
    `session_boundary` : aucune barre datée du jour UTC courant n'entre dans les
    colonnes. La contrepartie est un retard sur la clôture la plus récente —
    mesuré de 3 h à 18 h selon la place —, lisible dans `last_close_date` et
    `coverage.window_end`. Mesures : `docs/phase0/watchlist-cloture.md`.

    Coût : un `history(1y)` par titre, caché 24 h sous `ohlcv_daily`. Mesuré en
    Phase 0 : **0,44 s à froid pour 25 titres**, et quasiment rien à chaud.
    """
    items = await _read_items(db)
    if not items:
        return build_payload([], total=0)

    # Le plafond TRONQUE, et le payload le DIT (`total` contre `count`). Une
    # troncature muette ferait disparaître un favori de l'écran sans que rien
    # ne l'explique — exactement ce qu'on refuse à une ligne muette.
    kept = items[:WATCHLIST_MAX_SYMBOLS]
    symbols = [item["symbol"] for item in kept]

    universe = await _read_universe(db, symbols)
    # D290 : la connexion est RENDUE ici. Mesuré en production : 2,24 s a froid, 0,10 s a chaud.
    await release_session(db)
    series = await load_series(getattr(request.app.state, "yfinance", None), symbols)

    rows = [
        build_row(
            item,
            universe.get(item["symbol"]),
            *series.get(item["symbol"], ("none", None)),
        )
        for item in kept
    ]
    return build_payload(
        rows,
        total=len(items),
        sector_snapshot_date=sector_snapshot_date(universe.values()),
    )


@router.get("/metrics")
async def watchlist_metrics(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Les trois colonnes PAYANTES — PER, rendement, volatilité GARCH.

    **Un endpoint séparé, et c'est la décision de cette PR.** Les six colonnes
    gratuites de `GET /watchlist` coûtent 0,60 s à froid pour 25 titres ;
    celles-ci en coûtent **4,51 s**, soit 7,5 fois plus. Les servir sur le même
    appel ferait attendre le tableau entier pour trois colonnes.

    Le paramètre `?include=paid` sur l'endpoint existant aurait coûté la même
    chose et fait varier la FORME du payload selon l'URL. Ici, « la réponse
    gratuite n'est jamais ralentie » n'est pas une règle à respecter : c'est un
    fait, puisque pas une ligne de son code ne s'exécute. Le raisonnement
    complet est dans `app/services/watchlist_metrics.py`.

    **200 avec `items: []` quand la watchlist est vide**, jamais 404 — même
    règle que l'endpoint voisin.

    Une colonne absente porte SA RAISON : `non_positive_earnings` pour un PER
    dont le BPA servi est nul ou négatif, `not_published` quand la source a
    répondu sans le champ, `insufficient_history` quand le GARCH n'a pas ses
    1 000 séances (mesuré sur `TTAN` : 436), `source_unavailable` quand la
    source est muette. Elles appellent des réactions différentes, et `null`
    seul ne les distinguerait pas.

    Coût mesuré le 2026-09-13, les deux paniers en parallèle :
    **2,86 s à froid pour 10 titres, 4,51 s pour 25, ~0 s à chaud.**
    """
    items = await _read_items(db)
    if not items:
        return build_metrics_payload([], total=0)

    kept = items[:WATCHLIST_MAX_SYMBOLS]
    symbols = [item["symbol"] for item in kept]

    # D290 : la connexion est RENDUE ici. Mesuré en production : 18,03 s a froid, 0,08 s a chaud — la pire des six.
    await release_session(db)
    metrics = await load_metrics(
        getattr(request.app.state, "yfinance", None),
        getattr(request.app.state, "risk", None),
        symbols,
    )

    # `load_metrics` garantit une entrée par symbole demandé ; le repli est
    # défensif et sert la forme complète plutôt qu'une ligne amputée — une
    # clé absente et une valeur absente ne disent pas la même chose.
    rows = [
        metrics.get(symbol, {"symbol": symbol, **empty_metrics_row()})
        for symbol in symbols
    ]
    return build_metrics_payload(rows, total=len(items))


@router.get("/chart")
async def watchlist_chart(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Les titres suivis et le S&P 500, en BASE 100 sur un an.

    Forme DENSE : les dates une fois, puis un tableau aligné par série —
    52,1 Ko contre 144,2 Ko pour la forme naïve à 25 séries, mesuré en Phase 0.

    **La courbe du PORTEFEUILLE n'y est pas**, et c'est une décision mesurée :
    rebasée base 100, elle afficherait +314 % venus des VERSEMENTS, une courbe
    de valeur montant quand on verse. `/portfolio/benchmark` compare le
    portefeuille correctement, flux pour flux.

    **Aucune conversion de change** (`fx_converted: false`) : le rebasage est
    en devise locale, donc deux courbes de devises différentes comparent deux
    rendements locaux. Les convertir ajouterait la performance du change à
    celle du titre.

    Calendrier UNION avec report borné — mesuré, l'intersection perdrait 4,7 %
    des séances sur des jours fériés non alignés. Les reports sont nommés série
    par série (`carried_forward_dates`).

    Une série qui ne couvre pas la fenêtre est servie AVEC CE QU'ELLE A, marquée
    `partial`, et garde sa propre `base_date`. Elle ne disparaît pas et ne fait
    pas échouer le graphe. **`partial` qualifie le DÉBUT de la série, jamais sa
    fin** : la séance EN COURS, elle, est écartée par la même règle calendaire
    que le tableau (`session_boundary`), donc le dernier point de chaque courbe
    est une séance close. Mesures : `docs/phase0/watchlist-cloture.md`.

    Plafond de 10 séries, indice non compris : au-delà ce n'est pas le
    réseau qui cède, c'est la lecture. `total` et `count` diffèrent quand la
    troncature a joué, et c'est la seule façon de la voir.

    Coût : les séries des titres sont **exactement celles des six colonnes
    gratuites**, même clé de cache — mesuré, 10 hits et 0 miss sur 10 titres.
    Seul l'indice est un appel propre à ce graphe, 0,55 s à froid.

    **200 avec `series: []` quand la watchlist est vide**, jamais 404.
    """
    items = await _read_items(db)
    symbols = [item["symbol"] for item in items]
    # D290 : la connexion est RENDUE ici. Mesuré en production : 0,81 s a froid, 0,11 s a chaud.
    await release_session(db)
    yfinance = getattr(request.app.state, "yfinance", None)

    return await build_chart(
        yfinance,
        symbols,
        load_series,
        total=len(items),
        benchmark_symbol=_benchmark_symbol(request),
    )


async def earnings_rows(
    request: Request, symbols: list[str], today: date
) -> list[dict[str, Any]]:
    """Une ligne de calendrier par titre. Partagée avec l'agenda (R71), qui y
    passe les titres DÉTENUS : la même règle de recoupement pour les deux."""
    calendar = await load_calendar(
        getattr(request.app.state, "finnhub", None),
        getattr(request.app.state, "fmp", None),
        getattr(request.app.state, "yfinance", None),
        symbols,
        today,
    )
    return [calendar.get(symbol) or empty_calendar_item(symbol, today) for symbol in symbols]


@router.get("/calendar")
async def watchlist_calendar(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Prochaine publication des titres suivis, RECOUPÉE entre deux routes.

    **Un PANNEAU à la demande, jamais une colonne de `GET /watchlist`.** C'est
    la troisième condition de réouverture de `docs/watchlist-bilan.md` §3, et
    ce qui a disqualifié la PR 4 d'origine : pas une ligne de ce code ne
    s'exécute quand le tableau ou ses colonnes payantes se chargent.

    Chaque titre passe par `/earnings-calendar` ET `/earnings-surprises`. Le
    désaccord des deux routes EST le drapeau confirmé/estimé : même date par
    deux sources distinctes → `confirmed` ; dates différentes → `estimated`,
    et **les deux dates sont servies** ; une seule route datée →
    `single_source`, avec sa cause. Aucune date n'est jamais choisie en
    silence, et aucune route n'est présentée comme plus fiable.

    **200 avec `items: []` quand la watchlist est vide**, jamais 404.

    Coût mesuré le 2026-09-14 en composant les deux routes de production,
    8 requêtes en vol : **1,57 à 1,90 s à froid** pour 3 ou 8 titres, **0,16
    à 0,46 s à chaud**. Le froid suit l'appel le plus lent, pas le nombre de
    titres. Détail : `docs/watchlist-calendar.md` §4.
    """
    items = await _read_items(db)
    today = date.today()
    if not items:
        return build_calendar_payload([], as_of=today, total=0)

    kept = items[:WATCHLIST_MAX_SYMBOLS]
    symbols = [item["symbol"] for item in kept]

    rows = await earnings_rows(request, symbols, today)
    return build_calendar_payload(rows, as_of=today, total=len(items))


@router.get("/filings")
async def watchlist_filings(
    request: Request,
    days: int = Query(
        filings_service.DAYS_DEFAULT,
        ge=filings_service.DAYS_MIN,
        le=filings_service.DAYS_MAX,
    ),
    limit: int = Query(
        filings_service.LIMIT_DEFAULT, ge=1, le=filings_service.LIMIT_MAX
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Les dépôts SEC des titres suivis acceptés dans les `days` derniers jours.

    Un PANNEAU à la demande, comme `/calendar` : rien ici ne s'exécute quand
    le tableau se charge. Source : l'index `submissions` de chaque émetteur,
    relu sous 15 minutes (la SEC le publie à jour en moins d'une seconde) —
    décisions et mesures dans `docs/phase0/depots-watchlist.md` §5.

    Trié par `accepted_at` décroissant, l'heure d'acceptation UTC : neuf
    dépôts sur 62 sont acceptés le soir à New York et portent la date de la
    veille. `family` (`insider` / `other`) vient d'une liste fermée de formes,
    pour replier les initiés (74,2 % des lignes mesurées) ; aucune n'est
    qualifiée d'importante.

    Chaque titre est NOMMÉ dans `symbols` avec son état — `6525.T` en
    `out_of_coverage` —, jamais retiré en silence. `limit` coupe les lignes et
    le payload le dit (`total` contre `count`, `truncated`).

    **200 avec `items: []` quand la watchlist est vide**, jamais 404.
    """
    now = datetime.now(timezone.utc).replace(microsecond=0)
    items = await _read_items(db)
    kept = items[:WATCHLIST_MAX_SYMBOLS]
    symbols = [item["symbol"] for item in kept]
    # D290 : la connexion est RENDUE ici. Mesuré en production : 0,34 s a froid, 0,09 s a chaud.
    await release_session(db)
    rows, entries = await filings_service.load_filings(
        getattr(request.app.state, "edgar", None), symbols, now=now, days=days
    )
    return filings_service.build_payload(
        rows, entries, now=now, days=days, limit=limit, total_symbols=len(items)
    )


def _benchmark_symbol(request: Request) -> str:
    """Le ticker Yahoo du S&P 500, LU dans le service plutôt que recopié.

    `YFinanceService.YAHOO_INDICES` le déclare déjà. Écrire `"^GSPC"` ici en
    ferait une seconde vérité, et le jour où la table changerait le graphe
    tracerait un autre indice sous le même libellé.
    """
    from app.services.yfinance_service import YFinanceService

    return YFinanceService.YAHOO_INDICES[BENCHMARK_KEY]


@router.post("", status_code=201)
async def add_to_watchlist(
    payload: WatchlistItemIn, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Ajoute un symbole aux favoris. **201**, et **409** sur un doublon.

    409 et non 200 : ajouter deux fois le même titre n'est pas un ajout réussi,
    et rendre 200 laisserait croire à un second favori. Ce n'est pas non plus
    une erreur de saisie (422) — la requête est valide, l'état ne permet
    simplement pas de la satisfaire.

    Le doublon est détecté par une LECTURE avant insertion, et non attrapé sur
    la violation de contrainte. La contrainte reste le garde-fou de dernier
    recours — c'est elle qui garantit l'unicité — mais la lecture permet de
    rendre l'existant dans le corps du 409, ce qu'une `IntegrityError` ne sait
    pas faire sans relire de toute façon.

    **Le symbole n'est PAS vérifié contre l'univers.** Même raison que
    `SymbolAutocomplete` côté front : l'univers est un instantané rafraîchi à
    la main, et refuser ce qu'il ignore ferait dépendre les favoris de la
    fraîcheur d'un CSV. `in_universe` dit ensuite ce qu'il en est, sans
    interdire.
    """
    existing = await db.get(WatchlistItem, payload.symbol)
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{payload.symbol} est déjà suivi "
                f"(ajouté le {existing.added_at.date().isoformat()})."
            ),
        )

    item = WatchlistItem(symbol=payload.symbol, notes=payload.notes)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    logger.info("watchlist : %s ajouté", item.symbol)
    return item.to_dict()


@router.delete("/{symbol}")
async def remove_from_watchlist(
    symbol: str, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Retire un symbole des favoris. **404** s'il n'y était pas.

    404 et non 204 sur un symbole absent : « retiré » et « n'y était pas » ne
    disent pas la même chose, et un front qui les confond n'affiche jamais la
    différence entre un retrait réussi et un retrait qui a porté à côté. C'est
    la même exigence que partout ailleurs dans le dépôt — une réponse ne doit
    pas laisser croire à une action qui n'a pas eu lieu.

    Le corps rend le symbole réellement supprimé, sous sa forme normalisée.
    """
    cleaned = symbol.strip().upper()
    result = await db.execute(
        delete(WatchlistItem).where(WatchlistItem.symbol == cleaned)
    )
    await db.commit()
    if result.rowcount == 0:
        raise HTTPException(
            status_code=404, detail=f"{cleaned} n'est pas dans la watchlist."
        )
    logger.info("watchlist : %s retiré", cleaned)
    return {"symbol": cleaned, "removed": True}
