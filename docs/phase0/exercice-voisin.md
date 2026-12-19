# D220-2 — des exercices datés un an trop tôt dans la circulaire

Sonde : `python -m scripts.measure_exercice_voisin` (moitié « dev »), puis
`--moitie neuf`. Elle relit le gel de D220, `docs/phase0/benefice-circulaire-brut.json`,
refait depuis la même archive de la SEC avec, en plus, les rapports annuels voisins.

## 1. Ce qui est relevé

Lu au MCP le 2026-12-19 vers 03:40 UTC. **Ce n'est pas le seul bénéfice : toute la
ligne est décalée.**

- `ESTC` : la ligne datée 2025-04-30 porte 46 961 904 $ de paie pour Kulkarni. C'est
  son total de l'exercice 2026 dans le tableau de paie de la même circulaire, dont
  l'exercice finit le 2026-04-30.
- `AMSC` : la ligne datée 2022-03-31 porte la perte de l'exercice clos en mars 2023.

Retirer le seul bénéfice laisserait la paie et les rendements sous une fausse date.

## 2. Règle, écrite avant toute lecture du gel

1. On compare chaque bénéfice non nul de la circulaire à ceux des rapports annuels
   du même exercice, et de l'exercice voisin (350 à 380 jours après, ou avant).
2. Un bénéfice « correspond » quand il vaut celui du rapport à 1 % près, à une
   puissance de dix près, signe ignoré (comme D220).
3. La circulaire est décalée si au moins **deux** exercices ont un voisin, si **tous**
   ceux-là lui correspondent, dans le même sens et à la même puissance de dix, et si
   **aucun** exercice ne correspond au rapport de sa propre date.

## 3. Critères, écrits avant lecture

- **C1** — aucune circulaire retenue n'a un exercice égal au rapport de sa propre date.
- **C2** — chaque société retenue est relue contre un témoin indépendant du bénéfice,
  son tableau de paie : le total du dirigeant y porte l'exercice corrigé. Zéro erreur.
- **C3** — `ESTC` et `AMSC` sont retenues, sans être nommées dans la règle.
- **C4** — les circulaires où au moins deux exercices correspondent au voisin sans que
  la règle les retienne sont nommées une à une.

Les deux sociétés connues sont dans la moitié « neuf » ; la règle est donc lue d'abord
sur « dev », où aucun cas n'est connu.

## 4. Résultat (lecture du 2026-12-19)

| | dev | neuf |
|---|---|---|
| sociétés | 929 | 922 |
| **circulaires décalées** | **0** | **3** |
| quasi-cas relus (C4) | 4 | 4 |

`ESTC`, `AMSC` et **Harte Hanks (`HHS`)**, toutes un an trop tôt. La règle n'a pas
changé entre les deux lectures. Harte Hanks publie à la bonne échelle ; D220 la classait
à tort parmi les sociétés qui « publient un autre montant ».

- **C1** tient par construction de la règle.
- **C2**, par la vraie route : la paie retombe sur le tableau de paie de l'exercice
  corrigé dans tous les cas vérifiables. `AMSC` 2025 : 7 529 025 ; `ESTC` 2026 :
  46 961 904 ; `HHS` 2024 : 706 950, et 2025 : 1 031 938, la somme de ses deux patrons
  successifs (958 440 et 73 498). Le tableau de paie ne remonte pas au-delà de trois
  exercices : les lignes plus anciennes ne sont prouvées que par le bénéfice.
- **C3** tient. **C4** : les huit quasi-cas sont deux bénéfices voisins presque égaux
  (International Bancshares, QCR, Waters, Employers, Table Trac) ou plusieurs montants
  par rapport annuel (Valaris, Equitable, Clear Secure) ; aucun n'est décalé.

`EOG` et `TMDX` ne changent pas.

## 5. Ce qui est servi

`fiscal_year_end` devient la date du rapport annuel qui publie ce bénéfice, pour la
ligne entière. `fiscal_year_end_tagged` garde la date balisée (`null` partout ailleurs).
Sans rapport annuel à la date voisine, `fiscal_year_end` sort à `null`. L'échelle est
vérifiée après, aux bonnes dates : les bénéfices d'`ESTC` et d'`AMSC` sortent à `null`.

## 6. Limites

- Règle confirmée sur trois sociétés, dont deux connues d'avance : preuve mince.
- Une circulaire à un seul exercice comparable, ou sans rapport annuel, n'est pas vérifiée.
- `company_selected_measure_value` n'a aucun contrôle d'échelle : `AMSC` sert
  299 155 000 000 de chiffre d'affaires pour 299 millions. Versé à D220-3.

## 7. Le gel de D220 a été refait

Le gel commité par `#1246` portait un troisième concept
(`NetIncomeLossAvailableToCommonStockholdersBasic`) que le code livré ne lit pas. Refait
avec le code livré : les mêmes 56 et 58 sociétés, les mêmes 195 et 194 exercices retirés.
Seuls bougent les comptes annexes, corrigés dans `benefice-circulaire.md`.
