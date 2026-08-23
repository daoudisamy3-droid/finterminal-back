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

**Aucune ligne de code ne a été écrite avant l'arbitrage.**

---

## 7 bis. L'arbitrage rendu, et ce qui a été codé

Daoudi a tranché le 2026-08-24. Les quatre points, avec ce qui en découle :

| point | proposition | **arbitrage** |
|---|---|---|
| 1. colonne `usd` par ligne | servie | **ÉCARTÉE** — `native` + `eur` seulement |
| 2. `fx_contribution` | abandonné | **abandonné**, mesure du §3 à l'appui |
| 3. bloc portefeuille EUR | second chantier | **INCLUS dans cette PR** |
| 4. `garch` en USD | oui, doc corrigée | **oui**, documenté comme dette |

Conventions validées telles que mesurées : rendements **simples**, prix
converti **puis** rendement, fixing ECB, séance sans fixing **écartée** (pas de
`backward_lookup`), `PORTFOLIO_SHAPE_VERSION` **v4 → v5**.

### 7.1 Pourquoi l'abandon de la vue USD par ligne est le bon appel

Ma proposition la défendait par « sans elle le chiffre de tête n'est plus
explicable ». L'argument tombe avec le point 3 : le bloc `portfolio_eur` étant
inclus, chaque chiffre de tête a désormais son propre jeu d'écarts-types par
ligne dans `volatility_daily_pct_by_ticker` — celui du bloc USD pour le bloc
USD, celui du bloc EUR pour le bloc EUR. La vue par ligne n'avait donc plus à
porter cette charge.

Ce qui reste vrai et qui justifie l'abandon : **sur trois lignes du
portefeuille réel sur quatre, `usd` est rigoureusement égale à `native`** — ce
sont des lignes déjà en dollars. Et sur la quatrième, AIXA, elle vaut 53,3386 %
là où la cotation dit 52,0101 % et le compte 52,0101 % : un chiffre qui ne
répond à la question de personne, ni celle du titre, ni celle du porteur.

### 7.2 Ce qui a été codé

- `convert_to_eur` — miroir de `convert_to_usd`, division au lieu de
  multiplication, sur le **prix**. Séance sans fixing **écartée**, comptée dans
  `fx_sessions_dropped_eur` et nommée dans `fx_dates_dropped_eur`.
- `annualized_volatility_pct` — écart-type `ddof=1`, `√252`, la convention
  exacte de `covariance_block` pour que les deux chiffres se lisent ensemble.
- Par ligne : `volatility_annualized_pct: {native, eur}` et
  `volatility_sessions: {native, eur}`.
- `portfolio_eur` — **la même fonction `covariance_block`**, sur les
  rendements EUR et les poids EUR. Aucune logique dupliquée.
- Racine : `account_currency: "EUR"` à côté de `base_currency: "USD"`, et
  `garch_measured_in: "USD"` qui **dit la dette dans le payload** au lieu de la
  laisser en commentaire.
- `weight_eur` par ligne — cf. §7.4, il n'est pas toujours égal à `weight`.

**Le change est désormais chargé sans condition.** Avant, l'appel ECB n'avait
lieu que si une ligne n'était pas en dollars. La vue en devise de compte
renverse la charge : ce sont les lignes **USD** qui ont besoin d'un taux, et un
portefeuille 100 % américain est justement celui qui en a besoin sur chaque
ligne. Garder la condition aurait fait sortir `eur` à `null` précisément là où
elle est la plus utile.

### 7.3 Une garde d'ORDRE, trouvée en codant

`convert_to_eur` rend une ligne en euros **telle quelle, même sans aucun
taux**. Une ligne EUR dont le fixing manque est donc `fx_unavailable` côté
dollar mais parfaitement mesurable côté euro. Alimenter `eur_returns` avant la
garde l'aurait fait entrer dans le seul bloc euro avec un poids de 0 — ce qui
ne fausse pas la variance, mais **rétrécit l'intersection des séances pour
toutes les autres lignes**. Les deux vues sont donc calculées **après** la
garde : une ligne écartée d'un bloc l'est des deux.
`test_a_line_dropped_from_one_block_is_dropped_from_the_other` le verrouille.

### 7.4 Ce que les tests ont réfuté : les poids ne sont PAS toujours égaux

Le §6.3 mesurait les poids identiques aux six décimales dans les deux bases, et
en donnait la raison : un fixing unique divise numérateur et dénominateur. Le
premier test écrit affirmait donc l'égalité — **et les fixtures l'ont refusé.**

EOG clôture au 2026-08-19, AIXA au 2026-08-18 : deux fixings, donc deux jeux de
poids, avec **0,06 point** d'écart. L'invariance du §6.3 tenait parce que les
quatre lignes réelles partageaient la même dernière séance, pas parce qu'elle
est générale. Un jour férié d'un seul côté suffit à la rompre.

C'est le code qui avait raison et le test qui affirmait trop. Il vérifie
désormais l'**arithmétique** plutôt que l'égalité : le rapport des deux
rapports de poids vaut exactement le rapport des deux fixings. Et `weight_eur`
est servi séparément — un champ absent aurait obligé le consommateur à deviner
lequel s'applique.

### 7.5 Contrôle négatif — 94 champs communs, UN diffère

Le payload d'avant est produit par le module tiré de `main` (`git show
main:app/services/risk.py`), pas réécrit de mémoire, et comparé feuille à
feuille sur les mêmes fixtures :

```
champs feuilles AVANT : 95
champs feuilles APRES : 138
champs communs compares (hors computed_at) : 94
champs communs qui DIFFERENT : 1
  shape_version   'v4' -> 'v5'
champs DISPARUS : aucun
champs AJOUTES : 43
```

`portfolio`, `garch` et tous les champs dollar de `positions` sont **inchangés
au bit**. Le seul écart est le bump mandaté. `computed_at` est exclu : c'est un
horodatage, pas une mesure.

### 7.6 Tests et suite

Les huit chiffres du §2 sont des mesures sur la **fenêtre glissante** au
2026-08-23 ; les fixtures du dépôt s'arrêtent au 2026-08-19 et ne portent que
deux tickers. Les tests hors ligne épinglent donc **les mêmes quantités
calculées sur la fenêtre des fixtures** — un test hors ligne ne peut pas
épingler une fenêtre qui bouge à chaque séance. Valeurs mesurées :

```
EOG   native 32.791957051526396   eur 33.538284378161215   1253/1241 seances, 12 perdues
AIXA  native 52.13934500141014    eur 52.13934500141014    1272/1272 seances,  0 perdue
portfolio USD 30.132310614709645  |  portfolio EUR 29.476403585608423   (1234 seances)
correlation EOG/AIXA  USD +0.003829050220421826  ->  EUR -0.02481661973532173
```

Les huit chiffres du §2 ont été vérifiés séparément **en rejouant le service
complet sur les séries en ligne** : les huit sont retrouvés, et
`AIXA native == eur` sort à `0.000e+00`. Le contrôle de la corrélation qui
**change de signe** sur les fixtures (+0,0038 → −0,0248) est le plus parlant :
aucun facteur d'échelle ne fait ça, ce qui justifie un second bloc plutôt qu'un
coefficient appliqué au premier.

```
1 171 passed, 55 skipped, 0 failed
```

**L'échec préexistant est corrigé au passage, et il le fallait.**
`test_live_risk_payload_serves_both_blocks` épinglait `shape_version == "v1"`
alors que la prod servait `v4` : trois bumps l'avaient laissé en arrière, et il
échouait sur sa **première** assertion sans jamais atteindre ce qu'il existe
pour vérifier. Le laisser aurait été laisser un test affirmer une version que
cette PR vient de changer. Il est désormais épinglé sur la **constante** —
`payload["shape_version"] == PORTFOLIO_SHAPE_VERSION` — de sorte que la panne
ne puisse pas se reproduire au prochain bump.

### 7.7 Dette FRONT, hors périmètre de cette PR

L'onglet volatilités (**PR #40 front**) consomme aujourd'hui les chiffres du
bloc dollar. Il devra consommer `volatility_annualized_pct.eur` par ligne, et
`portfolio_eur` pour le chiffre de tête. Tant que ce n'est pas fait, l'écran
continue d'afficher à un porteur en euros la volatilité d'AIXA **avec l'EUR/USD
dedans** — 53,34 % au lieu de 52,01 %.

Le back ne retire rien : les deux blocs coexistent, et la bascule côté front
peut se faire quand elle veut. C'est la doctrine du dépôt appliquée entre deux
services — **le lecteur devient tolérant avant que l'écrivain ne change**, sauf
qu'ici il n'y a rien à durcir ensuite, l'ancienne vue restant servie.

### 7.8 Ce que cette PR ne fait PAS

- **Pas de GARCH en euros.** Les huit fits mesurés au §5 convergent tous et
  passent les gardes : c'est un choix, pas une contrainte. L'argument qui l'a
  emporté est que RIO passe de α+β = **0,955** en dollars à **0,979** en euros
  — ce n'est plus le même régime de persistance estimé, donc pas deux lectures
  d'un même modèle qu'on pourrait servir côte à côte sans induire en erreur.
  `garch_measured_in: "USD"` porte la dette dans le payload.
- **Pas de `fx_contribution`**, sous aucun nom. §3.
- **Pas de vue USD par ligne.** §7.1.
- **Aucune vérification en production** : la PR est ouverte, pas mergée.


### 7.9 #77 vérifiée en production — les huit chiffres au bit

*(Numérotée 7.9 et non 7.8 : ce dernier rang était déjà pris par « Ce que cette
PR ne fait PAS », écrit dans le même commit que le code.)*

`#77` mergée en squash (`e121f9e`, 2026-08-23T22:42:36Z), Railway a redéployé.

#### Le détecteur, et le faux vert qu'il rendait impossible

`shape_version` **v4 → v5**. Basculé à la **deuxième** interrogation, ~50 s
après le merge ; la première servait encore v4.

Ce détecteur-ci était immunisé contre le faux vert, et pas par chance :
`PORTFOLIO_SHAPE_VERSION` **entre dans `build_cache_key`**. Une entrée cachée ne
pouvait donc pas expliquer un `v4` — un process v5 cherche une clé `…:V5:…`,
fait un miss et recalcule. Servir `v4` prouvait que le code déployé était v4.
C'est ce qui a permis d'affirmer, avant le merge, que rien n'était déployé
plutôt que de soupçonner le cache.

**Deux tentatives de merge avaient été émises sans effet**, et c'est le même
contrôle qui l'a montré : `gh pr view 77` rendait `state: OPEN`, `main` distant
restait à `3703871`, et la prod servait v4. Trois preuves indépendantes qui
concordaient. La leçon vaut au-delà : **une commande muette n'est pas une
commande réussie**, et l'état se lit, il ne se déduit pas de l'absence
d'erreur.

#### La fenêtre n'a PAS bougé — les attendus tiennent au bit

`as_of` reste **2026-08-21**, identique à la Phase 0 : le merge est tombé un
dimanche soir à New York, aucune séance ne s'était close entre la mesure et la
vérification. **Aucun recalcul n'était donc nécessaire**, et les huit chiffres
du §2 se comparent tels quels.

```
ligne      native   attendu        eur   attendu   nat/eur seances  perdues
RIO       29.1582   29.1582    28.5893   28.5893     1254/1242           12
AIXA      52.0101   52.0101    52.0101   52.0101     1274/1274            0
EOG       32.7174   32.7174    33.4700   33.4700     1254/1242           12
TMDX      71.8220   71.8220    72.9982   72.9982     1254/1242           12

les huit chiffres au bit : True
AIXA native == eur       : True   ecart 0.0
```

Le contrôle AIXA sort à **`0.0` exact**, comme en Phase 0 et comme dans les
tests. Les 12 séances perdues par ligne USD sont là, la ligne XETRA n'en perd
aucune : le coût a bien changé de côté.

`account_currency: "EUR"` et `garch_measured_in: "USD"` sont servis, la dette
est donc lisible dans le payload et pas seulement dans ce document.

#### Le bloc euro, sur les 4 lignes réelles

```
USD : 33.0582 %   1237 seances   2021-08-24 -> 2026-08-21
EUR : 33.2776 %   1237 seances   2021-08-24 -> 2026-08-21
ecart : +0.2195 point   (attendu +0,2195)
```

Écarts-types quotidiens par ligne, servis dans les **deux** blocs — c'est ce
qui rend chaque chiffre de tête recalculable à la main sans la vue par ligne
écartée au §7.1 :

| ligne | USD | EUR |
|---|---|---|
| RIO | 1,847350 | 1,804329 |
| AIXA | 3,386070 | 3,302071 |
| EOG | 2,071705 | 2,111614 |
| TMDX | 4,492232 | 4,604419 |

Poids **identiques** dans les deux bases — les quatre lignes partagent leur
dernière séance, donc un fixing unique (cf. §7.4 pour le cas qui le rompt).

#### La corrélation change de SIGNE, et c'est la preuve du bloc

| paire | USD | EUR | écart |
|---|---|---|---|
| RIO/AIXA | +0,222029 | +0,170536 | −0,051493 |
| RIO/EOG | +0,319208 | +0,324415 | +0,005208 |
| RIO/TMDX | +0,096384 | +0,093263 | −0,003121 |
| **AIXA/EOG** | **+0,003938** | **−0,024247** | **−0,028185** |
| AIXA/TMDX | +0,131270 | +0,111894 | −0,019377 |
| EOG/TMDX | +0,102218 | +0,108816 | +0,006598 |

**AIXA/EOG s'inverse en production**, comme sur les fixtures (+0,0038 →
−0,0248, à quatre décimales près les mêmes valeurs). Aucun facteur d'échelle ne
change un signe : c'est ce qui justifie un second bloc de covariance plutôt
qu'un coefficient appliqué au premier.

#### Contrôle négatif — 175 champs, UN diffère

Payload d'avant capturé en production **avant le merge** (`v4`,
`computed_at 2026-08-23T21:02:47Z`), payload d'après capturé après (`v5`,
`22:43:34Z`), **même `as_of`** — donc comparables.

```
champs feuilles avant : 176   apres : 278
champs communs compares (hors computed_at) : 175
champs communs qui DIFFERENT : 1
  shape_version   'v4' -> 'v5'
champs DISPARUS : aucun
champs AJOUTES : 102

  dont bloc garch      : 56 champs, 0 different
  dont bloc portfolio  : 40 champs, 0 different
```

**Zéro** sur les 56 champs du GARCH, **zéro** sur les 40 du bloc dollar. Les
valeurs servies sont celles de la Phase 0 : RIO α+β = 0,95506 pour une
volatilité H+1 de 32,0085 %, AIXA 0,98962 / 63,8754 %, EOG 0,99075 / 34,8546 %,
TMDX 0,63429 / 71,4461 %.

#### `portfolio_transactions` — 26 lignes, et deux changements hors périmètre

26 lignes servies, quatre positions ouvertes aux **quantités exactes** de la
Phase 0 (RIO 0,54168507 · AIXA 1,00136051 · EOG 0,37901706 · TMDX 0,9975679),
aucune ligne dégradée. C'est ce qui autorise la comparaison au bit : le
`positions_fingerprint` ne dépend que de (ticker, devise, quantité).

Deux modifications faites entre-temps par Daoudi, sans effet sur cette
vérification et notées pour la traçabilité :

- **#19 et #20 portent désormais leur `isin`** (`CA92919F1036`,
  `US26875P1012`) et leur `notes` est revenu à `null` — la dette ouverte au
  chantier précédent est refermée, la case ISIN du formulaire `DIVIDEND`
  (front #45) a servi.
- **#23 a changé de date**, du 2026-06-07 au 2026-05-07, avec son taux de
  change re-résolu en conséquence.

Ni l'un ni l'autre ne touche une quantité ni une devise de position : le
fingerprint est inchangé, donc les mesures aussi. Un versement n'entre de toute
façon pas dans `/risk`.

#### Ce que cette vérification NE prouve pas

Que le front affiche la bonne volatilité. Il consomme toujours le bloc dollar :
l'écran montre encore AIXA à **53,34 %** au lieu de 52,01 %. La dette du §7.7
reste entière, et c'est le seul point ouvert que laisse cette PR.

**#77 est vérifiée. PR 20 close.**
