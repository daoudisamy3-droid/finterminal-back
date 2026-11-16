# Phase 0 — dette D12 : un BPA déposé en cents sous l'unité `USD/shares`

Mesuré le 2026-11-16 par le pilote local, en relisant R8 (rapports 20-F).
Rejouable sans réseau : `python -m scripts.measure_bpa_echelle` (sortie
`docs/phase0/bpa-echelle.json`), sur les 14 companyfacts figés dans
`tests/fixtures/xbrl/`.

## 1. Le symptôme, sur le payload servi

`ticker_fundamentals_long("RIO")` (MCP, 2026-11-16) sert `eps_diluted` en
`USD/shares` :

| exercice | BPA servi | résultat net / actions diluées | rapport | dépôt |
|---|---|---|---|---|
| 2015 | −47,5 | −0,4746 | 100,08 | 20-F/A du 2018-03-29 |
| 2016 | 255,3 | 2,5528 | 100,01 | 20-F du 2019-03-04 |
| 2017 | 486,919 | 4,8691 | 100,00 | 20-F du 2020-02-28 |
| 2018 | 7,876 | 7,876 | 1,00 | 20-F du 2021-03-02 |

Un BPA de **486,92 $** pour une action à ~60 $. Aucun test rouge, aucune
erreur : le chiffre est plausible pour un modèle, faux d'un facteur 100.

## 2. La cause : le déposant, pas le parseur

Les faits bruts de `DilutedEarningsLossPerShare` (fixture `RIO.json`) :

- les 20-F déposés de **2018 à 2020** portent le BPA **en cents US** sous
  l'unité `USD/shares` (2018 : `787.6`, 2017 : `486.9` puis `486.919`) ;
- le 20-F du **2021-03-02** redépose 2018 **en dollars** (`7.876`) ;
- **2015, 2016 et 2017 ne sont jamais redéposés** après 2020.

La règle « le dépôt le plus récent gagne » (`series_for_tag`) répare donc 2018
toute seule et laisse les trois exercices précédents en cents. Le défaut n'est
pas réparable par un meilleur choix de dépôt : aucun dépôt ne porte la bonne
valeur.

## 3. L'étendue, sur les 14 companyfacts figés

77 exercices comparables (BPA, résultat net et actions diluées servis, résultat
implicite non nul) sur 14 fixtures, dont 7 déposants 20-F (ASML en us-gaap ;
BHP, DEO, EQNR, RIO, SAP, TM en ifrs-full). Les fixtures US (AAPL, EOG, GE,
JNJ, WMT) sont élaguées et ne comparent aucun exercice : le panel ne dit rien
des déposants 10-K.

- **74 rapports sains, de 0,2013 à 1,0205.**
- **3 hors bande, tous RIO 2015-2017, de 100,0012 à 100,0846.**
- **Rien entre 1,03 et 100** : la bande qui sépare les deux populations est
  large de deux ordres de grandeur.

Le point bas, **TM 2020 à 0,2013**, n'est PAS une erreur d'unité : Toyota a
fractionné son action par 5 en octobre 2021, et l'exercice 2020 sert un BPA et
un nombre d'actions qui ne sont pas sur la même base de fractionnement. C'est un
autre défaut, nommé ici et laissé hors de cette dette : un facteur 5 n'est pas
un facteur 100, et la règle ci-dessous ne le touche pas.

## 4. La règle retenue

Un point de `eps_diluted` dont le rapport à `net_income / shares_outstanding_diluted`
du même exercice tombe à **100 ± 5 %** (95 à 105) est **retiré de la série**
et nommé dans `coverage.per_share_scale_check.rejected`, avec la valeur
déposée, le BPA implicite, le rapport, le formulaire et la date de dépôt.

- **Jamais divisé par 100.** Une valeur reconstruite ressemble trait pour trait
  à une valeur déposée ; le dépôt ne sert nulle part la bonne. Le BPA implicite
  est servi À CÔTÉ, comme une preuve, jamais à la place.
- **Seul le facteur 100 est visé** : c'est le seul mesuré, et sa cause (cents
  sous une unité en dollars) est établie au §2. Un autre écart reste servi tel
  quel.
- **Un exercice non vérifiable n'est pas retiré** : sans résultat net ou sans
  actions diluées, le BPA reste servi et son année est listée dans
  `unchecked_years`, pour qu'on sache qu'il n'a pas été contrôlé.
- Le seul concept par action du dépôt est `eps_diluted` (relu dans `CONCEPTS`).

Prix : RIO perd trois exercices de BPA (11 → 8) ; aucun autre émetteur du panel
ne bouge. Cache `fundamentals_long` v8 → v9, sinon un titre déjà chaud servirait
les cents pendant 7 jours.
