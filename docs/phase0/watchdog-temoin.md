# Phase 0 de la dette D4 — le témoin global ne se trompe sur RIEN, et la dette est LATENTE des deux côtés

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** de la dette D4. Trace brute et rejouable :
`docs/phase0/watchdog-temoin-mesure.md`, par
`python -m scripts.measure_watchdog_temoin` — lecture seule, deux `SELECT` sur
`scheduler_runs`. Mesures du **2026-11-09 à 21:42 UTC**.

## Ce que la file annonçait

« Le témoin de journalisation est global, donc la grâce prévue pour une mise en
service ne protège que le premier cron du projet. Un témoin par jeu rouvrirait
le trou du 2026-09-18 : il manque une troisième entrée, la date de déclaration
de la planification. »

Le mécanisme est exact. `recording_since` est bien le `min(started_at)` de toute
la table — **2026-09-19 00:27:10**, sur 131 exécutions — et
`_expected_run_observed` ne rend `null` que si ce témoin est POSTÉRIEUR à
l'heure attendue.

## 1. Il ne se trompe sur AUCUN jeu aujourd'hui : 0 verdict changerait

La mesure compare, jeu par jeu, le verdict servi et celui qu'un témoin **par
jeu** produirait — en passant son troisième argument à la fonction servie
elle-même, jamais en réimplémentant la règle.

| jeu | servi | avec un témoin par jeu | exécutions |
|---|---|---|---:|
| `analyst_estimates_capture` | True | True | 51 |
| `cvm_financial_metrics` | None | None | **0** |
| `discovery_metrics_market` | True | True | 36 |
| `discovery_metrics_market_bvmf` | **False** | **False** | 25 |
| `exclusions` | True | True | 1 |
| `fund_valuation` | True | True | 5 |
| `thirteenf_breadth` | True | True | 2 |
| `universe` | True | True | 9 |
| `universe_b3_listed` | True | True | 2 |

**Zéro verdict changerait.** La fenêtre où la grâce mord va de la création d'un
cron à son premier passage, et **aucun jeu n'y est** : `exclusions`, créé le
2026-11-08, en est sorti dès sa première exécution le jour même.

## 2. ET J'AI FAILLI CONCLURE L'INVERSE — c'est la troisième entrée elle-même qui m'a arrêté

**Première lecture, fausse, écrite puis corrigée avant publication.** En voyant
`cvm_financial_metrics` avec un `last_expected_run_at` du **2026-06-01**, **0
exécution** et un verdict `null`, j'ai conclu « un cron déclaré, muet depuis
cinq mois, et personne n'est réveillé ». C'était faux, et ce qui le montre est
exactement la grandeur que cette Phase 0 réclame : **la date de déclaration.**

Mesurée depuis l'historique git, par le commit qui ajoute chaque `Job` au
registre :

| job | déclaré le |
|---|---|
| `estimates`, `discovery_market`, `universe`, `thirteenf`, `quarterly_bulk` | 2026-09-18 |
| `cvm_bresil` | **2026-09-19** |
| `b3_market_cap` | 2026-09-23 |
| `b3_universe` | 2026-10-03 |
| `fund_valuation` | 2026-10-31 |
| `exclusions` | 2026-11-01 |

`cvm_bresil` porte le cron `0 3 1 6,12 *`. Son occurrence précédente est le
**2026-06-01**, soit **avant sa déclaration**, et la prochaine est le
**2026-12-01**. **Il n'a donc jamais eu de passage attendu depuis qu'il
existe** : son `null` est le verdict JUSTE, et l'`INDÉCIDABLE` du surveillant
l'est aussi. Rien n'a été manqué, rien n'est muet.

**Le défaut était dans ma lecture, pas dans le code** : j'ai comparé « dernier
passage attendu » et « nombre d'exécutions » sans regarder depuis quand le job
existe — c'est-à-dire en faisant à la main l'erreur que la troisième entrée
existe pour empêcher. La correction est conservée ici plutôt qu'effacée, parce
que c'est le meilleur argument pour cette entrée : **sans date de déclaration,
un lecteur humain tire la même conclusion fausse qu'une machine.**

## 3. Un témoin par jeu, seul, serait pire que l'actuel

Il ne change rien aujourd'hui (§1) et il rendrait `null` **pour toujours** un
jeu sans aucune exécution — c'est-à-dire le trou du 2026-09-18, où un service
Railway a échoué cinq fois avant que Python démarre, sans laisser une ligne. Il
ne se fait donc **qu'après** la date de déclaration, jamais avant.

## 4. La troisième entrée, et pourquoi elle doit être écrite à la main

Ce qui manque est la date à laquelle la planification a été **déclarée**. Trois
candidats, et deux sont écartés :

| candidat | verdict |
|---|---|
| la première exécution du jeu | **circulaire** : c'est précisément ce qui manque quand il n'y en a aucune |
| la date du commit qui ajoute le `Job` | **la seule mesurable aujourd'hui** (c'est le §2), mais pas disponible à la requête, et un squash ou un rebase la déplace |
| **une date écrite à côté du cron, dans le `Job`** | disponible à la requête, stable, versionnée avec ce qu'elle date |

Le prix est nommé : **c'est une déclaration humaine, donc elle peut être
oubliée.** La parade est symétrique du reste du dépôt — un test qui exige que
tout job planifié porte sa date, comme un test exige déjà
`min_interval_days < cadence < max_age_days`. Un cron ajouté sans sa date fait
rougir la suite, pas la production.

La règle devient alors lisible en une phrase : **un passage attendu APRÈS la
date de déclaration et sans exécution est un `false`, quoi qu'en dise la
journalisation** — et un passage attendu AVANT cette date est un `null`, quoi
qu'en dise la journalisation.

## 5. Ce que ça change aujourd'hui : RIEN, et c'est le résultat

Les dates de déclaration mesurées (2026-09-18 au plus tôt) et le témoin global
(2026-09-19) sont **à un jour l'un de l'autre** : c'est pourquoi aucun verdict ne
bouge. La troisième entrée ne corrige donc aucun chiffre servi — elle rend la
règle **vraie par construction** au lieu de vraie par coïncidence, et elle
protège le PROCHAIN cron créé, qui recevrait sinon un `false` le jour de sa mise
en service.

**Conséquence pour la file : D4 descend en priorité.** Elle était rangée comme
un défaut actif ; elle est latente des deux côtés, et elle ne se paiera qu'à la
prochaine création de service. Ce qui passe devant : tout ce qui se trompe
réellement.

## 6. Mesuré en passant, et ce n'est pas D4

`discovery_metrics_market_bvmf` sert **`false`** ce soir : son passage était
attendu à **21:30 UTC**, sa dernière exécution date du **2026-11-06 21:30**.
C'est un passage manqué **réel** — le témoin global comme le témoin par jeu
rendent `false`, et 25 exécutions antérieures prouvent que le service
fonctionnait. **À regarder dans Railway**, et c'est le surveillant qui a raison.

## 7. Le découpage

- **D4-a** — la date de déclaration dans le `Job`, le test qui l'exige, et la
  règle de `_expected_run_observed` réécrite pour la lire. **Ne change aucun
  verdict aujourd'hui** : elle protège le prochain cron créé.
- **D4-b** — le témoin par jeu, **après** D4-a et jamais avant.

## 8. D4-a livré — et le « ne change aucun verdict » était déjà faux (2026-11-11)

Le §7 a été écrit le 2026-11-09. Le 2026-11-10, `macro_regime_stress` est
arrivé sur `main` avec le cron `0 5 * * 5` : son passage précédent (vendredi
**2026-11-06 05:00**) précède de quatre jours sa déclaration, le témoin global
(2026-09-19) couvre l'heure, donc `/health` le servait **`false`** et le
surveillant criait `PASSAGE MANQUÉ` — exactement le cas que le §5 annonçait
« pour le prochain cron créé ».

Rejoué sur le payload MCP `health` du **2026-11-11 à 03:14 UTC**, la règle qui
lit `declared_on` change **un verdict sur onze** :

| jeu | déclaré le | servi | avec `declared_on` |
|---|---|---|---|
| `macro_regime_stress` | 2026-11-10 | **false** | **null** |
| les neuf autres jeux planifiés | 2026-09-18 → 2026-11-01 | inchangé | inchangé |

`cvm_financial_metrics` reste `null`, mais **par construction** désormais
(attendu le 2026-06-01, déclaré le 2026-09-19), plus par la coïncidence du
témoin. Les dates sont celles du §2, plus `macro_regime_stress`, mesurées par
`git log --reverse -S '"<nom>": Job(' -- app/services/scheduled_refresh.py`.

**Le jour même de la déclaration est `null`** : la date n'a pas d'heure, rien
ne dit si le passage précède l'arrivée sur `main`. **Vendredi 2026-11-13 05:00**,
si `cron-regime` n'existe toujours pas dans Railway, le verdict redevient
`false` — et c'est un vrai passage manqué.

## 9. D4-b close sans code : après D4-a, un témoin par jeu ne peut que se taire (2026-11-16)

**Le raisonnement, sur la règle servie** (`_expected_run_observed`, après
D4-a). Un `false` exige trois choses : aucune exécution depuis l'heure
attendue, une heure attendue postérieure au jour de déclaration, et une
journalisation qui couvre cette heure. Remplacer le témoin global par un
témoin **par jeu** ne touche qu'à la troisième, et seulement dans un sens :
le témoin par jeu est toujours **plus tardif** que le global (c'est un `min`
sur un sous-ensemble), donc il ne peut changer qu'un `false` en `null`,
jamais l'inverse, et il ne touche ni à un `true` ni à un `null`. Et il ne
change un `false` que pour un jeu **sans aucune exécution avant l'heure
attendue** — un cron déclaré qui n'a jamais tourné. C'est le trou du
2026-09-18 (service mort avant que Python démarre), exactement ce que le
surveillant existe pour dire. La grâce de mise en service, elle, est déjà
portée par `declared_on`.

**Mesuré sur le payload MCP `health` du 2026-11-15 à 22:59 UTC** : onze jeux,
**un seul `false`** — `macro_regime_stress`, déclaré le 2026-11-10, passage
attendu le vendredi 2026-11-13 05:00, `last_run: null`, table `no_rows` : le
service `cron-regime` n'a jamais été créé. **C'est une vraie alarme, et c'est
la seule qu'un témoin par jeu changerait : il la passerait à `null`, pour
toujours.** Les dix autres verdicts (huit `true`, `cvm_financial_metrics` et
le manuel `financial_metrics` à `null`) sont inchangés par construction.

**Décision : D4-b n'est pas faite.** Le cas est déjà épinglé par
`test_a_run_expected_AFTER_the_declaration_and_missing_is_still_FALSE`
(`tests/test_scheduled_refresh.py`) : le jour où quelqu'un rouvrirait le
témoin par jeu, ce test tomberait — et la décision à prendre est écrite ici.

## 10. Trouvé en relisant : le `last_run` d'un jeu rare sort de la fenêtre de 200 lignes (dette D11)

`_last_scheduler_runs` ne lit que les **200 dernières** lignes de
`scheduler_runs`, toutes jeux confondus, et en déduit le dernier passage de
chacun. Un jeu absent de ces 200 lignes sort `last_run: null` — **et la règle
le lit comme « aucune exécution »** : heure attendue après la déclaration,
témoin global ancien, donc `false`. Un cron qui a tourné à l'heure serait
accusé d'avoir manqué son passage, et le surveillant crierait `PASSAGE MANQUÉ`.

Ce qui le rend daté et pas théorique, au payload du 2026-11-15 :

- `universe` (trimestriel) vit sur une ligne du **2026-10-11** ; prochain
  passage le **2027-01-01**. `thirteenf` sur une ligne du **2026-09-19**.
  Le témoin global est lui-même du 2026-09-19, et ces deux lignes sont encore
  servies : **la table compte aujourd'hui moins de 200 lignes**, rien n'est
  encore tombé.
- Les crons servis écrivent environ **23 lignes par semaine** (`estimates` 7,
  `discovery_market` 5, `b3_market_cap` 5, `fund_valuation` 5, `exclusions` 1),
  plus les passages forcés. **Estimation, pas mesure** : le nombre de lignes
  n'est pas servi, et 131 lignes étaient comptées le 2026-11-09. À ce rythme,
  la ligne d'`universe` sort de la fenêtre **vers la mi-décembre 2026**, et
  `universe` est servi `false` jusqu'au 2027-01-01 ; `thirteenf`, après son
  passage du 2026-12-12, sortirait vers février et resterait `false` jusqu'au
  2027-03-12. Une fenêtre de 200 lignes couvre environ huit semaines ;
  tout cron trimestriel la dépasse à chaque trimestre.

Correction à faire (D11, une PR) : lire le dernier passage **par jeu** —
`max(started_at)` groupé par `dataset`, puis la ligne correspondante — au
lieu de replier les 200 dernières lignes. Portable SQLite et Postgres, borné
par le nombre de jeux et non par l'historique. Le test : un jeu dont la
dernière ligne est précédée de plus de 200 lignes d'autres jeux doit garder
son `last_run`.
