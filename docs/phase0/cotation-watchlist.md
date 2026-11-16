# Phase 0 — R21 : prochains résultats, BPA prévisionnel et état de séance dans la watchlist

Ligne **R21** de `docs/chantiers.md` (feuille « Prochains résultats, BPA forward
et état de séance en un appel », P2, Portefeuille › Watchlist, source Yahoo
`/v7/finance/quote`, note : « 81 clés par titre, en lot »).

**Ce protocole est commité et poussé AVANT toute lecture.** Les sections 1 à 4
ne bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

- **« En un appel » n'est pas un gain de temps** : la récupération groupée
  `/v7/finance/quote` a déjà été écartée sur mesure (arborescence, « Tranché :
  refusé » : 1,01 s contre 1,02 s sur 25 titres). Ce que la feuille peut
  apporter est le CONTENU, pas la vitesse.
- **La watchlist lit déjà ce relevé.** `watchlist_metrics` prend le PER, le
  rendement et la devise dans `yfinance.get_quote_snapshot`, qui est le
  `Ticker(s).info` de yfinance (0.2.66), caché 60 s sous `yfinance:QUOTE:{SYM}`.
  Si les clés cherchées y sont, la feuille ne coûte **aucun appel de plus**.
- **Ce qui est déjà servi ailleurs** : la prochaine date de résultats par
  `watchlist_calendar` (deux routes recoupées, `confirmed` / `estimated` /
  `single_source`) ; l'état de séance par `ticker_quote` (`market_state`, lu
  le 2026-11-16 à 20:59 UTC sur EOG : `POST`), un titre à la fois.
- **Ce que le dépôt affirme et que cette mesure peut contredire** :
  `app/services/watchlist_calendar.py` écrit « Aucune source ne porte de
  drapeau "date confirmée" ». Le relevé de cotation Yahoo porte une clé
  `isEarningsDateEstimate`, jamais lue dans le dépôt (0 occurrence dans
  `app/`, `docs/`, `scripts/`, `tests/` au 2026-11-16).

Lues avant ce commit : `ticker_quote("EOG")` et `watchlist_metrics` par le MCP
(pour constater ce qui est servi). Aucune lecture de `.info` en direct.

## 1. Panel

- **A — couverture** : les dix titres des Phases 0 R3-0 et R9-0, une cotation
  par société : `RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`, `RS`, `MPWR`, `KEX`,
  `ARDX`, `6525.T` (les six de la watchlist en font partie).
- **B — témoins du drapeau, hors du compte de C1** : six émetteurs US dont la
  publication tombe, au calendrier habituel, dans les 30 jours suivant le
  2026-11-16 : `NVDA`, `WMT`, `HD`, `CRM`, `AVGO`, `ORCL`. Ils sont là pour
  qu'un drapeau `false` (date annoncée) ait une chance d'apparaître : à 60-90
  jours, le panel A attend surtout des dates non annoncées.

Lus par `yfinance` (`Ticker(s).info`, la version du dépôt) depuis le poste, par
`.venv/Scripts/python -m scripts.measure_cotation_watchlist --fetch`, qui fige
dans `docs/phase0/cotation-watchlist-brut.json` les seules clés du §2, puis
écrit `docs/phase0/cotation-watchlist.json`. Le calendrier recoupé est lu par
le MCP (`watchlist_calendar`, `ticker_earnings_calendar`,
`ticker_earnings_surprises`) et le consensus par `ticker_analyst_estimates`,
transcrits dans le même gel sous `mcp`.

## 2. Clés lues dans `.info`

- Résultats : `earningsTimestamp`, `earningsTimestampStart`,
  `earningsTimestampEnd`, `isEarningsDateEstimate`,
  `earningsCallTimestampStart`.
- BPA prévisionnel : `epsForward`, `forwardEps`, `forwardPE`,
  `epsCurrentYear`, `priceEpsCurrentYear`.
- Séance : `marketState`, `regularMarketTime`, `exchangeTimezoneName`,
  `fullExchangeName`.
- Contrôle : `currency`, `financialCurrency`, `regularMarketPrice`,
  `lastFiscalYearEnd`, `quoteType`.

## 3. Ce qui est mesuré

1. **T1 présence** : par clé, le nombre de titres du panel A (et B à part) où
   elle est servie non nulle.
2. **T2 date** : `earningsTimestamp` (et la fourchette Start/End) convertie en
   date UTC, comparée aux dates de `watchlist_calendar` : égale à l'une, à
   laquelle (route `earnings-calendar` ou `earnings-surprises`), ou à aucune.
3. **T3 drapeau** : `isEarningsDateEstimate` par titre, à côté du `status` de
   `watchlist_calendar`, de l'écart en jours au 2026-11-16, et de la largeur de
   la fourchette Start/End.
4. **T4 BPA** : `epsForward` et `forwardEps` comparés entre eux, puis au
   consensus servi par `ticker_analyst_estimates` (moyenne de l'exercice
   suivant et de l'exercice en cours), écart relatif. Égal à 1 % près →
   ce n'est PAS une donnée nouvelle, seulement un déplacement.
5. **T5 séance** : valeurs de `marketState` rencontrées, et heure de lecture.

## 4. Critères, fixés d'avance

- **C1 couverture** : une clé ne se sert dans la watchlist que si elle est non
  nulle sur **au moins 8 titres sur 10** du panel A. En dessous, elle n'entre
  pas, ou entre avec son absence nommée si la forme l'impose.
- **C2 drapeau** : `isEarningsDateEstimate` ne peut lever le « aucun drapeau »
  du dépôt que si (a) il est un booléen sur 8 titres sur 10 du panel A ET
  (b) il vaut `false` sur au moins un témoin du panel B, ET (c) pour chaque
  `false`, la date annoncée par l'émetteur se retrouve dans un communiqué cité
  (URL, date). Sans (c), le drapeau se sert comme **ce que Yahoo déclare**,
  jamais comme une confirmation de l'émetteur, et le dire est une condition de
  la forme. Si (a) ou (b) tombe, le drapeau n'entre pas.
- **C3 BPA** : `epsForward` entre seulement s'il passe C1 ET si son exercice
  est identifiable (T4 : égal à 1 % près à l'une des deux moyennes servies sur
  au moins 8 titres sur 10). Un BPA prévisionnel dont on ne sait pas l'exercice
  ne se sert pas.
- **C4 coût** : la ligne n'ajoute aucun appel réseau si toutes les clés
  retenues sont dans le même `.info` que `watchlist_metrics` — vrai par
  construction de la lecture du §1, rien à mesurer de plus. Sinon, elle
  repasse en Phase 0.
- **C5 séance** : `marketState` entre s'il passe C1, avec sa valeur brute et
  l'heure de lecture ; aucune traduction en « ouvert / fermé » qui ne soit
  écrite d'une source.

## 5. Résultats

Lu le 2026-11-16 à 21:03 UTC (`read_at` du gel) par
`python -m scripts.measure_cotation_watchlist --fetch`, Yahoo a répondu sur
16 titres sur 16. MCP transcrit vers 21:05 UTC. Gel :
`docs/phase0/cotation-watchlist-brut.json` ; tables :
`docs/phase0/cotation-watchlist.json`.

### 5.1 T1 — présence (panel A, sur 10)

Toutes les clés du §2 sont servies non nulles sur **9 ou 10 titres sur 10**
(B : 6 sur 6). Absents : `earningsTimestamp` de RIO (seule la fourchette
Start/End est servie), `epsCurrentYear` et `priceEpsCurrentYear` de 6525.T.
**C1 passe pour chaque clé — et ne suffit pas**, comme T2 et T4 le montrent.

### 5.2 T2 — la « prochaine » date de résultats n'est pas la prochaine

| titre | `earningsTimestamp` | Start = End | jours au 16/11 | drapeau | dates de `watchlist_calendar` |
|---|---|---|---|---|---|
| RIO | — | 2026-07-28 | — | false | (hors watchlist) |
| AIXA.DE | 2026-10-29 | 2026-10-29 | −18 | false | (hors watchlist) |
| EOG | 2026-11-05 | 2026-11-05 | −11 | false | (hors watchlist) |
| TMDX | 2026-11-05 | 2026-11-05 | −11 | false | (hors watchlist) |
| TTAN | 2026-12-03 | 2026-12-03 | +17 | false | 2026-12-03 `confirmed` |
| RS | 2026-10-21 | 2026-10-21 | −26 | false | 2027-02-16 / 2027-02-17 `estimated` |
| MPWR | 2026-10-29 | 2026-10-29 | −18 | false | 2027-02-03 / 2027-02-04 `estimated` |
| KEX | 2026-10-28 | **2027-01-28** | −19 | **true** | 2027-01-27 / 2027-01-28 `estimated` |
| ARDX | 2026-11-03 | 2026-11-03 | −13 | false | 2027-02-18 `single_source` |
| 6525.T | 2026-11-09 | 2026-11-09 | −7 | false | 2027-02-12 `single_source` |

**`earningsTimestamp` porte la DERNIÈRE publication, déjà passée, sur 8 titres
sur 9** qui le servent ; seule celle de TTAN est à venir, et elle est égale aux
deux routes du calendrier. La fourchette Start/End ne bascule vers la suivante
que chez KEX (2027-01-28, égale à la route `earnings-surprises`). Le panel B,
lu à 1 à 28 jours de sa publication, a ses six dates à venir.

**La date du relevé de cotation est refusée** : servie sous « prochains
résultats », elle afficherait une date passée pour 8 titres sur 10.
`watchlist_calendar` reste la seule source de la prochaine date ; il la lit
déjà dans `get_earnings_dates` (yfinance), qui avait les dates de 2027 que le
relevé de cotation n'a pas.

### 5.3 T3 — le drapeau `isEarningsDateEstimate`

(a) booléen sur **10 sur 10** ; (b) `false` sur **6 témoins sur 6** ;
(c) **non fait** : aucun communiqué d'émetteur n'a été lu pour les témoins.
Les deux premières conditions de C2 passent. **Mais T2 change ce que le drapeau
veut dire** : il qualifie la date que porte le relevé, et sur le panel A ce
`false` porte 9 fois sur 10 sur une date PASSÉE — une publication qui a eu
lieu, pas une date annoncée. Il ne dit quelque chose de la prochaine date que
sur 2 titres sur 10 (TTAN `false`, KEX `true`).

Ce qui n'était pas écrit au §4 et que la mesure impose, dit comme tel : **le
drapeau ne peut qualifier qu'une date à venir ET égale à une date du
calendrier**. Aujourd'hui, une seule ligne du panel A (TTAN). Il n'entre donc
pas dans la ligne de la watchlist ; s'il entre un jour, ce sera dans
`watchlist_calendar`, à côté de la date qu'il qualifie, et après la condition
(c). La phrase du dépôt « aucune source ne porte de drapeau » est donc
inexacte à la lettre (Yahoo en porte un) et juste en pratique (il porte sur la
dernière publication jusqu'à ce que Yahoo bascule).

### 5.4 T4 — le BPA prévisionnel n'est pas une donnée nouvelle

`epsForward` = `forwardEps` sur 16 titres sur 16 (écart 0). Comparé à la
moyenne de l'exercice SUIVANT (`+1y`) de `ticker_analyst_estimates` (source
yfinance pour les dix) : **égal sur 7 titres** (écart 0), **EOG 0,77 %**
(16,93 contre 16,81 — deux lectures à quelques minutes, le consensus du MCP est
caché), **TTAN 1,02 %**, et **6525.T 52 % : 191,26 contre 399,35 (`+1y`) et
255,45 (`0y`)** — ni l'un ni l'autre, et le relevé ne dit pas d'exercice.
Contre l'exercice EN COURS : 0 sur 10.

**C3 passe tout juste (8 sur 10 à 1 % près)**, et ce que T4 établit est
ailleurs : `epsForward` **est le consensus `+1y` déjà servi** par
`ticker_analyst_estimates`, sans sa date de fin d'exercice ni son nombre
d'analystes. Le recopier dans la watchlist serait un déplacement, et sur un
titre (6525.T) un chiffre dont on ne sait pas l'exercice. Le servir avec son
exercice exige la route des estimations, donc un appel de plus par titre :
**C4 tombe pour ce champ**, qui repasserait en Phase 0 de coût. Il n'entre pas
dans R21-1.

### 5.5 T5 — l'état de séance

`marketState` servi sur **16 titres sur 16** ; lu à 21:03 UTC : `POST` (14,
places US), `POSTPOST` (AIXA.DE, XETR), `PREPRE` (6525.T, Tokyo).
`regularMarketTime` servi sur 16 sur 16. **C5 passe**, et C4 aussi : la clé
est dans le `.info` que `watchlist_metrics` lit déjà.

### 5.6 Conclusion

| élément de la feuille | décision | raison mesurée |
|---|---|---|
| prochains résultats | **refusé** depuis le relevé de cotation | date passée sur 8 titres sur 10 ; `watchlist_calendar` sert déjà la bonne |
| drapeau « date estimée » | **hors de R21-1** | ne qualifie la prochaine date que sur 2 titres sur 10 ; condition (c) non faite |
| BPA prévisionnel | **hors de R21-1** | = consensus `+1y` déjà servi, sans exercice ; 6525.T inexpliqué |
| état de séance | **retenu** pour R21-1 | 16 sur 16, aucun appel de plus |

**R21-1** : `market_state` (valeur brute) et `market_state_at`
(`regularMarketTime`, horodaté) dans chaque ligne de `watchlist_metrics`,
lus dans le relevé déjà caché 60 s, absence nommée comme les trois autres
colonnes ; aucune traduction « ouvert / fermé ». **R21-2** : l'affichage.

Au passage (hors de cette ligne) : `watchlist_metrics` sert
`dividend_yield_pct: 0` avec une raison `null` sur KEX, ARDX et TTAN, alors
que la description de l'outil promet `null` pour un émetteur qui ne distribue
rien. À mesurer comme une dette, pas corrigé ici.

## 6. R21-1 livré (`#302`)

`market_state` et `market_state_at` servis dans `watchlist_metrics` (v2), lus dans
le blob de cotation déjà caché 60 s : aucun appel de plus, +149 o par ligne
(3,7 Ko à 25 titres, JSON compact). Valeur brute, aucune traduction. Fixtures :
`python -m scripts.extract_watchlist_metrics_fixtures --session-only` (EOG `POST`,
AIXA.DE `POSTPOST`, SBBP sans le champ, lus le 2026-11-16).
