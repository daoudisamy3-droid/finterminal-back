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

*(rempli après la lecture)*
