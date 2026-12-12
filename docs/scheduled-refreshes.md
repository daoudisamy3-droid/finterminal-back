# Refresh planifiés — un point d'entrée, cinq cadences, et l'âge lisible

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Les mesures qui la justifient vivent dans
> `docs/phase0/scheduled-refreshes.md`.

**Décision** : tout jeu reconstruit par un script passe désormais par
`python -m scripts.scheduled_refresh --job <nom>`, qui lit l'âge du jeu avant de
travailler ; quatre jobs tournent sur un service cron Railway, un reste manuel
parce qu'il télécharge 1,4 Go ; et `/api/v1/health` sert la cadence à côté de
l'âge.

---

## 1. Le problème que ça règle

Six scripts d'ingestion, tous bons — idempotents, validant avant d'écrire,
rendant un code de sortie discipliné — et **aucun qui sache s'il est utile de le
lancer**. Un seul était planifié (`snapshot_estimates`), et sa configuration
vivait entièrement dans le dashboard Railway, invisible à toute revue de code :
trois fichiers du dépôt écrivaient encore « cron jamais confirmé » alors qu'il
tournait tous les soirs depuis deux semaines.

Trois défaillances silencieuses, et les trois se ressemblent de l'extérieur :

1. **Un cron qui échoue tous les jours ressemble à un cron qui marche.** Le jeu
   vieillit, l'alerte de péremption s'allume des semaines plus tard, et rien ne
   dit que la cause est une exécution qui a essayé et raté.
2. **Un jeu sans cadence ressemble à un jeu en retard.** `age_days: 3` sur un
   jeu quotidien, c'est un week-end qui vient de passer ou un cron mort depuis
   mardi ; l'âge seul ne le dira jamais.
3. **Un jeu planifié dont l'âge n'est lisible nulle part est une panne qui
   attend.** C'était le cas de `discovery_metrics_market`, le jeu le plus
   périssable du dépôt.

---

## 2. Un point d'entrée, et ce qu'il ajoute aux scripts

```bash
python -m scripts.scheduled_refresh --list                    # la grille
python -m scripts.scheduled_refresh --job discovery_market    # un tour
python -m scripts.scheduled_refresh --job thirteenf --dry-run # décide, ne fait rien
python -m scripts.scheduled_refresh --job universe --force    # passe outre la garde
```

Il n'a pas réécrit une ligne d'ingestion. Il ajoute **quatre choses qu'aucun
script ne peut savoir seul**, une fois pour tous :

### a. Il lit l'âge AVANT de travailler

Un `SELECT max(snapshot_date)` sur la table du jeu, puis la décision. Deux
propriétés en découlent, et ce sont elles qui remplacent une file de
rattrapage :

- **une exécution ratée se rattrape toute seule au tour suivant** — le jeu est
  encore vieux, donc le job travaille ;
- **une exécution en double ne coûte presque rien** — le jeu est frais, le job
  sort en disant pourquoi. Mesuré : **0,1 s**, contre 72 s pour le travail réel.

### b. Il respecte la règle de publication de la source

Le 13F n'est pas un jeu qu'on rafraîchit : c'est un jeu que la SEC **publie**,
`DATASET_PUBLICATION_LAG_DAYS = 70` jours après la clôture du trimestre.
Déclenché entre deux publications, un cron retéléchargerait 180 Mo pour
réécrire les mêmes lignes. La garde compare le dernier trimestre publié
(`latest_available_quarter`) au dernier trimestre déjà en base
(`max(thirteenf_breadth.period)`) et sort si rien n'a bougé. **La règle vivait
déjà dans le code ; elle n'avait simplement jamais servi à décider.**

### c. Il journalise une ligne, et il la garde

```
JOB discovery_market | RIEN FAIT | frais : 0 j < 1 j | jeu discovery_metrics_market | prochaine fenêtre 0 23 * * 1-5
JOB universe         | FAIT      | jeu absent ou table vide | 1 étape(s) exécutée(s) | 72 s
JOB thirteenf        | ÉCHEC     | périmé : 95 j >= 60 j | étape 1/1 en échec (code 1) | 12 s
```

La même ligne va dans `scheduler_runs`, parce que **le code de sortie part dans
des journaux que personne n'ouvre sans raison de les ouvrir**, et que c'est
justement quand il n'y a pas de raison apparente qu'il faut le voir.

`outcome` distingue quatre issues, et les confondre effacerait la seule donnée
qui dit si la cadence est bien calée : `ok`, `skipped`, `locked`, `failed`. Un
job toujours `skipped` tourne trop souvent ; un job toujours `ok` tourne
peut-être trop peu.

### d. Il sort en code non nul quand le travail a échoué

| code | sens |
|---|---|
| **0** | travail fait, OU rien à faire (frais, rien de publié, verrou tenu) |
| **1** | une étape a échoué |
| **2** | usage invalide (job inconnu) — ou relayé depuis un script qui refuse sa configuration |
| **3** | base indisponible : on ne peut même pas lire l'âge |

**« Rien à faire » sort en 0, délibérément.** Un `skip` n'est pas une panne ;
le faire sortir en non nul apprendrait à ignorer les alertes du cron, ce qui
coûterait exactement la panne qu'on cherche à voir. Et **le code d'une étape est
relayé tel quel, jamais aplati en 1** : les scripts d'ingestion distinguent déjà
2 (refus de configuration) de 1 (le reste).

---

## 3. Les cadences, et la justification de chacune

La cadence se cale sur la **fréquence de CHANGEMENT**, jamais sur celle de
publication ni sur une habitude. C'est la même règle que les TTL de cache.

| job | jeu | cadence (UTC) | pourquoi celle-là | où |
|---|---|---|---|---|
| `estimates` | `analyst_estimates_capture` | `0 22 * * *` | un consensus bouge d'un jour à l'autre, et la série porte un point par jour, week-ends compris — un trou y signifie une journée perdue | Railway |
| `discovery_market` | `discovery_metrics_market` | `0 23 * * 1-5` | **cours et capitalisations : le jeu le plus périssable du dépôt**, il change à chaque séance | Railway |
| `universe` | `universe` | `0 1 1 1,4,7,10 *` | la liste des cotées bouge lentement, mais un trimestre d'introductions et de radiations rend `/peers` et le screener faux | Railway |
| `thirteenf` | `thirteenf_breadth` | `0 2 12 3,6,9,12 *` | il n'y a **rien à chercher** entre deux publications SEC | Railway |
| `quarterly_bulk` | `financial_metrics` | **manuelle**, ~65 j après chaque clôture | la saison des 10-K et 10-Q | **poste** |
| `b3_universe` | `universe_b3_listed` | `0 2 1 * *` | les nouvelles cotations brésiliennes se comptent par unités chaque mois ; 134 appels et ~63 s ne justifient pas plus rare, et un trimestre laisserait une introduction invisible 90 jours | Railway |
| `fund_valuation` | `fund_valuation` | `30 23 * * 1-5` | la seule donnée du dépôt qu'on ne peut PAS reconstruire : la clôture servie demain pour aujourd'hui n'est plus celle qu'on aurait lue ce soir | Railway |
| `exclusions` | `exclusions` | `0 4 * * 6` | sept listes publiées dont trois bougent par mois ; l'empreinte SHA-256 décide de l'écriture, donc la cadence ne coûte qu'un téléchargement | Railway |
| `fails_to_deliver` | `fails_to_deliver` | `0 5 * * 3` | deux fichiers SEC par mois, sans date garantie : une semaine de retard au plus ; rien de neuf = une page lue. Second pas, `refresh_13f --if-new` (D151) : le 13F paraît parfois après le 12 | Railway |
| `proxy_contests` | `proxy_contests` | `0 5 * * 4` | une course dure des semaines entre le premier dépôt et l'assemblée : une semaine de retard au plus ; seul un dépôt jamais vu coûte un en-tête | Railway |
| `foreign_reports` | `foreign_reports` | `0 5 * * 2` | un 6-K reprend un communiqué déjà publié sur la place d'origine : une semaine de retard au plus ; seul un 6-K jamais vu coûte une page d'index | Railway |

**`universe` REFUSE d'écrire tant que `universe.isin` n'existe pas en base**,
depuis le lot 2 bis de la liste d'exclusion (2026-11-01). Le job sort en code 2
avec le DDL dans ses logs — `ALTER TABLE universe ADD COLUMN isin varchar;` —
et n'insère aucune ligne : `create_all` n'ajoute jamais une colonne à une table
peuplée (`docs/no-nominal-ddl.md`), et c'est la troisième colonne de cette table
dans ce cas après `provenance` et `upstream_confirmed_at`. Prochaine exécution
automatique : **2027-01-01 01:00 UTC**, donc le DDL n'est pas urgent — mais sans
lui `isin_exact` ne rapproche rien.

**`b3_universe` et `universe` écrivent dans la MÊME table, et c'est le piège de
ce tableau.** Les deux jeux sont datés séparément — `universe` sur
`provenance='financedatabase'`, `universe_b3_listed` sur `'b3_listed'` — dans
`_SNAPSHOT_FILTERS` **et** dans `_FRESHNESS_FILTERS`. Sans le filtre sur le jeu
**amont**, `read_snapshot_date` lirait `max(snapshot_date)` toutes provenances
confondues : l'ingestion B3 du mois rendrait l'univers FinanceDatabase
perpétuellement « frais » (jamais plus de 31 jours pour une garde de 60) et le
job trimestriel ne travaillerait **plus jamais**, sans que rien ne casse ni ne
crie. Un test rejoue le scénario sur un moteur réel.

### Les heures, et pourquoi elles ne se croisent pas

- **22:00 `estimates`** — inchangé, et son arbitrage tient toujours : après la
  clôture US dans les deux régimes d'heure d'été, après la clôture XETRA, et
  2 h avant minuit UTC pour qu'un run lent ne date pas sa capture du lendemain.
- **23:00 `discovery_market`** — une heure après, sur le même conteneur. Le job
  d'estimations dure quelques dizaines de secondes, celui-ci huit minutes :
  **ils ne peuvent pas se croiser**, et même s'ils le faisaient, le verrou est
  par job.
- **Lundi à vendredi, et pas tous les jours** — à 23:00 UTC on est encore le
  même jour à New York (18:00 ou 19:00 ET) : chaque exécution suit donc la
  séance du jour. Un passage le samedi retéléchargerait les clôtures du
  vendredi, pour 8 minutes et 24 lots yfinance.
- **01:00 et 02:00 pour les trimestriels** — aucune contrainte de marché, donc
  l'heure sert uniquement à ne croiser aucun autre job.
- **Le 12 pour le 13F, et pas le 1er** — 31/12 + 70 = 11 mars, 31/03 + 70 =
  9 juin, 30/06 + 70 = 8 septembre, 30/09 + 70 = 9 décembre. Le 12 passe après
  les quatre, sans marge inutile. Un test le vérifie en rejouant la règle du
  code plutôt qu'en recopiant ces dates.

### Le seuil d'alerte doit être plus long que la cadence

```
min_interval_days (le planificateur)  <  cadence du cron  <  max_age_days (l'alerte)
```

Deux seuils, deux questions : « est-ce assez vieux pour valoir le travail ? » et
« est-ce assez vieux pour s'inquiéter ? ». Les confondre casse l'un des deux, et
**l'inversion ne casse rien de visible** — le job devient inerte, ou l'alerte
devient bruyante, et la suite reste verte.

C'est ce qui a fait bouger **`universe` de 90 à 100 jours** : un trimestre
calendaire dure jusqu'à 92 jours, donc le seuil de 90 aurait annoncé le jeu
périmé la veille de chaque exécution normale, quatre fois par an. Et une alerte
qui se déclenche quatre fois par an sans qu'il y ait rien à faire apprend à ne
plus la lire.

`tests/test_scheduled_refresh.py` dérive les intervalles réels de chaque
expression cron et vérifie l'ordre pour tous les jobs planifiés.

---

## 4. Où tourne quoi, et pourquoi rien ne tourne dans le processus web

**Le processus web peut réchauffer un cache ; il n'écrit jamais un jeu.**

Le précédent existe et il est bon : `app/services/macro_prewarm.py` vit dans le
`lifespan`, avec ses quatre gardes. Mais il réchauffe un cache — il ne produit
rien, son échec ne dégrade rien, et un redémarrage au milieu ne laisse aucune
trace. Une ingestion est l'inverse sur les trois points :

1. **elle écrit**, dans des tables peuplées ;
2. **elle dure** — 8 minutes pour le plus court, et Railway tue le conteneur à
   chaque déploiement : un job de 8 minutes serait interrompu à mi-parcours
   chaque fois qu'on pousse sur `main` ;
3. **elle concurrence les requêtes** du seul process qui doit répondre.

Un service cron est jetable par construction : il naît pour le job, il meurt
avec lui, et son interruption n'a aucun spectateur. **Rien de ce chantier ne
touche le `lifespan`, rien ne retarde le démarrage, rien ne peut faire échouer
le healthcheck.**

### `quarterly_bulk` reste manuel, et c'est dit franchement

Il télécharge **1,409 Go** et les écrit sur le disque du conteneur (19,30 Go de
contenu lu à la volée derrière). Railway donne à chaque service un disque
éphémère dont la taille n'est ni lisible depuis le dépôt, ni garantie. **Un job
qui remplit le disque échoue à mi-parcours** — après 1,4 Go téléchargés, pendant
qu'il écrit dans une table de 6 985 lignes. Pour quatre exécutions par an que le
product owner lance déjà à la main, sur une machine dont il connaît le disque,
le calcul est vite fait.

**Procédure manuelle, quatre fois par an, ~65 jours après chaque clôture
trimestrielle** (soit début mars, juin, septembre, décembre) :

```bash
cd /chemin/vers/finterminal-back
python -m scripts.scheduled_refresh --job quarterly_bulk
```

Une seule commande : elle lit l'âge, refuse si le jeu a moins de 60 jours, puis
enchaîne les quatre étapes dans l'ordre, en partageant **une seule** archive
(`--keep-zip`, sinon ce seraient 5,6 Go pour le même résultat). Compter ~20 min
et 2 Go de libre. Pour la lancer quand même sur un jeu frais : `--force`.

Le contournement qu'on n'a pas fait : louer un volume Railway persistant de 2 Go
à l'année pour quatre exécutions, ou passer `--limit` et ingérer un échantillon
en laissant croire à un jeu complet.

---

## 5. Garde-fous

| risque | parade |
|---|---|
| deux exécutions simultanées | **verrou consultatif Postgres** (`pg_try_advisory_lock`), une clé figée par job. La seconde sort en 0 sans rien lancer |
| un verrou orphelin | le verrou est attaché à la **session** : il tombe tout seul si le process meurt, est tué ou se déconnecte. Une table de verrous aurait le défaut inverse — un conteneur tué laisse une ligne « en cours » que plus rien n'efface |
| clé ou variable absente | le script appelé dégrade déjà (code 2, « refus de configuration ») ; le planificateur relaie ce code et l'enregistre. Rien ne plante au boot de l'app |
| une étape ratée qui en entraîne d'autres | la chaîne **s'arrête à la première étape en échec** : enchaîner sur une archive tronquée écrirait des lignes fausses dans une table peuplée |
| `scheduler_runs` absente ou illisible | `/api/v1/health` rend `last_run: null` et continue. Le journal en base **ne fait jamais échouer le job** : on sort avec le code du travail, pas celui du journal |
| le bloc d'observabilité fait tomber le healthcheck | `scheduler_runs` est lue dans **sa propre connexion** : sur asyncpg, une requête qui échoue avorte la transaction implicite, et partager la connexion aurait fait tomber les cinq `max(snapshot_date)` avec elle |
| le démarrage du web ralenti | aucun code de ce chantier ne tourne dans le `lifespan` |

---

## 6. La marche à suivre sur Railway — exactement

Rien de tout cela ne peut être versionné : Railway ne lit `cronSchedule` que
depuis le `railway.json` du service auquel il est rattaché, et le service web et
les services cron **partagent le même dépôt, donc le même fichier**. Un fichier
unique ne peut pas décrire deux services qui ne diffèrent que par leur commande
et leur horaire. Ce qui est versionnable l'est (la grille, les cadences, les
commandes, dans `app/services/scheduled_refresh.py`) ; l'interface ne porte plus
qu'un pointeur.

### a. Le service existant, à modifier — 1 champ

Service **`soothing-beauty`** (celui qui porte déjà `0 22 * * *`) :

1. ouvrir le projet FinTerminal sur `railway.app` ;
2. cliquer sur le service **`soothing-beauty`** ;
3. onglet **Settings** → section **Deploy** → champ **Custom Start Command** ;
4. remplacer

   ```
   python -m scripts.snapshot_estimates
   ```

   par

   ```
   python -m scripts.scheduled_refresh --job estimates
   ```

5. **ne pas toucher au Cron Schedule** : `0 22 * * *` reste ;
6. **Deploy**.

Ce que ça change : la capture gagne la garde d'âge (un double déclenchement ne
refait plus les 12 appels FMP), la trace en base, et un code de sortie qui
distingue « rien à faire » de « raté ».

### b. Le service neuf — `discovery_market`

1. dans le projet, **New** → **GitHub Repo** → choisir le dépôt
   `finterminal-back`, branche **`main`** ;
2. le service créé, ouvrir **Settings** ;
3. **Service Name** → `cron-discovery-market` ;
4. section **Deploy** → **Custom Start Command** :

   ```
   python -m scripts.scheduled_refresh --job discovery_market
   ```

5. section **Deploy** → **Cron Schedule** :

   ```
   0 23 * * 1-5
   ```

6. **Networking** → **ne pas** générer de domaine : ce service n'écoute sur
   aucun port ;
7. **Healthcheck Path** → laisser **vide**. Un service cron ne sert rien, et un
   healthcheck le ferait échouer en boucle ;
8. **Variables** → vérifier que `DATABASE_URL`, `SEC_EDGAR_USER_AGENT` et
   `REDIS_URL` sont bien héritées du projet (elles le sont si elles y sont
   définies au niveau projet et non au niveau du service web) ;
9. **Deploy**.

> **`Restart Policy` : ne pas chercher.** L'interface affiche sous le champ
> « *Services with a cron schedule do not have a restart policy* ». Railway
> n'applique **aucune** politique de redémarrage à un service cron — ni `NEVER`,
> ni `ON_FAILURE`. L'API GraphQL sert quand même un `restartPolicyType`
> résiduel : **l'écran fait foi, pas l'API.**

### c. Les deux services trimestriels

Même procédure que **b**, deux fois :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-universe` | `python -m scripts.scheduled_refresh --job universe` | `0 1 1 1,4,7,10 *` |
| `cron-13f` | `python -m scripts.scheduled_refresh --job thirteenf` | `0 2 12 3,6,9,12 *` |

### c bis. Le service quotidien de la place brésilienne

Ajouté par `feat/b3-market-cap` (décision : `docs/b3-market-cap.md`). Même
procédure que **b**, une fois :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-b3-market-cap` | `python -m scripts.scheduled_refresh --job b3_market_cap` | `30 21 * * 1-5` |

**21:30 UTC, et l'heure est contrainte.** B3 clôture à 20:00 UTC et son
after-market à 20:55 ; le Brésil n'a plus d'heure d'été depuis 2019, donc
l'écart ne dérive pas dans l'année. 21:30 UTC est après la séance et **encore le
même jour à São Paulo** (18:30), donc chaque exécution date la séance du jour.
Elle ne croise ni `cron-estimates` (22:00) ni `cron-discovery-market` (23:00) :
le run mesuré dure ~6 minutes.

**À ne créer qu'APRÈS l'`ALTER TABLE` des trois colonnes de change**
(`docs/b3-market-cap.md` §4.3). Sans elles, le job sort en code 2 tous les soirs
avec le DDL exact dans ses logs — ce qui est le bon comportement, mais un
service rouge en permanence est un service qu'on apprend à ne plus lire.

### c ter. Le service MENSUEL de l'univers brésilien — `cron-b3-universe`

Ajouté par `feat/b3-universe` (décision : `docs/b3-universe.md`). Même
procédure que **b**, une fois :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-b3-universe` | `python -m scripts.scheduled_refresh --job b3_universe` | `0 2 1 * *` |

**02:00 UTC le 1er du mois** : aucune contrainte de marché — l'annuaire B3 ne
dépend pas d'une séance — donc l'heure sert uniquement à ne croiser aucun autre
job. Elle est libre les onze douzièmes de l'année ; les 1er janvier, avril,
juillet et octobre elle suit `cron-universe` d'une heure, et les 1er juin et
décembre elle précède `cron-cvm-bresil` d'une heure. Le run mesuré dure ~63 s,
donc aucun des trois ne peut en croiser un autre, et le verrou consultatif est
de toute façon par job.

**Mensuel et pas trimestriel** : la cadence se cale sur la fréquence de
CHANGEMENT (quelques nouvelles cotations brésiliennes par mois). 134 appels B3
et ~63 s ne justifient pas plus rare, et un trimestre laisserait une
introduction invisible jusqu'à 90 jours.

**TROIS précautions, dans cet ordre.**

1. **À ne créer qu'APRÈS l'`ALTER TABLE` de `universe`** (`docs/b3-universe.md`
   §5). Sans la colonne `provenance`, le job sort en code 2 tous les mois avec
   le DDL exact dans ses logs — bon comportement, mais un service rouge en
   permanence est un service qu'on apprend à ne plus lire.

   ```sql
   ALTER TABLE universe
     ADD COLUMN provenance varchar NOT NULL DEFAULT 'financedatabase';
   CREATE INDEX ix_universe_provenance ON universe (provenance);
   ```

2. **La commande du job porte `--apply`, et c'est voulu.** `refresh_b3_universe`
   est le seul script du dépôt à écrire dans `universe` : sa **simulation est
   le défaut**, l'écriture s'écrit en toutes lettres. La commande à poser sur
   Railway reste celle du tableau (`--job b3_universe`) — le drapeau vit dans
   `JOBS`, pas dans le champ Railway — et un test épingle la commande exacte,
   parce qu'un job planifié qui tournerait sans lui écrirait **zéro ligne tous
   les mois sans jamais échouer**.

3. **L'ordre de pose, payé le 02/10** : `startCommand` + `cronSchedule` +
   `buildCommand=""` **AVANT** `railway service source connect`. Dans l'autre
   sens, on paie un serveur FastAPI qui tourne en continu sans jamais exécuter
   le job. Et `railway api <mutation>` est refusé par le classificateur : c'est
   l'utilisateur qui la lance, avec le préfixe `!`.

### c quater. Le service du soir du livre fictif — `cron-fund-valuation`, POSÉ le 01/11/2026

Ajouté par `feat/portefeuille-fictif-note` (décision :
`docs/portefeuille-fictif-note.md`).

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-fund-valuation` | `python -m scripts.scheduled_refresh --job fund_valuation` | `30 23 * * 1-5` |

**23:30 UTC, trente minutes après `cron-discovery-market`** : à cette heure on
est encore le même jour à New York (18:30 ou 19:30 ET), donc chaque exécution
valorise la séance du jour, et les deux conteneurs ne peuvent pas se croiser.

**Il a été posé par la CLI, et la séquence qui marche n'est pas celle de
l'interface.** Pour mémoire, parce qu'elle est plus rapide et qu'elle laisse une
trace lisible :

```bash
railway status                     # TOUJOURS d'abord : la session EXPIRE
railway add -s cron-fund-valuation # refusé au modèle : à lancer par l'humain
railway variable set 'DATABASE_URL=${{Postgres.DATABASE_URL}}' \
  --service cron-fund-valuation --skip-deploys
railway api 'mutation { serviceInstanceUpdate(serviceId: "<id>", environmentId: "<env>", input: { startCommand: "python -m scripts.scheduled_refresh --job fund_valuation", cronSchedule: "30 23 * * 1-5", buildCommand: "" }) }'
railway service source connect --repo <owner>/finterminal-back --branch main \
  --service cron-fund-valuation
```

**TROIS choses apprises en le posant :**

1. **un service cron neuf naît avec ses seules variables `RAILWAY_*`** — 9,
   quand un cron qui marche en porte 14. `DATABASE_URL` est posée **en
   référence** (`${{Postgres.DATABASE_URL}}`), ce qui évite de manipuler le
   secret. `REDIS_URL` n'est volontairement **pas** posée : le job construit un
   cache no-op, et un cache partagé avec le processus web pourrait lui servir
   une bougie mise en cache pendant la séance ;
2. **l'ordre compte** : commande de démarrage, cron et `buildCommand` vide
   **AVANT** `source connect`. Dans l'autre sens on paie un serveur FastAPI qui
   tourne en continu sans jamais exécuter le job ;
3. **`railway service redeploy` ne LANCE PAS le job** sur un service cron : il
   reconstruit, et l'exécution attend l'horaire. Le vérifier dans `/health`
   (`fund_valuation.schedule.last_run`), pas dans l'interface — et l'état normal
   d'un cron au repos est **`Online` + `replicas: 0/1 running`**, identique à
   `cron-13f`.

### c quinquies. Le service HEBDOMADAIRE des listes d'exclusion — `cron-exclusions`

Ajouté par `feat/liste-exclusion-ethique` (décision :
`docs/liste-exclusion-ethique.md`). **À créer après la fusion**, même procédure
que **c quater** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-exclusions` | `python -m scripts.scheduled_refresh --job exclusions` | `0 4 * * 6` |

**Samedi 04:00 UTC, et l'heure est libre** : aucune de ces sept sources ne
dépend d'une séance, donc l'horaire ne sert qu'à ne croiser aucun autre job — et
aucun ne tourne le samedi.

**Hebdomadaire, et c'est l'empreinte qui rend la cadence tenable** : le job ne
réécrit un instantané que si le SHA-256 du fichier a changé. Sans cette garde,
sept sources quotidiennes feraient **5 040 lignes par jour**, soit 1,8 million
par an, pour des listes dont trois bougent par mois.

**Le seuil d'âge ne porte PAS sur la donnée servie** mais sur
`exclusion_source_state.last_checked_on`, la date de vérification : le fichier
public d'AFSC n'a pas bougé depuis 16 mois, donc un seuil sur l'instantané
crierait sur une source en parfait état.

### c sexies. Le service HEBDOMADAIRE du régime macro — `cron-regime`

Ajouté par `feat/10a-2-regime-stress-jeu` (lot 10a-2 ; décision :
`docs/phase0/regime-macro.md`). **À créer après la fusion**, même procédure
que **c quater**, avec **une variable de plus** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-regime` | `python -m scripts.scheduled_refresh --job macro_regime_stress` | `0 5 * * 5` |

**Variables du service** : `DATABASE_URL` comme les autres crons, **et
`FRED_API_KEY`** (référence à la variable de `finterminal-back`) — sans elle,
`FredClient` refuse d'appeler et le job sort en 1. Aucun `ALTER TABLE` : la
table `macro_regime_stress` est neuve, elle naît au `create_all` du démarrage
de l'application.

**Vendredi 05:00 UTC, et pas jeudi** : la Fed de Chicago annonce `NFCI` le
mercredi, mais FRED date sa livraison du **jeudi** — mesuré le 2026-11-10,
l'observation du 2026-10-30 porte `realtime_start` 2026-11-05, un jeudi. Un
calcul le jeudi matin lirait la semaine précédente.

**Le seuil d'âge (10 jours) porte sur `computed_on`, le jour du calcul**, et
pas sur la dernière observation, qui a 7 à 13 jours quand tout va bien.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
vendredi 05:00 UTC passé sans exécution, `/health` sert
`expected_run_observed: false` sur `macro_regime_stress` et `cron-watchdog`
sort en 1. C'est le comportement voulu — un cron déclaré qui ne tourne pas —,
pas un faux positif.

### c septies. Le service HEBDOMADAIRE des états tels que présentés — `cron-presented-statements`

Ajouté par `feat/r34-1a-etats-presentes-jeu` (R34-1a ; décision :
`docs/phase0/etats-presentes.md` §5). **À créer après la fusion**, même
procédure que **c quater** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-presented-statements` | `python -m scripts.scheduled_refresh --job presented_statements` | `0 4 * * 0` |

**Variables du service** : `DATABASE_URL` comme les autres crons, **et
`EDGAR_IDENTITY`** (référence à la variable de `finterminal-back`, ou
`SEC_EDGAR_USER_AGENT`) — sans contact déclaré la SEC refuse, et le job sort en
2 sans rien lire. Aucun `ALTER TABLE` : la table `presented_statements` est
neuve, elle naît au `create_all` du démarrage de l'application.

**Dimanche 04:00 UTC** : aucun autre job de la grille ne déclenche à cette
minute sur deux ans (vérifié par un test) ; 03:00 aurait croisé `cvm_bresil`
les 1er juin et décembre tombant un dimanche.

**Le premier passage relit tout** (cinq dépôts annuels par titre suivi : RIO
seul coûte ~135 s, R34-0 C6) ; les suivants ne relisent qu'un titre dont le
dernier dépôt annuel a changé, et avancent `checked_on` pour les autres. Le
seuil d'âge (10 jours) porte sur `checked_on`.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
dimanche 04:00 UTC passé sans exécution (le 2026-11-29), `/health` sert
`expected_run_observed: false` sur `presented_statements` et `cron-watchdog`
sort en 1. Comportement voulu, comme pour `cron-regime`.

### c octies. Le service HEBDOMADAIRE des défauts de livraison — `cron-fails-to-deliver`

Ajouté par `feat/r40-1a-defauts-livraison-jeu` (R40-1a ; décision :
`docs/phase0/fails-to-deliver.md` §5 et §6). **À créer après la fusion**, même
procédure que **c septies** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-fails-to-deliver` | `python -m scripts.scheduled_refresh --job fails_to_deliver` | `0 5 * * 3` |

**Variables du service** : `DATABASE_URL` comme les autres crons, **et
`EDGAR_IDENTITY`** (référence à la variable de `finterminal-back`) — sans
contact déclaré la SEC refuse, et le job sort en 2 sans rien lire. Aucun
`ALTER TABLE` : `fails_to_deliver` et `fails_to_deliver_files` sont neuves.

**Mercredi 05:00 UTC** : aucun autre job de la grille à cette minute sur deux
ans (vérifié par un test). Chaque passage lit la page (~420 Ko) ; il ne
télécharge les 24 fichiers (~34 Mo) que si la page en liste un neuf ou si les
titres suivis ont changé, sinon seul `checked_on` avance. Seuil d'âge : 10
jours sur `checked_on`.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
mercredi 05:00 UTC passé sans exécution (le 2026-11-25), `/health` sert
`expected_run_observed: false` sur `fails_to_deliver` et `cron-watchdog` sort
en 1.

### c nonies. Le service HEBDOMADAIRE des courses aux procurations — `cron-proxy-contests`

Ajouté par `feat/r42-1b-courses-procurations-jeu` (R42-1b ; décision :
`docs/phase0/circulaire-gouvernance.md` §5.2, C4). **À créer après la
fusion**, même procédure que **c septies** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-proxy-contests` | `python -m scripts.scheduled_refresh --job proxy_contests` | `0 5 * * 4` |

**Variables du service** : `DATABASE_URL` comme les autres crons, **et
`EDGAR_IDENTITY`** (référence à la variable de `finterminal-back`) — sans
contact déclaré la SEC refuse, et le job sort en 2 sans rien lire. Aucun
`ALTER TABLE` : `proxy_contest_checks` et `proxy_contest_filings` sont neuves.

**Jeudi 05:00 UTC** : aucun autre job de la grille à cette minute sur deux
ans (vérifié par un test). Chaque passage lit l'index de chaque titre suivi
(environ une seconde) ; il ne lit l'en-tête que des numéros d'accès jamais
vus (84 s pour les 122 de DIS au premier passage, R42-0). Seuil d'âge : 10
jours sur `checked_on`.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
jeudi 05:00 UTC passé sans exécution (le 2026-11-26), `/health` sert
`expected_run_observed: false` sur `proxy_contests` et `cron-watchdog` sort
en 1.

### c decies. Le service HEBDOMADAIRE des communiqués 6-K — `cron-foreign-reports`

Ajouté par `feat/r45-1a-communiques-6k-jeu` (R45-1a ; décision :
`docs/phase0/communiques-6k.md` §5 C3 et §9). **À créer après la fusion**,
même procédure que **c septies** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-foreign-reports` | `python -m scripts.scheduled_refresh --job foreign_reports` | `0 5 * * 2` |

**Variables du service** : `DATABASE_URL` comme les autres crons, **et
`EDGAR_IDENTITY`** (référence à la variable de `finterminal-back`) — sans
contact déclaré la SEC refuse, et le job sort en 2 sans rien lire. Aucun
`ALTER TABLE` : `foreign_report_checks` et `foreign_reports` sont neuves.

**Mardi 05:00 UTC** : aucun autre job de la grille à cette minute sur deux
ans (vérifié par un test). Mesuré depuis le poste le 2026-11-24 sur la vraie
SEC : premier passage **27 s** pour RIO, NVO, TTAM et VOXR (140 pages
d'index), passage suivant sans 6-K neuf **0,8 s**. Seuil d'âge : 10 jours sur
`checked_on`.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
mardi 05:00 UTC passé sans exécution (le 2026-12-01), `/health` sert
`expected_run_observed: false` sur `foreign_reports` et `cron-watchdog` sort
en 1.

### c undecies. Le service HEBDOMADAIRE du chiffre d'affaires par segment — `cron-revenue-segments`

Ajouté par `feat/r35-1a-segments-jeu` (R35-1a ; décision :
`docs/phase0/segments-revenus.md` §6). **À créer après la fusion**, même
procédure que **c septies** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-revenue-segments` | `python -m scripts.scheduled_refresh --job revenue_segments` | `0 5 * * 1` |

**Variables du service** : `DATABASE_URL=${{Postgres.DATABASE_URL}}` et
`EDGAR_IDENTITY=${{finterminal-back.EDGAR_IDENTITY}}` — sans contact déclaré la
SEC refuse, et le job sort en 2. Aucun `ALTER TABLE` : la table
`revenue_segments` est neuve.

**Lundi 05:00 UTC** : aucun autre job de la grille ne déclenche à cette minute
sur deux ans (vérifié par un test), et `cron-watchdog` (06:00) passe après.

**Le premier passage relit tout** (le dernier dépôt annuel de chaque titre
suivi : le 20-F de NVO s'est lu en 41 s au poste le 2026-11-24, RIO en 22 s) ;
les suivants ne relisent qu'un titre dont le dernier dépôt a changé.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
lundi 05:00 UTC passé sans exécution (le 2026-11-30), `/health` sert
`expected_run_observed: false` sur `revenue_segments` et `cron-watchdog` sort
en 1.

### c duodecies. Le service HEBDOMADAIRE des sections du 10-K — `cron-tenk-sections`

Ajouté par `feat/r47-1a-sections-10k-jeu` (R47-1a ; décision :
`docs/phase0/sections-10k.md` §5 à §7). **À créer après la fusion**, même
procédure que **c septies** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-tenk-sections` | `python -m scripts.scheduled_refresh --job tenk_sections` | `0 5 * * 6` |

**Variables du service** : `DATABASE_URL=${{Postgres.DATABASE_URL}}` et
`EDGAR_IDENTITY=${{finterminal-back.EDGAR_IDENTITY}}` — sans contact déclaré la
SEC refuse, et le job sort en 2. Aucun `ALTER TABLE` : les tables
`tenk_section_checks` et `tenk_sections` sont neuves.

**Samedi 05:00 UTC** : les cinq matins de semaine portent déjà un job SEC à
cette minute ; aucun autre job de la grille ne déclenche à celle-ci sur deux
ans (vérifié par un test), et `cron-watchdog` (06:00) passe après.

**Le premier passage lit les deux derniers 10-K de chaque titre suivi** (2,5 à
3,9 s par 10-K au poste le 2026-11-24) ; les suivants ne lisent qu'un 10-K
jamais lu, ou illisible la fois d'avant.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
samedi 05:00 UTC passé sans exécution (le 2026-11-28), `/health` sert
`expected_run_observed: false` sur `tenk_sections` et `cron-watchdog` sort
en 1.

### c terdecies. Le service HEBDOMADAIRE des achats groupés d'initiés — `cron-insiders`

Ajouté par `fix/d57-inities-planifies` (D57 ; mesure :
`docs/phase0/inities-planifies.md`). L'étape `insiders` sort de
`quarterly_bulk` : elle ne lit qu'un jeu de 8,7 Mo (6,6 s au poste), sans
l'archive de 1,41 Go. **À créer après la fusion**, même procédure que
**c septies** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-insiders` | `python -m scripts.scheduled_refresh --job discovery_insiders` | `0 5 * * 0` |

**Variables du service** : `DATABASE_URL=${{Postgres.DATABASE_URL}}` et
`EDGAR_IDENTITY=${{finterminal-back.EDGAR_IDENTITY}}` — sans contact déclaré la
SEC refuse, et le job sort en 2. Aucun `ALTER TABLE` : les colonnes existent.

**Dimanche 05:00 UTC** : les autres matins à 05:00 portent déjà un job ;
aucun autre ne déclenche à cette minute sur deux ans (vérifié par un test), et
`cron-watchdog` (06:00) passe après.

**Le premier passage remplace `2026q1` par `2026q3`** : les lignes d'initiés
qui ne portent pas le jeu écrit sont effacées dans la même transaction (738
émetteurs acheteurs de `2026q1` sans achat dans `2026q3`). Pour ne pas
attendre dimanche : `python -m scripts.refresh_discovery_metrics --stage insiders`.

**Tant que le service n'existe pas, le surveillant le dira** : au premier
dimanche 05:00 UTC passé sans exécution (le 2026-11-29), `/health` sert
`expected_run_observed: false` sur `discovery_metrics_insiders` et
`cron-watchdog` sort en 1.

### d. Vérifier que ça marche — trois contrôles, dans cet ordre

**1. Le service démarre et décide.** Sur chaque service cron, **Deployments** →
dernier déploiement → **View Logs**. Chercher la ligne unique :

```
JOB <nom> | FAIT | … |  ou  JOB <nom> | RIEN FAIT | frais : … 
```

Un service cron **déploie immédiatement à la création** puis attend son horaire :
la première ligne apparaît donc tout de suite, sans attendre 23:00.

**2. L'automatisation est visible de l'extérieur.** Sans clé, depuis n'importe
où :

```bash
curl -s "$API/api/v1/health" | python -m json.tool
```

Chaque entrée de `freshness` porte maintenant un sous-bloc `schedule` :

```json
"discovery_metrics_market": {
  "snapshot_date": "2026-09-18", "age_days": 0,
  "max_age_days": 4, "stale": false, "unavailable_reason": null,
  "schedule": {
    "mode": "scheduled",
    "job": "discovery_market",
    "cron": "0 23 * * 1-5",
    "timezone": "UTC",
    "next_run_at": "2026-09-21T23:00:00+00:00",
    "last_expected_run_at": "2026-09-18T23:00:00+00:00",
    "expected_run_observed": true,
    "last_run": {
      "job": "discovery_market", "outcome": "ok",
      "reason": "périmé : 1 j >= 1 j ; 1 étape(s) exécutée(s)",
      "started_at": "2026-09-18T23:00:04+00:00",
      "finished_at": "2026-09-18T23:08:11+00:00", "exit_code": 0
    }
  }
}
```

Ce qu'on lit dedans, et qu'aucun âge ne disait :

- `mode: "manual"` sur `financial_metrics` — **c'est une information, pas un
  aveu** : ce jeu est alimenté par un job qui télécharge 1,4 Go, et le dire est
  plus honnête que d'annoncer une planification qui n'existe pas ;
- `last_run.outcome: "failed"` à côté d'un `stale: false` — **le cas que tout
  ceci existe pour rendre visible** : le jeu n'est pas encore vieux, mais il va
  le devenir, et on sait déjà pourquoi ;
- `last_run: null` à côté d'un `age_days` récent — quelqu'un a rafraîchi à la
  main, hors planificateur.

**3. Le cron déclenche vraiment**, et **ce contrôle n'est plus à faire à la
main**. Il consistait à relire le lendemain `schedule.last_run.started_at` et à
le comparer au `last_expected_run_at` de la veille : c'est exactement la
comparaison que `expected_run_observed` fait désormais dans la réponse.

Ce que la version manuelle coûtait, mesuré le 2026-09-18 : le service
`cron-discovery-market` a échoué **avant que Python démarre**, donc aucune ligne
n'est allée dans `scheduler_runs`, donc `last_run` est resté à `null` — et un
`null` se lit « personne n'a encore eu besoin de rafraîchir » aussi bien que
« le cron est mort ». Pendant ce temps `stale` valait `false` et l'âge disait
1 jour sous un seuil de 4 : **rien dans la réponse ne signalait la panne**, qui
n'a été vue que dans l'interface Railway.

Les trois valeurs sont des mesures, pas des verdicts :

| valeur | ce qui a été mesuré |
|---|---|
| `true` | une exécution a démarré à l'heure attendue ou après — **même si elle a échoué** : l'issue est servie à part, et confondre les deux rendrait un cron qui tourne mal indiscernable d'un cron mort |
| `false` | la journalisation couvrait cette heure et n'a rien enregistré |
| `null` | rien ne peut être dit : jeu sans cron, ou **journalisation commencée après l'heure attendue** |

Ce dernier `null` est le seul choix défendable, et il coûte un `min(started_at)`
sur `scheduler_runs`. Sans lui, la table vide du premier jour rendrait `false`
partout : une alerte qui crie le jour de son installation est une alerte qu'on
apprend à ignorer, et elle aurait détruit la valeur du `false` qui compte.

### e. Les trois pièges constatés en configurant vraiment les services (19/09)

La procédure ci-dessus est juste ; ce qui manquait, ce sont les trois manières de
la rater. Les trois ont été **lues dans les journaux Railway**, pas déduites.

**1. La commande collée dans `Custom Build Command` au lieu de
`Custom Start Command`.** Les deux champs sont voisins dans la même section
**Deploy**. Le job tourne alors *pendant la construction de l'image*, là où
**aucune variable de service n'existe** :

```
[INFO] python -m scripts.scheduled_refresh --job universe
JOB universe | BASE INDISPONIBLE | DATABASE_URL absente
Build Failed: ... "sh -c python -m scripts.scheduled_refresh --job universe" ... exit code: 3
```

Ce que l'incident apprend sur le point d'entrée : **il a fait son travail**. Il a
refusé de travailler sans base et il est sorti en code 3, donc la construction a
échoué *au lieu* de livrer un service qui tourne à vide. Le défaut était dans le
champ ; le code l'a rendu visible.

Ce champ **ne se vide pas par l'API** : `buildCommand: null` est reçu comme « ne
rien changer » — la mutation répond `true` et la valeur reste. Une chaîne
**vide** le neutralise, et n'ôte rien à l'installation des dépendances :
`pip install -r requirements.txt` est une étape antérieure et distincte.

**2. Les espaces de la commande perdus au collage.**

```
python -mscripts.scheduled_refresh--job discovery_market
-> No module named scripts.scheduled_refresh--job
```

Le conteneur passe en **CRASHED**. Les deux espaces à relire sont `-m ` et
` --job` ; rien dans l'interface ne les signale, la commande est un champ libre.

**3. Les variables ne sont PAS héritées.** Le point 8 de **b** disait de
« vérifier qu'elles sont héritées du projet » : **elles ne le sont pas.** Un
service neuf naît avec ses seules variables `RAILWAY_*`, et un cron sans
`DATABASE_URL` échoue proprement mais échoue. Chaque service cron porte donc les
siennes, et la forme à saisir est la **référence**, jamais la valeur recopiée :

| variable | valeur à saisir | requise par |
|---|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` | les quatre jobs |
| `SEC_EDGAR_USER_AGENT` | `${{finterminal-back.SEC_EDGAR_USER_AGENT}}` | `discovery_market`, `thirteenf` |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` | aucun — facultatif, seul le cache en dépend |

La référence n'est pas une commodité : elle **suit la rotation du mot de passe
Postgres**, qu'un secret recopié dans quatre services ne suivrait pas. Et
`universe` n'appelle pas la SEC — il lit un seul flux FinanceDatabase — donc lui
donner un agent SEC serait un secret de plus pour rien.

### f. Basculer `quarterly_bulk` sur Railway, si un jour on veut

L'inconnue est la taille du disque éphémère. Pour la lever : créer le service
comme en **b**, sans horaire, avec la commande
`python -m scripts.scheduled_refresh --job quarterly_bulk --force`, le déployer
une fois, et lire les journaux. S'il passe, poser
`Cron Schedule: 0 3 5 3,6,9,12 *` (65 jours après chaque clôture) et changer
`where="workstation"` en `where="railway"` dans la grille. S'il échoue sur un
« no space left on device », on a la réponse et le job reste manuel.

---

## 7. Ce qui ne s'automatise PAS, et c'est écrit dans le code

`app/services/scheduled_refresh.py` porte un dictionnaire `NOT_SCHEDULED` dont
un test vérifie le contenu. **Une absence non expliquée se lit comme un oubli,
et quelqu'un finit par « réparer » ce qui était une décision.**

- **`set_halal_status`** — saisie **humaine et sourcée**. Le verdict vient des
  yeux du product owner, jamais d'un calcul ni d'un agent : c'est exactement
  pourquoi il n'existe ni endpoint ni outil MCP d'écriture. Un cron ici
  fabriquerait un verdict de conformité religieuse sans personne derrière.
- **La sauvegarde de `transactions`** — manuelle et hebdomadaire, par décision
  documentée. C'est la **seule table non reconstructible** du dépôt : sa copie
  doit sortir du périmètre Railway, donc être prise par un humain, sur son
  poste.
- **La saisie de `transactions`** — à la main, depuis les relevés. Depuis le lot
  26-1, `freshness.transactions_entry` dit son âge (dernière opération, seuil
  21 jours) et le surveillant le lit ; aucun job ne l'écrit.

---

## 8. Ce que ce chantier n'a PAS fait

- **Aucun outil MCP ajouté** ; aucun compteur épinglé touché.
- **Aucune version de forme de cache bumpée** : rien ici ne passe par un payload
  caché.
- **Aucune ligne dans le `lifespan`** : le préchauffage macro reste la seule
  tâche de fond du processus web, et il reste ce qu'il est — un réchauffeur de
  cache, pas un écrivain.
- **Aucun `railway.json`** : voir §6 pour la raison, qui est une contrainte de
  la plateforme et non un choix.
- **La taille du disque éphémère Railway n'est pas mesurée** — c'est la seule
  inconnue qui décide d'un job, et la procédure pour la lever est en §6.f.
- **Le comportement de Railway sur deux occurrences qui se chevauchent n'est
  toujours pas connu** (question déjà ouverte dans
  `docs/phase0/estimates_snapshot_phase0.md` §10.3). Le verrou consultatif la
  neutralise côté application ; on ne sait pas si la plateforme la pose.

## 9. Le surveillant — un passage manqué doit RÉVEILLER

`python -m scripts.check_schedules`, porté par le service cron `cron-watchdog`
(`0 6 * * *`), après les deux jobs quotidiens de 22:00 et 23:00.

> **Correctif du 2026-10-10.** Ce paragraphe disait « un **cinquième** service
> cron ». Vérifié sur Railway (`railway status --json`, projet
> `imaginative-connection`, environnement `production`) : le projet porte **12
> services, dont HUIT crons** — `cron-13f`, `cron-b3-universe`,
> `cron-b3-market-cap`, `cron-watchdog`, `cron-estimates`, `cron-universe`,
> `cron-discovery-market`, `cron-cvm` — plus `finterminal-back`,
> `finterminal-front`, `Postgres` et `Redis`. Le rang « cinquième » était juste
> le jour où il a été écrit et faux dès le service suivant : **un rang se
> périme, un nom non.** C'est la même leçon que les compteurs globaux d'outils
> MCP, et la raison pour laquelle ce document ne compte plus les services.

**Ce qui manquait n'était pas l'information, c'était le lecteur.** Depuis §6.d,
`/health` sait dire qu'un passage attendu n'a pas eu lieu. Mais il faut ouvrir la
page pour le voir, donc y penser, donc soupçonner la panne avant de la
constater — et la panne du 2026-09-18 s'est justement présentée comme un
portefeuille en bonne santé : `stale: false`, âge de 1 jour sous un seuil de 4.

Le surveillant **sort en code non nul** quand il trouve quelque chose. Le service
Railway passe alors au rouge, qui est le signal que l'utilisateur regarde déjà —
c'est lui qui a repéré « last run failed » sans qu'on le lui demande.

### Il ne réimplémente rien, et un test le verrouille

Il appelle `app.routes.health._freshness()`, donc **exactement** ce que sert
`/health`. Recalculer l'état ici produirait un second avis, et deux avis sur la
même question divergent tôt ou tard sans que rien ne le dise. Importer une
fonction privée est le prix de cette garantie ;
`test_the_watchdog_reads_the_SAME_function_that_health_serves` tombe si quelqu'un
réécrit la lecture dans le script.

### Trois motifs d'alerte, et ils ne disent pas la même chose

| motif | quand | pourquoi les trois |
|---|---|---|
| **jamais lancé** | `expected_run_observed` vaut `false`, `last_run` est `null`, et `declared_on` est servi | le job n'a **jamais** tourné, pas une fois : il n'est ni périmé ni en échec, et **rien ne le lance** |
| **passage manqué** | `expected_run_observed` vaut `false` | signal **précoce** : il prévient AVANT que la donnée vieillisse — le cas du 18/09, où la donnée était encore fraîche |
| **jeu périmé** | `stale` vaut `true` | signal **tardif**, mais vrai même quand la cause n'est pas un cron : source muette, job manuel oublié |

Les fondre perdrait la précocité du second ; n'en garder qu'un laisserait passer
les autres tiers des pannes.

#### Pourquoi « jamais lancé » a fallu être séparé de « passage manqué »

Mesuré deux fois. Le **26/11/2026**, six jobs étaient enregistrés avec leur
cadence, leurs scripts fusionnés, et **aucun service Railway ne les lançait** ;
six écrans front attendaient « un jeu écrit en production », dont un annonçant
un passage sur un service inexistant. Le **02/12/2026**, la même chose sur deux
de plus : `discovery_insiders` (déclaré le 27/11) et `watchdog_witness` (le
30/11) — soit **19 choses planifiées dans le code contre 17 services**. Coût
mesuré : `discovery_metrics_insiders` périmé de 76 jours pour un seuil de 10.

**L'information était déjà servie, et c'est le point.** Ce surveillant disait
`PASSAGE MANQUÉ | … | dernier aucune exécution enregistrée` — mais dans les
**mêmes mots** qu'un cron vivant ratant une occurrence, et au milieu de quatre
alertes quotidiennes. Ce qui manquait était le **motif**, pas la donnée.

**Et il ne dit pas « aucun service », parce que la base ne le sait pas.**
`proxy_contests` avait un service depuis le 26/11 à 23:25 UTC et n'avait jamais
tourné, uniquement parce qu'il a été créé **après** son heure du jeudi.
Affirmer l'absence l'aurait accusé à tort. La ligne compte donc les échéances
écoulées depuis `declared_on` — une est un soupçon, deux une quasi-certitude —
et nomme qui tranche.

**Ce que ce motif ne couvre pas, et il faut le dire :** `_verdict` boucle sur le
bloc `freshness`, où **les deux veilleurs ne figurent pas**. `WATCHDOG` et
`WITNESS` vivent hors du registre `JOBS` et sont jugés par une branche séparée
qui les classe `INDÉCIDABLE` quand `last_run` est `null`, avec sa raison écrite
dans le code : leur service se crée à la main, et crier avant qu'il existe
ajouterait chaque matin une alerte que seul ce geste éteint. **Cette décision
est conservée** — c'est `scripts.check_services`, qui lit la liste réelle des
services au lieu de la déduire, qui a la charge des deux veilleurs.

### Codes de sortie, et pourquoi `null` sort en 0

| code | sens |
|---|---|
| **0** | rien à signaler, OU rien de décidable |
| **1** | au moins un job jamais lancé, un passage manqué, un passage en échec, ou un jeu périmé |
| **3** | base indisponible |

**3 et pas 1 quand la base est morte** : deux pannes différentes, et les
confondre enverrait chercher la cause au mauvais endroit. `_freshness` ne lève
jamais, donc rien d'autre ne les distingue.

**`null` sort en 0**, et c'est la même règle que le « rien à faire » du
planificateur : un `null` veut dire « la journalisation a commencé après l'heure
attendue », l'état normal du premier jour de service. Crier dessus apprendrait à
ignorer ce script, ce qui coûterait la panne suivante. Il est quand même compté
et affiché — un `null` qui durerait des semaines est un signal qu'on lit, pas une
alarme qu'on subit.

### Ce qu'il ne sait pas faire, et ça se dit

**Il ne peut pas crier son propre silence.** Mesuré le 2026-11-30
(`docs/phase0/saisie-fraicheur.md` §3) : il sortait en 1 chaque matin depuis au
moins le 25/11 sans laisser de trace, et un surveillant mort aurait eu le même
rouge. **Depuis le lot 26-2a**, chaque passage écrit sa ligne dans
`scheduler_runs` (`job` et `dataset` `watchdog` ; `ok` avec le code 0 ou 1 et le
décompte en raison, `failed` en code 3), et `/health` la sert dans un bloc
`watchdog` à part de `freshness` — dedans, il se jugerait avant d'avoir écrit la
ligne du passage en cours. `expected_run_observed: false` y dit qu'il s'est tu.

### Le témoin — `cron-watchdog-witness` (lot 26-2b)

`python -m scripts.check_watchdog` lit le bloc `watchdog` par la même fonction
que `/health`, et sort en **1** si le passage de 06:00 manque ou a échoué, **3**
si la base est indisponible, **0** sinon. Il ne juge que la présence du
surveillant, pas ses alertes. **À créer après la fusion**, même procédure que
**c septies** :

| Service Name | Custom Start Command | Cron Schedule |
|---|---|---|
| `cron-watchdog-witness` | `python -m scripts.check_watchdog` | `0 12 * * *` |

**Variable du service** : `DATABASE_URL=${{Postgres.DATABASE_URL}}`. Aucun
`ALTER TABLE`.

Le témoin écrit sa ligne (`job` et `dataset` `watchdog_witness`), `/health` la
sert dans `watchdog_witness`, et le surveillant du matin la lit à son tour :
**alerte si le témoin s'est tu ou a échoué après avoir parlé une fois**. Tant
qu'il n'a jamais écrit, c'est un indécidable : un service jamais créé ne se lit
que là (`watchdog_witness.last_run: null`). Railway ou la base tombés ensemble
restent hors de portée des deux.

## 9 bis. Les motifs de surveillance — POSÉS, RELUS, et pourtant SANS EFFET

> **Avertissement, 2026-11-15 : la dette D8 est toujours OUVERTE.** Les deux
> configurations décrites ci-dessous ont été posées sur les onze crons, écrites
> puis **relues** par l'API, et toutes deux mesurées **sans effet** — un commit
> ne touchant aucun chemin surveillé a redéployé les onze à chaque fois
> (`#229` à 14:07:14, `#230` à 14:18:05). Railway ne les honore pas sur ces
> services. Hypothèse **non vérifiée** : le champ lu par la plateforme n'est pas
> celui que `serviceInstanceUpdate` écrit. **Prochain pas** : poser les Watch
> Paths à la main depuis l'écran Railway d'UN seul service, puis relire
> `watchPatterns` par l'API — si la valeur diffère ou arrive ailleurs, on saura
> quoi écrire. En attendant, **la règle de fenêtre est la seule protection
> réelle**. Le reste de cette section décrit ce qui a été posé et pourquoi, pour
> que la prochaine tentative ne reprenne pas les deux formes déjà écartées.

Posés le 2026-11-15 pour fermer la dette **D8** : chaque commit sur `main`
redéployait les **onze** services cron, et un redéploiement commencé avant une
minute de cron fait manquer le passage (mesuré le 2026-11-09 sur
`b3_market_cap`, cf. `docs/phase0/fusion-vs-cron.md`).

**Essai 1, et c'est la mesure à retenir** : `watchPatterns: ["**", "!docs/**",
"!**/*.md"]`. La forme est séduisante — le défaut reste de redéployer, les
négations retirent la documentation — et **elle ne marche pas**. Le commit
`#229`, qui ne touchait QUE `docs/`, a redéployé les onze crons à **14:07:14**,
à la seconde près comme avant. La négation n'a pas vétoé le `**`.

**Essai 2, qui tient** : des motifs **positifs seulement**, l'inventaire de ce
qui influe sur l'artefact déployé.

```
app/**  scripts/**  Procfile  requirements.txt  requirements-dev.txt  .python-version
```

Vérifié **avant** de poser quoi que ce soit : aucun code exécuté par un cron ne
**lit** un fichier de `docs/`. Les occurrences de `docs/` dans `app/` et dans les
scripts de refresh sont des **citations dans des payloads** (le document de
décision d'une famille, l'empreinte du barème XTB) ou des commentaires, jamais un
`open()`. Le contrôle tient en une commande :

```bash
grep -rnE "(open|read_text|read_bytes|load)\([^)]*docs/" app/ scripts/
```

**Le risque que ce choix crée est PIRE que le défaut qu'il répare, et c'est
pourquoi il est gardé par un test.** Une liste positive se périme par le haut :
le jour où une entrée de premier niveau apparaît — un `Dockerfile`, un
`pyproject.toml`, un `nixpacks.toml` — elle ne sera dans aucun motif, donc un
changement de code **ne sera pas déployé**. Un redéploiement de trop coûte une
minute ; de l'ancien code servi pour toujours ne se voit pas.
`tests/test_railway_watch_paths.py` épingle donc l'inventaire du premier niveau
**suivi par git** : une entrée neuve fait échouer la CI, et la décision
« surveillée ou non » se prend à ce moment-là.

**Les deux services applicatifs n'en portent pas**, délibérément :
`finterminal-back` et `finterminal-front` ne sont pas des crons, leur
redéploiement ne fait manquer aucun passage, et la panne qu'une liste incomplète
y causerait serait une API figée sur une version ancienne.

Les motifs se posent par la même mutation que la commande et le cron, et ils se
relisent :

```bash
railway api 'mutation { serviceInstanceUpdate(serviceId: "<id>", environmentId: "<env>", input: { watchPatterns: ["app/**", "scripts/**", "Procfile", "requirements.txt", "requirements-dev.txt", ".python-version"] }) }'
railway api 'query { project(id: "<projet>") { services { edges { node { name serviceInstances { edges { node { watchPatterns } } } } } } } }'
```

**La règle de fenêtre de fusion reste en place.** Les motifs retirent les
redéploiements inutiles, pas ceux d'un commit de code : une fusion qui touche
`app/` ou `scripts/` redéploie toujours les onze, donc on continue de ne pas
fusionner dans les dix minutes qui **précèdent** une minute de cron.


---

## 10. Le contrôle des services — `scripts/check_services.py`

**Pourquoi il existe.** §6 explique qu'un service cron ne peut pas être
versionné : `cronSchedule` ne se lit que dans le `railway.json` du service, et
tous les services partagent un dépôt donc un fichier. Conséquence : **la seule
partie de la chaîne qui ne passe par aucune revue de code est celle qui décide
si le code tourne.** Le trou a été mesuré trois fois — six jobs sans service le
26/11/2026, deux de plus le 02/12 (quatre jours après avoir été bouché, et après
qu'il ait été écrit qu'il restait à bâtir ce contrôle), et le même jour un
service dont la commande ne correspondait à aucun job.

**Ce qu'il compare.** Les jobs à cadence de `JOBS` **plus** `WATCHDOG` et
`WITNESS`, contre la liste réelle des services du projet. L'appariement se fait
sur la **commande de démarrage**, jamais sur le nom du service : le doc
§6.c-terdecies prescrivait `cron-insiders`, le service réel s'appelle
`cron-discovery-insiders`, et les deux sont justes.

Deux modes, dans cet ordre — le second parce que les veilleurs ne portent pas
de `--job` : `--job <nom>` connu, sinon `python -m <module>` apparié au premier
pas du job (`steps[0][0]`).

**Six verdicts.**

| verdict | condition | le geste |
|---|---|---|
| `MANQUANT` | aucun service ne lance ce job **à une heure** | créer le service ; la ligne donne la commande, la cadence et les variables en références |
| `SANS HORAIRE` | un service porte la bonne commande, `cronSchedule` vide | poser le champ — rien à créer |
| `EN DOUBLE` | deux services lancent le même job à une heure | en supprimer un : deux passages écrivent deux fois |
| `CADENCE DIVERGENTE` | le `cronSchedule` du service diffère du `cron` du code | aligner Railway sur le code |
| `CADENCE ILLISIBLE` | `cron_fields` ne lit pas la cadence servie | aller regarder : cinq champs numériques, pas de nom de jour |
| `COMMANDE NON RÉSOLUE` | un service lance `--job X` où `X` existe mais vit **hors** du registre `JOBS` | corriger la commande en `python -m <module du job>` |
| `ORPHELIN` | un service à cadence dont la commande n'apparie aucun job | il tourne en échec à chaque passage |

**`COMMANDE NON RÉSOLUE` est le verdict de l'erreur du 02/12**, et il a fallu
une relecture pour s'apercevoir que le contrôle ne l'attrapait pas. `--job` est
résolu par `JOBS.get()` dans `scripts/scheduled_refresh.py`, et `JOBS` ne
contient ni `watchdog` ni `watchdog_witness`. Comme le périmètre du contrôle,
lui, les contient, la commande fautive s'appariait et le contrôle rendait
« aucun écart » : **il ne voyait pas la panne qui l'a motivé.** L'appariement
par `--job` se fait donc contre `JOBS` — ce que le CLI résout réellement — et un
nom connu du périmètre mais absent de `JOBS` sort en `COMMANDE NON RÉSOLUE`.

**L'appariement par module compare le pas COMPLET**, arguments inclus, et refuse
quand deux jobs restent candidats : `scripts.refresh_discovery_metrics` est le
premier pas de `discovery_market` (`--stage market`) **et** de
`discovery_insiders` (`--stage insiders`). Sur le module seul, le verdict
dépendait de l'ordre de déclaration du dictionnaire.

**« Lu, mais vide » n'est pas « tout est manquant ».** Si aucun service n'est lu,
ou si aucun service lu n'est apparié, le contrôle sort en **2** et non en 1 avec
dix-neuf `MANQUANT` : un `RAILWAY_ENV` périmé après recréation de
l'environnement, ou une faute de frappe que personne ne relit, aurait produit la
pire alarme que ce contrôle puisse émettre.

**Le code est la référence, Railway l'écart** : le code est relu, le champ
Railway ne l'est par personne. Les cadences se comparent sur les champs
**normalisés** (`cron_fields`), donc `0 23 * * 1-5` et `0 23 * * 1,2,3,4,5` sont
la même cadence ; les noms de jours ne sont pas acceptés, volontairement.

**Le garde-fou contre l'alarme permanente.** Un service n'est candidat à
`ORPHELIN` que s'il porte une cadence ou une commande appariée. Le projet compte
quatre services qui ne sont pas des crons — `finterminal-back`,
`finterminal-front`, `Postgres`, `Redis` — et une règle naïve les signalerait
tous les quatre, chaque jour, ce qui détruirait la valeur des autres alertes.

**Codes de sortie.**

| code | sens |
|---|---|
| **0** | rien à signaler |
| **1** | au moins un écart |
| **2** | Railway illisible — **jamais confondu avec « tout va bien »** |

**Il signale, il ne répare pas.** Aucune création, modification ou suppression
de service : §7 pose le principe, et une absence non expliquée se lit comme un
oubli que quelqu'un finit par « réparer ».

**L'API et pas le CLI**, pour une raison mesurée : le `depot/` du pilote n'est
pas lié au projet (`railway status` → « No linked project found »), et le lier
ajouterait un état par répertoire que le pilote ne possède pas. Jeton lu dans
`~/.railway/config.json` → `user.token`. Les identifiants de projet et
d'environnement sont des **arguments**, jamais des constantes de ce dépôt.

**Le jeton TOURNE, et seul le CLI le rafraîchit : il faut l'appeler AVANT de
lire le fichier.** Mesuré deux fois le 03/12/2026, en déployant. À **15:48** un
appel a rendu `Not Authorized` ; `railway whoami` a réécrit
`~/.railway/config.json` dans la minute, et l'appel suivant a rendu `OK | 19
jobs planifiés, 23 services lus, aucun écart`. À **17:08**, une heure plus tard,
exactement la même séquence. Le jeton vit donc de l'ordre de l'heure, et rien
d'autre qu'un appel au CLI ne le renouvelle.

**La conséquence a invalidé un choix de conception.** Il avait d'abord été écrit
que « celui qui relaie ce contrôle doit réessayer une fois avant de parler » :
c'était inutile, puisque le réessai relit le même jeton périmé. Un contrôle
quotidien aurait donc presque toujours sorti en 2. Le relais appelle maintenant
`railway whoami` avant la lecture, et **n'en relaie jamais la sortie** : elle
contient l'adresse e-mail du compte.

Un code 2 isolé n'est pas une panne pour autant — ce qui compte est qu'il **ne se
confonde jamais avec 0**.

**Ce qu'il ne fait pas.** Il ne tourne pas dans le nuage : il tournerait alors
sur un service cron, c'est-à-dire l'objet même qu'on oublie de créer, et il
faudrait déposer un jeton à portée d'écriture sur le projet. Il ne tourne pas en
CI non plus : le workflow du dépôt n'a aucun secret, par décision écrite.
