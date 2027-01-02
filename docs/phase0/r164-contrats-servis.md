# R164 (P22-14) — les douze contrats de R159 servis par le détail des matières premières

Lu sur le pilote le 2027-01-02, rejouable : `python -m scripts.measure_r164_contrats_servis --fetch`
(le classeur du Pink Sheet à l'adresse servie par `commodities_pink_sheet`, édition du
2026-12-02), puis sans argument ; `--freeze` écrit `docs/phase0/r164-contrats-servis.json`.
Les séances sont celles que R159 a figées (`mesures/contrats-yahoo/*.csv`). Critères C1 à C5
dans l'en-tête du script, poussés dans le premier commit de la branche, avant la lecture.

## Ce qui a été décidé avant la lecture

- **Appariement au Pink Sheet** (décision D1, prise sur la note de méthode du classeur,
  `commodities_pink_sheet_definitions`) : même produit à un autre lieu de prix → apparié, le lieu
  dit dans `price`, l'écart **non mesuré** ; autre produit ou aucune série → aucun appariement,
  `not_paired` dit pourquoi. Appariés : TTF → `natural_gas_europe`, aluminium → `aluminum` (LME),
  soja → `soybeans`, sucre → `sugar_world` (ISA), café → `coffee_arabica` (ICO), cacao →
  `cocoa` (ICCO), coton → `cotton_a_index` (Cotlook A), huile de soja → `soybean_oil`. Non
  appariés : palladium et porc (aucune série), riz (riz blanc usiné thaï ou vietnamien, pas le riz
  paddy de Chicago), bovins vivants et d'engraissement (la série « Beef » est de la viande
  congelée néo-zélandaise).
- **Cacao et coton** : rien n'est lu chez Yahoo (R159 : `CC=F` une ligne, `CT=F` aucune) ; une
  série continue enchaînée d'échéances serait une série fabriquée.
- **Ce que R89-3c a mesuré ne s'étend pas** : la saisonnalité des onze ne cite pas le test des
  neuf (note propre), et leurs allers-retours portent « non qualifié : aucun calendrier de fin
  de cotation n'est lu ». La base chiffre les sauts de 10 % et plus que R159 a comptés.

## Résultat : les cinq critères passent

| symbole | séances | premier → dernier | octets servis | allers-retours (> 15 %, effacés à 80 %) | référence |
|---|---|---|---|---|---|
| `TTF=F` | 2 312 | 2017-10-23 → 2026-12-31 | 38 022 | 2021-01-12 (+18,2 / −17,8), 2022-02-24 (+51,1 / −29,7) | 803 mois |
| `PA=F` | 6 648 | 1998-09-28 → 2026-12-31 | 56 965 | 2000-02-22 (+16,5 / −11,9) | non appariée |
| `ALI=F` | 3 147 | 2014-05-06 → 2026-12-31 | 44 917 | — | 803 mois |
| `ZS=F` | 6 613 | 2000-09-15 → 2026-12-31 | 69 987 | 2008-09-12 (+22,5 / −20,9) | 803 mois |
| `ZR=F` | 6 843 | 1999-09-14 → 2026-12-31 | 57 137 | — | non appariée |
| `SB=F` | 6 732 | 2000-03-01 → 2026-12-31 | 70 189 | 2000-04-28 (−16,5 / +26,6) | 803 mois |
| `KC=F` | 6 769 | 2000-01-03 → 2026-12-31 | 70 228 | — | 803 mois |
| `ZL=F` | 6 662 | 2000-03-15 → 2026-12-31 | 70 810 | — | 803 mois |
| `LE=F` | 6 476 | 2001-03-01 → 2026-12-31 | 53 785 | — | non appariée |
| `GF=F` | 6 446 | 2001-04-03 → 2026-12-31 | 53 669 | — | non appariée |
| `HE=F` | 6 544 | 2000-12-15 → 2026-12-31 | 54 699 | — | non appariée |
| `CC=F` | — | aucune série continue | — | — | 803 mois ($/kg) |
| `CT=F` | — | aucune série continue | — | — | 803 mois ($/kg) |

- C1 : les huit clés appariées sont des séries du classeur lu.
- C2 : les onze sont servis, premier cours égal à celui de R159, dernier au 2026-12-31.
- C3 : **70 810 octets au plus lourd** (huile de soja), 34,6 % du plafond de 204 800 ; sous les
  ~75 Ko du platine déjà servi.
- C4 : cacao et coton sans lecture Yahoo, raison `no_continuous_series`, échéances datées nommées,
  référence servie (803 mois).
- C5 : les cinq allers-retours des contrats neufs portent leur note.

Le saut du gaz TTF le 2022-02-24 (+51,1 %, effacé à 88 % le lendemain) est le jour de l'invasion
de l'Ukraine ; il reste servi « non qualifié », comme tout ce qu'aucun règlement lu ne place.

## Ce que ce lot ne fait pas

- La vue « performance » (`/markets/commodities-performance`) et les cartes de
  `/markets/commodities` restent sur les neuf : les ajouter est un choix d'écran (ligne F).
- Aucun écart contrat / référence n'est mesuré pour les huit appariements neufs : `price` le dit.
- Aucune conversion d'unité (cents par livre, cents par boisseau, dollars par tonne : Yahoo rend
  le prix dans l'unité du contrat).
- La vérification sur le payload servi se fait au MCP (`markets_commodity_detail`) après le
  déploiement.
