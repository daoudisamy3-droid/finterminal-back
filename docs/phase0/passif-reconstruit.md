# Phase 0 — D33 : le total du passif, reconstruit par différence, redonne-t-il celui que l'émetteur publie ?

Rejouable, hors réseau :

    python -m scripts.measure_passif_reconstruit --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/passif-reconstruit.json`.

## Le défaut

Relu au MCP le 2026-11-27 à 00:52 UTC : `ticker_tear_sheet("EOG")` (détenu) et
`("KEX")` (watchlist) servent `altman_z.value` `null`, `missing_inputs:
["liabilities[2025]"]`. Le concept `liabilities` (`app/services/xbrl_facts.py`)
ne lit que le tag `Liabilities`, que ces émetteurs ne déposent pas. La
reconstruction « total passif + fonds propres − fonds propres » a été
**refusée sans mesure d'écart** au lot qualité (`quality-scores.md` §1.2) :
total non publié, et le choix des fonds propres changerait le chiffre.

Cette mesure ne rouvre pas ce refus. Si elle passe ses critères, la question
« servir un total reconstruit et nommé, ou garder `—` » part à Daoudi en
ticket `arbitrage` ; sinon D33 passe `BLOQUÉ`. Rien dans `app/` dans les deux
cas.

## Le protocole, fixé AVANT la lecture

**Archive** : `mesures/companyfacts.zip` (bulk SEC du 2026-11-23), lue fichier
par fichier, taxonomie `us-gaap`, unité `USD` seulement.

**Le bilan retenu par émetteur** : le dernier dépôt annuel domestique
(`DOMESTIC_ANNUAL_FORMS` : 10-K, 10-K/A, 10-KT, 10-KT/A) **déposé depuis le
2024-01-01** qui porte `LiabilitiesAndStockholdersEquity` ; dans ce dépôt
(même `accn`), la date de clôture la plus récente de ce tag. Toutes les autres
valeurs se lisent dans **le même dépôt et à la même date**, jamais ailleurs.
Un tag présent deux fois avec deux valeurs différentes à cette date rend la
ligne **ambiguë** (comptée, écartée).

**La reconstruction**, écrite avant lecture :

    L* = LSE − E − T

- `LSE` = `LiabilitiesAndStockholdersEquity` ;
- `E` = `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`
  s'il est déposé ; sinon `StockholdersEquity` + `MinorityInterest` (ce
  dernier compté 0 s'il n'est pas déposé, et le cas est compté à part) ;
  ni l'un ni l'autre : **non reconstructible** ;
- `T` (fonds propres temporaires, « mezzanine ») =
  `TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterest`
  s'il est déposé ; sinon la somme de ceux déposés parmi
  `TemporaryEquityCarryingAmountAttributableToParent` et
  `RedeemableNoncontrollingInterestEquityCarryingAmount` ; aucun : 0.

**Population A (jugée)** : les bilans retenus qui portent aussi `Liabilities`
(même dépôt, même date) et dont `L*` se calcule. Écart relatif
`e = |L* − L| / L`, `L` = `Liabilities` publié. `L ≤ 0` : ligne écartée et
comptée.

**Population B (celle qui manque)** : les bilans retenus **sans**
`Liabilities`. On y calcule `L*` sans juge, et on contrôle l'encadrement
`LiabilitiesCurrent ≤ L* ≤ LSE` quand `LiabilitiesCurrent` est déposé. `EOG`
et `KEX` (CIK lus dans l'archive, pas de mémoire) y sont nommés.

### Critères, écrits avant la lecture

- **C1 — la reconstruction redonne le total publié** : dans A, au moins
  **95 %** des lignes à `e ≤ 1 %`. La part à `e ≤ 0,1 %` (arrondi de
  présentation) est donnée à côté, sans seuil.
- **C2 — elle se calcule là où elle manque** : dans B, `L*` se calcule pour
  au moins **80 %** des lignes, **et** pour `EOG` et `KEX`.
- **C3 — elle reste vraisemblable là où elle manque** : dans B, parmi les
  lignes où l'encadrement se contrôle, au moins **98 %** le respectent.

**D33-0 passe** si C1, C2 et C3 tiennent. Sinon `BLOQUÉ`, la cause nommée.

### Ce qui est donné à côté, sans critère

- l'effet sur le Z″ servi, le seul score dont le passif est le dénominateur
  d'un terme (`x4 = fonds propres / passif`, coefficient 1,05) : pour chaque
  ligne de A, `ΔZ″ = 1,05 × StockholdersEquity × |1/L* − 1/L|` ; nombre de
  lignes à `ΔZ″ ≥ 0,10` (les seuils servis 1,10 et 2,60 sont à 1,50 l'un de
  l'autre) ;
- les vingt plus grands écarts de A, avec les tags déposés, pour nommer les
  causes ;
- la part de A où `MinorityInterest` manque alors que l'écart dépasse 1 %.

### La limite, nommée avant la lecture

A n'est pas B. Les émetteurs qui déposent `Liabilities` peuvent présenter
leur bilan autrement que ceux qui ne le déposent pas (une ligne propre que la
formule n'attrape pas, par exemple). C1 juge la formule là où on peut la
juger ; C3 n'est qu'un garde-fou de vraisemblance sur B, pas un juge. La
réponse à Daoudi le dira.

## Résultats — lus le 2026-11-27, protocole poussé avant (`452cf35`)

20 609 fichiers lus, aucun illisible ; 3 961 sans `us-gaap`, 10 228 sans bilan
annuel domestique déposé depuis 2024, aucune ligne ambiguë. **A : 5 628
bilans** (101 sans fonds propres, 8 à passif nul ou négatif, écartés).
**B : 683 bilans** sans `Liabilities` (11 %, comme au lot qualité).

| critère | seuil | mesuré | verdict |
|---|---:|---:|---|
| C1 — `e ≤ 1 %` dans A | 95 % | **94,88 %** (5 340 / 5 628) | **tombe** |
| C2 — `L*` calculable dans B, EOG et KEX compris | 80 % | 96,05 % (656 / 683), EOG et KEX oui | tient |
| C3 — encadrement respecté dans B | 98 % | **81,99 %** (528 / 644) | **tombe** |

**D33-0 ne passe pas : D33 passe `BLOQUÉ`.** Aucun ticket `arbitrage` : le
protocole n'en ouvre un que si les trois critères tiennent.

### C1 : ce que sont les 288 écarts

- 94,10 % de A tombent à `e ≤ 0,1 %` : quand la formule tombe juste, elle
  tombe juste au million près. Les écarts ne sont pas de l'arrondi : **256 sur
  288 dépassent 5 %**, 32 seulement sont entre 1 et 5 %.
- 276 sur 288 sont positifs (`L* > L`) : un poste entre le passif et les fonds
  propres que la formule n'enlève pas.
- 101 sur 288 sont des sociétés dont le nom porte « Acquisition » (décompte
  lexical, 306 dans A) : leurs actions remboursables sont déposées sous un tag
  que la formule ne lit pas (écarts de plusieurs centaines de fois le passif).
- Les 187 autres comptent de vrais émetteurs suivis : **BlackRock 5,0 %,
  Franklin Templeton 5,9 %, Digital Realty 6,1 %, SL Green 6,6 %, Ventas
  2,6 %, RingCentral 10,7 %, Federated Hermes 6,9 %** — gestionnaires d'actifs
  et foncières, dont les intérêts minoritaires remboursables ou les fonds
  consolidés se déposent sous des tags propres.
- 196 des 288 n'ont pas de `MinorityInterest` déposé : la règle « 0 s'il
  manque » est en cause dans deux tiers des écarts.
- Effet sur le Z″ servi : `ΔZ″ ≥ 0,10` sur **186 lignes sur 5 370** (3,5 %).

### C3 : tombé, et le protocole y a sa part

115 des 116 bilans hors encadrement ont des **fonds propres négatifs**
(American Airlines, Lumen, HP, McDonald's…) : leur passif dépasse le total du
bilan, et l'encadrement `L* ≤ LSE` écrit avant la lecture était faux pour eux.
Deux lignes seulement passent sous le passif courant. **Constaté après la lecture, donc sans effet sur le
verdict** : C3 reste tombé tel qu'écrit, et C1 suffit à fermer.

### EOG et KEX

| | `LSE` | fonds propres | temporaires | `L*` | passif courant |
|---|---:|---:|---:|---:|---:|
| EOG, 10-K 2025 | 51 799 M$ | 29 833 M$ (part du groupe, aucun minoritaire déposé) | — | **21 966 M$** | 4 691 M$ |
| KEX, 10-K 2025 | 6 008,0 M$ | 3 382,8 M$ (minoritaires compris) | — | **2 625,3 M$** | 706,5 M$ |

Recoupé au MCP le 2026-11-27 (`ticker_fundamentals("EOG")`, source Yahoo) :
« Total Liabilities Net Minority Interest » 2025 = **21 966 M$**, identique.
Pour ces deux titres la formule tombe juste ; c'est sur l'ensemble des
déposants qu'elle n'atteint pas le seuil fixé.

## Décision et livraison — option A (2026-12-27 et 2026-12-28)

Daoudi a tranché le 2026-12-27 (`#1421`) : **servir le total reconstruit,
nommé comme tel, `null` là où la reconstruction échoue**, en connaissant le
94,88 % ci-dessus. Livré par D33 :

- `xbrl_facts.liabilities_reconstructed` : bloc `liabilities_reconstructed`
  de `/fundamentals/long`, à part de `concepts.liabilities` (qui reste le seul
  total publié), us-gaap seulement (`measured_on_us_gaap_only` sinon) ;
- la règle de la Phase 0 inchangée, chaque poste lu **dans le dépôt du total
  retenu** (même date, même jour de dépôt) ; refus nommés : `equity_not_filed`,
  `non_positive`, `below_current_liabilities`,
  `component_filed_twice_with_two_values` ;
- `/quality` lit ce passif quand le total publié manque et le dit par score
  (`reconstructed_inputs`), la fiche synthèse aussi.

**La règle servie, rejouée sur la même archive** (le code servi lui-même,
`python -m scripts.measure_passif_reconstruit_servi --archive mesures/companyfacts.zip`,
`docs/phase0/passif-reconstruit-servi.json`, 779 s) : là où `Liabilities` est
publié, on le cache à la règle et on compare, un bilan par émetteur, déposé
depuis 2024.

| | mesuré |
|---|---:|
| bilans jugés | 6 296 |
| à 1 % près | **6 004 (95,36 %)** |
| au millième près | 94,62 % |
| écarts > 1 % sans minoritaire déposé | 194 |
| émetteurs sans total publié qui reçoivent un passif (dépôts depuis 2024) | **767** (2 597 exercices) |

Un premier passage (12:10 UTC) lisait chaque poste à son DERNIER dépôt : les
fonds propres d'un exercice venaient du tableau de variation d'un 10-K plus
récent que le bilan, et EOG ne recevait que 2025 et 2024. Lu dans le dépôt du
total, EOG reçoit 18 exercices (2008-2025) et Kirby 17.

Recoupé au MCP le 2026-12-28 (`ticker_fundamentals("EOG")`, Yahoo, « Total
Liabilities Net Minority Interest ») : 2025 **21 966**, 2024 **17 835**,
2023 **15 767**, 2022 **16 592** M$ — les quatre identiques au reconstruit.
Z″ servi sur les jeux du bulk : EOG 4,50 (2025), Kirby 4,12.

### Rouvrir seulement si

une règle écrite d'avance qui lit **aussi** les tags d'actions remboursables
et d'intérêts minoritaires remboursables, et qui ne compte pas un
`MinorityInterest` absent pour 0, passe C1 sur un panel **neuf** (une autre
année de dépôt, par exemple les 10-K déposés en 2023), avec un encadrement
corrigé pour les fonds propres négatifs.
