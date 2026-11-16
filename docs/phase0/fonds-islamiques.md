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

*(rempli après la lecture — `python -m scripts.measure_fonds_islamiques --fetch`
sur le poste de Daoudi, puis `docs/phase0/fonds-islamiques-brut.json` et
`docs/phase0/fonds-islamiques.json` committés.)*
