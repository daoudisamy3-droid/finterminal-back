"""Surveillance des refresh planifiés — un passage manqué doit RÉVEILLER.

    python -m scripts.check_schedules
    python -m scripts.check_schedules --json

## Le trou que ça ferme

`/api/v1/health` sait depuis la PR #120 dire qu'un passage attendu n'a pas eu
lieu (`schedule.expected_run_observed`). Mais **personne ne lit ce champ** : il
faut ouvrir la page pour le voir, donc y penser, donc soupçonner la panne avant
de la constater. C'est exactement la situation du 2026-09-18, où un service cron
a échoué avant même que Python démarre : aucune ligne dans `scheduler_runs`,
`stale` à `false`, un âge de 1 jour sous un seuil de 4 — et la panne visible
nulle part ailleurs que dans l'interface Railway.

Ce script est le lecteur qui manquait. Lancé par un cron quotidien, il **sort en
code non nul** quand un passage attendu n'a pas été constaté ou qu'un jeu est
périmé. Le service Railway passe alors au rouge, qui est le signal que
l'utilisateur regarde déjà.

## Il ne réimplémente RIEN, et c'est la moitié de la décision

Il appelle `app.routes.health._freshness()`, donc **exactement** ce que sert
`/health`. Recalculer l'état ici produirait un second avis, et deux avis sur la
même question finissent par diverger sans que rien ne le dise — c'est la règle
du dépôt sur les chaînes de sources partagées, appliquée à l'observabilité.
Importer une fonction privée est le prix de cette garantie ; un test compare les
deux sorties pour que le lien ne se défasse pas en silence.

## Codes de sortie — mêmes conventions que `scheduled_refresh`

| code | sens |
|---|---|
| **0** | rien à signaler, OU rien de décidable (`expected_run_observed` à `null`) |
| **1** | au moins un job jamais lancé, un passage attendu non constaté ou en échec, ou un jeu périmé |
| **3** | base indisponible — on ne peut même pas lire l'état |

## L'arriéré amont n'est pas un retard — troisième verdict, et il sort en 0

Un jeu bâti de tranches amont peut être périmé pour une raison qu'aucun
rafraîchissement ne répare : les lignes qui portent son `min` sont des lignes
que l'amont **ne publie plus**. Mesuré en production le 2026-11-09
(`docs/phase0/universe-min-tranche-retiree.md`) : les 2 785 lignes qui portent
le `min` d'`universe` sont réparties sur 46 places et portent TOUTES
`upstream_confirmed_at IS NULL` ; sur les seules lignes confirmées par la
dernière ingestion, le `min` serait au 2026-10-06, soit **34 jours** sous un
seuil de 100. `refresh_universe` upserte ce qu'il TROUVE en amont : il ne les
touchera jamais.

Ces jeux sortent donc en **`ARRIÉRÉ AMONT`**, en WARNING, **comptés et nommés,
mais en code 0** — parce qu'un code non nul met le service cron au rouge chaque
jour pour un état que personne ne peut éteindre, et que c'est précisément
l'alarme que `health.py` décrit comme destructrice de toutes les autres. C'est
aussi la raison pour laquelle les tranches abandonnées avaient déjà été sorties
du `min`. Rien n'est masqué : `/health` continue de servir `stale: true` et
`withdrawn_slices.rows_over_threshold`, et la décision de périmètre — cesser ou
non de servir ces lignes — vit dans la file comme dette D1.

**Deux garde-fous**, sans lesquels cette branche avalerait de vraies pannes :
une seule ligne encore publiée au-delà du seuil et l'alerte reste ; et la plus
vieille ligne encore publiée doit être SOUS le seuil, sinon le jeu est
réellement périmé et le verdict redevient `JEU PÉRIMÉ`.

**Un `null` sort en 0, et ce n'est pas de la complaisance.** `null` veut dire
« la journalisation a commencé après l'heure attendue » : c'est l'état normal du
premier jour de service, et crier dessus apprendrait à ignorer ce script. Il est
quand même COMPTÉ et affiché — un `null` qui durerait des semaines est un signal
en soi, mais un signal qu'on lit, pas une alarme qu'on subit.

## Il laisse sa ligne dans `scheduler_runs`, qu'il ait trouvé quelque chose ou non

**Lot 26-2a** (`docs/phase0/saisie-fraicheur.md` §3). Mesuré le 2026-11-30 :
ce service sortait en 1 chaque matin depuis au moins le 25/11, sur sept
alertes, sans laisser aucune trace. Un import cassé ou une base injoignable
donnent le même rouge dans Railway : **il ne distinguait plus « il a parlé »
de « il est mort »**. Chaque passage écrit donc une ligne (`job` et `dataset`
`watchdog`) : `ok` quand il a pu lire l'état, avec le code (0 ou 1) et le
décompte en raison ; `failed` en code 3. `/health` la sert dans son bloc
`watchdog`, avec le passage attendu (`0 6 * * *`). Une ligne qui ne s'écrit
pas ne change pas le code de sortie : un journal ne fait pas tomber ce qu'il
observe.

## Ce que ce script ne sait PAS faire

**Il ne peut pas crier son propre silence.** Depuis le lot 26-2b c'est
`scripts.check_watchdog` (12:00 UTC) qui rougit à sa place, et ce script lit
en retour la ligne du témoin (alerte s'il s'est tu après avoir parlé). Ce qui
reste commun aux deux : Railway ou la base tombés ensemble.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import SchedulerRun
from app.log_redaction import install_secret_redaction
from app.routes.health import _freshness, _watchdog, _yahoo_lines
from app.services.scheduled_refresh import WATCHDOG, WITNESS, Job, next_run_after

logger = logging.getLogger("check_schedules")

EXIT_OK = 0
EXIT_ALERT = 1
EXIT_NO_DATABASE = 3



def _never_written(
    name: str,
    entry: dict[str, Any],
    observed: bool | None,
    schedule: dict[str, Any],
    alerts: list[str],
    undecided: list[str],
    healthy: list[str],
) -> None:
    """Classe un jeu `no_rows`. Mesures : `docs/phase0/fund-valuation-no-rows.md`.

    Un vide n'est légitime que si `/health` sert `rows_expected.count == 0` —
    aujourd'hui seul `fund_valuation` le sert, et son livre est vide en
    production. Pour les autres jeux, une table vide après un passage constaté
    n'est jamais légitime. Alerter sur TOUT `no_rows` aurait crié dès le
    premier soir sur le livre fictif, et un surveillant qui crie à tort apprend
    à être ignoré (dette D4).
    """
    expected = entry.get("rows_expected")
    count = expected.get("count") if isinstance(expected, dict) else None
    criterion = expected.get("criterion") if isinstance(expected, dict) else None
    last = schedule.get("last_run") or {}
    seen = last.get("started_at") or "aucune exécution enregistrée"

    if expected is not None and count == 0:
        healthy.append(f"{name} | ok | aucune ligne, et 0 attendue ({criterion})")
    elif expected is not None and count is None:
        undecided.append(f"{name} | INDÉCIDABLE | aucune ligne, attendu illisible")
    elif observed is True:
        what = f"{count} ligne(s) attendue(s)" if expected is not None else "table vide"
        alerts.append(
            f"{name} | JAMAIS ÉCRIT | {what} | passage constaté {seen}"
        )
    else:
        undecided.append(
            f"{name} | INDÉCIDABLE | aucune ligne, passage attendu non constatable"
        )


def _upstream_backlog(entry: dict[str, Any]) -> tuple[int, int] | None:
    """Le poids des lignes retirées de l'amont, quand elles portent TOUT le retard.

    Rend `(lignes au-delà du seuil, âge de la plus vieille ligne encore
    publiée)` sous DEUX conditions, et les deux sont nécessaires :

    1. chaque ligne au-delà du seuil est une ligne que l'amont ne publie plus —
       une seule ligne encore publiée au-delà du seuil et l'alerte reste, parce
       que celle-là, un refresh la répare ;
    2. **la plus vieille ligne encore publiée est, elle, SOUS le seuil.** C'est
       le garde-fou qui empêche cette branche de rendre muet un jeu réellement
       mort : le jour où l'ingestion s'arrête, les lignes confirmées vieillissent
       à leur tour, la condition tombe et le verdict redevient `JEU PÉRIMÉ`.
       Sans elle, un `universe` entièrement périmé passerait pour un arriéré.

    **Mesuré en production le 2026-11-09** (`docs/phase0/universe-min-tranche-retiree.md`) :
    les 2 785 lignes qui portent le `min` d'`universe` sont réparties sur 46
    places et portent TOUTES `upstream_confirmed_at IS NULL`. Sur les seules
    lignes confirmées par la dernière ingestion, le `min` serait au 2026-10-06,
    soit 34 jours sous un seuil de 100.

    Les deux nombres viennent du payload servi, jamais d'un calcul refait ici :
    `slices.rows_over_threshold` et `withdrawn_slices.rows_over_threshold` sont
    comparés tels quels. Un jeu qui ne sert pas ces blocs rend `None` et garde
    son verdict d'avant, au mot près.
    """
    slices = entry.get("slices") or {}
    withdrawn = entry.get("withdrawn_slices") or {}
    over = slices.get("rows_over_threshold")
    retirees = withdrawn.get("rows_over_threshold")
    if not isinstance(over, int) or not isinstance(retirees, int):
        return None
    if over <= 0 or retirees != over:
        return None
    # L'âge de la plus vieille ligne ENCORE PUBLIÉE : les deux termes sont
    # servis séparément (`health.py` les garde non dérivants), donc on les
    # additionne ici au lieu de redater quoi que ce soit.
    lag = withdrawn.get("oldest_confirmed_lag_days")
    ref = withdrawn.get("reference_age_days")
    if not isinstance(lag, int) or not isinstance(ref, int):
        return None
    confirmed_age = lag + ref
    cap = entry.get("max_age_days")
    if not isinstance(cap, int) or confirmed_age > cap:
        return None
    return over, confirmed_age


def _failed_run(schedule: dict[str, Any]) -> str | None:
    """Le passage constaté a-t-il ÉCHOUÉ ? Rend la ligne qui le dit, sinon `None`.

    **Dette D9, mesurée le 2026-11-11** (`docs/phase0/comite-job-soir.md` §3) :
    servi un `fund_valuation` dont `last_run.outcome` valait `failed`, ce
    surveillant rendait 0 alerte et le classait sain. Il lisait l'âge et le
    passage constaté, jamais l'issue — pour toute la grille. Le service cron
    rougissait (`scheduled_refresh` relaie le code), mais pas l'alerte, alors
    qu'un passage du comité en échec laisse un jeu `no_rows` légitime et frais.

    Lu seulement quand `expected_run_observed` vaut `true` : le `last_run` est
    alors le passage attendu lui-même. À `false`, le manque est le fait du
    jour et il est déjà dit ; à `null` (job manuel, journalisation tardive),
    il n'y a pas d'heure attendue, et l'humain qui a lancé le job a vu son
    échec — l'alerter chaque jour jusqu'à la relance serait l'alarme
    perpétuelle que `health.py` proscrit. C'est la limite nommée.

    Le code est relayé tel quel (2 refus de configuration, 3 source muette) et
    `reason` nomme l'étape : la ligne dit où chercher sans ouvrir Railway.
    """
    last = schedule.get("last_run") or {}
    if last.get("outcome") != "failed":
        return None
    return (
        f"commencé {last.get('started_at')} | code {last.get('exit_code')} | "
        f"{last.get('reason') or 'raison non servie'}"
    )


_ECHEANCES_MAX = 400
"""Garde-fou de boucle : une cadence absurde ne doit pas faire tourner le
surveillant sans fin. 400 échéances couvrent plus d'un an de cron quotidien."""


def _never_ran(name: str, schedule: dict[str, Any]) -> str | None:
    """Ce job n'a JAMAIS tourné — le motif qui manquait. Rend la ligne, ou `None`.

    **Ne pas confondre avec `_never_written`**, qui juge un JEU vide. Celle-ci
    juge le JOB : aucune ligne dans `scheduler_runs`, jamais, pas une.

    **Le trou, mesuré deux fois.** Le 2026-11-26 sur six jobs, puis le
    2026-12-02 sur deux de plus (`discovery_insiders` déclaré le 27/11,
    `watchdog_witness` le 30/11) : un job peut porter sa cadence, voir son
    script fusionné, et n'avoir **aucun service Railway qui le lance**. Un
    service cron ne se versionne pas (`docs/scheduled-refreshes.md` §6), donc
    la seule partie de la chaîne qui ne passe par aucune revue de code est
    celle qui décide si le code tourne.

    **Ce que ce verdict n'était pas.** L'information était déjà servie : la
    branche `observed is False` disait `PASSAGE MANQUÉ | … | dernier aucune
    exécution enregistrée`. Mais dans les **mêmes mots** qu'un cron vivant
    ratant une occurrence, et au milieu de quatre alertes quotidiennes. Ce qui
    manquait était le motif, pas la donnée.

    **Et il ne dit PAS « aucun service », parce que la base ne le sait pas.**
    Mesuré sur le cas réel : `proxy_contests` avait un service depuis le
    2026-11-26 à 23:25 UTC et n'avait jamais tourné, simplement parce qu'il a
    été créé **après** son heure du jeudi. Affirmer l'absence de service
    l'aurait accusé à tort. La ligne compte donc les échéances écoulées depuis
    la déclaration — une est un soupçon, deux une quasi-certitude — et nomme
    qui tranche : `scripts.check_services`, seul à lire la liste réelle.

    **`declared_on` est exigé**, et ce n'est pas une commodité : le verdict
    nomme la date de déclaration et compte depuis elle. Sans elle il n'a rien
    à dire, et la ligne retombe sur `PASSAGE MANQUÉ` plutôt que d'inventer un
    décompte. `/health` la sert pour tout job planifié (`Job.declared_on`, un
    test l'exige).

    Code de sortie inchangé : la ligne part dans `alerts`, donc 1. C'est une
    alerte qui change de nom, pas un motif neuf.
    """
    if schedule.get("last_run"):
        return None
    cron = schedule.get("cron")
    declared = schedule.get("declared_on")
    expected = schedule.get("last_expected_run_at")
    if not (isinstance(cron, str) and isinstance(declared, str) and isinstance(expected, str)):
        return None
    try:
        # Le jour de la déclaration n'est jamais jugé (dette D4-a) : on part de
        # sa toute fin, donc la première échéance comptée est postérieure.
        depart = datetime.fromisoformat(declared).replace(
            hour=23, minute=59, second=59, tzinfo=timezone.utc
        )
        butoir = datetime.fromisoformat(expected)
    except ValueError:
        return None
    # Une date sans fuseau rendrait la comparaison `suivant > butoir` impossible
    # (`TypeError`), et ferait tomber TOUT `_verdict`, donc le surveillant
    # entier. `scheduled_view` sert toujours de l'UTC conscient, mais le
    # garde-fou coûte une ligne et le surveillant ne doit pas mourir d'un champ.
    if butoir.tzinfo is None:
        return None

    compte, curseur = 0, depart
    while compte < _ECHEANCES_MAX:
        try:
            suivant = next_run_after(cron, curseur)
        except Exception:  # noqa: BLE001 — une cadence illisible ne tombe pas ici
            return None
        if suivant is None or suivant > butoir:
            break
        compte += 1
        curseur = suivant
    if compte <= 0:
        return None

    echues = (
        "1 heure attendue écoulée" if compte == 1
        else f"{compte} heures attendues écoulées"
    )
    return (
        f"{name} | JAMAIS LANCÉ | déclaré le {declared}, cadence « {cron} » | "
        f"{echues}, aucune ligne | si son service existe, il a été créé après "
        "sa première heure — `scripts.check_services` tranche"
    )


def _verdict(
    payload: dict[str, Any],
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Trie les jeux en quatre listes : à signaler, indécidables, sains, arriéré.

    Trois motifs d'alerte, et ils ne disent pas la même chose :

    - **jamais lancé** — le job n'a jamais exécuté une seule fois, pas une.
      Ni périmé ni en échec : **rien ne le lance**. C'est le cas mesuré le
      2026-11-26 sur six jobs et le 2026-12-02 sur deux de plus, où le code
      était livré et aucun service Railway ne le lançait. Cf. `_never_ran`,
      qui dit aussi pourquoi cette ligne n'affirme pas « aucun service ».
    - **passage manqué** — le cron n'a rien exécuté à l'heure attendue. La
      donnée peut être encore fraîche : c'est le signal PRÉCOCE, celui qui
      prévient avant que le jeu vieillisse.
    - **jeu périmé** — l'âge a dépassé son seuil. C'est le signal TARDIF, celui
      qui reste vrai même si la cause est ailleurs qu'un cron (source en panne,
      job manuel oublié).

    Les fondre ferait perdre la précocité du premier ; n'en garder qu'un
    laisserait passer l'autre moitié des pannes.

    Un troisième motif, lu avant la péremption : **passage en échec** — le cron
    a tourné à l'heure, et il a raté (cf. `_failed_run`). Ni l'âge ni le
    passage constaté ne le voient.

    Et un troisième état, qui n'est ni l'un ni l'autre : **l'arriéré amont**,
    un jeu périmé dont tout le retard est porté par des lignes que l'amont ne
    publie plus (cf. `_upstream_backlog`). Il est vrai, il est actionnable —
    cesser de servir ces lignes — mais **aucun refresh ne le répare**, donc le
    ranger avec les crons morts donnerait une alarme perpétuelle, celle que la
    doctrine de `health.py` nomme comme destructrice de toutes les autres.
    """
    alerts: list[str] = []
    undecided: list[str] = []
    healthy: list[str] = []
    arriere: list[str] = []

    for name, entry in sorted(payload.items()):
        schedule = (entry or {}).get("schedule") or {}
        observed = schedule.get("expected_run_observed")
        expected = schedule.get("last_expected_run_at")
        stale = (entry or {}).get("stale")
        age = (entry or {}).get("age_days")
        cap = (entry or {}).get("max_age_days")
        reason = (entry or {}).get("unavailable_reason")

        if observed is False and (jamais := _never_ran(name, schedule)):
            alerts.append(jamais)
        elif observed is False:
            last = schedule.get("last_run") or {}
            seen = last.get("started_at") or "aucune exécution enregistrée"
            alerts.append(
                f"{name} | PASSAGE MANQUÉ | attendu {expected} | dernier {seen}"
            )
        elif observed is True and (failed := _failed_run(schedule)):
            alerts.append(f"{name} | PASSAGE EN ÉCHEC | {failed}")
        elif stale is True and (backlog := _upstream_backlog(entry or {})):
            rows, confirmed_age = backlog
            arriere.append(
                f"{name} | ARRIÉRÉ AMONT | {rows} ligne(s) au-delà du seuil, "
                f"toutes retirées de l'amont | la plus vieille ligne encore "
                f"publiée a {confirmed_age} j < seuil {cap} j | aucun refresh ne "
                "les rajeunit"
            )
        elif stale is True:
            alerts.append(f"{name} | JEU PÉRIMÉ | âge {age} j >= seuil {cap} j")
        elif reason == "no_rows":
            # Un jeu jamais écrit sert `stale: null` pour toujours : aucune date
            # à vieillir, donc la péremption ne prendra jamais le relais. Avant
            # la dette D2-b il sortait SAIN, 10 jeux sur 10, avec la phrase
            # « âge None j < seuil ».
            _never_written(name, entry, observed, schedule, alerts, undecided, healthy)
        elif reason is not None:
            # `table_unreadable` : on n'a pas pu regarder. Pas un cron manqué,
            # mais jamais « sain » non plus.
            undecided.append(f"{name} | ILLISIBLE | {reason}")
        elif observed is None and schedule.get("mode") == "scheduled":
            undecided.append(
                f"{name} | INDÉCIDABLE | attendu {expected} | "
                "journalisation commencée après cette heure"
            )
        else:
            healthy.append(f"{name} | ok | âge {age} j < seuil {cap} j")

    return alerts, undecided, healthy, arriere


def watcher_state(block: dict[str, Any]) -> tuple[bool | None, str]:
    """Juge le bloc d'un veilleur : `(True, …)` muet ou en échec, `(False, …)`
    passé, `(None, …)` indécidable.

    Partagée avec `scripts.check_watchdog` (lot 26-2b) : le surveillant et son
    témoin se lisent par la même règle. Un code 1 n'est pas un échec : celui
    qui sort en 1 sur ses alertes a parlé.
    """
    observed = block.get("expected_run_observed")
    last = block.get("last_run") or {}
    expected = block.get("last_expected_run_at")
    if observed is False:
        seen = last.get("started_at") or "aucune exécution enregistrée"
        return True, f"PASSAGE MANQUÉ | attendu {expected} | dernier {seen}"
    if observed is True and (failed := _failed_run(block)):
        return True, f"PASSAGE EN ÉCHEC | {failed}"
    if observed is True:
        return False, f"ok | dernier passage {last.get('started_at')}"
    return None, f"INDÉCIDABLE | attendu {expected} | pas encore jugeable"


async def _record(
    *,
    outcome: str,
    reason: str,
    exit_code: int,
    started_at: datetime,
    job: Job = WATCHDOG,
) -> None:
    """Écrit la ligne du passage. **Ne change jamais le code de sortie.**

    Même règle que `scripts.scheduled_refresh.record_run` : sans base, ou table
    illisible, on logge et on rend le code du TRAVAIL. La fabrique de sessions
    est relue à l'appel, pas à l'import, pour qu'un test la remplace.
    """
    factory = db_module.AsyncSessionLocal
    if factory is None:
        return
    finished_at = datetime.now(timezone.utc)
    try:
        async with factory() as session:
            session.add(
                SchedulerRun(
                    job=job.name,
                    dataset=job.dataset,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_seconds=(finished_at - started_at).total_seconds(),
                    outcome=outcome,
                    reason=reason,
                    exit_code=exit_code,
                    age_days_before=None,
                )
            )
            await session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("trace `scheduler_runs` du surveillant non écrite (%s)", exc)



def yahoo_lines_state(block: dict[str, Any]) -> tuple[bool | None, str]:
    """(une ligne vient-elle de disparaître ?, la ligne à journaliser) — D236-5.

    Même forme que `watcher_state` : ce script ne RECALCULE rien, il lit le
    bloc que sert `/api/v1/health` et le juge. Un second calcul finirait par
    diverger sans que rien ne le dise.

    **Seule une disparition NOUVELLE rend `True`.** Une ligne absente depuis
    des semaines est servie, comptée et journalisée, mais ne rougit pas le
    service : un rouge que personne ne peut éteindre en relançant quoi que ce
    soit est l'alarme que `health.py` nomme destructrice de toutes les autres
    — même décision que l'arriéré amont, et pour la même raison.

    `None` quand le bloc n'a rien à juger : jamais vu, ou base illisible. Un
    `False` dirait « rien n'a disparu » là où on n'a pas pu regarder.
    """
    if not isinstance(block, dict) or block.get("checked_on") is None:
        return None, "lignes Yahoo | INDÉCIDABLE | aucun passage écrit"
    gone = block.get("disappeared")
    absent = block.get("absent_everywhere") or []
    unjudged = block.get("not_judged") or []
    if gone is None:
        return None, "lignes Yahoo | INDÉCIDABLE | bloc illisible"
    detail = (
        f"{len(absent)} absente(s) partout, {len(unjudged)} non jugée(s), "
        f"passage du {block['checked_on']}"
    )
    if gone:
        return True, (
            "lignes Yahoo | DISPARUES DEPUIS LE PASSAGE PRÉCÉDENT : "
            + ", ".join(gone)
            + f" | {detail}"
        )
    return False, f"lignes Yahoo | rien de neuf | {detail}"

def main(argv: list[str] | None = None) -> int:
    started_at = datetime.now(timezone.utc)
    install_secret_redaction()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    parser = argparse.ArgumentParser(
        description="Signale un passage de refresh manqué ou un jeu périmé."
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Rend le bloc `freshness` tel quel, pour inspection.",
    )
    args = parser.parse_args(argv)
    # UNE boucle pour la lecture ET l'écriture : le moteur asyncpg garde ses
    # connexions liées à la boucle qui les a ouvertes, et un second
    # `asyncio.run` ferait échouer l'écriture — en silence, puisqu'elle ne
    # change pas le code de sortie.
    return asyncio.run(_watch(as_json=args.as_json, started_at=started_at))


async def _watch(*, as_json: bool, started_at: datetime) -> int:
    """Lit l'état, le juge, écrit la ligne du passage, rend le code."""
    payload = await _freshness()

    # `_freshness` ne lève jamais : base absente ⇒ toutes les lignes portent
    # `database_unreachable`. C'est une panne d'infrastructure, pas un cron
    # manqué, et les confondre enverrait chercher la panne au mauvais endroit.
    reasons = {(e or {}).get("unavailable_reason") for e in payload.values()}
    if payload and reasons == {"database_unreachable"}:
        logger.error("SURVEILLANCE | BASE INDISPONIBLE | état illisible")
        # Tentée quand même : une base qui revient entre la lecture et
        # l'écriture laisse ainsi la trace de la panne. Sinon, rien de plus.
        await _record(
            outcome="failed",
            reason="base indisponible : état illisible",
            exit_code=EXIT_NO_DATABASE,
            started_at=started_at,
        )
        return EXIT_NO_DATABASE

    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))

    alerts, undecided, healthy, arriere = _verdict(payload)
    # Le témoin (lot 26-2b). Jamais vu : son service Railway se crée à la main,
    # et crier avant qu'il existe ajouterait chaque matin une alerte que seul ce
    # geste éteint. C'est une fois qu'il a parlé que son silence alerte.
    witness = await _watchdog(job=WITNESS)
    silent, line = watcher_state(witness)
    if witness.get("last_run") is None:
        undecided.append("watchdog_witness | INDÉCIDABLE | témoin jamais vu")
    else:
        bucket = {True: alerts, False: healthy, None: undecided}[silent]
        bucket.append(f"watchdog_witness | {line}")
    # Les lignes que Yahoo ne sert plus (D236-5), lues dans le MÊME bloc que
    # sert `/health` — jamais recalculées ici.
    fresh_loss, yahoo_line = yahoo_lines_state(await _yahoo_lines())
    {True: alerts, False: healthy, None: undecided}[fresh_loss].append(yahoo_line)
    for line in alerts:
        logger.error("SURVEILLANCE | %s", line)
    for line in arriere:
        logger.warning("SURVEILLANCE | %s", line)
    for line in undecided:
        logger.info("SURVEILLANCE | %s", line)
    for line in healthy:
        logger.info("SURVEILLANCE | %s", line)

    summary = (
        f"{'ALERTE' if alerts else 'ARRIÉRÉ AMONT' if arriere else 'RIEN À SIGNALER'}"
        f" | {len(alerts)} à signaler, {len(arriere)} arriéré(s) amont, "
        f"{len(undecided)} indécidable(s), {len(healthy)} sain(s)"
    )
    logger.info("SURVEILLANCE | %s", summary)
    code = EXIT_ALERT if alerts else EXIT_OK
    # `ok` en 0 COMME en 1 : le surveillant a fait son travail, qui est de
    # lire et de parler. C'est le code qui dit s'il a trouvé quelque chose, et
    # la raison combien — la ligne que Railway rougit sans la montrer.
    await _record(outcome="ok", reason=summary, exit_code=code, started_at=started_at)
    # **L'arriéré ne rougit PAS le service, et c'est le cœur de la décision.**
    # Un code non nul met le cron Railway au rouge, chaque jour, pour un état
    # que personne ne peut éteindre en relançant quoi que ce soit : c'est
    # exactement l'alarme que `health.py` nomme destructrice de toutes les
    # autres, et c'est déjà pour cette raison que les tranches abandonnées ont
    # été sorties du `min`. Rien n'est masqué pour autant — la ligne sort en
    # WARNING, elle est comptée dans le résumé, `/health` continue de servir
    # `stale: true` et `withdrawn_slices.rows_over_threshold`, et la décision de
    # périmètre vit dans la file (dette D1). Le garde-fou de
    # `_upstream_backlog` garantit qu'un jeu dont les lignes ENCORE PUBLIÉES
    # vieillissent repasse en alerte.
    return code


if __name__ == "__main__":
    sys.exit(main())
