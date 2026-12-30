# R121-0 — Les chiffres « tels que connus à la date X » : ce que companyfacts permet

Phase 0 du lot P29 (`docs/parallele/lots.md`, « Phase 0 (0-1 mois) »). Rien
dans `app/` avant ce document. Rejouable :
`python -m scripts.measure_r121_pit_companyfacts` (lit `mesures/companyfacts.zip`,
le bulk SEC déjà sur le poste, et l'index des dépôts de la SEC pour la
vérification indépendante).

## Protocole, fixé AVANT toute lecture

**Panel, choisi par une règle** : les lignes ouvertes du portefeuille et la
watchlist au 2026-12-30 (MCP `portfolio_summary`, `watchlist`), restreintes aux
émetteurs qui déposent à la SEC. AIXA.DE en sort (aucun dépôt SEC). Dix titres :
EOG, TMDX, TTAN, RIO, BSX, ADBE, PODD, NAVN, RS, MPWR.

**Trois dates passées** : 2022-03-15, 2024-03-15, 2026-03-15. Mi-mars exprès :
les 10-K d'exercice clos au 31 décembre tombent entre fin janvier et début mars,
donc ces dates mettent la frontière « déposé / pas encore » au travail sur
plusieurs titres au lieu de la contourner.

**La règle point-in-time** : un fait est connu à la date X si et seulement si
sa date de dépôt (`filed`) est ≤ X. Pour une (notion, unité, période), la valeur
connue à X est celle du dépôt le plus récent parmi ceux déposés ≤ X.

**Notions mesurées** (annuelles, 10-K / 20-F) : chiffre d'affaires (premier
présent de `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`,
`SalesRevenueNet`, `ifrs-full:Revenue`), résultat net (`NetIncomeLoss`,
`ifrs-full:ProfitLoss`), total de l'actif (`Assets`, `ifrs-full:Assets`).

### Critères

- **C1 — l'historique des dépôts est gardé.** Pour que la règle ait un sens, le
  bulk doit porter un même fait autant de fois qu'il a été déposé (chaque 10-K
  republie l'exercice précédent), avec la valeur DE CE DÉPÔT. Passe si, sur le
  panel, au moins une (notion, période) apparaît sous ≥ 2 dépôts distincts sur
  chaque titre qui a déposé ≥ 2 rapports annuels. Échoue sinon : companyfacts
  ne garderait que la dernière valeur, et il faudrait une autre source.
- **C2 — le point-in-time change le chiffre servi.** Compter, sur les dix titres
  et les trois dates, les cas où « le dernier exercice connu à X » diffère de ce
  que donnerait une lecture naïve (la valeur d'aujourd'hui pour le même
  exercice, ou un exercice plus récent que X). Pas de seuil de passage : c'est
  le prix de l'ignorance, il se nomme.
- **C3 — la date de dépôt est la bonne.** Pour chaque rapport annuel retenu à
  C2, la date `filed` du bulk doit égaler la `filingDate` de l'index des dépôts
  de la SEC (`data.sec.gov/submissions`) pour le même numéro d'accession.
  Passe à 100 % ; un seul écart est nommé et fait échouer.
- **C4 — vérifié à la main sur 3 rapports annuels.** Pour trois couples (titre,
  date) tirés de C2, la valeur servie se retrouve dans le document du rapport
  sur EDGAR (texte du 10-K ou 20-F). Passe à 3 sur 3.
- **C5 — complétude.** Part des rapports annuels (10-K, 20-F, et amendements)
  de l'index des dépôts depuis 2010 dont le numéro d'accession est présent dans
  le bulk. Pas de seuil : un rapport absent est un trou du point-in-time, il se
  nomme titre par titre.
- **C6 — taille.** Lignes de faits (toutes notions, toutes unités, tous dépôts)
  par titre, puis sur tout le bulk, pour décider où la table vit (base, entrepôt
  Parquet, ou pas de table du tout pour une question « un titre à une date »).

## Résultats (2026-12-30, bulk du 2026-11-23, index SEC lu le jour même)

Gel : `docs/phase0/r121-pit-companyfacts.json`. Les dix titres sont dans le
bulk.

### C1 — l'historique des dépôts est gardé : PASSE

Chaque titre qui a déposé au moins deux rapports annuels porte des faits sous
plusieurs dépôts, chacun avec la valeur de SON dépôt : EOG 3 203 faits annuels
sous ≥ 2 dépôts (17 rapports), BSX 3 961, ADBE 3 392, PODD 2 757, RS 2 795,
MPWR 2 725, RIO 2 528, TMDX 874, TTAN 296. NAVN n'a qu'un rapport annuel
(0, attendu). **Et les valeurs bougent d'un dépôt à l'autre** : de 12 (TTAN) à
488 (PODD) faits annuels portent deux valeurs différentes selon le dépôt qui
les cite (EOG 430, ADBE 407, BSX 249, MPWR 203, RS 194, RIO 158, TMDX 18).
C'est la matière même du point-in-time : lire « la dernière valeur » d'un
exercice, c'est lire celle qu'on ne connaissait pas à l'époque.

### C2 — ce que la lecture naïve change : 41 cas sur 62 propres

90 cas (10 titres × 3 dates × 3 notions) : **28** où le point-in-time rend la
même chose que la lecture d'aujourd'hui, **44** où un exercice plus récent est
connu aujourd'hui (la lecture naïve servirait un chiffre publié APRÈS la date),
**15** où rien n'était public (TTAN avant son introduction, NAVN dont le premier
10-K est daté après le 2026-03-15 : exercice clos fin janvier), 3 sans série
(BSX, résultat net : voir le piège ci-dessous). **Ces comptes sont salis par
le piège décrit plus bas** : 10 des 72 cas servis lisent une balise abandonnée
(BSX et MPWR chiffre d'affaires ×3 chacun, PODD chiffre d'affaires au
2022-03-15, RS résultat net en 2022 et 2024, RS chiffre d'affaires en 2026).
Hors ces dix : **41 cas sur 62** où la lecture naïve servirait un exercice
publié après la date, 21 identiques.

**Une révision mesurée sur un chiffre de tête** : RIO, résultat après impôt de
2021. Connu le 2022-03-15 : **22 575 M$** (20-F déposé le 2022-02-25). Servi
aujourd'hui pour le même exercice : **22 597 M$** (20-F du 2024-02-23). Une
lecture naïve du « résultat 2021 tel qu'on le connaissait en mars 2022 » est
fausse de 22 M$.

**Le piège trouvé, et ce n'est pas un défaut du point-in-time** : la règle
« première notion présente » du protocole sert des chiffres périmés quand une
société a changé de balise. BSX : `Revenues` s'arrête à 2016 (9 076 M$ servis
pour 2022, 2024 et 2026) ; MPWR : `Revenues` s'arrête à 2015 ; RS :
`NetIncomeLoss` saute de 2010 à 2025 ; PODD : `Revenues` sert 2017 au
2022-03-15 ; BSX n'a ni `NetIncomeLoss` ni `ProfitLoss`. La route devra
choisir, **pour chaque exercice**, la balise portée par le dépôt de cet
exercice parmi une chaîne de candidates — ce que `app/services/xbrl_facts.py`
fait déjà pour les séries longues — et jamais une balise unique pour toute
l'histoire.

### C3 — la date de dépôt est la bonne : PASSE, 29 sur 29

Les 29 rapports annuels retenus à C2 ont, dans le bulk, la même date que la
`filingDate` de l'index des dépôts de la SEC, numéro d'accession pour numéro
d'accession. **Nuance mesurée, et elle joue dans le bon sens** : un rapport
accepté après la clôture d'EDGAR prend la date du lendemain — PODD accepté le
2022-02-23 à 23:06 UTC, daté du 24 ; ADBE le 2024-01-17 à 01:01 UTC (le 16 au
soir à New York), daté du 17 ; TTAN le 2025-04-02 à 01:28 UTC. La règle
`filed ≤ X` est donc prudente : elle peut retarder un chiffre de quelques
heures, elle ne l'avance jamais.

### C4 — vérifié à la main : PASSE, 4 sur 4

Texte du rapport lu sur EDGAR, valeur cherchée telle qu'imprimée :

| titre | rapport | valeur servie | trouvée dans le texte |
|---|---|---|---|
| EOG | 10-K 2021, déposé 2022-02-24 (`eog-20211231.htm`) | 18 642 M$ de chiffre d'affaires | « Total 18,642 11,032 17,380 » (3 occurrences) |
| TMDX | 10-K 2023, déposé 2024-02-27 (`tmdx-20231231.htm`) | 241 623 k$ | « Total revenue 241,623 93,459 30,262 » |
| RIO | 20-F 2021, déposé 2022-02-25 (`rio-20211231.htm`) | 22 575 M$ | « Profit after tax for the year 22,575 » ; **22,597 : 0 occurrence** |
| RIO | 20-F 2023, déposé 2024-02-23 (`rio-20231231.htm`) | 22 597 M$ pour 2021 | « Profit after tax for the year … 22,597 » ; **22,575 : 0 occurrence** |

Les deux lignes RIO sont la preuve que le critère demandait : le même exercice,
deux chiffres, chacun présent dans SON rapport et absent de l'autre.

### C5 — complétude : 120 rapports annuels sur 140 depuis 2010

| titre | rapports annuels de l'index depuis 2010 | dans le bulk | absents |
|---|---|---|---|
| EOG | 17 | 17 | — |
| TMDX | 7 | 7 | — |
| TTAN | 3 | 3 | — |
| RIO | 21 | 10 | les neuf 20-F de 2010 à 2018 et deux 20-F/A de 2010 |
| BSX | 20 | 18 | deux 10-K/A (2013, 2017) |
| ADBE | 17 | 17 | — |
| PODD | 20 | 16 | 10-K 2010 et 2011, 10-K/A 2010 et 2019 |
| NAVN | 1 | 1 | — |
| RS | 17 | 16 | 10-K 2010 |
| MPWR | 17 | 15 | 10-K 2010 et 2011 |

Les trous ont deux causes, toutes deux antérieures aux trois dates : l'entrée
progressive du XBRL (les plus petits déposants à partir de 2011, les émetteurs
étrangers en IFRS à partir de 2017-2018 — RIO n'a aucun 20-F en XBRL avant
2019), et des amendements 10-K/A qui ne portent souvent que la partie III, sans
états financiers. **Un chiffre d'avant ces dates n'est donc pas « inconnu »
mais « non lisible par cette source »** : la route doit le dire par une raison,
jamais par un vide muet.

### C6 — taille

Panel : de 1 818 lignes (NAVN) à 32 540 (BSX) par émetteur, 3,6 Mo de JSON au
plus pour une société mûre. **Bulk entier : 127 301 136 lignes de faits pour
20 609 émetteurs** (comptées en 548 s, sans extraction). C'est dix fois les
≈ 12,7 M lignes de prix de V1 que R118 a mesurées pour l'entrepôt : une table
transversale ne se met pas dans Postgres, et sa taille en Parquet (colonnes
de texte : notion, accession) se mesure à R121-3, elle ne se déduit pas des
9,45 o/ligne des prix.

## Ce que la mesure tranche pour la suite

1. **Une question « un titre à une date » n'a pas besoin de table.** Le
   payload companyfacts d'un émetteur porte déjà tous ses dépôts avec leur date ;
   le dépôt le lit déjà en direct (`EdgarService`, sans cache, D251). La route
   point-in-time filtre `filed ≤ X` sur ce payload : zéro stockage, zéro
   rechargement, et la réponse est la même que la SEC aujourd'hui. **R121-1.**
2. **La table `pit_facts` ne sert que les questions transversales** (« tous
   les titres dont la marge connue au 2022-03-15 dépassait… », le screener
   historique de P28). Elle n'a de sens que dans l'entrepôt Parquet de P26
   (R119-3) et se dimensionne sur C6 ; elle attend ce besoin. **R121-3.**
3. **`decision_log` : contradiction relevée entre la fiche du lot et la
   doctrine.** La fiche (`lots.md`, phase 0) prévoit « une route MCP
   `log_verdict` appelée à chaque verdict » ; la règle non négociable n° 6
   interdit tout outil MCP d'écriture. La doctrine l'emporte : le journal
   s'écrit côté serveur, par le code qui produit le verdict (le comité du
   fonds), en ajout seul, et le MCP ne fait que le LIRE. **R121-2.**
4. La chaîne de balises par exercice (piège de C2) est une condition de
   R121-1, pas une option.
