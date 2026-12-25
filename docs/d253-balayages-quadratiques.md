# D253, premier lot — trois balayages quadratiques deviennent linéaires

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Les mesures sont dans `docs/phase0/d253-calculs-sans-plafond.md`,
rejouables par `python -m scripts.measure_d253_calculs_sans_plafond`.

## Le problème, tel que l'audit l'a posé et tel que la mesure l'a corrigé

L'audit sécurité du 2026-12-19 range neuf constats sous D253 sous le titre « des
calculs de portefeuille sans plafond qui gèlent l'API ». La mesure confirme le
symptôme et **corrige la forme sur l'un d'eux** : `xirr` (F47) n'est pas
quadratique, il est strictement linéaire, et son problème n'est donc pas un
algorithme mais la boucle d'événements. Ce lot ne le touche pas, et dit pourquoi.

Trois fonctions, elles, sont bien quadratiques, et c'est mesuré sur quatre
paliers chacune :

| fonction | constat | forme mesurée AVANT | pire cas mesuré | après |
|---|---|---|---:|---:|
| `build_history` | F34, F138 | doubler la profondeur → **×3,1 à ×3,6** | 0,889 s | **0,098 s** |
| `reconcile_ticker` | F48 | ×20 de taille → **×15 à ×16** | 0,903 s | **0,0146 s** |
| `pairwise_session_counts` | F51 | doubler les lignes → **×3,9 à ×4,4** | 0,493 s | **0,338 s** |

## Trois décisions

**1. La dichotomie, pas le cache.** `_carry` et `_held_on` cherchaient un
prédécesseur en parcourant toute la série. Les dates sont désormais triées **une
fois par série**, hors de la boucle, et passées en paramètre. Un cache de module
indexé sur l'objet aurait tenu aussi — et aurait vieilli en silence le jour où
deux séries différentes se seraient retrouvées à la même adresse mémoire. Le
paramètre reste **optionnel** pour ne casser aucun appelant, jamais pour qu'un
appelant s'en dispense : sans lui, la fonction retombe sur un tri à l'appel, même
réponse et coût revenu.

**2. Le cumul n'est licite que parce que le split est daté de la TRANSACTION.**
Dans `reconcile_ticker`, le facteur de split s'applique à la date de l'ordre, pas
à la date où l'on regarde : la quantité ajustée de chaque ordre est donc une
constante, et une somme cumulée rend le même résultat. **Cette propriété a été
vérifiée avant d'écrire le cumul, pas après.** Si le facteur dépendait du jour
d'examen, le balayage aurait dû rester.

Conséquence assumée et **mesurée** : la somme se fait dans l'ordre des dates, là
où le balayage la faisait dans l'ordre de la liste. Deux ordres de sommation
flottante diffèrent sur les derniers bits. Sur 26 800 comparaisons avec des
quantités fractionnaires, l'écart maximal vaut **1,14e-12**, contre un seuil de
décision en aval de `1e-9` — 880 fois plus grand. Le tri est **stable**, donc
deux ordres du même jour s'additionnent exactement comme avant.

**3. `pairwise_session_counts` garde ses `n(n−1)/2` paires.** Seule la
construction redondante des ensembles disparaît (deux par paire, donc `n−1` fois
le même pour une ligne). Les intersections restent, parce que la réponse porte un
compte **par paire** pour une raison mesurée : une intersection globale de 1 234
séances peut cacher une paire à 300. Le gain est donc modeste — ×1,2 à ×1,5 — et
il est annoncé comme tel.

## Ce que ce lot ne fait pas, et ce n'est pas un oubli

| constat | ce qu'il demande | pourquoi un autre lot |
|---|---|---|
| F47 | `asyncio.to_thread` sur `xirr` | chaîne d'appel asynchrone de `/summary` et `/benchmark` |
| F34 (profondeur) | refuser un ordre antérieur à la première séance cotée | garde de saisie, donc refus nommé et code HTTP |
| F39 | écriture par lots du job d'estimations | chemin d'écriture |
| F40 | plafond de lignes à l'import Excel | chemin d'écriture |
| F50 | plafond de positions sur le stress historique | chemin d'écriture |
| F62 | borner `id` à la restauration | chemin d'écriture |

**Les bornes à l'écriture changent le contrat de l'API** : chacune se livre avec
son refus nommé et son code, dans un lot qui ne fait que ça. Les mélanger à une
réécriture algorithmique rendrait impossible de dire, en cas de régression,
laquelle des deux moitiés l'a causée.

Et pour deux des trois fonctions corrigées ici, **la borne est le vrai remède** :
la profondeur de `build_history` et le nombre de positions de
`pairwise_session_counts` restent les variables qui décident du coût. Ce lot rend
le coût supportable là où il était explosif ; il ne le plafonne pas.

## La garantie

Le nombre servi ne bouge pas. `tests/test_d253_balayages_quadratiques.py`
(12 tests) compare chaque version en service à une **réimplémentation naïve
recopiée dans le fichier de test** — celle d'avant — sur des entrées tirées au
hasard avec une graine fixe. Comparer à des valeurs écrites à la main n'aurait
vérifié que la recopie de mes propres attentes.

Le fichier de test ne chronomètre rien : un test qui mesure le temps devient
rouge le jour où la machine d'intégration est chargée. Les chiffres vivent dans
la Phase 0, rejouable.
