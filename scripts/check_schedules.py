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
| **1** | au moins un passage attendu non constaté, un jeu périmé, un jeu jamais écrit ou une table illisible |
| **3** | base indisponible — on ne peut même pas lire l'état |

**Un `null` sort en 0, et ce n'est pas de la complaisance.** `null` veut dire
« la journalisation a commencé après l'heure attendue » : c'est l'état normal du
premier jour de service, et crier dessus apprendrait à ignorer ce script. Il est
quand même COMPTÉ et affiché — un `null` qui durerait des semaines est un signal
en soi, mais un signal qu'on lit, pas une alarme qu'on subit.

## Ce que ce script ne sait PAS faire

**Si lui-même ne tourne pas, personne ne le saura.** Un surveillant qui
surveille le surveillant n'existe pas, et la régression est infinie : elle est
nommée ici plutôt que masquée. Le garde-fou réel est que son service porte le
même cron et la même journalisation que les quatre autres, donc son silence se
lit au même endroit qu'eux.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from typing import Any

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.log_redaction import install_secret_redaction
from app.routes.health import _freshness

logger = logging.getLogger("check_schedules")

EXIT_OK = 0
EXIT_ALERT = 1
EXIT_NO_DATABASE = 3


def _verdict(payload: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
    """Trie les jeux en trois listes : à signaler, indécidables, sains.

    Deux motifs d'alerte, et ils ne disent pas la même chose :

    - **passage manqué** — le cron n'a rien exécuté à l'heure attendue. La
      donnée peut être encore fraîche : c'est le signal PRÉCOCE, celui qui
      prévient avant que le jeu vieillisse.
    - **jeu périmé** — l'âge a dépassé son seuil. C'est le signal TARDIF, celui
      qui reste vrai même si la cause est ailleurs qu'un cron (source en panne,
      job manuel oublié).

    Les fondre ferait perdre la précocité du premier ; n'en garder qu'un
    laisserait passer l'autre moitié des pannes.

    Et deux motifs qui n'ont pas d'âge, donc qu'aucun des deux premiers ne
    voit : **jeu jamais écrit** (`_never_written`, dette D2) et **table
    illisible**. Aucune ligne sans âge ne sort plus « saine » par défaut.
    """
    alerts: list[str] = []
    undecided: list[str] = []
    healthy: list[str] = []

    for name, entry in sorted(payload.items()):
        schedule = (entry or {}).get("schedule") or {}
        observed = schedule.get("expected_run_observed")
        expected = schedule.get("last_expected_run_at")
        stale = (entry or {}).get("stale")
        age = (entry or {}).get("age_days")
        cap = (entry or {}).get("max_age_days")
        reason = (entry or {}).get("unavailable_reason")

        if observed is False:
            last = schedule.get("last_run") or {}
            seen = last.get("started_at") or "aucune exécution enregistrée"
            alerts.append(
                f"{name} | PASSAGE MANQUÉ | attendu {expected} | dernier {seen}"
            )
        elif stale is True:
            alerts.append(f"{name} | JEU PÉRIMÉ | âge {age} j >= seuil {cap} j")
        elif observed is None and schedule.get("mode") == "scheduled":
            undecided.append(
                f"{name} | INDÉCIDABLE | attendu {expected} | "
                "journalisation commencée après cette heure"
            )
        elif reason == "no_rows":
            _never_written(name, entry, observed, alerts, undecided, healthy)
        elif reason is not None:
            # `table_unreadable` tombait ici dans « sain », avec un âge `None`.
            # Une table que `/health` ne sait pas lire n'a pas de garant.
            alerts.append(f"{name} | TABLE ILLISIBLE | {reason}")
        else:
            healthy.append(f"{name} | ok | âge {age} j < seuil {cap} j")

    return alerts, undecided, healthy


def _never_written(
    name: str,
    entry: dict[str, Any],
    observed: bool | None,
    alerts: list[str],
    undecided: list[str],
    healthy: list[str],
) -> None:
    """Un jeu dont la table est VIDE. Sa branche à part, et c'est la dette D2.

    Mesuré le 2026-11-08 : cette branche n'existait pas, et 10/10 jeux `no_rows`
    sortaient sains avec « âge None j < seuil ». `stale` y reste `null` pour
    toujours — il n'y a aucune date à vieillir —, donc un cron qui tourne sans
    jamais écrire n'aurait JAMAIS alerté.

    Le vide n'est légitime que là où `/health` sert `rows_due` et qu'il vaut
    `0` (`fund_valuation` avec un livre vide). Partout ailleurs, une table vide
    après un passage observé est une panne. Un compte illisible (`null`) ne
    prouve rien et reste indécidable : `null ≠ 0`.
    """
    if "rows_due" in entry:
        due = entry["rows_due"]
        criterion = entry.get("rows_due_criterion") or "critère non servi"
        if due is None:
            undecided.append(
                f"{name} | INDÉCIDABLE | aucune ligne | compte dû illisible ({criterion})"
            )
        elif due == 0:
            healthy.append(f"{name} | ok | aucune ligne | rien à écrire : 0 ({criterion})")
        else:
            alerts.append(
                f"{name} | JAMAIS ÉCRIT | aucune ligne | {due} dues ({criterion})"
            )
    elif observed is True:
        alerts.append(f"{name} | JAMAIS ÉCRIT | aucune ligne | passage attendu constaté")
    else:
        # Mode manuel, ou pas de passage attendu : rien ne dit encore que le
        # jeu aurait dû être écrit. Compté et affiché, pas crié.
        undecided.append(f"{name} | INDÉCIDABLE | aucune ligne | aucun passage attendu constaté")


def main(argv: list[str] | None = None) -> int:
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

    payload = asyncio.run(_freshness())

    # `_freshness` ne lève jamais : base absente ⇒ toutes les lignes portent
    # `database_unreachable`. C'est une panne d'infrastructure, pas un cron
    # manqué, et les confondre enverrait chercher la panne au mauvais endroit.
    reasons = {(e or {}).get("unavailable_reason") for e in payload.values()}
    if payload and reasons == {"database_unreachable"}:
        logger.error("SURVEILLANCE | BASE INDISPONIBLE | état illisible")
        return EXIT_NO_DATABASE

    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))

    alerts, undecided, healthy = _verdict(payload)
    for line in alerts:
        logger.error("SURVEILLANCE | %s", line)
    for line in undecided:
        logger.info("SURVEILLANCE | %s", line)
    for line in healthy:
        logger.info("SURVEILLANCE | %s", line)

    logger.info(
        "SURVEILLANCE | %s | %d à signaler, %d indécidable(s), %d sain(s)",
        "ALERTE" if alerts else "RIEN À SIGNALER",
        len(alerts),
        len(undecided),
        len(healthy),
    )
    return EXIT_ALERT if alerts else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
