# Mesures — les deux tranches de `discovery_metrics.market_snapshot_date`

Décision fondée sur ces mesures :
`docs/discovery-metrics-symmetric-filter.md`.

**Relevé le 2026-10-10**, en **`SELECT` seul**, sur la base de PRODUCTION.
Aucun `INSERT`, `UPDATE`, `DELETE`, `ALTER` ni `CREATE` n'a été émis.

Sonde commitée et rejouable, **mode positionnel** (comme `measure_cvm_bresil.py`
et `measure_devise_dcf.py`, les deux plus gros `measure_*` du dépôt) :

```bash
python -m scripts.measure_discovery_freshness_filter freshness      --out <fichier>
python -m scripts.measure_discovery_freshness_filter runs           --out <fichier>
python -m scripts.measure_discovery_freshness_filter null-semantics --out <fichier>
python -m scripts.measure_discovery_freshness_filter all            --out <fichier>
```

Depuis un worktree, le `.env` n'existe pas : passer `--env` avec le chemin
**explicite** du dépôt principal.

> **Tous les chiffres de ce fichier sont des relevés qui bougent à chaque
> séance.** Un âge, un compte de lignes et une date n'ont rien à faire en dur
> dans un texte servi ; ils sont datés ici, et nulle part ailleurs.

---

## 1. Les trois `max()` et les trois comptes

Date de référence **2026-10-10, en UTC** — celle que `_freshness()` compte.

| périmètre | `max(market_snapshot_date)` | âge (j) | lignes datées | lignes totales |
|---|---|---|---|---|
| toutes — ce que `max()` nu rend | 2026-10-09 | **1** | 7 535 | 7 535 |
| **US (`symbol NOT LIKE '%.SA'`)** | **2026-10-01** | **9** | 6 989 | 6 989 |
| `.SA` (`symbol LIKE '%.SA'`) | 2026-10-09 | 1 | 546 | 546 |

- `symbol` NULL dans `discovery_metrics` : **0**.
- clé primaire de la table : `symbol`, `nullable=False` — le compte ci-dessus
  **ne peut pas** valoir autre chose que zéro, et les deux tranches
  partitionnent donc la table : 6 989 + 546 = **7 535**.
- dernière écriture datée de la tranche US : **2026-10-01**.
- seuil servi : `FRESHNESS_MAX_AGE_DAYS["discovery_metrics_market"]` = **4**.
  Donc `stale` passe de `false` (sur 1) à `true` (sur 9).

**Le piège d'horloge, payé dans cette mesure même.** Le premier passage de la
sonde a rendu **10 jours** au lieu de 9, parce qu'elle lisait `date.today()` :
à 00h14 à Paris on est déjà le 11 alors qu'il est encore le 10 en UTC.
`_freshness()` compte en UTC. La sonde a été corrigée en
`datetime.now(timezone.utc).date()`, et la raison est écrite en commentaire —
c'est le défaut exact qui avait rendu sept tests de `test_source_resilience.py`
faux le 2026-10-04, verts 22 heures sur 24 et jamais rouges en CI.

### Distribution des dates

| date | lignes US | lignes `.SA` |
|---|---|---|
| 2026-10-01 | 6 989 | 0 |
| 2026-10-09 | 0 | 546 |

Deux dates, deux tranches, **aucun recouvrement**. Le job `.SA` réécrit ses 546
lignes à chaque passage, donc la distribution ne garde pas la trace des
passages antérieurs — c'est `scheduler_runs` qui la porte.

## 2. Le journal `scheduler_runs`

### `discovery_market` (cron `0 23 * * 1-5`, dataset `discovery_metrics_market`)

16 exécutions enregistrées depuis le 2026-09-19 : **9 `ok`, 7 `skipped`**.

| démarré (UTC) | issue | raison | âge lu (j) |
|---|---|---|---|
| 2026-10-09 23:02:29 | skipped | `frais : 0 j < 1 j` | 0 |
| 2026-10-08 23:01:17 | skipped | `frais : 0 j < 1 j` | 0 |
| 2026-10-07 23:03:56 | skipped | `frais : 0 j < 1 j` | 0 |
| 2026-10-06 23:00:40 | skipped | `frais : 0 j < 1 j` | 0 |
| 2026-10-05 23:03:56 | skipped | `frais : 0 j < 1 j` | 0 |
| 2026-10-02 23:04:09 | skipped | `frais : 0 j < 1 j` | 0 |
| 2026-10-01 23:01:46 | ok | `périmé : 1 j >= 1 j ; 1 étape(s) exécutée(s)` | 1 |
| 2026-09-30 23:00:36 | ok | `périmé : 1 j >= 1 j` | 1 |
| 2026-09-29 23:04:16 | ok | `périmé : 1 j >= 1 j` | 1 |
| 2026-09-28 23:02:47 | ok | `périmé : 3 j >= 1 j` | 3 |

**Le journal est COMPLET sur la fenêtre, et c'est ce qui rend la lecture
concluante** : 2026-10-03/04 et 2026-10-10/11 sont des week-ends, et le cron
est `1-5`. Les six `skipped` couvrent donc **chaque passage du cron** depuis le
2026-10-02 — la dernière exécution utile est celle du 2026-10-01, et c'est elle
qui a posé la date que la tranche US porte encore.

### `b3_market_cap` (cron `30 21 * * 1-5`, dataset `…_bvmf`)

5 exécutions enregistrées, **toutes `ok`**, du 2026-10-05 au 2026-10-09
(21:30-21:34 UTC, ~8 min chacune).

**Correction au récit initial, et elle est mesurable** : la première écriture
`.SA` qui a gelé le job US n'est **pas** passée par le planificateur. Le job US
lisait déjà un âge de 0 le **2026-10-02** à 23:04, donc une date `2026-10-02`
existait dans la colonne — alors que la première ligne `scheduler_runs` de
`b3_market_cap` est du **2026-10-05**. La tranche `.SA` a donc été écrite une
première fois **à la main** (`python -m scripts.refresh_b3_market_cap`), lors de
l'ingestion du chantier B3, avant que son cron ne soit en service.

C'est un point de méthode plus que de détail : **une ingestion manuelle suffit
à geler définitivement un job planifié.** Le gel ne demande pas un cron
concurrent, juste une écriture dans la colonne partagée.

Pour mémoire, les autres jobs au même relevé : `estimates` 22 exécutions,
`universe` 7, `thirteenf` 2, `b3_universe` 1.

## 3. `~like` contre `not_like` sur un `symbol` NULL

Mesuré sur le moteur **réel** de la production (les valeurs sont produites par
l'expression elle-même, aucune table n'est lue) :

| valeur | `LIKE '%.SA'` | `NOT (… LIKE …)` | `… NOT LIKE …` | rangée d'un côté ? |
|---|---|---|---|---|
| `PETR4.SA` | `true` | `false` | `false` | oui, tranche `.SA` |
| `AAPL` | `false` | `true` | `true` | oui, tranche US |
| `NULL` | `null` | `null` | `null` | **non** |

**Les deux formes sont rigoureusement identiques, NULL compris.** L'hypothèse
de départ — « `~Column.like(...)` et `Column.not_like(...)` ne se comportent pas
pareil sur une valeur `NULL` » — est **refusée par la mesure**, et deux fois :

1. côté SQL, les deux rendent `UNKNOWN` sur un `NULL` ;
2. côté SQLAlchemy, les deux produisent la MÊME expression —
   `str()` rend `discovery_metrics.symbol NOT LIKE :symbol_1` dans les deux cas
   et `ClauseElement.compare()` rend `True`.

Le choix de `not_(_BVMF_SLICE)` n'est donc pas motivé par la sémantique du
`NULL` mais par la non-duplication du littéral.

Le `NULL` n'est de toute façon pas représentable : `symbol` est clé primaire.
Le cas restait à mesurer plutôt qu'à supposer — si la colonne cessait un jour
d'être la clé, cette ligne du tableau dit exactement ce qui se passerait.

## 4. Les deux jobs écrivent des ensembles de lignes DISJOINTS

C'est ce qui valide le suffixe comme discriminant : il partitionne exactement
le long de la frontière des deux jobs.

| mesure | valeur |
|---|---|
| `financial_metrics` — périmètre du job US | **6 989** |
| dont `cik` non nul (le vrai périmètre de `load_scope`) | **6 989** |
| dont symbole en `.SA` | **0** |
| `discovery_metrics` US avec `cik` | 6 989 |
| `discovery_metrics` `.SA` avec `cik` | **0** |
| recouvrement `discovery_metrics .SA` × `financial_metrics` | **0** |

`scripts/refresh_discovery_metrics.load_scope` tire son périmètre de
`financial_metrics` (déposants SEC résolus en CIK). Une ligne `.SA` y est
structurellement impossible, et la mesure le confirme. Le job US ne peut donc
pas réécrire la tranche brésilienne, et réciproquement — après correctif, la
ligne `…_bvmf` garde tout son sens.

**`cik IS NOT NULL` sépare aussi correctement aujourd'hui** (6 989 contre 0) et
a été écarté pour une raison de sens, pas de mesure : il décrit une propriété de
la donnée là où on veut décrire la place de cotation.

## 5. Contrôles sur le code servi, à l'appui des « ce que ça ne fait pas »

| affirmation | contrôle | résultat |
|---|---|---|
| `/health` ne porte aucune constante de version de forme | `grep -n "SHAPE_VERSION\|_VERSION\|version" app/routes/health.py` | **0 ligne** — aucun bump requis ni possible |
| `/health` n'est pas un payload caché | `grep -n "cache" app/routes/health.py` | **3 lignes**, toutes dans le même bloc : `cache` lu sur `app.state`, `enabled` lu, servi en `cache.redis_connected` |
| le seuil n'est pas déplacé | `FRESHNESS_MAX_AGE_DAYS["discovery_metrics_market"]` | **4**, inchangé |
| aucun compteur d'outils MCP touché | `grep -rn "len(noms) ==\|len(tools) ==\|len(names) ==\|len(set(names))" tests/` | **20 lignes / 12 fichiers**, aucune dans le diff |

## 6. Référence de suite de tests

Mesuré sur `main` nu à `0752c6d`, dans un worktree jetable, `-m "not network"` :

| fichier | passés |
|---|---|
| `test_b3_market_cap.py` | 54 (**56** après ce lot : +2 tests) |
| `test_source_resilience.py` | 53 |
| `test_scheduled_refresh.py` | 54 |
| `test_screener_discovery.py` | 60 |
| `test_b3_universe.py` | 40 |
| les cinq ensemble | **263** après ce lot |
| suite complète | **3 362 passés, 181 ignorés, 17 désélectionnés** |

Collecte comparée, même commande, worktree jetable contre branche :

| | collectés | sélectionnés |
|---|---|---|
| `main` nu à `0752c6d` | 3 560 | 3 543 |
| `fix/discovery-metrics-symmetric-filter` | 3 562 | 3 545 |

Delta **exactement +2**, soit les deux tests ajoutés — aucun test perdu, aucun
renommage silencieux.

**Les 2 échecs de `tests/test_governance.py` sont du bruit local antérieur, et
c'est PROUVÉ et non affirmé** :
`test_governance_cache_key_carries_a_shape_version` et
`test_governance_without_proxy_short_circuits_before_any_parse` échouent à
l'identique, **mêmes deux noms**, dans un worktree jetable sur `main` nu à
`0752c6d` (`2 failed, 50 passed`). Ni Redis ni clés sur ce poste.
