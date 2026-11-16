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

*(rempli après la lecture)*
