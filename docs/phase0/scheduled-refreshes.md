# Phase 0 — ce que coûte chaque refresh, et où il peut tourner

Mesures du 2026-09-18. La décision qu'elles justifient vit dans
`docs/scheduled-refreshes.md`.

---

## 1. Le cron qui existait déjà — il n'est NULLE PART dans le dépôt

C'était la première question, et la réponse change la suite.

**Cherché, et trouvé vide :**

| endroit | résultat |
|---|---|
| `Procfile` | **une seule ligne**, `web: uvicorn app.main:app …`. Aucun process `cron`, `worker` ou `release` |
| `railway.json` | **absent** |
| `railway.toml` | **absent** |
| `nixpacks.toml` | **absent** |
| `Dockerfile` | **absent** |
| `.github/workflows/` | **absent** |
| variables d'environnement (`.env.example`) | aucune variable de planification |
| `grep -rn -i cron docs/ scripts/ app/ README.md Procfile` | que de la prose — aucune configuration |

**Conclusion : le cron de `snapshot_estimates` est configuré dans
l'interface Railway, hors dépôt.** Et ce n'est pas une déduction en creux : la
configuration exacte a été décidée, écrite, puis exécutée par le product owner,
et la trace est dans `docs/phase0/estimates_snapshot_phase0.md` §10.3 —

```
Source            le meme depot GitHub, branche main
Start Command     python -m scripts.snapshot_estimates
Cron Schedule     0 22 * * *
Restart Policy    NEVER   (inopérant, cf. ci-dessous)
```

Le service porte le nom `soothing-beauty` (relevé à l'écran le 07/09/2026, même
document). Il déploie **le même dépôt** que l'API et partage donc les variables
du projet — c'est ce qui lui donne `DATABASE_URL`, `FMP_API_KEY` et `REDIS_URL`
sans second jeu de secrets à tourner.

**Preuve que le cron tourne vraiment**, et elle est indépendante du dashboard :
`/api/v1/health` servi le 2026-09-18 à 15:10 UTC donne
`analyst_estimates_capture.snapshot_date = 2026-09-17`, soit **1 jour d'âge**
sous un seuil de 3. Trois documents du dépôt écrivent encore « cron jamais
confirmé » (`docs/source-resilience.md` §7, `app/routes/health.py`,
`docs/arborescence-sources.md`) : la formulation date d'avant le câblage et
**elle était devenue fausse sans que rien ne la contredise**, parce qu'aucune de
ces phrases ne pouvait être vérifiée par lecture du code. Ce chantier la
corrige et, surtout, il fait en sorte que la question ne se repose plus : la
grille des jobs est **dans le dépôt**, et `/api/v1/health` sert la cadence à
côté de l'âge.

> **Ce que cela coûte, et qu'il faut regarder en face.** Une configuration qui
> vit dans un dashboard est invisible à la revue de code, ne se diffe pas, ne se
> restaure pas avec le dépôt, et disparaît avec le compte. Railway ne lit
> `cronSchedule` depuis un `railway.json` que pour le service auquel ce fichier
> est rattaché — or le service web et le service cron partagent le même dépôt,
> donc le même fichier. **Un `railway.json` unique ne peut pas décrire deux
> services qui ne diffèrent que par leur commande et leur horaire.** D'où la
> forme retenue : ce qui est versionnable est versionné (la grille, les
> cadences, les commandes, dans `app/services/scheduled_refresh.py`), et
> l'interface ne porte plus qu'un pointeur — une commande et une expression cron
> par service.

**Un piège déjà mesuré, à ne pas re-découvrir** : `Restart Policy` est
**inopérant** sur un service à horaire cron. L'écran Railway porte la mention
littérale « *Services with a cron schedule do not have a restart policy* », et
l'API GraphQL sert quand même un `restartPolicyType: ON_FAILURE` résiduel —
**l'écran fait foi, pas l'API**. Conséquence pratique : on ne compte pas sur un
réglage de redémarrage pour borner quoi que ce soit ; ce qui borne, c'est
l'horaire, l'idempotence des scripts, et désormais la garde d'âge.

---

## 2. Coût mesuré de chaque script

Deux origines, toujours distinguées : **(M)** mesuré dans ce chantier le
2026-09-18, **(P0)** mesuré par la Phase 0 du chantier d'origine et cité tel
quel.

| script | durée | réseau | **disque** | mémoire |
|---|---|---|---|---|
| `snapshot_estimates` | quelques dizaines de s (P0) | ~12 appels FMP + 4 yfinance | 0 | négligeable |
| `refresh_discovery_metrics --stage market` | **~8 min** (P0 : 4 min sans requalification, ~9 min dans le passage complet) | 4 appels SEC `frames` + **24 lots yfinance** | **0** | négligeable |
| `refresh_universe` | **72 s (M)** — P0 : 1 min 47 s | 85 CSV GitHub, **~93 Mo** | 0 (lu en flux, rien conservé) | les 85 CSV en DataFrame |
| `refresh_13f` | ~24 s (P0 : 10 s de téléchargement + 14 s de scan) | **2 × ~90 Mo** | ~180 Mo en fichier temporaire, effacés | index ZIP seulement |
| `refresh_bulk_facts` | ~4 min 40 s (P0 : 90 s + 2,9 min + 18 s) | **1,409 Go (M)** | **1,409 Go conservés** | **42,7 Mo de pic Python (M)** |
| `refresh_discovery_metrics --stage bulk` | +4 s sur le parse (P0) | 0 (relit l'archive) | l'archive déjà là | idem |
| `refresh_discovery_metrics --stage classification` | ~4 s (P0) | 60 Mo | seul `sub.txt` décompressé | négligeable |
| `refresh_discovery_metrics --stage insiders` | ~3 s (P0) | 14 Mo | idem | négligeable |
| `set_halal_status` | instantané | **aucun appel réseau** | 0 | négligeable |

### Ce que j'ai mesuré moi-même sur l'archive bulk

Lecture seule de `companyfacts.zip` déjà présent sur le poste, aucune base,
aucun réseau :

```
taille archive             1 409 103 171 octets = 1,409 Go = 1,312 Gio
index central              20 378 entrées lues en 0,08 s
taille décompressée totale 19,30 Go
plus grosse entrée         CIK0001099219.json, 9,2 Mo
pic mémoire Python (tracemalloc) sur un parse de 300 émetteurs   42,7 Mo
```

**Le coût de ce script n'est ni le temps ni la mémoire : c'est le disque.**
42,7 Mo de pic Python confirment que rien n'est jamais chargé en entier — le
flux de téléchargement écrit par blocs de 1 Mio, et `zipfile` ne décompresse que
l'entrée demandée. En revanche l'archive elle-même est **écrite sur le
disque du conteneur**, et elle y reste pendant toute l'ingestion.

> **Mesure non transposable, et je le dis plutôt que de la maquiller** : mon
> parse de 300 émetteurs a pris 42,7 s, ce qui extrapolerait à 48 min sur
> l'archive entière, là où la Phase 0 mesure 2,9 min pour les 6 909 émetteurs du
> périmètre. L'écart est une lecture disque à froid sur un portable Windows, pas
> une régression. La grandeur qui compte ici — 1,409 Go à poser quelque part —
> ne dépend d'aucune des deux machines.

### Le détail qui change la cadence de `--stage market`

`--stage market` sait tourner **sans `--archive`** : `read_known_forms()` relit
en base la qualification faite par un passage antérieur, et seules les lignes
déjà qualifiées obtiennent une capitalisation. C'est exactement ce qui rend le
quotidien possible : **les cours changent tous les jours, la base d'actions
change au rythme des dépôts annuels.** Sans cette séparation, rafraîchir un
cours coûterait 1,4 Go.

---

## 3. Ce que Railway peut porter, et ce qu'il ne peut pas

| job | tient sur Railway ? | ce qui décide |
|---|---|---|
| `estimates` | **oui**, il y est déjà | ~12 appels HTTP, zéro disque |
| `discovery_market` | **oui** | 8 min, 28 appels, **zéro octet sur disque** |
| `universe` | **oui** | 93 Mo lus en flux, rien conservé ; 72 s |
| `thirteenf` | **oui** | 180 Mo en fichier temporaire, effacés à la sortie |
| `quarterly_bulk` | **non tranché — donc non** | **1,409 Go à écrire sur un disque éphémère non mesuré** |

**Pourquoi `quarterly_bulk` reste manuel.** Railway donne à chaque service un
disque éphémère ; sa taille n'est ni lisible depuis le dépôt, ni garantie, ni
la même selon le plan et l'image. Je ne peux pas la mesurer d'ici, et **un job
qui remplit le disque échoue à mi-parcours** — c'est-à-dire après avoir
téléchargé 1,4 Go et pendant qu'il écrit dans `financial_metrics`, une table
peuplée de 6 985 lignes. Le mode de défaillance est le plus coûteux possible
pour le bénéfice le plus faible : **quatre exécutions par an**, que le product
owner lance déjà à la main, sur une machine dont il connaît le disque.

La règle appliquée ici est celle du dépôt, pas une prudence de principe :
*« si un job ne peut pas tourner sur Railway, on le dit franchement et on écrit
la procédure manuelle plutôt qu'un contournement fragile. »* Le contournement
fragile aurait été un volume Railway persistant de 2 Go loué à l'année pour
quatre exécutions, ou un `--limit` qui ingérerait un échantillon en laissant
croire à un jeu complet.

**Comment lever l'inconnue, si on veut un jour l'automatiser** (procédure dans
`docs/scheduled-refreshes.md` §6) : lancer une fois le job sur le service cron
et lire `df -h` dans les journaux. S'il passe, le basculer est un changement
d'une ligne dans la grille (`where="railway"` et un `cron`), plus un service
Railway de plus.

---

## 4. Les quatre étapes de `refresh_discovery_metrics`, et pourquoi elles ne partagent pas une cadence

Reprises de `docs/screener-discovery.md`, parce que c'est cette table qui a
dessiné la grille :

| étape | source | ce qui la fait changer | cadence retenue |
|---|---|---|---|
| `market` | SEC `frames` + yfinance par lots | **une séance de bourse** | chaque séance |
| `bulk` | `companyfacts.zip` | un rapport annuel | trimestrielle |
| `classification` | Financial Statement Data Sets | un changement de code SIC | trimestrielle |
| `insiders` | Insider Transactions Data Sets | un dépôt Form 4 | trimestrielle |

Chaque étape écrit **ses** colonnes et **sa** date de snapshot, et un `COALESCE`
d'upsert conserve ce que l'étape n'écrit pas. C'est cette indépendance qui
autorise un quotidien à 28 appels à côté d'un trimestriel à 1,4 Go, dans la même
table.

---

## 5. La cadence se cale sur la fréquence de CHANGEMENT

Même règle que les TTL de cache, et pour la même raison. Ce qui a été retenu,
jeu par jeu :

| jeu | ce qui le fait changer | cadence | seuil de péremption |
|---|---|---|---|
| `discovery_metrics_market` | chaque séance US | `0 23 * * 1-5` | **4 j** (nouveau) |
| `analyst_estimates_capture` | chaque jour, week-ends compris | `0 22 * * *` | 3 j |
| `universe` | introductions et radiations | `0 1 1 1,4,7,10 *` | **100 j** (90 avant) |
| `thirteenf_breadth` | **une publication SEC**, 70 j après la clôture | `0 2 12 3,6,9,12 *` | 165 j |
| `financial_metrics` | la saison des 10-K / 10-Q | manuel, ~65 j après clôture | 120 j |

### Les deux seuils que ce chantier a bougés, et pourquoi

**`universe` : 90 → 100 jours.** Le seuil de 90 avait été posé pour un refresh
**manuel sans cadence** — il disait « au-delà d'un trimestre, la liste n'est plus
la bonne », ce qui était juste. Il devient faux à la seconde où un cron
trimestriel l'alimente : **un trimestre calendaire dure jusqu'à 92 jours**
(1er juillet → 1er octobre), donc le jeu aurait été annoncé périmé la veille de
chaque exécution parfaitement normale, quatre fois par an. 92 + 8 jours pour
rattraper une exécution manquée = 100.

C'est la règle générale que ce chantier ajoute, et elle n'était écrite nulle
part :

```
min_interval_days (le planificateur)  <  cadence du cron  <  max_age_days (l'alerte)
```

L'inversion de l'un ou l'autre **ne casse rien de visible** : trop de garde et le
job refuse toujours de travailler, trop peu de seuil et l'alerte crie entre deux
exécutions normales. Dans les deux cas la suite reste verte et la production
ment. `tests/test_scheduled_refresh.py` le verrouille pour chaque job planifié,
en dérivant les intervalles réels de l'expression cron.

**`discovery_metrics_market` : 4 jours, et le jeu entre au bloc `freshness`.**
Il n'y était pas. Le chantier découverte a livré la donnée la plus périssable du
dépôt — cours, capitalisations, rendements — **sans que son âge soit lisible
nulle part**, et ce chantier-ci allait lui donner la cadence la plus rapide.
Planifier un jeu dont personne ne peut lire l'âge, c'est fabriquer exactement la
panne silencieuse qu'on prétend éviter. 4 jours = le pont du week-end
(vendredi 23:00 → lundi 23:00, 3 jours) plus une exécution manquée rattrapée le
lendemain.

Les trois autres dates de `discovery_metrics` (`bulk`, `classification`,
`insiders`) **ne sont pas ajoutées** : elles suivent la cadence trimestrielle de
`financial_metrics`, écrite par le même job, et les servir séparément donnerait
trois fois la même information.

---

## 6. Une subtilité mesurée sur `universe` : sa date n'est pas celle du run

Constaté en exécutant la chaîne complète sur une base SQLite jetable : après un
`refresh_universe` **réussi**, le jeu affiche un âge de **5 jours**, pas 0.

Ce n'est pas un défaut. `universe.snapshot_date` porte la date du **commit
FinanceDatabase** ingéré (`snapshot_date_source = "github_commit"`), et retombe
sur la date d'exécution seulement si le commit n'a pas pu être lu. La colonne
mesure donc l'âge de **la donnée**, pas celui de notre travail — ce qui est le
bon choix, et il faut le savoir avant de régler une garde :

- la garde du planificateur (60 j) et le seuil d'alerte (100 j) ont tous deux
  assez de marge pour absorber un décalage amont de quelques jours ;
- **si FinanceDatabase cessait de publier pendant plus de 100 jours, l'alerte
  s'allumerait alors même que notre cron tourne parfaitement.** C'est le
  comportement voulu : la donnée servie serait réellement vieille, et c'est ce
  que le bloc `freshness` promet de dire. Le sous-bloc `schedule` sert
  précisément à lever l'ambiguïté — `last_run.outcome = "ok"` à côté d'un
  `stale: true` désigne l'amont, pas nous.

---

## 7. Vérification de bout en bout, hors production

Chaîne complète rejouée sur une base SQLite jetable (`DATABASE_URL` pointée sur
un fichier du scratchpad, jamais la base de production) :

```
run 1  JOB universe | FAIT      | jeu absent ou table vide | 1 étape(s) | 72 s
run 2  JOB universe | RIEN FAIT | frais : 5 j < 60 j       | code 0
```

Et les deux lignes écrites dans `scheduler_runs` :

```
('universe','universe','ok',     'jeu absent ou table vide ; 1 étape(s) exécutée(s)', 0, None, 71.6)
('universe','universe','skipped','frais : 5 j < 60 j',                                0, 5,     0.1)
```

112 688 lignes ingérées au premier passage, zéro au second. **La seconde
exécution a coûté 0,1 s et une requête.**

Le verrou consultatif a journalisé son absence sur SQLite plutôt que de la
taire : *« verrou consultatif indisponible sur sqlite : la garde d'âge reste la
seule protection (les refresh sont idempotents) »*.

---

## 8. Ce que ce chantier n'a PAS mesuré

- **La taille réelle du disque éphémère d'un service cron Railway.** C'est la
  seule inconnue qui décide d'un job (`quarterly_bulk`), et elle n'est pas
  lisible depuis le dépôt. Procédure pour la lever : §6 de
  `docs/scheduled-refreshes.md`.
- **Le comportement de Railway si une occurrence de cron démarre pendant que la
  précédente tourne encore.** La question était déjà ouverte dans
  `docs/phase0/estimates_snapshot_phase0.md` §10.3 et elle le reste. Le verrou
  consultatif la neutralise côté application — la seconde occurrence sort en 0
  sans rien lancer — mais on ne sait toujours pas si la plateforme la lance.
- **Le coût réel de `--stage market` en production** : les ~8 minutes viennent
  de la Phase 0 découverte, sur 24 lots yfinance. Le job écrit en base, donc il
  n'a pas été rejoué ici (consigne de lecture seule sur la base de production).
- **Aucun outil MCP ajouté**, aucun compteur épinglé touché, aucune version de
  forme de cache bumpée : rien de ce chantier ne passe par un payload caché.
