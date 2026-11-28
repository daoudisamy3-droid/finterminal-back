# D62-0 — quel EUR/USD pour la courbe, la performance et la saisie datée

Mesuré le 2026-11-28 vers 07:00 UTC, du poste. Sonde rejouable :
`python -m scripts.measure_change_historique --transactions <liste du MCP portfolio_transactions>`.
Gel : `change-historique.json` (taux publics et écarts en pour cent).

## Candidats et référence

| | taux du jour J |
|---|---|
| A (code actuel) | « clôture » de la barre `EURUSD=X` du jour J, en fait l'ouverture (`fx-courant.md`) |
| B | fixing BCE du jour J (14:15 CET) |
| C | ouverture de la barre suivante |
| référence | dernière heure cotée avant 16:00 à New York le jour J |

Règles écrites dans la sonde **avant** la première mesure : R1, on change si la
référence déplace un point de la courbe de 0,5 % ou le TWR cumulé de 0,25 point ;
R2, le remplaçant est celui de B ou C au plus faible écart médian à la référence.

## Écart absolu à la référence, 192 séances (03/03 au 26/11)

| | médiane | 90ᵉ centile | maximum | n |
|---|---|---|---|---|
| A | 0,199 % | 0,539 % | 1,085 % | 192 |
| B | 0,142 % | 0,356 % | 0,965 % | 190 |
| **C** | **0,046 %** | 0,141 % | 0,795 % | 192 |

Contre l'heure qui finit à 11:00 à New York (un ordre passé en séance US) :

| | médiane | 90ᵉ centile | maximum |
|---|---|---|---|
| A | 0,195 % | 0,461 % | 1,041 % |
| **B** | 0,105 % | **0,265 %** | **0,674 %** |
| C | 0,103 % | 0,332 % | 0,994 % |

## Effet sur le portefeuille, code de production, seule la série de change change

| série | TWR cumulé | TWR de l'ETF de référence | repli maximal | courbe, écart avec A (max / médian) |
|---|---|---|---|---|
| A | 28,076 % | 11,114 % | −20,655 % | — |
| B | 27,916 % | 10,484 % | −20,691 % | 0,780 % / 0,106 % |
| C | 28,096 % | 10,506 % | −20,754 % | 0,811 % / 0,143 % |
| référence | 27,991 % | 10,480 % | −20,832 % | 0,768 % / 0,146 % |

Contrôle : avec A, la courbe rejouée égale la courbe servie par le MCP (écart 0).

## Ce que ça tranche

- **R1 passe**, par la courbe seule : 0,77 % au plus (le TWR ne bouge que de
  0,085 point). L'effet le plus visible est sur la **comparaison** : l'ETF de
  référence est affiché 0,63 point trop haut.
- **R2 : C**, pour la courbe, la performance et la comparaison (**D62-1**). La
  dernière séance n'a pas de barre suivante tant que le marché des changes n'a
  pas rouvert (week-end) : il lui faut le cours courant, daté.
- **Saisie datée : B** (**D62-2**). R2 ne la visait pas ; à médiane égale avec C
  (0,105 contre 0,103 %), B a la queue la plus courte et ne se révise pas. Un
  jour sans fixing publié reste à traiter. Les transactions déjà saisies ne sont
  **jamais** récrites.

## Limites

- La référence est elle-même une lecture Yahoo (barres horaires), pas un cours
  d'exécution de courtier.
- Un portefeuille, neuf mois : les écarts de courbe dépendent de la part en
  dollars et de la fenêtre.

## Vu en passant, pour D54

Le premier contrôle, fenêtre au 27/11, a échoué : le samedi 28 à 06:56 UTC,
Yahoo rendait **`NaN`** pour la clôture du **27** d'`AIXA.DE` et d'`ISDW.L`
(volume présent), une séance terminée depuis la veille, alors que la production
la servait depuis son cache. Le `NaN` n'est donc pas réservé à la séance en
cours.
