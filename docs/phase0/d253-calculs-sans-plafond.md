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

## 4. F47 — `xirr` est LINÉAIRE, et c'est la boucle d'événements son défaut

| flux | secondes |
|---:|---:|
| 15 | 0,0026 |
| 150 | 0,0232 |
| 1 500 | 0,1580 |
| 15 000 | **1,6833** |

**Le coût est LINÉAIRE** (×10 de flux → ×6,8 à ×10,7 de temps), contrairement
aux trois précédents : les 400 passes de bissection sont une constante. Il n'y a
donc **rien à rendre linéaire** — l'audit a raison sur le symptôme (1,68 s), pas
sur la forme. Le remède est un `asyncio.to_thread`.

### 4 bis. Ce que coûte un thread, et ce qu'il évite — lot 2

```
aller-retour to_thread sur un appel vide, 400 fois :
  médiane 0,12 ms   p95 0,24 ms
plancher de la machine (la même boucle voisine, AUCUN calcul) : 15,3 ms
```

Retard maximal d'une requête **voisine** pendant un calcul pur :

| calcul | sur la boucle | en thread | rapport |
|---:|---:|---:|---:|
| 0,1 s | 99 ms | **31 ms** | ×3 |
| 0,5 s | 499 ms | **47 ms** | ×11 |
| **1,7 s** | **1 699 ms** | **47 ms** | **×36** |

**Le thread ne libère PAS la boucle, et le dire importe plus que le gain.** Le
GIL reste : un calcul Python pur dans un thread continue de le tenir entre deux
changements de contexte, et c'est ce qui explique les 15 à 31 ms **au-dessus du
plancher**. Ce que le thread change, c'est la NATURE du retard — d'un temps
proportionnel au calcul à une constante d'une trentaine de millisecondes. Sur
1,7 s, cela fait passer une requête voisine de « inutilisable » à
« imperceptible » ; cela ne rend pas le calcul gratuit.

Le prix d'entrée (0,12 ms de médiane) est **quatre ordres de grandeur** sous le
calcul qu'il déporte au pire cas, et deux ordres sous le cas courant mesuré
(2,6 ms à 15 flux). Il n'y a donc pas de seuil à partir duquel il vaudrait mieux
rester sur la boucle, et aucune branche conditionnelle n'a été écrite.

### 4 ter. F51 était DÉJÀ hors de la boucle, et c'est l'audit qui se trompe

`RiskService.compute` délègue tout `_assemble` — dont
`pairwise_session_counts` — à `asyncio.to_thread`, **et le faisait avant D253**.
Sur les neuf constats de D253, c'est le seul dont cette moitié-là était déjà
traitée. Le dire vaut mieux que de « corriger » ce qui l'était ; un test
l'épingle, pour qu'un retour en arrière morde.

## 5. LOT 3 — deux balayages qu'AUCUN des neuf constats ne nomme

Trouvés **en mesurant, pas en relisant l'audit**. Les deux vivent dans
`portfolio_performance`, un module que D253 ne cite pas.

| fonction | ce qu'elle faisait | avant | après | gain |
|---|---|---:|---:|---:|
| `risk_free_by_period` | avance **jour calendaire par jour calendaire** et reparcourt toute la série €STR à chaque jour | 0,0639 s (2 000 séances) | **0,0024 s** | **×27** |
| `benchmark_eur_levels` | lit **deux séries par séance** du calendrier, chacune parcourue entière | 0,2161 s (4 000 séances) | **0,0049 s** | **×44** |

Le gain **croît avec la taille** (×4 à 250 séances, ×27 à 2 000 ; ×5 puis ×44) :
c'est la signature du terme quadratique qui disparaît. Après correction, les deux
sont strictement linéaires.

**Le AVANT est rejouable** : la version naïve est recopiée dans le script de
mesure, à côté de la version en service. Un chiffre d'avant qui ne vit que dans
un document se périme sans qu'on le sache.

### 5 bis. Et le même report est écrit TROIS fois dans le dépôt

| écriture | module | borne de report |
|---|---|---|
| `_carry` | `portfolio_history` | `MAX_CARRY_FORWARD_DAYS`, en dur |
| `close_on_or_before` | `risk_metrics` | `max_days`, en paramètre |
| `close_on_or_before` | `portfolio_stress` | aucune |

La doctrine du dépôt interdit deux implémentations d'un même ajustement — « deux
implémentations du même ajustement divergeraient sur le cas limite sans qu'aucun
test ne casse ». **Ces trois-là existaient avant D253**, et le correctif a dû
être écrit trois fois.

Les unifier demande de déplacer une fonction partagée par cinq modules et de
trancher trois contrats de borne : c'est un lot à soi seul, et il est nommé comme
tel plutôt que bâclé ici. En attendant,
`tests/test_d253_trois_reports.py::test_les_trois_ecritures_du_report_disent_la_MEME_chose`
les confronte sur le même corps d'entrées, bornes neutralisées — **c'est lui qui
empêche la divergence**, et il délimite explicitement où la comparaison vaut (là
où `_carry` ne refuse pas).

### 5 ter. F50 — la mémoire, et pourquoi `period="max"` n'est PAS à réduire

| séances | années | par position | 50 positions |
|---:|---:|---:|---:|
| 250 | 1 | 46 Ko | 2 Mo |
| 2 520 | 10 | 420 Ko | 20 Mo |
| 6 300 | 25 | 1 265 Ko | 62 Mo |
| **16 000** | **64** | **2 902 Ko** | **142 Mo** |

`/portfolio/stress/historical` charge `period="max"` **entier** pour chaque
position ouverte et garde deux dictionnaires par ligne. Rien ne plafonne le
nombre de positions.

**`period="max"` n'est pas le levier**, et le code dit pourquoi : « la première
séance lue EST la première séance servie par la source. C'est la seule raison
pour laquelle cette déduction est licite ICI. » Réduire la période ferait mentir
`first_session`. **La borne qui reste à poser porte donc sur le NOMBRE DE
POSITIONS** — la même question que F51, et elle appartient au lot des bornes à
l'écriture.

Le balayage secondaire de ce module (`close_on_or_before`, deux appels par
épisode et par ligne, trois épisodes) a été rendu dichotomique au passage : il
était **linéaire**, mesuré à 0,28 s pour 50 lignes de 16 000 séances, donc pas la
cause du constat — mais il partage le lecteur corrigé et ne pouvait pas rester en
arrière.

## 6. LOT 4 — les bornes à l'écriture, et une règle que le dépôt s'appliquait à moitié

### 6.1 F40 — le change est résolu AVANT la purge, et cette règle était déjà écrite

`/transactions/bulk` porte cette règle depuis la PR #58, et la présente comme
« **la leçon de `/import`**, appliquée avant d'en avoir eu besoin ». **Elle
n'avait jamais été appliquée à `/import` lui-même.** La boucle d'écriture
appelait la BCE ligne par ligne, APRÈS le `delete`, donc avec la transaction
ouverte et la table déjà vide pendant tout le temps du réseau.

| mesuré le 2026-12-25 | valeur |
|---|---:|
| poids d'un classeur de 10 000 lignes | **345 Ko** (xlsx = XML compressé, ~35 o/ligne) |
| poids de 50 000 lignes | 1,7 Mo |
| pire cas d'appels BCE successifs, purge faite | **10 000** |

**Ce n'est donc pas la taille du fichier qu'il faut borner** : un envoi de
345 Ko suffit à tenir la seule table non reconstructible du dépôt vidée pendant
des minutes. Deux corrections :

1. **Une pré-passe `_resoudre_les_changes` avant la purge**, qui déduplique les
   dates et ne juge rien (une date illisible reste refusée par la boucle, avec
   son message et son compteur — dupliquer le jugement ferait deux comptes à
   tenir). Après elle, la boucle d'écriture ne touche plus le réseau.
2. **`MAX_IMPORT_ROWS = 10_000`, la MÊME valeur que `MAX_BULK_ROWS`**, et c'est
   la raison de sa valeur : les deux routes écrivent dans la même table, et une
   borne qui ne vaudrait que pour l'une ne borne rien. Les constantes restent
   séparées (un service ne dépend pas d'une route) et **un test vérifie qu'elles
   restent égales** — c'est la garantie, là où un import ne serait qu'un
   raccourci.

Le garde-fou est **prouvé en le cassant** : la pré-passe retirée,
`test_le_change_est_resolu_AVANT_la_purge` échoue en nommant le journal.

### 6.2 F62 — `id` borné par la COLONNE, et SQLite ne le reproduit pas

`TransactionIn.id` était `gt=0` et **rien en haut**. Mesuré sur
`Transaction.__table__.c.id` : la colonne est un **`INTEGER`** Postgres, donc
**2 147 483 647** au maximum.

**La borne est STRICTE, et c'est la conséquence qui le décide.** Un `id` ÉGAL au
maximum est stockable — mais la route recale ensuite la séquence dessus
(`sequence_reset_to`), et le `nextval` suivant dépasse la colonne. C'est la
transaction d'**après** qui échoue, définitivement, loin de sa cause : le piège
de `setval` que la restauration documente déjà, poussé d'un cran.

| `id` proposé | réponse |
|---:|---|
| 2 147 483 646 | accepté |
| **2 147 483 647** | **refusé (422)** |
| 2 147 483 648 | refusé (422) |
| 9 223 372 036 854 775 807 | refusé (422) |

**SQLite, le moteur des tests, ne reproduit PAS cette contrainte** : il accepte
des entiers 64 bits. Aucun test ne peut donc faire échouer la production par ce
chemin — **la borne est la seule garde**, et c'est pour cela qu'elle est écrite
dans le modèle plutôt que laissée à la base. Un test épingle cette mesure plutôt
que de vérifier un comportement qu'il ne peut pas provoquer.

Et la première question d'une garde neuve est ce qu'elle casse : **les deux
lignes réelles du dump rejouées passent**.

### 6.3 Ce que le lot 4 NE fait pas, et pourquoi

| constat | état | raison |
|---|---|---|
| **F34 profondeur** | **non fait** | refuser un ordre antérieur à la première séance cotée demande une lecture RÉSEAU par ticker **dans la validation** ; aucune borne non-réseau n'est non arbitraire, et une borne arbitraire refuserait une saisie juste |
| **F39** | non fait | `scripts/snapshot_estimates.py` est un script manuel ou de cron, pas une route : sa borne n'est pas un contrat d'API et appartient au lot des scripts |
| **F50, F51** | non fait | la borne porte sur le **nombre de positions**, pas sur la profondeur (cf. §5 ter) : c'est une décision de produit, pas une correction |

## 7. Ce que ces lots ne touchent pas

| constat | ce qu'il demande | pourquoi pas ici |
|---|---|---|
| F39 | écriture par lots du job d'estimations | chemin d'écriture, pas de lecture |
| F40 | plafond de lignes à l'import Excel | idem |
| F50 | plafond de positions sur le stress | idem |
| F62 | borner `id` à la restauration | idem |
| F34 (profondeur) | refuser un ordre antérieur à la première séance | garde de saisie |

Les quatre derniers sont des **bornes à l'écriture**, et une borne change le
contrat de l'API : elle se livre avec ses refus nommés et ses codes, dans un lot
qui ne fait que ça.

## 8. La garantie, et comment elle est vérifiée

`tests/test_d253_balayages_quadratiques.py` (12 tests) compare chaque version en
service à une **réimplémentation naïve recopiée dans le fichier de test** — celle
d'avant — sur des entrées tirées au hasard avec une graine fixe. Comparer à des
valeurs écrites à la main n'aurait vérifié que ma propre recopie de mes attentes.

Le fichier de test ne chronomètre **rien** : un test qui mesure le temps devient
rouge le jour où la machine d'intégration est chargée.
