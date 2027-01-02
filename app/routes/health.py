"""Observabilité légère (préfixe /api/v1/health).

Par défaut : ne ping PAS les API externes (économie de quota). Vérifie la
présence des clés, Redis et Postgres. Mode ?deep=true : ping réel de chaque
source (à la demande, pour debug), sans lire le cache (D310-3).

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

## « Retirée de l'amont » est un TROISIÈME fait, et il s'écrit à l'INGESTION

L'abandon d'un **FICHIER** se lit à la lecture : `snapshot_date_source` le
porte. Le retrait d'une **LIGNE** ne s'observe qu'à l'**INGESTION** — c'est une
absence dans les données amont, et à la lecture il n'en reste aucune trace.
`refresh_universe` upserte et n'efface jamais rien : une ligne que l'amont ne
publie plus garde sa date, garde sa source `github_commit`, n'est donc **pas**
abandonnée au sens ci-dessus, et tient le `min` indéfiniment.

D'où `universe.upstream_confirmed_at` — la date de la dernière ingestion qui a
réellement trouvé ce symbole en amont — et d'où `withdrawn_slices`, qui dérive
le verdict à la lecture. Mesuré le 2026-10-10 : **4 225** lignes entretenues
dans ce cas, sur 62 places dont 60 portent aussi des lignes fraîches.

**Et ces lignes RESTENT dans le `min`**, contrairement aux abandonnées. Elles
sont **servies** (le screener part d'`universe`), elles sont **actionnables**
(cesser de les servir), et une absence n'est pas une disparition (`BTS`, `OEM`,
`OQX` : 126 jours de silence puis retour le 2026-10-06). Ce bloc ne supprime
donc pas le rouge à venir : **il le rend VRAI, EXPLIQUÉ et ACTIONNABLE.**
Décision : `docs/universe-withdrawn-upstream.md`.

**`slices` et `abandoned_slices` partitionnent la PROVENANCE qu'ils nomment, et
pas la table** — l'énoncé d'avant était faux de 128 lignes
(`docs/universe-freshness.md` §8.1). `withdrawn_slices` n'est pas une troisième
classe : c'est un **sous-ensemble** de `slices`, et `subset_of` le dit.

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
- `mode` — `scheduled`, `manual` (le job existe mais un humain le lance),
  `in_process` (écrit par le service API lui-même, sans cron : D310-2a) ou
  `unmanaged` (aucun job ne couvre ce jeu).

**Mode `manual` est une information, pas un aveu.** `financial_metrics` est
alimenté par un job qui télécharge 1,4 Go : le dire est plus honnête que
d'annoncer une planification qui n'existe pas.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, not_, select
from sqlalchemy import text

from app import config, owner_access
from app.db.database import engine
from app.db.models import (
    AnalystEstimatesCapture,
    CvmFinancialMetrics,
    DiscoveryMetrics,
    ExclusionSourceState,
    FailsToDeliverFile,
    FinancialMetrics,
    ForeignReportCheck,
    FundPosition,
    FundCloseCheck,
    FundValuation,
    InsiderForm345Line,
    MacroRegimeStress,
    OffExchangeShortShare,
    OfrObservation,
    PresentedStatements,
    SectorConstituentSnapshot,
    SourceCallHour,
    ProxyContestCheck,
    RevenueSegments,
    SchedulerRun,
    TenKSectionCheck,
    ThirteenFBreadth,
    Transaction,
    TreasuryFiscalValue,
    Universe,
    ValuationMultiplesCapture,
    WorldBankIndicatorValue,
    YahooLineWatch,
)
from app.db.models import EurostatObservation
from app.db.models import BisSeries
from app.db.models import ImfFiscalSeries
from app.db.models import EiaCoalSeries
from app.db.models import ClimatOniSeries
from app.db.models import FaoFoodPriceSeries
from app.db.models import FaostatProductionFile
from app.db.models import UsgsMcsEdition
from app.db.models import FuturesCurveClose
from app.models.universe import (
    PROVENANCE_B3_LISTED,
    PROVENANCE_FINANCEDATABASE,
    UPSTREAM_NEVER_MEASURED,
    abandoned_slice_clause,
    upstream_reference_select,
    withdrawn_from_upstream_clause,
)
from app.services import eia_energy, source_calls, yahoo_line_watch
from app.services.exclusion_sources import SOURCE_KEYS
from app.services.exclusions import not_reverified
from app.services.fred import FredClient
from app.services.scheduled_refresh import (
    WATCHDOG,
    WITNESS,
    Job,
    schedule_view,
    scheduled_view,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/health", tags=["health"])

# Les jeux datés et la colonne qui les date. Tous sont RECONSTRUITS, sauf le
# dernier, `transactions_entry` (lot 26-1), saisi à la main : cf. son entrée.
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
    # Achats groupés d'initiés (D57) : sortis du trimestriel manuel, ils ont
    # leur job hebdomadaire, donc leur ligne. Mesuré le 2026-11-27 : servis du
    # 2026-09-18 (70 jours) sans qu'aucune ligne de ce bloc ne le dise. La
    # colonne n'est écrite que par ce job : pas de filtre à tenir en phase.
    "discovery_metrics_insiders": DiscoveryMetrics.insider_snapshot_date,
    # Lignes d'initiés de tout le marché (D299-2a) : entrées EN MÊME TEMPS que
    # leur table et leur job, datées par NOTRE passage.
    "insider_form345_lines": InsiderForm345Line.snapshot_date,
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
    # Le livre fictif de l'équipe du fonds entre ici EN MÊME TEMPS que ses
    # tables, pas après : c'est la règle du dépôt appliquée à l'écriture même,
    # et le cas s'est déjà produit une fois (`discovery_metrics_market`, la
    # donnée la plus périssable, a vécu un chantier entier sans âge lisible).
    #
    # La date est celle de la SÉANCE valorisée, jamais `recorded_at` : un job
    # relancé à la main ce soir pour la séance de la semaine dernière mettrait
    # un `recorded_at` du jour sur une valorisation vieille de cinq séances, et
    # l'âge se lirait « 0 ». Ce qui vieillit, c'est la donnée, pas l'écriture.
    "fund_valuation": FundValuation.session_date,
    "fund_close_check": FundCloseCheck.session_date,
    # Part hors bourse vendue à découvert, S&P 500 (R72-2a) : seconde étape de
    # `discovery_market`, entrée EN MÊME TEMPS que sa table et son étape. La
    # SÉANCE calculée, comme le livre fictif : ce qui vieillit est la donnée.
    "offexchange_short_share": OffExchangeShortShare.session_date,
    # Listes d'exclusion : la date de VÉRIFICATION, jamais l'instantané.
    # On n'écrit un instantané que si le fichier a changé, et le fichier
    # public d'AFSC n'a pas bougé depuis 16 mois : un seuil sur
    # `snapshot_date` crierait sur une source en parfait état. L'âge de
    # chaque liste est servi à part par `/api/v1/exclusions/sources`.
    # La date est celle de la source la MOINS récemment vérifiée :
    # cf. `_exclusions_entry`.
    "exclusions": ExclusionSourceState.last_checked_on,
    # Régime macro, axe stress : le JOUR DU CALCUL, jamais la dernière
    # observation de `NFCI`, livrée par FRED chaque jeudi pour la semaine close
    # le vendredi d'avant — elle a 7 à 13 jours quand tout va bien, et un seuil
    # sur elle mesurerait le calendrier de la Fed de Chicago, pas notre cron.
    # Entré EN MÊME TEMPS que la table, comme le veut la règle du dépôt.
    "macro_regime_stress": MacroRegimeStress.computed_on,
    # Lignes Yahoo surveillées (D236-5) : le jour de la LECTURE, jamais une
    # date publiée par Yahoo — ses états n'en portent aucune. Entré EN MÊME
    # TEMPS que la table et son étape de job, comme le veut la règle 3.
    "yahoo_line_watch": YahooLineWatch.checked_on,
    # États tels que présentés (R34-1a) : le jour de la VÉRIFICATION, jamais
    # le dépôt — un 10-K a jusqu'à douze mois quand tout va bien. Entré EN
    # MÊME TEMPS que la table et son job.
    "presented_statements": PresentedStatements.checked_on,
    # Défauts de livraison (R40-1a) : le jour de la VÉRIFICATION, jamais la
    # date de règlement — la SEC publie sans date garantie. Entré EN MÊME
    # TEMPS que la table et son job.
    "fails_to_deliver": FailsToDeliverFile.checked_on,
    # Courses aux procurations (R42-1b) : le jour de la VÉRIFICATION — un titre
    # suivi sans course n'écrit aucun dépôt, et ne doit pas paraître périmé.
    # Entré EN MÊME TEMPS que les tables et leur job.
    "proxy_contests": ProxyContestCheck.checked_on,
    # Communiqués 6-K (R45-1a) : le jour de la VÉRIFICATION — un titre
    # américain n'écrit aucun 6-K et ne doit pas paraître périmé. Entré EN MÊME
    # TEMPS que les tables et leur job.
    "foreign_reports": ForeignReportCheck.checked_on,
    # Chiffre d'affaires par segment et par zone (R35-1a) : le jour de la
    # VÉRIFICATION, jamais le dépôt — un 10-K a jusqu'à douze mois quand tout
    # va bien. Entré EN MÊME TEMPS que la table et son job.
    "revenue_segments": RevenueSegments.checked_on,
    # Sections du 10-K (R47-1a) : le jour de la VÉRIFICATION, sur la table de
    # contrôle — un émetteur à 20-F n'écrit aucune ligne de 10-K et ne doit pas
    # paraître périmé. Entré EN MÊME TEMPS que les tables et leur job.
    "tenk_sections": TenKSectionCheck.checked_on,
    # Multiples et volatilité implicite (P26, R132) : le jour de CAPTURE, écrit
    # même quand la source est muette (lignes à `null` avec leur raison).
    "valuation_multiples_capture": ValuationMultiplesCapture.capture_date,
    # Trésor américain, Fiscal Data (P25/R127) : le jour où une valeur NEUVE
    # ou CHANGÉE est arrivée, jamais le passage du cron — une source figée
    # vieillit donc ici. Entré EN MÊME TEMPS que la table et son job.
    "treasury_fiscal": TreasuryFiscalValue.captured_on,
    # BRI (R129) : le jour de la VÉRIFICATION des séries, jamais la dernière
    # valeur (crédit à ~6 mois). Entré EN MÊME TEMPS que les tables et le job.
    "bis": BisSeries.checked_on,
    # Banque mondiale, WDI (R131, lot P24) : le jour de CAPTURE
    # (`worldbank_indicator_values.captured_on`), réécrit sur chaque ligne
    # relue, jamais l'année de la valeur — l'année N paraît en décembre N+1.
    # Entré EN MÊME TEMPS que la table et son job. Colonne qu'aucun autre jeu
    # ne partage.
    "worldbank_wdi": WorldBankIndicatorValue.captured_on,
    # FMI, budget et dette des États (R149-1, lot P25) : le jour de la
    # VÉRIFICATION des séries, jamais l'année servie (le WEO paraît deux fois
    # l'an). Entré EN MÊME TEMPS que les tables et le job.
    "imf_fiscal": ImfFiscalSeries.checked_on,
    # EIA, réserves de charbon (R149-5b) : seconde étape de `worldbank_wdi`,
    # le jour de la VÉRIFICATION, jamais l'année servie (valeurs reconduites).
    # Entré EN MÊME TEMPS que ses tables et son étape.
    "eia_coal": EiaCoalSeries.checked_on,
    # NOAA, indices El Niño (R151) : seconde étape de `bis`, le jour de la
    # VÉRIFICATION, jamais la dernière saison. Entré EN MÊME TEMPS que ses
    # tables et son étape.
    "climat_oni": ClimatOniSeries.checked_on,
    # FAO, indice des prix alimentaires (R152) : troisième étape de `bis`, le
    # jour de la VÉRIFICATION, jamais le dernier mois. Entré EN MÊME TEMPS que
    # ses tables et son étape.
    "fao_food_prices": FaoFoodPriceSeries.checked_on,
    # FAOSTAT, production des huit cultures (R154) : quatrième étape de `bis`,
    # le jour de la VÉRIFICATION de l'archive, jamais la dernière année.
    # Entré EN MÊME TEMPS que ses tables et son étape.
    "faostat_production": FaostatProductionFile.checked_on,
    # USGS, métaux par pays (R162) : troisième étape de `worldbank_wdi`, le
    # jour de la VÉRIFICATION de l'édition, jamais l'édition (annuelle).
    # Entré EN MÊME TEMPS que ses tables et son étape.
    "usgs_minerals": UsgsMcsEdition.checked_on,
    # Courbe des échéances (R171) : seconde étape de `valuation_multiples`, le
    # jour de la LECTURE, jamais la séance (un férié n'en écrit aucune).
    # Entré EN MÊME TEMPS que sa table et son étape.
    "futures_curve": FuturesCurveClose.captured_on,
    # Noyau OFR (R128) : le jour de la LECTURE (`checked_on`), jamais la date
    # de valeur — le FSI a deux jours ouvrés, le Form PF ~70 jours quand tout
    # va bien. Entré EN MÊME TEMPS que la table et son job.
    "ofr_observations": OfrObservation.checked_on,
    # Secteurs France (P30 étape 2) : la SÉANCE capturée, jamais l'heure du
    # passage — un jour férié de Paris n'écrit rien et ne rajeunit rien. Entré
    # EN MÊME TEMPS que la table et son job.
    "sector_constituent_snapshot": SectorConstituentSnapshot.session_date,
    # La saisie à la main (lot 26-1). `transactions` était tenue hors du bloc :
    # « une transaction ancienne n'est pas une transaction périmée ». C'est vrai
    # d'une ligne, pas du carnet : mesuré le 2026-11-30, à jour 18 jours sur 187
    # et deux dividendes versés non saisis (`docs/phase0/saisie-fraicheur.md`).
    # La date est celle de l'OPÉRATION, jamais `created_at` : recopier en
    # novembre un versement de mars, ou restaurer un export, rajeunirait
    # l'écriture sans mettre le carnet à jour. LECTURE seule.
    "transactions_entry": Transaction.date,
    # Eurostat par pays (P24, R130) : le jour de la LECTURE. L'âge de la
    # dernière période publiée est servi par `/macro/eurostat/{indicator}`.
    "eurostat_observations": EurostatObservation.captured_on,
    # Compteurs des sources (D310-2a) : le jour de FIN de la dernière fenêtre
    # écrite. Aucun job ne les écrit : le service API lui-même, à chaque heure
    # pleine (`app/services/source_call_hours.py`), d'où le mode `in_process`.
    "source_call_hours": SourceCallHour.recorded_on,
}

_ENTRY_DATASET = "transactions_entry"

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

# Le PÉRIMÈTRE que les blocs de tranches décrivent, NOMMÉ dans le payload.
#
# **Sans ce nom, l'invariant de partition était faux et illisible à la fois.**
# `slices` et `abandoned_slices` affirmaient que leur somme était le nombre de
# lignes d'`universe`, « vérifiable de l'extérieur ». Mesuré sur la production
# servie le 2026-10-10 : **127 011 + 4 = 127 015 pour `count(*) = 127 143`**.
# Les 128 lignes `provenance='b3_listed'` n'appartenaient à AUCUN des deux
# blocs — `_slices` appliquait le filtre de provenance, `_abandoned_slices`
# n'en appliquait aucun.
#
# La somme rend donc la PROVENANCE, et il faut la nommer pour que le lecteur
# puisse le vérifier. Les autres lignes de la table sont datées par leur propre
# ligne de `freshness` (`universe_b3_listed`, qui sert son poids depuis ce
# chantier) : la somme des deux périmètres rend bien TOUTE la table.
#
# Registre séparé de `_FRESHNESS_FILTERS` à dessein : celui-là porte des
# conditions SQL quelconques, celui-ci porte l'ÉTIQUETTE servie. Un test exige
# que les deux nomment la même provenance.
_SLICE_SCOPE_PROVENANCE: dict[str, str] = {
    "universe": PROVENANCE_FINANCEDATABASE,
}

# Les lignes de `freshness` qui servent le POIDS de leur périmètre.
#
# `universe` sert déjà le sien par `slices.rows_total + abandoned_slices.rows`.
# `universe_b3_listed` ne servait rien : l'invariant de partition ne pouvait
# donc pas se fermer de l'extérieur sur la table entière, ce qui était tout son
# intérêt. Un `count(*)` sur 128 lignes retrouvées par `ix_universe_provenance`.
_FRESHNESS_SCOPE_ROWS: frozenset[str] = frozenset({"universe_b3_listed"})

# Les jeux pour lesquels on mesure ce que l'amont ne publie plus.
#
# `universe` est le seul, et c'est un fait sur l'ingesteur et non un choix :
# `refresh_universe` est le seul script du dépôt qui upserte depuis un
# INVENTAIRE amont complet à chaque run, donc le seul où « absent de l'amont »
# se lit comme « pas upserté par le dernier run ».
_WITHDRAWN_UPSTREAM_TRACKED: frozenset[str] = frozenset({"universe"})

# Les jeux dont une table VIDE peut être légitime, et la condition qui dit
# combien de lignes il y avait à écrire. Servi sous `rows_expected`, avec son
# critère, pour que le surveillant distingue « rien à écrire » de « jamais
# écrit ». Mesuré le 2026-11-08 (`docs/phase0/fund-valuation-no-rows.md`) :
# sans ce compte, `check_schedules` classait SAINS 10 jeux `no_rows` sur 10.
#
# Les neuf autres n'y sont pas, et c'est voulu : en production, leur table vide
# après un passage constaté n'est jamais légitime.
#
# `fund_valuation` : toute ligne ENTRÉE, soldée ou non. Le job écrit la
# valorisation de la séance d'entrée dans la même passe qui pose l'entrée
# (`FundBookService.run_evening`, étape 3), donc une ligne entrée et une table
# vide ne se rencontrent que si le job a échoué à écrire. La Phase 0 proposait
# `exit_date IS NULL` en plus : écarté, une ligne soldée a elle aussi sa séance
# d'entrée à valoriser, et la filtrer masquerait un livre dont toutes les
# lignes seraient sorties sans jamais avoir été valorisées.
_FRESHNESS_EXPECTED_ROWS: dict[str, tuple[Any, str]] = {
    "fund_valuation": (
        select(func.count())
        .select_from(FundPosition)
        .where(FundPosition.entry_price.is_not(None)),
        "fund_position rows with entry_price set (sold or not): "
        "each has at least its entry session to value",
    ),
}

# Le critère, SERVI à côté du verdict — comme `max_age_days` l'est à côté de
# `age_days`, et comme `abandoned_slices.criterion`. Un lecteur qui ne partage
# pas notre définition doit pouvoir la juger sans lire ce code.
_WITHDRAWN_CRITERION = (
    "row not written by the most recent upstream ingestion of this provenance: "
    "upstream_confirmed_at is null, or older than "
    "max(upstream_confirmed_at) over the same provenance"
)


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


async def _entry_ages(
    conn: Any, newest: date | None, today: date
) -> dict[str, Any]:
    """Les deux âges de la saisie, côte à côte. Des dates, aucun montant.

    Le verdict (`stale`) reste celui de la ligne commune, donc de la dernière
    OPÉRATION ; la dernière écriture est servie pour distinguer « rien recopié
    depuis » de « recopié, mais rien de neuf ». Illisible ou jamais daté ⇒
    `null`.
    """
    written: date | None = None
    try:
        stamp = _as_utc(
            (
                await conn.execute(select(func.max(Transaction.created_at)))
            ).scalar_one_or_none()
        )
        written = stamp.astimezone(timezone.utc).date() if stamp else None
    except Exception as e:  # noqa: BLE001
        logger.warning("health freshness saisie : `created_at` illisible (%s)", e)
    return {
        "last_operation_on": newest.isoformat() if newest else None,
        "last_operation_age_days": (today - newest).days if newest else None,
        "last_written_on": written.isoformat() if written else None,
        "last_written_age_days": (today - written).days if written else None,
    }


async def _exclusions_entry(conn: Any, today: date) -> dict[str, Any]:
    """La ligne `exclusions` : l'âge de la source la MOINS récemment vérifiée.

    D101, mesuré le 2026-12-05 : `max(last_checked_on)` servait 0 j et
    `stale: false` alors qu'`ohchr` n'était plus revérifiée depuis 27 jours.
    Seules les sources du code comptent : l'état d'une source retirée resterait
    en base et daterait le bloc pour toujours. Une source jamais vérifiée n'a
    pas d'âge, donc le bloc ne se dit pas frais.
    """
    rows = (
        await conn.execute(
            select(
                ExclusionSourceState.source, ExclusionSourceState.last_checked_on
            ).where(ExclusionSourceState.source.in_(SOURCE_KEYS))
        )
    ).all()
    checked = {source: day for source, day in rows if day is not None}
    entry = _freshness_entry("exclusions", min(checked.values(), default=None), today)
    if not checked:
        return entry
    entry["sources_overdue"] = not_reverified(
        checked,
        [key for key in SOURCE_KEYS if key in checked],
        today,
        entry["max_age_days"],
    )
    never = [key for key in SOURCE_KEYS if key not in checked]
    entry["sources_never_checked"] = never
    if never and not entry["stale"]:
        entry.update(
            snapshot_date=None,
            age_days=None,
            stale=None,
            unavailable_reason="source_never_checked",
        )
    return entry


_SECTOR_DATASET = "sector_constituent_snapshot"


async def _sector_venues_entry(conn: Any, today: date) -> dict[str, Any]:
    """La ligne `sector_constituent_snapshot` : l'âge de la place la PLUS en retard.

    P30 étape 2 : un job capture Paris puis Xetra dans la même table. Le
    `max(session_date)` de toute la table laissait une place réussie dater
    l'autre : Xetra capturé, Paris en échec, et la ligne se disait fraîche.
    Ici, chaque place sert sa dernière séance capturée dans `venues` (par
    MIC), avec son âge et son verdict au même seuil ; la ligne commune prend
    la plus vieille des deux. Comme `exclusions` : une place jamais capturée
    n'a pas d'âge, donc la ligne ne se dit pas fraîche.
    """
    from app.services.sector_markets import COUNTRY

    venues = {c["venue"]: c["calendar_mic"] for c in COUNTRY.values()}
    T = SectorConstituentSnapshot
    rows = (
        await conn.execute(
            select(T.venue, func.max(T.session_date))
            .where(T.venue.in_(list(venues)))
            .group_by(T.venue)
        )
    ).all()
    latest = {venue: day for venue, day in rows if day is not None}
    entry = _freshness_entry(_SECTOR_DATASET, min(latest.values(), default=None), today)
    entry["venues"] = {
        mic: {"venue": venue, **_freshness_entry(_SECTOR_DATASET, latest.get(venue), today)}
        for venue, mic in venues.items()
    }
    never = [mic for venue, mic in venues.items() if venue not in latest]
    entry["venues_never_captured"] = never
    if latest and never and not entry["stale"]:
        entry.update(
            snapshot_date=None,
            age_days=None,
            stale=None,
            unavailable_reason="venue_never_captured",
        )
    return entry


async def _abandoned_slices(
    conn: Any, today: date, *, name: str = "universe"
) -> dict[str, Any] | None:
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

    **LE FILTRE DE PROVENANCE, ajouté le 2026-10-10, répare un invariant qui
    était FAUX en production.** Ce bloc n'en appliquait aucun là où `_slices` en
    applique un : les 128 lignes `provenance='b3_listed'` n'appartenaient donc à
    aucun des deux, et la somme annoncée « vérifiable de l'extérieur » rendait
    **127 015 pour `count(*) = 127 143`**. Le test qui gardait l'invariant ne
    pouvait pas le voir — sa fixture n'écrit jamais `provenance`, donc toutes
    ses lignes retombent sur le défaut `financedatabase`, et le cas de
    production (une table à DEUX provenances) n'était exercé par aucun test.
    Aucune ligne B3 ne porte `github_commit_never_updated` aujourd'hui — B3
    écrit `b3_get_detail_run` — donc le défaut ne se voyait QUE par la somme.
    """
    scope = _FRESHNESS_FILTERS.get(name)
    query = (
        select(
            Universe.exchange,
            func.count(),
            func.min(Universe.snapshot_date),
        )
        .where(abandoned_slice_clause(today))
        .group_by(Universe.exchange)
        .order_by(Universe.exchange)
    )
    if scope is not None:
        query = query.where(scope)
    try:
        rows = (await conn.execute(query)).all()
    except Exception as e:  # noqa: BLE001
        logger.info("health abandoned_slices illisible : %s", e)
        return None
    venues = [(code, int(n), oldest) for code, n, oldest in rows]
    oldest_date = min((d for _, _, d in venues if d is not None), default=None)
    return {
        # Le périmètre sur lequel la partition tient. Servi, parce que la somme
        # `slices.rows_total + abandoned_slices.rows` rend cette PROVENANCE et
        # non la table entière — et qu'un lecteur doit pouvoir le vérifier.
        "provenance": _SLICE_SCOPE_PROVENANCE.get(name),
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
    partitionnent la **PROVENANCE** que les deux nomment, et non la table :
    `slices.rows_total + abandoned_slices.rows` est le nombre de lignes
    d'`universe` de cette provenance, et c'est vérifiable de l'extérieur. Les
    autres lignes de la table sont datées par leur propre ligne de `freshness`,
    qui sert son `rows` — donc la somme des deux périmètres rend `count(*)`.

    Mesuré le 2026-10-10 : **127 011 + 4 = 127 015**, et `count(*) = 127 143`.
    L'énoncé d'avant disait « le nombre de lignes de `universe` » et il était
    faux de 128 lignes, parce que ce bloc filtrait la provenance et l'autre non.

    **Les lignes RETIRÉES DE L'AMONT sont DEDANS, et c'est un arbitrage.** Elles
    sont servies — le screener part d'`universe` — donc les écarter du `min`
    ferait mentir `/health` sur de la donnée qu'on distribue. Le bloc
    `withdrawn_slices` les NOMME et les PÈSE, mais il est un **sous-ensemble**
    de celui-ci, pas une troisième classe de partition : les additionner
    compterait deux fois.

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
        # Le périmètre sur lequel l'invariant de partition tient.
        "provenance": _SLICE_SCOPE_PROVENANCE.get(name),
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


async def _withdrawn_slices(name: str, today: date) -> dict[str, Any] | None:
    """Les lignes que l'amont ne publie plus. SERVI, jamais masqué, jamais levé.

    **Le fait que l'ingestion doit ÉCRIRE, parce que la lecture ne peut pas le
    voir.** L'abandon d'un FICHIER se lit à la lecture (`snapshot_date_source`
    le porte) ; le retrait d'une LIGNE ne s'observe qu'à l'INGESTION — c'est une
    absence dans les données amont, et il n'en reste aucune trace ensuite. D'où
    `universe.upstream_confirmed_at`, et d'où ce bloc qui dérive le verdict.

    **Pourquoi ces lignes RESTENT dans le `min` servi**, contrairement aux
    tranches abandonnées. Trois raisons, et la troisième est la plus forte :

    1. **Elles sont SERVIES.** Le screener part d'`universe` : une ligne retirée
       sort dans les résultats. Si `/health` cessait de la compter dans l'âge
       servi, il mentirait sur de la donnée qu'on distribue — exactement le
       « cacher le trou » que la barre de couverture du Benchmark existe pour
       empêcher, et que la non-renormalisation des poids du stress test
       réaffirme.
    2. **Une tranche abandonnée n'est pas actionnable, une ligne retirée l'est.**
       `abandoned_slices` est écartée parce qu'« aucun `refresh_universe` n'y
       changera jamais rien ». Ici une action existe : cesser de servir la
       ligne. Le rouge est donc VRAI et il désigne une décision.
    3. **Une absence n'est pas une disparition.** Mesuré : `BTS`, `OEM` et `OQX`
       ont porté 126 jours de silence puis **sont revenues le 2026-10-06**.
       Supprimer ou masquer sur une seule absence observée répéterait l'erreur
       qu'« élargir le critère d'abandon » aurait commise.

    **Conséquence, et elle est écrite noir sur blanc** : ce bloc NE SUPPRIME PAS
    le rouge à venir, il le rend VRAI, EXPLIQUÉ et ACTIONNABLE. `max_age_days`
    n'est pas relevé — le dépôt l'a déjà refusé deux fois.

    **Ce bloc n'est PAS une troisième classe de partition** : `subset_of` le dit
    dans le payload. Les lignes retirées sont des tranches ENTRETENUES, donc
    elles sont déjà dans `slices.rows_total`. Les additionner compterait deux
    fois.

    **Sa propre connexion, et ce n'est pas du zèle.** Sur asyncpg, une requête
    qui échoue — la colonne peut ne pas exister tant que l'`ALTER TABLE` n'a pas
    été passé — avorte la transaction IMPLICITE de la connexion. Partager celle
    de la boucle ferait tomber les SEPT autres lignes de `freshness` en
    « table_unreadable » à cause d'un bloc d'observabilité, et `universe` est la
    PREMIÈRE clé du registre. C'est exactement la raison pour laquelle
    `_last_scheduler_runs` a déjà sa connexion à part.

    Illisible ⇒ `None`, et la ligne sort sans le bloc. Jamais un faux `0`.
    """
    if engine is None:
        return None
    scope = _FRESHNESS_FILTERS.get(name)
    threshold = config.FRESHNESS_MAX_AGE_DAYS[name]
    try:
        async with engine.connect() as conn:
            reference = (
                await conn.execute(upstream_reference_select(scope))
            ).scalar_one_or_none()
            # UNE SEULE requête groupée pour tout le reste, et c'est voulu : le
            # poids des lignes retirées, celui de la population jamais
            # confirmée, `rows_over_threshold` et la tranche confirmée la plus
            # vieille se dérivent tous des mêmes groupes. Trois requêtes
            # séparées coûteraient trois balayages de la table pour la même
            # information.
            #
            # Groupé par (place, date d'instantané, date de confirmation) : au
            # plus quelques centaines de groupes mesurés — 62 couples sur les
            # tranches anciennes, 89 places sur les récentes, et deux dates de
            # confirmation distinctes.
            #
            # LES TRANCHES ABANDONNÉES SONT ÉCARTÉES, et sans ça
            # `subset_of: "slices"` serait FAUX. Une ligne abandonnée est elle
            # aussi absente de l'amont — mais elle est déjà nommée et pesée par
            # `abandoned_slices`, que `slices` exclut. La compter ici ferait une
            # ligne présente dans deux blocs dont l'un se déclare
            # sous-ensemble de celui qui l'exclut : la confusion « 5 tranches /
            # 7 lignes » déplacée d'un cran. Mesuré le 2026-10-10 : 4 229 lignes
            # non confirmées, dont 4 abandonnées, donc **4 225** ici.
            # LE VERDICT EST ÉVALUÉ PAR LA BASE, pas reclassé ici : la clause
            # est sélectionnée comme un DRAPEAU. Recopier la règle en Python
            # pour économiser une colonne aurait produit deux implémentations
            # divergeant sur le cas limite — le `null`, c'est-à-dire exactement
            # celui que l'arbitrage a dû trancher — sans qu'aucun test ne casse.
            #
            # **SANS RÉFÉRENCE, aucun drapeau n'est calculable** : la clause
            # compare à une date, et il n'y en a pas. On ne force donc rien —
            # on compte seulement ce qui reste mesurable, le poids de la
            # population jamais confirmée, et le bloc le dit sous
            # `never_measured`.
            jamais_vue = Universe.upstream_confirmed_at.is_(None).label("jamais")
            if reference is None:
                count_only = (
                    select(func.count())
                    .select_from(Universe)
                    .where(jamais_vue)
                    .where(not_(abandoned_slice_clause(today)))
                )
                if scope is not None:
                    count_only = count_only.where(scope)
                rows = [
                    (None, None, False, True,
                     int((await conn.execute(count_only)).scalar_one()))
                ]
            else:
                retiree = withdrawn_from_upstream_clause(reference).label(
                    "retiree"
                )
                grouped = (
                    select(
                        Universe.exchange,
                        Universe.snapshot_date,
                        retiree,
                        jamais_vue,
                        func.count(),
                    )
                    .where(not_(abandoned_slice_clause(today)))
                    .group_by(
                        Universe.exchange,
                        Universe.snapshot_date,
                        retiree,
                        jamais_vue,
                    )
                    .order_by(Universe.exchange, Universe.snapshot_date)
                )
                if scope is not None:
                    grouped = grouped.where(scope)
                rows = (await conn.execute(grouped)).all()
    except Exception as e:  # noqa: BLE001
        logger.info("health withdrawn_slices illisible (%s) : %s", name, e)
        return None

    # `bool(...)` et non `is True` : SQLite rend ses booléens en 0/1.
    groups = [
        (code, when, bool(retire), bool(jamais), int(n))
        for code, when, retire, jamais, n in rows
    ]
    never = sum(n for _, _, _, jamais, n in groups if jamais)

    # `null` n'est JAMAIS `0`. Sans référence, rien n'a été observé sur ce
    # périmètre et AUCUN verdict n'est dérivable — l'état de la production entre
    # l'`ALTER TABLE` et la première ingestion. Servir « 0 ligne retirée » y
    # serait un faux vert sur la mesure même que ce bloc existe pour produire.
    if reference is None:
        return {
            "provenance": _SLICE_SCOPE_PROVENANCE.get(name),
            "subset_of": "slices",
            "reference_date": None,
            "reference_age_days": None,
            "criterion": _WITHDRAWN_CRITERION,
            "max_age_days": threshold,
            "count": None,
            "rows": None,
            "rows_over_threshold": None,
            "exchanges": None,
            "rows_without_exchange": None,
            "oldest_snapshot_date": None,
            "oldest_age_days": None,
            "oldest_confirmed_snapshot_date": None,
            "oldest_confirmed_lag_days": None,
            "rows_never_confirmed": never,
            "unavailable_reason": UPSTREAM_NEVER_MEASURED,
        }

    withdrawn = [
        (code, when, n) for code, when, retire, _, n in groups if retire
    ]
    venues = sorted({code for code, _, _ in withdrawn if code is not None})
    oldest = min((when for _, when, _ in withdrawn if when is not None), default=None)
    # La tranche amont la plus vieille que la DERNIÈRE ingestion a confirmée.
    # C'est la grandeur que le seuil de péremption et la cadence du cron doivent
    # couvrir ENSEMBLE, et elle n'était lisible nulle part.
    # La NÉGATION du même drapeau : « confirmée par la dernière ingestion ».
    oldest_confirmed = min(
        (
            when
            for _, when, retire, _, _ in groups
            if when is not None and not retire
        ),
        default=None,
    )
    return {
        "provenance": _SLICE_SCOPE_PROVENANCE.get(name),
        # Les lignes retirées sont ENTRETENUES : elles sont déjà comptées dans
        # `slices.rows_total`. Ce bloc en est une VUE, pas une classe de plus.
        "subset_of": "slices",
        # La date de la dernière ingestion qui a confirmé au moins un symbole.
        # Servie à côté du verdict : c'est elle qui le fonde.
        "reference_date": reference.isoformat(),
        "reference_age_days": (today - reference).days,
        "criterion": _WITHDRAWN_CRITERION,
        "max_age_days": threshold,
        # Un COMPTE de places ET un POIDS en lignes : on ne confond jamais
        # « 62 places » et « 4 225 lignes ».
        "count": len(venues),
        "rows": sum(n for _, _, n in withdrawn),
        # Ce que `abandoned_slices` ne porte pas, et c'est lui qui rend le rouge
        # ACTIONNABLE : combien de ces lignes dépassent réellement le seuil.
        "rows_over_threshold": sum(
            n for _, when, n in withdrawn
            if when is not None and (today - when).days > threshold
        ),
        "exchanges": venues,
        # LE COMPLÉMENT HONNÊTE DU COMPTE DE PLACES. Mesuré : **45** des lignes
        # retirées portent un `exchange` NUL (toutes dans la tranche du
        # 2026-08-07), donc `rows` ne se répartit PAS entièrement sur
        # `exchanges` et `count` ne les voit pas. Sans ce champ, une somme par
        # place se lirait comme le total. Même doctrine que
        # `portfolio_unknown_sector` et `candidates_without_market_cap` : on ne
        # répartit pas, on ne retire pas, on NOMME.
        "rows_without_exchange": sum(
            n for code, _, n in withdrawn if code is None
        ),
        "oldest_snapshot_date": oldest.isoformat() if oldest else None,
        "oldest_age_days": (today - oldest).days if oldest else None,
        # LES DEUX TERMES, pas leur différence seule : la soustraction se
        # vérifie sans refaire la mesure, comme les trois composantes de la
        # liquidité nette. `oldest_confirmed_lag_days` ne DÉRIVE PAS avec le
        # temps — les deux dates sont stockées — là où `slices.oldest.age_days`
        # grandit chaque jour.
        "oldest_confirmed_snapshot_date": (
            oldest_confirmed.isoformat() if oldest_confirmed else None
        ),
        "oldest_confirmed_lag_days": (
            (reference - oldest_confirmed).days if oldest_confirmed else None
        ),
        # « Jamais confirmée » et « confirmée puis perdue » sont deux histoires
        # d'observation : seule la seconde a été VUE disparaître. Les fondre
        # enverrait chercher la panne au mauvais endroit.
        "rows_never_confirmed": never,
        "unavailable_reason": None,
    }


async def _scope_rows(conn: Any, name: str) -> int | None:
    """Le POIDS du périmètre d'une ligne de `freshness`. `None` si illisible.

    Sert à fermer l'invariant de partition **de l'extérieur** : sans le poids de
    la tranche B3, `slices.rows_total + abandoned_slices.rows` ne pouvait pas
    être rapproché de `count(*)`, ce qui était tout l'intérêt de l'invariant.
    """
    # `select_from` EXPLICITE : un `select(func.count())` sans `where` n'a aucun
    # FROM à inférer et rend `SELECT count(*)`, donc **1** et pas le nombre de
    # lignes. La table est déduite de la colonne du registre plutôt qu'écrite en
    # dur, pour qu'une entrée future ne compte pas la mauvaise table.
    query = (
        select(func.count())
        .select_from(_FRESHNESS_SOURCES[name].parent.class_)
    )
    condition = _FRESHNESS_FILTERS.get(name)
    if condition is not None:
        query = query.where(condition)
    try:
        return int((await conn.execute(query)).scalar_one())
    except Exception as e:  # noqa: BLE001
        logger.info("health scope_rows %s illisible : %s", name, e)
        return None


async def _expected_rows(name: str) -> dict[str, Any]:
    """Ce que le jeu `name` avait à écrire. `count: null` si illisible.

    Dans SA PROPRE connexion, comme `_withdrawn_slices` : sur asyncpg, une
    requête qui échoue avorte la transaction implicite, et la boucle de
    `_freshness` perdrait les lignes suivantes à cause d'un compte annexe.
    """
    query, criterion = _FRESHNESS_EXPECTED_ROWS[name]
    count: int | None = None
    try:
        async with engine.connect() as conn:
            count = int((await conn.execute(query)).scalar_one())
    except Exception as e:  # noqa: BLE001
        logger.info("health expected_rows %s illisible : %s", name, e)
    return {"count": count, "criterion": criterion}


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

    **Une seule requête, bornée par le nombre de jeux et non par
    l'historique** : la ligne de `max(started_at)` de chaque jeu, par jointure
    sur un `GROUP BY` — portable SQLite et Postgres, là où un `DISTINCT ON` ne
    marcherait que sur Postgres. Elle repliait avant les 200 dernières lignes
    tous jeux confondus (dette D11, `docs/phase0/watchdog-temoin.md` §10) : à
    ~23 lignes par semaine, la fenêtre couvre environ huit semaines, et un cron
    trimestriel en sortait à chaque trimestre — servi `last_run: null`, donc
    `false` et `PASSAGE MANQUÉ` sur un cron qui avait tourné.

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
    newest = (
        select(
            SchedulerRun.dataset.label("dataset"),
            func.max(SchedulerRun.started_at).label("started_at"),
        )
        .group_by(SchedulerRun.dataset)
        .subquery()
    )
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
                .join(
                    newest,
                    (SchedulerRun.dataset == newest.c.dataset)
                    & (SchedulerRun.started_at == newest.c.started_at),
                )
                # Deux lignes d'un jeu au même instant : le repli garde la
                # première, donc la dernière écrite.
                .order_by(SchedulerRun.id.desc())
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
    - `null` — rien ne peut être dit : jeu sans cron, passage attendu le jour
      de la déclaration du job (`declared_on`) ou avant, ou journalisation
      commencée APRÈS l'heure attendue. Un `false` dans ces cas serait un faux
      positif à chaque mise en service, et une alerte qui crie le jour de son
      installation est une alerte qu'on apprend à ignorer.

    **La date de déclaration rend la règle vraie par construction** (dette
    D4-a, `docs/phase0/watchdog-temoin.md`) : le témoin seul est global, donc
    il ne protégeait que le premier cron du projet. Mesuré le 2026-11-11 :
    `macro_regime_stress`, déclaré le 2026-11-10, servi `false` pour le
    vendredi 2026-11-06. Le jour même de la déclaration est `null` : la date
    n'a pas d'heure, et rien ne dit si le passage précède l'arrivée sur `main`.
    """
    expected = _as_utc(schedule.get("last_expected_run_at"))
    if expected is None:
        return None
    started = _as_utc((last_run or {}).get("started_at"))
    if started is not None and started >= expected:
        return True
    declared = schedule.get("declared_on")
    if declared is not None and expected.date() <= date.fromisoformat(declared):
        return None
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


# --------------------------------------------------------------------------
# D249 — UN SEUL calcul de `freshness` par minute, et UN SEUL à la fois.
#
# Mesuré par l'audit du 2026-12-19 (F20) : un appel anonyme de `/api/v1/health`
# lance une trentaine de requêtes SQL sans cache, dont plusieurs parcours
# complets d'`universe`. L'endpoint est exempté de la clé partagée — c'est
# délibéré et documenté — donc n'importe qui peut les déclencher en boucle.
#
# **Le throttle est dans la ROUTE, pas dans `_freshness`**, et ce n'est pas un
# détail d'implémentation : onze fichiers de test appellent `_freshness` avec
# leur propre faux moteur et attendent un calcul NEUF à chaque fois. Un cache
# posé dans la fonction les ferait se contaminer entre eux, ce qui est
# exactement la forme de faux vert que ce dépôt proscrit.
#
# **Soixante secondes, et pas plus de zèle que ça** : ces jeux se rafraîchissent
# au mieux une fois par jour, donc une minute n'a aucun effet observable sur ce
# qui est servi. C'est un plafond de COÛT, pas une mise en cache de donnée.
#
# **Le verrou fait le « un seul à la fois ».** Sans lui, quinze appels arrivant
# sur un cache froid calculeraient quinze fois : le TTL seul ne protège que
# l'appel QUI SUIT, jamais la rafale. Le cache est relu SOUS le verrou, parce
# qu'un autre appel a pu le remplir pendant l'attente.
# --------------------------------------------------------------------------
_FRESHNESS_TTL_SECONDS = 60
_FRESHNESS_LOCK = asyncio.Lock()
_freshness_cache: tuple[datetime, dict[str, Any]] | None = None


def vider_cache_freshness() -> None:
    """Vide le cache de `freshness`. **Pour les tests, et conftest l'appelle.**

    Sans elle, deux tests qui appellent la route à moins d'une minute d'écart
    partageraient un payload bâti sur le faux moteur du PREMIER.
    """
    global _freshness_cache
    _freshness_cache = None


def _freshness_encore_frais(now: datetime) -> dict[str, Any] | None:
    frais = _freshness_cache
    if frais is None:
        return None
    if (now - frais[0]).total_seconds() >= _FRESHNESS_TTL_SECONDS:
        return None
    return frais[1]


async def _freshness_borne(now: datetime) -> dict[str, Any]:
    """`_freshness`, au plus une fois par minute et jamais deux en parallèle."""
    global _freshness_cache
    deja = _freshness_encore_frais(now)
    if deja is not None:
        return deja
    async with _FRESHNESS_LOCK:
        # Relu SOUS le verrou : la rafale se résout ici, pas au TTL.
        deja = _freshness_encore_frais(now)
        if deja is not None:
            return deja
        payload = await _freshness(now=now)
        _freshness_cache = (now, payload)
        return payload


async def _freshness(*, now: datetime | None = None) -> dict[str, Any]:
    """Âge de chaque jeu de `_FRESHNESS_SOURCES`. Ne lève jamais.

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
    # D249 : les lignes dont un sous-bloc reste à bâtir, APRÈS la
    # fermeture de la connexion. `(nom, bloc)`, jamais un appel.
    a_completer: list[tuple[str, str]] = []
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
                    if name == "exclusions":
                        dates_it, entry = None, await _exclusions_entry(conn, today)
                    elif name == _SECTOR_DATASET:
                        dates_it, entry = None, await _sector_venues_entry(conn, today)
                    else:
                        dates_it = (await conn.execute(query)).scalar_one_or_none()
                        entry = _freshness_entry(name, dates_it, today)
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
                if name == _ENTRY_DATASET:
                    entry.update(await _entry_ages(conn, dates_it, today))
                if oldest_wins:
                    slices = await _slices(conn, name, today)
                    if slices is not None:
                        entry["slices"] = slices
                    abandoned = await _abandoned_slices(conn, today, name=name)
                    if abandoned is not None:
                        entry["abandoned_slices"] = abandoned
                if name in _FRESHNESS_SCOPE_ROWS:
                    rows_in_scope = await _scope_rows(conn, name)
                    if rows_in_scope is not None:
                        entry["rows"] = rows_in_scope
                # D249 : on NOTE, on n'APPELLE PAS. Les deux blocs ci-dessous
                # ont besoin de LEUR PROPRE connexion (raison asyncpg, cf. le
                # docstring de `_withdrawn_slices`) — et les demander ICI les
                # ferait prendre une SECONDE connexion pendant qu'on tient
                # celle-ci. Mesuré avant correctif : 2 connexions simultanées
                # par appel. Le pool par défaut tient 5 + 10 ; au-delà de
                # quinze appels anonymes concurrents, chacun garde la sienne et
                # attend la suivante, donc plus personne n'avance. `/health`
                # est exempté de la clé partagée : l'appelant n'a besoin de
                # rien pour déclencher cela.
                if (
                    name in _FRESHNESS_EXPECTED_ROWS
                    and entry["unavailable_reason"] == "no_rows"
                ):
                    a_completer.append((name, "rows_expected"))
                if name in _WITHDRAWN_UPSTREAM_TRACKED:
                    a_completer.append((name, "withdrawn_slices"))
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

    # D249 — LA CONNEXION DE LA BOUCLE EST FERMÉE ICI, et c'est tout l'objet du
    # lot. Chacun de ces appels ouvre la sienne, comme avant ; ce qui change
    # est qu'il n'en tient plus DEUX à la fois. `_with_schedule` mute et rend
    # le même dictionnaire, donc `out[name]` EST l'entrée : la greffe ci-dessous
    # produit exactement le payload d'avant.
    #
    # Hors du `try` ci-dessus, délibérément : les deux fonctions rendent `None`
    # sur erreur et ne lèvent pas, mais si l'une venait à lever, la perte d'un
    # bloc d'OBSERVABILITÉ ne doit pas emporter les huit lignes de fraîcheur.
    for name, bloc in a_completer:
        entry = out.get(name)
        if entry is None:
            continue
        if bloc == "rows_expected":
            entry["rows_expected"] = await _expected_rows(name)
        else:
            withdrawn_block = await _withdrawn_slices(name, today)
            if withdrawn_block is not None:
                entry["withdrawn_slices"] = withdrawn_block
    return out


async def _watchdog(
    *, now: datetime | None = None, job: Job = WATCHDOG
) -> dict[str, Any]:
    """Le dernier passage du surveillant, et celui qu'on attendait. Ne lève jamais.

    `job=WITNESS` rend le même bloc pour son témoin (lot 26-2b).

    **Lot 26-2a** (`docs/phase0/saisie-fraicheur.md` §3). Mesuré le
    2026-11-30 : le service du surveillant sort en 1 chaque matin depuis au
    moins le 25/11, sur sept alertes, et ne laisse aucune trace. Un surveillant
    qui plante (import cassé, base injoignable) affiche le même rouge : rien ne
    distinguait plus « il a parlé » de « il est mort ».

    Bloc À PART de `freshness`, et c'est la condition pour qu'il soit vrai :
    `check_schedules` lit `freshness`, et il s'y jugerait au moment où il n'a
    pas encore écrit la ligne du passage en cours — « passage manqué » sur
    lui-même, chaque matin.

    Même lecture et même rapprochement que les jeux (`_last_scheduler_runs`,
    `_expected_run_observed`) : un second calcul finirait par diverger. Table
    illisible ou base absente ⇒ `last_run` et `expected_run_observed` à `null`,
    jamais un `false` fabriqué.
    """
    now = now or datetime.now(timezone.utc)
    view = dict(scheduled_view(job, now))
    last_runs: dict[str, dict[str, Any]] = {}
    recording_since: datetime | None = None
    if engine is not None:
        try:
            async with engine.connect() as conn:
                last_runs, recording_since = await _last_scheduler_runs(conn)
        except Exception as e:  # noqa: BLE001
            logger.info("health watchdog : base injoignable (%s)", e)
    last_run = last_runs.get(job.dataset)
    view["last_run"] = last_run
    view["expected_run_observed"] = _expected_run_observed(
        view, last_run, recording_since
    )
    return view


async def _yahoo_lines() -> dict[str, Any]:
    """Les lignes que Yahoo ne sert plus, et celles qui viennent de tomber (D236-5).

    Bloc À PART de `freshness`, qui ne dit que l'ÂGE du passage. Un passage
    d'hier peut être parfaitement frais et porter six lignes perdues : l'âge ne
    répond pas à « qu'a-t-on vu ? », et c'est cette question-là qui a manqué en
    décembre 2026, quand la panne a été trouvée par hasard pendant F159.

    **Deux listes, et elles ne disent pas la même chose.**

    - `absent_everywhere` : aucun titre lu ne sert cette ligne, AUJOURD'HUI.
      C'est un ÉTAT, et il dure tant que dure la panne.
    - `disappeared` : elle était servie au passage PRÉCÉDENT. C'est un
      ÉVÉNEMENT, et c'est le seul qui mérite de réveiller quelqu'un —
      `check_schedules` ne sort en 1 que sur lui. Une panne de plusieurs
      semaines laisserait sinon le surveillant rouge chaque matin et noierait
      ses autres alertes, piège déjà payé au lot 26-2a.

    `symbols_read` est servi À CÔTÉ du verdict, et PAR CADRE : le panel est une
    règle (positions et titres suivis), donc il bouge, et « 0 titre sur 11 » ne
    se lit pas comme « 0 titre sur 5 ». Sous le minimum, aucun verdict n'est
    rendu et les lignes comptent dans `not_judged`, jamais dans
    `absent_everywhere`.

    Base absente ou table illisible ⇒ tout à `null`, jamais une liste vide
    fabriquée : « on n'a pas pu lire » n'est pas « rien à signaler ».
    """
    out: dict[str, Any] = {
        "checked_on": None,
        "previous_checked_on": None,
        "symbols_read": None,
        "read_errors": None,
        "lines_watched": None,
        "absent_everywhere": None,
        "disappeared": None,
        "not_judged": None,
        "max_age_days": config.FRESHNESS_MAX_AGE_DAYS["yahoo_line_watch"],
    }
    if engine is None:
        return out
    try:
        async with engine.connect() as conn:
            days = list(
                (
                    await conn.execute(
                        select(YahooLineWatch.checked_on)
                        .distinct()
                        .order_by(YahooLineWatch.checked_on.desc())
                        .limit(2)
                    )
                ).scalars()
            )
            if not days:
                return out
            latest = days[0]
            previous = days[1] if len(days) > 1 else None
            wanted = [d for d in (latest, previous) if d is not None]
            rows = list(
                (
                    await conn.execute(
                        select(YahooLineWatch).where(
                            YahooLineWatch.checked_on.in_(wanted)
                        )
                    )
                ).all()
            )
    except Exception as e:  # noqa: BLE001
        logger.info("health lignes Yahoo : base injoignable (%s)", e)
        return out

    now = [r for r in rows if r.checked_on == latest]
    before = [r for r in rows if previous is not None and r.checked_on == previous]

    def _name(row: Any) -> str:
        return f"{row.statement}/{row.frequency}/{row.label}"

    ordered = sorted(now, key=lambda r: (r.statement, r.frequency, r.label))
    out["checked_on"] = latest.isoformat()
    out["previous_checked_on"] = previous.isoformat() if previous else None
    out["lines_watched"] = len(now)
    out["symbols_read"] = {
        f"{r.statement}/{r.frequency}": r.symbols_read
        for r in sorted(now, key=lambda r: (r.statement, r.frequency))
    }
    try:
        out["read_errors"] = json.loads(now[0].read_errors or "[]") if now else []
    except (TypeError, ValueError):
        out["read_errors"] = []
    out["absent_everywhere"] = [_name(r) for r in ordered if r.absent_everywhere]
    out["not_judged"] = [_name(r) for r in ordered if r.absent_everywhere is None]
    out["disappeared"] = [
        "/".join(key) for key in sorted(yahoo_line_watch.disappeared(before, now))
    ]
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
    sortants vers nos fournisseurs (sept avec la clé EIA, D302), et une sonde anonyme laisse un inconnu
    consommer nos quotas. L'état est public, la sonde ne l'est pas.
    """
    # D249 : l'horloge est lue UNE fois, et elle sert aussi de borne au
    # cache de `freshness`. Deux lectures donneraient deux bornes.
    _maintenant = datetime.now(timezone.utc)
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

    # D249 — CE QUI EST SERVI SANS CLE : l'etat, et les deux booleens d'acces.
    #
    # Arbitre par Daoudi le 2026-12-25. Le rapport d'audit (F20) le demandait ;
    # je m'en etais abstenu parce que cela change ce qu'un lecteur ANONYME
    # recoit, et que sa surveillance pouvait en dependre. Elle n'en depend pas.
    #
    # **La regle est celle de `?deep`, a la ligne au-dessus, et pas une
    # nouvelle.** `configured and not authenticated` : si AUCUNE cle n'est
    # posee sur ce service, tout est servi. C'est la degradation gracieuse que
    # tout ce depot applique — une variable absente desactive un controle, elle
    # ne met jamais l'application par terre — et c'est aussi ce qui laisse un
    # poste de developpement fonctionner sans rien configurer.
    #
    # **Et c'est un meilleur correctif de F20 que le plafond d'une minute** :
    # un anonyme ne declenche plus AUCUNE des trente requetes SQL, au lieu
    # d'en declencher trente une fois par minute. Le plafond reste, parce qu'il
    # protege l'appelant AUTHENTIFIE, qui est celui du front et de l'agent.
    #
    # **Ce qui reste public est exactement ce qui rend la fermeture
    # verifiable** : `access_control`, dont le docstring ci-dessus explique
    # qu'il existe parce que le controle est invisible de l'exterieur. Le
    # restreindre lui aussi aurait supprime le moyen de constater qu'il est en
    # place. Et `/health` nu — le healthcheck de Railway — n'est pas touche.
    if configured and not authenticated:
        return {
            "status": "ok",
            "access_control": {
                "configured": configured,
                "request_authenticated": authenticated,
                # D244 : deux booléens de plus, jamais une valeur. Ils rendent
                # la bascule de l'identifiant propriétaire vérifiable de
                # l'extérieur — c'est ce contrôle-là qui avait pris en défaut
                # l'étape 2 de la clé partagée, où la variable était posée mais
                # le bundle pas déployé.
                "owner_configured": owner_access.configure(),
                "owner_authenticated": owner_access.requete_authentifiee(request),
            },
            # Nomme le reste plutot que de le taire : un payload court sans
            # explication se lit comme un service degrade.
            "restricted": "shared_key_required",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    cache = getattr(request.app.state, "cache", None)
    cache_connected = cache is not None and await cache.ping()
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
        # D302 : l'EIA n'y était pas, et le rapport pétrole est resté muet huit
        # jours sans que rien le signale. Sa clé n'ouvre que l'API v2, qui sert
        # désormais la semaine du rapport pétrole ; le gaz n'en a pas besoin.
        "eia": {"configured": True, "key_present": config.EIA_API_KEY is not None},
    }

    payload: dict[str, Any] = {
        "status": "ok",
        # Deux booléens, jamais la valeur. C'est ce bloc qui rend la
        # fermeture de l'API mesurable de l'extérieur.
        "access_control": {
            "configured": configured,
            "request_authenticated": authenticated,
            # D244 : cf. le bloc du refus anonyme ci-dessus. Servis AUX DEUX
            # endroits, sinon la bascule ne serait observable que par un
            # appelant déjà authentifié — donc pas du tout avant l'étape 3.
            "owner_configured": owner_access.configure(),
            "owner_authenticated": owner_access.requete_authentifiee(request),
        },
        "sources": sources,
        "cache": {"redis_connected": cache_connected},
        "db": {"postgres_connected": pg_connected},
        # Âge des jeux RECONSTRUITS, servi sans `?deep` : il ne coûte aucun
        # appel sortant, seulement quatre `max()` sur notre propre base. C'est
        # la ligne 15 de `AUDIT_DATA.md` §5, et elle n'avait aucune réponse.
        "freshness": await _freshness_borne(_maintenant),
        # Le surveillant de `freshness`, servi à côté et non dedans : cf.
        # `_watchdog`.
        "watchdog": await _watchdog(),
        "watchdog_witness": await _watchdog(job=WITNESS),
        # Ce que la surveillance des lignes Yahoo a VU, à côté de son âge :
        # `freshness` dit si le passage est frais, jamais ce qu'il a trouvé.
        "yahoo_lines": await _yahoo_lines(),
        # D310-1 : appels et échecs par module depuis le démarrage (`since`).
        # Aucun appel sortant, aucune requête SQL. Pas de seuil ici : chaque
        # fusion remet la mémoire à zéro (C4 de D310-0), l'alerte attend D310-2.
        "source_calls": source_calls.REGISTRY.snapshot(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    if deep:
        state = request.app.state
        fmp = getattr(state, "fmp", None)
        yfsvc = getattr(state, "yfinance", None)
        finnhub = getattr(state, "finnhub", None)
        fred = getattr(state, "fred", None)
        twelvedata = getattr(state, "twelvedata", None)

        # D310-3 : chaque sonde SAUTE LA LECTURE de son cache (l'écriture
        # reste). Mesuré par D310-0 : yfinance répondait en 2,5 ms (cache
        # `profile` de 7 jours), l'EIA en 1 ms (Redis) — un Yahoo en panne
        # depuis six jours sortait `ok: true`. Relu en livrant : les sept
        # sondes lisaient un cache, les cinq autres étaient froides ce jour-là.
        checks: dict[str, Any] = {}
        if fmp is not None:
            checks["fmp"] = await _ping(
                "fmp", lambda: fmp.get_quote("AAPL", bypass_cache=True)
            )
        if yfsvc is not None:
            checks["yfinance"] = await _ping(
                "yfinance", lambda: yfsvc.get_info("AAPL", fresh=True)
            )
        if finnhub is not None:
            checks["finnhub"] = await _ping(
                "finnhub", lambda: finnhub.get_quote("AAPL", fresh=True)
            )
        if fred is not None:
            checks["fred"] = await _ping(
                "fred",
                lambda: fred.get_series_latest(
                    FredClient.SERIES["FED_FUNDS_RATE"], fresh=True
                ),
            )
        if twelvedata is not None:
            checks["twelvedata"] = await _ping(
                "twelvedata", lambda: twelvedata.get_quote("AAPL", fresh=True)
            )
        ecb = getattr(state, "ecb", None)
        if ecb is not None:
            # `ECB_MAIN_RATE` = facilité de dépôt (DFR) depuis le 2026-09-16 :
            # la sonde interroge la série que le tableau de bord sert en tête.
            checks["ecb"] = await _ping(
                "ecb", lambda: ecb.get_series_latest("ECB_MAIN_RATE", fresh=True)
            )
        eia = getattr(state, "eia", None)
        if eia is not None and eia.api_v2_enabled:
            # D302 : la série du brut commercial, celle qui date le rapport
            # pétrole servi. Sans clé, pas de sonde : un `ok: false` y dirait
            # une panne là où il manque une configuration, déjà nommée par
            # `sources.eia.key_present`.
            crude = eia_energy.PETROLEUM_METRICS[0]
            checks["eia"] = await _ping(
                "eia", lambda: eia.get_seasonal_history(crude, fresh=True)
            )
        payload["deep_checks"] = checks

    return payload
