# Phase 0 — R37 : pairs alternatifs « les gens regardent aussi »

Ligne **R37** de `docs/chantiers.md` (P3, Fiche ticker › Valorisation ›
Valorisation relative, source annoncée « Yahoo recommendationsbysymbol »,
note de la feuille : « AIXA.DE → WAF.DE, EVT.DE, JEN.DE, IFX.DE : pairs hors
US »). Découpée le 2026-11-17 : **R37-0** (cette mesure), **R37-1** (route et
outil MCP, si la mesure le permet), **R37-2** (l'affichage).

**Ce protocole est commité et poussé AVANT le script et avant la lecture du
panel.** Les sections 1 à 4 ne bougent plus après ce commit ; la section 5
reçoit les résultats.

## 0. D'où part la ligne

- **Ce que le terminal sert déjà** : `/peers` (`ticker_peers`) bâtit des
  comparables de **même industrie**, classés par proximité de capitalisation,
  dans NOTRE table `universe`. Ce que la feuille demande est autre chose : les
  titres que les lecteurs de Yahoo consultent **à côté** de celui-ci. Ce n'est
  pas une classification, c'est un comportement de lecteurs ; la route le dira
  tel quel et ne le présentera jamais comme une liste de concurrents.
- **Ni yfinance 0.2.66 ni aucun outil MCP ne sert cette liste** (aucune
  occurrence de `recommendationsbysymbol` dans le paquet installé). L'adresse
  est `https://query2.finance.yahoo.com/v6/finance/recommendationsbysymbol/<symbole>`,
  **non documentée**.
- **Deux lectures exploratoires faites AVANT ce protocole**, le 2026-11-17 vers
  11:25 UTC depuis le poste, pour savoir si l'adresse répond : `AIXA.DE` →
  `WAF.DE, EVT.DE, JEN.DE, NDX1.DE, IFX.DE` (267 octets, HTTP 200, sans cookie
  ni `crumb`), `EOG` → `DVN, APA, FANG, SLB, COP`. Elles ont montré un piège
  qui oriente C3 : **`NDX1.DE` est vraisemblablement un fonds indiciel, pas une
  société**. Aucun critère n'a été fixé après coup sur ces deux réponses.

## 1. Panel et lecture

Une passe, `python -m scripts.measure_pairs_alternatifs --fetch`, depuis le
poste (Yahoo refuse le cloud). Elle fige les réponses BRUTES dans
`docs/phase0/pairs-alternatifs-brut.json`.

**Panel de 18 titres** : les 14 suivis (positions ouvertes et closes de
`portfolio_summary`, `watchlist`) — `EOG, TMDX, TTAN, RIO, AIXA.DE, NVO, CRWD,
VOXR, NAVN, 6525.T, RS, MPWR, KEX, ARDX` — plus quatre témoins : `AAPL`, `XOM`
(grandes capitalisations US), `ASML.AS` et `NOVO-B.CO` (cotations principales
hors US). Six titres du panel sont des cotations hors US (`AIXA.DE`,
`6525.T`, `ASML.AS`, `NOVO-B.CO`) ou des émetteurs étrangers cotés aux US
(`RIO`, `NVO`).

Appels, dans cet ordre :

1. **première lecture** : `recommendationsbysymbol/<s>` pour les 18, sans
   cookie, latence relevée par appel ;
2. **la nature de chaque symbole recommandé** : `v8/finance/chart/<r>?range=1d`,
   champ `meta.instrumentType` (`EQUITY`, `ETF`, `INDEX`, `MUTUALFUND`…), une
   fois par symbole distinct ;
3. **un symbole inconnu** : `ZZQXJWV.XX`, statut HTTP et forme relevés ;
4. **seconde lecture** des 18, après les appels 2 et 3 (C6) ;
5. 0,5 s entre deux appels.

Le témoin `/peers` est lu **par le MCP** (`ticker_peers`), titre par titre, et
figé dans `docs/phase0/pairs-alternatifs-peers.json` (symboles servis, ou le
statut d'erreur) : l'API de production n'est pas joignable depuis un script.

## 2. Ce qui n'est PAS mesuré

- la **pertinence économique** d'une recommandation : aucune mesure ne la
  donne, et le terminal ne la jugera pas ;
- la signification de `score` : non documentée, elle n'est pas étudiée ;
  **décidé d'avance : le score n'est pas relayé**, seul le rang l'est (même
  règle que `symbol_search`, qui ne relaie pas le `score` de Yahoo) ;
- l'évolution des listes sur plusieurs jours (C6 ne couvre que la durée d'une
  passe).

## 3. Critères, fixés d'avance

| | critère | seuil |
|---|---|---|
| C1 | forme : HTTP 200 JSON, `finance.result[0].symbol` égal au symbole demandé, `recommendedSymbols` liste de `{symbol, score}`, **sans cookie ni `crumb`** | les 18 lus |
| C2 | couverture : au moins une recommandation | ≥ 14 titres sur 18 |
| C3 | nature : part des symboles recommandés (distincts) dont `instrumentType` vaut `EQUITY` | ≥ 90 % |
| C4 | apport : part MÉDIANE des recommandations d'un titre **absentes** de son `/peers` (titre sans `/peers` : 100 %) | ≥ 40 % |
| C5 | taille compacte (`separators=(",", ":")`) de la réponse la plus lourde, et latence médiane des 36 lectures | ≤ 2 000 o et ≤ 1,5 s |
| C6 | stabilité : même ENSEMBLE de symboles entre les deux lectures | ≥ 15 titres sur 18 |
| C7 | symbole inconnu : distinguable d'un titre sans recommandation (statut ou forme différents) | oui / non |

Relevé SANS critère : nombre de recommandations par titre (min, max) ; part
des recommandations hors de la place du titre (suffixe différent) ; nombre de
titres hors US qui reçoivent au moins trois actions recommandées là où
`/peers` en sert moins de trois.

## 4. Décision, écrite avant la mesure

- **C1, C2 et C4 passent** → R37-1 `PRÊT` : `GET /api/v1/ticker/{symbol}/also-viewed`
  et un outil `ticker_also_viewed`, lecture à la requête, cache court,
  `source` et heure de lecture servis, **rang sans score**, chaque symbole
  rapproché de `universe` (nom, secteur, `in_universe`). Libellé imposé :
  « consultés aussi par les lecteurs de Yahoo », jamais « concurrents » ni
  « pairs de même industrie ».
- **C2 échoue** → R37 close sans code, la raison chiffrée entre dans la file.
- **C4 échoue** (la liste répète `/peers`) → R37 close sans code : doublon de
  `/peers`, mesuré.
- **C3 échoue** → la route résout la nature de chaque symbole (un appel
  `chart` par symbole, cache 24 h) et sert `instrument_type` par ligne ; un
  fonds n'est jamais retiré en silence, il est servi avec sa nature.
- **C3 passe** → la nature se lit dans `universe` seulement ; un symbole hors
  `universe` est servi avec `in_universe: false`, sans nature devinée.
- **C5 échoue** → pas de lecture dans le chemin d'un appel MCP sans cache ;
  cache porté à 24 h.
- **C6 échoue** → cache court (1 h) et heure de lecture mise en avant ; la
  liste est dite instable dans la description de l'outil.
- **C7 échoue** → la route vérifie l'existence du symbole par `universe` ou
  `ticker_profile` avant de conclure « aucune recommandation ».

## 5. Résultats

Lecture du 2026-11-17 à 11:25:17 UTC depuis le poste (`--fetch`, code de sortie
0), relue par `python -m scripts.measure_pairs_alternatifs` ;
`docs/phase0/pairs-alternatifs.json`. **Les sept critères passent.**

| | mesuré | seuil | |
|---|---|---|---|
| C1 | 18 réponses sur 18 en 200, `result[0].symbol` = symbole demandé, lignes `{symbol, score}`, sans cookie ni `crumb` | les 18 | passe |
| C2 | **18 titres sur 18** reçoivent des recommandations, **toujours exactement 5** | ≥ 14 | passe |
| C3 | **90 symboles distincts, 90 `EQUITY`** (100 %) | ≥ 90 % | passe |
| C4 | part médiane absente de `/peers` : **90 %** | ≥ 40 % | passe |
| C5 | réponse la plus lourde **275 o** ; latence médiane **0,136 s** (36 lectures, pire 0,17 s) | ≤ 2 000 o, ≤ 1,5 s | passe |
| C6 | **18 sur 18** : même ensemble aux deux lectures | ≥ 15 | passe |
| C7 | symbole inconnu : HTTP **200** avec `result: []` — un titre connu rend `result[0]` | distinguable | passe |

**Ce que la mesure a corrigé dans le protocole.** Le §0 annonçait `NDX1.DE`
comme « vraisemblablement un fonds indiciel » : c'est **faux**,
`instrumentType` vaut `EQUITY` — c'est Nordex SE (éoliennes). Aucun fonds,
indice ni ETF dans les 90 symboles du panel.

**Ce que la liste est, et n'est pas** (relevé, sans critère) :

- **ce ne sont pas des pairs d'industrie** : `TMDX` → `OSCR, CELH, FOUR, DLO,
  CLPT` (assurance santé, boisson, paiement…), `XOM` → `CVX, JNJ, WMT, PG,
  PFE`, `NOVO-B.CO` → `VWS.CO, DANSKE.CO, DSV.CO, BAVA.CO, ORSTED.CO` (les
  grandes valeurs danoises). D'autres titres collent à l'industrie (`EOG` →
  `DVN, APA, FANG, SLB, COP` ; `6525.T` → quatre équipementiers japonais). Le
  libellé imposé au §4 (« consultés aussi », jamais « concurrents ») est donc
  nécessaire, pas prudent ;
- **apport là où `/peers` est vide ou court** : `NVO` (aucun pair servi) →
  `LLY, UNH, ASML, SMCI, HIMS` ; `ASML.AS` (2 pairs) → 5 ; `NOVO-B.CO` (2) → 5
  ; `AAPL` (aucun dans la bande) → `AMZN, TSLA, GOOG, META, MSFT` ;
- **recouvrement le plus fort** : `6525.T` (1 sur 5 absent de `/peers`),
  `CRWD`, `RS`, `MPWR` (2 sur 5) ;
- **place** : 2 recommandations sur 90 hors de la place du titre (`ASML.AS` →
  `MC.PA`, `SAP.DE`) ; les cotations US recommandent des cotations US ;
- **non mesuré, et à ne pas promettre** : un titre CONNU sans aucune
  recommandation — aucun cas dans le panel, sa forme reste inconnue. La route
  le traitera comme une liste vide nommée, distincte du symbole inconnu
  (`result: []`).

**Décision (§4, appliquée)** : C1, C2 et C4 passent → **R37-1 `PRÊT`** ;
C3 passe → la nature se lit dans `universe`, sans appel `chart` ; C5 et C6
passent → lecture à la requête, cache court ; C7 passe → `result: []` se
traduit en 404 « symbole inconnu de Yahoo », jamais en liste vide.
