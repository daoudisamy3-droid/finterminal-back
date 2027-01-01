# R149-4b / P25-4b — la dette détaillée des administrations (Banque mondiale, QPSD et QEDS)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Lot P25, après R149 (`etats-budget-dette.md`, couverture) et
R149-4a (`etats-credit-administrations.md`, la BRI).

**Critères écrits AVANT la lecture**, dans la docstring de
`scripts/measure_r149_4b_qpsd_qeds.py`, premier commit de la branche
`lot/r149-4b-qpsd-qeds`. Rejouer : `python -m scripts.measure_r149_4b_qpsd_qeds`
(réseau, sans clé ; `--offline` rejuge les réponses brutes gardées dans
`mesures/`, non versionné). Gel du jugement : `etats-dette-detaillee-bm.json`.

## Ce qui était déjà tranché

- R149 : couverture sur les 40 premières économies — 29, 22, 20, 28 et 37
  pays. **La sonde retombe exactement sur ces cinq comptes**, c'est le
  contrôle de relecture.
- Le job `worldbank_wdi` (R131) et sa table `worldbank_indicator_values` sont
  génériques (période en texte, fréquence par ligne) : aucune table, aucune
  colonne, aucun service Railway neuf. Ce qui change : ces séries vivent dans
  **deux autres sources** de la même API et sont **trimestrielles**.

## Critères, fixés d'avance

C1 licence ; C2 une page par appel ; C3 entités rattachées ; C4 période
`AAAAQn`, jamais future ; C5 la fenêtre du complément rend exactement la
lecture complète sur la fenêtre ; C6 au moins 15 pays sur 40 en 2023 ou
après ; C7 chaque part du QPSD positive et sous la dette brute (0,05 pt) ;
C8 taille servie sous 200 Ko.

## Résultat (2027-01-01 vers 15:45 UTC ; QPSD du 2026-11-13, QEDS du 2026-10-30)

| série | ce que c'est | source | panel récent | pays servis | depuis |
|---|---|---|---:|---:|---|
| `DP.DOD.DECT.CR.GG.Z1` | dette brute, % du PIB | QPSD (20) | 29/40 | 68 | 1995Q1 |
| `DP.DOD.DECX.CR.GG.Z1` | dont créanciers non résidents | QPSD (20) | 22/40 | 53 | 1995Q1 |
| `DP.DOD.DECF.CR.GG.Z1` | dont en devises étrangères | QPSD (20) | 20/40 | 49 | 1995Q1 |
| `DP.DOD.DSTC.CR.GG.Z1` | dont à court terme | QPSD (20) | 28/40 | 65 | 1995Q1 |
| `DT.DOD.DECT.CD.GG.AR.US` | dette extérieure, dollars courants | QEDS (22) | 37/40 | 128 | 1998Q1 |

- **C1 rempli, mais pas à l'endroit annoncé (écart déclaré).** Pour les
  sources 20 et 22, la route des métadonnées de série répond `200` avec
  l'erreur XML `160 Data not found` ; seule une note pays-série existe, sans
  licence. La licence est lue sur la fiche de chaque jeu au catalogue de la
  Banque mondiale : « Creative Commons Attribution 4.0 » pour les deux
  (jeux `0037906` et `0037740`). L'API du catalogue a répondu 429 à chaque
  essai ; la page publique, elle, se lit.
- **C2 rempli** : une page, 13 482 lignes par série QPSD (3,7 Mo), 14 820 pour
  le QEDS.
- **C3 non rempli au premier passage, puis rempli** : le QEDS met le code à
  **trois lettres** dans `country.id` (`FRA`) et laisse `countryiso3code`
  vide ; le QPSD, comme la source 2, y met l'ISO2 (`FR`). Lues par l'ISO2
  seul, les 130 entités du QEDS sortaient inconnues. Le parseur du dépôt
  essaie désormais l'ISO2, puis le code à trois lettres ; épinglé par un test.
  Un seul agrégat servi : la zone euro (`EMU`), au QEDS.
- **C4 rempli** : toutes les périodes en `AAAAQn`, aucune future ; dernier
  trimestre 2026Q2 pour 25 pays du panel (QPSD) et 35 (QEDS).
- **C5 non rempli sous la forme du job, rempli sous une autre.** La fenêtre
  en années (`date=2017:2027`) est **ignorée en silence** : `200`, aucune
  erreur, et tout l'historique revient (13 482 lignes au lieu de 4 066). La
  forme trimestrielle `2017Q1:2027Q4` rend exactement les 4 066 (QPSD) et
  4 940 (QEDS) attendues. Le complément s'écrit donc en trimestres
  (`wdi.window_param`) ; sans cette mesure, le job aurait relu 3,7 Mo par
  série chaque semaine en se croyant sur une fenêtre.
- **C6 rempli** pour les cinq (le plus bas : devises, 20/40). Absents : la
  Chine, l'Inde, l'Arabie saoudite, l'Argentine, les Émirats, Singapour, le
  Vietnam, la Malaisie, l'Iran partout au QPSD ; la France et l'Allemagne
  n'ont ni la part des non-résidents ni celle en devises.
- **C7 rempli** : aucune part au-dessus de la dette brute, aucune négative
  (3 723, 3 150 et 5 133 paires). Parts médianes : non-résidents 39,8 %,
  devises 19,0 %, court terme 15,5 % de la dette brute.
- **C8 rempli pour un pays, pas pour la comparaison** : un pays, les cinq
  séries, tout l'historique, 135 Ko ; la comparaison à 10 pays d'une série
  trimestrielle, 272 Ko (126 trimestres chacun). **Décision** : 6 pays au
  plus pour une série trimestrielle (163 Ko). Et les dix séries d'un pays
  d'un coup font 202 Ko, au ras du plafond de 204 800 octets : **annuel et
  trimestriel ne se demandent pas dans le même appel** (422), ce que S23
  impose déjà (une convention par graphique).

Exemple, France 2026Q2 : dette brute 127,5 % du PIB au QPSD (le WEO dit
autre chose, il ne couvre pas les mêmes instruments : 10,1 pt d'écart en
2023, R149), dont 20,2 % à court terme ; dette extérieure des administrations
2 150,8 Md$.

## Ce que ce lot ne fait PAS

- Pas de tracé commun avec la dette du WEO (`macro_states_fiscal`) ni avec
  la BRI (`macro_bis_credit`) : trois conventions, trois graphiques.
- La dette en devises ou à court terme en **montant** n'est pas servie : les
  parts en % du PIB suffisent à l'écran, et les montants existent en monnaie
  nationale et en dollars dans la source si un écran les demande.
- Aucun écran : la route pays et l'outil `macro_world_bank_country` servent
  les cinq séries dès le prochain passage du job (mercredi 04:30 UTC),
  **seulement nommées**. Le défaut reste les trois de R131.
- Aucun verdict de solvabilité.
