# D253 — les balayages, la boucle d'événements, deux défauts hors audit, et les bornes à l'écriture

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

## Lot 2 — les calculs lourds quittent la boucle d'événements (F47)

Trois appels purs et coûteux passent désormais par `asyncio.to_thread` dans
`portfolio_service` : `build_xirr_payload` (le cas F47), `build_history` et
`compare_to_benchmark` (qui simule la ligne de l'indice séance par séance **et**
calcule deux XIRR). C'est l'idiome déjà en place dans le même module pour
`build_performance`, `build_bridge` et `build_active_contribution` — les trois
nouveaux le rejoignent au lieu d'inventer une seconde façon de faire.

**Mesuré, et le résultat tempère l'attente.** Retard maximal d'une requête
voisine pendant un calcul pur :

| calcul | sur la boucle | en thread | rapport |
|---:|---:|---:|---:|
| 0,1 s | 99 ms | 31 ms | ×3 |
| 0,5 s | 499 ms | 47 ms | ×11 |
| **1,7 s** | **1 699 ms** | **47 ms** | **×36** |

**Le thread ne libère PAS la boucle, et c'est la phrase qui compte.** Le GIL
reste : un calcul Python pur continue de le tenir entre deux changements de
contexte, d'où les 15 à 31 ms au-dessus du plancher de la machine (15,3 ms, dû à
la granularité du minuteur Windows). Ce que le thread change, c'est la NATURE du
retard — d'un temps **proportionnel au calcul** à une **constante** d'une
trentaine de millisecondes. Il ne rend pas le calcul gratuit ; il empêche un
calcul long de prendre l'API en otage.

Le prix d'entrée est de **0,12 ms** de médiane sur 400 allers-retours, soit
quatre ordres de grandeur sous le calcul déporté au pire cas et deux sous le cas
courant (2,6 ms à 15 flux). **Aucune branche conditionnelle n'a donc été
écrite** : il n'existe pas de taille à partir de laquelle il vaudrait mieux
rester sur la boucle.

**Et F51 n'avait pas besoin de ce lot : il en était déjà sorti.**
`RiskService.compute` déléguait tout `_assemble` — dont
`pairwise_session_counts` — à un thread **avant D253**. Sur les neuf constats,
c'est le seul dont cette moitié-là était déjà traitée. Un test l'épingle plutôt
que de laisser un futur retour en arrière passer en silence.

Le chemin dégradé `build_performance([], [], …)` reste appelé **en direct, et
c'est délibéré** : il ne parcourt rien. L'inscrire dans la liste des appels à
déporter aurait payé un thread pour construire un payload vide.

## Lot 3 — deux balayages que l'audit ne nomme pas, et trois écritures du même report

Ils ont été trouvés **en mesurant, pas en relisant les neuf constats** : les deux
vivent dans `portfolio_performance`, un module que D253 ne cite pas.

| fonction | ce qu'elle faisait | avant | après | gain |
|---|---|---:|---:|---:|
| `risk_free_by_period` | avance **jour calendaire par jour** et reparcourt toute la série €STR à chaque jour | 0,0639 s (2 000 séances) | **0,0024 s** | **×27** |
| `benchmark_eur_levels` | lit **deux séries par séance** du calendrier, chacune entière | 0,2161 s (4 000 séances) | **0,0049 s** | **×44** |

Le gain **croît avec la taille** (×4 à 250 séances contre ×27 à 2 000) : c'est la
signature du terme quadratique qui s'en va. Les deux sont strictement linéaires
après correction, et **le AVANT reste rejouable** — la version naïve est recopiée
dans le script de mesure à côté de celle en service, parce qu'un chiffre d'avant
qui ne vit que dans un document se périme sans qu'on le sache.

### Le même report est écrit TROIS fois, et c'est nommé plutôt que bâclé

| écriture | module | borne de report |
|---|---|---|
| `_carry` | `portfolio_history` | `MAX_CARRY_FORWARD_DAYS`, en dur |
| `close_on_or_before` | `risk_metrics` | `max_days`, en paramètre |
| `close_on_or_before` | `portfolio_stress` | aucune |

La doctrine du dépôt interdit deux implémentations d'un même ajustement. Ces
trois-là **existaient avant D253**, et le correctif a donc dû être écrit trois
fois — ce qui est précisément le coût que la doctrine annonce.

Les unifier demande de déplacer une fonction partagée par cinq modules et de
trancher trois contrats de borne. **Ce n'est pas fait ici, et ce n'est pas un
oubli** : c'est un lot à soi seul, inscrit comme tel. En attendant, un test les
confronte sur le même corps d'entrées, bornes neutralisées, et **délimite
explicitement où la comparaison vaut** — là où `_carry` ne refuse pas ; au-delà,
c'est `stress` qui sert une clôture que les deux autres taisent, et c'est un fait,
pas un désaccord.

**Lot 5 (2027-01-01) : l'écriture est unique.** `app/services/report_cloture.py`
porte `derniere_cloture` et `dates_triees` ; les trois noms restent et délèguent,
chacun passant SA borne (`MAX_CARRY_FORWARD_DAYS`, `max_days`, aucune) et gardant
SA forme de retour. **Les trois contrats de borne ne sont donc pas tranchés, ils
sont conservés** : unifier les bornes changerait des valeurs servies, c'est une
autre question. Un module à part, parce que `risk_metrics` importe
`portfolio_history` : l'écriture ne pouvait vivre dans aucun des deux sans import
circulaire. Mesure rejouée sur le poste, code d'avant et d'après, même séance :
`build_history` à 8 000 séances **0,151 s → 0,159 s** (bruit : le même banc sort
0,032 s puis 0,016 s à 2 000 séances), `benchmark_eur_levels` à 4 000 séances
0,0041 s → 0,0047 s. Gardes dans `tests/test_d253_trois_reports.py` : la
confrontation reste ; aucun des trois ne recopie le report (arbre syntaxique,
**éprouvée** en remettant un `sorted` dans `stress` : rouge) ; chacun garde sa
borne sur un trou de onze jours.

### F50 — la mémoire, mesurée, et le levier qui n'est PAS la période

`/portfolio/stress/historical` garde **2 902 Ko par position** sur une série de
64 ans, soit **142 Mo à 50 positions**, et rien ne plafonne le nombre de
positions.

**`period="max"` n'est pas le levier, et le code dit pourquoi** : « la première
séance lue EST la première séance servie par la source. C'est la seule raison
pour laquelle cette déduction est licite ICI. » Réduire la période ferait mentir
`first_session`. La borne à poser porte donc sur le **nombre de positions** — la
même question que F51, et elle appartient au lot des bornes à l'écriture.

Le balayage secondaire de ce module a été rendu dichotomique au passage. Mesuré,
il était **linéaire** (0,28 s pour 50 lignes de 16 000 séances) : ce n'est donc
pas la cause du constat, mais il partage le lecteur corrigé et ne pouvait pas
rester en arrière.

## Lot 4 — les bornes à l'écriture, et une règle que le dépôt s'appliquait à moitié

### F40 — le change AVANT la purge, et la règle existait déjà

`/transactions/bulk` la porte depuis la PR #58 et la présente comme « **la leçon
de `/import`**, appliquée avant d'en avoir eu besoin ». **Elle n'avait jamais été
appliquée à `/import` lui-même** : la BCE était appelée ligne par ligne APRÈS le
`delete`, donc avec la transaction ouverte et la table déjà vide pendant tout le
temps du réseau — jusqu'à **10 000 allers-retours successifs** dans cet état.

Mesuré : un classeur de 10 000 lignes pèse **345 Ko**. **Ce n'est donc pas la
taille du fichier qu'il faut borner** — un envoi de 345 Ko suffit à tenir vidée,
pendant des minutes, la seule table non reconstructible du dépôt.

Deux corrections : une **pré-passe avant la purge**, qui déduplique les dates et
**ne juge rien** (une ligne illisible reste refusée par la boucle, avec son
message et son compteur ; dupliquer le jugement ferait deux comptes à tenir), et
un plafond de lignes **repris de `/transactions/bulk`** plutôt qu'inventé — même
table, donc même borne, et un test vérifie que les deux constantes restent
égales. Le garde-fou est **prouvé en le cassant**.

### F62 — `id` borné par la colonne, et SQLite ne reproduit pas la contrainte

`id` était `gt=0` et rien en haut. La colonne est un **`INTEGER`** Postgres
(mesuré sur `Transaction.__table__.c.id`), donc 2 147 483 647 au maximum.

**La borne est stricte, et c'est la conséquence qui le décide** : un `id` égal au
maximum est stockable, mais la séquence est recalée dessus et le `nextval` suivant
dépasse la colonne. C'est la transaction d'**après** qui échoue, définitivement,
loin de sa cause — le piège de `setval` que la restauration documente déjà, poussé
d'un cran.

**SQLite, le moteur des tests, accepte ce que Postgres refuse.** Aucun test ne
peut donc faire échouer la production par ce chemin : la borne est la **seule**
garde, et c'est pourquoi elle est écrite dans le modèle plutôt que laissée à la
base. Un test épingle cette mesure plutôt que de vérifier un comportement qu'il
ne peut pas provoquer.

### Les trois constats que le lot 4 laisse ouverts, et pourquoi

**F34 (profondeur)** demanderait une lecture réseau par ticker **dans la
validation** pour refuser un ordre antérieur à la première séance cotée : aucune
borne non-réseau n'est non arbitraire, et une borne arbitraire refuserait une
saisie juste. **F39** vise un script manuel, dont la borne n'est pas un contrat
d'API. **F50 et F51** demandent une borne sur le **nombre de positions** — une
décision de produit, pas une correction. Les trois sont nommés, pas déduits.

## Ce que ces lots ne font pas, et ce n'est pas un oubli

| constat | ce qu'il demande | pourquoi un autre lot |
|---|---|---|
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

Pour le lot 2, `tests/test_d253_calculs_hors_boucle.py` (3 tests) vérifie par
l'**arbre syntaxique** qu'aucune de ces fonctions n'est appelée en direct — un
`asyncio.to_thread(fn, …)` passe `fn` en référence et ne produit donc aucun
appel sur `fn`, ce qui distingue les deux écritures sans ambiguïté. Un second
test refuse qu'un nom inscrit dans la liste soit introuvable dans le module :
sans lui, un renommage viderait la garde de sa substance sans qu'un seul test ne
rougisse, ce qui est exactement le défaut des compteurs d'outils MCP, vu sur une
autre liste. La garde a été **éprouvée** : remise en appel direct,
`build_xirr_payload` fait rougir le test à la bonne ligne.

Aucun des deux fichiers ne chronomètre : un test qui mesure le temps devient
rouge le jour où la machine d'intégration est chargée. Les chiffres vivent dans
la Phase 0, rejouable.
