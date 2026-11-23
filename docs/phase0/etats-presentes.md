# Phase 0 de R34 — les états financiers tels que l'émetteur les présente

Feuille : *États comparables sur plusieurs périodes (XBRLS)* (P3 · Fiche ticker ›
Fondamentaux). Décision de Daoudi (`#412`, 2026-11-20) : **option B** — les
états complets « tels que présentés » dans un bloc **séparé**, les 37 séries de
`ticker_fundamentals_long` intactes ; mesure d'abord.

Protocole écrit et poussé **avant** la sonde et avant toute lecture à la SEC
(2026-11-23, pilote local, réveil de 17:21 UTC).

## 0. Ce qui est déjà servi, relevé dans le code avant la mesure

- `/fundamentals` sert des états **reclassés par un fournisseur** (FMP, puis
  yfinance : `app/routes/ticker.py`, `get_income_statement`,
  `get_balance_sheet`) : les lignes sont celles du fournisseur, pas celles de
  l'émetteur.
- `ticker_fundamentals_long` sert 37 séries `companyfacts`
  (`app/services/xbrl_facts.py`, `CONCEPTS`) : un concept par série, sans la
  structure de l'état (ni ordre, ni niveau, ni libellé de l'émetteur).
- Aucune route n'appelle `XBRLS` ni `XBRL.get_statement` :
  `grep -rn "XBRLS\|get_statement(" app/` ne rend rien.
- edgartools 5.49.0 est épinglé (`requirements.txt`). `XBRLS.get_statement(…,
  standard=False)` assemble les dépôts **par concept** (`stitching/core.py`,
  `_integrate_statement_data` : la clé de ligne est le concept, le libellé
  retenu est celui du dépôt le plus récent) ; les lignes dimensionnelles sont
  écartées de l'assemblage.

La question : **sur les titres suivis, les états des derniers dépôts annuels,
assemblés ligne à ligne tels que l'émetteur les présente, donnent-ils un
tableau complet et lisible, sous quelle forme le servir, et à quel coût ?**

## 1. Panel (13 titres) et dépôts lus

Le panel de R35-0 (`segments-revenus.md` §1), pour que les deux mesures se
recoupent : `EOG`, `TMDX`, `TTAM`, `RS`, `MPWR`, `KEX`, `ARDX`, `CRWD`
(10-K) ; `RIO`, `NVO` (20-F, IFRS) ; `VOXR` (40-F) ; témoins `AAPL`, `XOM`.
Écartés : `AIXA.DE` et `6525.T` ne déposent pas à la SEC.

Par titre : les **cinq** derniers dépôts annuels du formulaire du plus récent
(`10-K`, `20-F` ou `40-F`), amendements exclus. Un titre qui en a moins est lu
sur ce qu'il a, et le nombre est figé.

États : `IncomeStatement`, `BalanceSheet`, `CashFlowStatement`.

## 2. Ce qui est figé (`docs/phase0/etats-presentes-brut.json`)

Par titre :

- chaque dépôt lu : formulaire, date, numéro d'accès, fin d'exercice, **temps
  de lecture et d'analyse** (téléchargement + `XBRL.from_filing`, en secondes)
  ou l'erreur ;
- **par dépôt et par état**, l'état tel que le dépôt le présente
  (`XBRL.get_statement`) : pour chaque ligne, concept, libellé, niveau,
  abstrait ou non, et les valeurs non nulles par période ;
- **par état**, l'assemblage d'edgartools
  (`XBRLS.get_statement(type, max_periods=10, standard=False)`) : périodes,
  et pour chaque ligne concept, libellé, niveau, abstrait, total, valeurs et
  `preferred_signs`.

Rien n'est filtré au gel : les critères se rejouent sans réseau.

## 3. Critères, fixés avant la lecture

Définitions. « Ligne » = ligne non abstraite portant au moins une valeur.
« Exercice » = période d'une durée de 330 à 400 jours (résultat, flux), ou date
d'arrêté égale à la fin d'exercice d'un des dépôts lus (bilan).

- **C1 — couverture (décide s'il y a une route).** Un titre est couvert si son
  dernier dépôt rend les trois états, chacun avec **au moins 5 lignes**, et si
  l'assemblage donne **au moins 3 exercices** au compte de résultat. **Passe à
  9 titres sur 13 ou plus.** Sinon R34 se clôt « refusé sur mesure ».
- **C2 — profondeur.** Exercices de l'assemblage, par état. Si **9 titres ou
  plus ont au moins 5 exercices** au compte de résultat, la route lit cinq
  dépôts par défaut ; sinon elle sert ce qu'elle a et le nombre d'exercices est
  servi à côté, jamais complété par une autre source.
- **C3 — lignes coupées.** Deux lignes du même état assemblé dont le libellé
  normalisé (minuscules, espaces et ponctuation retirés) est identique, de
  concepts différents, aux périodes disjointes : c'est une même ligne dont
  l'émetteur a changé le concept. Comptées par titre. La route ne les fusionne
  **jamais** (ce serait deviner) ; **si 3 titres ou plus en ont une**, le
  front doit dire « ligne présentée sous un autre concept avant <date> ».
- **C4 — retraitements.** Pour chaque couple concept × période porté par deux
  dépôts ou plus, écart relatif entre les valeurs (> 0,5 % = retraité).
  (a) L'assemblage doit garder la valeur du dépôt le **plus récent** : **un
  seul cas contraire et la route assemble elle-même**, sans `XBRLS`.
  (b) **Si 3 titres ou plus portent un retraitement**, la route marque la
  valeur retraitée et nomme le dépôt d'origine de chaque valeur.
- **C5 — taille.** JSON compact (`separators=(",", ":")`) des trois états
  assemblés (concept, libellé, niveau, valeurs), au pire titre. **Sous
  100 000 octets** : un appel rend les trois états ; au-dessus, un état par
  appel (plafond MCP de 200 Ko).
- **C6 — coût à froid.** Temps de lecture des cinq dépôts d'un titre, sans
  cache. **Au-dessus de 10 s au pire titre** (le critère de R31), la route ne
  lit jamais la SEC à la demande : jeu reconstruit par planification, avec son
  seuil dans `/health` et le `cron-watchdog` (les trois, ou rien) ; en dessous,
  lecture à la demande derrière un cache.
- **C7 — libellés.** Part des lignes dont le libellé n'est pas un nom technique
  (ni `:` ni `_`, différent du nom local du concept). **Sous 95 %**, le front
  n'affiche que le nom technique de certaines lignes : à dire dans la PR du
  front.
- **C8 — formulaires étrangers.** `RIO`, `NVO` (20-F) et `VOXR` (40-F) lus à
  part : couverts ou non, et pourquoi. Un non couvert ne fait pas échouer C1 à
  lui seul, mais il se dit.
- **C9 — signe présenté.** Lignes dont `preferred_signs` vaut −1 (l'émetteur
  affiche l'opposé de la valeur stockée). **Une seule suffit** pour que la
  route serve la valeur stockée **et** le signe présenté, jamais une valeur
  déjà retournée.

## 4. Commandes

Sur le poste, `EDGAR_IDENTITY` ou `SEC_EDGAR_USER_AGENT` posé (`#339`) :

```
.venv/Scripts/python -m scripts.measure_etats_presentes --fetch
```

puis, sans réseau, `python -m scripts.measure_etats_presentes` relit le gel et
rend C1 à C9 dans `docs/phase0/etats-presentes.json`. Sortie 3 sans rien
écrire si aucune des deux variables n'est posée, si la SEC ne répond sur aucun
titre, ou si le gel manque.

## 5. Résultats

Lu le 2026-11-23 vers 18:25 UTC depuis le pilote (`--fetch`, code 0,
edgartools 5.49.0), 13 titres sur 13 lus, 62 dépôts, aucune erreur. Gel :
`etats-presentes-brut.json` (3,3 Mo) ; analyse : `etats-presentes.json`.

| critère | mesure | ce que ça décide |
|---|---|---|
| C1 couverture | **12 sur 13** (seuil 9) | **la route se fait** |
| C2 profondeur | 11 sur 13 à 5 exercices ; TTAM 2 (deux 20-F seulement), VOXR 4 (quatre 40-F) | cinq dépôts par défaut, nombre d'exercices servi |
| C3 lignes coupées | **10 titres sur 13** | jamais fusionnées ; le front le dit |
| C4a assemblage | **11 titres sur 13** où `XBRLS` ne garde pas la valeur la plus récente | **la route assemble elle-même** |
| C4b retraitements | **12 titres sur 13** | valeur retraitée marquée, dépôt d'origine nommé |
| C5 taille | 41 213 octets au pire (CRWD), 24 à 41 Ko | les trois états en un appel |
| C6 coût à froid | médiane 5,9 s ; **RIO 134,9 s**, NVO 107,1 s | **jamais à la demande** : jeu reconstruit + `/health` + watchdog |
| C7 libellés | 1 273 lisibles sur 1 292 (98,5 %) | passe |
| C8 étrangers | RIO, NVO (20-F) et VOXR (40-F) couverts, 15 à 44 lignes par état | passe |
| C9 signe présenté | les 13 titres (13 à 46 lignes) | servir la valeur stockée **et** le signe présenté |

**C4a, le fait qui change la conception.** L'assemblage d'edgartools garde la
valeur du dépôt le plus **ancien** quand un exercice est repris par un dépôt
plus récent, pas la valeur retraitée. Exemples relus dans le gel : CRWD,
recherche et développement de l'exercice clos le 2024-01-31 — 768 497 000 $
assemblés, 780 319 000 $ dans le 10-K de 2026 ; EOG, chiffre d'affaires 2021 —
18 642 M$ assemblés (10-K de 2022), 19 669 M$ dans les 10-K de 2023 et 2024 ;
AAPL, autres actifs non courants au 2025-09-27 — 83 727 M$ contre 72 634 M$
dans le 10-K de 2026. Servir `XBRLS` tel quel, ce serait servir des chiffres que
l'émetteur a lui-même corrigés.

**C2, une colonne par dépôt.** Cinq 10-K donnent cinq exercices, pas sept :
l'assemblage ne prend que l'exercice principal de chaque dépôt (les deux
exercices comparatifs d'un 10-K ne servent qu'au contrôle C4). La route qui
assemble elle-même lira la même colonne par dépôt, et les comparatifs pour
dire quel chiffre a été retraité.

**C3, ce qu'est une ligne coupée.** Des changements de concept réels, pas des
homonymes : CRWD « Interest expense » passe de `InterestExpense` à
`InterestExpenseNonoperating`, « Cash and cash equivalents » de
`CashAndCashEquivalentsAtCarryingValue` à la trésorerie y compris liquidités
soumises à restrictions ; EOG « Total Stockholders' Equity » change de
périmètre (intérêts minoritaires inclus ou non). Fusionner sur le libellé
cacherait un changement de définition : interdit.

**C6, le coût vient des 20-F.** Un 10-K se lit en 0,7 à 2,7 s ; un 20-F IFRS
de RIO en 16 à 40 s, de NVO en 5 à 42 s. Au pire titre, 135 s : aucune requête
utilisateur ne peut attendre ça.

**C9.** « Capitalized » (intérêts capitalisés) chez EOG est stocké positif et
présenté en déduction : la valeur stockée seule mentirait sur le sens de la
ligne.

### Ce que R34-1 doit faire (forme tranchée par la mesure)

- Un jeu reconstruit par planification (les trois : planification, seuil dans
  `/health`, `cron-watchdog`), titres SEC suivis, cinq derniers dépôts annuels
  du formulaire le plus récent.
- Assemblage maison, par concept, colonne principale de chaque dépôt, **la
  valeur du dépôt le plus récent qui porte l'exercice**, avec le dépôt
  d'origine et un drapeau `restated` quand un dépôt plus ancien disait autre
  chose (écart > 0,5 %).
- Chaque ligne : concept, libellé du dépôt le plus récent, niveau, valeur
  stockée, signe présenté ; deux concepts de même libellé restent deux lignes.
- Les trois états en une réponse (≤ 41 Ko mesuré), nombre d'exercices servi.

### Limites

- Un seul passage, sans cache local d'edgartools vérifié : les temps sont des
  ordres de grandeur, et c'est le pire titre (×20 sur un 10-K) qui décide.
- TTAM n'est pas couvert faute d'historique (deux 20-F), pas faute de source.
