# R89-1b — un découpage du détail d'indice qui tient sous le plafond

Sonde : `python -m scripts.measure_detail_indice` (le gel de R89-1 suffit pour
les tailles ; `--fetch` relit Yahoo).

R89-1 a livré sa Phase 0 et **manqué son propre C5** : le gabarit de R79 appliqué
tel quel pèse **265 790 octets** sur `^GSPC`, et **172 922** une fois les baisses
passées de la semaine au mois — le repli que C5 prévoyait. Au-dessus des
**102 400 octets** fixés, son protocole interdit d'ouvrir l'étape suivante
« avant qu'un autre découpage soit mesuré ». C'est l'objet de ce lot.

La répartition relevée sur `^GSPC`, baisses au mois :

| bloc | octets | part |
|---|---:|---:|
| `rolling_returns` | **89 757** | **52 %** |
| `level` | 29 009 | 17 % |
| `drawdown` | 28 421 | 16 % |
| `monthly_returns` | 23 066 | 13 % |

## Critères, posés le 2026-12-27 AVANT toute mesure

### C1 — le poids est-il au même endroit sur les douze ?

La répartition n'est connue que sur `^GSPC`. **Prédiction réfutable :
`rolling_returns` est le bloc le plus lourd des douze indices.** La raison
attendue est arithmétique — quatre horizons multiplient la série mensuelle par
quatre quand les trois autres blocs la portent une fois — mais elle n'a été
vérifiée sur aucun autre indice.

Si un indice contredit cette prédiction, **le découpage de C2 ne suffit pas** et
c'est le bloc réellement dominant chez lui qui commande la suite.

### C2 — le découpage, choisi maintenant : les rendements glissants à l'année

`rolling_returns` sert aujourd'hui un point **par mois** et par horizon (1, 3, 5
et 10 ans). Le découpage retenu : **un point par fin d'année civile, plus le
mois le plus récent, toujours.**

Deux décisions dans cette phrase, et chacune se justifie :

1. **La règle est UNIFORME, sans seuil d'ancienneté.** La file suggérait « au
   delà de N ans d'historique ». Je ne le retiens pas : un seuil donne deux
   formes au même champ selon l'indice, et c'est exactement ce que la doctrine
   du dépôt refuse ailleurs — « une règle unique appliquée partout n'a pas de
   jour de bascule » (section `Adj Close`). Un lecteur qui compare `^GSPC` et
   `^AXJO` ne doit pas avoir à vérifier lequel des deux a été échantillonné.
2. **Le dernier mois est servi en plus de la dernière fin d'année.** Sans cette
   garde, une série lue en novembre finirait sur décembre de l'an passé : un
   rendement glissant **vieux de onze mois**, servi sous un champ `latest` qui
   promet le contraire. Même défaut que les dates « à venir » du calendrier de
   dividendes, qui portaient la dernière date connue.

**Et l'échantillonnage est NOMMÉ dans le payload** (`sampling`), comme
`history_sampling` l'est déjà pour les sparklines hebdomadaires de la macro :
« une sparkline hebdomadaire étiquetée quotidienne serait un graphique faux ».

### C3 — les statistiques ne doivent PAS bouger d'un chiffre

C'est le critère qui peut faire échouer le lot, et c'est celui que je mesure en
premier. `rolling_returns` sert à côté de sa série un `min`, un `max`, une
`median_pct`, un compte de mois négatifs et un `latest`. **Ces cinq valeurs
doivent continuer d'être calculées sur TOUS les mois**, pas sur les points
échantillonnés.

Les calculer sur les points servis changerait leur sens sans rien dire : un
« pire rendement glissant à 10 ans » lu sur 97 décembres n'est pas le pire des
1 158 mois. **Prédiction réfutable : sur les douze indices et les quatre
horizons, les cinq valeurs sont identiques avant et après le découpage — 0
écart, pas « un écart négligeable ».**

Si une seule bouge, le découpage est mal posé et il est refait.

### C4 — le plafond, et ce qui tombe ensuite s'il est encore dépassé

Les douze indices, réponse en JSON compact, **sous 102 400 octets**, `^GSPC` et
`^N225` mesurés en premier comme les deux plus longs.

**Ce qui est coupé ensuite est nommé d'avance, pour ne pas être choisi en
regardant le résultat** : si un indice dépasse encore, c'est `level` (17 %) qui
passe à l'année, par la même règle et le même champ `sampling` — un niveau en
base 100 à la fin de chaque année reste lisible. `monthly_returns` et
`drawdown` ne sont pas candidats : ce sont les deux blocs dont la granularité
mensuelle est le sujet même du champ.

### C5 — le coût, et ce qui ne doit pas changer

Aucun appel réseau de plus : l'échantillonnage s'applique à la construction, sur
des séances déjà lues. Et le gabarit reste **partagé** avec la vue sectorielle
de R79 — donc le découpage s'y applique aussi, et les tailles des onze secteurs
sont remesurées. **Prédiction réfutable : aucun secteur ne grossit, et aucune de
leurs statistiques ne bouge.** Un gabarit qu'on forke par famille est la
première chose que ce dépôt interdit.

## Règle de décision, écrite avant de mesurer

- **C3 est bloquant.** Une statistique qui bouge, et le lot repart.
- **Si C4 passe sur les douze sans toucher à `level`, on ne touche pas à
  `level`.** Couper plus que nécessaire se paie en lisibilité, pas en octets.
- **Si C1 est réfuté**, l'indice fautif est traité par ce que sa propre
  répartition commande, et la réfutation est écrite avant la correction.
- Si un indice reste au-dessus après les deux coupes, **l'étape suivante ne
  s'ouvre toujours pas** : on écrit ce qui a été éliminé, comme R89-1 l'a fait.

## C1 — le poids est bien au même endroit, sur les douze

Répartition mesurée sur le gel de R89-1, baisses déjà au mois :

| indice | total | `rolling_returns` | part | `level` | `drawdown` | `monthly_returns` |
|---|---:|---:|---:|---:|---:|---:|
| `^GSPC` | 172 922 | **89 757** | **52 %** | 29 009 | 28 421 | 23 066 |
| `^N225` | 109 056 | **55 445** | **51 %** | 18 334 | 18 125 | 14 486 |
| `^IXIC` | 97 328 | 49 565 | 51 % | 15 683 | 16 329 | 13 088 |
| `^FTSE` | 74 765 | 36 894 | 49 % | 12 520 | 12 635 | 10 064 |
| `^HSI` | 70 256 | 34 454 | 49 % | 11 718 | 11 968 | 9 456 |
| `^RUT` | 68 509 | 33 511 | 49 % | 11 487 | 11 633 | 9 221 |
| `^GDAXI` | 68 335 | 33 438 | 49 % | 11 510 | 11 571 | 9 158 |
| `^FCHI` | 64 278 | 31 266 | 49 % | 10 703 | 11 009 | 8 645 |
| `^DJI` | 60 943 | 29 479 | 48 % | 10 282 | 10 340 | 8 194 |
| `^AXJO` | 59 184 | 28 396 | 48 % | 9 987 | 10 152 | 8 004 |
| `^KS11` | 52 567 | 24 891 | 47 % | 8 757 | 9 104 | 7 145 |
| `^STOXX50E` | 34 535 | 15 317 | 44 % | 5 680 | 6 191 | 4 697 |

**La prédiction tient : `rolling_returns` est le bloc le plus lourd des douze**,
de 44 % à 52 %, et la raison arithmétique attendue se vérifie — quatre horizons
portent la série mensuelle quatre fois quand les trois autres blocs la portent
une fois.

**Et exactement deux indices dépassent le plafond** : `^GSPC` (172 922) et
`^N225` (109 056), ceux-là mêmes que la file demandait de mesurer en premier.
Les dix autres étaient déjà sous les 102 400 — ce lot ne débloque donc pas une
famille entière, il débloque **les deux indices les plus lus**.

## C3 — les statistiques ne bougent pas d'un chiffre

Le critère bloquant, mesuré en premier. Pour chacun des 12 indices et chacun des
4 horizons, les 5 valeurs (`latest`, `min`, `median_pct`, `max`, `negative`) sont
comparées avant et après le découpage :

> **48 couples, 240 comparaisons, 0 écart.**

Les points servis tombent à **8,3 à 8,8 %** des mois calculés — un douzième,
comme attendu. `months_computed` porte désormais le compte réel à côté du `n` des
points servis, pour que l'écart se lise dans le payload et pas seulement ici.

### Un test du dépôt affirmait exactement l'inverse, et il a eu raison d'échouer

`test_a_rolling_return_is_annualised_between_two_month_ends` comparait `min` et
`negative` aux **points servis**. Tant que série servie et série calculée étaient
la même chose, l'assertion était juste et invisible ; au premier échantillonnage
elle est devenue la formulation précise du défaut que C3 interdit.

Ce que l'échec a chiffré, sur XLK à 3 ans : le pire rendement glissant vaut
**−38,1365 % sur les 216 mois** et **−34,9349 % sur les seuls décembres**, soit
**3,2 points d'écart sur le chiffre le plus lu du bloc**. Le test a été retourné
pour exiger les deux moitiés — l'égalité avec la statistique sur tous les mois,
**et** la non-égalité avec celle des points servis, faute de quoi il ne
prouverait rien sur ce jeu.

`test_every_series_says_its_start_its_source_and_its_frequency` a échoué lui
aussi, sur `annual_last` absent de sa liste de fréquences : c'est son travail,
une fréquence neuve ne doit pas entrer sans que personne la voie.

## C4 — les douze tiennent, et `^GSPC` garde 9 601 octets de marge

| indice | avant | après | gagné | bloc avant | bloc après |
|---|---:|---:|---:|---:|---:|
| `^GSPC` | 172 922 | **92 799** | 80 123 | 89 757 | 9 634 |
| `^N225` | 109 056 | **60 380** | 48 676 | 55 445 | 6 769 |
| `^IXIC` | 97 328 | 54 044 | 43 284 | 49 565 | 6 281 |
| `^FTSE` | 74 765 | 43 106 | 31 659 | 36 894 | 5 235 |
| `^HSI` | 70 256 | 40 903 | 29 353 | 34 454 | 5 101 |
| `^RUT` | 68 509 | 40 001 | 28 508 | 33 511 | 5 003 |
| `^GDAXI` | 68 335 | 39 905 | 28 430 | 33 438 | 5 008 |
| `^FCHI` | 64 278 | 37 782 | 26 496 | 31 266 | 4 770 |
| `^DJI` | 60 943 | 36 079 | 24 864 | 29 479 | 4 615 |
| `^AXJO` | 59 184 | 35 366 | 23 818 | 28 396 | 4 578 |
| `^KS11` | 52 567 | 31 969 | 20 598 | 24 891 | 4 293 |
| `^STOXX50E` | 34 535 | 22 644 | 11 891 | 15 317 | 3 426 |

**Aucun indice ne reste au-dessus de 102 400 octets.** Le pire cas, `^GSPC`,
passe de 169 % du plafond à **91 %**.

### Le total est DÉRIVÉ du gel, et le calcul est exact — pas une estimation

`rolling_returns` est sérialisé comme un bloc indépendant du reste : retirer
l'ancien et poser le nouveau déplace le total de **exactement** la différence de
leurs longueurs, la clé et les virgules autour étant inchangées. Et le bloc ne
dépend que des fins de mois, que le gel porte.

Ce qui autorise à l'écrire ainsi plutôt que de relire Yahoo, c'est un contrôle :
**le bloc recalculé depuis le gel retombe au caractère près sur la taille que
R89-1 avait mesurée, sur 12 indices sur 12.** Sans cet accord, le chiffre serait
une reconstruction plausible — exactement ce que ce dépôt refuse d'appeler une
mesure.

## C5 — le gabarit est partagé, et aucun secteur ne grossit

Le même module sert la vue sectorielle de R79. Les onze ETF, mesurés sur leur
propre gel :

| ETF | bloc avant | bloc après | gagné | servis / calculés (10 ans) |
|---|---:|---:|---:|---|
| XLK | 23 361 | 4 174 | 19 187 | 19 / 216 |
| XLF | 23 328 | 4 173 | 19 155 | 19 / 216 |
| XLY | 23 208 | 4 150 | 19 058 | 19 / 216 |
| XLE | 23 206 | 4 162 | 19 044 | 19 / 216 |
| XLI | 23 182 | 4 157 | 19 025 | 19 / 216 |
| XLU | 23 057 | 4 137 | 18 920 | 19 / 216 |
| XLV | 23 007 | 4 136 | 18 871 | 19 / 216 |
| XLB | 22 993 | 4 133 | 18 860 | 19 / 216 |
| XLP | 22 908 | 4 130 | 18 778 | 19 / 216 |
| XLRE | 7 225 | 2 787 | 4 438 | 2 / 14 |
| XLC | 5 091 | 2 497 | 2 594 | 0 / 0 |

> **Aucun secteur ne grossit, et 0 statistique bouge sur 220 comparaisons.**

XLC est le cas à garder : son horizon 10 ans n'a **aucun** point (`XLC` est coté
depuis 2018), et le découpage ne le transforme pas en série d'un point — il reste
vide, avec `insufficient_history`. Un test le verrouille, parce que c'est
précisément le genre de trou qu'un échantillonnage mal écrit comble sans le dire.

## La décision, et ce qui n'a PAS été fait

**`level` n'a pas été touché.** La règle de décision, écrite avant la mesure,
disait : « si C4 passe sur les douze sans toucher à `level`, on ne touche pas à
`level` ». C4 passe, donc le bloc de niveau reste au mois — 17 % de la réponse
conservés, et un test verrouille qu'il n'a ni `sampling` ni fréquence annuelle.
Couper plus que nécessaire se paie en lisibilité, pas en octets.

Ce que ce lot **ne** fait pas : il ne porte pas la route. R89-1 interdisait
d'ouvrir l'étape suivante « avant qu'un autre découpage soit mesuré » ; c'est
fait, et la route reste un lot à part.

## Vérifications

| contrôle | résultat |
|---|---|
| tests du lot | **10 passent** |
| `tests/test_sector_detail.py` | **27 passent** (2 retournés) |
| périmètre `sector`, `secteur`, `indice`, `rolling` | **278 passent**, 1 sauté |
| appels réseau pour ce lot | **0** — tout vient des deux gels |
