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
