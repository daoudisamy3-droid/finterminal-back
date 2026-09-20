"""Observabilité légère (préfixe /api/v1/health).

Par défaut : ne ping PAS les API externes (économie de quota). Vérifie la
présence des clés, Redis et Postgres. Mode ?deep=true : ping réel de chaque
source (à la demande, pour debug).

## Le bloc `freshness` — dire l'âge des jeux RECONSTRUITS

`AUDIT_DATA.md` §5 ligne 15 : « refreshes manuels (univers, 13F, bulk) et cron
d'estimations non confirmé ; **pas d'alerte de péremption** ». Cinq jeux sont
rebâtis par des scripts, et rien n'avertissait qu'ils dataient. La seule trace
était la `snapshot_date` servie au fond d'un payload de screener — visible par
celui qui la cherche, invisible par celui qui ne sait pas qu'il faut la
chercher.

**« Cron d'estimations non confirmé » n'est plus vrai depuis le 2026-09-18** :
il tourne, sur un service Railway dédié, et sa configuration a été retrouvée
(`docs/phase0/scheduled-refreshes.md` §1). La phrase était restée juste des
semaines après avoir cessé de l'être, parce qu'aucune lecture du code ne
pouvait la contredire — c'est précisément ce que le sous-bloc `schedule`
ci-dessous supprime.

**Lecture seule, aucune écriture, aucun cron.** Un `SELECT max(snapshot_date)`
par table, cinq requêtes, exécutées à la demande. L'alternative — un booléen
de péremption stocké — serait fausse dès le lendemain et demanderait un job
pour la retourner : c'est exactement l'arbitrage de `halal_status`, où l'état
est DÉRIVÉ à la lecture et jamais stocké.

**Le seuil est SERVI à côté de l'âge**, jamais seulement le verdict. Un lecteur
qui ne partage pas notre choix de 100 ou 165 jours doit pouvoir juger lui-même ;
servir « périmé » sans dire à partir de quand, ce serait un verdict, et le
dépôt sert des mesures.

**`stale` peut valoir `null`**, et ce n'est pas un `false` timide : une table
vide ou une base injoignable ne dit pas qu'un jeu est frais, elle dit qu'on n'a
pas pu regarder. Même distinction que `source: "none"` et
`unavailable_reason: "store_unreachable"` sur `/halal`.

## Le sous-bloc `schedule` — un seuil sans planification ne dit rien

L'âge et le seuil répondent « ce jeu est-il vieux ? ». Ils ne répondent pas à
la question qu'on se pose vraiment en les lisant : **est-ce que ce retard est
normal ?** Un `age_days: 3` sur un jeu quotidien peut être un week-end qui vient
de passer ou un cron mort depuis mardi, et les deux se ressemblent trait pour
trait.

Trois informations tranchent, et aucune ne coûte un appel sortant :

- `next_run_at` / `last_expected_run_at` — calculés depuis l'expression cron,
  sans lire quoi que ce soit ;
- `last_run` — la dernière exécution RÉELLE du planificateur, lue dans
  `scheduler_runs`, avec son issue. C'est elle qui distingue « personne n'a
  essayé » de « on a essayé et ça a raté », distinction qu'un âge seul ne fera
  jamais ;
- `expected_run_observed` — **le rapprochement des deux précédents, fait ici**.
  Servir `last_expected_run_at` et `last_run` côte à côte laissait la
  comparaison au lecteur, donc à personne : un cron mort se lisait comme un jeu
  qui attend son tour. `true` / `false` / `null`, et le `null` est celui d'une
  journalisation commencée après l'heure attendue — dire `false` là serait un
  faux positif garanti à chaque mise en service ;
- `mode` — `scheduled`, `manual` (le job existe mais un humain le lance) ou
  `unmanaged` (aucun job ne couvre ce jeu).

**Mode `manual` est une information, pas un aveu.** `financial_metrics` est
alimenté par un job qui télécharge 1,4 Go : le dire est plus honnête que
d'annoncer une planification qui n'existe pas.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy import text

from app import config
from app.db.database import engine
from app.db.models import (
    AnalystEstimatesCapture,
    CvmFinancialMetrics,
    DiscoveryMetrics,
    FinancialMetrics,
    SchedulerRun,
    ThirteenFBreadth,
    Universe,
)
from app.services.fred import FredClient
from app.services.scheduled_refresh import schedule_view

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/health", tags=["health"])

# Les jeux RECONSTRUCTIBLES et la colonne qui les date. `transactions`
# n'y est PAS : c'est la seule table non reconstructible du dépôt, elle n'a pas
# de `snapshot_date` et son âge ne veut rien dire — une transaction ancienne
# n'est pas une transaction périmée.
#
# `discovery_metrics_market` a rejoint la liste avec la planification, et c'est
# la doctrine appliquée à elle-même : on venait de lui donner la cadence la plus
# rapide du dépôt (une exécution par séance) alors que son âge n'était lisible
# nulle part. Un jeu planifié dont personne ne peut lire l'âge est exactement
# ce que ce bloc existe pour empêcher. Les trois autres dates de
# `discovery_metrics` (`bulk`, `classification`, `insiders`) suivent la cadence
# trimestrielle de `financial_metrics`, écrite par le même job : les ajouter
# servirait trois fois la même information.
_FRESHNESS_SOURCES: dict[str, Any] = {
    "universe": Universe.snapshot_date,
    "thirteenf_breadth": ThirteenFBreadth.snapshot_date,
    "financial_metrics": FinancialMetrics.snapshot_date,
    "analyst_estimates_capture": AnalystEstimatesCapture.snapshot_date,
    "discovery_metrics_market": DiscoveryMetrics.market_snapshot_date,
    # `cvm_financial_metrics` entre en même temps que la table, et pas après :
    # c'est la doctrine appliquée à l'écriture même. Un jeu peuplé dont l'âge
    # n'est lisible nulle part est une panne qui attend son heure, et le cas
    # s'est déjà produit une fois (`discovery_metrics_market`, la donnée la plus
    # périssable du dépôt, a vécu un chantier entier sans âge lisible).
    "cvm_financial_metrics": CvmFinancialMetrics.snapshot_date,
    # La tranche BRÉSILIENNE de `discovery_metrics` a sa propre ligne, et c'est
    # la doctrine plutôt qu'une commodité : elle est écrite par un AUTRE job
    # (`b3_market_cap`, `30 21 * * 1-5`) que la tranche américaine, sur une
    # autre place, avec ses propres pannes. Un `max()` sur toute la table
    # rendrait la date la plus fraîche des deux — donc une tranche brésilienne
    # morte depuis trois semaines se lirait « 0 jour » derrière la tranche
    # américaine du jour, et le cron mort serait invisible. C'est exactement le
    # défaut que ce bloc existe pour empêcher.
    "discovery_metrics_market_bvmf": DiscoveryMetrics.market_snapshot_date,
}

# Les jeux dont l'âge se lit sur un SOUS-ENSEMBLE de lignes. Registre séparé et
# additif : `_FRESHNESS_SOURCES` garde sa forme « un nom, une colonne », et un
# jeu sans filtre ne coûte rien de plus.
#
# Le discriminant est le suffixe de cotation et non `price_currency` : une
# ligne brésilienne dont le cours est absent n'a pas de devise, et elle doit
# quand même compter dans l'âge du jeu.
_FRESHNESS_FILTERS: dict[str, Any] = {
    "discovery_metrics_market_bvmf": DiscoveryMetrics.symbol.like("%.SA"),
}


def _freshness_entry(
    name: str, newest: date | None, today: date
) -> dict[str, Any]:
    """Une ligne du bloc : l'âge mesuré, le seuil, et le verdict qui en découle.

    `age_days` se compte en jours CALENDAIRES depuis la date d'instantané. Pas
    en jours ouvrés : un jour de retard est un jour de retard, que la bourse ait
    ouvert ou non.
    """
    threshold = config.FRESHNESS_MAX_AGE_DAYS[name]
    if newest is None:
        return {
            "snapshot_date": None,
            "age_days": None,
            "max_age_days": threshold,
            "stale": None,
            "unavailable_reason": "no_rows",
        }
    age = (today - newest).days
    return {
        "snapshot_date": newest.isoformat(),
        "age_days": age,
        "max_age_days": threshold,
        "stale": age > threshold,
        "unavailable_reason": None,
    }


def _unreadable(name: str, reason: str) -> dict[str, Any]:
    """Une ligne qu'on n'a pas pu lire. Jamais un `stale: false` de complaisance."""
    return {
        "snapshot_date": None,
        "age_days": None,
        "max_age_days": config.FRESHNESS_MAX_AGE_DAYS[name],
        "stale": None,
        "unavailable_reason": reason,
    }


async def _last_scheduler_runs(
    conn: Any,
) -> tuple[dict[str, dict[str, Any]], datetime | None]:
    """Dernière exécution du planificateur par jeu, lue dans `scheduler_runs`.

    **Une seule requête bornée**, pas une par jeu : on lit les 200 dernières
    lignes et on replie côté Python. Un `DISTINCT ON` serait plus élégant et
    ne marcherait que sur Postgres, alors que les tests tournent sur SQLite.

    Table absente ⇒ dictionnaire vide, et le bloc `last_run` sort à `null` avec
    sa raison. C'est l'état normal tant que ce chantier n'est pas déployé : une
    observabilité qui ferait tomber `/health` le jour de sa mise en service
    serait une contribution négative.

    Second retour : **la date de la plus ancienne exécution enregistrée**, toutes
    lignes confondues. Elle ne sert pas à afficher un âge, elle sert à savoir de
    quoi la table est témoin. Sans elle, l'absence d'exécution avant une heure
    donnée serait indiscernable de l'absence de journalisation à cette heure-là,
    et `expected_run_observed` dirait « non constaté » sur un cron qui allait
    parfaitement bien la veille de la mise en service.
    """
    since: datetime | None = None
    try:
        since = (
            await conn.execute(select(func.min(SchedulerRun.started_at)))
        ).scalar_one_or_none()
    except Exception as e:  # noqa: BLE001
        logger.info("health schedule : `scheduler_runs` illisible (%s)", e)
        return {}, None
    try:
        rows = (
            await conn.execute(
                select(
                    SchedulerRun.dataset,
                    SchedulerRun.job,
                    SchedulerRun.outcome,
                    SchedulerRun.reason,
                    SchedulerRun.started_at,
                    SchedulerRun.finished_at,
                    SchedulerRun.exit_code,
                )
                .order_by(SchedulerRun.started_at.desc())
                .limit(200)
            )
        ).all()
    except Exception as e:  # noqa: BLE001
        logger.info("health schedule : `scheduler_runs` illisible (%s)", e)
        return {}, None
    latest: dict[str, dict[str, Any]] = {}
    for dataset, job, outcome, reason, started_at, finished_at, exit_code in rows:
        if dataset in latest:
            continue
        latest[dataset] = {
            "job": job,
            "outcome": outcome,
            "reason": reason,
            "started_at": started_at.isoformat() if started_at else None,
            "finished_at": finished_at.isoformat() if finished_at else None,
            "exit_code": exit_code,
        }
    return latest, _as_utc(since)


def _as_utc(value: datetime | str | None) -> datetime | None:
    """Une date comparable, ou `None`. Un naïf est lu comme UTC.

    Postgres rend ces colonnes avec leur fuseau, SQLite les rend naïves : sans
    cette normalisation, la comparaison lèverait `can't compare offset-naive and
    offset-aware datetimes` en test et nulle part en production — soit le pire
    endroit pour une différence de comportement.
    """
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _expected_run_observed(
    schedule: dict[str, Any],
    last_run: dict[str, Any] | None,
    recording_since: datetime | None,
) -> bool | None:
    """Le dernier passage attendu a-t-il laissé une trace ? `None` si indécidable.

    **Le rapprochement que personne ne fait à l'œil.** `last_expected_run_at` et
    `last_run` sont servis côte à côte depuis le chantier précédent, et un
    passage manqué n'est visible qu'en comparant les deux — ce qui suppose de
    savoir qu'il faut le faire. Un cron mort se lit alors comme un jeu qui
    attend son tour : c'est exactement ce qui est arrivé le 2026-09-18, où un
    service Railway a échoué cinq fois de suite sans que rien ne le dise en
    dehors de l'interface Railway.

    Les trois valeurs sont des mesures, pas des verdicts :

    - `true` — une exécution a démarré à l'heure attendue ou après ;
    - `false` — la journalisation couvrait cette heure et n'a rien enregistré ;
    - `null` — rien ne peut être dit : jeu sans cron, ou journalisation
      commencée APRÈS l'heure attendue. Un `false` dans ce dernier cas serait un
      faux positif à chaque mise en service, et une alerte qui crie le jour de
      son installation est une alerte qu'on apprend à ignorer.
    """
    expected = _as_utc(schedule.get("last_expected_run_at"))
    if expected is None:
        return None
    started = _as_utc((last_run or {}).get("started_at"))
    if started is not None and started >= expected:
        return True
    if recording_since is None or recording_since > expected:
        return None
    return False


def _with_schedule(
    entry: dict[str, Any],
    name: str,
    now: datetime,
    last_runs: dict[str, dict[str, Any]],
    recording_since: datetime | None = None,
) -> dict[str, Any]:
    """Greffe le sous-bloc `schedule` sur une ligne de `freshness`."""
    schedule = dict(schedule_view(name, now))
    last_run = last_runs.get(name)
    schedule["last_run"] = last_run
    schedule["expected_run_observed"] = _expected_run_observed(
        schedule, last_run, recording_since
    )
    entry["schedule"] = schedule
    return entry


async def _freshness() -> dict[str, Any]:
    """Âge des quatre jeux reconstruits. Ne lève jamais.

    Base absente ou injoignable ⇒ les quatre lignes sortent à `null` avec
    `database_unreachable`, et `/health` répond quand même. Un bloc
    d'observabilité qui fait tomber le healthcheck serait le contraire de ce
    qu'il est là pour faire — et Railway redémarre en boucle un service dont le
    healthcheck échoue.
    """
    now = datetime.now(timezone.utc)
    today = now.date()
    if engine is None:
        return {
            name: _with_schedule(
                _unreadable(name, "database_unreachable"), name, now, {}
            )
            for name in _FRESHNESS_SOURCES
        }
    out: dict[str, Any] = {}
    # `scheduler_runs` est lue dans SA PROPRE connexion, et avant rien d'autre.
    # Sur asyncpg, une requête qui échoue (table absente) avorte la transaction
    # implicite de la connexion : la partager ferait échouer ensuite les cinq
    # `max(snapshot_date)` avec « current transaction is aborted », et le bloc
    # entier tomberait à cause d'une table d'observabilité. Une connexion à part
    # coûte un aller-retour et supprime le couplage.
    last_runs: dict[str, dict[str, Any]] = {}
    recording_since: datetime | None = None
    try:
        async with engine.connect() as conn:
            last_runs, recording_since = await _last_scheduler_runs(conn)
    except Exception as e:  # noqa: BLE001
        logger.info("health schedule : base injoignable pour les runs (%s)", e)

    try:
        async with engine.connect() as conn:
            for name, column in _FRESHNESS_SOURCES.items():
                statement = select(func.max(column))
                condition = _FRESHNESS_FILTERS.get(name)
                if condition is not None:
                    statement = statement.where(condition)
                try:
                    newest = (
                        await conn.execute(statement)
                    ).scalar_one_or_none()
                except Exception as e:  # noqa: BLE001
                    logger.warning("health freshness %s KO : %s", name, e)
                    out[name] = _with_schedule(
                        _unreadable(name, "table_unreadable"),
                        name,
                        now,
                        last_runs,
                        recording_since,
                    )
                    continue
                out[name] = _with_schedule(
                    _freshness_entry(name, newest, today),
                    name,
                    now,
                    last_runs,
                    recording_since,
                )
    except Exception as e:  # noqa: BLE001
        logger.warning("health freshness : base injoignable (%s)", e)
        return {
            name: _with_schedule(
                _unreadable(name, "database_unreachable"), name, now, {}
            )
            for name in _FRESHNESS_SOURCES
        }
    return out


async def _postgres_connected() -> bool:
    if engine is None:
        return False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("health: postgres KO : %s", e)
        return False


async def _ping(label: str, coro_factory) -> dict[str, Any]:
    started = time.monotonic()
    try:
        result = await asyncio.wait_for(coro_factory(), timeout=5.0)
        ok = result is not None
    except Exception as e:  # noqa: BLE001
        logger.info("health deep %s KO : %s", label, e)
        ok = False
    return {"ok": ok, "latency_ms": round((time.monotonic() - started) * 1000, 1)}


@router.get("")
async def health(request: Request, deep: bool = Query(False)) -> dict[str, Any]:
    """Statut du service. Sans deep : pas de hit des API externes.

    **Cet endpoint est joignable sans clé, et c'est délibéré.** Il porte le
    bloc `access_control`, qui rend la fermeture de l'API vérifiable de
    l'extérieur :

    - `configured` — une clé partagée est-elle posée sur ce service ? Sans
      elle le middleware est inerte, et rien d'autre ne distingue de
      l'extérieur « clé posée, tout le monde l'envoie » de « clé jamais posée,
      contrôle éteint » : les deux servent 200.
    - `request_authenticated` — la requête COURANTE portait-elle une clé
      valide ? C'est le seul moyen de valider une clé avant de s'en servir
      ailleurs, sans avoir à provoquer un 401 sur un vrai endpoint.

    Deux booléens, jamais la valeur, jamais un fragment de la valeur.

    `?deep=true` en revanche EXIGE une clé valide : il émet six appels
    sortants vers nos fournisseurs, et une sonde anonyme laisse un inconnu
    consommer nos quotas. L'état est public, la sonde ne l'est pas.
    """
    configured = bool(getattr(request.state, "api_key_configured", False))
    authenticated = bool(getattr(request.state, "api_key_valid", False))

    if deep and configured and not authenticated:
        logger.warning("health deep refusé : clé partagée absente ou invalide")
        raise HTTPException(
            status_code=401,
            detail=(
                "La sonde ?deep=true exige une clé valide : elle émet des "
                "appels vers les fournisseurs. L'état du service, lui, est "
                "servi sans clé."
            ),
        )

    cache = getattr(request.app.state, "cache", None)
    cache_connected = bool(getattr(cache, "enabled", False))
    pg_connected = await _postgres_connected()

    sources: dict[str, Any] = {
        "fmp": {"configured": True, "key_present": config.FMP_API_KEY is not None},
        "yfinance": {"configured": True},
        "finnhub": {"configured": True, "key_present": config.FINNHUB_API_KEY is not None},
        "fred": {"configured": True, "key_present": config.FRED_API_KEY is not None},
        "twelvedata": {
            "configured": True,
            "key_present": config.TWELVEDATA_API_KEY is not None,
        },
        "ecb": {"configured": True, "key_required": False},
    }

    payload: dict[str, Any] = {
        "status": "ok",
        # Deux booléens, jamais la valeur. C'est ce bloc qui rend la
        # fermeture de l'API mesurable de l'extérieur.
        "access_control": {
            "configured": configured,
            "request_authenticated": authenticated,
        },
        "sources": sources,
        "cache": {"redis_connected": cache_connected},
        "db": {"postgres_connected": pg_connected},
        # Âge des jeux RECONSTRUITS, servi sans `?deep` : il ne coûte aucun
        # appel sortant, seulement quatre `max()` sur notre propre base. C'est
        # la ligne 15 de `AUDIT_DATA.md` §5, et elle n'avait aucune réponse.
        "freshness": await _freshness(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    if deep:
        state = request.app.state
        fmp = getattr(state, "fmp", None)
        yfsvc = getattr(state, "yfinance", None)
        finnhub = getattr(state, "finnhub", None)
        fred = getattr(state, "fred", None)
        twelvedata = getattr(state, "twelvedata", None)

        checks: dict[str, Any] = {}
        if fmp is not None:
            checks["fmp"] = await _ping("fmp", lambda: fmp.get_quote("AAPL"))
        if yfsvc is not None:
            checks["yfinance"] = await _ping("yfinance", lambda: yfsvc.get_info("AAPL"))
        if finnhub is not None:
            checks["finnhub"] = await _ping("finnhub", lambda: finnhub.get_quote("AAPL"))
        if fred is not None:
            checks["fred"] = await _ping(
                "fred", lambda: fred.get_series_latest(FredClient.SERIES["FED_FUNDS_RATE"])
            )
        if twelvedata is not None:
            checks["twelvedata"] = await _ping(
                "twelvedata", lambda: twelvedata.get_quote("AAPL")
            )
        ecb = getattr(state, "ecb", None)
        if ecb is not None:
            # `ECB_MAIN_RATE` = facilité de dépôt (DFR) depuis le 2026-09-16 :
            # la sonde interroge la série que le tableau de bord sert en tête.
            checks["ecb"] = await _ping(
                "ecb", lambda: ecb.get_series_latest("ECB_MAIN_RATE")
            )
        payload["deep_checks"] = checks

    return payload
