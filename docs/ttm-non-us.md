# TTM hors US — ce qui est servi, ce qui est REFUSÉ, et les arbitrages rendus

**Périmètre livré** : une route `/api/v1/ticker/{symbol}/fundamentals/ttm` sert
les **19 concepts de FLUX** du dépôt sur les douze derniers mois, depuis
`Ticker.ttm_income_stmt` et `Ticker.ttm_cashflow`, **et chaque concept porte la
PREUVE — ou l'absence de preuve — de sa fenêtre de douze mois.** Un normalizer
pur (`app/services/yf_ttm.py`) se branche sur le socle hors US de la PR #117 et
réutilise sa table de libellés, ses signes, ses unités et sa relation de devise.
Aucun outil MCP ajouté : le compteur reste à **75**, et la case s'expose par un
PARAMÈTRE `period="ttm"` sur `ticker_fundamentals_long`.

**Branche** : `feat/ttm-non-us`. **Base** : `main` (`8f7da13`).
**Rapport de mesures** : `docs/phase0/ttm-non-us.md` (2026-10-04).
**Sondes commitées** : `scripts/measure_ttm_non_us.py` (mode positionnel) et
`scripts/extract_ttm_fixtures.py`.

> `CLAUDE.md` n'est pas versionné dans ce dépôt (`.gitignore:16`) : ce fichier
> est l'exemplaire de référence de la décision. Aucun compteur et aucune
> convention du dépôt ne changent — c'est ce qui rend l'absence de CLAUDE.md
> sans conséquence ici.

---

## 0. Ce que la mesure a corrigé dans le cadrage

Trois affirmations du cadrage sont fausses sur mesure, et la troisième change le
périmètre livré.

**1. « Testé sur RIO.L : fonctionne là où la SEC ne répond pas. »** L'attribut
répond, c'est exact. Mais `RIO.L` est le cas **le plus faible du panel** : Yahoo
ne sert aucun cadre trimestriel pour cet émetteur semestriel, donc la fenêtre de
douze mois n'est vérifiable sur **aucun** de ses quatre postes, et son compteur
de fenêtres prouvées vaut **0 sur 19**. La justification de la case désignait,
sans le savoir, la cotation sur laquelle on en sait le moins. **Huit cotations
locales hors US du panel sont dans ce cas**, toutes des émetteurs semestriels —
c'est-à-dire une bonne part de la cible européenne et britannique du chantier.

**2. « yfinance 0.2.x LÈVE sur un symbole inconnu, c'est exactement ce dont
dépend cette détection. »** Vrai de `.info`, **faux des attributs d'états**. Sur
yfinance 0.2.66 / pandas 3.0.5, `ttm_income_stmt`, `ttm_cashflow`, `income_stmt`
et `quarterly_income_stmt` rendent tous un DataFrame **vide** sur un symbole
inconnu, et ne lèvent pas. Un ETF, un indice, une paire de devises, une crypto
et un ticker inexistant y sont **indiscernables** : `5 sur 5` rendent un cadre
vide. `_http_status` reste la bonne pièce et n'est pas réécrit — mais il ne voit
l'exception que par `.info`, d'où un appel `get_info` **seul et d'abord**, hors
du `gather`.

**3. Le TTM n'est pas un sujet « hors US ».** Le contrôle américain répond 7 sur
7 et sa fenêtre est prouvée. Surtout : **il n'existe aucun agrégat glissant dans
les companyfacts XBRL de la SEC.** Le TTM est un chemin yfinance dans les DEUX
univers, et refuser un ticker US aurait été une restriction inventée. La route
est donc déclarée `["yfinance"]` dans `_US_ROUTING` comme dans `_INTL_ROUTING`.

---

## 1. Ce qui est SERVI

### 1.1 Dix-neuf concepts, pas trente-sept

Les 37 concepts du dépôt se partagent en **19 de FLUX** (`period_type:
"duration"`) et **18 d'INSTANT** (bilan). La liste des 19 est **dérivée** de
`CONCEPTS` et jamais recopiée : un concept de flux ajouté au dépôt entre ici
sans qu'on y pense, et un concept d'instant ne peut pas y entrer par erreur.

Les 18 concepts de bilan ne sont **pas** servis. Ce n'est pas un raccourci :
`hasattr(Ticker, "ttm_balance_sheet")` vaut `False`, et les attributs liés au
TTM sont exactement `ttm_cash_flow`, `ttm_cashflow`, `ttm_financials`,
`ttm_income_stmt`, `ttm_incomestmt`. Servir un bilan « glissant » exigerait de
choisir une date d'arrêté, donc d'inventer. Ils restent servis par
`/fundamentals/long`.

### 1.2 Une période, et son arrêté

`period_end` porte l'arrêté servi par la source. **0 cotation sur 43 n'en rend
plus d'un** : il n'y a aucune profondeur ici, et rien à comparer dans le temps
depuis ce payload.

### 1.3 La fenêtre, et c'est l'apport réel de ce chantier

**La colonne TTM de Yahoo porte une date d'arrêté mais ne déclare JAMAIS la
durée qu'elle couvre.** C'est ce qui rendait la case non cochable telle
qu'annoncée : un agrégat glissant sans fenêtre nommée est un chiffre sans
mesure, et le dépôt a déjà payé ce prix sur `/dcf`.

Le dépôt vérifie donc la fenêtre **lui-même, à la demande**, depuis les états
intermédiaires et annuels du même émetteur. Chaque concept porte un bloc
`window` :

| champ | ce qu'il dit |
|---|---|
| `status` | l'un des neuf statuts nommés ci-dessous |
| `aggregation` | l'OPÉRATION retenue : `sum`, `mean` ou `not_additive` |
| `cadence_months` | le rythme LU dans les colonnes : 3, 6, ou `null` |
| `periods_expected` | combien de périodes la fenêtre demande |
| `periods_used` | les arrêtés réellement agrégés |
| `periods_missing` | les arrêtés attendus et absents |
| `interim_aggregate` | l'agrégat des intérims, `null` si la fenêtre est incomplète |
| `relative_gap` | l'écart relatif entre l'agrégat et le TTM |
| `latest_interim_end` | le dernier arrêté intermédiaire connu |
| `months_covered` | **12 seulement si la fenêtre est PROUVÉE**, sinon `null` |

Les neuf statuts, nommés et disjoints :

- `verified_against_interim_periods` — la fenêtre est complète et son agrégat colle.
- `interim_aggregate_diverges_from_ttm` — complète, et l'agrégat ne colle pas.
  **Le seul statut qui accuse la source.**
- `no_interim_statement_available` — aucune période intermédiaire publiée
  (émetteur semestriel).
- `concept_absent_from_interim_statement` — cadre intermédiaire PRÉSENT, poste
  absent. Ce n'est pas le même refus que le précédent.
- `interims_older_than_ttm_cutoff` — le TTM est plus frais que les intérims.
- `interim_period_missing_from_window` — un trou dans la grille.
- `interim_cadence_unreadable` — le rythme n'est pas lisible.
- `concept_not_verifiable_by_period_aggregation` — un poste PAR ACTION : aucune
  opération sur les intérims ne le prouve.
- `no_ttm_value_served` — pas de valeur, donc pas de fenêtre à qualifier.

Mesuré sur 43 cotations x 4 postes monétaires = 172 cellules : **103 prouvées
sur 172**, 37 sans intérim, 11 trouées, 10 avec poste absent, 10 en retard,
**1 divergente**.

#### TROIS opérations de recomposition, mesurées et non supposées

C'est la correction que la mesure a imposée **en cours de chantier**, et elle
valait d'être payée :

| opération | concepts | mesure |
|---|---|---|
| `sum` | les 16 flux monétaires | exact sur les postes mesurés |
| `mean` | `shares_outstanding_basic`, `shares_outstanding_diluted` | 13 cellules sur 13 ; la somme s'y trompe de 75,00 % |
| `not_additive` | `eps_diluted` | ni l'une ni l'autre : la somme colle 9 fois sur 12 |

**Un nombre d'actions servi par Yahoo est DÉJÀ une moyenne de période.** Le
sommer sur quatre trimestres rend exactement quatre fois le bon chiffre : AAPL
sortait à 59 114 514 000 actions diluées au lieu de 14 778 629 000. Et il
sortait **sous le statut « l'agrégat diverge »** — c'est-à-dire en accusant la
source d'une erreur qui était la nôtre. C'est la classe de défaut du `GBp` ×100,
rencontrée une fois de plus sur un autre chemin : un chiffre plausible, dans le
bon ordre de grandeur, et rien pour le dire. **Le défaut a été écrit, puis
trouvé par la mesure, pas par la relecture.**

**Le BPA n'est ni une somme ni une moyenne.** Un poste par action est le quotient
de deux agrégats, et le nombre d'actions bouge pendant la fenêtre : la somme des
BPA trimestriels manque de 0,95 % à 3,12 % sur `INTC`, `SAP` et `6758.T`.
Revendiquer les 9 réussites comme une preuve ferait sortir les 3 autres en
« divergence ». Sa fenêtre n'est donc **pas vérifiée du tout**, et le statut le
dit. `window.aggregation` est servi sur **chaque** concept, même quand rien n'a
pu être recomposé : un consommateur n'a pas à deviner s'il lit une somme ou une
moyenne.

### 1.4 La devise

`reporting_currency`, `quote_currency`, `currency_basis` et un `unit` par
concept, exactement comme `/fundamentals/long`. **Rien n'est jamais converti.**
La sous-unité (GBp face à GBP, facteur 100) **n'est pas un taux de change** :
même devise, autre unité.

### 1.5 `equals_last_annual`

Dit quand le TTM ne vaut rien de plus que l'exercice clos — **27 cellules sur
172, sur 9 cotations sur 43**. Arithmétiquement normal quand l'exercice vient de
clore, mais `/fundamentals/long` sert déjà ce chiffre, et un lecteur qui croit
tenir une donnée plus fraîche se trompe.

### 1.6 Un TROISIÈME compteur, qui ne se fusionne avec aucun autre

`ttm_coverage` compte des **CONCEPTS**. Le dépôt en porte déjà deux qui
divergent et qu'on ne fusionne jamais : `fundamentals_coverage.depth` compte des
**ÉTATS annuels**, `coverage.years_available` compte des **exercices de SCORE**
(`RIO.L` sert 5 états pour 4 scores). Celui-ci ne compte ni l'un ni l'autre :
une fenêtre glissante n'a qu'une période. Il **n'emprunte aucune de leurs
clés** — `depth`, `years_available`, `years_min` et `years_max` sont absentes à
dessein, et un test l'épingle.

---

## 2. Ce qui est REFUSÉ, et la mesure qui le disqualifie

### 2.1 Aucun bilan glissant

**Refusé** : les 18 concepts d'instant. **Mesure** :
`hasattr(Ticker, "ttm_balance_sheet")` vaut `False`. Il n'y a rien à normaliser.

### 2.2 Aucune profondeur, aucun percentile, aucune croissance

**Refusé** : toute série, toute comparaison temporelle, tout ratio calculé.
**Mesure** : 0 cotation sur 43 ne rend plus d'une colonne. Avec un point, il n'y
a ni distribution ni variation. La route relaie et vérifie ; elle ne divise rien
par rien.

### 2.3 Aucune conversion de devise, et aucune devise par période

**Refusé** : convertir un montant, et prétendre connaître la devise d'une
période particulière. **Mesure** : le cadre TTM ne porte aucune devise, et
`info["financialCurrency"]` est **un champ unique par émetteur, sans aucune
dimension par période**. Cette borne ne peut pas être levée depuis cette source
— elle est nommée dans les notes du payload plutôt que contournée.

### 2.4 Aucun `months_covered` supposé

**Refusé** : écrire `12` quand la fenêtre n'est pas prouvée. **Mesure** : 69
cellules sur 172 ne permettent pas de démontrer la durée. Une durée supposée
vaut un chiffre inventé — c'est la leçon du 2026-10-04 sur `/dcf`.

### 2.5 Aucune fenêtre prouvée sur un poste PAR ACTION

**Refusé** : déclarer la fenêtre du BPA vérifiée. **Mesure** : la somme des BPA
trimestriels colle 9 fois sur 12 et manque de 0,95 % à 3,12 % sur les 3 autres,
la moyenne se trompe d'environ 75 % partout. Les deux opérations ont été
essayées avant d'être écartées — le refus est mesuré, pas prudentiel.

### 2.6 Aucune somme sur un nombre d'actions

**Refusé** : sommer `shares_outstanding_basic` / `_diluted` pour vérifier leur
fenêtre. **Mesure** : 75,00 % d'écart, contre 0,00 % pour la moyenne, sur 13
cellules sur 13. C'est le défaut que ce chantier a introduit puis corrigé avant
de livrer.

### 2.7 Aucun repli silencieux sur l'annuel

**Refusé** : servir les séries annuelles quand `period` vaut autre chose que
`ttm`. **Raison** : un appelant qui demande `quarter` et reçoit l'annuel ne
saura jamais qu'il s'est trompé de grandeur. Le refus est nommé
`unsupported_period`.

### 2.8 Aucun repli FMP

**Refusé** : câbler `fmp` sur cette famille. **Mesure** : aucune campagne de
Phase 0 du dépôt n'a relevé un endpoint TTM chez FMP. Un repli non mesuré est un
repli qui mentira le jour où il répondra.

---

## 3. Les arbitrages rendus

### 3.1 Servir un chiffre dont la fenêtre est invérifiable — OUI, mais nommé

**C'est l'arbitrage central, et il pouvait se trancher dans l'autre sens.**

Contre : la règle du dépôt dit qu'un champ qu'on ne sait pas remplir reste
`null`. On pouvait donc refuser les 69 cellules invérifiables, et `RIO.L`
sortirait vide.

Pour, et c'est ce qui a été retenu : **ce qu'on ne sait pas n'est pas la valeur,
c'est la fenêtre.** La valeur est servie par la source, et là où le dépôt peut
la contrôler, elle est juste **103 fois sur 172** avec **1 seule** divergence.
Jeter cette information parce qu'une partie n'est pas contrôlable serait jeter
une mesure au nom de la rigueur. La règle est donc appliquée au champ qui est
réellement inconnu : `months_covered` reste `null`, `interim_aggregate` reste `null`,
et `window.status` **nomme** la cause. Le chiffre, lui, est relayé avec son
étiquette.

La frontière est nette : **aucun champ calculé par le dépôt n'est servi sur une
fenêtre non prouvée.** Ce payload ne calcule rien ; le jour où une famille
voudra en dériver un multiple ou un flux libre, elle devra lire
`window.status` — et c'est précisément pour ça qu'il existe.

### 3.2 Payer quatre appels de plus pour la preuve — OUI

Le chemin émet sept appels là où deux suffiraient à servir les chiffres. Les
quatre cadres intermédiaires et annuels ne servent **qu'à** prouver la fenêtre.

Ils sont déjà cachés chacun sous sa clé (`fundamentals`, 7 jours ; `profile`,
7 jours) : à cache chaud, la preuve coûte **zéro requête neuve**. À cache froid
elle coûte quatre requêtes — et un agrégat glissant servi sans sa fenêtre ne
valait pas d'être servi.

### 3.3 Un statut par CONCEPT, pas par payload — OUI

`ASML.AS` tranche : chiffre d'affaires prouvé à l'euro près, résultat net
divergent de **7,75 %**, flux d'exploitation invérifiable faute d'intérim à
jour. Trois statuts chez un même émetteur, sur un même arrêté. Un statut global
aurait menti dans les deux sens.

### 3.4 Mesurer l'opération de recomposition au lieu de la supposer — OUI, et c'était nécessaire

La première écriture sommait les quatre périodes pour **tous** les concepts.
C'était juste pour 16 des 19 et faux pour 3, dont deux de la façon la plus
discrète possible : un nombre d'actions quadruplé, servi sous un statut qui
accusait la source. Le coût de la correction est une table d'opérations de trois
lignes et un champ `aggregation` dans le payload. **Le bénéfice est que le seul
statut qui accuse la source ne se déclenche plus que quand la source a
réellement tort** — 1 cellule sur 172 au lieu de 11.

### 3.5 Une route neuve plutôt qu'un paramètre sur `/fundamentals/long` — OUI

La forme TTM est **plus étroite** (19 concepts contre 37) et **de nature
différente** (une période contre une série). La glisser dans le payload existant
aurait obligé `/quality` et les blocs de valorisation, qui le lisent, à savoir
quelle forme ils reçoivent. Une route distincte, ajoutée en FIN de fichier, ne
touche à aucun consommateur.

### 3.6 Un PARAMÈTRE MCP plutôt qu'un outil neuf — OUI, et imposé

Le compteur d'outils est épinglé à **75** par plusieurs tests, et un autre
chantier le détient. `ticker_fundamentals_long` reçoit donc
`period: str | None = None`, selon la convention du dépôt (`X | None = None` +
`if v is not None`, déjà suivie par sept paramètres). Le compteur ne bouge pas.

**Si un outil dédié était jugé préférable** — il le serait, pour qu'un agent
trouve le TTM par son nom plutôt que par un paramètre d'un outil annuel — le nom
proposé est **`ticker_fundamentals_ttm`**. Il n'est **pas** créé ici.

### 3.7 Un TTL de 24 h et non les 7 jours de `fundamentals` — OUI

Le TTL se cale sur la fréquence de CHANGEMENT. **40 cotations sur 43** portent un
arrêté au `2026-06-30` : la colonne entière se décale d'un coup quand le
trimestre tombe. Sous 7 jours, la publication du jour resterait invisible une
semaine sur la grandeur dont la fraîcheur est la seule raison d'être.

### 3.8 404 et non 200-avec-raison quand rien n'est servi — OUI, par voisinage

La famille voisine `/fundamentals/long` lève `TickerNotFoundError` quand aucune
série n'est servie, et rend donc un 404. `/fundamentals/ttm` fait pareil :
`VOXR.DE` et `SPY` sortent en 404, jamais en 200 avec 19 concepts vides.

Le refus **partiel** est distinct : `IBE.MC` et `RELIANCE.NS` servent le compte
de résultat et pas le flux (**2 cotations sur 31** hors US). Ils sortent en 200,
avec les concepts de flux à `null` et la raison `ttm_cashflow_frame_empty` —
jamais un `0.0`, qui aurait été parfaitement plausible pour Iberdrola.

---

## 4. Ce que ce chantier NE livre PAS

- **Rien côté front.** La route et l'outil MCP sont servis ; aucun onglet ne les
  affiche. Le contrat d'API est stable et documenté ici.
- **Aucun ratio TTM** (PER glissant, VE/EBITDA glissant, flux libre glissant).
  Ils demandent un cours et une capitalisation, et surtout une décision sur ce
  qu'on fait d'un numérateur dont la fenêtre n'est pas prouvée. C'est un
  chantier séparé, et il doit lire `window.status`.
- **Aucune ingestion, aucun DDL, aucun rafraîchissement planifié.** Le payload
  est recomposé à la demande depuis des caches existants ; il n'y a aucun jeu
  reconstruit, donc aucune planification à poser.
- **Aucune confirmation des 69 cellules invérifiables.** Elle demanderait les
  communiqués semestriels des émetteurs, qui ne sont pas une source câblée.

---

## 5. Verdict sur la case

La case « TTM hors US (`ttm_income_stmt`, `ttm_cashflow`) » est **servable, et
elle n'est pas ce que son libellé annonçait.**

Ce qui est tenu : les deux attributs répondent sur **30 sur 31** et **28 sur 31**
cotations locales hors US, dans la devise de publication, et le payload sert 19
concepts de flux avec un arrêté et une fenêtre qualifiée.

Ce qui ne l'est pas, et qui doit être dit : **la fenêtre de douze mois n'est
prouvable que sur 103 cellules sur 172**, et **sur zéro** pour `RIO.L`, la
cotation qui justifiait la case. Un terminal qui afficherait « CA (TTM) : 61 793
M USD » pour `RIO.L` sans montrer que cette fenêtre est invérifiable servirait
un chiffre sans sa mesure. Le back refuse de le faire en silence : il sert le
statut à côté du chiffre. **C'est au front de le montrer** — et tant qu'il ne le
montre pas, la case n'est honnête qu'à moitié.
