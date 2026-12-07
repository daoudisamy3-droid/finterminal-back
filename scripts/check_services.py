"""Les jobs déclarés contre les services qui les lancent — le contrôle qui manquait.

    python -m scripts.check_services --projet <id> --environnement <id>

## Le trou que ça ferme, et pourquoi il a fallu deux fois pour le bâtir

Un service cron Railway **ne peut pas être versionné** : `cronSchedule` ne se
lit que dans le `railway.json` **du service**, tous les services partagent le
même dépôt donc le même fichier, et un fichier ne peut pas décrire douze
services qui ne diffèrent que par leur commande (`docs/scheduled-refreshes.md`
§6, §8). **La seule partie de la chaîne qui ne passe par aucune revue de code
est donc celle qui décide si le code tourne.**

Mesuré trois fois :

- **2026-11-26** — six jobs (`tenk_sections`, `presented_statements`,
  `revenue_segments`, `foreign_reports`, `fails_to_deliver`, `proxy_contests`)
  enregistrés avec leur cadence, leurs scripts fusionnés, et **aucun service**.
  Six écrans front BLOQUÉS, dont un annonçant un passage sur un service
  inexistant.
- **2026-12-02** — récidive sur `discovery_insiders` (déclaré le 27/11) et
  `watchdog_witness` (le 30/11), quatre jours après que le trou ait été bouché
  et qu'il ait été écrit noir sur blanc qu'il restait à bâtir ce contrôle.
  **19 choses planifiées dans le code, 17 services.** Coût mesuré :
  `discovery_metrics_insiders` périmé de 76 jours pour un seuil de 10, et le
  témoin du surveillant jamais passé — alors qu'il existe pour attraper un
  surveillant muet.
- **2026-12-02, le défaut symétrique**, posé par la réparation elle-même : le
  service du témoin a été créé avec `scheduled_refresh --job watchdog_witness`,
  un nom que `JOBS.get()` ne résout pas puisque `WITNESS` est déclaré hors du
  registre. **Il aurait échoué à son premier passage.** D'où le verdict
  `ORPHELIN`, que personne n'avait pensé à chercher.

## Ce qu'il compare, et ce qu'il ne compare JAMAIS

Il compare des **jobs**, jamais des noms de services. Mesuré : le doc
§6.c-terdecies prescrivait `cron-insiders`, le service réellement créé s'appelle
`cron-discovery-insiders` — les deux sont justes, et comparer les noms aurait
crié sur un service sain. Le seul lien fiable est la **commande de démarrage**.

## Pourquoi la lecture de Railway est séparée du jugement

`comparer()` est pure et testée en CI ; `lire_services()` parle au réseau et ne
l'est pas. Le dépôt interdit tout secret dans sa CI par décision écrite
(`.github/workflows/tests.yml` : « aucun secret, et c'est ce qui rend ce
workflow sûr »), donc la partie qui a besoin d'un jeton ne peut pas y tourner.
Le découpage n'est pas une élégance, c'est la conséquence de cette règle.

## Il signale, il ne répare pas

Aucune création, modification ou suppression de service. §7 du doc des refresh
pose le principe : ce qui engage de l'argent se fait par un humain, et une
absence non expliquée se lit comme un oubli que quelqu'un finit par « réparer ».
Chaque `MANQUANT` nomme la commande exacte à poser.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from app.log_redaction import install_secret_redaction
from app.services.scheduled_refresh import (
    JOBS,
    WATCHDOG,
    WITNESS,
    Job,
    cron_fields,
    iter_scheduled,
)

#: `(nom du service, startCommand, cronSchedule)` — tel que Railway les sert,
#: `None` compris. Les VALEURS de variables n'y sont pas, et c'est voulu : elles
#: finiraient dans un message Telegram puis sur le disque.
Service = tuple[str, str | None, str | None]

logger = logging.getLogger("check_services")


@dataclass(frozen=True)
class Ecart:
    """Un écart entre ce que le code déclare et ce que Railway lance.

    `job` est `None` pour un `ORPHELIN` (aucun job ne correspond), `service`
    est `None` pour un `MANQUANT` (aucun service ne le lance). `detail` est une
    phrase prête à lire, et ne contient jamais la valeur d'une variable — ni
    celle d'un `startCommand`, qui s'écrit à la main dans l'interface Railway
    et peut donc porter une clé en clair (cf. `_module_lisible`).
    """

    verdict: str
    job: str | None
    service: str | None
    detail: str


#: Du plus actionnable au moins actionnable : l'ordre dans lequel les écarts
#: sortent, pour que la première ligne du message soit celle qui coûte le plus.
ORDRE = (
    "MANQUANT",
    "SANS HORAIRE",
    "EN DOUBLE",
    "CADENCE DIVERGENTE",
    "CADENCE ILLISIBLE",
    "COMMANDE NON RÉSOLUE",
    "ORPHELIN",
)

_DRAPEAU_JOB = re.compile(r"--job[=\s]+([A-Za-z0-9_]+)")
_MODULE = re.compile(r"-m[=\s]+([A-Za-z0-9_.]+)")


def _module_lisible(commande: str | None) -> str:
    """Ce qu'on dit d'une commande ORPHELINE — **jamais la commande elle-même**.

    Un `startCommand` Railway est écrit à la main dans l'interface : rien
    n'empêche d'y poser une valeur en clair (`FRED_API_KEY=... python -m ...`).
    Ce détail part sur Telegram, où il resterait lisible indéfiniment. On ne
    recopie donc que le module `-m`, dont le motif n'admet que des identifiants
    pointés — et quand il n'y en a pas, on le dit sans montrer le reste.

    Le même raisonnement ne s'applique pas à `COMMANDE NON RÉSOLUE`, qui ne
    relaie que le nom du job capturé par `--job` : un identifiant, pas une
    valeur.
    """
    if not commande:
        return "Aucune commande de démarrage n'est posée sur ce service."
    if (trouve := _MODULE.search(commande)) is not None:
        return f"Elle lance `python -m {trouve.group(1)}`."
    return (
        "Sa commande ne porte aucun module `-m` lisible ; elle n'est pas "
        "recopiée ici, car un `startCommand` peut porter une valeur en clair."
    )


def references() -> dict[str, Job]:
    """Les jobs à cadence du registre, **plus les deux veilleurs**.

    `WATCHDOG` et `WITNESS` vivent hors de `JOBS` et `iter_scheduled()` ne les
    rend pas — mais `watchdog_witness` est l'une des deux pannes qui motivent ce
    contrôle. Les exclure ferait manquer au chantier la moitié de sa preuve,
    et c'est l'erreur que la première version de son design avait commise.
    """
    refs = {job.name: job for job in iter_scheduled()}
    refs[WATCHDOG.name] = WATCHDOG
    refs[WITNESS.name] = WITNESS
    return refs


def job_de_commande(commande: str | None, jobs: dict[str, Job]) -> str | None:
    """Le job qu'une commande de démarrage lance, ou `None`.

    Deux modes, dans cet ordre, et le second existe parce que les veilleurs ne
    portent pas de `--job` : `cron-watchdog` lance
    `python -m scripts.check_schedules` en direct.

    1. `--job <nom>`, si `<nom>` est un job connu ;
    2. `python -m <module>`, apparié au job dont le **premier pas**
       (`steps[0][0]`) est ce module.

    **Le mode 1 résout contre `JOBS`, pas contre `jobs`**, et c'est le correctif
    du défaut central : `scripts/scheduled_refresh.py` résout `--job` par
    `JOBS.get()`, et `JOBS` ne contient NI `watchdog` NI `watchdog_witness`. Un
    nom présent dans `references()` mais absent de `JOBS` n'est donc PAS
    apparié — il est signalé par `comparer` en `COMMANDE NON RÉSOLUE`. Sans
    cela, le service fautif du 2026-12-02 passait pour sain, et ce contrôle ne
    détectait pas la panne qui l'a motivé.

    **Le mode 2 compare le pas COMPLET**, module et arguments, et refuse
    d'apparier quand deux jobs restent candidats :
    `scripts.refresh_discovery_metrics` est le premier pas de `discovery_market`
    (`--stage market`) ET de `discovery_insiders` (`--stage insiders`).
    Apparier sur le module seul rendait le premier des deux dans l'ordre du
    dictionnaire — un job déclaré sain, l'autre `MANQUANT`, pour un seul
    service, et le verdict dépendait de l'ordre de déclaration.
    """
    if not commande:
        return None
    if m := _DRAPEAU_JOB.search(commande):
        nom = m.group(1)
        return nom if (nom in jobs and nom in JOBS) else None
    if m := _MODULE.search(commande):
        module = m.group(1)
        reste = commande[m.end():].split()
        candidats = [
            nom
            for nom, job in jobs.items()
            if job.steps and job.steps[0] and job.steps[0][0] == module
        ]
        if len(candidats) == 1:
            return candidats[0]
        exacts = [
            nom
            for nom in candidats
            if jobs[nom].steps[0][1:]
            and all(arg in reste for arg in jobs[nom].steps[0][1:])
        ]
        return exacts[0] if len(exacts) == 1 else None
    return None


def _memes_champs(gauche: str, droite: str) -> bool | None:
    """Deux cadences décrivent-elles les mêmes instants ? `None` si illisible.

    Sur les champs normalisés et jamais sur la chaîne : `0 23 * * 1-5` et
    `0 23 * * 1,2,3,4,5` sont la même cadence. `cron_fields` ne lit que du
    numérique — un `SUN` posé à la main côté Railway est donc illisible, et
    c'est le bon signal : il faut aller regarder.
    """
    try:
        return cron_fields(gauche) == cron_fields(droite)
    except Exception:  # noqa: BLE001 — une cadence fautive ne coule pas le contrôle
        return None


def comparer(jobs: dict[str, Job], services: list[Service]) -> list[Ecart]:
    """Les écarts entre `jobs` (la référence) et `services` (l'état réel).

    **Le code est la référence, Railway l'écart** : le code est relu, le champ
    Railway ne l'est par personne.

    **Le garde-fou qui évite l'alarme permanente** : un service n'est candidat
    à `ORPHELIN` que s'il porte une cadence ou une commande appariée. Le projet
    compte quatre services qui ne sont pas des crons — `finterminal-back`,
    `finterminal-front`, `Postgres`, `Redis` — et une règle naïve les
    signalerait tous les quatre, chaque jour, ce qui détruirait la valeur des
    autres alertes.
    """
    ecarts: list[Ecart] = []
    par_job: dict[str, list[Service]] = {nom: [] for nom in jobs}

    for service in services:
        nom_service, commande, cadence = service
        if (nom_job := job_de_commande(commande, jobs)) is not None:
            par_job[nom_job].append(service)
            continue
        # Le défaut du 2026-12-02 : un `--job` qui nomme un job RÉEL que le CLI
        # ne sait pas résoudre, parce qu'il vit hors du registre `JOBS`.
        drapeau = _DRAPEAU_JOB.search(commande or "")
        if drapeau and drapeau.group(1) in jobs and drapeau.group(1) not in JOBS:
            hors = drapeau.group(1)
            pas = jobs[hors].steps
            attendu = pas[0][0] if pas and pas[0] else "(premier pas inconnu)"
            ecarts.append(
                Ecart(
                    "COMMANDE NON RÉSOLUE",
                    hors,
                    nom_service,
                    f"le service « {nom_service} » lance `--job {hors}`, mais "
                    "`scripts/scheduled_refresh.py` résout ce drapeau par "
                    f"`JOBS.get()` et « {hors} » est déclaré HORS du registre "
                    "`JOBS` : le passage échoue à chaque fois. La bonne commande "
                    f"est `python -m {attendu}`, comme son voisin.",
                )
            )
            continue
        if cadence:  # un cron qui ne lance rien de connu
            ecarts.append(
                Ecart(
                    "ORPHELIN",
                    None,
                    nom_service,
                    f"le service « {nom_service} » a une cadence « {cadence} » et "
                    "sa commande ne correspond à aucun job déclaré : il tourne en "
                    f"échec à chaque passage. {_module_lisible(commande)}",
                )
            )
        # sans cadence et sans job apparié : ce n'est pas un cron, hors périmètre

    for nom, job in jobs.items():
        if job.cron is None:  # manuel par décision (cf. §7), jamais reproché
            continue
        trouves = par_job[nom]
        if not trouves:
            ecarts.append(
                Ecart(
                    "MANQUANT",
                    nom,
                    None,
                    geste(nom, job.cron),
                )
            )
            continue

        sans_horaire = [s for s in trouves if not s[2]]
        avec_horaire = [s for s in trouves if s[2]]

        for nom_service, _, _ in sans_horaire:
            ecarts.append(
                Ecart(
                    "SANS HORAIRE",
                    nom,
                    nom_service,
                    f"le service « {nom_service} » porte la bonne commande mais "
                    "aucune cadence : il ne se déclenchera jamais. Poser "
                    f"`cronSchedule` à « {job.cron} » — il n'y a pas de service "
                    "à créer.",
                )
            )

        if len(avec_horaire) > 1:
            noms = ", ".join(f"« {s[0]} »" for s in avec_horaire)
            ecarts.append(
                Ecart(
                    "EN DOUBLE",
                    nom,
                    avec_horaire[0][0],
                    f"{len(avec_horaire)} services lancent le job « {nom} » à une "
                    f"heure : {noms}. Deux passages écrivent deux fois dans la "
                    "même table ; n'en garder qu'un.",
                )
            )

        for nom_service, _, cadence in avec_horaire:
            memes = _memes_champs(job.cron, cadence or "")
            if memes is None:
                ecarts.append(
                    Ecart(
                        "CADENCE ILLISIBLE",
                        nom,
                        nom_service,
                        f"la cadence « {cadence} » du service « {nom_service} » "
                        "n'est pas lisible (cinq champs numériques attendus ; les "
                        "noms de jours ne sont pas acceptés). Le code déclare "
                        f"« {job.cron} ».",
                    )
                )
            elif not memes:
                ecarts.append(
                    Ecart(
                        "CADENCE DIVERGENTE",
                        nom,
                        nom_service,
                        f"le service « {nom_service} » est posé à « {cadence} » et "
                        f"le code déclare « {job.cron} ». Le code est la "
                        "référence : il est relu, le champ Railway ne l'est par "
                        "personne.",
                    )
                )

    return sorted(ecarts, key=lambda e: (ORDRE.index(e.verdict), e.job or "", e.service or ""))


#: Les variables se nomment par leur EXPRESSION DE RÉFÉRENCE, jamais par leur
#: valeur : une valeur lue chez Railway partirait dans un message Telegram puis
#: sur le disque dans `etat-pilote.json`, et `install_secret_redaction()` protège
#: les journaux, pas le texte relayé. Une référence n'est pas un secret.
_VARIABLES = {
    "toujours": ("DATABASE_URL=${{Postgres.DATABASE_URL}}",),
    "sec": (
        "REDIS_URL=${{Redis.REDIS_URL}}",
        "EDGAR_IDENTITY=${{finterminal-back.EDGAR_IDENTITY}}",
        "SEC_EDGAR_USER_AGENT=${{finterminal-back.SEC_EDGAR_USER_AGENT}}",
    ),
}


def geste(nom: str, cron: str) -> str:
    """Le geste de réparation, nommé mais jamais exécuté.

    Ne contient que des **expressions de référence** de variables, jamais une
    valeur : cf. `_VARIABLES`.
    """
    return (
        f"aucun service ne lance le job « {nom} » à une heure. À créer, sur le "
        "patron des services qui marchent : dépôt "
        "`daoudisamy3-droid/finterminal-back`, branche `main`, builder RAILPACK, "
        f"commande `python -m scripts.scheduled_refresh --job {nom}`, cadence "
        f"« {cron} », aucun domaine, aucun healthcheck, restartPolicyType NEVER, "
        "numReplicas 1. Variables : au minimum "
        f"{_VARIABLES['toujours'][0]} ; pour un job qui lit la SEC, aussi "
        f"{', '.join(_VARIABLES['sec'])}. Le profil exact se copie du service "
        "voisin qui lance le même code (cf. §6.c-* du doc des refresh)."
    )


# ---------------------------------------------------------------------------
# La lecture de Railway — l'API GraphQL, pas le CLI
#
# Raison mesurée : le `depot/` du pilote n'est PAS lié au projet
# (`railway status` → « No linked project found »), et le lier ajouterait un
# état par répertoire que le pilote ne possède pas. L'API ne demande qu'un
# jeton, déjà présent sur le poste.
#
# Les identifiants de projet et d'environnement sont des ARGUMENTS, jamais des
# constantes de ce dépôt : `check_services` n'a pas à savoir quel projet Railway
# l'héberge, sinon il devient intestable ailleurs.
# ---------------------------------------------------------------------------

API = "https://backboard.railway.com/graphql/v2"

REQUETE = """
query($id: String!) {
  project(id: $id) {
    services { edges { node {
      id name
      serviceInstances { edges { node {
        environmentId startCommand cronSchedule
      } } }
    } } }
  }
}
"""

EXIT_OK = 0
EXIT_ECART = 1
EXIT_RAILWAY = 2


def jeton_du_poste(chemin: Path | None = None) -> str:
    """Le jeton de la configuration Railway du poste. Aucun secret neuf.

    Lève plutôt que de rendre une chaîne vide : un appel non authentifié
    répondrait 401, et ce 401 ressemblerait à une panne de Railway — donc à un
    code 2 pour une cause qui n'est pas celle-là.
    """
    chemin = chemin or Path.home() / ".railway" / "config.json"
    try:
        conf = json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"configuration Railway illisible ({chemin}) : {exc}") from None
    utilisateur = conf.get("user") or {}
    for cle in ("token", "accessToken"):
        if utilisateur.get(cle):
            return str(utilisateur[cle])
    raise RuntimeError(f"aucun jeton dans {chemin} (clé `user.token` absente)")


def _appel(requete: str, variables: dict, jeton: str) -> dict:
    """Un appel GraphQL. Lève sur erreur réseau comme sur erreur GraphQL."""
    corps = json.dumps({"query": requete, "variables": variables}).encode()
    req = urllib.request.Request(
        API,
        data=corps,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + jeton,
            "User-Agent": "finterminal-check-services",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as reponse:
        charge = json.loads(reponse.read().decode())
    if charge.get("errors"):
        raise RuntimeError(f"GraphQL : {json.dumps(charge['errors'], ensure_ascii=False)}")
    return charge["data"]


def lire_services(*, projet: str, environnement: str, jeton: str) -> list[Service]:
    """Les services du projet, **filtrés sur un seul environnement**.

    Le filtre n'est pas un détail : un service de pré-production non filtré
    ferait passer son cron pour celui de la production, et le contrôle dirait
    « tout va bien ».

    Les VALEURS de variables ne sont pas lues, et c'est volontaire — cf. l'en-tête
    de `_VARIABLES`.
    """
    data = _appel(REQUETE, {"id": projet}, jeton)
    sortie: list[Service] = []
    projet_lu = data.get("project") or {}
    for arete in ((projet_lu.get("services") or {}).get("edges") or []):
        noeud = arete.get("node") or {}
        nom = noeud.get("name") or ""
        for arete_i in ((noeud.get("serviceInstances") or {}).get("edges") or []):
            instance = arete_i.get("node") or {}
            if instance.get("environmentId") != environnement:
                continue
            sortie.append((nom, instance.get("startCommand"), instance.get("cronSchedule")))
    return sortie


def _sans_jeton(texte: str, jeton: str | None) -> str:
    """Le jeton ne doit jamais sortir. `install_secret_redaction()` protège les
    journaux du dépôt, pas une chaîne qu'on formate soi-même."""
    return texte.replace(jeton, "***") if jeton else texte


def main(argv: list[str] | None = None) -> int:
    install_secret_redaction()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    parser = argparse.ArgumentParser(
        description="Compare les jobs à cadence déclarés aux services Railway qui les lancent."
    )
    parser.add_argument("--projet", required=True, help="identifiant du projet Railway")
    parser.add_argument(
        "--environnement", required=True, help="identifiant de l'environnement à lire"
    )
    args = parser.parse_args(argv)

    jeton: str | None = None
    try:
        jeton = jeton_du_poste()
        services = lire_services(
            projet=args.projet, environnement=args.environnement, jeton=jeton
        )
    except Exception as exc:  # noqa: BLE001 — toute cause rend le même verdict : illisible
        logger.error("RAILWAY ILLISIBLE | %s", _sans_jeton(str(exc), jeton))
        return EXIT_RAILWAY

    jobs = references()

    # « Lu, mais vide » n'est PAS « tout est manquant ». Sans ce garde-fou, un
    # `RAILWAY_ENV` périmé — ou une faute de frappe que personne ne relit —
    # produisait 19 MANQUANT, soit la pire alarme que ce contrôle puisse
    # émettre. La spec exige que « illisible » ne se confonde jamais avec
    # « tout va bien » ; la symétrie manquait.
    if not services:
        logger.error(
            "RAILWAY ILLISIBLE | aucun service lu dans l'environnement « %s » du projet "
            "« %s » : identifiant périmé ou erroné plutôt que %d jobs sans service.",
            args.environnement,
            args.projet,
            len(jobs),
        )
        return EXIT_RAILWAY
    apparies = sum(1 for (_, commande, _) in services if job_de_commande(commande, jobs))
    if not apparies:
        logger.error(
            "RAILWAY ILLISIBLE | %d services lus et AUCUN n'est apparié à un job : "
            "l'environnement lu n'est probablement pas celui qui héberge ces %d jobs.",
            len(services),
            len(jobs),
        )
        return EXIT_RAILWAY

    ecarts = comparer(jobs, services)
    if not ecarts:
        logger.info(
            "OK | %d jobs planifiés, %d services lus, aucun écart", len(jobs), len(services)
        )
        return EXIT_OK

    logger.error(
        "ALERTE | %d écart(s) sur %d jobs planifiés et %d services lus",
        len(ecarts),
        len(jobs),
        len(services),
    )
    for ecart in ecarts:
        logger.error("%s | %s | %s", ecart.verdict, ecart.job or ecart.service, ecart.detail)
    return EXIT_ECART


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
