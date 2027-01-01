# R149-4a / P25-4a — le crédit aux administrations publiques de la BRI : nominal et valeur de marché

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Spécification : S23 (`docs/parallele/specs.md`). Lot P25, après
R149 (`etats-budget-dette.md`) et R149-1 à R149-3.

**Critères écrits AVANT la lecture.** Le premier commit de la branche
`lot/r149-4a-bri-administrations` les fige ; ce qui suit « Résultat » est
écrit après, et tout écart entre l'annonce et le fait est déclaré là plutôt
que corrigé ici.

## Pourquoi R149-4 est découpée

R149-4 réunissait trois producteurs : la BRI (crédit aux administrations), le
QPSD de la Banque mondiale (source 20 : non-résidents, devises, court terme)
et le QEDS (source 22 : dette extérieure, code pays dans `country.id`). Les
deux derniers sont trimestriels, par pays, d'une autre forme que le WDI du
job `worldbank_wdi`. La BRI, elle, est **le même fichier** (`WS_TC`) que le
crédit au secteur privé déjà servi par le job quotidien `bis` (R129) : même
table, même route, **aucun service Railway neuf**. Elle part seule, en
R149-4a ; le QPSD et le QEDS restent en R149-4b.

## Ce qui est déjà tranché

- R149 : `WS_TC`, emprunteur `G` (administrations publiques), prêteur `A`,
  unité `770` (% du PIB), valeur nominale `N` : 33 pays du panel sur 40 avec
  une valeur récente, depuis 1947 ; contre la dette brute du WEO en 2023,
  écart médian 0,25 pt, le plus grand 15,85 pt (Suisse).
- R129 : le job lit `WS_TC` en entier chaque jour et ne garde que
  l'emprunteur `P`. La clé de série est
  `FREQ:BORROWERS_CTY:TC_BORROWERS:TC_LENDERS:VALUATION:UNIT_TYPE:TC_ADJUST`
  (ex. `Q:FR:P:A:M:770:A`) : le privé est en valeur de marché (`M`).

## Critères, fixés d'avance

- **C1 — les lignes `G`** : combinaisons (prêteur, valorisation, unité,
  ajustement) servies pour l'emprunteur `G`, avec leur nombre de séries.
  Le lot retient `A` × {`N`, `M`} × `770` ; toute autre combinaison servie
  (unité en monnaie locale, en dollars) est nommée et écartée.
- **C2 — couverture** : pays du panel des 40 (celui de R149, gel
  `etats-budget-dette.json`) avec une valeur depuis 2024-Q1, séparément en
  nominal et en marché. Le lot sert une valorisation si elle couvre au moins
  20 pays ; chaque absent est nommé.
- **C3 — deux valorisations, une seule grandeur ?** Pour chaque pays servant
  les deux au même trimestre, écart marché − nominal : médiane et maximum en
  valeur absolue au dernier trimestre commun, avec le pays. **Les deux sont
  servies côte à côte, jamais l'une à la place de l'autre**, et jamais
  confondues avec le privé (qui est en marché).
- **C4 — le contrôle sur une valeur connue** : la France, nominal, dernier
  trimestre, confrontée à la dette brute des administrations du WEO
  (`GGXWDG_NGDP`, même année, servie par `macro_states_fiscal` quand le job
  `imf_fiscal` aura tourné, sinon par le gel de R149). Écart attendu sous
  5 pt ; au-delà, l'écart est écrit, pas corrigé.
- **C5 — le job ne casse pas** : le nombre de séries retenues dans `WS_TC`
  après l'ajout, contre le plancher `MIN_SERIES` (80) et les 104 de R129 ;
  aucune série privée ne change de clé ni de mesure.
- **C6 — poids** : `/credit` sans zone, et `/credit?area=US` (le plus long
  historique de R129) avec les deux mesures neuves, estimés en JSON compact
  sous le plafond MCP de 204 800 octets.

## Ce que ce lot ne fait PAS

- Pas le QPSD ni le QEDS (R149-4b).
- Pas le crédit aux ménages, aux entreprises ni au secteur non financier
  total (`H`, `N`, `C`) : d'autres grandeurs, à mesurer à part.
- Aucun verdict sur la soutenabilité d'une dette, aucune note de pays.
- Aucun écran : route et outil MCP en lecture (le graphique viendra avec
  F195 ou une ligne front à part, une convention par graphique).

## Résultat

Mesuré le 2027-01-01 à 15:03 UTC,
`python -m scripts.measure_r149_4a_bri_administrations` (gel :
`etats-credit-administrations.json` ; `--replay` rejoue depuis les réponses
gardées dans `mesures/`). Trois requêtes, toutes en 200 : l'archive `WS_TC`
(682 694 octets, celle que lit le job), la liste des pays de la Banque
mondiale (114 Ko), le WEO `GGXWDG_NGDP` du panel (136 Ko).

- **C1** — huit combinaisons servies pour l'emprunteur `G`, toutes en prêteur
  `A` et ajustées (`A`) : nominal en `770` (47 séries), `USD` (47), `XDC`
  (43), `799` (4) ; marché en `770` (32), `USD` (32), `XDC` (29), `799` (3).
  Retenues : `A:N:770` et `A:M:770`. Les dollars, la monnaie locale et la PPA
  sont écartés.
- **C2 — rempli pour les deux.** Nominal : **33 pays du panel sur 40**, tous
  avec une valeur en 2026-Q2 (médiane), depuis 1947-Q4 ; absents : Émirats,
  Bangladesh, Iran, **Corée**, Philippines, Roumanie, Vietnam. Marché :
  **21 sur 40** ; absents en plus : Argentine, Brésil, Chine, Colombie,
  Indonésie, Inde, Mexique, Malaisie, Russie, Arabie saoudite, Singapour,
  Thaïlande, Afrique du Sud. Aucune valeur ancienne : qui est servi l'est
  jusqu'en 2025 ou 2026.
- **C3** — 31 zones servent les deux : écart marché − nominal au dernier
  trimestre commun (2026-Q2), médiane **2,1 pt**, maximum **19,5 pt au
  Japon** (191,7 nominal, 172,2 marché), puis Royaume-Uni 15,2, France 7,9,
  Belgique 7,5, Israël +7,4 (le seul grand écart positif), États-Unis 6,3.
  Ce ne sont pas deux mesures d'un même chiffre : deux mesures, servies
  chacune sous son nom.
- **C4 — rempli.** France, nominal, 2025-Q4 : **115,5 %** contre **115,53 %**
  pour la dette brute du WEO 2025, écart **−0,03 pt**. Sur le panel, écart
  médian 0,34 pt ; huit pays au-delà de 5 pt, écrits et non corrigés :
  Suisse −16,36, Canada −13,38, Mexique −12,47, Japon −11,48, États-Unis
  −8,48, Thaïlande −5,59, Colombie +5,39, Malaisie −5,30 (le WEO et la BRI
  ne couvrent pas les mêmes administrations ni les mêmes instruments).
- **C5** — le job retenait 104 séries ; avec les administrations, **183**
  (79 de plus). Aucune série privée ne change de clé ni de mesure (test
  épinglé). Le plancher `MIN_SERIES` passe de 80 à 140, au même rapport.
- **C6** — l'historique entier des deux mesures neuves pèse au plus
  **11 344 octets** pour une zone (États-Unis) : `/credit?area=US` passe
  d'environ 32,6 Ko à 44 Ko ; `/credit` sans zone de 51 Ko à environ 67 Ko.
  Tout reste sous le plafond MCP de 204 800 octets.

### Trouvé en vérifiant

**Le front écrit le code brut d'une mesure absente qu'il ne connaît pas**
(`utils/macroBis.js`, liste « non publié » : `CREDIT_MEASURES.find(...)?.label
?? k`). Dès le premier passage du job `bis` après la fusion, une zone sans
valeur de marché (Brésil, Chine, Inde…) y montrera
`credit_government_market`. Ce n'est pas corrigé ici (une PR par dépôt) :
ligne F196 ajoutée à la file, à prendre au réveil suivant.

### Les écarts à ce qui était annoncé

1. **Une requête de plus que dans les critères** : la liste des pays de la
   Banque mondiale, pour passer du code ISO3 du panel au code ISO2 de la BRI.
2. **C4 a lu le WEO sur tout le panel, pas sur la France seule** : une
   requête, et l'écart de chaque pays est écrit dans le gel.

### Rejouer

```bash
python -m scripts.measure_r149_4a_bri_administrations --replay
```
