# Phase 0 de la dette D4 — le témoin global ne se trompe sur RIEN aujourd'hui, et le vrai trou est ailleurs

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
l'heure attendue. Un cron créé aujourd'hui reçoit donc `false` à son premier
passage attendu, et non `null`.

## 1. Mais il ne se trompe sur AUCUN jeu aujourd'hui : 0 verdict changerait

La mesure compare, jeu par jeu, le verdict servi et celui qu'un témoin **par
jeu** produirait — en passant son troisième argument à la fonction servie
elle-même, jamais en réimplémentant la règle.

| jeu | servi | avec un témoin par jeu | exécutions |
|---|---|---|---:|
| `analyst_estimates_capture` | True | True | 51 |
| `cvm_financial_metrics` | **None** | **None** | **0** |
| `discovery_metrics_market` | True | True | 36 |
| `discovery_metrics_market_bvmf` | **False** | **False** | 25 |
| `exclusions` | True | True | 1 |
| `fund_valuation` | True | True | 5 |
| `thirteenf_breadth` | True | True | 2 |
| `universe` | True | True | 9 |
| `universe_b3_listed` | True | True | 2 |

**Zéro verdict changerait.** La raison est arithmétique : chaque jeu qui a des
exécutions a sa PREMIÈRE antérieure à son dernier passage attendu — la fenêtre
où la grâce mord est celle qui va de la création d'un cron à son premier
passage, et **aucun jeu n'y est en ce moment**. `exclusions`, créé le
2026-11-08, en est sorti dès sa première exécution le jour même.

**Conséquence pour la file** : D4 est un défaut **latent**, pas actif. Il
produira un faux `false` au prochain cron créé, le jour de sa mise en service,
et pas avant. Ce n'est pas une raison de ne pas le corriger — c'est une raison
de ne pas le corriger AVANT ce qui se trompe réellement.

## 2. Et un témoin par jeu ne serait PAS la correction

Il ne change rien aujourd'hui (§1) et il rendrait muet le seul cas qui crie
déjà : un jeu sans aucune exécution resterait `null` **pour toujours**, puisque
son témoin propre serait `None`. C'est exactement le trou du 2026-09-18, où un
service Railway a échoué cinq fois avant que Python démarre, sans laisser une
ligne.

## 3. LE VRAI TROU EST VIVANT, et il est mesurable : `cvm_financial_metrics`

| | |
|---|---|
| cron déclaré | `0 3 1 6,12 *` |
| dernier passage attendu | **2026-06-01T03:00Z**, il y a plus de cinq mois |
| exécutions enregistrées | **0** |
| ce que `/health` sert | `expected_run_observed: null`, `last_run: null` |

Un cron **déclaré dans la configuration**, attendu depuis cinq mois, qui n'a
jamais journalisé une ligne — et `/health` répond « indécidable », donc le
surveillant le classe `INDÉCIDABLE` et personne n'est réveillé. Le jeu n'est pas
périmé pour autant (`age_days: 51` pour un seuil de 200), donc l'alerte de
péremption ne prendra pas le relais avant longtemps.

**Aucun schéma de témoin ne répare ça**, et c'est le point que la file avait
anticipé : rien dans les DONNÉES ne distingue « ce cron n'a jamais tourné parce
que son service n'existe pas » de « ce cron n'a jamais tourné parce que la
journalisation a commencé après ». La différence n'est pas observable, elle doit
être **DÉCLARÉE**.

## 4. La troisième entrée, et pourquoi elle doit être écrite à la main

Ce qui manque est **la date à laquelle la planification a été déclarée** — c'est
à dire le jour où le service a été créé sur Railway. Trois candidats, mesurés ou
écartés :

| candidat | verdict |
|---|---|
| la première exécution du jeu | **circulaire** : c'est précisément ce qui manque quand il n'y en a aucune |
| la date du commit qui ajoute le cron à `config.py` | lisible par `git log`, mais **pas à la requête** — et un rebase ou un squash la déplace |
| **une date écrite à côté du cron, dans `config.py`** | la seule qui soit disponible à la requête, stable, et versionnée avec ce qu'elle date |

Le prix est nommé : **c'est une déclaration humaine**, donc elle peut être
oubliée. La parade est symétrique du reste du dépôt — un test qui exige que tout
job planifié porte sa date de déclaration, comme un test exige déjà que
`min_interval_days < cadence < max_age_days` pour chacun. Un cron ajouté sans sa
date fait rougir la suite, et non la production.

Avec cette troisième entrée, la règle devient lisible en une phrase : **un
passage attendu après la date de déclaration et sans exécution est un `false`,
quoi qu'en dise la journalisation.** `cvm_financial_metrics` passerait alors de
`null` à `false`, et c'est le verdict juste.

## 5. Mesuré en passant, et à ne pas confondre avec D4

`discovery_metrics_market_bvmf` sert **`false`** ce soir : son passage était
attendu à **21:30 UTC**, sa dernière exécution date du **2026-11-06 21:30** —
donc un passage manqué, réel, que le surveillant signalera. Ce n'est pas un faux
positif de D4 : le témoin global comme le témoin par jeu rendent `false`, et 25
exécutions antérieures prouvent que le service fonctionnait. **À regarder dans
Railway**, pas ici.

## 6. Le découpage

- **D4-a** — la troisième entrée : une date de déclaration par job planifié dans
  `config.py`, le test qui l'exige, et la règle de `_expected_run_observed`
  réécrite pour la lire. C'est ce qui fait passer `cvm_financial_metrics` de
  muet à `false`.
- **D4-b** — le témoin par jeu, **après** D4-a et pas avant : seul, il ne change
  rien et il rend muet le cas de D4-a. Avec la date de déclaration, il devient
  une précision sans risque.
