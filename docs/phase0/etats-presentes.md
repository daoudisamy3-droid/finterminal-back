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

À remplir après la lecture. Rien n'est écrit ici avant.
