# R2-0 — Les trimestres américains lus dans les 10-Q : Phase 0

Ligne R2 de la file, tranchée par Daoudi sur `#408` le 2026-11-20 : **option B**,
les 10-Q officiels **en témoin** de Yahoo, avec un filtre 10-Q strict. Aucune
ligne dans `app/` avant que cette mesure ait tranché.

**Ce protocole (§1 à §5) est commité et poussé AVANT toute lecture.** Les
résultats s'écrivent au §6, sans toucher aux seuils.

## 0. Pourquoi une mesure, et pas un filtre de plus

Le dépôt ne lit, dans les faits XBRL, que les rapports annuels
(`ANNUAL_REPORT_FORMS`, `app/services/xbrl_facts.py`) : un DEF 14A portait le
résultat de Black Diamond Therapeutics **mille fois trop grand**. Ouvrir les
trimestres rouvre cette porte. Trois questions, et une seule est de principe :

1. **L'échelle.** Un 10-Q strict porte-t-il, lui aussi, des chiffres à une autre
   échelle ? (C1, C2)
2. **Le quatrième trimestre.** Aucun 10-Q ne le porte : il ne s'obtient que par
   « année (10-K) moins neuf mois (10-Q) ». Ce calcul tient-il ? (C3)
3. **Le témoin.** Les trimestres des 10-Q recoupent-ils Yahoo là où Yahoo en a,
   et comblent-ils ses trous (EOG, avril-juin 2026) ? (C4, C5)

## 1. Ce qu'on lit

- **Les faits officiels** : l'archive `companyfacts.zip` publiée par la SEC
  (1,43 Go, téléchargée sur le poste le 2026-11-23 pour D14-b), lue hors
  réseau. Archive absente, illisible ou sans membre `CIK*.json` → sortie 3,
  rien d'écrit.
- **Yahoo** : `quarterly_financials` et `quarterly_cashflow` de `yfinance`,
  lus depuis le poste pour le panel du §3, figés ; recoupés sur EOG au MCP
  (`ticker_fundamentals(EOG, period="quarter")`, 2026-11-23 vers 05:00 UTC :
  colonne 2026-06-30 vide au compte de résultat, absente du tableau de flux ;
  2026-09-30 : chiffre d'affaires 8 181 M$, résultat net 2 781 M$, flux
  d'exploitation 3 813 M$).

## 2. Définitions, fixées avant lecture

- **Filtre 10-Q strict** : `form` ∈ {`10-Q`, `10-Q/A`}.
- **Durées** (jours entre `start` et `end`) : trimestre 80–100 ; six mois
  170–195 ; neuf mois 260–285 ; année 350–400 (celle de `xbrl_facts`), cette
  dernière seulement dans `ANNUAL_REPORT_FORMS`.
- **Concepts** : les 16 concepts de flux **monétaires** de `xbrl_facts.CONCEPTS`
  (`period_type` `duration`, `kind` `monetary`), unité `USD`, chaîne us-gaap.
  Par émetteur et concept, le tag retenu est le **premier de la chaîne** qui
  porte au moins un trimestre strict. Les actions et le BPA ne se somment pas
  (`docs/phase0/ttm-non-us.md`) : hors mesure.
- **Dédoublonnage** : par `(start, end)`, on garde le fait du dépôt strict le
  plus récent (`filed`, puis `accn`) — filtre d'abord, dédoublonnage ensuite,
  comme pour l'annuel.
- **Univers** : émetteurs dont `xbrl_facts.profile` rend us-gaap et `USD`, et
  qui ont au moins un trimestre strict déposé depuis le 2025-01-01.
- **Contigu** : le `start` d'une période suit le `end` de la précédente de 0 à
  3 jours ; **même début** : deux `start` à 3 jours au plus.
- **Concordant** : `|a − b| ≤ 1 %` de `max(|a|, |b|)`, ou `|a − b| ≤ 1` (deux
  zéros, arrondis à l'unité).
- **Échelle** : `|a / b|` dans [900 ; 1 100] ou dans [1/1 100 ; 1/900].

## 3. Les mesures

**M1 — couverture (information).** Part de l'univers dont `revenues` et
`net_income` ont un trimestre strict direct pour chacun des quatre derniers
trimestres contigus.

**M2 — cohérence interne des 10-Q (C1, C2).** Triplets `(Q1, Q2, Q3)` de
trimestres stricts contigus, avec un neuf-mois strict de même début que Q1 et
de même fin que Q3. Comparés : `Q1+Q2+Q3` contre le neuf-mois. Et pour chaque
`Qi`, `Qi` contre `neuf-mois − les deux autres` : une **échelle** sur l'un des
trois classe le triplet « échelle ».

**M3 — ce que le filtre écarte (information).** Les faits trimestriels
(80–100 jours) déposés hors 10-Q, par formulaire ; parmi eux, ceux qui
recouvrent une période déjà portée par un 10-Q strict, et combien sont à une
**échelle** de lui.

**M4 — le quatrième trimestre (C3).** `Q4 = année (10-K) − neuf mois (10-Q)`
quand l'année et le neuf-mois ont même début et que le reste fait 80–100
jours. Témoin : un fait trimestriel de mêmes bornes, déposé dans un **10-K**
(les notes « données trimestrielles » d'avant 2021). Compté aussi : la part
des années où le calcul est impossible faute de neuf-mois.

**M5 — Yahoo (C4, C5).** Panel des titres américains suivis dans les lots 13 :
**EOG, CRWD, TMDX, TTAN, KEX, RS, MPWR, ARDX**. Six concepts mis en regard :
`revenues` ↔ `Total Revenue`, `net_income` ↔ `Net Income`, `operating_income` ↔
`Operating Income`, `pretax_income` ↔ `Pretax Income`, `operating_cash_flow` ↔
`Operating Cash Flow`, `capex` ↔ `− Capital Expenditure`. Valeur 10-Q d'un
trimestre, dans cet ordre : **directe** (trimestre strict) ; sinon **calculée**
par différence de cumuls stricts de même début (six mois − trois mois, neuf
mois − six mois) — les flux de trésorerie d'un 10-Q sont des cumuls ; sinon
**calculée** par M4 pour un quatrième trimestre. Appariement sur la date de fin
(Yahoo date la colonne à la fin du trimestre ; écart de 0 à 7 jours admis).

## 4. Les critères

| | critère | seuil |
|---|---|---|
| C1 | émetteurs ayant au moins un triplet « échelle » | ≤ 1 % des émetteurs qui ont un triplet |
| C2 | triplets concordants (`Q1+Q2+Q3` = neuf mois) | ≥ 95 % |
| C3 | Q4 calculés concordants avec leur témoin 10-K | ≥ 95 %, sur 200 témoins au moins (sinon « non tranché ») |
| C4 | EOG, trimestre au 2026-06-30 : `revenues`, `net_income`, `operating_cash_flow` servis par les 10-Q | les trois |
| C5 | paires 10-Q ↔ Yahoo concordantes sur le panel | ≥ 90 %, sur 100 paires au moins ; directes et calculées comptées à part |

## 5. Ce que chaque issue décide

- **C1, C2 et C5 passent** → R2-1 `PRÊT` : un module pur qui rend la série
  trimestrielle 10-Q stricte, chaque valeur marquée `reported` ou `derived`
  (avec l'opération), servie **à côté** de Yahoo, jamais à sa place. Le
  quatrième trimestre n'y entre que si **C3** passe ; sinon il reste `null`
  avec sa raison.
- **C1 tombe** → le filtre strict ne suffit pas : R2 se clôt sur l'option A
  (Yahoo seul), mesure à l'appui, sans code.
- **C2 ou C5 tombe sans C1** → R2-1 reste `BLOQUÉ` : les divergences
  s'examinent une à une (§6) avant tout code.
- **C4** ne bloque rien : il dit si le témoin apporte quelque chose à
  Daoudi aujourd'hui.

Rejouer :

```
python -m scripts.measure_trimestriels_10q --archive mesures/companyfacts.zip --yahoo   # lit, fige
python -m scripts.measure_trimestriels_10q                                              # relit le figé
```

## 6. Résultats — lus le 2026-11-23 entre 04:55 et 05:13 UTC, depuis le poste

Archive : 20 609 membres, 0 illisible. Univers : **5 997 émetteurs** (us-gaap,
USD, un trimestre 10-Q déposé depuis 2025). Gel :
`docs/phase0/trimestriels-10q-brut.json.gz` (13,4 Mo en clair, 0,97 Mo
compressé) ; synthèse : `docs/phase0/trimestriels-10q.json`, rejouée hors
réseau à l'identique.

| | mesuré | seuil | verdict |
|---|---|---|---|
| C1 | **50 émetteurs sur 5 922** ont un triplet « échelle » : **0,84 %** | ≤ 1 % | **tient** |
| C2 | 338 163 triplets concordants sur 351 944 : **96,08 %** (13 641 divergents, 140 « échelle ») | ≥ 95 % | **tient** |
| C3 | Q4 calculés : 53 675 concordants sur 60 120 témoins : **89,28 %** | ≥ 95 % | **tombe** |
| C4 | EOG au 2026-06-30 : chiffre d'affaires **8 620 M$** (déclaré), résultat net **2 724 M$** (déclaré), flux d'exploitation **4 669 M$** (calculé : six mois − trois mois) ; Yahoo : les six postes vides | les trois | **tient** |
| C5 | 191 paires concordantes sur 220 : **86,82 %** | ≥ 90 % | **tombe** |

**Verdict du §5 : C5 tombe sans C1, donc R2-1 reste `BLOQUÉ` et les
divergences s'examinent une à une avant tout code.** Les seuils ne bougent pas.

### 6.1 L'échelle existe AUSSI dans un 10-Q strict — rare, et détectable

Les 140 triplets « échelle » ne sont pas tous anciens : 16 depuis 2023. Exemple
au CIK 2186, premier trimestre 2023 : chiffre d'affaires **18 721** contre
18 996 000 et 20 069 000 aux deux trimestres suivants, neuf mois 57 786 000 —
le premier 10-Q de l'année est saisi en milliers. Tous les postes y passent
(résultat net 24, résultat d'exploitation 19, intérêts 15…). **Le filtre strict
ne suffit donc pas seul** : un trimestre servi doit être recoupé par son
neuf-mois, et un trimestre « échelle » refusé, jamais corrigé.

### 6.2 Le quatrième trimestre calculé n'est pas servable (C3)

Sur les 6 445 Q4 divergents de leur témoin 10-K : 3 178 à plus de 10 %, 2 193
à moins de 10 %, **944 de signe contraire**, 100 à une échelle de mille, 30
contre un témoin nul. L'écart vient d'une année et d'un neuf-mois qui ne sont
pas du même millésime (une année retraitée dans le 10-K suivant, un neuf-mois
resté à l'ancien périmètre) : la soustraction mêle deux comptes. Les témoins
eux-mêmes se raréfient (233 en 2021, 34 en 2025) depuis que la SEC n'exige plus
la note trimestrielle. **Conséquence : un Q4 reste `null` avec sa raison** —
donc aucune somme de quatre trimestres 10-Q n'est servable non plus (M1 : **1
émetteur sur 5 997** a quatre trimestres 10-Q directs contigus — le quatrième
trimestre n'est jamais dans un 10-Q).

### 6.3 Les 29 paires divergentes de C5, une à une

Le 10-Q n'y est jamais à une échelle de Yahoo. **Les 29 tiennent à ce que les
deux côtés ne mesurent pas le même poste** :

| titre · poste | paires | ce qui diffère |
|---|---|---|
| EOG · résultat d'exploitation | 5 | Le 10-Q égale **au million près**, sur les 5, la ligne Yahoo `Total Operating Income As Reported` (3 586, 2 598, 1 836, 1 747 et le Q4 calculé 943) ; le `Operating Income` de Yahoo est retraité (3 263) |
| EOG · chiffre d'affaires | 4 | Le tag `Revenues` d'EOG inclut les gains sur dérivés et cessions ; écart 2026-09-30 : 368 M$, exactement l'`Other Income Expense` de Yahoo ce trimestre |
| EOG · investissements | 5 | Tag retenu `PaymentsToAcquireOilAndGasPropertyAndEquipment` (puits seuls) contre `Purchase Of PPE` total de Yahoo |
| CRWD · investissements | 5 | 10-Q sans le logiciel développé en interne capitalisé, que Yahoo ajoute (30,5 contre 47,8 M$) |
| TTAN · investissements | 5 | idem (0,6 contre 8,0 M$) |
| KEX, RS, TTAN · résultat d'exploitation | 4 | 1,4 % à 5,6 % : lignes retraitées par Yahoo |
| MPWR · résultat net | 1 | un Q4 calculé (C3 tombe) : 171,7 contre 175,7 M$ |

Sans les investissements et sans aucun trimestre calculé, les trimestres
**déclarés** concordent à 110 sur 120 (91,7 %) ; les 10 restants sont les
lignes retraitées par Yahoo et le chiffre d'affaires d'EOG. Ce constat n'est **pas** un
critère : il a été lu après coup. Il dit ce qu'une seconde mesure doit
fixer d'avance : l'appariement des postes.

### 6.4 Ce que la mesure décide

- **R2-1 `BLOQUÉ`** (§5). Le témoin trimestriel 10-Q est sain d'échelle
  (C1) et cohérent (C2), il comble le trou d'EOG (C4), mais son accord avec
  Yahoo ne se lit qu'une fois les postes appariés.
- **R2-0b**, la suite : un protocole neuf, poussé avant lecture, qui fixe
  l'appariement (le résultat d'exploitation contre la ligne « as reported »,
  les investissements hors comparaison), et se rejoue sur un **panel
  disjoint** de celui-ci, pour ne pas valider sur les titres qui ont dicté la
  règle.
- Quel que soit R2-0b : **Q4 jamais calculé** (C3), un trimestre « échelle »
  refusé (6.1), donc **aucun TTM 10-Q**.
