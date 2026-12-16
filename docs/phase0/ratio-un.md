# D215 — « 1:12 » compté comme « 1: 1 »

Sonde : `python -m scripts.measure_ratio_un` (relit les gels ; `--fetch` lit le
panel neuf à la SEC, avec `EDGAR_IDENTITY`).

## 1. Ce qui est relevé

`DASH` publie « a ratio of approximately 1:12 » et la route sert `ratio` 1, ce
qui fait aussi retirer la médiane (36 373). Le motif « N to 1 » n'interdit
après le « 1 » qu'un séparateur suivi d'un chiffre (« 1.5 ») : « 1:12 » y passe
donc pour « 1:1 », le 1 est « écrit dans le passage », et la règle de D180 ne le
touche pas. C'est la limite annoncée par `ratio-tronque.md` §4.

## 2. Règle U, écrite avant la lecture du panel neuf

Dans « N to 1 » / « N:1 », le « 1 » n'est suivi **d'aucun chiffre**, ni
directement ni derrière un point ou une virgule. Rien d'autre ne change.

Elle ne porte pas que sur `repair_ratio` : la relecture du ratio (D176) et la
garde de la médiane lisent le même motif. La mesure compare donc le bloc entier,
avant et après.

## 3. Critères

- **C0** (contrôle) : avec l'ancien motif, les gels relisent `DASH` 1.
- **C1** : avec U, `DASH` sert 12 et la médiane 36 373.
- **C2** : sur tous les gels et sur le panel neuf, chaque passage dont les
  nombres lus changent, et chaque ratio ou médiane servi qui change, est relu.
  Un nombre retiré qui était un vrai ratio publié, ou une valeur servie fausse,
  et U est refusée.
- **C3** (à nommer) : les ratios encore servis à 1 sont listés et relus.

Panel neuf : les sociétés de rang **481 à 600** de `company_tickers.json`.

## 4. Verdict (lecture du 2026-12-16) : règle retenue

- **C0, C1** tenus : `DASH` 1 sans médiane (`ratio_mismatch`) → 12 et 36 373.
- **C2** tenu. Sur les six gels (431 passages, un même titre peut être dans
  plusieurs), deux passages changent : `DASH` (le « 1 » de « 1:12 ») et `C`,
  où « pages 17 to 19 » se lisait « 17 to 1 » (rien de servi ne change). Seul
  `DASH` change de valeur servie.
- **Panel neuf** : aucun cas hors le contrôle `DASH`. La règle n'y est donc
  pas éprouvée sur un second titre ; elle montre seulement qu'elle ne casse rien
  sur les 83 passages lus.
- **C3** : aucun ratio servi à 1 ne reste dans les gels.
