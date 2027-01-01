# R149-2 / P25-2 — réserves de change et or des États : ce que le FMI sert, et si l'or concorde avec un cours servi

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Spécification : S23 (`docs/parallele/specs.md`), bloc
« Réserves ». Lot P25, après R149 (`etats-budget-dette.md`) et R149-1
(`etats-frontiere-estimation.md`).

**Critères écrits AVANT la lecture.** Le premier commit de la branche
`lot/r149-2-reserves-or` les fige ; ce qui suit « Résultat » est écrit après,
et tout écart entre l'annonce et le fait est déclaré là plutôt que corrigé ici.

## Ce qui est déjà tranché

- R149 : le flux FMI `IMF.STA,IL` sert l'or en volume (`RGV_REVS`), l'or en
  valeur de marché (`RGOLDMV_REVS`) et les réserves totales or compris
  (`TRGMV_REVS`) pour 37, 37 et 39 pays sur 40, 1950 → 2025 ; l'or est servi
  **en onces malgré `SCALE=6`** ; le cours implicite valeur / volume vaut
  3 189,33 DTS l'once pour les 34 pays qui servent les deux en 2025.
- R149 n'a lu que l'unité DTS (`XDR`) pour les valeurs. Ce lot lit **toutes
  les unités** servies, pour savoir si un dollar est servi par le FMI
  lui-même (sinon la confrontation à un cours en dollars demande un change).
- Même panel, même client, mêmes règles qu'en R149-1 : une requête, le panel
  dans la clé, XML SDMX 2.1.

## Le cours de l'or de référence, relu au MCP avant la mesure

`commodities_pink_sheet_series(keys="gold")`, relu le 2027-01-01 (classeur
« CMO Historical Data Monthly » du 2026-12-02) : **décembre 2025 : 4 309 $
l'once** (moyenne du mois, Banque mondiale). Figé dans le gel sous
`cours_reference`. C'est une MOYENNE mensuelle ; le FMI valorise en fin de
période : l'écart attendu est de quelques pour cent, d'où la tolérance.

## Critères, fixés d'avance

- **C1 — couverture** : par grandeur et par unité, nombre de pays du panel
  avec une valeur en 2023-2025. Utilisable à 30 sur 40 ou plus.
- **C2 — unités** : la liste des `UNIT` servies par grandeur. Si `USD` est
  servi pour la valeur de l'or, le cours implicite en dollars se calcule sans
  change ; sinon c'est écrit et le cours se confronte par le ratio
  réserves USD / réserves DTS servi par le FMI lui-même, s'il existe.
- **C3 — concordance tonnes / valeur / cours (test S23)** : cours implicite
  2025 en dollars contre 4 309 $. **Concordance si l'écart médian est sous
  5 %** ; au-delà, la valeur de l'or servie ne se réconcilie pas avec un cours
  servi, c'est écrit et la valeur n'est pas servie comme « valeur de marché ».
- **C4 — part de l'or** : valeur de l'or / réserves totales, même unité, même
  année. Chaque ratio doit tomber dans [0, 1] ; un seul hors de l'intervalle
  et la part n'est pas servie (les deux grandeurs ne couvrent pas la même
  chose).
- **C5 — marquage de l'estimation** : les attributs de série et de groupe
  servis par IL. S'il n'y a aucune frontière, les années ne sont pas
  marquées et c'est dit (`not_marked_by_source`, comme le GDD).
- **C6 — poids** : la réponse d'un pays, tout l'historique, sous 60 Ko en
  JSON compact (la moitié de ce que sert R149-1 au plus).

## Ce que ce lot ne fait PAS

- Pas de fonds souverains ni de mois d'importations : la Banque mondiale
  (WDI) est un autre flux et un autre travail, R149-2b.
- Aucun verdict de solvabilité, aucune note de pays.
- Aucune clé, aucune aspiration en masse : une requête au FMI.

## Résultat

**Lu le 2027-01-01 à 13:09 UTC, depuis le pilote local**, une requête au FMI
(200, 825 568 octets, 160 séries, édition du 2026-12-31). Gel :
`etats-reserves-or.json`, rejouable par
`python -m scripts.measure_r149_2_reserves_or` (ou `--replay` sur la réponse
gardée hors du dépôt).

| grandeur | unité servie | pays avec une valeur 2023-2025 | absents | plus ancien |
|---|---|---:|---|---|
| or, volume `RGV_REVS` | onces fines (`FTO`) | 37 | Israël, Vietnam, Iran | 1950 |
| or, valeur de marché `RGOLDMV_REVS` | DTS seulement | 37 | Israël, Vietnam, Iran | 1950 |
| réserves totales or compris `TRGMV_REVS` | DTS **et** dollars | 39 | Iran | 1950 |

Dernière année servie : 2025 pour 37 pays, 2024 pour la Russie ; l'or
d'Israël s'arrête en 2018 (0 t), du Vietnam en 2019 (0 t), de l'Iran en 1995.

- **C1 rempli** : les trois grandeurs sont utilisables (37 à 39 sur 40).
- **C2** : la valeur de l'or n'est servie **qu'en DTS**. Les réserves totales
  le sont en DTS et en dollars : leur rapport est le change du FMI lui-même,
  **1,369503 $ par DTS, identique pour les 38 pays** qui servent les deux en
  2025 (un seul cours de fin de période, comme pour l'or).
- **C3 rempli — l'or concorde avec un cours servi.** Cours implicite :
  3 189,33 DTS l'once (le même pour 34 pays), soit **4 367,80 $ l'once** au
  change du FMI, contre **4 309 $** de moyenne de décembre 2025 à la
  Banque mondiale : **écart +1,36 %**, sous les 5 % fixés. La valeur de l'or
  est donc servie comme valeur de marché, avec ce cours et cet écart.
- **C4 rempli** : 2 711 couples (pays, année) valeur de l'or / réserves
  totales en DTS, **0 hors de [0, 1]**. Un couple est indéfini, Israël 1952
  (0 / 0) : part servie `null`, pas zéro. Exemples 2025 : États-Unis 82,4 %,
  Allemagne 82,2 %, France 79,9 %, Italie 79,3 %, Turquie 61,4 %, Inde 17,7 %,
  Chine 8,6 %, Japon 8,7 %, Arabie saoudite 9,0 %, Canada et Norvège 0 %.
- **C5 — aucune frontière d'estimation** : ni groupe ni attribut de série ne
  la porte ; chaque observation porte `DERIVATION_TYPE="O"` (11 048 sur
  11 048). Les années sont donc servies « non marquées par la source »
  (`not_marked_by_source`), comme le GDD. **Ce que la mesure a trouvé et que
  R149 ne lisait pas : `STATUS="B"`**, une rupture de série, sur 62
  observations de 40 séries, toutes des réserves totales (Allemagne,
  Belgique, Italie et Royaume-Uni en 1999, Arabie saoudite en 1978, 1996 et
  2005, Chine en 1984 et 1992…). Une rupture se sert sur son année : un
  graphique qui la traverse compare deux définitions.
- **C6 rempli** : un pays, tout l'historique, quatre séries : 7,6 à 11,7 Ko.

**Licence** : l'attribut `LICENSE` du jeu est « © International Monetary
Fund Copyright. All Rights Reserved », renvoyant aux conditions du FMI —
la même que le WEO servi depuis R149-1. Citation demandée
(`SUGGESTED_CITATION`) : « International Monetary Fund. International
Liquidity (IL) », servie avec chaque réponse.

### Ce qui se livre, et ce qui reste

- **R149-2 (ce lot)** : le flux IL entre dans le travail hebdomadaire
  `imf_fiscal` (un troisième appel), l'or en onces et en tonnes, sa valeur
  en DTS, les réserves totales en DTS et en dollars, la part de l'or, les
  ruptures, et le cours implicite confronté à la Pink Sheet.
- **R149-2b** : mois d'importations couverts et réserves hors or de la
  Banque mondiale (WDI, 39 pays chacune à R149) : un autre flux et un autre
  travail (`worldbank_wdi`). Les fonds souverains n'ont pas de source
  mesurée.

### Les écarts à ce qui était annoncé

1. La première lecture comptait Israël 1952 (0 / 0) « hors intervalle »,
   ce qui aurait refusé la part de l'or pour tous : c'est une part
   indéfinie, la sonde les sépare désormais.
2. Le critère C2 prévoyait le recours au change servi par le FMI : il a
   servi, la valeur de l'or n'existant pas en dollars.
3. La réponse brute (825 Ko) n'est pas versionnée : les tests lisent une
   réponse réduite à quatre pays.
