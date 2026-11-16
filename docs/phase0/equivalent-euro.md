# Phase 0 de R8 — l'équivalent en euro au cours du jour : quelle source, quelles devises

Protocole écrit et poussé **avant toute lecture** (2026-11-16, pilote local).
Rejouable : `python -m scripts.measure_equivalent_euro` relit les relevés figés
`docs/phase0/equivalent-euro-brut.json` ; `--fetch` les relit depuis le poste.

## 1. La question

Arbitrage `#266`, tranché par Daoudi le 2026-11-16 : un montant reste servi
**dans la devise où la société le publie**, et l'écran ajoute entre parenthèses
**l'équivalent en euro au cours actuel** (« une action cotée en Asie : la devise
du pays, et entre parenthèses la conversion en euro au cours du jour »).
L'équivalent est indicatif : le taux, sa source et son heure s'affichent avec
lui, pour qu'il ne se lise jamais comme un montant publié.

Le dépôt ne sait aujourd'hui convertir que le **dollar** (`app/services/fx.py`,
paire `EURUSD=X` seule ; `fund_book._fx_to_eur` rend `None` pour toute autre
devise). Deux questions avant une ligne de code :

1. **Quelles devises** faut-il couvrir — celles des comptes et des cotations du
   portefeuille et de la watchlist de Daoudi, et celles d'une valeur asiatique
   comme dans son exemple ;
2. **Quelle source** sert, pour chacune, un taux du jour **horodaté** et
   **juste** — le spot Yahoo (`<C>EUR=X` ou `EUR<C>=X`), ou le fixing de la BCE
   (`EXR.D.<C>.EUR.SP00.A`, déjà lu par `app/services/ecb.py` pour l'USD).

## 2. Les deux panels

- **A — l'univers de Daoudi**, lu par le MCP le 2026-11-16 avant ce commit :
  positions ouvertes et closes de `portfolio_summary` (`RIO`, `AIXA.DE`, `EOG`,
  `TMDX`, `TTAN`, `CRWD`, `NVO`, `VOXR`) et `watchlist` (`6525.T`, `RS`,
  `MPWR`, `KEX`, `ARDX`). Treize cotations.
- **B — témoins hors zone euro et dollar**, choisis pour leur devise et pas pour
  leur titre : `7203.T` (JPY), `005930.KS` (KRW), `2330.TW` (TWD), `0700.HK`
  (HKD, comptes en CNY), `600519.SS` (CNY), `RELIANCE.NS` (INR), `2222.SR`
  (SAR), `BHP.AX` (AUD), `D05.SI` (SGD), `NESN.SW` (CHF), `VOLV-B.ST` (SEK),
  `NOVO-B.CO` (DKK), `ULVR.L` (GBp). Treize cotations.

## 3. Ce qui est lu

1. Pour chaque cotation : `yfinance.Ticker(s).info` → `currency` et
   `financialCurrency`. L'ensemble **D** des devises à couvrir est l'union des
   deux, les sous-unités ramenées (`GBp`/`GBX` → GBP, `ZAc` → ZAR, `ILA` → ILS),
   moins l'euro.
2. Pour chaque devise `C` de D :
   - **Y1** : `yfinance.Ticker("<C>EUR=X").info` → `regularMarketPrice`,
     `regularMarketTime` ;
   - **Y2** : `yfinance.Ticker("EUR<C>=X").info`, mêmes clés (taux inversé
     ensuite) ;
   - **E** : la BCE, `EXR.D.<C>.EUR.SP00.A`, `lastNObservations=1` → la valeur
     et sa date.

Rien d'autre. L'heure de lecture est figée avec les relevés.

## 4. Les règles, fixées avant la lecture

- **T1 — couverture.** Une source couvre `C` si elle rend un taux strictement
  positif **et** une date : `regularMarketTime` à moins de 4 jours de la lecture
  pour Yahoo, observation à moins de 5 jours pour la BCE. Sans date, la source
  ne couvre pas : un équivalent « au cours du jour » sans heure n'en est pas un.
- **T2 — sens de la paire Yahoo.** Yahoo arrondit ses cotations : un `KRWEUR=X`
  autour de 0,0006 peut perdre des chiffres. Pour chaque `C` où Y1 et Y2 sont
  servis, la **précision relative** d'un taux est le pas de son dernier chiffre
  décimal rapporté au taux ; on retient le sens de plus petite précision
  relative. Contrôle : `|Y1 × Y2 − 1|` ; au-delà de **0,5 %**, l'écart est
  nommé (l'un des deux sens est faux ou périmé).
- **T3 — justesse contre la BCE.** Pour chaque `C` couverte par Yahoo (sens
  retenu) et par la BCE : `g = spot / fixing − 1`. **|g| ≤ 2 %** : cohérent (le
  fixing date de la veille, le spot bouge dans la journée — mesuré 1,01 % sur
  l'USD le 20/08). **|g| > 2 %** : le spot de cette devise est déclaré faux.
- **Décision, appliquée telle quelle :**
  - **D1** — la source principale est le **spot Yahoo** (Daoudi a demandé le
    cours actuel, et c'est déjà la source de `/portfolio/summary`) **si** elle
    couvre (T1) toute devise du panel A et passe T3 sur chacune de celles que
    la BCE couvre ;
  - **D2** — une devise que le spot ne couvre pas, ou qu'il rate en T3, prend le
    **fixing BCE** s'il la couvre, servi sous ce nom et avec sa date ;
  - **D3** — une devise que ni l'un ni l'autre ne couvre sort avec un équivalent
    `null` et sa raison nommée (`fx_unavailable`) ; jamais un taux d'une autre
    date, jamais un taux croisé par le dollar fabriqué ici ;
  - **D4** — si le spot rate D1 sur une devise du panel A, la source principale
    devient le fixing BCE pour toutes les devises qu'il couvre, et la décision
    est réécrite ici au lieu d'être codée.

## 5. Ce que la décision en fera (découpage)

- **R8-1 (back)** : un taux `<devise> → EUR` servi à côté des montants, pas à
  leur place : `{rate, source, as_of}` et l'équivalent, sur les montants
  publiés en devise étrangère que la fiche sert déjà (comptes annuels longs,
  bloc des six montants de R9-1). Aucun montant publié n'est remplacé.
- **R8-2 (front)** : le montant publié, puis « (≈ x € au cours du <date> à <heure>) » ; fixture
  produite par la vraie route.

## 6. Résultats

Lu le **2026-11-16 à 09:29 UTC** depuis le poste, `yfinance 0.2.66`, 26
cotations lues sans erreur et 14 devises, figées dans
`equivalent-euro-brut.json` ; `equivalent-euro.json` est la sortie de la sonde.

### 6.1 Les devises à couvrir

- **Panel A (Daoudi) : USD, DKK, JPY** — l'USD de dix cotations, la DKK des
  comptes de `NVO` (cotée en USD), le JPY de `6525.T`.
- Panel B : AUD, CHF, CNY, GBP, HKD, INR, KRW, SAR, SEK, SGD, TWD en plus.
  Trois cotations portent des comptes dans une **autre** devise que leur
  cotation : `0700.HK` (HKD / CNY), `BHP.AX` (AUD / USD), `ULVR.L` (GBp / EUR).
  L'équivalent se calcule donc sur la devise **du montant**, jamais sur celle
  de la cotation.

### 6.2 Le sens de la paire Yahoo (T2) — `EUR<C>=X`, sur les 14

`<C>EUR=X` est servi à **quatre chiffres significatifs** (`AUDEUR=X` 0,613,
`KRWEUR=X` 0,0006796) : jusqu'à **0,16 %** de pas d'arrondi (AUD), contre
1 × 10⁻⁵ à 7 × 10⁻⁵ pour `EUR<C>=X` (1,63084 ; 1469,1). Le sens `EUR<C>=X`,
inversé, est retenu sur **les 14 devises** — c'est déjà celui de
`app/services/fx.py` (`EURUSD=X`). Produit `Y1 × Y2` à moins de 0,4 % de 1 sur
douze devises ; nommé au-delà de 0,5 % sur deux :

- **SAR : 1,02 %**. Le riyal est arrimé au dollar à 3,75 : `EURUSD=X` 1,101807
  × 3,75 = 4,1318, contre `EURSAR=X` **4,1361** (0,10 %) et 1 / `SAREUR=X` =
  4,179 (1,1 %). C'est `SAREUR=X` qui est faux ; le sens retenu ne l'est pas.
- SEK : 0,56 %, l'arrondi de `SEKEUR=X` (0,08965, pas de 0,011 %) n'en
  explique qu'une partie ; le sens retenu est à 0,14 % du fixing BCE.

### 6.3 Justesse contre la BCE (T3) — 12 devises sur 12, toutes ≤ 0,76 %

| devise | EUR pour 1 unité (spot) | fixing BCE du 13/11 | écart |
|---|---|---|---|
| USD | 0,907600 | 0,904814 | +0,31 % |
| DKK | 0,133769 | 0,133769 | 0,00 % |
| JPY | 0,0056930 | 0,0056551 | +0,67 % |
| CNY | 0,136644 | 0,135615 | +0,76 % (le pire) |
| INR | 0,0096650 | 0,0096008 | +0,67 % |
| KRW | 0,00068069 | 0,00067668 | +0,59 % |
| AUD, CHF, GBP, HKD, SEK, SGD | — | — | de −0,13 % à +0,34 % |

Le fixing date du vendredi 13/11, le spot du lundi 16/11 au matin : l'écart est
le mouvement du week-end, du même ordre que l'1,01 % mesuré sur l'USD le 20/08.
La DKK à 0,00 % n'est pas une copie : `EURDKK=X` est horodaté 09:29 UTC le
16/11, et la couronne est tenue à ±2,25 % autour de 7,46038 (MCE II) — elle
bouge à la quatrième décimale.

**La BCE ne couvre pas deux devises** : SAR (aucune série) et **TWD**, dont la
dernière observation date du **30/10/2020** (série arrêtée). Pour une valeur
taïwanaise, le spot Yahoo est la seule source ; sans lui, l'équivalent sort
`null`.

### 6.4 La décision appliquée

**D1 passe** : le spot Yahoo couvre les trois devises du panel A et les onze du
panel B, toutes datées de moins de quatre minutes, et passe T3 partout où la
BCE publie. Donc, pour R8-1 :

- taux = **1 / `EUR<C>=X`** (`regularMarketPrice`), daté par
  `regularMarketTime` ; servi `{rate, source: "yahoo_spot", as_of}` ;
- `<C>EUR=X` **jamais** (quatre chiffres, et faux de 1 % sur le SAR) ;
- repli sur le fixing BCE (`ecb_reference_rate`, avec sa date) si le spot ne
  répond pas, sur les devises qu'elle publie ; `null` + `fx_unavailable`
  sinon (TWD, SAR) — jamais un taux croisé par le dollar ;
- sous-unités ramenées avant conversion (pence, cents sud-africains,
  agorot) ; la devise est celle **du montant** (`financialCurrency` pour les
  comptes), jamais celle de la cotation.

Prix nommé : un équivalent au spot change d'une heure à l'autre — deux lectures
du même montant ne donnent pas le même euro, et c'est voulu (« au cours
actuel ») ; l'heure servie le dit. Ce que la mesure ne dit pas : la tenue du
spot un jour de marché agité, ou pour une devise hors de ces quatorze — R8-1
sert `null` nommé plutôt que de supposer.

## 7. Ce que R8-1 sert (2026-11-16)

`GET /api/v1/ticker/{s}/fundamentals/long` et `ticker_fundamentals_long` portent
`eur_equivalent` **à côté** de `data`, jamais dedans, et
`eur_equivalent_unavailable_reason`. Module : `app/services/eur_equivalent.py`
(pur, testé sur les relevés figés de §6) ; lecture : `FXService.get_eur_cross_quote`
(`EUR<C>=X`, cache 1 h) puis `EcbClient.get_reference_rates` seulement si le spot
manque ou a plus de 4 jours.

**Un taux, pas une colonne d'équivalents.** Tout le payload est dans UNE devise
(`data.currency` ; un fait d'une autre devise est écarté et compté dans
`coverage.currency_mismatched`), donc un seul taux convertit chaque montant :
`équivalent = valeur × rate`, sur les unités que nomme `applies_to_units`
(`<C>` et `<C>/shares`, jamais un nombre d'actions). Doubler chacun des ~200 à
~700 points d'un `value_eur` aurait recopié la même multiplication à chaque
ligne et alourdi le pire cas mesuré de l'outil (81 Ko) d'une quinzaine de pour
cent ; le bloc pèse moins de 512 octets.

**Rejoué sur les vraies sources le 2026-11-16 à 10:01 UTC**, depuis le poste
(`FXService` et `EcbClient` réels, sans cache) : USD 0,908200, DKK 0,133777,
JPY 0,005693, CNY 0,136240, SAR 0,242084, TWD 0,027550 — tous `yahoo_spot`,
horodatés de la minute ; `GBp` ramené à la livre / 100 (0,011979). Spot coupé à
dessein : la DKK sort au fixing BCE du 13/11 (7,4756 ; `spot_unavailable`) et le
TWD en `fx_unavailable` — la BCE ne le publie plus, aucun croisement par le
dollar. Exemple : le chiffre d'affaires 2025 de Novo Nordisk, 309 064 M DKK,
vaut ≈ 41 345 M€ à ce taux.

Ce que R8-1 ne fait pas : le bloc des six montants de `.info` (R9-1) n'existe
pas encore ; il prendra ce même module quand il sera écrit. `/fundamentals/ttm`
et le repli FMP (une liste sans devise de payload → `amount_currency_unknown`)
ne portent pas de taux.
