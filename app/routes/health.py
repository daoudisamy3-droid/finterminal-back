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

## L'âge servi est celui de la tranche la plus VIEILLE, pas de la plus récente

Un jeu bâti de plusieurs fichiers amont n'a pas un âge, il en a autant que de
fichiers — et `max(snapshot_date)` servait le plus flatteur. Mesuré le
2026-09-20 sur `universe` : les 85 CSV de FinanceDatabase s'étalent de **7
jours** (`NYQ`, `NMS`) à **110 jours** (`BTS`, `NAE`, `OBB`, `OEM`, `OQX`), et
`/health` annonçait **7 jours** pour l'ensemble. La tranche brésilienne
`SAO.csv`, servie par le screener depuis la PR #136, date du 2026-08-02 : elle
était annoncée **42 jours trop jeune**, sous un champ que l'API sert et que le
front affiche.

**Le champ global change donc de VALEUR, il ne change pas de nom.** C'est
l'arbitrage d'`ECB_MAIN_RATE` : corriger la donnée sous une clé stable rend le
consommateur juste sans le toucher, là où ajouter une clé juste à côté d'une
fausse le laisse faux. Ce que ça déplace, chiffré, est dans
`docs/universe-freshness.md` §3 — `age_days` 7 → 49.

## « En retard » et « abandonné par l'amont » sont DEUX faits, donc deux champs

La tranche la plus vieille de `universe` a **110 jours**, et la servir telle
quelle rougirait `stale` pour toujours. Mais la mesure dit *pourquoi* elle est
vieille, et ce pourquoi change tout : **les cinq fichiers concernés n'ont
qu'un seul commit dans toute leur histoire** (2026-06-02, leur création).

- `stale` veut dire **« notre rafraîchissement est en retard »**. C'est ce que
  `scripts/check_schedules.py` lit et ce sur quoi on agit.
- Une tranche jamais mise à jour en amont ne dit pas ça. Elle dit que
  **FinanceDatabase a abandonné cette place**, et aucun `refresh_universe` n'y
  changera jamais rien.

Les fondre sous un seul mot donnerait une alerte perpétuelle que rien ne peut
éteindre — et une alerte qu'on apprend à ignorer détruit celle qui marche.
**Aucun seuil ne répare ça** : l'âge d'une place abandonnée croît sans borne,
donc relever `max_age_days` de 100 à 130 ou 200 ne ferait que repousser la même
alerte, tout en émoussant le seuil pour les tranches qui, elles, méritent qu'on
crie. Le seuil reste donc **à 100, inchangé**, et il sert deux fois : à juger
les tranches entretenues, et comme moitié du critère d'abandon.

**Rien n'est masqué pour autant.** `abandoned_slices` compte ces tranches, les
pèse en LIGNES (7 sur 112 688), les date et les nomme par code de place ; le
critère lui-même est servi à côté, comme `max_age_days` l'est à côté de
`age_days`. `slices` et `abandoned_slices` partitionnent la table, donc la
somme de leurs lignes se vérifie de l'extérieur.

Et le partage ne dispense de rien : **une tranche ENTRETENUE au-delà du seuil
rougit toujours `stale`**, parce que celle-là, un rafraîchissement la répare.
Deux tests verrouillent les deux sens.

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
from sqlalchemy import func, not_, select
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
from app.models.universe import (
    PROVENANCE_B3_LISTED,
    PROVENANCE_FINANCEDATABASE,
    abandoned_slice_clause,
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
    # La tranche B3 d'`universe` a sa propre ligne, pour la même raison
    # exactement que la tranche brésilienne de `discovery_metrics` : elle est
    # écrite par un AUTRE job (`b3_universe`, `0 2 1 * *`), depuis une AUTRE
    # source (l'annuaire B3, interrogé en direct) que les 85 CSV GitHub de
    # FinanceDatabase, et avec ses propres pannes.
    #
    # Et ici l'absence de ligne propre serait fausse DANS LES DEUX SENS, parce
    # qu'`universe` est daté par sa tranche la plus VIEILLE : un `min()` global
    # daterait les 177 lignes B3 du jour de 110 jours (l'âge de `BTS.csv`), et
    # un `max()` global daterait tout l'univers du jour de la dernière
    # ingestion B3. Les deux masqueraient le cron qu'on cherche à surveiller.
    "universe_b3_listed": Universe.snapshot_date,
}

# Les jeux dont l'âge se lit sur un SOUS-ENSEMBLE de lignes. Registre séparé et
# additif : `_FRESHNESS_SOURCES` garde sa forme « un nom, une colonne », et un
# jeu sans filtre ne coûte rien de plus.
#
# Le discriminant est le suffixe de cotation et non `price_currency` : une
# ligne brésilienne dont le cours est absent n'a pas de devise, et elle doit
# quand même compter dans l'âge du jeu.
#
# La tranche BVMF de `discovery_metrics`, nommée UNE FOIS et réutilisée telle
# quelle par son complément juste en dessous. Un second littéral `"%.SA"` à
# côté du premier serait un second endroit à tenir en phase, et la forme même
# du défaut que ce correctif referme : deux moitiés d'un partage, dont une
# seule bouge.
_BVMF_SLICE = DiscoveryMetrics.symbol.like("%.SA")

_FRESHNESS_FILTERS: dict[str, Any] = {
    "discovery_metrics_market_bvmf": _BVMF_SLICE,
    # **ET SON SYMÉTRIQUE — la moitié que le chantier B3 a oubliée, sur SA
    # PROPRE table.** La règle générale : *deux jeux qui partagent une colonne
    # de date doivent TOUS DEUX porter un filtre, sinon celui qui écrit le plus
    # souvent date celui qui écrit le moins souvent, et la garde d'âge devient
    # inerte sans rien casser.* Elle était écrite trois paragraphes plus bas
    # pour `universe`, et pas appliquée ici.
    #
    # Le mécanisme, mesuré en production le 2026-10-10 : `b3_market_cap`
    # (`30 21 * * 1-5`) écrit la date du jour sur ses 546 lignes `.SA`, puis 90
    # minutes plus tard `discovery_market` (`0 23 * * 1-5`) lit le `max()` NON
    # FILTRÉ de la MÊME colonne, y trouve la date du jour, et saute. `/health`
    # servait `discovery_metrics_market` à 1 jour et `stale: false` pour un
    # seuil de 4, alors que ses 6 989 lignes US datent du 2026-10-01 — soit 9
    # jours. Mesures : `docs/phase0/discovery-metrics-symmetric-filter.md`.
    #
    # **`not_(_BVMF_SLICE)` et pas `symbol.not_like("%.SA")`, et le motif n'est
    # PAS la sémantique du NULL.** Mesuré le 2026-10-10 sur le moteur réel de
    # la production, en lecture seule : `NOT (NULL LIKE '%.SA')` et
    # `NULL NOT LIKE '%.SA'` rendent tous deux NULL, et SQLAlchemy compile les
    # deux formes à l'identique. Elles sont donc rigoureusement
    # interchangeables — c'est la mesure qui le dit, pas la documentation SQL.
    # Le choix est structurel : la négation de l'expression du JUMEAU ne peut
    # pas se désynchroniser de lui, là où une seconde chaîne littérale le
    # pourrait.
    #
    # La partition est TOTALE sans qu'aucune ligne ne s'échappe : `symbol` est
    # la clé PRIMAIRE de `discovery_metrics`, donc NOT NULL par contrainte de
    # schéma, et aucun `LIKE` ne peut rendre `UNKNOWN`. Mesuré : 0 `symbol`
    # NULL sur 7 535 lignes, dont 6 989 US et 546 `.SA` — les deux tranches se
    # recomposent exactement.
    "discovery_metrics_market": not_(_BVMF_SLICE),
    # Le discriminant est la colonne `provenance`, **jamais le suffixe du
    # symbole**. `universe` porte déjà 1 453 lignes `.SA` venues de
    # FinanceDatabase, dont 659 BDR : un filtre par suffixe daterait la
    # tranche B3 avec l'âge de l'amont, c'est-à-dire exactement l'inverse de ce
    # pour quoi ce filtre existe. C'est aussi la règle de `b3_listed` — « un
    # champ écrit par la place à côté de l'identifiant, jamais une comparaison
    # de libellés » — appliquée à notre propre écriture.
    "universe_b3_listed": Universe.provenance == PROVENANCE_B3_LISTED,
    # **ET SON SYMÉTRIQUE, qui n'est pas de la cosmétique.** Le jour où deux
    # jobs écrivent dans la même table, le jeu d'origine doit être restreint
    # LUI AUSSI, sinon la tranche neuve le date. Côté `/health` l'effet est
    # discret — `universe` répond par sa tranche la plus vieille, que 177
    # lignes du jour ne déplacent pas — mais `slices.newest` annoncerait la
    # date de B3 sous l'étiquette de FinanceDatabase.
    #
    # Côté PLANIFICATEUR, le même oubli serait une panne muette : il lit
    # `max(snapshot_date)`, donc la tranche B3 du mois rendrait l'univers
    # amont perpétuellement « frais » et le job trimestriel ne travaillerait
    # **plus jamais**. Un registre tenu des deux côtés, et un test qui compare
    # les deux, est ce qui empêche de ne corriger qu'une moitié.
    "universe": Universe.provenance == PROVENANCE_FINANCEDATABASE,
}

# Les jeux bâtis de PLUSIEURS fichiers amont d'âges différents, où la ligne de
# `freshness` doit dater la tranche la PLUS ANCIENNE et non la plus récente.
#
# `universe` est le seul aujourd'hui, et c'est un fait mesuré : il vient de 85
# CSV de FinanceDatabase dont les dates de dernier commit s'étalent, au
# 2026-09-20, de **7 jours** (`NYQ`, `NMS`) à **110 jours** (`BTS`, `NAE`,
# `OBB`, `OEM`, `OQX`). `max(snapshot_date)` — la règle d'avant — annonçait
# **7 jours** pour tout l'univers, donc **42 jours trop jeune** pour la tranche
# brésilienne `SAO.csv` (49 jours réels), celle que le screener sert depuis la
# PR #136.
#
# **`min` et pas `max`, parce qu'un bloc de fraîcheur répond au pire cas.** La
# question qu'on pose à `freshness` n'est pas « quelque chose est-il récent ? »
# mais « puis-je me fier à la fraîcheur de ce qu'on me sert ? », et la seule
# réponse qui ne rajeunisse AUCUNE tranche est celle de la plus vieille. C'est
# le raisonnement d'`ECB_MAIN_RATE` : corriger la valeur sous une clé stable
# rend le consommateur juste sans le toucher, là où une clé neuve à côté d'une
# fausse le laisse faux. Le prix est nommé dans `docs/universe-freshness.md` et
# dans la PR : `age_days` passe de 7 à 110 et `stale` de `false` à `true`.
#
# Les cinq autres jeux viennent chacun d'une ingestion unique et datée d'un
# seul tenant : `max` y est la même valeur que `min`, et les y basculer
# n'apporterait rien qu'une requête différente.
_FRESHNESS_OLDEST_SLICE_WINS: frozenset[str] = frozenset({"universe"})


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


async def _abandoned_slices(conn: Any, today: date) -> dict[str, Any] | None:
    """Les tranches amont que FinanceDatabase n'écrit plus. SERVI, jamais masqué.

    **`stale` et « abandonné » sont deux faits différents, et les fondre sous
    un seul mot casse le seul qui serve.** `stale` veut dire « notre
    rafraîchissement est en retard » : c'est ce que `scripts/check_schedules.py`
    lit et ce sur quoi on agit. Une tranche dont l'historique amont tient en un
    seul commit ne dit pas ça — elle dit que l'amont a abandonné cette place,
    et **aucun `refresh_universe` n'y changera jamais rien**. La laisser rougir
    `stale` produirait une alerte perpétuelle et inagissable, donc une alerte
    qu'on apprend à ignorer, donc la perte de celle qui marche.

    **Elles ne sont pas cachées pour autant** : ce bloc les compte, les pèse en
    LIGNES, les date et les NOMME par code de place. Sept lignes mortes se
    nomment, elles ne se taisent pas — et le poids est servi à côté du compte
    pour qu'on ne puisse jamais confondre « 5 tranches » et « 7 lignes sur
    112 688 ».

    Mesuré le 2026-09-20 : `BTS`, `NAE`, `OBB`, `OEM`, `OQX`, tous créés le
    2026-06-02 et jamais retouchés, dont deux ne portent qu'une ligne de TEST
    de l'amont (`YTESTQFTACHYON`, `TESTM`). Le critère ne capture aucune petite
    place légitimement stable : `SAT.csv` pèse 258 octets — moins que `NAE` —
    et porte deux commits, donc reste entretenu ; `SAP.csv`, né dans le même
    lot du 2026-06-02, a reçu un second commit le 2026-07-12 et reste entretenu
    lui aussi. **C'est l'historique amont qui sépare, pas la taille.**
    """
    try:
        rows = (
            await conn.execute(
                select(
                    Universe.exchange,
                    func.count(),
                    func.min(Universe.snapshot_date),
                )
                .where(abandoned_slice_clause(today))
                .group_by(Universe.exchange)
                .order_by(Universe.exchange)
            )
        ).all()
    except Exception as e:  # noqa: BLE001
        logger.info("health abandoned_slices illisible : %s", e)
        return None
    venues = [(code, int(n), oldest) for code, n, oldest in rows]
    oldest_date = min((d for _, _, d in venues if d is not None), default=None)
    return {
        "count": len(venues),
        "rows": sum(n for _, n, _ in venues),
        "exchanges": [code for code, _, _ in venues],
        "oldest_snapshot_date": oldest_date.isoformat() if oldest_date else None,
        "oldest_age_days": (today - oldest_date).days if oldest_date else None,
        # Le critère est SERVI, pas seulement appliqué : un lecteur qui ne
        # partage pas notre définition doit pouvoir la juger, comme il juge
        # `max_age_days` à côté de `age_days`.
        "criterion": (
            "upstream history is a single commit AND age exceeds max_age_days"
        ),
    }


async def _slices(conn: Any, name: str, today: date) -> dict[str, Any] | None:
    """La distribution des dates d'instantané d'un jeu multi-fichiers. ADDITIF.

    **Un consommateur qui ignore ce bloc n'est pas cassé**, c'est la règle
    d'additivité que le dépôt applique déjà (`ECB_MRR` ajoutée à côté de
    `ECB_MAIN_RATE`, `market_cap_status` ajouté à côté de `market_cap`). Il
    porte ce que le couple `snapshot_date` / `age_days` ne peut pas porter à
    lui seul : **le fait qu'il y ait plusieurs âges**, et lesquels.

    Sans lui, le passage de `max` à `min` serait un échange de mensonge contre
    mensonge — `age_days: 110` laisserait croire que les 112 688 lignes datent
    de 110 jours, alors que **7 d'entre elles** seulement sont dans ce cas.
    `rows_at_oldest` est le nombre qui rend le verdict lisible au lieu
    d'alarmant, et `rows_over_threshold` dit combien de lignes justifient
    réellement le `stale`.

    `distinct_dates` vaut 1 quand l'ingestion n'a pas pu dater les fichiers un
    par un et a tout posé sur la date du dossier : le repli se lit ici, sans
    qu'aucun champ ait eu à l'affirmer.

    **Ce bloc décrit les tranches ENTRETENUES**, celles dont `age_days` et
    `stale` parlent — les abandonnées ont leur propre bloc. Les deux
    partitionnent la table : `slices.rows_total + abandoned_slices.rows` est le
    nombre de lignes de `universe`, et c'est vérifiable de l'extérieur.

    Ne lève jamais : un bloc d'observabilité en plus ne doit pas faire tomber
    celui d'avant. Illisible ⇒ `None`, et la ligne sort sans `slices`.
    """
    column = _FRESHNESS_SOURCES[name]
    threshold = config.FRESHNESS_MAX_AGE_DAYS[name]
    query = (
        select(column, func.count())
        .where(not_(abandoned_slice_clause(today)))
        .group_by(column)
        .order_by(column)
    )
    # Le MÊME filtre que la ligne qu'il décrit. Sans lui, `slices.newest`
    # daterait les tranches amont avec l'ingestion B3 du mois, sous
    # l'étiquette de FinanceDatabase — et ce bloc existe précisément pour
    # qu'aucune tranche ne soit annoncée autrement qu'elle n'est.
    condition = _FRESHNESS_FILTERS.get(name)
    if condition is not None:
        query = query.where(condition)
    try:
        rows = (await conn.execute(query)).all()
    except Exception as e:  # noqa: BLE001
        logger.info("health slices %s illisible : %s", name, e)
        return None
    dated = [(d, int(n)) for d, n in rows if d is not None]
    if not dated:
        return None
    oldest, oldest_rows = dated[0]
    newest, newest_rows = dated[-1]
    return {
        "distinct_dates": len(dated),
        "rows_total": sum(n for _, n in dated),
        "oldest": {
            "snapshot_date": oldest.isoformat(),
            "age_days": (today - oldest).days,
            "rows": oldest_rows,
        },
        "newest": {
            "snapshot_date": newest.isoformat(),
            "age_days": (today - newest).days,
            "rows": newest_rows,
        },
        "rows_over_threshold": sum(
            n for d, n in dated if (today - d).days > threshold
        ),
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


async def _freshness(*, now: datetime | None = None) -> dict[str, Any]:
    """Âge des quatre jeux reconstruits. Ne lève jamais.

    Base absente ou injoignable ⇒ les quatre lignes sortent à `null` avec
    `database_unreachable`, et `/health` répond quand même. Un bloc
    d'observabilité qui fait tomber le healthcheck serait le contraire de ce
    qu'il est là pour faire — et Railway redémarre en boucle un service dont le
    healthcheck échoue.

    **`now` est injectable, et l'âge se compte en UTC.** Une date d'instantané
    est une date UTC ; la compter contre une date LOCALE rend l'âge faux d'un
    jour pendant les heures où les deux dates civiles diffèrent. Le paramètre
    existe pour que l'appelant — un test, surtout — lise l'horloge UNE fois et
    bâtisse ses lignes ET son attente sur la même valeur : deux lectures, même
    toutes deux en UTC, gardent une fenêtre de course de quelques millisecondes
    à minuit. Même choix que `calendar_dates.build_dates(today=…)` et
    `halal_status.build_payload(today=…)`.

    Mesuré le 2026-10-04 : sept tests de `test_source_resilience.py` bâtissaient
    leurs lignes avec `date.today()` et ne pouvaient échouer qu'entre minuit et
    02h00 locales — verts les 22 autres heures, et jamais rouges en CI, qui
    tourne en UTC.
    """
    now = now or datetime.now(timezone.utc)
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
                # `min` pour les jeux bâtis de plusieurs fichiers amont d'âges
                # différents (cf. `_FRESHNESS_OLDEST_SLICE_WINS`), `max` pour
                # les autres. C'est la seule ligne qui décide qu'aucune tranche
                # ne sera annoncée plus jeune qu'elle n'est.
                oldest_wins = name in _FRESHNESS_OLDEST_SLICE_WINS
                aggregate = func.min(column) if oldest_wins else func.max(column)
                query = select(aggregate)
                if oldest_wins:
                    # Les tranches ABANDONNÉES par l'amont sont écartées du
                    # calcul : leur âge croît sans borne et aucun
                    # rafraîchissement ne le fera baisser, donc les laisser
                    # rougir `stale` produirait une alerte que rien ne peut
                    # éteindre. Elles sont servies à part, jamais tues.
                    query = query.where(not_(abandoned_slice_clause(today)))
                # Les deux réglages sont ORTHOGONAUX et se cumulent :
                # `_FRESHNESS_OLDEST_SLICE_WINS` choisit QUELLE date d'un jeu
                # répond (la plus vieille, pour ne rajeunir aucune tranche),
                # `_FRESHNESS_FILTERS` choisit SUR QUELLES LIGNES la question
                # est posée (la tranche BVMF de `discovery_metrics`, qui a sa
                # propre planification et son propre seuil). Un jeu restreint à
                # un sous-ensemble peut parfaitement, demain, être lui aussi
                # bâti de plusieurs tranches d'âges différents.
                condition = _FRESHNESS_FILTERS.get(name)
                if condition is not None:
                    query = query.where(condition)
                try:
                    dates_it = (await conn.execute(query)).scalar_one_or_none()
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
                entry = _freshness_entry(name, dates_it, today)
                if oldest_wins:
                    slices = await _slices(conn, name, today)
                    if slices is not None:
                        entry["slices"] = slices
                    abandoned = await _abandoned_slices(conn, today)
                    if abandoned is not None:
                        entry["abandoned_slices"] = abandoned
                out[name] = _with_schedule(
                    entry,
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
