# Deux jeux sur une colonne de date doivent TOUS DEUX porter un filtre — décision

> `CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
> la décision.** Les mesures qui la fondent vivent dans
> `docs/phase0/discovery-metrics-symmetric-filter.md` ; la règle exécutable dans
> `app/routes/health.py` (`_FRESHNESS_FILTERS`) et
> `scripts/scheduled_refresh.py` (`_SNAPSHOT_FILTERS`).

**Date** : 2026-10-10. **Branche** : `fix/discovery-metrics-symmetric-filter`.
**Base** : `main` à `0752c6d`.
**Périmètre** : `app/routes/health.py`, `scripts/scheduled_refresh.py`,
`tests/test_b3_market_cap.py`, `tests/test_source_resilience.py`,
`scripts/measure_discovery_freshness_filter.py` (sonde commitée).

---

## 1. La règle, et c'est elle qui compte au-delà de ce correctif

> **Deux jeux qui partagent une colonne de date doivent TOUS DEUX porter un
> filtre. Sinon celui qui écrit le plus souvent date celui qui écrit le moins
> souvent, et la garde d'âge devient inerte sans rien casser.**

Trois propriétés de cette classe de panne, dans l'ordre où elles coûtent :

1. **Elle est MUETTE.** Aucune exception, aucun code de sortie non nul, aucun
   test rouge. Le job sort en `0` avec `skipped`, ce qui est son comportement
   normal et documenté — « rien à faire » sort en 0 délibérément.
2. **Elle est PERMANENTE.** Le jeu masquant est réécrit à chaque passage, donc
   la date lue est perpétuellement fraîche. Ce n'est pas un retard qui se
   rattrape au tour suivant : c'est un job qui ne travaillera **plus jamais**.
3. **Elle se CONFIRME elle-même.** `/health` et le planificateur lisent deux
   registres distincts mais posent la même requête fausse. Le lecteur qui
   surveille et l'écrivain qui décide s'accordent, donc l'observabilité valide
   la panne au lieu de la signaler.

**Laquelle des deux moitiés masque l'autre ne dépend pas de l'ordre d'arrivée
des chantiers, mais de la CADENCE d'écriture.** C'est l'erreur de raisonnement
qui a laissé passer le défaut : la doctrine existante décrivait un jeu ancien
et un jeu neuf qui vient se tailler une tranche dedans, et concluait que seul
le neuf avait besoin d'un filtre. Les deux écrivaient à chaque séance.

## 2. Le défaut, mesuré en production

`/api/v1/health` servait `discovery_metrics_market` à **1 jour d'âge,
`stale: false`**, pour un seuil de 4. La tranche qu'il devrait dater — les
**6 989 lignes US** — était au **2026-10-01, soit 9 jours**.

| périmètre | `max(market_snapshot_date)` | âge (UTC) | lignes |
|---|---|---|---|
| toutes — ce que `/health` servait | 2026-10-09 | 1 | 7 535 |
| **US (`symbol NOT LIKE '%.SA'`)** — ce qu'il devrait servir | **2026-10-01** | **9** | **6 989** |
| `.SA` | 2026-10-09 | 1 | 546 |

Le mécanisme, lu dans `scheduler_runs` : `b3_market_cap` (`30 21 * * 1-5`)
écrit `market_snapshot_date = aujourd'hui` sur les 546 lignes `.SA` ; **90
minutes plus tard** `discovery_market` (`0 23 * * 1-5`) appelle
`read_snapshot_date("discovery_metrics_market")`, qui lisait le `max()` **NON
FILTRÉ** de la MÊME colonne, y trouvait la date du jour, et sautait. Journal
réel : `skipped | frais : 0 j < 1 j` à **chacun des six jours ouvrés** du
2026-10-02 au 2026-10-09.

Ce qui ne se rafraîchissait plus pour les 6 989 émetteurs US : cours,
capitalisations, rendements du dividende, et par la même table Piotroski,
Altman, ROIC, codes SIC et achats d'initiés.

**La cause était l'absence de la clé `"discovery_metrics_market"` dans les DEUX
registres de filtres**, qui étaient donc en phase et faux ensemble.

## 3. Le correctif

Une entrée par registre, et le discriminant est le **suffixe de cotation
`.SA`**, complément exact de celui de la tranche BVMF :

```python
_BVMF_SLICE = DiscoveryMetrics.symbol.like("%.SA")

"discovery_metrics_market_bvmf": _BVMF_SLICE,
"discovery_metrics_market":      not_(_BVMF_SLICE),
```

**Le littéral est écrit UNE FOIS par module et le complément réutilise
l'expression.** Un second `"%.SA"` à côté du premier serait un second endroit à
tenir en phase, c'est-à-dire la forme même du défaut qu'on referme : deux
moitiés d'un partage dont une seule bouge.

**`not_(_BVMF_SLICE)` plutôt que `symbol.not_like("%.SA")`, et le motif n'est
PAS sémantique.** Mesuré sur le moteur réel de la production :
`NOT (NULL LIKE '%.SA')` et `NULL NOT LIKE '%.SA'` rendent tous deux `NULL`, et
SQLAlchemy compile les deux formes à l'identique
(`.compare()` → `True`). Les deux sont donc rigoureusement interchangeables ;
le choix est structurel — la négation de l'expression du jumeau ne peut pas se
désynchroniser de lui.

### La partition est TOTALE, et c'est une contrainte de schéma

Un `LIKE` sur une valeur `NULL` vaut `UNKNOWN`, donc une ligne sans symbole
tomberait hors des deux tranches et ne serait datée par personne. Elle ne peut
pas exister : **`symbol` est la clé PRIMAIRE de `discovery_metrics`**, donc
`nullable=False` par contrainte. Mesuré en complément : **0 `symbol` NULL**, et
6 989 + 546 = 7 535 — les deux tranches se recomposent exactement.

### Pourquoi le suffixe ici, alors que `universe` utilise `provenance`

Les deux registres portent deux discriminants différents pour deux paires de
jeux, et **les deux choix sont justes pour des raisons opposées** :

| paire | discriminant | pourquoi l'autre serait faux |
|---|---|---|
| `universe` / `universe_b3_listed` | colonne `provenance` | `universe` porte déjà **1 453 lignes `.SA`** venues de FinanceDatabase, dont 659 BDR : un filtre par suffixe daterait la tranche B3 avec l'âge de l'amont |
| `discovery_metrics_market` / `…_bvmf` | **suffixe `.SA`** | `discovery_metrics` n'a **pas** de colonne de provenance, et sa tranche US vient de `financial_metrics` (table de déposants SEC) où le suffixe `.SA` est structurellement impossible — mesuré : **0 ligne** |

Le suffixe partitionne ici exactement le long de la frontière des deux jobs.
Mesuré : le périmètre du job US est de **6 989 lignes, dont 0 `.SA`**, et le
recouvrement entre les lignes `.SA` de `discovery_metrics` et
`financial_metrics` est de **0**. Les deux jobs écrivent des ensembles de
lignes **disjoints**.

**`cik IS NOT NULL` a été envisagé et écarté** : il sépare correctement
aujourd'hui (6 989 lignes US avec CIK, 0 ligne `.SA` avec CIK) mais il décrirait
une propriété de la DONNÉE là où on veut décrire la PLACE de cotation — le jour
où une ligne B3 recevrait un CIK, elle changerait de tranche sans que personne
l'ait décidé.

## 4. Ce qui garde le correctif, et ce qui garde la CLASSE de défaut

Le correctif tient en deux lignes ; ce qui compte est la garde.

**La garde structurelle existait déjà et était trop faible d'exactement un.**
`tests/test_source_resilience.py::test_the_freshness_block_covers_the_rebuilt_datasets_and_only_those`
groupait déjà les jeux par colonne partagée et exigeait un filtre — mais avec
`len(sans_filtre) <= 1`, qui tolérait précisément le jeu non filtré. Elle est
resserrée à `sans_filtre == []` et **étendue au second registre**, qu'elle
ignorait.

Elle reste **dérivée des registres, sans aucune liste de noms à maintenir** :
vérifié par mutation, l'ajout d'un troisième jeu sur une colonne déjà partagée
la fait rougir toute seule.

| garde | fichier | ce qu'elle attrape |
|---|---|---|
| complétude des filtres par colonne partagée, **dans les deux registres** | `test_source_resilience.py` | la CLASSE : tout futur jeu qui partage une colonne de date |
| les deux clés présentes, filtres **disjoints et complémentaires** | `test_b3_market_cap.py` | la paire `discovery_metrics`, au niveau du registre |
| `/health` sur moteur réel, **US vieille / `.SA` du jour** | `test_b3_market_cap.py` | la REQUÊTE, dans le sens de la production |
| `/health` sur moteur réel, **`.SA` vieille / US du jour** | `test_b3_market_cap.py` | la REQUÊTE, dans l'autre sens (test préexistant, conservé) |
| `read_snapshot_date` + `decide` ⇒ `run` et non `skip` | `test_b3_market_cap.py` | la moitié PLANIFICATEUR, celle qui débloque le rafraîchissement |

**Les deux tests sur moteur réel sont une PAIRE, et c'est la paire qui dit que
le filtre marche.** Le sens brésilien existait seul depuis le chantier B3 :
c'est exactement pour cela que l'autre sens n'a pas été vu.

**L'égalité `set(_FRESHNESS_FILTERS) == set(_SNAPSHOT_FILTERS)` ne suffisait
pas et ne suffira jamais.** Elle vérifie que les deux registres sont en PHASE,
pas qu'ils sont COMPLETS ; les deux ont vécu faux de la même façon, donc en
phase, et elle passait sans rien attraper. Deux lecteurs faux de la même façon
se confirment l'un l'autre.

**Le commentaire qui empêche la réécriture est conservé dans le test inversé.**
L'ancienne assertion `us not in _FRESHNESS_FILTERS` avait l'air juste parce que
son docstring ne raisonnait **que dans un sens**. Cette raison est écrite dans
le test, pas effacée — même règle que l'inversion du contrôle du `%` en front
#67.

## 5. Ce que ce correctif NE fait pas

- **Aucun bump de version de forme, et aucun n'est possible.** Vérifié :
  `app/routes/health.py` ne porte **aucune** constante de version, et son
  payload n'est pas caché — il ne lit `cache.enabled` que pour le rapporter
  dans `cache.redis_connected`. Tout y est calculé à la requête.
- **Aucun compteur d'outils MCP touché.** Cette PR n'ajoute aucun outil.
- **Aucun seuil déplacé.** `FRESHNESS_MAX_AGE_DAYS["discovery_metrics_market"]`
  reste à 4. Le défaut n'était pas un seuil mal réglé, c'était un seuil comparé
  à la mauvaise mesure.
- **Aucun chiffre en dur dans un texte servi.** Le payload de `/health` est
  propre sur ce point et le reste : tout y est calculé à la requête, le seul
  littéral étant `criterion`, qui est une définition et non un relevé. Les âges,
  comptes et dates de ce document sont des relevés datés, ils vivent ici et dans
  `docs/phase0/`.
- **Aucune écriture en base.** La mesure est en `SELECT` seul, et la sonde
  commitée l'est aussi.

## 6. La conséquence, assumée : `/health` va rougir, et c'est un rouge VRAI

Après déploiement, `/health` sert `discovery_metrics_market` à
`stale: true` (âge réel 9 jours et croissant, pour un seuil de 4). Le
`cron-watchdog` (`0 6 * * *`) lit ce champ, émet
`discovery_metrics_market | JEU PÉRIMÉ | âge N j >= seuil 4 j` et sort en code
`1` : le service Railway passe au **ROUGE**.

**C'est voulu, et c'est un rouge qu'une cadence ÉTEINT** — contrairement à
l'alerte perpétuelle que `abandoned_slices` existe pour éviter. Fondé sur
`decide`, le premier passage de `discovery_market` après déploiement :

1. `read_snapshot_date` rend désormais le `max()` des **seules** lignes US,
   soit `2026-10-01` ;
2. `decide` compare l'âge (≥ 9) à `min_interval_days = 1` et rend
   **`run`**, raison `périmé : N j >= 1 j` — là où il rendait
   `skip`, raison `frais : 0 j < 1 j` ;
3. l'étape `scripts.refresh_discovery_metrics --stage market` travaille (~6 min
   mesurées) et réécrit `market_snapshot_date = aujourd'hui` sur les 6 989
   lignes US ;
4. `/health` sert ensuite `age_days: 0`, `stale: false`, et le watchdog du
   lendemain matin repasse au vert.

Le cron étant `0 23 * * 1-5`, le nombre de matinées rouges dépend du jour de
déploiement : déployé un samedi, le watchdog est rouge le dimanche et le lundi
matin, et vert à partir du mardi — la première exécution ayant lieu le lundi à
23:00 UTC. **Le rouge dure donc entre un et trois matins, puis s'éteint tout
seul.** Aucune intervention manuelle n'est nécessaire ; `--force` n'est pas
requis, la garde d'âge suffit désormais.
