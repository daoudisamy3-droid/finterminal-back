# D253 — le coût réel des calculs de portefeuille sans plafond

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
MESURES, et `docs/d253-balayages-quadratiques.md` celui de la décision.

Rejouable, sans réseau et sans base :

```bash
PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
    -m scripts.measure_d253_calculs_sans_plafond
```

Mesuré le **2026-12-25**, base `bb6ea696`, sur le poste de Daoudi. Les quatre
fonctions sont pures ; leurs entrées sont construites par le script, avec une
graine fixe.

## 0. Ce que la mesure cherche, et ce qu'elle ne cherche pas

Pas « est-ce lent » — un chiffre isolé sur une machine ne dit rien. **La FORME de
la courbe** : si doubler la taille double le temps, le coût est linéaire et se
supporte ; s'il le quadruple, chaque ligne de plus coûte plus cher que la
précédente, et il existe une taille où l'API gèle. C'est le rapport entre deux
tailles qui tranche.

Et **la taille n'est bornée par rien aujourd'hui** : aucun plafond de lignes ni
de positions à l'écriture, `POST /transactions/bulk` accepte 10 000 lignes par
appel, et les bornes de date de la saisie vont de **1970 à demain**. Les tailles
hautes ne décrivent donc pas le portefeuille de Daoudi (une quinzaine d'ordres,
cinq lignes, tout sous 3 ms) : elles décrivent ce que l'API ferait si quelqu'un
écrivait ces lignes, ce que rien n'empêche.

## 1. F34 et F138 — la courbe de valeur, `build_history`

La fonction boucle sur `calendrier × lignes détenues`. Dans cette boucle,
`_carry` cherchait le dernier jour coté avant `when` **en parcourant toute la
série**, et `_held_on` cherchait la quantité **en parcourant tous les pas**.
Un jour manquant dans la série de change suffit à déclencher le balayage, et la
BCE ne cote pas les jours fériés : le cas est la règle, pas l'exception.

Profondeur, 5 lignes, 15 ordres, un trou de change sur deux :

| séances | années | avant | après | gain |
|---:|---:|---:|---:|---:|
| 1 000 | 4 | 0,025 s | **0,010 s** | ×2,5 |
| 2 000 | 8 | 0,078 s | **0,014 s** | ×5,6 |
| 4 000 | 16 | 0,244 s | **0,029 s** | ×8,4 |
| 8 000 | 32 | **0,889 s** | **0,098 s** | **×9,1** |

Avant : doubler la profondeur multipliait le temps par **3,1 à 3,6**, donc un
exposant de l'ordre de 1,7 — superlinéaire, confirmé sur quatre paliers. Après :
×1,4 puis ×2,1 puis ×3,4.

**Le ×3,4 du dernier palier est nommé et non caché** : un terme superlinéaire
subsiste à très grande profondeur (la construction des 8 000 points et de leurs
listes), et la dichotomie ne l'enlève pas. Le remède à la PROFONDEUR n'est pas
algorithmique, c'est de refuser un ordre antérieur à la première séance cotée —
lot suivant de D253.

## 2. F48 — le rapprochement des dividendes, `reconcile_ticker`

Pour **chaque** détachement, `_quantity_held_on` reparcourait **toutes** les
transactions du ticker. Produit `détachements × transactions`, dans `/summary`,
donc sur le chemin de lecture le plus fréquent de l'application.

| détachements | transactions | avant | après | gain |
|---:|---:|---:|---:|---:|
| 40 | 15 | 0,0005 s | **0,0001 s** | ×5 |
| 80 | 150 | 0,0072 s | **0,0003 s** | ×24 |
| 160 | 1 500 | 0,1161 s | **0,0016 s** | ×73 |
| 160 | 15 000 | **0,9030 s** | **0,0146 s** | **×62** |

Avant : ×20 de taille donnait **×15 à ×16** de temps — quadratique net.

**Ce qui autorise le cumul, et il fallait le vérifier avant de l'écrire :** le
facteur de split s'applique à la date de la **transaction**, jamais à la date
où l'on regarde. La quantité ajustée de chaque ordre est donc une constante, et
une somme cumulée est licite. Si le facteur dépendait du jour d'examen, aucun
cumul n'aurait été possible.

**Ce que ça change, mesuré plutôt que tu :** la somme se fait désormais dans
l'ordre des **dates**, là où le balayage la faisait dans l'ordre de la liste.
Deux ordres de sommation flottante peuvent différer sur les derniers bits.
Mesuré sur **26 800 comparaisons** avec des quantités fractionnaires (le pire
cas ; des nombres d'actions entiers s'additionnent exactement) :

```
écart absolu maximal : 1,1368683772161603e-12
```

Le seuil de décision en aval est `_EPS_QUANTITY = 1e-9`, soit **880 fois plus
grand** que l'écart observé. Le tri est **stable** : à date égale, l'ordre de la
liste est conservé, donc deux ordres du même jour s'additionnent comme avant.

## 3. F51 — les séances par paire, `pairwise_session_counts`

La fonction construisait **deux ensembles par paire**, donc `n−1` fois le même
ensemble pour une ligne donnée.

| lignes | paires | avant | après | gain |
|---:|---:|---:|---:|---:|
| 5 | 10 | 0,0016 s | **0,0012 s** | ×1,3 |
| 10 | 45 | 0,0066 s | **0,0054 s** | ×1,2 |
| 20 | 190 | 0,0294 s | **0,0222 s** | ×1,3 |
| 40 | 780 | 0,1139 s | **0,0890 s** | ×1,3 |
| 80 | 3 160 | **0,4928 s** | **0,3377 s** | ×1,5 |

**Le gain est modeste, et il faut le dire ainsi.** Seule la CONSTRUCTION
redondante des ensembles disparaît ; les `n(n−1)/2` intersections restent, et
elles sont inévitables tant que la réponse porte un compte par paire — ce qu'elle
porte pour une raison mesurée (« une intersection globale de 1 234 séances peut
cacher une paire à 300 »). Doubler les lignes coûte toujours ×3,8 à ×4,1.

**Le vrai remède ici est un PLAFOND de positions**, pas une réécriture : le lot
suivant de D253.

## 4. F47 — `xirr`, et pourquoi il n'est PAS corrigé dans ce lot

| flux | secondes |
|---:|---:|
| 15 | 0,0026 |
| 150 | 0,0232 |
| 1 500 | 0,1580 |
| 15 000 | **1,6833** |

**Le coût est LINÉAIRE** (×10 de flux → ×6,8 à ×10,7 de temps), contrairement
aux trois précédents : les 400 passes de bissection sont une constante. Il n'y a
donc **rien à rendre linéaire** — l'audit a raison sur le symptôme (1,68 s), pas
sur la forme. Le remède n'est pas un algorithme mais un `asyncio.to_thread` :
1,68 s de calcul pur sur la boucle d'événements bloque **toutes** les requêtes en
vol, pas seulement celle qui calcule. C'est un changement de chaîne d'appel
asynchrone, dans `/summary` et `/benchmark`, et il mérite son propre lot.

## 5. Ce que ce lot ne touche pas

| constat | ce qu'il demande | pourquoi pas ici |
|---|---|---|
| F47 | `asyncio.to_thread` | changement de chaîne d'appel asynchrone, pas d'algorithme |
| F39 | écriture par lots du job d'estimations | chemin d'écriture, pas de lecture |
| F40 | plafond de lignes à l'import Excel | idem |
| F50 | plafond de positions sur le stress | idem |
| F62 | borner `id` à la restauration | idem |
| F34 (profondeur) | refuser un ordre antérieur à la première séance | garde de saisie |

Les quatre derniers sont des **bornes à l'écriture**, et une borne change le
contrat de l'API : elle se livre avec ses refus nommés et ses codes, dans un lot
qui ne fait que ça.

## 6. La garantie, et comment elle est vérifiée

`tests/test_d253_balayages_quadratiques.py` (12 tests) compare chaque version en
service à une **réimplémentation naïve recopiée dans le fichier de test** — celle
d'avant — sur des entrées tirées au hasard avec une graine fixe. Comparer à des
valeurs écrites à la main n'aurait vérifié que ma propre recopie de mes attentes.

Le fichier de test ne chronomètre **rien** : un test qui mesure le temps devient
rouge le jour où la machine d'intégration est chargée.
