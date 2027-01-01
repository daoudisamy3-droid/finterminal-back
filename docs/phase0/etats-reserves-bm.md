# R149-2b / P25-2b — réserves hors or et mois d'importations (Banque mondiale, WDI)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Lot P25, après R149 (`etats-budget-dette.md`, couverture) et
R149-2 (`etats-reserves-or.md`, le FMI IL).

**Critères écrits AVANT la lecture**, dans la docstring de
`scripts/measure_r149_2b_wdi_reserves.py`, premier commit de la branche
`lot/r149-2b-reserves-bm`. Rejouer : `python -m scripts.measure_r149_2b_wdi_reserves`
(réseau, sans clé). Gel : `etats-reserves-bm.json`.

## Ce qui était déjà tranché

- R149 : `FI.RES.XGLD.CD` et `FI.RES.TOTL.MO` couvrent 39 pays sur 40 chacune,
  1960 → 2025. Ce lot ne recompte pas pour décider, il relit ce qu'il faut
  pour servir sans rien écrire de mémoire (licence, unité, producteur).
- Le job `worldbank_wdi` (R131) lit déjà tout l'historique d'un indicateur en
  un appel, et la table `world_bank_indicator_values` est générique : ajouter
  deux codes à `wdi.INDICATORS` suffit, aucune table, aucune colonne, aucun
  service Railway neuf.

## Critères, fixés d'avance

- **C1 — licence** `CC BY-4.0` lue dans les métadonnées de chaque série.
- **C2 — couverture** : au moins 30 pays sur 40 avec une valeur en 2023 ou
  après.
- **C3 — sens** : réserves hors or positives et inférieures ou égales aux
  réserves totales (`FI.RES.TOTL.CD`) pour chaque pays-année où les deux
  existent.

## Résultat (2027-01-01, base WDI du 2026-12-16)

| série | licence | unité (source) | producteur | panel récent | années |
|---|---|---|---|---|---|
| `FI.RES.XGLD.CD` réserves hors or | CC BY-4.0 | current US$ | FMI, IFS | 39/40 (Iran absent) | 1960 → 2025 |
| `FI.RES.TOTL.MO` réserves en mois d'importations | CC BY-4.0 | months | FMI, IFS | 39/40 (Iran absent) | 1960 → 2025 |

- **C1 rempli, C2 rempli.**
- **C3 non rempli à la lettre** : sur 9 505 paires pays-année, aucune valeur
  hors or au-dessus du total, mais **deux valeurs négatives**, le Tchad en 1968
  (−2 246 152 $) et 1969 (−4 810 496 $), égales dans les deux séries. Elles
  sont servies telles que publiées, jamais corrigées ni retirées ; le défaut
  est de la source, nommé ici. Premier passage : la tolérance
  `total × (1 + 1e-9)` rétrécissait un total négatif et comptait ces deux
  points « au-dessus du total » ; corrigée en valeur absolue avant le gel.
- **Trouvé en vérifiant** : les réserves hors or n'ont **aucun agrégat** à la
  source (monde, Union européenne, revenu élevé : `null` sur 2015-2025), alors
  que les mois d'importations en ont. Servis `null` avec
  `unavailable_reason: null_in_source`, jamais recalculés par somme.
- Exemple, France 2025 : réserves totales 428,2 Md$, hors or 86,0 Md$, donc
  342,2 Md$ d'or par différence (80 % des réserves) ; 3,42 mois
  d'importations.

## Ce que ce lot ne fait PAS

- Pas de tracé commun avec les réserves du FMI IL (`macro_states_reserves`) :
  même producteur d'origine (FMI), mais valeurs de marché en DTS d'un côté,
  dollars courants de l'autre ; S23 impose une convention par graphique.
- L'or par différence (total − hors or) n'est **pas servi** : c'est un calcul,
  et R149-2 sert déjà l'or du FMI avec son volume.
- Pas de fonds souverains : aucune source mesurée.
- Aucun écran : la route pays et l'outil `macro_world_bank_country` servent
  les deux séries dès le prochain passage du job (mercredi 04:30 UTC),
  **seulement quand on les nomme** (`indicators=reserves_ex_gold,…`). Le
  défaut reste les trois de R131 (`wdi.DEFAULT_INDICATORS`) : lu dans le
  front le 2027-01-01, Macro › Pays appelle la route sans paramètre et
  écrit le code brut de tout indicateur qu'il ne connaît pas. Les réserves
  entrent à l'écran par la ligne front F194.
