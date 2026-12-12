# Veille du chantier Parallèle — les dépôts, mesurés

Mesures du 11/12/2026. Méthode imposée par `~/.claude/CLAUDE.md` : fiche
d'identité par `gh api` (licence, dernier commit sur la branche principale,
archivé ou non), puis lecture du code servi. **Aucun code d'un dépôt ingéré
n'a été exécuté.** Lectures HTTP avec un `User-Agent` générique.

Le protocole V2 de l'artefact exige en plus un **contrôle commercial** :
licence, parties gratuites et payantes, clé ou abonnement requis, données
venant d'un fournisseur payant, télémétrie. C'est lui qui structure ce
document, parce que c'est lui qui a tranché deux fois sur trois.

---

## 1. Ce que l'onglet Veille contient réellement

Relevé avant d'analyser quoi que ce soit, et il corrige l'attente :

| Table de V1 | Contenu réel |
| --- | --- |
| Reels Instagram | la grande majorité des liens |
| YouTube | 17 vidéos |
| Messages privés transmis | **vide** |
| **Dépôts et sites directs** | **VIDE** |

**Aucun dépôt GitHub n'est listé dans l'artefact.** Les dépôts dont parle la
consigne sont *cités dans les vidéos*, et le protocole V2 le dit lui-même :
l'étape 2 extrait « tous les dépôts, outils, sites et noms cités » **depuis**
la vidéo, l'étape 4 les analyse ensuite. L'extraction n'a pas encore eu lieu.

> ### CORRIGÉ LE 11/12/2026 — l'extraction A DÉJÀ EU LIEU
>
> Ce paragraphe disait, quelques heures plus tôt : « les reels Instagram ne sont
> pas lisibles sans authentification ni contournement de la détection de robots :
> **ils ne sont pas analysés ici**, et ce n'est pas un oubli ».
>
> **C'était faux, et il suffisait de regarder le disque.**
> `~/claude-watch/library/` contient **43 dossiers**, dont **36 reels Instagram
> traités le 24/10/2026** — `kara-trading-tools` cinq fois, `quantbryan`,
> `quantchics`, `davidarias-cfa`, `datasciencefoundry`,
> `neuron-machinelearning`, `dbg-lab`, `cookin-code`… L'étape 2 du protocole V2
> **avait été faite**, et ses notes étaient là depuis sept semaines.
>
> La leçon, et c'est la même que celle du fichier « daily-update » plus bas :
> **j'ai conclu à une impossibilité au lieu de mesurer**. Un reel se lit bien
> par `claude-watch` — la preuve est sur ce poste — et ce qu'il fallait faire
> n'était pas de télécharger quoi que ce soit, mais de lire des notes déjà
> écrites. La table « Dépôts et sites directs » est vide dans l'artefact, pas
> dans les faits.

### Les dépôts réellement cités dans ces notes

Relevé sur les 43 dossiers de la bibliothèque : **huit dépôts GitHub nommés**.
Deux sont `jakeschincariol/day-trader-skill` et `jakeschincariol/trad`, **déjà
écartés par l'Arborescence** (ils produisent des verdicts d'achat). Restent six,
dont quatre de finance ou de statistique :

| Dépôt | Licence annoncée | Étoiles | Dernier commit | Suite |
| --- | --- | ---: | --- | --- |
| `bashtage/arch` | **NOASSERTION** | 1 714 | 2026-12-07 | **déjà en production, voir ci-dessous** |
| `scikit-learn-contrib/MAPIE` | BSD-3-Clause | 1 717 | 2026-12-09 | écarté par doctrine |
| `X-DataInitiative/tick` | BSD-3-Clause | 650 | 2026-11-10 | hors périmètre |
| `astroautomata/PySR` | Apache-2.0 | 4 334 | 2026-11-23 | écarté par doctrine |

#### `bashtage/arch` — le dépôt « découvert » tourne déjà chez nous

C'est le résultat le plus utile du relevé, et il est contre-intuitif :

```
requirements.txt:79:arch==8.0.0
app/services/risk.py:1266:    from arch import arch_model   # import paresseux
app/services/backtest_family.py:304: from arch.bootstrap import SPA
```

**`arch` est une dépendance de PRODUCTION du dépôt depuis longtemps**, elle sert
le GARCH de `/portfolio/risk` et le bootstrap SPA de la famille de backtests.
Chercher dans des vidéos ce qu'on fait déjà tourner est un coût qu'une lecture de
`requirements.txt` aurait évité.

**Et sa licence méritait d'être lue.** GitHub la classe `NOASSERTION` — le
troisième cas de la journée après TimescaleDB et Metabase. Son `LICENSE.md`
réel est **permissif** : « Permission is hereby granted, free of charge […] to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies »,
sous la forme NCSA / Illinois, avec le copyright de Kevin Sheppard.

Autrement dit : **un audit de dépendances mené à l'API GitHub aurait signalé une
dépendance de production « sans licence »**, alors qu'elle est permissive. C'est
la contrepartie exacte du piège TimescaleDB — là, `NOASSERTION` cachait une
licence restrictive ; ici, il cache une licence libre. Dans les deux cas,
**seule la lecture du fichier tranche**.

#### Les deux écartés par doctrine

- **MAPIE** (BSD-3-Clause, propre) produit des **intervalles de prédiction**.
  C'est de la prévision calibrée, et la doctrine écarte les prévisions — même
  motif que la série `GDPNOW`, refusée parce qu'elle est « l'estimation d'un
  modèle pour un trimestre non publié ».
- **PySR** fait de la **régression symbolique** : il cherche une formule qui
  colle aux données. Sur des séries financières, c'est une machine à
  surapprentissage, et le résultat se lirait comme une loi.

**`tick`** (processus de Hawkes, haute fréquence) est hors périmètre : le dépôt
n'a aucune donnée intra-séance au tick.

**Les dépôts analysés ci-dessous viennent donc d'ailleurs** : de la section R8
de l'artefact, qui en nomme sept en les marquant « candidats à passer à la
grille P0, **aucun n'est encore mesuré** », et d'une recherche GitHub.

---

## 2. Les sept candidats de R8 — la licence tranche deux fois

| Dépôt | Licence annoncée par GitHub | Étoiles | Dernier commit |
| --- | --- | ---: | --- |
| `beancount/beancount` | **GPL-2.0** | 6 301 | 2026-12-04 |
| `duckdb/duckdb` | MIT | 43 979 | 2026-12-11 |
| `timescale/timescaledb` | **NOASSERTION** | 23 951 | 2026-12-10 |
| `dagster-io/dagster` | Apache-2.0 | 16 538 | 2026-12-11 |
| `PrefectHQ/prefect` | Apache-2.0 | 24 313 | 2026-12-10 |
| `metabase/metabase` | **NOASSERTION** | 50 881 | 2026-12-11 |
| `apache/superset` | Apache-2.0 | 75 882 | 2026-12-11 |

Aucun n'est archivé, tous ont bougé cette semaine. **`NOASSERTION` veut dire
que GitHub n'a pas su classer la licence**, et c'est le signal à ne jamais
laisser passer : les deux concernés ont été lus dans leur fichier `LICENSE`.

### `timescale/timescaledb` — la licence dépend du RÉPERTOIRE

Texte lu dans `LICENSE` :

> Outside of the "tsl" directory, source code […] is licensed under the Apache
> License Version 2.0 […] Within the "tsl" folder, source code […] is licensed
> under the Timescale License.

Et le point qui décide, mesuré en listant les deux répertoires :

| Répertoire | Licence | Ce qu'il contient |
| --- | --- | --- |
| `src/` | Apache-2.0 | `planner`, `bgw`, `loader`, `net`, `ts_catalog`, `telemetry`… |
| **`tsl/src/`** | **Timescale License** | **`compression`**, **`continuous_aggs`**, `bgw_policy`, `nodes` |

**Les trois raisons de choisir TimescaleDB pour des séries longues — la
compression, les agrégats continus et les politiques automatiques — sont
exactement ce qui n'est PAS sous licence libre.** La partie Apache donne le
partitionnement, pas le gain. Le fichier de licence précise d'ailleurs que les
binaires produits sont séparés et que ceux dont le nom porte `-tsl` relèvent de
la licence Timescale : **ce n'est pas une décision d'installation, c'est une
décision de chargement**.

Et le contrôle de télémétrie du protocole V2 tombe au même endroit :

- `src/telemetry/telemetry.h` : `TELEMETRY_HOST "telemetry.timescale.com"`,
  `TELEMETRY_PATH "/v1/metrics"` ;
- `CMakeLists.txt` : `option(SEND_TELEMETRY_DEFAULT "…" **ON**)`.

**Une compilation standard envoie des métriques à l'éditeur par défaut.**

### `metabase/metabase` — AGPL hors de `enterprise/`

Texte lu dans `LICENSE.txt` : AGPL hors du répertoire `enterprise`, licence
commerciale Metabase dedans, et les binaires `metabase-enterprise` relèvent de
la seconde. **L'AGPL porte une clause réseau** : la règle du poste la traite
comme « idée seulement ». Employer Metabase comme outil séparé reste possible ;
en reprendre du code dans le terminal ne l'est pas.

### `beancount/beancount` — GPL-2.0, le piège déjà rencontré au lot P18

Même nature que *Open Source Asset Pricing* : **on peut prendre la méthode, pas
le code.** Pas de clause réseau, donc servir le terminal en ligne ne déclenche
rien tant qu'on n'incorpore rien.

### Les trois Apache-2.0

`dagster`, `prefect` et `superset` sont sous une licence sans difficulté. Leur
obstacle n'est pas juridique mais opérationnel, et l'artefact l'écrit déjà :
« ils seraient un service de plus à maintenir ».

### Conséquence sur la ligne « stockage analytique et séries » de R8

L'artefact posait « **DuckDB** sur Parquet, ou **TimescaleDB**, à comparer en
P0 ». La comparaison n'a plus deux branches égales :

| | DuckDB | TimescaleDB |
| --- | --- | --- |
| licence de ce qui sert | MIT, entière | Apache **sauf** compression et agrégats continus |
| appel sortant par défaut | **aucune télémétrie** ; il télécharge des extensions à la demande depuis un dépôt central | **télémétrie activée à la compilation**, vers `telemetry.timescale.com` |
| nature de l'appel | il descend du **code** | il envoie des **données sur l'installation** |
| service à maintenir | aucun, c'est une bibliothèque | une extension PostgreSQL |

Les deux appels sortants ne sont pas de la même nature et aucun des deux n'est
anodin : celui de DuckDB descend du code binaire — il se coupe par
`SET autoinstall_known_extensions=false` — celui de TimescaleDB parle de vous.

---

## 3. Deux terminaux financiers, et le contrôle commercial change le verdict

Recherche GitHub sur le nom et la description, pas sur le README — une
première requête lancée sur le README avait ramené des listes « awesome » à
500 000 étoiles, c'est-à-dire du bruit.

| Dépôt | Licence | Étoiles | Langage | Dernier commit |
| --- | --- | ---: | --- | --- |
| `gloom-sh/gloomberb` | MIT | 2 913 | TypeScript | 2026-12-11 |
| `Fincept-Corporation/FinceptTerminal` | **AGPL-3.0** | 34 674 | C++ | 2026-12-10 |

### `gloomberb` — MIT sur le client, et la donnée appartient à l'éditeur

C'est le plus proche de ce que vise la refonte du front : terminal piloté au
clavier, mnémoniques à la Bloomberg (`DES AAPL`, `GP NVDA`), panneaux,
greffons. **Sa licence MIT est réelle et elle ne vaut presque rien**, pour une
raison mesurée et non supposée :

- `src/api-client/base-url.ts` : `export const DEFAULT_API_URL = "https://api.gloom.sh";`
- `src/api-client/` contient **108 fichiers**, soit 108 familles de données qui
  passent toutes par l'hôte de l'éditeur ;
- `src/data/pro-resource-access.ts` encode une portée `pro` / `full` rattachée à
  un **compte**, et `src/` porte `account`, `auth`, `plan-access`, `plan-rules`,
  `yearly-plan`, `product-waitlist` — plus un fichier `telemetry`.

**Classement selon la grille V2 : « s'inspirer », pas « retenu ».** Le code
libre est le client d'une API qu'on n'a pas ; ce qui se reprend est la
conception de l'interaction, et elle se réimplémente sur nos données — ce que
le labo fait déjà avec sa ligne de commande et sa palette.

### `FinceptTerminal` — AGPL, donc idée seulement

34 674 étoiles, 4 956 forks, vivant. **AGPL-3.0 : la règle du poste le classe
en idée seulement**, et la clause réseau mordrait sur un terminal servi en
ligne. À lire pour ses écrans, jamais à copier.

---

## 4. Ce que les 108 familles de `gloomberb` disent de nos manques

Confrontation de sa surface de données aux 133 outils MCP du terminal. La
plupart de ses familles existent déjà chez nous — `cot`, `short-volume`
(livré hier au lot P7), `insider-signals`, `yield-curves`, `dilution`,
`revenue-breakdown`, `doe`, `equity-screener`, `ipo`, `estimate-revisions`.

Les manques qui ont une **source officielle gratuite** :

| Sa famille | Source libre correspondante | Suite donnée |
| --- | --- | --- |
| `sfc-short-positions`, `jpx-short-positions`, `exchange-short-balances` | registres FCA, Bundesanzeiger, SFC, JPX | **mesuré, voir le document dédié** |
| `taiwan-revenue` | API ouverte TWSE | mesuré ci-dessous, instantané seulement |
| `bond-trades` | TRACE de la FINRA | la page du catalogue rend **404** |
| `fx-interventions` | ministère des Finances japonais | non mesuré |
| `debt-maturities` | déductible du XBRL déjà téléchargé | **mesuré, 8 titres sur 12** |
| `supply-chain` | aucune source gratuite identifiée | écarté pour l'instant |

Ses familles `theses`, `catalysts`, `wall-summary`, `askg` produisent des
**avis** : elles tombent sous la règle « aucun verdict », comme `TradingAgents`
déjà écarté dans l'Arborescence.

### Chiffre d'affaires mensuel taiwanais — mesuré, et borné

`https://openapi.twse.com.tw/v1/opendata/t187ap05_L` rend **200**, en
`application/json`, **611 239 octets**, sans clé : **1 091 sociétés cotées, 14
champs** (chiffre du mois, du mois précédent, du même mois de l'an dernier,
variations, cumuls).

**Deux bornes, mesurées :**

1. **Toutes les lignes portent UNE SEULE période.** C'est un instantané, pas une
   série : la profondeur commencerait le jour où on la capterait.
2. **Les dates sont en calendrier ROC** : `資料年月 = 11510` est octobre 2026,
   pas octobre 115 ni 2015. L'écart est de 1 911 ans. Un `int()` naïf sur ce
   champ produit une date fausse sans rien lever.

---

## 5. Ce qui reste à faire sur cette veille

- **Les 17 vidéos YouTube** par `claude-watch`, pour extraire les dépôts cités :
  c'est l'étape 2 du protocole V2, et c'est elle qui remplira la table
  « Dépôts et sites directs », aujourd'hui vide.
- Les reels Instagram restent **non analysés**, faute d'un accès qui ne demande
  ni connexion ni contournement.
- **`debt-maturities` est MESURÉ** : 8 titres sur 12 servent un échéancier
  complet, sans aucune source neuve, et la mesure a trouvé trois pièges dont
  un qui a failli me faire écrire qu'Exxon ne publie pas le sien — c'était
  ma sonde qui court-circuitait la substitution de CIK du service.
  [`parallele-echeancier-dette.md`](parallele-echeancier-dette.md)
- Les interventions de change japonaises ne sont toujours pas mesurées.
