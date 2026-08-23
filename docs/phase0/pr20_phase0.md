# PR 20 — Phase 0 : la volatilité en devise de compte

**Aucune ligne de code n'a été écrite.** Ce rapport mesure, tranche ce qui se
tranche par la mesure, et pose les quatre points qui demandent un arbitrage.

Mesuré le 2026-08-23, `cutoff = 2026-08-23`, fenêtre 5 ans, sur les 4 lignes
réellement ouvertes et les vraies séries (yfinance + fixings ECB
`EXR.D.USD.EUR.SP00.A`, 1 281 fixings chargés). Les fonctions du module sont
rejouées telles quelles — `parse_closes`, `convert_to_usd`, `simple_returns`,
`covariance_block`, `fit_garch` — pour que le « avant » soit celui de la prod
et non une réimplémentation.

---

## 1. Le constat lu dans le code — et la prémisse à corriger

> « `/portfolio/risk` mesure la volatilité de chaque ligne dans sa devise de
> cotation. »

**Non.** `app/services/risk.py` sert `"base_currency": "USD"`. Toutes les
lignes passent par `convert_to_usd` (l. 267) **avant** le calcul des
rendements, et c'est cette série USD qui alimente les trois consommateurs :
la covariance, les écarts-types par ligne (`volatility_daily_pct_by_ticker`)
et le **GARCH**. La devise de cotation n'apparaît nulle part dans une mesure —
seulement dans `close_native`, un prix, jamais une volatilité.

C'est `/ticker/{symbol}/volatility` qui mesure en devise de cotation, et le
docstring de `compute_ticker_volatility` dit explicitement que c'est « toute la
différence avec `/portfolio/risk` ».

**Ce que ça change pour la PR.** Il n'y a pas deux mesures à servir mais
**trois** vues possibles — cotation, USD, EUR — dont une seule est servie
aujourd'hui, et ce n'est ni celle de la cotation ni celle du compte. Pour un
investisseur en euros, le payload actuel affiche la volatilité d'AIXA **avec
l'EUR/USD dedans**, alors que la ligne est en euros et lui aussi.

### Ce que fait le chemin actuel, dans l'ordre

| étape | fonction | note |
|---|---|---|
| clôtures 5 ans | `_load_closes` → `parse_closes` | `NaN`/négatif = séance absente, pas zéro |
| conversion **du prix** | `convert_to_usd` | `close_usd = close_eur × taux` ; jour sans taux → séance **écartée**, comptée dans `fx_sessions_dropped` |
| rendements | `simple_returns` | **simples**, pas log (`params.return_type: "simple"`) ; un trou est enjambé, jamais interpolé |
| poids | `_assemble` | `quantité × close_usd(as_of)`, `weights_priced_at: "as_of_close"` |
| covariance | `covariance_block` | `√(252 × wᵀΣw)`, `ddof=1`, séances intersectées, plancher 250 |
| GARCH | `fit_garch` | **sur les rendements USD**, ×100, gardes `ω>0, α>0, α+β<1` |

Le change ECB n'est donc pas « déjà utilisé pour les poids » seulement : il
est utilisé pour **tout**, poids compris, parce qu'il agit sur le prix en amont.

---

## 2. Les huit chiffres

Volatilité annualisée, %, rendements simples, `ddof=1`, `√252` — exactement la
convention du bloc. Trois colonnes, parce que la colonne « servie » n'est
égale à la colonne « cotation » que pour les lignes déjà en USD.

| ligne | devise | **cotation** | **USD (servi aujourd'hui)** | **EUR (devise de compte)** | EUR − cotation |
|---|---|---|---|---|---|
| RIO | USD | 29,1582 | 29,1582 | **28,5893** | **−0,5689** |
| AIXA | EUR | 52,0101 | **53,3386** | 52,0101 | +0,0000 |
| EOG | USD | 32,7174 | 32,7174 | **33,4700** | **+0,7526** |
| TMDX | USD | 71,8220 | 71,8220 | **72,9982** | **+1,1762** |

### Les contrôles passent

```
AIXA cotation == EUR (deja en EUR) : True   ecart 0.000e+00
AIXA cotation vs USD servi         : ecart +1.3285 pt
RIO   cotation == USD servi : True
EOG   cotation == USD servi : True
TMDX  cotation == USD servi : True
```

Le contrôle demandé — **AIXA identique en cotation et en EUR** — sort à
**zéro exact**, pas « à 1e-12 près » : la ligne est en euros, la conversion la
laisse littéralement intacte (`dict(closes)`), et il n'y a aucune arithmétique
à laquelle perdre un bit. La méthode est bonne.

Le contrôle **symétrique** est celui qui corrige la prémisse : AIXA sort
aujourd'hui à **53,3386** et non 52,0101. **Ces 1,33 point sont de l'EUR/USD
servi à un porteur en euros sur une ligne libellée en euros.** C'est le défaut
que la PR referme, et il est plus grand que l'effet sur deux des trois lignes
USD.

---

## 3. La contribution du change n'est PAS additive — et c'est le point dur

Volatilité annualisée de l'EUR/USD seul, sur la même fenêtre :
**7,6298 %** (1 280 rendements, série `1/taux`, EUR par USD, le sens que subit
un porteur en euros).

L'intuition « convertir ajoute la volatilité du change » donne
`√(σ_titre² + σ_fx²)`. Mesurée contre la réalité :

| ligne | cotation | **EUR réel** | quadrature naïve | erreur | corr. titre/FX |
|---|---|---|---|---|---|
| RIO | 29,1582 | 28,5893 | 30,1399 | **+1,5506** | −0,2204 |
| AIXA | 52,0101 | 52,0101 | 52,0101 | +0,0000 | −0,1017 |
| EOG | 32,7174 | 33,4700 | 33,5953 | +0,1253 | −0,0402 |
| TMDX | 71,8220 | 72,9982 | 72,2261 | −0,7721 | −0,0323 |

**Deux conséquences, toutes deux mesurées :**

1. **Le signe n'est pas constant.** RIO **baisse** de 0,57 point en euros
   quand EOG et TMDX montent. La corrélation titre/change est négative sur les
   quatre lignes (−0,22 à −0,03) : le change **amortit** partiellement RIO au
   lieu de s'y ajouter. Une PR qui présenterait la conversion comme « le
   surcroît de risque de change » se ferait démentir par sa propre première
   ligne.
2. **L'erreur de la quadrature dépasse l'effet mesuré.** Sur RIO, +1,55 point
   d'erreur pour un effet réel de −0,57. Un champ nommé `fx_contribution` et
   calculé comme une quadrature serait faux ; nommé ainsi mais calculé comme
   une **différence** (`σ_eur − σ_cotation`), il serait juste mais mal nommé —
   une différence n'est pas une contribution, elle ne se décompose pas.

C'est le principal argument sur la forme du payload, en §6.

---

## 4. Décisions qui se tranchent PAR LA MESURE

### 4.1 Rendements simples, PAS logarithmiques — et l'écart est énorme

La question 3 propose `ln(Pt×FXt / Pt-1×FXt-1)`. Le bloc existant utilise des
rendements **simples** et l'annonce dans `params.return_type`. Mesuré, en EUR :

| ligne | EUR simple | EUR log | écart |
|---|---|---|---|
| RIO | 28,5893 | 28,5754 | −0,0139 |
| AIXA | 52,0101 | 51,8819 | −0,1282 |
| EOG | 33,4700 | 33,5049 | +0,0349 |
| **TMDX** | **72,9982** | **70,5623** | **−2,4359** |

**Sur TMDX, changer de convention déplace le chiffre de 2,44 points — soit
deux fois l'effet de change que la PR existe pour mesurer (1,18).** Servir un
`vol_native` simple à côté d'un `vol_eur` log ferait donc lire comme un effet
de change ce qui serait, pour moitié et davantage, un changement de formule.

**Décision : rendements SIMPLES, identiques au bloc.** La structure proposée
par la question 3 est en revanche exactement la bonne, et c'est déjà celle du
module : **on convertit le PRIX, puis on calcule le rendement** — jamais
l'inverse. `convert_to_usd` porte cette règle en docstring.

### 4.2 Jours fériés ECB : on ÉCARTE la séance, pas de `backward_lookup`

`backward_lookup` est la règle de `/portfolio/history`, qui trace une **courbe
de valeur** : y reporter le taux de la veille est le comportement d'un porteur
réel, dont la ligne vaut quelque chose même un jour férié TARGET.

`/risk` mesure une **dispersion**. Reporter le taux de la veille y fabriquerait
un rendement de change **exactement nul** sur une séance où le marché a bougé,
puis un rendement double le lendemain. Ça ne comble pas un trou : ça invente
une observation, et une observation inventée dans un écart-type le tire vers le
bas. Le module l'a déjà tranché pour les lignes EUR (`convert_to_usd` écarte et
compte dans `fx_sessions_dropped`) et `CLAUDE.md` le dit : « Aucune
interpolation, aucun report de la veille ».

**Décision : même règle, même champ, dans l'autre sens.** Ce que ça coûte,
mesuré — et le coût change de camp :

```
ligne   seances brutes  rendements  perdues (conversion EUR)
RIO              1255        1254          12
AIXA             1275        1274           0
EOG              1255        1254          12
TMDX             1255        1254          12
```

Les 12 séances sont **exactement les jours ouvrés du NYSE où TARGET est
fermé** :

```
2022-04-18 lundi de Paques      2024-05-01 1er mai
2023-04-10 lundi de Paques      2024-12-26 lendemain de Noel
2023-05-01 1er mai              2025-04-21 lundi de Paques
2023-12-26 lendemain de Noel    2025-05-01 1er mai
2024-04-01 lundi de Paques      2025-12-26 lendemain de Noel
2026-04-06 lundi de Paques      2026-05-01 1er mai
```

Douze sur 1 254, soit **0,96 %**. Aujourd'hui c'est AIXA qui paie (XETRA suit
le calendrier TARGET, donc 0 perte) et les lignes USD qui ne paient rien ;
en euros c'est l'inverse. **Le total ne change pas de nature, il change de
côté.**

**Et au niveau portefeuille, il ne coûte RIEN** :

```
USD (servi)   1237 seances intersectees   2021-08-24 -> 2026-08-21
EUR           1237 seances intersectees   2021-08-24 -> 2026-08-21
```

Identique, parce que ces 12 dates sont des jours où **XETRA est fermé** : elles
étaient déjà absentes de la série AIXA, donc déjà hors intersection. **Attention
à ne pas généraliser** : ce résultat tient parce que le portefeuille contient
une ligne XETRA. Un portefeuille 100 % US perdrait bien ses 12 séances au
niveau portefeuille aussi.

---

## 5. Le GARCH — l'a priori est le bon, mais pas pour la raison avancée

> « mon a priori : NON — GARCH reste en devise de cotation »

**Le GARCH n'est pas en devise de cotation aujourd'hui : il est en USD**, fitté
sur `returns[ticker]`, c'est-à-dire la série convertie. « Le laisser où il
est » revient donc à le laisser **en USD**, pas en cotation.

Ce n'est pas une garde technique qui tranche — j'ai fitté les quatre lignes sur
la série EUR, et **les huit fits convergent et passent les gardes** :

| ligne | base | ω | α | β | α+β | gardes | vol H+1 |
|---|---|---|---|---|---|---|---|
| RIO | USD | 1,525e-01 | 0,0680 | 0,8871 | 0,95506 | oui | 32,0085 |
| RIO | **EUR** | 6,723e-02 | 0,0378 | 0,9416 | **0,97943** | oui | **29,8847** |
| AIXA | USD | 1,237e-01 | 0,0128 | 0,9768 | 0,98962 | oui | 63,8754 |
| AIXA | **EUR** | 1,081e-01 | 0,0128 | 0,9777 | 0,99050 | oui | **63,3914** |
| EOG | USD | 3,857e-02 | 0,0418 | 0,9490 | 0,99075 | oui | 34,8546 |
| EOG | **EUR** | 3,439e-02 | 0,0322 | 0,9599 | 0,99210 | oui | **35,0918** |
| TMDX | USD | 8,866e+00 | 0,2513 | 0,3830 | 0,63429 | oui | 71,4461 |
| TMDX | **EUR** | 9,936e+00 | 0,2599 | 0,3446 | 0,60453 | oui | **72,8128** |

**Je ne conteste pas l'a priori, je propose de le renommer.** Trois raisons de
laisser le bloc `garch` tel quel dans cette PR :

1. **La persistance bouge autant que la volatilité.** RIO passe de α+β = 0,955
   à 0,979 : ce n'est plus le même régime estimé, c'est un autre modèle. Servir
   deux GARCH côte à côte inviterait à comparer des paramètres qui ne décrivent
   pas le même processus.
2. **Doubler le bloc double le coût.** Huit fits au lieu de quatre, dans le
   `to_thread` qui porte déjà `import arch` (2 148 ms au premier appel).
3. **La question posée est empirique.** « Quelle volatilité ma ligne
   a-t-elle vécue en euros » se répond par un écart-type, pas par un modèle à
   trois paramètres et cinq gardes.

**Mais l'énoncé du payload doit dire la vérité** : `garch` est en USD, et le
dire est un correctif de documentation que cette PR doit porter, sans quoi le
nouveau bloc EUR laissera croire que le reste est en cotation.

---

## 6. Forme du payload proposée

### 6.1 Ce que je propose

Un bloc par ligne, dans `positions[]`, à côté de ce qui existe :

```jsonc
{
  "ticker": "RIO",
  "currency": "USD",              // devise de COTATION (existe deja)
  "close_native": 105.30,          // existe deja
  "close_usd": 105.30,             // existe deja
  // --- nouveau ---
  "volatility_annualized_pct": {
    "native":  29.1582,            // devise de cotation
    "usd":     29.1582,            // la base du bloc `portfolio`, servie aujourd'hui
    "eur":     28.5893             // devise de COMPTE
  },
  "volatility_sessions": { "native": 1254, "usd": 1254, "eur": 1242 },
  "fx_sessions_dropped_eur": 12
}
```

Et à la racine, à côté de `base_currency: "USD"` :

```jsonc
"account_currency": "EUR",
"params": { "return_type": "simple", "...": "inchange" }
```

### 6.2 Les quatre choix de nommage, et pourquoi

- **`native` / `usd` / `eur`, pas `vol_native` / `vol_account_ccy`.** Trois
  vues du **même** nombre : les grouper sous une clé les rend comparables d'un
  coup d'œil et interdit d'en servir une sans les autres. `account_ccy` a en
  prime le défaut d'être un pointeur — il faut lire `account_currency` ailleurs
  pour savoir ce qu'il vaut, alors que `eur` se lit seul.
- **La colonne `usd` est SERVIE, pas retirée.** C'est la base de
  `portfolio.volatility` et de `garch` ; l'omettre rendrait le chiffre de tête
  du payload inexplicable à partir de ses lignes.
- **`native` entre alors qu'il n'est utilisé nulle part.** C'est le seul moyen
  de rendre l'effet du change **lisible par soustraction** plutôt que par
  confiance, et c'est aussi ce qui fait apparaître le défaut AIXA
  (52,01 contre 53,34).
- **PAS de champ `fx_contribution`.** §3 le mesure : la contribution du change
  n'est pas additive, elle change de signe selon la ligne, et la quadrature se
  trompe de +1,55 point sur RIO — davantage que l'effet lui-même. Un lecteur
  qui veut l'écart le calcule : `eur − native`. Un champ nommé « contribution »
  affirmerait une décomposition qui n'existe pas. **Si Daoudi le veut quand
  même, le nom honnête est `volatility_delta_eur_vs_native_pct`** : une
  différence, annoncée comme telle.

### 6.3 Ce que cette PR ne ferait PAS, sauf arbitrage contraire

- **Pas de second bloc `portfolio` en EUR.** Mesuré pourtant, et le chiffre est
  intéressant : **33,0582 % en USD contre 33,2776 % en EUR, +0,2195 point**,
  sur les mêmes 1 237 séances. Deux remarques qui pèsent sur l'arbitrage :
  - **les poids ne bougent pas** (RIO 0,224794 · AIXA 0,174010 · EOG 0,228613 ·
    TMDX 0,372583, aux six décimales dans les deux bases) — un fixing unique
    divise numérateur et dénominateur ;
  - **la matrice de corrélation bouge**, elle : RIO/AIXA passe de +0,2220 à
    +0,1705 (**−0,0515**), AIXA/EOG de +0,0039 à −0,0242. Un bloc EUR n'est
    donc pas un simple changement d'échelle du bloc USD.
- **Pas de bump de `PORTFOLIO_SHAPE_VERSION`** — faux : il **faut** le bumper.
  `PORTFOLIO_SHAPE_VERSION` entre dans `build_cache_key` et le payload est
  caché 7 jours ; sans bump, tout portefeuille déjà chaud servirait l'ancienne
  forme. C'est la règle du dépôt : on bumpe quand la version protège un cache.
  **v4 → v5.**

---

## 7. Les quatre points à arbitrer

1. **La colonne `usd` reste-t-elle servie par ligne ?** Je propose oui — sans
   elle le chiffre de tête n'est plus explicable.
2. **`fx_contribution` : abandonné, ou renommé en différence ?** Je propose
   abandonné, la mesure du §3 étant contre.
3. **Un bloc `portfolio` en EUR entre-t-il dans CETTE PR ?** Mesuré à
   +0,2195 point, avec une matrice de corrélation qui bouge de 0,05. Je propose
   **non** : c'est un second chantier, et le périmètre annoncé est « bloc par
   ligne ».
4. **Le bloc `garch` reste-t-il en USD ?** Je propose oui, avec la
   documentation corrigée — mais les huit fits passent les gardes, donc c'est
   un choix, pas une contrainte.

**Aucune ligne de code ne sera écrite avant l'arbitrage.**
