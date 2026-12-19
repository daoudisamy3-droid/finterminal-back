# D220-3 — la mesure choisie par la société, balisée à la mauvaise échelle

Sonde : `python -m scripts.measure_mesure_choisie --fetch companyfacts.zip` (fige le
brut depuis l'archive publique de la SEC du 2026-11-23), puis sans option (moitié
« dev ») ou `--moitie neuf`.

## 1. Ce qui est relevé

Dans le tableau « pay versus performance », chaque société publie une mesure de son
choix : chiffre d'affaires, résultat ajusté, bénéfice par action, cours… `AMSC` sert
299 155 000 000 pour 299 155 000 de chiffre d'affaires, `ESTC` 1 739 331, en milliers.

Son unité est libre : 1,23 est un bénéfice par action juste (PG&E). Aucun montant n'est
donc faux par sa seule taille.

## 2. Règle, écrite sur la moitié « dev » (598 sociétés, CIK pair)

Cinq montants des rapports annuels servent de témoin : trois chiffres d'affaires, le
résultat d'exploitation, le résultat avant impôt. Plus le bénéfice net, déjà lu par D220.

1. **Le rapport annuel publie la même mesure.** Un même concept lui correspond à 1 %
   près, à une même puissance de dix, sur tous les exercices comparables, au moins deux,
   un seul écart toléré à partir de quatre. À la puissance zéro, la mesure est juste. À
   partir de cent fois, elle est fausse.
2. **Le bénéfice de la même circulaire est faux (D220), et la mesure l'est autant.** Le
   bénéfice seul ne prouve rien : Arista le publie un million de fois trop petit à côté
   d'un chiffre d'affaires juste. Il faut aussi que la mesure, ramenée d'autant, pèse
   chaque année de 1 % à deux fois le plus gros montant des rapports, alors que telle que
   publiée elle est hors d'échelle (sous 1 %, ou plus de dix fois).
3. Sous 1 000, la seconde preuve ne joue pas : Virgin Galactic publie son cours, 267,6.

Deux exercices qui tombent à 1 % près sont souvent un hasard quand on compare à tous les
concepts (SBA, News Corporation) : d'où cinq témoins seulement, et tous les exercices.

## 3. Critères, écrits avant de lire la moitié « neuf »

- **C1** — aucune mesure égale à un montant d'un rapport annuel du même exercice n'est retirée.
- **C2** — chaque société retirée est relue ; celles de la seconde preuve le sont dans
  leur circulaire (nom de la mesure, unité imprimée). Au plus une erreur.
- **C3** — les sociétés dont le bénéfice est faux et la mesure gardée sont nommées.
- **C4** — la moitié « neuf » porte au moins cinq sociétés touchées, et `AMSC` et `ESTC`
  en sont, sans être nommées dans la règle.
- **C5** — le contrôle ajoute au plus une seconde à froid.
