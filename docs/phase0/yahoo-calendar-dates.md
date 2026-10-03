# Phase 0 — `yfinance.Ticker.calendar` : dates ex-dividende, de paiement, et le « 3e témoin » qui n'en est pas un

Mesures du **2026-10-04**, pile figée du dépôt : `yfinance==0.2.66`, `pandas==3.0.5`,
`numpy==2.5.2`, `curl_cffi==0.7.4` (versions relues dans l'interpréteur, pas dans
`requirements.txt`). Session `curl_cffi` `impersonate="chrome124"`, celle de
`YFinanceService`.

`repair=True` n'a été passé nulle part : il plante sur cette pile
(`ValueError: output array is read-only`, 10 échecs sur 10, mesuré avant ce
chantier) et le dépôt ne le passe nulle part.

---

## 1. La mesure qui renverse le chantier : `calendar` n'est pas un 3e témoin

L'élément annoncé était « 3e source pour les dates de résultats », censée aider à
trancher les **34 désaccords sur 63** entre `/earnings-calendar` et
`/earnings-surprises`.

### 1.1 Le désaccord entre les deux routes existantes se confirme

Remesuré le 2026-10-04 sur 12 titres, par la **production** (seule à porter les
clés Finnhub et FMP), route 1 = `/ticker/{s}/earnings-calendar`, route 2 =
`/ticker/{s}/earnings-surprises` :

| titre | route 1 (source) | route 2 (source) | accord ? |
|---|---|---|---|
| 6525.T | — (finnhub sauté non-US, FMP muet) | 2026-11-09 (yfinance) | une seule route |
| RS | 2026-10-21 (finnhub) | 2026-10-21 (yfinance) | **accord** |
| MPWR | 2026-10-28 (finnhub) | 2026-10-29 (yfinance) | désaccord, 1 j |
| KEX | 2026-10-28 (finnhub) | 2026-10-28 (yfinance) | **accord** |
| ARDX | 2026-10-29 (finnhub) | 2026-10-29 (yfinance) | **accord** |
| TTAN | 2026-12-02 (finnhub) | 2026-12-03 (yfinance) | désaccord, 1 j |
| AAPL | 2026-10-29 (finnhub) | 2026-10-29 (fmp) | **accord** |
| MSFT | 2026-10-27 (finnhub) | 2026-10-28 (fmp) | désaccord, 1 j |
| JPM | 2026-10-13 (finnhub) | 2026-10-13 (fmp) | **accord** |
| XOM | 2026-10-23 (finnhub) | 2026-10-30 (fmp) | désaccord, **7 j** |
| EOG | 2026-11-04 (finnhub) | 2026-11-05 (yfinance) | désaccord, 1 j |
| TMDX | 2026-10-27 (finnhub) | 2026-10-29 (yfinance) | désaccord, 2 j |

**11 paires comparables, 5 accords, 6 désaccords — soit 54,5 % de désaccord.**
Le « 34 sur 63 » annoncé vaut 54,0 %. **La mesure confirme l'ordre de grandeur**
sur un panel 5 fois plus petit ; elle ne le contredit pas.

### 1.2 Mais `calendar` ne tranche rien, parce qu'il N'EST PAS un témoin distinct

Sur les 6 désaccords, `calendar["Earnings Date"]` se range **6 fois sur 6 avec la
route 2**. Un taux de 100 % n'est pas une performance, c'est un symptôme : il
fallait vérifier si `calendar` est un témoin ou un écho.

Mesure directe, en local, sur **32 titres** : `calendar["Earnings Date"]`
(première date ≥ aujourd'hui) contre `earnings_dates` (la même règle, sur
l'attribut que `/earnings-surprises` sert déjà par sa jambe yfinance) :

| résultat | n |
|---|---|
| **date IDENTIQUE** | **26** |
| date DIFFÉRENTE | **0** |
| `calendar` seul a une date (`earnings_dates` muet) | 1 — LUMI.TA |
| `earnings_dates` seul a une date (`calendar` muet ou lève) | 4 — RIO, RIO.L, NESN.SW, CSWI |
| aucun des deux | 1 — PETR4.SA |

**26 identiques sur 26 comparables, zéro désaccord.**

`calendar` et `earnings_dates` sont **deux lectures du même fournisseur**
(Yahoo), par deux points d'entrée différents. Un troisième témoin qui ne
contredit jamais le deuxième *est* le deuxième.

**Conséquence de conception, et c'est le cœur de l'arbitrage :** servir cette date
comme un 3e avis produirait un `confirmed` fabriqué sur les 4 désaccords où la
route 2 répond par yfinance (MPWR, TTAN, EOG, TMDX) — exactement le faux vert que
`watchlist_calendar` interdit déjà sous le nom `same_underlying_source`. Le
panneau calendrier de la watchlist n'est donc **pas touché** par ce chantier, et
la date de résultats de `calendar` est servie sur la fiche **avec son défaut
d'indépendance écrit dans le payload**, jamais comme un vote.

Les 2 désaccords où la route 2 répond par **FMP** (MSFT, XOM) sont les seuls où
Yahoo corrobore vraiment une source indépendante. `n = 2` : ça établit une
direction, pas une fréquence — la même prudence que le `n = 2` de la Phase 0 du
panneau calendrier.

### 1.3 `calendar` est en plus MOINS disponible que `earnings_dates`

4 titres où `earnings_dates` répond et `calendar` non (RIO, RIO.L, NESN.SW, CSWI),
contre 1 dans l'autre sens (LUMI.TA). Sur CSWI, `calendar` **lève** quand
`earnings_dates` répond. Le gain net de couverture est donc **négatif** : −3 titres
sur 32. Il n'y a aucune raison de performance non plus d'en faire une source de
dates de résultats.

---

## 2. Les cinq pièges du brief, remesurés — dont deux ne se reproduisent pas

| # | piège annoncé | mesure du 2026-10-04 | verdict |
|---|---|---|---|
| 1 | `calendar` rend `None` (VOXR.DE) | VOXR.DE **LÈVE**, ne rend pas `None` | **NON reproduit** — garde conservée quand même, cf. §2.1 |
| 2 | `calendar` LÈVE (ISDW.L) | confirmé, et **3 titres de plus** : VOXR.DE, VUSA.L, CSWI | confirmé, plus large qu'annoncé |
| 3 | date de paiement absente | confirmé, et c'est la **MAJORITÉ** (13 absentes / 21) | confirmé, plus grave qu'annoncé |
| 4 | dates souvent dans le passé | confirmé, et un cas à **1989** | confirmé, bien plus grave qu'annoncé |
| 5 | `Earnings Date` est une liste, parfois vide | confirmé — `[]` sur PETR4.SA et NESN.SW | confirmé |

### 2.1 Piège 1 — `None` non reproduit, garde maintenue

VOXR.DE ne rend pas `None` : il lève, avec la chaîne du piège 2. La garde
`(ticker.calendar or {})` est **conservée** malgré tout, pour deux raisons :
elle coûte sept caractères, et le code de yfinance 0.2.x comporte des chemins
qui rendent un `None` sans lever. On ne retire pas une garde parce qu'un
symbole a changé d'avis un jour donné — mais on ne documente pas non plus un
`None` qu'on n'a pas vu : **aucun test ne prétend l'avoir mesuré**, le test de
la garde est écrit comme une garde, pas comme une mesure de terrain.

### 2.2 Piège 2 — les quatre titres qui lèvent, et la chaîne exacte

`AttributeError: 'NoneType' object has no attribute 'text'`, avec dans
`__context__` : `HTTPError: HTTP Error 404`.

Titres mesurés qui lèvent : **ISDW.L, VOXR.DE, VUSA.L, CSWI** (plus ZZZZ,
symbole inexistant de contrôle). VUSA.L et ISDW.L sont des ETF ; CSWI est une
action américaine ordinaire, donc **ce n'est pas une affaire de place ni de type
d'instrument** et aucune règle a priori ne permet de prédire qui lève.

Ce n'est pas un défaut de notre code : c'est le gestionnaire d'erreur de
yfinance qui fait `e.response.text` alors que `raise_for_status` n'attache pas de
`response`. `YFinanceService._http_status`
(`app/services/yfinance_service.py:236-307`) sait déjà remonter cette chaîne et
en extraire le 404 ; `_classify_error` le traduit en `TickerNotFoundError`.
**Réutilisé tel quel, aucune classification réécrite.**

### 2.3 Piège 3 — la date de paiement est MINORITAIRE

Sur les 21 titres dont `calendar` répond et qui portent une `Ex-Dividend Date` :

| `Dividend Date` | n | titres |
|---|---|---|
| **présente** | 8 | EOG, NVO, RIO, AAPL, MSFT, JPM, XOM, NESN.SW |
| **absente** | 13 | RIO.L, AIXA.DE, PETR4.SA, BP.L, VOD.L, NPN.JO, LUMI.TA, TTE.PA, SAP.DE, ASML.AS, 7203.T, 005930.KS, VALE3.SA |

Les 8 présentes sont cotées aux États-Unis — **sauf NESN.SW, et c'est justement
celle qui est fausse** (§2.5). La date de paiement est en pratique un champ de
cotation américaine.

**Le champ reste `null`, et il n'est JAMAIS dérivé.** Pas de « ex-date + N
jours » : les décalages réellement mesurés par
`dividend_reconciliation` sur le portefeuille vont de **+5 jours (AIXA) à
+41 jours (RIO)**, soit un facteur 8. Une règle unique produirait une date
fausse de plusieurs semaines, et une date fausse ne se remarque pas —
contrairement à une date absente.

### 2.4 Piège 4 — le pire cas n'est pas « le mois dernier », c'est **1989**

`Ex-Dividend Date`, toutes les valeurs mesurées, contre le 2026-10-04 :

| à venir (7) | passées (14) |
|---|---|
| EOG 2026-10-16, MSFT 2026-11-19, JPM 2026-10-06, TTE.PA 2026-12-31, 7203.T 2027-03-30, 6525.T 2027-03-30, MPWR 2026-09-30\* | NVO 2026-08-17, RIO 2026-08-14, RIO.L 2026-08-13, AIXA.DE 2026-05-14, AAPL 2026-08-10, XOM 2026-08-17, VOD.L 2026-06-04, LUMI.TA 2026-08-20, SAP.DE 2026-05-06, ASML.AS 2026-07-27, 005930.KS 2026-06-29, VALE3.SA 2026-08-12, PETR4.SA 2026-08-24, NPN.JO **2025-12-03**, **KEX 1989-08-08** |

\* MPWR 2026-09-30 est passée ; comptée à droite dans le total (14).

**`KEX` sert `Ex-Dividend Date = 1989-08-08`** — une date vieille de 37 ans, dans
un champ dont le nom ne dit rien de sa fraîcheur. `NPN.JO` sert une date de
l'année précédente. **Deux tiers des dates mesurées sont dans le passé.**

C'est la mesure qui dicte l'élément 2 : « Calendrier des dividendes **à venir** »
sans filtre explicite sur la date du jour aurait annoncé le dividende KEX de 1989
comme à venir. La règle retenue : **on sert la date telle qu'elle est, avec son
caractère passé ou à venir CALCULÉ, et le compte des lignes réellement à venir.**
Jamais une promesse.

### 2.5 Un sixième piège, non annoncé : le couple ex-div / paiement peut être INCOHÉRENT

**NESN.SW** : `Ex-Dividend Date = 2026-04-20`, `Dividend Date = 2025-04-24`.
**Le paiement précède le détachement de 361 jours.** Les deux champs ne
décrivent pas le même cycle de dividende : l'un a été rafraîchi, l'autre non.

Conséquence : on ne présente jamais les deux dates comme un couple. Le payload
porte un booléen `pair_consistent` (paiement ≥ détachement), à `null` quand une
des deux manque. Un consommateur qui calculerait « délai de règlement =
paiement − détachement » obtiendrait **−361 jours** sur ce titre ; le booléen est
là pour qu'il puisse le voir au lieu de le subir.

### 2.6 `Ticker.dividends` sur VOXR.DE — à vérifier, vérifié

Le brief demandait de mesurer : en yfinance 1.7.0, `dividends` lève
`TypeError: object of type 'NoneType' has no len()`.

**Sur 0.2.66, `dividends` lève bien sur VOXR.DE, mais pas avec ce motif** : c'est
la même chaîne que `calendar`, `AttributeError: 'NoneType' object has no
attribute 'text'` ← `HTTPError: HTTP Error 404`. Donc **la garde est
obligatoire**, et elle est déjà en place : `get_dividends` passe par
`_safe_call`, qui classe ce 404 en `TickerNotFoundError`. Aucun code neuf
nécessaire côté `dividends`.

CRWD, lui, rend une série **vide** (`len == 0`) sans lever : « ne verse pas de
dividende » et « a échoué » sont bien distincts sur cette pile.

---

## 3. Composition réelle du portefeuille — lue dans la base, pas en mémoire

Lue par `GET /api/v1/portfolio/summary` en production le 2026-10-04. Le dépôt ne
contient **aucune liste de tickers câblée** : le portefeuille vient de la table
`transactions`, la watchlist de la table `watchlist`, et les deux ne se joignent
jamais.

**6 lignes ouvertes :** RIO (USD), AIXA (EUR), EOG (USD), TMDX (USD),
AIXA.DE (EUR), TTAN (USD).
**3 lignes clôturées :** CRWD, NVO, VOXR.

Deux faits qui comptent pour l'élément 2 :

1. **AIXA et AIXA.DE sont deux lignes ouvertes du MÊME émetteur**
   (ISIN `DE000A0WMPJ6`). `resolve_quote_ticker` mappe `AIXA → AIXA.DE`, donc les
   deux lignes interrogent le même symbole de cotation. Le calendrier les sert
   **toutes les deux**, chacune sous son ticker de portefeuille, avec le symbole
   de cotation effectivement interrogé dans `quote_symbol` : les fusionner
   masquerait une ligne du portefeuille, et les servir sans dire qu'elles
   partagent une cotation laisserait croire à deux dividendes.
2. La **watchlist** (6525.T, RS, MPWR, KEX, ARDX, TTAN) n'a qu'un titre en commun
   avec le portefeuille (TTAN). L'élément 2 porte sur le **portefeuille**, et
   n'emprunte rien au panneau watchlist.

Le calendrier porte sur les lignes **ouvertes** : un dividende à venir sur une
ligne vendue ne sera pas touché.

---

## 4. Ce que `calendar` sert d'autre

Clés observées sur l'ensemble du panel, et rien d'autre :
`Ex-Dividend Date`, `Dividend Date`, `Earnings Date`, `Earnings High`,
`Earnings Low`, `Earnings Average`, `Revenue High`, `Revenue Low`,
`Revenue Average`.

Les six champs d'estimation sont `None` sur RIO, RIO.L et une partie des titres
hors US (mesuré). PETR4.SA est le cas instructif : `Earnings *` à `None` et
`Revenue *` renseignés — **les deux blocs sont indépendants**, et un bloc présent
ne garantit pas l'autre. Servis tels quels, `null` quand absents.

---

## 5. Reproduire ces mesures

Les trois scripts de mesure sont dans le scratchpad de la session et non
versionnés (ils ne font que lire une source externe à une date donnée ; c'est le
tableau ci-dessus qui fait foi). Les reconstruire tient en trois appels :
`yf.Ticker(s, session=...).calendar`, `.dividends`, `.earnings_dates`, sur le
panel nommé §1.2, avec la session `curl_cffi` `impersonate="chrome124"`.

**Toutes ces mesures sont datées du 2026-10-04 et vieilliront.** Les dates
servies par la source changent ; les cinq propriétés structurelles (lève / rend
une liste / paiement minoritaire / dates passées / couple incohérent) sont ce qui
doit survivre, et c'est elles que les tests verrouillent, sur des payloads figés.
