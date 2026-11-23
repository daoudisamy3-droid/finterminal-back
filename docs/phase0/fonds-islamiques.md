# Phase 0 de R14 — la présence d'un titre dans les fonds islamiques US

Protocole écrit et commité **avant** toute lecture de `www.sec.gov` et avant le
script. Feuille de l'Arborescence : « Présence dans les fonds islamiques US
(SPUS, HLAL, UMMA, Amana) », Fiche ticker › Halal, source SEC N-PORT, note
« un signal "détenu par des fonds charia", jamais un verdict ».

Découpé le 2026-11-16 : R14-0 (cette mesure), R14-1 (back), R14-2 (front).

**Le MCP ne la mesure pas** : `ticker_filings_search` sort en 404 « Ticker
introuvable » sur `SPUS` et sur `HLAL` (2026-11-16, 19:15 UTC) — la table
symbole → CIK du back ne porte pas les fonds. Et `www.sec.gov` refuse le poste
sans contact déclaré (doctrine, lot 12-0). La lecture se lance donc sur le poste
de Daoudi, où `.env` porte `SEC_EDGAR_USER_AGENT` ; la sonde sort en **3** sans
rien écrire si le contact manque, si une réponse n'est pas un 200, ou si un
fichier n'a pas la forme attendue.

## 1. Ce qu'on lit, fixé avant lecture

**Les quatre familles de la feuille, et les symboles qu'on leur prête** — ce
sont des ENTRÉES de la sonde, pas des faits : un symbole que la SEC ne résout
pas sort `unresolved`, il n'est jamais remplacé de mémoire.

| famille | symboles cherchés |
|---|---|
| SP Funds | `SPUS` |
| Wahed — HLAL | `HLAL` |
| Wahed — UMMA | `UMMA` |
| Amana (Saturna) | `AMAGX`, `AMIGX`, `AMANX`, `AMINX`, `AMDWX`, `AMIDX`, `AMAPX`, `AMIPX` |

1. **Symbole → série** : `https://www.sec.gov/files/company_tickers_mf.json`,
   champs `cik`, `seriesId`, `classId`, `symbol`. Plusieurs classes d'une même
   série (Amana : parts investisseur et institutionnelles) se regroupent par
   `seriesId` : on lit une fois la série, pas chaque classe.
2. **Série → dernier N-PORT public** : la liste des dépôts de la série,
   `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=<seriesId>&type=NPORT-P&dateb=&owner=include&count=40&output=atom`.
   On retient le dépôt `NPORT-P` ou `NPORT-P/A` le plus récent par date de
   dépôt ; les deux formes sont figées avec leur date.
3. **Dépôt → positions** : `primary_doc.xml` du dépôt
   (`https://www.sec.gov/Archives/edgar/data/<cik>/<accession sans tirets>/primary_doc.xml`).
   Figés : `genInfo/seriesId`, `genInfo/repPdEnd`, `genInfo/repPdDate`,
   `fundInfo/netAssets`, et pour chaque `invstOrSecs/invstOrSec` : `name`,
   `title`, `cusip`, `identifiers/isin/@value`, `identifiers/ticker/@value`,
   `balance`, `units`, `curCd`, `valUSD`, `pctVal`, `assetCat`. Plus la taille
   du fichier en octets et la durée de la lecture.

**Panel de rapprochement** : les huit ISIN que sert `portfolio_summary`
(2026-11-16, 19:10 UTC), positions ouvertes et soldées — RIO `US7672041008`,
AIXA/AIXA.DE `DE000A0WMPJ6`, EOG `US26875P1012`, TMDX `US89377M1099`,
TTAN `US81764X1037`, CRWD `US22788C1053`, NVO `US6701002056`, VOXR
`CA92919F1036`. La watchlist ne sert pas d'ISIN : elle n'entre pas au panel.

## 2. Les critères, fixés avant lecture

- **C1 — les familles se résolvent** : passe si les **quatre** familles ont au
  moins une série résolue ET un `NPORT-P` public lu. Trois sur quatre :
  `partiel`, la famille manquante nommée et servie `null` avec sa raison. Moins
  de trois : `refuse`, R14 ne se code pas sur N-PORT.
- **C2 — le document est celui de la série** : passe si, pour **chaque**
  dépôt lu, `genInfo/seriesId` égale la série demandée. Un seul écart :
  `refuse` (un trust dépose pour plusieurs séries, et lire les positions d'une
  autre série servirait une présence fausse).
- **C3 — la clé de rapprochement est l'ISIN** : sur les positions `assetCat`
  = `EC` (actions) de chaque dépôt lu, part portant un ISIN de 12 caractères
  alphanumériques. Passe si **≥ 95 % dans chaque série** : rapprochement par
  ISIN seul. Sinon, part portant un ISIN OU un CUSIP de 9 caractères (le CUSIP
  est l'ISIN US/CA sans le pays ni la clé) ; ≥ 95 % : rapprochement ISIN puis
  CUSIP, la clé utilisée servie. En dessous : `refuse` pour la série. **Jamais
  par le nom** de l'émetteur.
- **C4 — l'âge se sert, et il est borné** : âge = jour de la mesure −
  `repPdEnd` du dernier dépôt public, et délai = date de dépôt − `repPdEnd`.
  Passe si l'âge est **≤ 150 jours** dans chaque série (un trimestre plus les
  60 jours de dépôt que la règle accorde). Au-delà : la série est nommée
  `stale` ; l'âge est servi dans tous les cas.
- **C5 — lecture à la requête ou jeu reconstruit** : somme des tailles des
  `primary_doc.xml` des séries lues, et somme des durées. **≤ 2 Mo et ≤ 10 s** :
  lecture à la requête, cache d'un jour (le document ne change qu'au
  trimestre). Au-delà de l'un des deux : jeu reconstruit, donc table, cron,
  seuil `/health` et `cron-watchdog` (règle 3 de la doctrine), à chiffrer en
  R14-1.

## 3. Ce que la mesure rend, et ce qu'elle ne dit pas

Par titre du panel et par série : `held` (vrai si l'ISIN — ou le CUSIP si C3
l'a ouvert — est dans les positions), et alors `pctVal`, `valUSD`, `balance`,
`repPdEnd`. **Un titre absent se dit « non détenu au rapport du <repPdEnd> »**,
jamais « non conforme » : un fonds ne détient pas tout ce qu'il pourrait
détenir, et sa présence n'est pas un verdict charia (règle 7 de la doctrine).
Le statut se vérifie chez Musaffa par Daoudi au moment de décider.

## 4. Résultats

Lu le **2026-11-23 à 12:36 UTC** depuis le pilote local
(`.venv/Scripts/python -m scripts.measure_fonds_islamiques --fetch`, code 0) ;
gel `fonds-islamiques-brut.json` (277 Ko, toutes les positions), résultat
`fonds-islamiques.json`, rejouable hors réseau par la même commande sans
`--fetch`.

**C1 passe · C2 passe · C3 passe · C4 passe · C5 lecture à la requête.**

| famille | série | symboles | dépôt | rapport au | âge | délai | actions | ISIN | taille |
|---|---|---|---|---|---|---|---|---|---|
| SP Funds | S000067283 | SPUS | NPORT-P 2026-10-26 | 2026-08-31 | 84 j | 56 j | 219 | 99,5 % | 201 849 o |
| Wahed | S000065986 | HLAL | NPORT-P 2026-10-21 | 2026-08-31 | 84 j | 51 j | 211 | 100 % | 197 778 o |
| Wahed | S000074340 | UMMA | NPORT-P 2026-10-21 | 2026-08-31 | 84 j | 51 j | 94 | 100 % | 95 825 o |
| Amana | S000022508 | AMAGX, AMIGX | NPORT-P 2026-10-23 | 2026-08-31 | 84 j | 53 j | 32 | 100 % | 35 641 o |
| Amana | S000004772 | AMANX, AMINX | NPORT-P 2026-10-23 | 2026-08-31 | 84 j | 53 j | 31 | 100 % | 34 543 o |
| Amana | S000026568 | AMDWX, AMIDX | NPORT-P 2026-10-23 | 2026-08-31 | 84 j | 53 j | 34 | 100 % | 37 929 o |
| Amana | S000050991 | AMAPX, AMIPX | NPORT-P 2026-10-23 | 2026-08-31 | 84 j | 53 j | 0 (104 sukuk) | sans objet | 130 398 o |

- **C1** : les quatre familles se résolvent par `company_tickers_mf.json`,
  aucun symbole `unresolved` ; les huit symboles Amana tombent sur quatre
  séries (parts investisseur et institutionnelles regroupées).
- **C2** : les sept `genInfo/seriesId` égalent la série demandée.
- **C3** : ISIN sur ≥ 99,5 % des actions de chacune des six séries qui en
  portent ; **rapprochement par ISIN seul**. Amana Participation ne détient que
  des sukuk (`DBT`) : sans action, C3 y est sans objet et la présence est
  servie `null` (`no_equities`), jamais « non détenu ».
- **C4** : les sept rapports sont au 2026-08-31, âge 84 j, délai de dépôt 51 à
  56 j : tous sous 150 j.
- **C5** : 733 963 octets et 1,77 s pour les sept documents (≤ 2 Mo, ≤ 10 s) :
  **lecture à la requête, cache d'un jour**, pas de jeu reconstruit.

**Présence du panel au rapport du 2026-08-31** (part de l'actif net du fonds) :

| titre | SPUS | HLAL | UMMA | Amana Growth | Amana Income | Amana Dev. World |
|---|---|---|---|---|---|---|
| EOG | 0,20 % | 0,20 % | non détenu | non détenu | non détenu | non détenu |
| CRWD | 0,61 % | non détenu | non détenu | non détenu | non détenu | non détenu |
| RIO | non détenu | non détenu | non détenu | non détenu | non détenu | 3,69 % |
| AIXA, TMDX, TTAN, NVO, VOXR | non détenu | non détenu | non détenu | non détenu | non détenu | non détenu |

« Non détenu » se lit « non détenu au rapport du 2026-08-31 », jamais « non
conforme » (§3).

### Un défaut de lecture corrigé après la lecture, sans toucher aux seuils

Le protocole (§1.3, C4, §3) datait le rapport par `genInfo/repPdEnd`. Le
premier passage a rendu des âges **négatifs** (−189 j pour HLAL, UMMA et les
quatre Amana, −7 j pour SPUS) et C4 « passe » : `repPdEnd` est la **fin
d'exercice** du fonds (2027-05-31 pour Wahed et Amana, 2026-11-30 pour SPUS),
et `repPdDate` la date du rapport (2026-08-31 partout). Un dépôt du 2026-10-21
ne peut pas porter sur un trimestre clos en 2027. L'âge et le délai se lisent
désormais sur `repPdDate` (les deux dates restent figées et servies,
`fiscal_year_end` à côté) ; aucun seuil n'a bougé, et C4 passe aussi après
correction (84 j). Le même passage avait rendu C3 « refuse » pour la seule
série sans action ; le protocole juge C3 **par série**, et une série sans
action n'a rien à rapprocher : elle est nommée dans `C3_out_of_scope`.
Deux tests hors réseau épinglent les deux cas.

### Ce que R14-1 en hérite

Lecture à la requête des sept `primary_doc.xml` (cache d'un jour, le document
ne change qu'au trimestre), rapprochement par ISIN, `repPdDate` comme date du
rapport, âge servi, série sans action servie `null` avec sa raison. La table
symbole → série se lit dans `company_tickers_mf.json`, pas dans la table
symbole → CIK du back, qui ne porte pas les fonds. Un titre sans ISIN servi
(le back n'en a que pour les positions du portefeuille) reste à trancher en
R14-1 : la clé du rapprochement est l'ISIN, jamais le nom.

## 5. R14-1 : d'où vient l'ISIN d'un titre quelconque

Relevé le **2026-11-23 vers 13:25 UTC** au MCP (`ticker_profile` et
`portfolio_summary`), avant d'écrire la règle :

| titre | ISIN du profil (`source`) | ISIN saisi dans le portefeuille | accord |
|---|---|---|---|
| RIO | `US7672041008` (fmp) | `US7672041008` | oui |
| EOG | `US26875P1012` (fmp) | `US26875P1012` | oui |
| TMDX | `US89377M1099` (fmp) | `US89377M1099` | oui |
| TTAN | `US81764X1037` (fmp) | `US81764X1037` | oui |
| CRWD | `US22788C1053` (fmp) | `US22788C1053` | oui |
| NVO | `US6701002056` (fmp) | `US6701002056` | oui |
| VOXR | `CA92919F1036` (fmp) | `CA92919F1036` | oui |
| AIXA.DE | aucun (yfinance, pas de clé `isin`) | `DE000A0WMPJ6` | sans objet |

**Règle de R14-1** : l'ISIN du profil FMP (clé de contrôle vérifiée), sinon
celui saisi dans le portefeuille pour ce symbole ; deux sources en désaccord,
ou deux ISIN saisis : aucun ISIN (`isin_conflict`) ; aucun : `isin_unknown`.
yfinance n'est jamais lu pour l'ISIN (mesuré faux hors US,
`app/services/yahoo_discovery.py`). Sans ISIN, chaque fonds sert
`held: null` avec la raison, jamais `false`.

**Relu de bout en bout depuis le pilote** (service réel, SEC réelle, même
jour) : 7 séries lues, aucun symbole non résolu, résultat réduit 70 753 octets
(caché un jour), **6,26 s à froid** (le fichier `company_tickers_mf.json` et
14 documents sous le débit SEC partagé de 6 requêtes/s), bloc servi 3,7 Ko.
Présences identiques au tableau du §4 (EOG dans SPUS 0,199 % et HLAL 0,197 %,
CRWD dans SPUS 0,605 %, RIO dans Amana Developing World 3,688 %).
