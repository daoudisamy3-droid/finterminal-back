"""Planification des refresh — la grille, la décision, et l'heure d'après.

Ce module ne fait **aucune E/S**. Il porte trois choses, toutes pures :

1. **La grille** (`JOBS`) — un job par jeu reconstruit, avec sa cadence, l'endroit
   où il tourne, et les commandes qu'il enchaîne.
2. **La décision** (`decide`) — faut-il travailler, au vu de l'âge du jeu et de
   la règle de publication de sa source ? Rendue AVANT tout travail.
3. **L'heure d'après** (`next_run_after`) — servie par `/api/v1/health`, pour
   qu'un retard se lise comme normal ou anormal.

## Pourquoi la décision est prise sur l'ÂGE et pas sur le calendrier

Un cron qui déclenche « le travail » sans regarder l'état de la base a deux
défauts symétriques, et les deux se paient en silence :

- **une exécution ratée est perdue** — le conteneur redémarre pendant la
  fenêtre, personne ne le voit, et le jeu prend un trimestre de retard ;
- **une exécution en double refait tout** — un redéclenchement manuel le
  lendemain d'un cron réussi repaie 1,4 Go et 20 minutes pour réécrire les
  mêmes lignes.

En lisant l'âge d'abord, les deux disparaissent : **une exécution ratée se
rattrape au tour suivant** (le jeu est encore vieux, donc le job travaille), et
**une exécution en double ne coûte presque rien** (le jeu est frais, donc le job
sort en disant pourquoi). C'est la même propriété que `--date` sur
`snapshot_estimates`, généralisée à tous les jeux.

## `min_interval_days` n'est PAS `FRESHNESS_MAX_AGE_DAYS`

Deux seuils, deux questions, et les confondre casse l'un des deux :

| seuil | question | qui le lit |
|---|---|---|
| `min_interval_days` | « est-ce assez vieux pour que ça vaille le coup de retravailler ? » | le planificateur, avant de travailler |
| `FRESHNESS_MAX_AGE_DAYS` | « est-ce assez vieux pour qu'il faille s'inquiéter ? » | `/api/v1/health`, pour alerter |

Le premier est **plus court** que la cadence du cron (sinon un cron à l'heure
refuserait de travailler) ; le second est **plus long** (sinon il crierait entre
deux exécutions normales). L'ordre `min_interval_days < cadence <
max_age_days` est vérifié par un test, parce qu'une inversion ne casse rien
visiblement : elle rend juste le job inerte, ou l'alerte bruyante.

## Le fuseau est UTC, et il n'y a pas de discussion

Railway déclenche ses crons en UTC. Une expression calée sur une heure locale
dériverait de 60 minutes deux fois par an, dans le sens qui ramène le job
DANS la séance américaine une moitié de l'année — exactement ce que l'heure de
`snapshot_estimates` avait été choisie pour éviter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Literal

__all__ = [
    "Decision",
    "Job",
    "JOBS",
    "cron_fields",
    "decide",
    "job_for_dataset",
    "max_interval_between_runs",
    "next_run_after",
    "previous_run_at_or_before",
]


# ---------------------------------------------------------------------------
# Le cron, réduit à ce qu'on écrit vraiment — et qui REFUSE le reste
# ---------------------------------------------------------------------------
#
# Pas de dépendance neuve (`croniter`) pour cinq expressions : le dépôt épingle
# ses versions et une lib de plus se justifie par un besoin, pas par une
# commodité. En échange, ce parseur **refuse** ce qu'il ne sait pas faire au
# lieu de l'interpréter de travers — un `next_run_at` faux serait pire que pas
# de `next_run_at`, parce qu'il se lit comme une mesure.

_FIELD_BOUNDS: tuple[tuple[str, int, int], ...] = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("dom", 1, 31),
    ("month", 1, 12),
    ("dow", 0, 6),  # 0 = dimanche, convention cron standard
)


def _parse_field(raw: str, name: str, low: int, high: int) -> frozenset[int]:
    """Un champ cron → l'ensemble des valeurs qu'il accepte.

    Syntaxe admise : `*`, `n`, `a-b`, `*/s`, `a-b/s`, et des listes séparées par
    des virgules. Tout le reste lève — noms de mois, `?`, `L`, `#`, pas de
    silence.
    """
    values: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"cron : champ {name} vide dans « {raw} »")
        step = 1
        if "/" in part:
            part, _, step_raw = part.partition("/")
            if not step_raw.isdigit() or int(step_raw) < 1:
                raise ValueError(f"cron : pas invalide « {step_raw} » ({name})")
            step = int(step_raw)
        if part == "*":
            start, end = low, high
        elif "-" in part.lstrip("-"):
            start_raw, _, end_raw = part.partition("-")
            if not (start_raw.isdigit() and end_raw.isdigit()):
                raise ValueError(f"cron : plage invalide « {part} » ({name})")
            start, end = int(start_raw), int(end_raw)
        elif part.isdigit():
            start = end = int(part)
        else:
            raise ValueError(f"cron : valeur non supportée « {part} » ({name})")
        if start < low or end > high or start > end:
            raise ValueError(
                f"cron : « {part} » hors bornes [{low}, {high}] pour {name}"
            )
        values.update(range(start, end + 1, step))
    return frozenset(values)


def cron_fields(expression: str) -> tuple[frozenset[int], ...]:
    """`"0 23 * * 1-5"` → les cinq ensembles de valeurs acceptées.

    **Restreindre À LA FOIS le jour du mois et le jour de la semaine est
    refusé.** Le cron standard les combine en OU et non en ET : `0 3 1 * 1`
    tombe le 1er du mois **et** tous les lundis, ce que personne n'écrit
    volontairement. Plutôt que d'implémenter ce piège, on interdit d'y tomber.
    """
    parts = expression.split()
    if len(parts) != 5:
        raise ValueError(
            f"cron : 5 champs attendus, {len(parts)} reçus dans « {expression} »"
        )
    fields = tuple(
        _parse_field(raw, name, low, high)
        for raw, (name, low, high) in zip(parts, _FIELD_BOUNDS)
    )
    dom_restricted = fields[2] != _parse_field("*", "dom", 1, 31)
    dow_restricted = fields[4] != _parse_field("*", "dow", 0, 6)
    if dom_restricted and dow_restricted:
        raise ValueError(
            "cron : jour du mois ET jour de semaine restreints — le cron "
            "standard les combine en OU, ce qui n'est jamais l'intention. "
            f"Expression refusée : « {expression} »"
        )
    return fields


def _matches_day(fields: tuple[frozenset[int], ...], moment: date) -> bool:
    _, _, dom, month, dow = fields
    if moment.month not in month:
        return False
    # `isoweekday()` rend 1 (lundi) à 7 (dimanche) ; le cron veut 0 = dimanche.
    if moment.isoweekday() % 7 not in dow:
        return False
    return moment.day in dom


_SEARCH_HORIZON_DAYS = 400 * 4  # 4 ans : large au-delà de toute cadence servie


def next_run_after(expression: str, now: datetime) -> datetime | None:
    """Premier déclenchement STRICTEMENT après `now`. UTC, toujours.

    Balayage jour par jour puis minute par minute dans le jour retenu : au pire
    1 460 itérations de jour, contre 2 millions pour un balayage minute à
    minute sur le même horizon. `/api/v1/health` appelle cette fonction une fois
    par jeu à chaque requête — elle n'a pas le droit de coûter.
    """
    fields = cron_fields(expression)
    now = now.astimezone(timezone.utc)
    minutes = sorted(fields[0])
    hours = sorted(fields[1])
    day = now.date()
    for offset in range(_SEARCH_HORIZON_DAYS):
        candidate_day = day + timedelta(days=offset)
        if not _matches_day(fields, candidate_day):
            continue
        for hour in hours:
            for minute in minutes:
                candidate = datetime(
                    candidate_day.year,
                    candidate_day.month,
                    candidate_day.day,
                    hour,
                    minute,
                    tzinfo=timezone.utc,
                )
                if candidate > now:
                    return candidate
    return None


def max_interval_between_runs(
    expression: str,
    *,
    start: datetime | None = None,
    horizon_days: int = 366 * 6,
) -> timedelta | None:
    """L'écart MAXIMAL entre deux déclenchements consécutifs. Pur, dérivé.

    **Le seuil d'affichage et la cadence de rafraîchissement sont COUPLÉS, et
    rien ne le vérifiait.** `FRESHNESS_MAX_AGE_DAYS` doit être plus long que la
    cadence du cron, sinon l'alerte crie entre deux exécutions NORMALES — c'est
    écrit en prose en tête de ce module (« l'ordre `min_interval_days < cadence
    < max_age_days` ») et la « cadence » n'y était qu'un mot. Cette fonction la
    chiffre.

    Un cron trimestriel ne donne pas un écart mais quatre : mesuré sur
    `0 1 1 1,4,7,10 *`, les quatre écarts valent **90, 91, 92 et 92 jours**.
    C'est le plus GRAND qui borne le seuil, parce que c'est lui qui décide si
    l'alerte peut crier sans qu'aucune exécution n'ait été manquée.

    `horizon_days` est une FENÊTRE DE BALAYAGE, pas un seuil : six ans suffisent
    à voir tous les écarts de la cadence la plus lente du registre (semestrielle,
    12 déclenchements), et un horizon trop court rendrait un maximum trop petit
    — donc un invariant faussement rassurant. `None` quand l'expression ne
    déclenche pas deux fois dans la fenêtre, ou n'est pas une expression valide :
    jamais un écart de zéro, qui se lirait comme « pas de contrainte ».
    """
    try:
        cron_fields(expression)
    except ValueError:
        return None
    moment = (start or datetime(2026, 1, 1, tzinfo=timezone.utc)).astimezone(
        timezone.utc
    )
    limit = moment + timedelta(days=horizon_days)
    widest: timedelta | None = None
    previous: datetime | None = None
    while True:
        upcoming = next_run_after(expression, moment)
        if upcoming is None or upcoming > limit:
            break
        if previous is not None:
            gap = upcoming - previous
            widest = gap if widest is None or gap > widest else widest
        previous = upcoming
        moment = upcoming
    return widest


def previous_run_at_or_before(expression: str, now: datetime) -> datetime | None:
    """Dernier déclenchement à `now` ou avant. Symétrique de `next_run_after`.

    C'est cette date qui rend un retard LISIBLE : un jeu plus vieux que le
    dernier déclenchement prévu est un jeu dont une exécution a été manquée,
    et non un jeu qui attend son tour.
    """
    fields = cron_fields(expression)
    now = now.astimezone(timezone.utc)
    minutes = sorted(fields[0], reverse=True)
    hours = sorted(fields[1], reverse=True)
    day = now.date()
    for offset in range(_SEARCH_HORIZON_DAYS):
        candidate_day = day - timedelta(days=offset)
        if not _matches_day(fields, candidate_day):
            continue
        for hour in hours:
            for minute in minutes:
                candidate = datetime(
                    candidate_day.year,
                    candidate_day.month,
                    candidate_day.day,
                    hour,
                    minute,
                    tzinfo=timezone.utc,
                )
                if candidate <= now:
                    return candidate
    return None


# ---------------------------------------------------------------------------
# La grille
# ---------------------------------------------------------------------------

Where = Literal["railway", "workstation"]


@dataclass(frozen=True)
class Job:
    """Un jeu reconstruit, sa cadence, et ce qu'il faut lancer pour le rebâtir.

    `steps` est une SÉQUENCE de commandes, pas une seule : le trimestriel
    partage une archive de 1,4 Go entre quatre étapes, et la télécharger quatre
    fois serait 5,6 Go pour le même résultat. Séquentiel et jamais en
    parallèle — même règle que le préchauffage macro, pour la même raison : ces
    étapes écrivent dans la même base et tirent sur le même budget SEC.
    """

    name: str
    dataset: str
    steps: tuple[tuple[str, ...], ...]
    min_interval_days: int
    where: Where
    cron: str | None
    lock_key: int
    purpose: str
    publication_rule: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)
    # Le jour où ce `Job` est arrivé sur `main` (dette D4-a). Le surveillant ne
    # juge aucun passage attendu ce jour-là ou avant : mesuré le 2026-11-11,
    # `macro_regime_stress` était servi `false` pour un vendredi 2026-11-06
    # antérieur de quatre jours à sa déclaration, parce que le témoin de
    # journalisation (global, 2026-09-19) couvrait l'heure. Écrit à la main, à
    # côté du cron qu'il date ; un test exige qu'un job planifié le porte.
    declared_on: date | None = None

    @property
    def scheduled(self) -> bool:
        """Un job est planifié s'il a un cron ET qu'il tourne sur Railway."""
        return self.cron is not None and self.where == "railway"


# Les clés de verrou sont des entiers arbitraires mais FIGÉS : Postgres indexe
# ses verrous consultatifs par entier, et deux jobs qui partageraient une clé
# s'excluraient l'un l'autre sans raison. Numérotés à partir de 4_200_000 pour
# ne heurter aucune autre convention du projet (il n'y en a pas d'autre
# aujourd'hui — cette plage existe pour que la prochaine ait où aller).
_LOCK_BASE = 4_200_000


JOBS: dict[str, Job] = {
    # --- Quotidien --------------------------------------------------------
    "estimates": Job(
        name="estimates",
        dataset="analyst_estimates_capture",
        # DEUX étapes, et la seconde ne coûte aucun service Railway neuf
        # (D236-5) : elle relit le MÊME panel chez le MÊME fournisseur, une
        # minute après la capture des consensus. Un `Job` porte une
        # séquence ; `fails_to_deliver` y avait déjà ajouté le 13F.
        #
        # L'ordre compte : la capture des consensus d'abord, parce que
        # c'est elle dont un jour manqué ne se rattrape pas (une série
        # porte un point par jour). La surveillance, elle, se rattrape : un
        # soir sauté laisse un trou que la comparaison de deux passages
        # franchit sans rien inventer.
        steps=(
            ("scripts.snapshot_estimates",),
            ("scripts.watch_yahoo_lines",),
        ),
        min_interval_days=1,
        where="railway",
        cron="0 22 * * *",
        declared_on=date(2026, 9, 18),
        lock_key=_LOCK_BASE + 1,
        purpose=(
            "Consensus d'analystes : la série porte un point par jour, "
            "week-ends compris, et un trou y signifie une journée perdue."
        ),
        notes=(
            "22:00 UTC : après la clôture US dans les deux régimes d'heure "
            "d'été, après la clôture XETRA, et 2 h avant minuit UTC pour "
            "qu'un run lent ne date pas sa capture du lendemain.",
            "Seul job déjà câblé avant ce chantier.",
        ),
    ),
    # --- Chaque séance US -------------------------------------------------
    "discovery_market": Job(
        name="discovery_market",
        dataset="discovery_metrics_market",
        # DEUX étapes depuis R72-2a, et la seconde ne coûte aucun service
        # Railway neuf : la part hors bourse vendue à découvert du S&P 500 se
        # calcule le même soir, sur le même marché, après la publication
        # FINRA (22:18 UTC mesurée). Après l'étape `market` et jamais avant :
        # `run_steps` s'arrête au premier échec, donc une panne FINRA ou
        # Wikipédia ne peut pas priver le dépôt de ses cours du soir.
        steps=(
            ("scripts.refresh_discovery_metrics", "--stage", "market"),
            ("scripts.refresh_offexchange_short_share",),
        ),
        min_interval_days=1,
        where="railway",
        cron="0 23 * * 1-5",
        declared_on=date(2026, 9, 18),
        lock_key=_LOCK_BASE + 2,
        purpose=(
            "Cours, capitalisations et rendements du dividende : le jeu le plus "
            "périssable du dépôt, il change à chaque séance."
        ),
        notes=(
            "SANS `--archive` : l'étape `market` sait se passer des 1,4 Go et "
            "n'en a pas besoin tous les jours — la base d'actions ne change "
            "qu'au rythme des dépôts annuels, requalifiée par le trimestriel.",
            "Lundi à vendredi UTC : à 23:00 UTC on est encore le même jour à "
            "New York (18:00 ou 19:00 ET), donc chaque exécution suit la "
            "séance du jour. Un passage le week-end retéléchargerait les "
            "clôtures du vendredi.",
            "1 h après `estimates`, qui dure quelques dizaines de secondes : "
            "les deux ne se croisent jamais sur le même conteneur.",
            "**Seconde étape, la part hors bourse vendue à découvert du "
            "S&P 500** (R72-2a, `scripts.refresh_offexchange_short_share`) : "
            "deux pages Wikipédia, un fichier FINRA de ~520 Ko par séance et "
            "les clôtures d'environ 503 titres, lus en mémoire — toujours pas "
            "un octet sur le disque. Son âge se lit à part dans `/health` "
            "(`offexchange_short_share`, 4 jours).",
        ),
    ),
    # --- Chaque séance B3 -------------------------------------------------
    "b3_market_cap": Job(
        name="b3_market_cap",
        dataset="discovery_metrics_market_bvmf",
        steps=(("scripts.refresh_b3_market_cap",),),
        min_interval_days=1,
        where="railway",
        cron="30 21 * * 1-5",
        declared_on=date(2026, 9, 23),
        lock_key=_LOCK_BASE + 7,
        purpose=(
            "Capitalisation des lignes d'action de la place BVMF : cours B3 de "
            "la ligne × actions B3 de la MÊME catégorie, converti au fixing "
            "BCE du jour. Elle change à chaque séance, comme son homologue "
            "américaine."
        ),
        notes=(
            "**21:30 UTC, et l'heure est contrainte par trois choses.** B3 "
            "clôture à 17:00 à São Paulo et son after-market à 17:55, soit "
            "20:00 et 20:55 UTC — le Brésil n'a plus d'heure d'été depuis "
            "2019, donc l'écart ne dérive pas dans l'année, contrairement à "
            "celui de New York. 21:30 UTC est donc après la séance, et c'est "
            "encore le MÊME jour à São Paulo (18:30), donc chaque exécution "
            "date la séance du jour. Elle ne croise ni `estimates` (22:00) ni "
            "`discovery_market` (23:00) : le run mesuré dure ~6 min.",
            "Lundi à vendredi : un passage le week-end réécrirait la clôture "
            "du vendredi sous une date d'instantané plus jeune, donc une "
            "fraîcheur affichée meilleure que la donnée.",
            "**627 requêtes B3 par exécution** : une fiche `supplement` par "
            "racine (328) et une fiche `detail` par racine reconnue (299), "
            "à 0,20 s de pause chacune. B3 ne sert "
            "AUCUN en-tête de quota et Cloudflare est en frontal : le nombre "
            "d'appels est journalisé à chaque run parce qu'aucune réponse ne "
            "le dira. C'est la même interface que `cvm_bresil` : un blocage "
            "d'IP coûterait les deux chantiers, pas un seul.",
            "Aucun disque, aucune archive : 627 réponses JSON de quelques "
            "kilo-octets et 421 séries de cours lues en mémoire. La question "
            "qui maintient `quarterly_bulk` en manuel ne se pose pas.",
        ),
    ),
    # --- Trimestriel ------------------------------------------------------
    "universe": Job(
        name="universe",
        dataset="universe",
        steps=(("scripts.refresh_universe",),),
        min_interval_days=60,
        where="railway",
        cron="0 1 1 1,4,7,10 *",
        declared_on=date(2026, 9, 18),
        lock_key=_LOCK_BASE + 3,
        purpose=(
            "Univers FinanceDatabase : la liste des cotées bouge lentement, "
            "mais radiations et introductions s'accumulent en un trimestre."
        ),
        notes=(
            "93 Mo lus en flux, rien n'est conservé sur disque : tient dans un "
            "conteneur Railway sans réserve.",
            "01:00 UTC un 1er de trimestre : aucune contrainte de marché, donc "
            "l'heure est choisie pour ne croiser aucun autre job.",
        ),
    ),
    "thirteenf": Job(
        name="thirteenf",
        dataset="thirteenf_breadth",
        steps=(("scripts.refresh_13f",),),
        min_interval_days=60,
        where="railway",
        cron="0 2 12 3,6,9,12 *",
        declared_on=date(2026, 9, 18),
        lock_key=_LOCK_BASE + 4,
        purpose=(
            "Breadth institutionnelle 13F : un jeu structuré par trimestre, "
            "et rien entre deux."
        ),
        publication_rule="thirteenf_latest_published",
        notes=(
            "Le 12 et pas le 1er : les jeux structurés SEC paraissent "
            "`DATASET_PUBLICATION_LAG_DAYS` = 70 jours après la clôture. "
            "31/12 + 70 = 11 mars, 31/03 + 70 = 9 juin, 30/06 + 70 = "
            "8 septembre, 30/09 + 70 = 9 décembre — le 12 passe après les "
            "quatre, sans marge inutile.",
            "La garde de publication double le cron : même déclenché trop tôt "
            "à la main, le job refuse de retélécharger un trimestre déjà "
            "ingéré.",
            "2 × ~90 Mo en fichier temporaire, effacés à la sortie.",
        ),
    ),
    # --- Trimestriel, et PAS sur Railway ----------------------------------
    "quarterly_bulk": Job(
        name="quarterly_bulk",
        dataset="financial_metrics",
        steps=(
            ("scripts.refresh_bulk_facts", "--keep-zip"),
            (
                "scripts.refresh_discovery_metrics",
                "--stage",
                "bulk",
                "--stage",
                "classification",
                "--archive",
                "companyfacts.zip",
            ),
        ),
        min_interval_days=60,
        where="workstation",
        cron=None,
        lock_key=_LOCK_BASE + 5,
        purpose=(
            "Ratios financiers et scores de qualité du screener, plus la "
            "classification SIC. Les achats groupés d'initiés n'y sont plus "
            "(D57) : `discovery_insiders` les écrit seul, chaque semaine."
        ),
        notes=(
            "**1,409 Go téléchargés et écrits sur le disque du conteneur**, "
            "pour 19,30 Go de contenu lu à la volée. C'est le seul job dont "
            "le coût n'est ni le temps ni le réseau mais le DISQUE, et le "
            "disque d'un conteneur Railway est éphémère et non mesuré depuis "
            "le dépôt. Tant que la place n'est pas constatée sur le service "
            "cron, ce job reste manuel — un job qui remplit le disque d'un "
            "conteneur échoue à mi-parcours, sur une table peuplée.",
            "`--keep-zip` à la première étape : la seconde relit la même "
            "archive. Sans lui, ce seraient 2,8 Go pour le même résultat.",
            "Les deux étapes de découverte dans UN process (D29-1) : chacune "
            "a besoin de l'entité qui dépose pour XOM, DMRC et XPRO, et la "
            "retrouver coûte un parse du périmètre plus un appel à l'index "
            "SEC par ticker du cas C (946 au 2026-11-23). Une fois, pas deux.",
            "À relancer ~65 jours après chaque clôture trimestrielle, quand "
            "la saison de dépôt des 10-K et 10-Q est passée.",
        ),
    ),
    # --- Semestriel, et sur Railway parce qu'il ne touche AUCUN disque -----
    "cvm_bresil": Job(
        name="cvm_bresil",
        dataset="cvm_financial_metrics",
        steps=(("scripts.refresh_cvm_bresil",),),
        min_interval_days=150,
        where="railway",
        cron="0 3 1 6,12 *",
        declared_on=date(2026, 9, 19),
        lock_key=_LOCK_BASE + 6,
        purpose=(
            "Ratios financiers des émetteurs brésiliens, depuis les CSV DFP "
            "open data de la CVM. Dix-sept exercices, là où le chemin Yahoo "
            "hors US n'en sert que quatre."
        ),
        notes=(
            "**Sur Railway, contrairement à `quarterly_bulk`, et la raison est "
            "le disque.** Les dix-sept millésimes pèsent ~198 Mo, mais ils sont "
            "téléchargés EN MÉMOIRE un à un et libérés : l'empreinte est celle "
            "d'un millésime (13,6 Mo au pire) et **rien n'est écrit sur le "
            "disque du conteneur**. La question qui maintient `quarterly_bulk` "
            "en manuel — la taille d'un disque éphémère, non mesurable depuis "
            "le dépôt — ne se pose donc pas ici, plutôt que d'être tranchée à "
            "l'estime.",
            "**Semestriel, et la cadence est MESURÉE sur la saison de dépôt, "
            "pas lue dans une doc.** Sur le millésime 2024 : **86,1 % des "
            "dépôts reçus fin mars, 93,4 % fin avril, 95,3 % fin mai**. Un "
            "passage au 1er juin capte donc la saison entière. Le second, au "
            "1er décembre, existe pour deux raisons distinctes : la queue "
            "d'amendements court **jusqu'à deux ans** (le dernier dépôt du "
            "millésime 2024 a été reçu le 2026-04-17), et **9 émetteurs sur "
            "709 clôturent en février, mars ou juin** — leur exercice n'existe "
            "pas encore au 1er juin.",
            "Une cadence trimestrielle serait le défaut que "
            "`docs/doctrine-donnee-reconstruite.md` reproche à un refresh 13F "
            "planifié entre deux publications SEC : deux des quatre passages "
            "retéléchargeraient 198 Mo pour réécrire les mêmes lignes.",
            "03:00 UTC un 1er juin ou décembre : ne croise ni `universe` "
            "(01:00, 1er de trimestre civil), ni `thirteenf` (02:00, le 12), ni "
            "les deux quotidiens de 22:00 et 23:00.",
            "Durée mesurée bout en bout : **622 s**, dont 70 s de parse et "
            "551 s d'appariement B3. C'est l'appariement qui domine, et il est "
            "borné par sa pause de politesse (1 218 requêtes à 5/s) et non par "
            "le calcul — B3 n'est pas un régulateur du dépôt et n'a donc pas de "
            "limiteur partagé à emprunter.",
        ),
    ),
    # --- Mensuel ----------------------------------------------------------
    "b3_universe": Job(
        name="b3_universe",
        dataset="universe_b3_listed",
        steps=(("scripts.refresh_b3_universe", "--apply"),),
        min_interval_days=25,
        where="railway",
        cron="0 2 1 * *",
        declared_on=date(2026, 10, 3),
        lock_key=_LOCK_BASE + 8,
        purpose=(
            "Les lignes brésiliennes porteuses de ratios CVM que "
            "FinanceDatabase ignore : sans ligne dans `universe`, le screener "
            "ne peut pas les servir, son LEFT JOIN partant de l'univers."
        ),
        notes=(
            "**`--apply` est OBLIGATOIRE dans la commande, et c'est voulu.** "
            "Ce script est le seul du dépôt à écrire dans `universe` ; sa "
            "simulation est donc le DÉFAUT, et l'écriture s'écrit en toutes "
            "lettres. Un job planifié qui ne porterait pas le drapeau "
            "tournerait tous les mois sans jamais rien écrire — c'est le genre "
            "de panne silencieuse que la grille existe pour empêcher, donc un "
            "test épingle la commande exacte.",
            "**Mensuel, et la cadence est calée sur la fréquence de CHANGEMENT "
            "et non sur celle de publication** : les nouvelles cotations "
            "brésiliennes se comptent par unités chaque mois. 134 appels B3 et "
            "~60 s : le coût ne justifierait pas plus rare, et un trimestre "
            "laisserait une introduction invisible jusqu'à 90 jours.",
            "02:00 UTC le 1er du mois : ne croise ni `universe` (01:00, 1er de "
            "trimestre civil), ni `cvm_bresil` (03:00, 1er juin et décembre), "
            "ni `thirteenf` (02:00, le 12 du mois).",
            "**134 requêtes B3 par exécution**, une par code CVM distinct — "
            "pas une par symbole, et surtout pas l'annuaire paginé "
            "`GetInitialCompanies` (3 525 appels, ~26 min, et son piège "
            "`pageSize >= 150` qui rend 200 avec `results: []`). B3 ne sert "
            "aucun en-tête de quota : le nombre d'appels est journalisé parce "
            "qu'aucune réponse ne le dira.",
            "Aucun disque, aucune archive : 134 réponses JSON de quelques "
            "kilo-octets lues en mémoire.",
        ),
    ),
    # --- Chaque séance US, le livre fictif --------------------------------
    "fund_valuation": Job(
        name="fund_valuation",
        dataset="fund_valuation",
        # La TROISIÈME étape lit ce que la première vient d'écrire : elle
        # confronte la clôture réellement retenue par le fonds à celle d'un
        # second fournisseur (S10-1). L'ordre n'est pas indifférent — un
        # contrôle qui relirait yfinance de son côté vérifierait sa propre
        # lecture et pas celle du fonds.
        steps=(
            ("scripts.value_fund_book",),
            ("scripts.resolve_claims",),
            ("scripts.check_fund_closes",),
        ),
        min_interval_days=1,
        where="railway",
        cron="30 23 * * 1-5",
        declared_on=date(2026, 10, 31),
        lock_key=_LOCK_BASE + 9,
        purpose=(
            "Le portefeuille FICTIF de l'équipe du fonds : poser les prix "
            "d'entrée que les propositions de la veille ont rendus possibles, "
            "et ajouter une valorisation par ligne exposée. C'est la seule "
            "donnée du bloc qu'on ne peut pas reconstruire — la clôture servie "
            "demain pour aujourd'hui n'est plus celle qu'on aurait lue ce soir, "
            "et une séance manquée laisse un trou définitif dans la série qui "
            "porte l'alpha."
        ),
        notes=(
            "23:30 UTC, lundi à vendredi : à cette heure on est encore le même "
            "jour à New York (18:30 ou 19:30 ET), donc chaque exécution "
            "valorise la séance du jour. 30 minutes APRÈS `discovery_market` "
            "(23:00) pour ne pas croiser son conteneur.",
            "**Le job ne décide rien et ne juge rien.** Il pose un prix "
            "d'entrée à la première clôture POSTÉRIEURE à la proposition, ce "
            "qui est de l'arithmétique de calendrier, et n'écrit jamais de "
            "proposition : celles-ci viennent de `scripts.record_proposal`, "
            "lancé à la main depuis le poste.",
            "**Idempotent par le SCHÉMA et non par la décision d'âge** : une "
            "entrée déjà posée n'est jamais réécrite (`WHERE entry_price IS "
            "NULL`), et une valorisation déjà présente heurte "
            "`UniqueConstraint(position_id, session_date)`. Une relance le même "
            "soir ne change donc rien, et c'est voulu — un conteneur redémarré "
            "ou un lancement manuel sont des choses normales.",
            "Un soir sans aucune ligne n'est PAS un échec : le livre peut être "
            "vide, et sortir en code non nul apprendrait à ignorer l'alerte du "
            "cron.",
            "**Deuxième étape : le passage du comité noté** "
            "(`scripts.resolve_claims`, lot 11c-2b2), qui tranche et fige les "
            "affirmations échues. APRÈS la valorisation et jamais avant : "
            "`run_steps` s'arrête à la première étape en échec, donc dans cet "
            "ordre un passage en échec ne peut pas empêcher la séance du livre "
            "d'être écrite, et l'ordre inverse le pourrait (mesuré, "
            "`docs/phase0/comite-job-soir.md`). Un passage en échec sort le job "
            "en `failed` avec l'étape nommée ; le verdict d'une affirmation ne "
            "dépend pas du soir où on le calcule (il se lit à la séance "
            "d'échéance), donc un soir manqué se rattrape au suivant.",
            "Pas un jeu reconstruit : ni seuil `/health` ni surveillant neuf. "
            "Marge mesurée sur un an de soirs, valorisation plus dix minutes : "
            "1 h 20 au plus juste (le 31 décembre, avant `universe`).",
        ),
    ),
    "exclusions": Job(
        name="exclusions",
        dataset="exclusions",
        steps=(("scripts.refresh_exclusions",),),
        min_interval_days=5,
        where="railway",
        cron="0 4 * * 6",
        declared_on=date(2026, 11, 1),
        lock_key=_LOCK_BASE + 10,
        purpose=(
            "Les sept listes d'exclusion éthique du lot 2 : AFSC, l'OHCHR, KLP, "
            "OFAC NS-CMIC et les trois listes de sanctions. Elles décident si "
            "une proposition, même fictive, peut porter sur un titre — donc "
            "une liste périmée est pire qu'une liste absente : elle autorise."
        ),
        notes=(
            "Samedi 04:00 UTC, et l'heure n'a aucune contrainte de marché : "
            "aucune de ces sources ne dépend d'une séance. Elle ne croise donc "
            "qu'un seul autre job de la grille, et aucun le samedi.",
            "**Hebdomadaire, et c'est l'empreinte qui rend la cadence tenable** "
            ": le job ne réécrit un instantané que si le SHA-256 du fichier a "
            "changé. Sans cette garde, sept sources quotidiennes feraient "
            "5 040 lignes par jour, soit 1,8 million par an, pour des listes "
            "dont trois bougent par mois.",
            "**Le seuil d'âge ne porte PAS sur l'instantané mais sur la date de "
            "vérification** (`exclusion_source_state.last_checked_on`). "
            "Mesuré : le fichier public d'AFSC n'a pas bougé depuis 16 mois, "
            "donc un seuil sur `snapshot_date` crierait sur une source en "
            "parfait état. L'âge de chaque liste est servi séparément par "
            "`/api/v1/exclusions/sources`.",
            "**Une source muette ne fait pas tomber les autres et n'efface pas "
            "sa liste** : seul son état est écrit, avec son motif, et sa "
            "dernière liste continue d'être servie. Le job sort en code 1 pour "
            "qu'un échec reste visible, mais les six autres sources sont à "
            "jour.",
            "Le rapprochement APPROCHÉ n'est pas dans ce job : il demande un "
            "arbitrage humain, donc il se propose par "
            "`python -m scripts.propose_exclusion_matches` et n'entre en base "
            "que validé. Le job n'écrit que les rapprochements déterministes.",
        ),
    ),
    # --- Hebdomadaire, les achats groupés d'initiés -------------------------
    "discovery_insiders": Job(
        name="discovery_insiders",
        dataset="discovery_metrics_insiders",
        steps=(("scripts.refresh_discovery_metrics", "--stage", "insiders"),),
        min_interval_days=5,
        where="railway",
        cron="0 5 * * 0",
        declared_on=date(2026, 11, 27),
        lock_key=_LOCK_BASE + 18,
        purpose=(
            "Les achats groupés d'initiés du screener, depuis le dernier jeu "
            "trimestriel Insider Transactions Data Sets de la SEC (D57). Sorti "
            "de `quarterly_bulk`, qui téléchargeait 1,41 Go pour un jeu de "
            "8,7 Mo lu en 6,6 s (`docs/phase0/inities-planifies.md`)."
        ),
        notes=(
            "**Hebdomadaire** : la SEC publie le jeu quelques jours après la "
            "clôture du trimestre, sans date garantie (`2026q3` daté du "
            "07/10). Un passage dont le jeu n'a pas changé le réécrit à "
            "l'identique ; seul `insider_snapshot_date` avance, et c'est ce "
            "que `/health` date.",
            "Dimanche 05:00 UTC : les autres matins à 05:00 portent déjà un "
            "job, aucun autre ne déclenche à cette minute sur deux ans "
            "(vérifié par un test), et `cron-watchdog` (06:00) passe après.",
            "**SANS `--archive`**, donc sans l'entité qui dépose de D29 : "
            "mesuré sur `2026q3`, XOM et XPRO y ont encore 3 et 2 dépôts sous "
            "l'ancienne entité, et 0 acheteur des deux côtés — aucune valeur "
            "servie ne change. Les jeux suivants les portent sous la holding.",
            "**Le jeu se remplace entier** : toute ligne qui ne porte pas le "
            "jeu écrit perd ses colonnes d'initiés (`null`, pas 0). Mesuré : "
            "738 émetteurs acheteurs de `2026q1` sans achat dans `2026q3` "
            "auraient gardé leur ancien compte.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`) dans ses variables : sans contact déclaré "
            "la SEC refuse, et le job sort en 2.",
        ),
    ),
    # --- Hebdomadaire, le régime macro -------------------------------------
    "macro_regime_stress": Job(
        name="macro_regime_stress",
        dataset="macro_regime_stress",
        steps=(("scripts.refresh_macro_regime",),),
        min_interval_days=5,
        where="railway",
        cron="0 5 * * 5",
        declared_on=date(2026, 11, 10),
        lock_key=_LOCK_BASE + 11,
        purpose=(
            "L'axe stress du régime macro (lot 10a) : un Markov à deux régimes "
            "sur `NFCI`, en probabilités FILTRÉES, recalculé à chaque "
            "publication de la série plutôt qu'à chaque requête. Mesuré en "
            "Phase 0 : 0,62 s d'ajustement pour un résultat qui ne change "
            "qu'une fois par semaine."
        ),
        notes=(
            "**Vendredi** 05:00 UTC, et pas jeudi : la Fed de Chicago annonce "
            "`NFCI` le mercredi, mais FRED date sa livraison du JEUDI — mesuré "
            "le 2026-11-10 par le MCP, l'observation du 2026-10-30 porte "
            "`realtime_start` 2026-11-05, un jeudi. Un calcul le jeudi à 05:00 "
            "lirait donc la semaine d'avant. Aucun autre job de la grille ne "
            "tourne le vendredi à cette heure.",
            "**Le seuil d'âge porte sur le JOUR DU CALCUL**, pas sur la "
            "dernière observation de la série, qui a 7 jours le jour du calcul "
            "et jusqu'à 13 avant la livraison suivante : même décision que `exclusions`, même invariant "
            "`min_interval_days` 5 < cadence 7 < `max_age_days` 10.",
            "**Un ajustement qui renonce s'écrit quand même**, probabilité "
            "`null` et raison nommée, et le job sort en 1. Une source muette "
            "n'écrit rien : l'âge monte, et c'est le signal voulu.",
            "Le service Railway exige `FRED_API_KEY` dans ses variables : "
            "sans elle, `FredClient` refuse d'appeler et le job sort en 1.",
        ),
    ),
    # --- Hebdomadaire, les états tels que présentés -------------------------
    "presented_statements": Job(
        name="presented_statements",
        dataset="presented_statements",
        steps=(("scripts.refresh_presented_statements",),),
        min_interval_days=5,
        where="railway",
        cron="0 4 * * 0",
        declared_on=date(2026, 11, 23),
        lock_key=_LOCK_BASE + 12,
        purpose=(
            "Les trois états financiers des titres suivis tels que l'émetteur "
            "les présente, une colonne par dépôt annuel (R34-1a). Jamais lus à "
            "la demande : cinq 20-F de RIO se lisent en 135 s (R34-0, C6)."
        ),
        notes=(
            "**Hebdomadaire, et c'est la garde par dépôt qui le rend tenable** "
            ": un titre dont le dernier dépôt annuel n'a pas changé n'est pas "
            "relu, seul `checked_on` avance. Un dépôt neuf arrive une fois par "
            "an et par titre ; une semaine est le retard maximal avant qu'il "
            "soit servi.",
            "Dimanche 04:00 UTC : aucun autre job de la grille ne déclenche à "
            "cette minute (vérifié sur deux ans par un test) — 03:00 aurait "
            "croisé `cvm_bresil` les 1er juin et décembre tombant un dimanche "
            "— et `cron-watchdog` (06:00) passe après.",
            "**Le seuil d'âge porte sur `checked_on`, le jour de la "
            "vérification**, pas sur le dépôt, qui a jusqu'à douze mois quand "
            "tout va bien : même décision que `exclusions`, même invariant "
            "`min_interval_days` 5 < cadence 7 < `max_age_days` 10.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`) dans ses variables : sans contact déclaré "
            "la SEC refuse, et le job sort en 2.",
        ),
    ),
    # --- Hebdomadaire, les défauts de livraison ------------------------------
    "fails_to_deliver": Job(
        name="fails_to_deliver",
        dataset="fails_to_deliver",
        # Le second pas est le 13F (D151) : la SEC l'a publié deux jours APRÈS
        # le 12 en septembre 2026, et `thirteenf` n'y repasse qu'en mars.
        steps=(
            ("scripts.refresh_fails_to_deliver",),
            ("scripts.refresh_13f", "--if-new"),
        ),
        min_interval_days=5,
        where="railway",
        cron="0 5 * * 3",
        declared_on=date(2026, 11, 23),
        lock_key=_LOCK_BASE + 13,
        purpose=(
            "Un an de défauts de livraison publiés par la SEC (24 fichiers "
            "bimensuels) pour les titres suivis, remplacé en une transaction "
            "(R40-1a). Les adresses se lisent sur la page, chaque fichier est "
            "contrôlé par sa queue."
        ),
        notes=(
            "**Hebdomadaire, parce que la SEC ne garantit aucune date** : la "
            "première quinzaine « at the end of the month », la seconde "
            "« about the 15th of the next month ». Une semaine est le retard "
            "maximal ; un passage où la page liste les mêmes fichiers et les "
            "titres suivis sont les mêmes ne télécharge rien, seul "
            "`checked_on` avance.",
            "Mercredi 05:00 UTC : aucun autre job de la grille ne déclenche à "
            "cette minute sur deux ans (vérifié par un test), et "
            "`cron-watchdog` (06:00) passe après.",
            "**Le passage cherche aussi un 13F neuf** (D151, "
            "`docs/phase0/13f-publication.md`) : deux requêtes `HEAD`, et "
            "2 × ~90 Mo seulement quand le trimestre publié dépasse la table. "
            "Un échec du 13F fait sortir CE job en échec, étape nommée.",
            "**Le jeu se remplace entier ou pas du tout** : un fichier refusé "
            "(en-tête, compte ou quantité de la queue) ou injoignable laisse "
            "l'ancien jeu, son âge monte et le job sort en 1. C'est la "
            "condition du zéro cité : tous les fichiers lus pour les mêmes "
            "symboles.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`) dans ses variables : sans contact déclaré "
            "la SEC refuse, et le job sort en 2.",
        ),
    ),
    # --- Hebdomadaire, les courses aux procurations ----------------------------
    "proxy_contests": Job(
        name="proxy_contests",
        dataset="proxy_contests",
        steps=(("scripts.refresh_proxy_contests",),),
        min_interval_days=5,
        where="railway",
        cron="0 5 * * 4",
        declared_on=date(2026, 11, 24),
        lock_key=_LOCK_BASE + 14,
        purpose=(
            "Les formulaires de contestation (DEFC14A, DFAN14A…) qui visent "
            "chaque titre suivi sur trois ans, avec leurs déposants tels que "
            "l'en-tête les écrit (R42-1b). Hors route : les en-têtes de DIS "
            "coûtent 84 s (R42-0)."
        ),
        notes=(
            "**Hebdomadaire** : une course dure des semaines entre le premier "
            "dépôt et l'assemblée (PSX : 2025-03-04 → 2025-05-20, R42-0) ; "
            "une semaine de retard au plus. Un titre dont l'index liste les "
            "mêmes numéros d'accès ne relit aucun en-tête, seul `checked_on` "
            "avance.",
            "Jeudi 05:00 UTC : aucun autre job de la grille ne déclenche à "
            "cette minute sur deux ans (vérifié par un test), et "
            "`cron-watchdog` (06:00) passe après.",
            "**Un titre se remplace entier ou pas du tout** : un index ou un "
            "en-tête illisible laisse ses lignes d'avant, son âge monte et le "
            "job sort en 1. C'est la condition du zéro cité.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`) dans ses variables : sans contact déclaré "
            "la SEC refuse, et le job sort en 2.",
        ),
    ),
    # --- Hebdomadaire, les communiqués des émetteurs étrangers -----------------
    "foreign_reports": Job(
        name="foreign_reports",
        dataset="foreign_reports",
        steps=(("scripts.refresh_foreign_reports",),),
        min_interval_days=5,
        where="railway",
        cron="0 5 * * 2",
        declared_on=date(2026, 11, 24),
        lock_key=_LOCK_BASE + 15,
        purpose=(
            "Les 6-K de chaque titre suivi sur 365 jours, avec le tableau des "
            "documents de leur page d'index tel que publié (R45-1a). Hors "
            "route : 0,298 s par page d'index × 74 6-K chez NVO = 22 s (R45-0 C3)."
        ),
        notes=(
            "**Hebdomadaire** : un 6-K est un communiqué déjà publié ailleurs "
            "(bourse d'origine) ; une semaine de retard au plus. Seul un numéro "
            "d'accès jamais lu coûte une page d'index ; un titre dont l'index "
            "n'a pas changé n'en relit aucune, seul `checked_on` avance.",
            "Mardi 05:00 UTC : aucun autre job de la grille ne déclenche à "
            "cette minute sur deux ans (vérifié par un test), et "
            "`cron-watchdog` (06:00) passe après.",
            "**Un titre se remplace entier ou pas du tout** : une page "
            "illisible après une relecture laisse ses lignes d'avant, son âge "
            "monte et le job sort en 1. Les 7 pages en 404 du gel R45-0 "
            "rendaient 200 le jour même vers 04:40 UTC : un 404 n'est pas une "
            "absence publiée.",
            "Aucun sujet, aucun classement : la règle d'extraction a échoué "
            "deux fois (R45-0b 13/30, R45-0c 17/30), le document n'est pas lu.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`) dans ses variables : sans contact déclaré "
            "la SEC refuse, et le job sort en 2.",
        ),
    ),
    # --- Hebdomadaire, le chiffre d'affaires par segment et par zone ----------
    "revenue_segments": Job(
        name="revenue_segments",
        dataset="revenue_segments",
        steps=(("scripts.refresh_revenue_segments",),),
        min_interval_days=5,
        where="railway",
        cron="0 5 * * 1",
        declared_on=date(2026, 11, 24),
        lock_key=_LOCK_BASE + 16,
        purpose=(
            "Le chiffre d'affaires de chaque titre suivi découpé par segment "
            "et par zone, tel que publié dans son dernier dépôt annuel, seul "
            "ou croisé (R35-1a). Hors route : un 20-F se lit en 16 à 40 s "
            "(RIO, R34-0 C6)."
        ),
        notes=(
            "**Hebdomadaire, et c'est la garde par dépôt qui le rend tenable** "
            ": un titre dont le dernier dépôt annuel n'a pas changé n'est pas "
            "relu, seul `checked_on` avance. Un dépôt neuf arrive une fois par "
            "an et par titre.",
            "Lundi 05:00 UTC : aucun autre job de la grille ne déclenche à "
            "cette minute sur deux ans (vérifié par un test), et "
            "`cron-watchdog` (06:00) passe après.",
            "**Rien n'est sommé ni réparti** : NVO publie des zones imbriquées "
            "(+44 % sommées, R35-0 C2) et 10 titres sur 15 des lignes de "
            "rapprochement (R35-0b K6), gardées telles quelles avec leur axe.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`) dans ses variables : sans contact déclaré "
            "la SEC refuse, et le job sort en 2.",
        ),
    ),
    # --- Hebdomadaire, les sections du 10-K -----------------------------------
    "tenk_sections": Job(
        name="tenk_sections",
        dataset="tenk_sections",
        steps=(("scripts.refresh_tenk_sections",),),
        min_interval_days=5,
        where="railway",
        cron="0 5 * * 6",
        declared_on=date(2026, 11, 24),
        lock_key=_LOCK_BASE + 17,
        purpose=(
            "Le volume des sections activité, facteurs de risque, "
            "cybersécurité et commentaire de la direction des deux derniers "
            "10-K de chaque titre suivi, avec les sections refusées et leur "
            "cause (R47-1a). Hors route : 7,37 s par 10-K en médiane, 28,3 s "
            "au pire (R47-0b B5)."
        ),
        notes=(
            "**Hebdomadaire, et c'est la garde par dépôt qui le rend tenable** "
            ": un 10-K déposé ne change plus, seul un numéro d'accès jamais lu "
            "(ou illisible la fois d'avant) coûte une lecture ; un titre dont "
            "l'index n'a pas changé n'en relit aucune, seul `checked_on` avance.",
            "Samedi 05:00 UTC : les cinq matins de semaine portent déjà un job "
            "SEC à cette minute ; aucun autre job de la grille ne déclenche à "
            "celle-ci sur deux ans (vérifié par un test), `exclusions` "
            "(samedi 04:00) ne lit pas la SEC, et `cron-watchdog` (06:00) "
            "passe après.",
            "**Un 10-K illisible est une ligne nommée**, relue au passage "
            "suivant, et ne fait tomber ni le titre ni le job : edgartools "
            "rend `None` quand la page d'index ne vient pas (R47-0b, 7 titres "
            "sur 15 au premier passage). Un index illisible laisse les lignes "
            "d'avant du titre, son âge monte et le job sort en 1.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`) dans ses variables : sans contact déclaré "
            "la SEC refuse, et le job sort en 2.",
        ),
    ),
    # --- Chaque séance, les multiples et la volatilité implicite (P26, R132) --
    "valuation_multiples": Job(
        name="valuation_multiples",
        dataset="valuation_multiples_capture",
        # DEUX étapes depuis R171, et la seconde ne coûte aucun service
        # Railway neuf : la courbe des échéances des 21 matières se lit chez le
        # MÊME fournisseur, le même soir, après le règlement de tous les
        # contrats (CME, ICE US, ICE Endex) et avant la réouverture de Globex
        # (23:00 UTC). Après les multiples et jamais avant : `run_steps`
        # s'arrête au premier échec, donc une panne de la courbe ne peut pas
        # priver le dépôt de ses multiples.
        steps=(
            ("scripts.refresh_capture_multiples",),
            ("scripts.refresh_futures_curve",),
        ),
        min_interval_days=1,
        where="railway",
        cron="40 22 * * 1-5",
        declared_on=date(2026, 12, 28),
        lock_key=_LOCK_BASE + 21,
        purpose=(
            "Ratios et multiples du jour (/ratios) et volatilité implicite à "
            "la monnaie par échéance (/implied-volatility), positions puis "
            "titres suivis : lus à la demande et jamais gardés, et aucune "
            "source gratuite n'en revend le passé."
        ),
        notes=(
            "22:40 UTC du lundi au vendredi : après la clôture US dans les "
            "deux régimes d'heure d'été, 40 min après `estimates` (22:00) et "
            "avant `discovery_market` (23:00). Passage mesuré le 2026-12-28 : "
            "11 titres, 286 lectures Yahoo, 139 s — le limiteur de 2 req/s "
            "fixe la durée.",
            "Aucune clé, aucun service payant. Un titre sans AUCUNE valeur lue "
            "fait sortir le job en 1, ses lignes à `null` écrites quand même.",
            "**Seconde étape, la courbe des échéances** (R171, "
            "`scripts.refresh_futures_curve`) : la clôture de chaque contrat "
            "daté des 21 matières, relue sur un mois (un soir manqué se "
            "rattrape), que Yahoo efface à l'échéance (R160). Jeu "
            "`futures_curve` à part dans `/health`, daté par le jour de la "
            "lecture, 5 jours comme la première étape.",
        ),
    ),
    # --- Quotidien, Eurostat par pays (P24, R130) ---------------------------
    "eurostat": Job(
        name="eurostat",
        dataset="eurostat_observations",
        steps=(("scripts.refresh_eurostat",),),
        min_interval_days=1,
        where="railway",
        cron="30 10 * * *",
        declared_on=date(2026, 12, 28),
        lock_key=_LOCK_BASE + 24,
        purpose=(
            "Inflation, chômage, PIB et production industrielle de toutes les "
            "zones publiées par Eurostat (38 à 46 selon le jeu), puis les stocks "
            "de gaz naturel par pays (R170, `nrg_stk_gasm`, 40 zones, 91 Ko) : "
            "cinq appels filtrés de ~200 Ko au plus, complément sur une fenêtre "
            "de révision, écriture idempotente, aucune suppression."
        ),
        notes=(
            (
                "10:30 UTC : Eurostat publie à 11:00 heure de Bruxelles (10:00 "
                "UTC l'hiver, 09:00 l'été) ; aucun autre job de la grille ne "
                "déclenche à cette minute."
            ),
            (
                "**Le seuil d'âge porte sur `captured_on`**, le jour de la "
                "lecture. L'âge de la dernière PÉRIODE est servi par la route, "
                "et le job sort en 1 s'il dépasse le seuil de l'indicateur (jeu "
                "figé, comme `prc_hicp_manr` arrêté à 2025-12)."
            ),

            "Aucune clé, aucune variable d'environnement à poser.",
        ),
    ),
    # --- Quotidien, le Trésor américain (P25/R127) ---------------------------
    "treasury_fiscal": Job(
        name="treasury_fiscal",
        dataset="treasury_fiscal",
        steps=(("scripts.refresh_treasury",),),
        min_interval_days=0,
        where="railway",
        cron="30 10 * * *",
        declared_on=date(2026, 12, 28),
        # Clé tirée du numéro de ligne de la file (R127) et non du rang : six
        # branches ajoutent un job en parallèle, un rang se heurterait.
        lock_key=_LOCK_BASE + 127,
        purpose=(
            "La dette fédérale quotidienne (depuis 1993) et la charge "
            "d'intérêts mensuelle (depuis 2010) du Trésor américain, Fiscal "
            "Data. Sans clé ; deux appels par passage."
        ),
        notes=(
            "10:30 UTC chaque jour : la dette d'un jour ouvré paraît le jour "
            "ouvré suivant ; le passage du matin la prend avant l'ouverture "
            "américaine. Aucun autre job de la grille à cette minute.",
            "`min_interval_days` 0 : le passage coûte deux appels et c'est "
            "`captured_on` (valeur neuve ou changée) qui date le jeu, pas le "
            "passage — un jour sans publication ne le rajeunit pas.",
            "Les adjudications ne sont PAS branchées (rien publié depuis le "
            "2026-10-15 à la mesure, 117 champs par ligne) ; le TGA non plus "
            "(FRED le sert déjà).",
        ),
    ),
    # --- Quotidien, la BRI (taux directeurs, crédit, écart crédit/PIB) -------
    "bis": Job(
        name="bis",
        dataset="bis",
        # DEUX étapes depuis R151, et la seconde ne coûte aucun service
        # Railway neuf : les indices El Niño de la NOAA (deux fichiers texte,
        # < 40 Ko) suivent la BRI le même matin. Après elle et jamais avant :
        # `run_steps` s'arrête au premier échec, donc un refus de la NOAA ne
        # peut pas priver le dépôt de la BRI ; l'inverse prive l'indice d'un
        # passage quotidien, et son âge le dit. TROIS depuis R152 : l'indice
        # des prix alimentaires de la FAO (une page et un CSV, < 120 Ko)
        # ferme la marche, au même prix et avec la même règle. QUATRE depuis
        # R154 : le panel FAOSTAT de production, un `HEAD` par jour et les
        # 34,5 Mo de l'archive seulement quand son `ETag` a changé (lecture
        # en flux de 17 à 24 s, mesurée à R153 et R154).
        steps=(
            ("scripts.refresh_bis",),
            ("scripts.refresh_climat_oni",),
            ("scripts.refresh_fao_food_prices",),
            ("scripts.refresh_faostat_production",),
        ),
        min_interval_days=1,
        where="railway",
        cron="20 7 * * *",
        declared_on=date(2026, 12, 28),
        lock_key=_LOCK_BASE + 129,
        purpose=(
            "Les fichiers complets de la BRI (R129, lots P24 et P25) : taux "
            "directeurs de 49 zones (en changements), crédit au secteur privé "
            "non financier en % du PIB et écart crédit/PIB. Trois archives "
            "`csv_col`, < 1,2 Mo en tout ; l'API SDMX répondait 503. Puis les "
            "deux indices El Niño de la NOAA, RONI (officiel) et ONI (R151, "
            "deux fichiers texte), et l'indice FAO des prix alimentaires "
            "(R152, un CSV), et la production FAOSTAT des huit cultures "
            "(R154, une archive relue seulement quand elle change)."
        ),
        notes=(
            "**Quotidien** : la cadence de publication du fichier n'est pas "
            "mesurée (un seul `Last-Modified` vu, le 22/12, pour une valeur du "
            "21/12). Relire un fichier inchangé ne réécrit aucune valeur ; "
            "seul `checked_on` avance.",
            "07:20 UTC : aucune autre minute de la grille, et après "
            "`cron-watchdog` (06:00), qui verra donc le passage de la veille.",
            "**Un jeu illisible n'efface rien** : ses séries gardent leur "
            "`checked_on` d'avant, son âge monte et le job sort en 1. Aucune "
            "clé, aucune variable requise.",
            "**Seconde étape, les indices El Niño de la NOAA** (R151, "
            "`scripts.refresh_climat_oni`) : jeu `climat_oni` à part dans "
            "`/health`, daté par le jour de la vérification. Sans clé. Une "
            "saison paraît par mois ; la lecture quotidienne coûte deux "
            "fichiers de moins de 25 Ko.",
            "**Troisième étape, l'indice FAO des prix alimentaires** (R152, "
            "`scripts.refresh_fao_food_prices`) : jeu `fao_food_prices` à "
            "part dans `/health`, daté par le jour de la vérification. Sans "
            "clé. L'adresse du CSV se relève sur la page de l'indice ; une "
            "valeur révisée entre comme un millésime daté, l'ancienne reste.",
            "**Quatrième étape, la production FAOSTAT** (R154, "
            "`scripts.refresh_faostat_production`) : jeu `faostat_production` "
            "à part dans `/health`, daté par le jour de la vérification. Sans "
            "clé. Un `HEAD` par jour ; l'archive (34,5 Mo, republiée quelques "
            "fois par an) n'est relue que si son `ETag` a changé, et le panel "
            "(5 533 lignes) est alors remplacé en entier.",
        ),
    ),
    # --- Hebdomadaire, Banque mondiale WDI (R131, lot P24) -------------------
    "worldbank_wdi": Job(
        name="worldbank_wdi",
        dataset="worldbank_wdi",
        # DEUX étapes depuis R149-5b, et la seconde ne coûte aucun service
        # Railway neuf : les réserves de charbon de l'EIA (un fichier de
        # 16,7 Mo, ~4 s mesurées) suivent la Banque mondiale le même matin.
        # Après elle et jamais avant : `run_steps` s'arrête au premier échec,
        # donc un refus de l'EIA ne peut pas priver le dépôt de la Banque
        # mondiale ; l'inverse prive le charbon d'un passage, et son âge le dit.
        # TROIS depuis R162 : la production et les réserves des métaux de
        # l'USGS (trois requêtes, la recherche du catalogue à 38 s mesurées),
        # en dernier pour la même raison — un catalogue lent ou refusé ne
        # prive ni la Banque mondiale ni le charbon.
        steps=(
            ("scripts.refresh_worldbank",),
            ("scripts.refresh_eia_coal",),
            ("scripts.refresh_usgs_minerals",),
        ),
        min_interval_days=5,
        where="railway",
        cron="30 4 * * 3",
        declared_on=date(2026, 12, 28),
        lock_key=_LOCK_BASE + 131,
        purpose=(
            "Croissance du PIB, inflation, population, réserves hors or et "
            "réserves en mois d'importations, terres arables, rentes des "
            "ressources et eau de la Banque mondiale "
            "(API Indicators v2, WDI), toutes les entités, 1960 → dernière "
            "année ; dette détaillée des administrations, trimestrielle (QPSD "
            "et QEDS, R149-4b) ; stockées en base (R131, R149-2b, R149-5a). Quinze appels, "
            "de ~1 s (annuels) à ~4 s (historique trimestriel, 3,7 Mo). Puis les "
            "réserves de charbon des États de l'EIA (R149-5b, fichier complet "
            "`INTL`, 230 séries, un téléchargement). Puis la production et les "
            "réserves des métaux par pays de l'USGS (R162, « Mineral Commodity "
            "Summaries », dernière édition relevée au catalogue ScienceBase)."
        ),
        notes=(
            (
                "**Hebdomadaire** alors que la série est annuelle : la base WDI se "
                "met à jour sans date annoncée (`lastupdated` 2026-12-16 à la "
                "mesure) et révise les années récentes. Le complément relit les "
                "dix dernières années ; le premier passage charge tout "
                "l'historique."
            ),
            (
                "Mercredi 04:30 UTC : aucun autre job de la grille à cette minute, "
                "et `cron-watchdog` (06:00) passe après."
            ),
            (
                "Aucune clé, aucun compte. Un indicateur muet n'écrit rien et le "
                "job sort en 1 ; les deux autres sont écrits quand même."
            ),
            (
                "**Seconde étape, les réserves de charbon de l'EIA** (R149-5b, "
                "`scripts.refresh_eia_coal`) : jeu `eia_coal` à part dans "
                "`/health`, daté par le jour de la vérification. Sans clé : "
                "l'API v2 en exige une, le fichier complet non."
            ),
            (
                "**Troisième étape, les métaux de l'USGS** (R162, "
                "`scripts.refresh_usgs_minerals`) : jeu `usgs_minerals` à part "
                "dans `/health`, daté par le jour de la vérification. Une édition "
                "par an, publiée en février : le passage hebdomadaire la voit au "
                "plus sept jours après. Sans clé, domaine public (CC0)."
            ),
        ),
    ),
    # --- Hebdomadaire, FMI : budget et dette des États (R149-1, lot P25) ----
    "imf_fiscal": Job(
        name="imf_fiscal",
        dataset="imf_fiscal",
        steps=(("scripts.refresh_imf_fiscal",),),
        min_interval_days=5,
        where="railway",
        cron="30 4 * * 2",
        declared_on=date(2027, 1, 1),
        # Clé tirée du numéro de ligne de la file (R149), comme R127 à R131.
        lock_key=_LOCK_BASE + 149,
        purpose=(
            "Budget et dette des 40 premières économies, FMI : six grandeurs du "
            "WEO (recettes, dépenses, soldes, dette brute et nette, % du PIB, "
            "1980 → prévisions) et deux du GDD (dette des administrations et "
            "de l'administration centrale, depuis 1950) ; réserves et or du "
            "flux IL (R149-2 : onces, valeur en DTS, réserves totales en DTS et "
            "en dollars, ruptures de série) ; dépenses par fonction du flux GFS "
            "COFOG (R149-3 : dix fonctions et leur total, % du PIB, marquage de "
            "chaque observation). Quatre appels SDMX, le panel dans la clé ; "
            "~32 800 valeurs."
        ),
        notes=(
            (
                "**Hebdomadaire pour une source semestrielle** (WEO en avril et "
                "octobre, GDD annuel) : un cron semestriel imposerait un seuil "
                "d'âge de plus de six mois, et un passage manqué resterait "
                "invisible un semestre. Quatre appels par semaine, loin de toute "
                "aspiration en masse."
            ),
            (
                "Mardi 04:30 UTC : aucune autre minute de la grille à cette heure, "
                "avant `foreign_reports` (05:00) ; le passage dure quelques secondes, "
                "et `cron-watchdog` (06:00) passe après."
            ),
            (
                "**Un flux illisible ou tronqué n'écrit rien** : ses séries "
                "gardent leur `checked_on` d'avant, l'âge monte et le job sort "
                "en 1. Aucune clé, aucune variable à poser."
            ),
        ),
    ),
    # --- Quotidien (jours ouvrés), le noyau OFR -----------------------------
    "ofr": Job(
        name="ofr",
        dataset="ofr_observations",
        steps=(("scripts.refresh_ofr",),),
        min_interval_days=1,
        where="railway",
        cron="0 16 * * 1-5",
        declared_on=date(2026, 12, 28),
        lock_key=_LOCK_BASE + 128,
        purpose=(
            "Le noyau OFR (R128, P14) : l'indice de stress quotidien OFR FSI "
            "(indice, 5 catégories, 3 régions), un taux et un volume par "
            "segment du repo (préliminaires), le repo des fonds monétaires et "
            "le levier des hedge funds (Form PF). Trois appels, sans clé."
        ),
        notes=(
            (
                "**16:00 UTC les jours ouvrés** : `fsi.csv` porte un "
                "`Last-Modified` vers 15:00 UTC et l'API repo un `last_update` "
                "entre 13:05 et 15:12 UTC (mesuré le 2026-12-28). Aucun autre job "
                "de la grille ne tourne à cette heure."
            ),
            (
                "**Le seuil d'âge porte sur le jour de la LECTURE** "
                "(`ofr_observations.checked_on`), pas sur la donnée : invariant "
                "`min_interval_days` 1 <= écart min 1, écart max 3 < 4."
            ),
            (
                "**Un accès muet n'efface rien** : ce qui a répondu est écrit, le "
                "job sort en 1. Clé de verrou `+128`, numéro de la ligne de file, "
                "pour ne heurter aucun chantier parallèle."
            ),
        ),
    ),
    # --- Chaque séance de Paris, Xetra, Londres, Tokyo, l'ASX et Tadawul, les sociétés par secteur (P30 étape 2)
    "sector_markets": Job(
        name="sector_markets",
        dataset="sector_constituent_snapshot",
        steps=(("scripts.refresh_sector_markets",),),
        min_interval_days=1,
        where="railway",
        # Dimanche compris (`0-5`) : Tadawul cote du dimanche au jeudi (30/12/2026).
        cron="15 18 * * 0-5",
        declared_on=date(2026, 12, 28),
        # P30 : clé tirée du lot (300), aucun rang ni numéro de ligne n'y est.
        lock_key=_LOCK_BASE + 300,
        purpose=(
            "La liste des sociétés de la place de Paris, de Xetra, de Londres, "
            "de Tokyo, de l'ASX puis de Tadawul par secteur (écran Yahoo, onze "
            "appels en séquence à Paris, douze à Xetra et à Londres, vingt et un "
            "à Tokyo, treize à l'ASX, onze à Tadawul), leur cours et leur "
            "capitalisation au soir de la séance : la seule matière de la "
            "performance sectorielle France, Allemagne, Royaume-Uni, Japon, "
            "Australie et Arabie saoudite, calculée sur ces captures."
        ),
        notes=(
            (
                "18:15 UTC du dimanche au vendredi : Paris clôt à 17:30 heure locale "
                "(16:30 UTC l'hiver, 15:30 l'été), le cours de Yahoo a 15 min de "
                "retard et la règle d'une heure après la cloche (D146) est tenue "
                "dans les deux régimes. Xetra clôt à la même heure (17:30 heure "
                "de Francfort), la règle tient aussi. Londres clôt à 16:30 heure "
                "locale (16:30 UTC l'hiver, 15:30 l'été) : 18:15 UTC est une heure "
                "trois quarts après la cloche. Tokyo clôt à 15:30 heure locale, "
                "06:30 UTC, sans changement d'heure : à 18:15 UTC il est 03:15 le "
                "lendemain à Tokyo, la séance se lit donc sur le jour UTC "
                "(`settle_tz`), close depuis onze heures trois quarts, avant "
                "l'ouverture suivante (00:00 UTC). L'ASX clôt à 16:00 heure de "
                "Sydney, 05:00 UTC l'été austral et 06:00 UTC l'hiver : même "
                "lecture sur le jour UTC, jusqu'à l'ouverture suivante (23:00 UTC "
                "l'été austral, `settle_before_next_open`). Tadawul cote du "
                "DIMANCHE au jeudi, de 07:00 à 12:00 UTC (calendrier XSAU, heure "
                "de Riyad sans changement d'heure) : 18:15 UTC est 21:15 à Riyad, "
                "la séance du jour est close depuis six heures. D'où le dimanche "
                "dans le cron (`0-5`, depuis le 30/12/2026) : sans lui la séance "
                "du dimanche n'était jamais capturée et la « séance » du lundi "
                "aurait comparé le lundi au jeudi. Le dimanche, les cinq autres "
                "places n'ont pas de séance : rien n'y est lu "
                "(`no_settled_session`) ; le vendredi, Tadawul non plus. Aucun "
                "autre job de la grille à cette minute, ni à 18 h aucun jour "
                "(21:30, 22:00, 22:40, 23:00 et 23:30 sont prises)."
            ),
            (
                "Un jour férié d'une place : le script lit son calendrier (XPAR, "
                "XETR, XLON, XTKS, XASX, XSAU), ne lit rien pour elle et passe à la suivante "
                "(`no_settled_session`) ; Londres était fermée le 28/12/2026."
            ),
            (
                "Tout ou rien par place : un secteur illisible n'écrit aucune ligne "
                "de la séance de cette place, l'autre est écrite, et le job sort en "
                "1. Aucune clé, aucune variable à poser."
            ),
        ),
    ),
    # --- Hebdomadaire, les lignes d'initiés de tout le marché (D299-2a) -----
    "insider_lines": Job(
        name="insider_lines",
        dataset="insider_form345_lines",
        steps=(("scripts.refresh_insider_lines",),),
        min_interval_days=5,
        where="railway",
        cron="30 5 * * 0",
        declared_on=date(2026, 12, 29),
        # D299 : clé tirée du numéro de la dette, aucun job ne la porte.
        lock_key=_LOCK_BASE + 299,
        purpose=(
            "Les achats et ventes d'initiés de tout le marché US sur neuf "
            "trimestres, lus dans les jeux trimestriels Form 3/4/5 de la SEC : "
            "la partie ancienne de la fenêtre de 730 jours de `/insiders`, que "
            "le plafond de 50 Form 4 lus en direct ne couvre pas (D299-0, "
            "D299-1)."
        ),
        notes=(
            "Dimanche 05:30 UTC : après `discovery_insiders` (05:00, un seul "
            "jeu lu en quelques secondes) et avant `cron-watchdog` (06:00). "
            "Hebdomadaire pour la même raison que lui : la SEC publie le jeu 3 "
            "à 44 jours après la fin du trimestre, sans date garantie (D299-1).",
            "Mesuré le 2026-12-29 sur les jeux du poste : huit jeux publiés, "
            "228 801 lignes P/S, 30 s de lecture ; 81 Mo téléchargés par passage.",
            "**Chaque jeu lu se remplace entier** ; un jeu en 404 n'est pas "
            "touché ; un jeu sorti de la fenêtre est effacé.",
            "Le service Railway exige `EDGAR_IDENTITY` (ou "
            "`SEC_EDGAR_USER_AGENT`), comme `discovery_insiders` : sans contact "
            "déclaré la SEC refuse, et le job sort en 2.",
        ),
    ),
}


# Les deux écritures que ce chantier laisse DÉLIBÉRÉMENT hors de la grille.
# Nommées ici plutôt que tues : une absence non expliquée se lit comme un
# oubli, et quelqu'un finit par « réparer » ce qui était une décision.
NOT_SCHEDULED: dict[str, str] = {
    "set_halal_status": (
        "Saisie HUMAINE et sourcée. Le verdict vient des yeux du product "
        "owner, jamais d'un calcul ni d'un agent — c'est pour cette raison "
        "qu'il n'existe ni endpoint ni outil MCP d'écriture. Un cron ici "
        "fabriquerait un verdict de conformité religieuse sans personne "
        "derrière."
    ),
    "transactions_backup": (
        "Sauvegarde MANUELLE hebdomadaire, par décision documentée "
        "(`CLAUDE.md`, section « Sauvegarde de `transactions` »). C'est la "
        "seule table non reconstructible du dépôt : sa copie doit sortir du "
        "périmètre Railway, donc être prise par un humain, sur son poste."
    ),
}


# Le surveillant lui-même (lot 26-2a, `docs/phase0/saisie-fraicheur.md` §3).
# HORS de `JOBS`, délibérément : il ne rebâtit aucun jeu, n'a ni table datée ni
# seuil, et `check_schedules` le jugerait avant d'avoir écrit sa propre ligne —
# donc « passage manqué » sur lui-même, chaque matin. Il est déclaré ici pour
# que son heure attendue se calcule comme celle des autres, et servie par
# `/health` dans un bloc à part. Mesuré le 2026-11-30 : son service sort en 1
# chaque matin depuis au moins le 25/11, et rien de ce que FinTerminal sert ne
# dit quand il a tourné — son rouge ne distinguait plus « il a parlé » de « il
# est mort ».
WATCHDOG = Job(
    name="watchdog",
    dataset="watchdog",
    steps=(("scripts.check_schedules",),),
    min_interval_days=1,
    where="railway",
    cron="0 6 * * *",
    # Le jour où il commence à ÉCRIRE sa ligne, pas celui de son service
    # (2026-09) : avant, aucune trace n'existe, et un passage attendu ce
    # jour-là n'est pas jugé.
    declared_on=date(2026, 11, 30),
    # Il ne prend aucun verrou ; la clé est réservée pour qu'aucun job futur ne
    # la reprenne.
    lock_key=_LOCK_BASE + 19,
    purpose=(
        "Le surveillant : lit le bloc `freshness` de `/health` et sort en 1 "
        "sur un passage manqué ou un jeu périmé. Il écrit sa propre ligne "
        "dans `scheduler_runs`, qu'il ait trouvé quelque chose ou non."
    ),
)


# Le témoin du surveillant (lot 26-2b, `docs/phase0/saisie-fraicheur.md` §4).
# Depuis 26-2a le silence du surveillant se LIT ; ce second cron, à une autre
# heure, le CRIE. Hors de `JOBS` comme lui. La régression s'arrête ici : il
# laisse sa ligne, et le surveillant du matin la lit à son tour.
WITNESS = Job(
    name="watchdog_witness",
    dataset="watchdog_witness",
    steps=(("scripts.check_watchdog",),),
    min_interval_days=1,
    where="railway",
    cron="0 12 * * *",
    declared_on=date(2026, 11, 30),
    # Réservée comme celle du surveillant : il ne prend aucun verrou.
    lock_key=_LOCK_BASE + 20,
    purpose=(
        "Le témoin du surveillant : lit le bloc `watchdog` de `/health` et "
        "sort en 1 si le passage de 06:00 manque ou a échoué."
    ),
)


def job_for_dataset(dataset: str) -> Job | None:
    """Le job qui alimente ce jeu, ou `None` s'il est alimenté à la main."""
    for job in JOBS.values():
        if job.dataset == dataset:
            return job
    return None


# ---------------------------------------------------------------------------
# La décision
# ---------------------------------------------------------------------------

Action = Literal["run", "skip"]


@dataclass(frozen=True)
class Decision:
    """Ce que le planificateur a décidé, et POURQUOI.

    La raison n'est pas décorative : c'est elle que la ligne de journal porte,
    et c'est la seule chose qui distingue « rien à faire » de « rien fait ».
    """

    action: Action
    reason: str
    age_days: int | None = None

    @property
    def should_run(self) -> bool:
        return self.action == "run"


def decide(
    job: Job,
    *,
    snapshot_date: date | None,
    today: date,
    force: bool = False,
    already_published_through: date | None = None,
    latest_published: date | None = None,
) -> Decision:
    """Faut-il travailler ? Décidé AVANT tout téléchargement.

    L'ordre des gardes est significatif :

    1. `force` court-circuite tout — c'est un humain qui a décidé, et un
       planificateur ne discute pas un ordre explicite ;
    2. **jeu absent ⇒ on travaille**, quoi qu'en dise la règle de publication :
       une table vide n'est pas un jeu frais, et refuser de la remplir sur un
       argument de cadence serait le pire des comportements possibles ;
    3. la **règle de publication** vient avant l'âge, parce qu'un jeu vieux de
       80 jours dont la source n'a rien publié de neuf ne se rafraîchit pas —
       il n'y a rien à aller chercher, et le télécharger réécrirait les mêmes
       lignes en dépensant le budget de la source ;
    4. l'**âge** tranche le reste.
    """
    if force:
        age = (today - snapshot_date).days if snapshot_date else None
        return Decision("run", "forcé (--force)", age)
    if snapshot_date is None:
        return Decision("run", "jeu absent ou table vide", None)

    age = (today - snapshot_date).days

    if job.publication_rule is not None and latest_published is not None:
        if (
            already_published_through is not None
            and already_published_through >= latest_published
        ):
            return Decision(
                "skip",
                (
                    f"rien de neuf publié : la source s'arrête à "
                    f"{latest_published.isoformat()}, déjà ingéré"
                ),
                age,
            )

    if age < job.min_interval_days:
        return Decision(
            "skip",
            f"frais : {age} j < {job.min_interval_days} j",
            age,
        )
    return Decision("run", f"périmé : {age} j >= {job.min_interval_days} j", age)


# ---------------------------------------------------------------------------
# La vue servie par /api/v1/health
# ---------------------------------------------------------------------------


# Les lignes de `freshness` qu'AUCUN job n'écrit : une personne les saisit
# (lot 26-1). `manual` sans job, plutôt qu'`unmanaged` qui se lirait comme une
# planification oubliée.
_HAND_ENTERED_DATASETS = frozenset({"transactions_entry"})

# Les lignes que le service API écrit LUI-MÊME, sans cron (D310-2a) : les
# compteurs des sources vivent dans sa mémoire, aucun autre processus ne peut
# les lire. Ni `manual` (personne ne les lance), ni `unmanaged`.
_IN_PROCESS_DATASETS = frozenset({"source_call_hours"})


def schedule_view(dataset: str, now: datetime) -> dict[str, object]:
    """Le bloc `schedule` d'une ligne de `freshness`.

    **Un seuil sans planification visible ne dit pas si le retard est normal.**
    Un `age_days: 4` sous un seuil de 4 jours peut être un jeu qui attend son
    tour ou un cron mort depuis une semaine ; `next_run_at` et
    `last_expected_run_at` tranchent, et ils ne coûtent aucune lecture.

    Les champs `last_*` sont remplis par l'appelant depuis `scheduler_runs` :
    ce module ne lit rien. Ils restent `null` quand la table est absente, ce
    qui est l'état normal avant le premier déploiement de ce chantier.
    """
    job = job_for_dataset(dataset)
    if job is None:
        if dataset in _HAND_ENTERED_DATASETS:
            mode = "manual"
        elif dataset in _IN_PROCESS_DATASETS:
            mode = "in_process"
        else:
            mode = "unmanaged"
        return {
            "mode": mode,
            "job": None,
            "cron": None,
            "timezone": "UTC",
            "next_run_at": None,
            "last_expected_run_at": None,
        }
    if not job.scheduled:
        return {
            "mode": "manual",
            "job": job.name,
            "cron": None,
            "timezone": "UTC",
            "next_run_at": None,
            "last_expected_run_at": None,
            "manual_interval_days": job.min_interval_days,
        }
    return scheduled_view(job, now)


def scheduled_view(job: Job, now: datetime) -> dict[str, object]:
    """Le bloc d'un job planifié : son cron, et ses heures attendues."""
    assert job.cron is not None  # garanti par `scheduled`
    previous = previous_run_at_or_before(job.cron, now)
    upcoming = next_run_after(job.cron, now)
    return {
        "mode": "scheduled",
        "job": job.name,
        "cron": job.cron,
        "timezone": "UTC",
        "next_run_at": upcoming.isoformat() if upcoming else None,
        "last_expected_run_at": previous.isoformat() if previous else None,
        "declared_on": job.declared_on.isoformat() if job.declared_on else None,
    }


def iter_scheduled() -> Iterable[Job]:
    """Les jobs réellement portés par un cron Railway."""
    return (job for job in JOBS.values() if job.scheduled)
