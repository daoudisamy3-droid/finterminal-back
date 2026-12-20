# D226 — un exercice de 52 ou 53 semaines en écrase un autre

Mesure rejouable : `scripts/measure_exercice_53_semaines.py`, sur
`companyfacts.zip` (tous les déposants de la SEC). Aucun réseau.

## Le défaut

`xbrl_facts` range un exercice sous l'année **civile** de sa clôture. Un émetteur
qui clôt « le samedi le plus proche du 31 décembre » clôt tantôt fin décembre,
tantôt dans les premiers jours de janvier : deux exercices tombent alors la même
année, le plus récemment déposé efface l'autre, et une année voisine reste vide.

## La règle proposée

Une clôture datée du **1er au 7 janvier** appartient à l'exercice de l'année
d'avant. Sept jours : une semaine de calendrier 52/53 ne peut pas déborder de
plus. Les autres clôtures gardent leur année civile, y compris fin janvier.

## Critères, écrits AVANT lecture (2026-12-20)

| # | critère | seuil |
|---|---|---|
| C1 | l'exercice que l'émetteur se donne (`fy` du dépôt) est l'année d'avant, pour les clôtures du 1er au 7 janvier | 90 % au moins |
| C2 | les clôtures du 8 au 20 janvier sont rares et nommées ; aucune ne relève d'un calendrier 52/53 de fin décembre | lecture |
| C3 | un déposant sans clôture du 1er au 7 janvier (juin, septembre, fin janvier compris) ne change sur AUCUN point | 0 point |
| C4 | chez ceux qui changent, aucun couple (clôture, valeur) servi avant ne disparaît, hors doublon d'un même exercice daté à une semaine près | chaque perte lue |

## Résultats (archive du 2026-11-23, 7 745 dossiers avec un fait daté du 1er au 20 janvier)

**Population.** 228 déposants ont au moins une clôture du 1er au 7 janvier.

**C1 passe.** 561 clôtures sur 607 (92,4 %) portent chez l'émetteur l'exercice de
l'année d'avant ; 39 l'année civile, 7 deux ans avant (champ `fy` mal rempli :
Wolverine 2026-01-03 « 2024 »).

**C2 passe.** Aucune clôture le 5 ni le 7, onze du 4 au 6. Du 8 au 20, huit
clôtures chez cinq déposants (Near Intelligence, TPG, Star Gold, Dynagas, Stealth
Technologies) : des durées mal datées, aucun calendrier 52/53.

**C3 a refusé la première règle.** Décaler TOUT fait du 1er au 7 janvier
bougeait 118 déposants qui ne clôturent jamais en janvier : leurs bilans
d'ouverture au 1er janvier (adoption d'une norme) devenaient ceux de l'année
d'avant. Deux corrections essayées :

| règle | témoins qui bougent | points retrouvés | points perdus |
|---|---|---|---|
| tout fait du 1er au 7 janvier | 118 | 10 042 | 176, et 28 chez les témoins |
| la clôture connue seule | par construction 0, non relancé | 9 999 | 285 (bilans d'avant le XBRL, `2009-01-03`) |
| **tout fait, chez un émetteur qui clôt parfois début janvier** | **0 sur 4 266** | **10 042** | **176** |

La troisième est retenue. Les 4 266 témoins sont tous les déposants qui ont un
fait de rapport annuel daté du 1er au 7 janvier sans jamais y clore. Un déposant
sans un tel fait (clôtures de juin, de septembre, de fin janvier) est hors de
portée de la règle par construction.

**C4 : les 176 points perdus.**

- 79 ont la même valeur, l'exercice étant daté deux fois (31 décembre et 1er janvier).
- 53 viennent d'un changement de date de clôture : deux exercices finissent alors
  dans la même année (L3Harris 2019, Leidos 2015, Magnetek 2011). Aucune
  étiquette d'une année par exercice ne peut servir les deux.
- 15 n'étaient pas des clôtures (Utz 2020-09-27, Middleby 2014-09-27).
- 29 changent de valeur sur le même exercice, relus un par un : 24 sont le
  dernier dépôt, la règle habituelle du module (ATI et Carrols retraités).
  **Cinq sont faux** : Altera Infrastructure, 2018, dont une durée mal datée au
  2019-01-01 fait passer le bilan d'ouverture pour la clôture (actif 4 723 M$
  pour 5 312). Nommé, non corrigé.

**Effet.** Parmi les 101 déposants dont le dernier exercice finit après juin
2025, 85 changent au moins un ratio du filtre et 40 en retrouvent un vide.

| société | avant | après |
|---|---|---|
| Snap-on, dernier exercice | 2026, Piotroski 0 critère | 2025, 5 sur 7 critères |
| Stanley Black & Decker, dernier exercice | 2026, 0 critère | 2025, 6 sur 7 |
| Johnson & Johnson, résultat net sur 3 ans | 8,7 % par an | 14,3 % |
| Johnson & Johnson, chiffre d'affaires sur 3 ans | 6,2 % | 5,6 % |
| Domino's, résultat net sur 3 ans | 5,6 % | 10,0 % |

## Ce que ça ne fait pas

- Les ratios du **filtre d'actions** sont en base : ils ne bougent qu'à la
  relance manuelle du bulk (D227).
- `estimates_snapshot.fiscal_year` et les comptes brésiliens (`cvm_facts`)
  gardent l'année civile : aucun cas mesuré.
