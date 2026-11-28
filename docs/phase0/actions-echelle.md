# D72-0 — nombre d'actions déposé hors d'échelle

Mesuré le 2026-11-28 vers 19:35 UTC depuis le poste, par le chemin de
`/fundamentals/long` (`EDGARService` pour les cotations US, normalizer Yahoo
pour les autres, cache désactivé). Rejouable :
`scripts/measure_actions_echelle.py` puis
`scripts/measure_actions_echelle_depots.py` (`--fetch` fige les deux `.json`
voisins).

**Panel** : portefeuille, watchlist, premier pair de chacun, 21 titres
(17 SEC, 4 Yahoo). **Seuil, écrit avant la lecture** : rapport au témoin du même
exercice hors de [1/100 ; 100]. Témoin : résultat net / BPA dilué ; sans lui,
l'autre concept d'actions.

| verdict | points |
|---|---|
| dans l'échelle (facteur 3) | 424 |
| écart entre 3 et 100, non jugé | 3 (`AXGN` 2011, `ACIW` 2012, `COLL` 2013, tous à la clôture) |
| **hors d'échelle** | **5** |
| sans témoin | 3 (`RIO` 2015-2017, BPA en cents retiré par D12) |

Aucun point hors d'échelle sur les quatre titres Yahoo (4 exercices chacun au
plus).

## Les cinq points, et la cause

| titre | concept | exercice | servi | dépôt antérieur du même exercice |
|---|---|---|---|---|
| `MPWR` | diluées | 2010 | 37 826 | 37 826 000 (10-K du 2012-03-12) |
| `MPWR` | clôture | 2012 | 35 673 | 35 673 282 (10-K du 2013-03-05) |
| `KEX` | diluées | 2019 | 59 909 | 59 909 000 (10-K de 2020 et 2021) |
| `AXGN` | diluées | 2016 | 30 702 | 30 702 164 (10-K de 2017 et 2018) |
| `AXGN` | diluées | 2017 | 33 323 | 33 322 767 (10-K du 2018-02-28) |

Rapport au témoin : 0,00097 à 0,0010 sur les cinq. **La cause est établie** : un
10-K plus récent redépose l'exercice comparatif en milliers sous l'unité
`shares`, et `build_concept` garde le dépôt le plus récent. Les cinq ont un
dépôt antérieur à la bonne échelle.

## Ce qu'en tirent les routes

- `ticker_fundamentals_long` : sert la valeur telle quelle (c'est le gel).
- `ticker_shareholder_returns("AXGN")`, MCP : actions **−99,9 %** en 2016 puis
  **+111 316 %** en 2018. La capitalisation d'`AXGN` n'est pas touchée (base :
  actions à la clôture).
- `ticker_quality("MPWR")`, MCP : capitalisation 2012 de l'Altman Z
  **794 794 $** au lieu d'environ 795 M$ ; critère Piotroski « pas d'émission »
  réussi en 2012 (−99,9 %) et échoué en 2013 (+107 239 %).
- `ticker_valuation_bands` (`KEX`, `MPWR`) : déjà mesuré à la ligne D72-0 de
  `docs/chantiers.md`.
- `ticker_dcf` : **lu dans le code**, non appelé : il lit les actions de
  l'exercice évalué ; aucun des cinq points n'est un dernier exercice.

## Ce que la mesure tranche pour D72-1

- Retirer l'exercice n'est pas nécessaire sur le panel : la valeur juste est
  **déposée**. Servir le dépôt antérieur à la bonne échelle, nommer le chiffre
  écarté dans `coverage`, retirer l'exercice seulement si aucun dépôt ne
  convient. Aucune multiplication par 1 000.
- Juger sur le témoin, pas sur le seul écart entre dépôts : un regroupement
  d'actions de plus de 100 pour 1 retraité plus tard aurait la même allure.
- Sans témoin, rien n'est touché.

## Ce que ça ne mesure pas

Les exercices hors du panel, les autres concepts exprimés en actions, et les
montants en devise déposés à la mauvaise échelle.

## D72-1 — la règle passée sur toute l'archive SEC

Mesuré le 2026-11-28 vers 20:30 UTC, sur les **20 609** émetteurs de
`companyfacts.zip` (archive du poste, hors dépôt), par `extract_fundamentals`
lui-même. Fixtures réelles des cinq points : `scripts/extract_shares_scale_fixtures.py`.

**La règle de la ligne D72-1 telle qu'écrite (facteur 100 seul) retirait des
actions justes.** Premier passage : 944 remplacements, 2 288 retraits. En lisant
les cas proches du seuil :

- regroupements d'actions dont le BPA a été retraité et pas le nombre d'actions
  de l'époque : `BIOLASE` 2021 (rapport 108), Expand Energy 2019 (116) ;
- témoins faux : BPA arrondi au cent (Zion Oil 2021, 364 M d'actions justes,
  rapport 1 359 ; Fannie Mae 2016 et 2021, 0,0048 et 0,0027), résultat net et BPA
  de signes opposés (Dominari 2011), Centerspace 2021 (224).

D'où trois resserrements, chacun pour une cause lue :

| garde | pourquoi |
|---|---|
| témoin seulement si résultat net et BPA ont le même signe | Dominari 2011 |
| témoin seulement si \|BPA\| ≥ 0,10 (arrondi ≤ 5 %) | Zion Oil, Fannie Mae |
| corriger seulement un rapport à moins de 0,25 décade d'une puissance de 1 000 (ou un zéro) ; les autres hors d'échelle sont **nommés** (`not_judged`), servis tels quels | regroupements, Centerspace |

**Résultat final** : 730 points remplacés chez 495 émetteurs (646 à moins de
0,05 décade de la puissance de 1 000), 1 712 retirés chez 880 émetteurs (aucun
dépôt antérieur à l'échelle ; 270 sont des zéros), 341 nommés sans être touchés.
Le panel de D72-0 reste exactement à **5 remplacés, 0 retiré**.

**Ce qui reste douteux** : quelques retraits du côté « mille fois trop grand »
sont des regroupements d'un facteur voisin de 1 000 (Dryships 2014 à 754, The
Container Store 2013 à 696). Les retraits récents (72 points de 2025, 9 de 2026)
font perdre sa capitalisation à un émetteur qui dépose TOUJOURS ses actions en
milliers (Dillard's) : elle était fausse d'un facteur 1 000, elle devient absente.
