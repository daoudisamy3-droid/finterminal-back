# D203-9 : des sous-colonnes sous un intitulé commun (Diamondback, Moelis, Rollins)

Causes, règles et critères écrits le 2026-12-17, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_sous_titres_communs`.

## Constat

Lu en direct à la SEC. Sept sociétés détaillent une donnée en plusieurs colonnes, sous un intitulé
qui les coiffe ; les sous-titres ne sont pas reconnus, donc aucune ligne ne tombe sur son total :

| Titre | Intitulé commun | Sous-titres | Servi avant |
|---|---|---|---|
| `FANG` | Stock Awards | Performance-based, Time Vested | rien, 16 lignes non lues |
| `MC` | Stock Awards | Annual Awards, One-Time Retention Award, One-Time Performance Award | rien, 16 |
| `ROL` | Equity Awards | RSA, PSU | rien, 15 |
| `CW` | Stock Awards ; Non-Equity Incentive Plan Compensation | Performance Share Units, Restricted Stock Units ; Annual Plan, Long-Term Plan | 5 lignes sur 13 |
| `WS` | Non-Equity Incentive Plan Compensation | Annual Incentive Bonus, Performance Award | 7 sur 14, **et une partie de l'intéressement servie comme le tout** (Gilmore 2026 : 1 805 347 pour 3 005 347) |
| `VNOM` | Stock Awards | Performance Based, Time Vested | 15 lignes, actions vides |
| `FOXF` | Stock Awards | Elective Cash-to-PSU Conversion, RSU Award, PSU Award, Revenue Growth Outperformance Award | 12 lignes, actions vides |

`FOXF` a été trouvé par un premier rejeu du gel, les six autres étaient connus.

## Règles

- **R1** : les sous-colonnes d'un intitulé « Stock Awards » ou « Non-Equity Incentive » sont
  additionnées sous cet intitulé. Le groupe s'arrête à l'intitulé suivant de sa ligne, ou à une
  colonne d'une autre donnée (`CW`, « Option Awards »).
- **R2** : sans intitulé suivant pour le borner (`MC`, `VNOM`), chaque sous-titre doit parler d'actions :
  la somme tomberait aussi juste avec une colonne étrangère au groupe.
- **R3** : « Equity Awards » n'est réuni en actions que si chaque sous-titre le dit (`ROL` : RSA, PSU).
  Une option ou un droit à la plus-value arrête le groupe.
- **R4** : quand la ligne des sous-titres ne porte qu'eux (`ROL`, `WS`), ils sont placés sous leur intitulé ;
  s'ils débordent, deux groupes se partagent la ligne et rien n'est réuni.
- **R5** : ne joue que quand une ligne manque ou tombe à côté de son total. Le tableau est servi entier
  ou pas du tout, aucune ligne servie ne disparaît, une ligne juste ne change pas.

## Critères (fixés avant lecture)

Deux panels neufs, sans aucun titre gelé ni relu par un lot de paie : `neuf`, le tirage de D203-7 (60 au
plus) ; `cible`, 60 circulaires que la recherche plein texte de la SEC rend pour « Time Vested », « Annual
Incentive Bonus », « Performance Share Units » ou « Restricted Stock Units ».

- **C0** : en direct, les sept titres servent toutes leurs lignes (16, 16, 15, 13, 14, 15, 12) et les montants publiés.
- **C1** : sur le gel, aucune ligne juste ne change, aucune ne disparaît.
- **C2** : chaque société changée du gel est relue à la main, trois lignes au plus.
- **C3** : sur les deux panels, aucun montant juste ne change ; chaque changement est relu.
- **C4** : le nombre de tableaux à sous-colonnes des panels est dit, et aucun n'en sert une partie comme le tout.
- **C5** : aucune lecture au-delà de 12 s (plafond de la route : 18 s).
- **Refus** : un seul montant servi sous un mauvais intitulé. Aucune règle retouchée après lecture sans
  un panel de plus.
