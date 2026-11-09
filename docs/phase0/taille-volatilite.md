# Phase 0 du lot 9 — la taille 1/σ : deux σ, deux plafonds, et un plancher

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** du lot 9. Trace brute et rejouable :
`docs/phase0/taille-volatilite-mesure.md` et son JSON, par
`python -m scripts.measure_taille_volatilite`. Le script monte l'application du
dépôt, appelle **ses propres routes** (`/portfolio/risk`, `/portfolio/summary`)
et **appelle l'allocation du service** : ni les σ ni la règle de plafonnement
n'existent en double. Mesures du **2026-11-09**, bloc risque `as_of`
**2026-11-06**, 6 lignes.

La cellule du lot dit : « 1/σ, plafonds 20 %/ligne et 40 %/secteur, actions
entières ; aucun optimiseur moyenne-variance ». Trois choses manquaient pour
écrire une ligne de code. Les voici — et **les deux dernières changent ce que le
lot doit servir.**

## 1. QUEL σ ? Les deux que l'API sert ne donnent pas le même portefeuille

`/portfolio/risk` sert **deux volatilités par ligne**, et la doctrine du payload
interdit déjà de les mélanger : `positions[].volatility_annualized_pct` porte
l'historique **propre** à chaque ligne, la diagonale du bloc empirique porte les
séances **intersectées**.

| ligne | secteur | σ propre | σ intersectée | écart |
|---|---|---:|---:|---:|
| `RIO` | Materials | 29,02 % | 28,18 % | −0,84 |
| `AIXA` | Information Technology | 53,35 % | **64,78 %** | **+11,44** |
| `EOG` | Energy | 32,37 % | 30,00 % | −2,37 |
| `TMDX` | Health Care | **72,55 %** | 62,53 % | **−10,02** |
| `AIXA.DE` | Information Technology | 53,35 % | 64,78 % | +11,44 |
| `TTAN` | Information Technology | 57,08 % | 57,54 % | +0,46 |

**Décision : le σ PROPRE à chaque ligne**, et deux raisons mesurées :

1. **La fenêtre intersectée est fixée par la ligne la plus COURTE.** Le bloc
   empirique tourne sur **466 séances**, parce que `TTAN` n'en a que 477, là où
   `RIO` et `EOG` en portent 1 254 et `AIXA` 1 273. Dimensionner sur la fenêtre
   commune jette **788 séances** d'historique de RIO pour une raison qui n'a
   rien à voir avec RIO.
2. **Une taille qui change quand on ajoute une ligne étrangère est inusable.**
   Le σ intersecté de chaque ligne dépend de toutes les autres : ajouter une
   ligne courte raccourcit la fenêtre commune, donc déplace la cible de TOUTES
   les lignes. Le σ propre ne bouge que si la ligne elle-même bouge.

Le prix est nommé : ces σ ne sont **pas** ceux qui composent la volatilité du
portefeuille servie par `/risk` — le bloc dit lui-même que les mélanger « fait
manquer la recomposition de 1,439 % ». La cible de taille et la décomposition du
risque reposent donc sur deux fenêtres différentes, et le payload doit le dire :
champ `sigma_source`, jamais un silence.

**Et sur CE portefeuille, ce choix ne change rien** (cf. §3) : les deux familles
rendent la même allocation au centième de point, parce que les plafonds mordent
partout. C'est mesuré, et c'est une raison de plus de servir `sigma_source` — le
jour où le portefeuille comptera plus de cinq sous-jacents, l'écart de 11 points
sur AIXA se mettra à compter.

## 2. Un plafond lu PAR LIGNE laisse une SOCIÉTÉ atteindre 32,68 %

Le portefeuille réel porte **deux lignes du même titre** : `AIXA` et `AIXA.DE`,
que `/risk` nomme déjà dans `lines_sharing_a_quote_ticker`. Et `AIXA`, le ticker
du portefeuille, **est absent de `universe`** : son secteur est `null` dès qu'on
le résout par le ticker de la ligne.

Les deux lectures, mesurées :

| | plafonds par LIGNE | plafonds par SOUS-JACENT |
|---|---|---|
| ce qui mord | `RIO`, `EOG` | `RIO`, `AIXA.DE`, `EOG`, `TTAN` |
| passes | 3 | 5 |
| `AIXA` + `AIXA.DE` | **32,68 %** — une seule société, au-delà du plafond de 20 % | 20,00 % |
| secteur Information Technology | **47,97 %** — au-delà du plafond de 40 %, et rien ne le signale | 40,00 % |

**Décision : les DEUX plafonds se lisent par SOUS-JACENT** (symbole de
cotation), et le secteur se résout par le symbole de cotation, jamais par le
ticker du portefeuille. C'est le même axe que `by_quote_ticker` du bloc de
contribution au risque, qui existe précisément parce que l'axe par ligne « peut
MASQUER une concentration sans la fausser ».

Une ligne dont le secteur reste inconnu même par son symbole de cotation
n'entre dans **aucun** plafond de secteur : elle est alors **nommée** et son
poids **compté** (`lines_without_sector`, `uncapped_sector_weight`), comme
`portfolio_unknown_sector` le fait déjà ailleurs. Un trou silencieux dans un
plafond est pire qu'un plafond absent.

> **Le script de mesure s'est trompé d'abord, et c'est le service qui l'a
> rattrapé.** Sa première version portait sa propre copie de la règle : elle
> plafonnait par ligne et ne groupait que les secteurs par sous-jacent, donc
> elle rendait l'allocation du §2 colonne de gauche comme si c'était la
> décision. Le script appelle désormais `app.services.volatility_sizing.allocate`
> — jamais deux avis sur la même règle, la doctrine des chaînes de sources
> partagées appliquée à une mesure.

## 3. Sur ce portefeuille, le 1/σ ne choisit RIEN : les plafonds décident tout

L'allocation décidée (σ propre, plafonds par sous-jacent) :

| ligne | σ propre | 1/σ brut | après plafonds | sous-jacent |
|---|---:|---:|---:|---|
| `RIO` | 29,02 % | 25,66 % | **20,00 %** | RIO, au plafond |
| `EOG` | 32,37 % | 23,04 % | **20,00 %** | EOG, au plafond |
| `AIXA` | 53,35 % | 13,97 % | 10,00 % | AIXA.DE, au plafond à deux |
| `AIXA.DE` | 53,35 % | 13,97 % | 10,00 % | — |
| `TTAN` | 57,08 % | 13,07 % | **20,00 %** | TTAN, au plafond |
| `TMDX` | **72,55 %** | **10,28 %** | **20,00 %** | TMDX, résidu |

**Les cinq sous-jacents sont tous à 20 %.** Six lignes, cinq sous-jacents, un
plafond de 20 % : 5 × 20 % = 100 %, donc l'allocation est **entièrement
déterminée par les plafonds**, et le 1/σ ne décide que du partage entre les deux
lignes d'AIXTRON. C'est de l'arithmétique, pas un défaut d'implémentation.

Deux conséquences, et aucune n'est confortable :

- **La ligne la plus volatile est poussée à son plafond.** `TMDX`, 72,55 % de
  volatilité, passe de 10,28 % à **20,00 %**. Le 1/σ voulait la sous-pondérer ;
  les plafonds la doublent, parce que le résidu n'a qu'une destination.
- **Le secteur Information Technology atterrit exactement à 40,00 %** sans que
  son plafond ait eu besoin de mordre : les plafonds de ligne l'y ont amené
  seuls (10 + 10 + 20).

**Ce fait doit être SERVI, pas corrigé en douce.** Le payload nomme les plafonds
qui mordent (`binding`), le nombre de passes, le poids avant et après par ligne,
et les totaux par secteur et par sous-jacent. Un lecteur qui voit « TMDX 20 % »
sans voir « quatre plafonds de ligne ont mordu » croirait que le 1/σ l'a voulu.
**Aucun assouplissement de plafond, aucune correction automatique** : ce sont les
plafonds de la cellule, et ils sont tenus.

## 4. LE PLANCHER : 742 €, contre 87 € au plus gros ordre du compte

Avec la cible du §3 et les clôtures de l'`as_of` converties :

| | |
|---|---|
| montant demandé | 500 € |
| **réellement investi** | **326,17 €** |
| non investi | **173,83 €** |
| lignes à ZÉRO action | **1 sur 6** — `EOG` (148,39 € l'action pour une cible de 100 €) |
| dérive maximale de poids | **20,00 %** (TMDX visé à 20 %, obtenu à 28,75 %) |

Et le plancher, maximum de `prix / poids cible` :

| ligne | montant minimum pour une action |
|---|---:|
| `EOG` | **742 €** |
| `TMDX` | 469 € |
| `RIO` | 432 € |
| `TTAN` | 413 € |
| `AIXA`, `AIXA.DE` | 317 € |

**Montant plancher de l'allocation : 742 €.** En dessous, au moins une ligne
reçoit zéro action et la cible n'est pas exprimable. À rapprocher du lot 8a, qui
a mesuré qu'**aucun ordre du compte réel n'a dépassé 87 €** : le plancher est
**8,5 fois** le plus gros ordre jamais passé.

### Ce que le lot doit donc servir, et son découpage

- **Des POIDS CIBLES**, toujours, avec `sigma_source`, les plafonds qui mordent,
  le poids avant/après par ligne, et les totaux par secteur et par sous-jacent.
- **Le montant plancher** et son détail par ligne, à côté de tout décompte
  d'actions. C'est exactement le rôle de `break_even_amount_eur` sur la fiche
  d'ordre : sans lui, un verdict dit « non » sans dire à partir de combien ce
  serait « oui ».
- **Les actions entières en BLOC SÉPARÉ**, qui nomme les lignes à zéro action,
  le non-investi et la dérive. Servir un panier d'actions entières comme s'il
  réalisait la cible — quand il laisse 35 % du montant de côté et une ligne sur
  six à zéro — serait le faux vert que ce dépôt refuse partout.
- **Rien d'autre** : aucun optimiseur moyenne-variance (cellule), aucune
  corrélation, aucun conseil, aucun classement de lignes.

**Découpage** : `9a` est la règle elle-même — le module pur et ses tests, bâtis
sur les nombres ci-dessus. `9b` est son exposition (route et outil MCP), qui
ajoute un outil et touche donc les huit compteurs épinglés dans sept fichiers de
test : une étape à part, parce qu'elle se vérifie autrement.
