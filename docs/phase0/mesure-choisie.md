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

Commit du protocole : `c1639f96`, poussé avant la lecture de la moitié « neuf ».

## 4. Résultat (lecture du 2026-12-19)

| | dev | neuf |
|---|---|---|
| sociétés | 598 | 603 |
| exercices | 2 839 | 2 885 |
| mesures égales à un montant du rapport annuel | 354 | 381 |
| **sociétés dont la mesure est retirée** | **14** | **12** |
| exercices retirés | 60 | 54 |
| dont égaux au rapport annuel (C1) | 0 | 0 |
| bénéfice faux, mesure gardée (C3) | 15 | 19 |

**26 sociétés sur 1 201, soit 2 %.** La règle n'a pas changé entre les deux lectures.

- **C1** tient.
- **C2** tient, aucune erreur. Les onze de la première preuve ont les chiffres du rapport
  annuel. Les quinze de la seconde ont été relues dans leur circulaire : toutes publient
  un montant en milliers ou en millions (FedEx, résultat d'exploitation ajusté, 6 611 en
  millions ; Energy Fuels, trésorerie consommée, 89 480, dans un tableau qui ne dit pas
  son unité). Virgin Galactic, gardée, publie bien un cours de fin d'année.
- **C4** tient : douze sociétés, dont `AMSC` et `ESTC`.
- **C5** tient, par la vraie route sur dix titres : 0,40 à 0,65 s pour le contrôle entier,
  bénéfice compris (0,2 à 0,34 s avant).

FactSet montre l'intérêt de juger exercice par exercice : seul 2025 est à la bonne
échelle, il reste servi. `EOG`, `TMDX`, `CRWD` et `ANET` gardent leur mesure.

## 5. Ce qui est servi

`company_selected_measure_value` sort à `null`, nommé dans `scale_errors`, sans recalcul.
SEC muette : comme le bénéfice, elle sort à `null`, `degraded_fields` la nomme, et la
réponse n'est pas mise en cache. L'écran lit ce champ mais ne l'affiche nulle part.

## 6. Ce que ça ne fait pas (D220-4)

- **Haemonetics** : trois exercices justes, 2025 et 2026 mille fois trop petits
  (1 363 800 pour 1 363 800 000). Les trois justes protègent les deux faux. Trouvé en
  lisant « neuf » : corriger la règle demanderait un panel neuf.
- **Credit Acceptance** (173,3 de profit économique, en millions), **Visteon** (492),
  **DNOW** (209) : sous 1 000, rien ne les distingue d'un cours.
- **IBEX** : bénéfice en millions, mesure en milliers. **Clarus**, **Alto Ingredients** :
  les exercices ne tombent pas tous dans la fourchette.
- Une mesure que le rapport annuel ne publie pas, à côté d'un bénéfice juste, n'est pas
  vérifiée.
