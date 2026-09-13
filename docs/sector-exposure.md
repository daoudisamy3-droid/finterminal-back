# Le secteur servi : une COMPOSITION côté watchlist, une EXPOSITION côté portefeuille

**Date des mesures** : 2026-09-14. Elles viennent de
`docs/phase0/watchlist-secteurs-calendrier.md` PARTIE A, qui est le rapport
d'instruction ; ce fichier-ci porte les **décisions** et ce que le front doit
en faire.

**Périmètre : RÉDUIT, et fermé.** Un champ de plus sur une ligne existante, un
bloc de plus dans un `totals` existant. **Aucune route nouvelle, aucun outil MCP
nouveau.** Le calendrier de résultats (PARTIE B du rapport) est un chantier
séparé et n'est pas touché ici.

---

## 1. La taxonomie, et sa couverture mesurée

Une seule colonne, une seule table : **`universe.sector`**
(`app/db/models.py`), indexée, alimentée exclusivement par
`scripts/refresh_universe.py`, en manuel. Il n'existe aucune autre source de
secteur dans le dépôt — ni `financial_metrics`, ni `transactions`, ni aucun
payload fournisseur normalisé.

La taxonomie est **GICS niveau 1 — onze secteurs, et ils y sont tous.** Mesuré
sur les 112 671 lignes de l'instantané `2026-09-06` :

| secteur | lignes |
|---|---:|
| Financials | 16 669 |
| Industrials | 15 159 |
| Materials | 14 000 |
| Health Care | 12 280 |
| Information Technology | 12 031 |
| Consumer Discretionary | 10 899 |
| **(NULL)** | **9 211** |
| Consumer Staples | 5 682 |
| Real Estate | 4 993 |
| Communication Services | 4 687 |
| Energy | 4 559 |
| Utilities | 2 501 |

| | lignes | avec `sector` | |
|---|---:|---:|---:|
| univers entier | 112 671 | 103 460 | **91,8 %** |
| hors délistés | 102 268 | 93 500 | **91,4 %** |

**Zéro chaîne vide**, vérifié explicitement (`sector IS NOT NULL AND
btrim(sector) = ''` rend **0**) — sans quoi `count(sector)` aurait compté comme
couverte une ligne qui ne l'est pas. C'est cette vérification qui empêche un
faux vert sur le chiffre central de ce chantier.

Le nom de la taxonomie est **servi**, jamais deviné : `gics_sector_level_1`,
défini une fois dans `app/models/universe.py` (`SECTOR_TAXONOMY`) et partagé par
les deux endpoints. `clean_sector` y vit aussi, et applique la règle dans les
deux sens : **une chaîne vide n'est jamais un secteur** — elle tombe dans
« inconnu » plutôt que de fonder un douzième secteur sans nom, qui ne se
filtrerait pas, ne se traduirait pas, et ne se corrigerait pas. Aucune n'existe
aujourd'hui ; la règle s'écrit pour le jour où un rafraîchissement en produira.

`industry` existe aussi — 80 valeurs, 64,5 % de couverture. Une répartition par
industrie serait un **autre produit**, et plus troué. Elle n'est pas instruite.

### L'avertissement du modèle, et il vaut pour tout ce fichier

Le docstring de `Universe` est explicite : couche de **DÉCOUVERTE**, aucun champ
ne doit alimenter un calcul financier ou un signal, et le GICS de
FinanceDatabase est **approximé par la communauté**.

Une répartition affichée est un **affichage**. Le secteur peut pondérer un
camembert ; il ne doit **jamais** produire un verdict (« portefeuille trop
exposé à la tech »), ni entrer dans le risque, ni dans le screener financier.
C'est la raison pour laquelle les deux payloads nomment leur taxonomie **et**
leur date d'instantané : un lecteur doit savoir qu'il regarde une classification
communautaire vieille de quelques jours, et non un GICS sous licence tenu à
jour.

---

## 2. Où le secteur se lit : sur le symbole de COTATION

`transactions` porte 9 tickers distincts hors `CASH`. La jointure directe
`transactions.ticker = universe.symbol` échoue sur **un** d'entre eux : `AIXA`
est absent de `universe`, où l'émetteur vit sous `AIXA.DE`.

`resolve_quote_ticker` — le mapping déjà utilisé par `/summary` pour les splits
et les prix — referme le cas : **9/9 des tickers de `transactions` et 6/6 des
lignes ouvertes obtiennent un secteur.** Le secteur est donc lu sur le symbole
de cotation, et la clé rendue reste le ticker de portefeuille ; l'inverse
obligerait chaque appelant à refaire le mapping, et l'un d'eux le referait un
jour autrement.

**L'objection des cotations multiples est mesurée morte.** Un émetteur occupe
plusieurs lignes d'univers, et on pourrait craindre que le secteur dépende de la
ligne choisie :

| émetteur | lignes dans `universe` | secteurs distincts |
|---|---:|---|
| AIXTRON | **19** | **1** — `Information Technology` |
| Vox Royalty | **3** | **1** — `Materials` |

Choisir `AIXA.DE`, `AIX2.F` ou `AIIXY` donne la même réponse.

---

## 3. Deux objets, deux noms — ne jamais les confondre

| | **`/portfolio/summary`** | **`/watchlist`** |
|---|---|---|
| nature | **EXPOSITION** — combien d'argent | **COMPOSITION** — combien de titres |
| pondération | `current_value_eur` | aucune : une liste de veille ne porte pas d'argent |
| forme servie | un **bloc** `totals.sector_exposure` | un **champ** `sector` par ligne |
| agrégation serveur | oui | **non**, délibérément |

**Le mot « exposition » est réservé au portefeuille.** Un camembert de watchlist
est un camembert de **comptes** : dire « 37,5 % Information Technology » d'une
liste de veille ne décrit aucun argent. Les deux chiffres ne se comparent pas et
ne se réconcilient pas.

**La watchlist ne reçoit PAS d'agrégat côté serveur.** Compter huit lignes par
secteur est un `reduce` de trois lignes dans le composant qui affiche déjà le
tableau. Servir un second payload agrégé créerait **deux vérités** — le tableau
et le camembert pourraient diverger d'un rafraîchissement — pour économiser un
calcul trivial. Le back sert le champ ; le front compte.

---

## 4. La part « inconnu » : servie, nommée, jamais répartie

Le patron est celui de `compute_currency_exposure`, **avec une différence de
fond** :

- une ligne **NON VALORISÉE** sort du dénominateur, parce que sa valeur est
  inconnue. `unpriced_lines` porte le compte ;
- une ligne **valorisée mais sans secteur** a une valeur parfaitement connue.
  Elle **reste** dans le dénominateur et forme sa propre part, `unknown`.

Les deux fautes symétriques, toutes deux interdites :

1. **la répartir au prorata** sur les autres secteurs — elle inventerait une
   exposition que personne n'a mesurée ;
2. **la retirer du total** — les autres parts gonfleraient toutes, et un
   camembert à 100 % masquerait qu'un titre n'est pas classé.

**`null` ≠ `0` dans les deux sens.** Une part inconnue à **0 %** est un zéro
mesuré : elle se sert, parce que « on a regardé, et il n'y en a pas » et « on
n'a pas regardé » appellent des réactions différentes. À l'inverse, un secteur
absent n'est jamais un secteur vide. Et un portefeuille dont **aucune** ligne
n'a de secteur sert `by_sector: {}` avec `unknown.pct: 1.0` — une réponse, pas
un bloc à `null` qui ferait croire que le calcul n'a pas tourné. Le seul cas où
`pct` vaut `null` est celui où il n'y a **aucun dénominateur** : zéro ligne
valorisée.

`unknown.tickers` nomme les lignes concernées. Une part inconnue anonyme ne se
corrige pas.

Mesuré le 2026-09-14 : **0 €** d'inconnu côté portefeuille (6/6 classées),
**1 titre sur 8 — 12,5 %** côté watchlist, et il porte un nom, `6525.T`
(Kokusai Electric, coté à Tokyo). La part est donc vide là où on la regarderait
en premier et pleine là où on l'oublierait.

---

## 5. Pourquoi AUCUN HHI sectoriel n'est servi

La question était ouverte, et la réponse est **non**. Trois raisons, par ordre
de force.

**1. Il ne pourrait pas être COMPARABLE au HHI de lignes, donc il induirait en
erreur.** `concentration.hhi` a pour base les **lignes valorisées**. Un HHI
sectoriel devrait choisir entre deux traitements de la part inconnue, et les
deux sont faux :

- **la compter comme un secteur** — mais « inconnu » n'en est pas un : c'est un
  sac de titres sans rapport entre eux, et le traiter comme une douzième
  catégorie fabriquerait une concentration qui n'existe pas ;
- **la retirer de la base** — les deux indices ne partageraient alors plus le
  même dénominateur, et les afficher côte à côte inviterait précisément la
  comparaison qu'ils ne supportent pas.

Aujourd'hui l'inconnu vaut 0 € et le choix est **invisible**. Côté watchlist il
vaut déjà 12,5 %. Servir un indice dont la définition dépend d'un cas encore
vide, c'est garantir qu'il deviendra faux sans que rien ne le signale.

**2. Un HHI est un INDICATEUR, et le secteur est une lecture.** La règle de ce
chantier est que le secteur n'alimente aucun calcul de décision. Une part
sectorielle est un constat mesuré ; un HHI sectoriel est un nombre **dérivé**
d'une classification communautaire, présenté avec l'autorité d'un indice de
concentration. C'est exactement la frontière que le docstring de `Universe`
trace.

**3. Il n'apporterait rien que le payload ne porte déjà.** Le résultat qui
justifie ce chantier se lit directement : `by_sector` donne la plus grosse part
sectorielle (**43,90 %**), et `concentration.max_weight` donne le plus gros
poids de ligne (**23,96 %** au rapport, 23,95 % rejoué sur les valeurs
arrondies). Le front compare deux nombres déjà servis. Et l'effectif y invite
peu : **4 secteurs présents sur 11** font un indice à très faible effectif.

Pour mémoire, ce que le rapport avait calculé :

| | par **ligne** (servi) | par **secteur** (NON servi) |
|---|---:|---:|
| HHI | 0,1755 | 0,3018 |
| équipondéré de référence | 0,1667 (6 lignes) | 0,2500 (4 secteurs) |
| unités effectives `1/HHI` | **5,70** sur 6 | 3,31 sur 4 |
| poids maximal | **23,96 %** | **43,90 %** |

`test_no_sector_hhi_is_served_next_to_the_line_hhi` verrouille l'absence : c'est
une décision, pas un oubli, et la retourner demandera de rouvrir ce paragraphe.

---

## 6. Le doublon d'émetteur `AIXA` / `AIXA.DE`

Deux des six lignes ouvertes sont **le même émetteur** — `AIXA` et `AIXA.DE`
coexistent dans `transactions`. Ensemble : **75,13 €, soit 25,46 %**.

**Ce que le bloc sectoriel en fait : il les additionne, mécaniquement.** Non
parce qu'il détecte le doublon, mais parce que les deux lignes partagent un
secteur. La conséquence est réelle et vaut d'être dite : le HHI de **lignes**
les compte comme **deux** positions et **flatte donc la diversification**, là où
la somme sectorielle les réunit. C'est l'un des deux biais que le bloc
sectoriel ne subit pas.

**Ce que le bloc sectoriel n'en fait PAS**, et qu'il ne faut pas lui prêter :

- il ne **corrige** pas le doublon. `concentration` continue d'annoncer 6 lignes
  et 5,70 lignes effectives ;
- il ne **détecte** pas l'identité d'émetteur. Deux émetteurs différents du même
  secteur fusionnent exactement pareil. Une déduplication par émetteur
  demanderait une clé d'émetteur — ISIN ou LEI — que `universe` ne porte pas.
  Hors périmètre, et non instruit.

Le bloc sectoriel n'est donc pas dupe **sur son axe**, et c'est tout ce qu'il
faut lui demander.

### Et c'est le résultat qui justifie la PR

Le bloc déjà servi dit « **5,70 lignes effectives sur 6** » — c'est-à-dire
« pratiquement équipondéré, diversifié ». Le bloc sectoriel dit que le plus gros
pari vaut **43,90 %**, presque le double du plus gros poids de ligne
(**23,96 %**).

Ce n'est pas une reformulation : c'est une information que le premier bloc ne
**peut pas** porter, parce qu'il ignore que trois de ses six lignes sont le même
secteur — et que deux d'entre elles sont le même émetteur.

Exposition sectorielle mesurée, dénominateur `current_value_eur` = **295,06 €** :

| secteur | valeur | part | lignes |
|---|---:|---:|---:|
| Information Technology | 129,53 € | **43,90 %** | 3 |
| Health Care | 70,68 € | 23,96 % | 1 |
| Energy | 48,16 € | 16,32 % | 1 |
| Materials | 46,69 € | 15,82 % | 1 |
| *inconnu* | 0,00 € | **0,00 %** | 0 |

---

## 7. Le coût, mesuré

**Côté watchlist : zéro requête, zéro appel réseau de plus.** `build_row`
recevait déjà `universe_row` et en servait `company`, `mic`, `exchange`,
`in_universe` : `sector` est un champ de plus dans un dict, et `sector` /
`snapshot_date` deux colonnes de plus dans le `SELECT ... IN (...)` **déjà
émis**. Compté plutôt que supposé, par
`test_the_sector_costs_zero_extra_query_and_zero_extra_network_call` : **2
requêtes SQL** pour la page (les favoris, puis l'univers) et **8 appels réseau**
pour 8 titres — les comptes exacts d'avant ce chantier.

**Côté portefeuille : une requête SQL, aucun appel réseau.** `/summary` ne
touchait pas `universe`. `load_sector_map` émet un `SELECT symbol, sector FROM
universe WHERE symbol = ANY(...)` sur les symboles de cotation des lignes
ouvertes — **6 symboles**, colonne indexée. Aucun fournisseur n'est appelé : le
secteur ne coûte pas une seconde de réseau, d'aucun côté.

---

## 8. Les versions de forme — deux bumps, tous deux DOCUMENTAIRES

| constante | avant | après | ce qui a changé |
|---|---|---|---|
| `WATCHLIST_SHAPE_VERSION` | `v1` | **`v2`** | `sector` par ligne, bloc `sector_classification` |
| `SUMMARY_SHAPE_VERSION` | `v10` | **`v11`** | bloc `totals.sector_exposure` |

**Aucun des deux ne protège un cache**, et il faut le dire pour que personne ne
croie l'inverse. La règle du dépôt est écrite à côté de
`SUMMARY_SHAPE_VERSION` : le payload de `/summary` est reconstruit à chaque
appel et ce numéro n'entre dans aucune clé. Côté watchlist, le cache porte sur
les **séries** (`ohlcv_daily`, 24 h, par symbole), jamais sur le payload. Les
deux bumps existent pour que deux payloads de formes différentes ne portent pas
le même numéro — c'est l'unique raison, et elle suffit.

Les deux changements sont des **ajouts purs** : aucun champ existant ne change
de type ni de règle. Ce n'est donc pas un changement de contrat comme l'a été le
`v7` (`dividends_native` pouvant valoir `null`) — un consommateur qui ignore les
nouveaux champs continue de lire exactement ce qu'il lisait.

`PORTFOLIO_SHAPE_VERSION` (`/risk`) n'est **pas** bumpé : `/risk` ne sert aucun
secteur, et rien de ce chantier ne le touche.

---

## 9. Ce que le front doit implémenter

### 9.1 Watchlist — une colonne, et un camembert de COMPTES

1. **Afficher la colonne `sector`.** `null` s'affiche « non classé », jamais
   vide et jamais « — » ambigu : la ligne `in_universe: true` avec
   `sector: null` est un titre connu que personne n'a classé.
2. **Dessiner la répartition par un `reduce` sur les lignes servies.** Le back
   ne sert aucun agrégat, exprès (§3). Compter les `sector`, en faisant de
   `null` **une part comme les autres**, nommée « non classé ». Ne jamais la
   retirer ni la répartir : sur les 8 titres réels elle vaut 12,5 %, donc elle
   est visible dès le premier écran.
3. **Titrer le graphique « composition », jamais « exposition ».** Ce sont des
   comptes de titres, pas des montants.
4. **Afficher la provenance** depuis `sector_classification` : la taxonomie et
   `snapshot_date`. Un instantané manuel doit montrer son âge.

### 9.2 Portefeuille — un camembert de VALEUR

1. **Lire `totals.sector_exposure.by_sector`**, chaque entrée portant
   `value_eur`, `pct` et `lines`.
2. **Servir la part `unknown` comme une tranche nommée**, y compris quand
   `pct` vaut `0.0` — c'est une mesure. La masquer ferait disparaître
   l'information le jour où elle cesse d'être nulle. `unknown.tickers` permet
   d'afficher quelles lignes manquent de secteur.
3. **Ne jamais normaliser les parts à 100 % en excluant `unknown`.** Elles
   somment déjà à 1, inconnu compris.
4. **Vérifier `total_eur`** : `null` signifie qu'aucune ligne n'est valorisée,
   et le camembert n'a alors rien à dessiner. Et lire `unpriced_lines`, qui dit
   combien de lignes sont hors du dénominateur — le même complément honnête que
   pour `weight` et `currency_exposure`.
5. **Ne pas additionner les trois axes.** Devise, ligne et secteur découpent le
   **même** euro. Les trois portent `basis: "current_value_eur"`, et c'est le
   seul invariant qui les relie.
6. **Ne pas afficher de verdict.** « 43,90 % en Information Technology » se lit
   tel quel. Pas de seuil, pas de couleur d'alerte, pas de « portefeuille trop
   concentré » : la classification est communautaire, et le dépôt ne produit
   aucun jugement à partir d'elle.

---

## 10. Ce qui n'est PAS fait

- **Aucune route nouvelle**, aucun outil MCP nouveau. Les descriptions des deux
  outils existants (`watchlist`, `portfolio_summary`) portent en revanche la
  garantie « aucun verdict sectoriel », parce qu'une description d'outil est une
  garantie et qu'un agent lira ces chiffres sans ouvrir le dépôt.
- **Aucun HHI sectoriel** (§5).
- **Aucune déduplication par émetteur** (§6).
- **Aucune répartition par `industry`** : 64,5 % de couverture, autre produit.
- **Aucun secteur pour la watchlist hors univers** : un symbole absent de
  `universe` a `in_universe: false` et `sector: null`. On ne va pas le chercher
  chez un fournisseur — ce serait un appel réseau par titre, et c'est exactement
  ce que ce chantier ne coûte pas.
- **Le calendrier de résultats** : chantier séparé, cf. PARTIE B du rapport
  d'instruction.
