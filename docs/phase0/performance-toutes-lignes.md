# D131 — la performance « totale » oublie les lignes vendues

Rejouable : `python -m scripts.measure_performance_toutes_lignes` (hors réseau,
sur le gel 22-0 des 46 transactions et `performance-toutes-lignes-servi.json`)
→ `performance-toutes-lignes.json`. Relevé au MCP le 2026-12-07 à 11:05 UTC.

**Ordre des choses** : la file donnait déjà l'écart attendu (environ +35,15 €) et
le relevé a été lu avant que les trois critères soient écrits. Ils ne sont donc
pas aveugles. C1 est jugé par le compte lui-même, pas par un seuil choisi.

## Deux façons de compter les lignes vendues

| | résultat | écart au compte (C1, 0,02 € admis) |
|---|---|---|
| servi aujourd'hui, lignes ouvertes seules | +42,67 € | |
| A : ouvertes + `realized_pnl_eur` + dividendes des vendues | +35,17 € | **−2,61 €**, refusé |
| **B : ventes + dividendes + valeur − achats** | **+37,76 €** | **−0,01 €**, retenu |

Le compte : (solde des flux + valeur des titres) − (versements − retraits), soit
+37,77 €. Le centime restant est l'arrondi du courtier sur les quatre ventes,
déjà attribué dans `portfolio_cash.py`. C1 n'est pas une source extérieure : il
relit les mêmes transactions par un autre chemin (solde recomposé, versements).

**L'estimation de la file (+35,15 €) était la façon A, donc fausse de 2,61 €.**
`realized_pnl_eur` convertit un résultat en dollars au change du jour de la
lecture et ignore le change entre l'achat et la vente :

| vendue | servi | au change de ses opérations |
|---|---|---|
| CRWD | +0,90 € | +0,96 € |
| NVO | **−1,73 €** | **+0,13 €** |
| VOXR | −6,77 € | −6,08 € (+0,09 € de dividende) |

- **C2** : en A, la part déjà vendue bouge encore avec le dollar (−0,38 € s'il
  prend 5 %) ; en B, elle ne bouge plus.
- Avec les liquidités au change du jour, le compte donne +36,38 € : 1,40 € de
  moins, la dérive de change des dollars passés en caisse. Elle n'appartient à
  aucun titre et reste hors du résultat des lignes.

## La base du pourcentage

Cumul des achats, frais compris : 429,36 €, soit **+8,80 %** (15,27 % servi sur
les seules lignes ouvertes). C3 : sans vente, cette base est le capital investi
servi (279,38 € des deux côtés), donc le pourcentage garde sa définition. Limite :
l'argent d'une vente réinvesti y compte deux fois. Les versements nets (414,74 €,
+9,11 %) sont écartés : ils contiennent les liquidités jamais placées.

## Ce qui est servi

`totals.all_lines` : `pnl_eur`, `pnl_pct` et sa base, part des lignes ouvertes et
des lignes vendues, `unavailable_reason`. Une ligne sans prix ou un ordre sans
change rend le résultat `null`, jamais un total partiel. Une vente PARTIELLE y
entre aussi, alors que ni `total_pnl_eur` ni `realized_pnl_eur` ne la portent
(aucun cas sur le compte).

`fees_pct_of_total_pnl` divise maintenant les frais de toutes les lignes par le
résultat de toutes les lignes : **37,0 %** au lieu de 32,8 %.

**Non compté** : un dividende détaché et jamais saisi (RIO, août 2026, 1,14 $
bruts). La ligne est nommée dans `lines_with_unrecorded_dividends`, comme EOG
dont le détachement d'octobre est encore en attente.

**Non corrigé ici** : `realized_pnl_eur` lui-même (D132) et l'affichage (F98).

## D132 : `realized_pnl_eur` prend les mêmes flux

Chaque opération au change enregistré avec elle : CRWD +0,96 €, NVO +0,13 €,
VOXR −6,08 €, total **−4,99 €** au lieu de −7,60 €. Avec les 0,09 € de dividende
de VOXR, c'est la part vendue de `totals.all_lines` (−4,91 €). Rejoué sur le gel
des 46 transactions par `tests/test_portfolio_realized.py`.

**Vente partielle, décidé** (aucun cas sur le compte) : son résultat est servi sur
la ligne restée ouverte et compté dans le total. Le coût sorti est le prix moyen
en euros, la règle déjà suivie en devise. Le laisser dehors le perdait : il n'était
ni dans `total_pnl_eur` ni dans `realized_pnl_eur`. Même chose pour une ligne
soldée puis rachetée, dont le premier résultat disparaissait au rachat.

**L'écart avec la 2074 reste** : elle convertit au fixing BCE et sort NVO à
−0,64 €, contre +0,13 € ici. Deux changes du même jour suffisent à inverser un
résultat aussi petit ; pour déclarer, c'est la 2074 qui compte.
