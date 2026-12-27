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
