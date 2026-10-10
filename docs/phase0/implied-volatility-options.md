# Phase 0 — volatilité implicite et chaîne d'options

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
> **mesures** du lot. La décision qu'elles justifient est dans
> `docs/implied-volatility-options.md`.

**Mesuré le 2026-10-10**, yfinance **0.2.66**, branche
`feat/implied-vol-option-chain` sur `main` = `22404b7`.
Sonde rejouable : `python -m scripts.measure_option_chain all --out <fichier>
[--json <fichier>]` — **lecture seule**, deux sous-mesures (`source`, `order`).
Fixtures figées par `python -m scripts.extract_option_chain_fixtures`.

**C'était la seule case du lot avec une SOURCE NEUVE** :
`grep -rn "option_chain\|implied_vol" app/services/*.py` rendait zéro avant ce
chantier. Rien n'était connu de ce que la source sert réellement, d'où une
Phase 0 complète avant la première ligne de code servi — et quatre résultats
qui contredisent le cadrage initial (§9).

---

## 0. Panel, et ce que chaque ligne mesure

14 cotations, **aucun tirage**.

| cotation | ce qu'elle mesure |
|---|---|
| `RIO`, `AIXA`, `EOG`, `TMDX`, `AIXA.DE`, `TTAN` | les 6 lignes du portefeuille, **telles qu'elles sont STOCKÉES** — `AIXA` est gardé exprès, c'est le ticker que le front enverra |
| `AAPL` | témoin **POSITIF** : le marché d'options le plus liquide |
| `RIO.L`, `PETR4.SA`, `6758.T`, `ISDW.L`, `VUSA.L`, `SAP` | hors US, dont deux ETF et un **ADR** (`SAP`, qui cote à New York et passe la regex US du dépôt) |
| `ZZZZ` | témoin **NÉGATIF** : un symbole qui n'existe pas |

Le témoin négatif est la moitié décisive du panel : sans lui, rien ne distingue
une cotation sans options d'un symbole inventé (§3).

---

## 1. La forme réelle de la réponse — le brief se trompait de signature

`Ticker.option_chain(date)` **ne rend PAS un couple `(calls, puts)`**. Il rend
un `namedtuple` de **TROIS** champs :

```
<class 'yfinance.ticker.Options'>  _fields = ('calls', 'puts', 'underlying')
```

`calls, puts = ticker.option_chain(date)` lève
`ValueError: too many values to unpack (expected 2)`. Le troisième champ est
celui sans lequel rien de ce lot ne tient : `underlying` porte le bloc `quote`
de Yahoo — **cours, devise, place, fuseau** — dans la **MÊME réponse** que la
chaîne.

Les 14 colonnes servies par chaque chaîne, mesurées :

```
contractSymbol, lastTradeDate, strike, lastPrice, bid, ask, change,
percentChange, volume, openInterest, impliedVolatility, inTheMoney,
contractSize, currency
```

`lastTradeDate` est un `datetime64[s, UTC]`, `openInterest` un `int64`,
`volume` un `float64` (donc `NaN` possible), `impliedVolatility` un `float64`.
**Aucun grec**, aucun delta, aucune date de règlement.

---

## 2. Échéances et profondeur, par symbole

| symbole | classe | clés `quote` | échéances | strikes (tous) | `IV == 0.0` | âge max (j) |
|---|---|---|---|---|---|---|
| `RIO` | `options_served` | 90 | 10 | 407 | **0 / 407** | 303,8 |
| `AIXA` | `symbol_unknown` | **0** | 0 | 0 | — | — |
| `EOG` | `options_served` | 90 | 15 | 593 | **0 / 593** | 553,9 |
| `TMDX` | `options_served` | 88 | 11 | 466 | **0 / 466** | **689,9** |
| `AIXA.DE` | `known_without_listed_options` | 84 | **0** | 0 | — | — |
| `TTAN` | `options_served` | 88 | 6 | 210 | **0 / 210** | 381,8 |
| `AAPL` | `options_served` | 90 | **21** | **2 573** | **0 / 2 573** | 645,0 |
| `RIO.L` | `known_without_listed_options` | 84 | **0** | 0 | — | — |
| `PETR4.SA` | `known_without_listed_options` | 83 | **0** | 0 | — | — |
| `6758.T` | `known_without_listed_options` | 84 | **0** | 0 | — | — |
| `ISDW.L` | `known_without_listed_options` | 69 | **0** | 0 | — | — |
| `VUSA.L` | `known_without_listed_options` | 62 | **0** | 0 | — | — |
| `SAP` | `options_served` | 90 | 15 | 658 | **0 / 658** | 507,8 |
| `ZZZZ` | `symbol_unknown` | **0** | 0 | 0 | — | — |

**Total du panel : 4 907 lignes de contrats sur 78 chaînes.**

**Le calendrier d'échéances n'est PAS régulier**, et c'est une information en
soi. Sur AAPL (21 échéances), les écarts entre échéances consécutives
mesurés : `2, 2, 7, 7, 7, 7, 7, 28, 28, 35, 28, 28, 62, 92, 91, 35, 56, 91,
182, 35` jours — hebdomadaire sur le premier mois, mensuel ensuite, trimestriel
puis annuel au-delà d'un an. Sur `RIO`, les 10 échéances couvrent 5,4 à **831,4
jours** avec des écarts allant jusqu'à **364 jours**. Un « trou » n'en est pas
un : c'est la structure du marché.

**La couverture en strikes autour du cours est large et irrégulière** : de
`53 % → 169 %` du cours (RIO, échéance la plus proche) à `1 % → 178 %` (AAPL,
échéances longues — strike 5 $ pour un cours de 336,64 $).

### Latence

| | mesure |
|---|---|
| première lecture (sans date) sur AAPL | **0,239 s** |
| lectures datées suivantes, médiane AAPL | **0,077 s** (max 0,082 s) |
| lectures datées, médiane EOG | 0,058 s (max 0,124 s) |
| cotation sans options (`RIO.L`) ou inconnue (`ZZZZ`) | 0,037 à 0,043 s |

Les 21 échéances d'AAPL coûtent donc ~**1,9 s** à froid — loin des 20 s du
front. C'est ce qui a permis de **ne pas borner agressivement** le nombre
d'échéances mesurées (plafond retenu : 24).

---

## 3. LES DEUX VIDES — et le piège #1 du dépôt se reproduit en 0.2.66

C'est le résultat le plus important de cette Phase 0.

**Une cotation CONNUE sans options listées et un symbole qui N'EXISTE PAS
servent exactement la même chose, et aucun des deux ne lève.**

| | `Ticker.options` | `option_chain()` sans date | `option_chain('2026-10-16')` |
|---|---|---|---|
| `RIO.L`, `AIXA.DE`, `PETR4.SA`, `6758.T`, `ISDW.L`, `VUSA.L` | `()` | **trois champs `None`** | `ValueError: Expiration … Available expirations are: []` |
| `ZZZZ`, `AIXA` | `()` | **trois champs `None`** | `ValueError: Expiration … Available expirations are: []` |

Le message d'erreur lui-même est identique au caractère près.

C'est **exactement** le défaut pour lequel la bascule yfinance 1.x a été
REFUSÉE le 2026-10-04 (« un symbole inconnu NE LÈVE PLUS, nos routes rendraient
200 avec un payload creux ») — et il est **déjà là en 0.2.66**, sur cette
famille, sans aucune bascule. Un code qui déciderait sur `options` seul
servirait « ce titre n'a pas de volatilité implicite » pour un symbole inventé.

### Le discriminateur existe, et il est dans la MÊME lecture

Mesuré sur la route brute `query2.finance.yahoo.com/v7/finance/options/{sym}` —
qui répond **HTTP 200 dans tous les cas**, sans jamais de 404 :

| symbole | HTTP | `optionChain.result` | `result[0].quote` | `expirationDates` |
|---|---|---|---|---|
| `AAPL` | 200 | **1 élément** | présent | 21 |
| `SAP` | 200 | 1 élément | présent | 15 |
| `RIO.L`, `AIXA.DE`, `VUSA.L`, `6758.T` | 200 | **1 élément** | **présent** | **0** |
| `ZZZZ` | 200 | **liste VIDE** | **absent** | — |

`optionChain.result == []` ⟺ Yahoo ne connaît pas le symbole. `result[0]` avec
un `quote` et zéro échéance ⟺ cotation connue sans options listées.

Du côté de yfinance, `_download_options` ne renseigne `Ticker._underlying` que
lorsque `result` est non vide. **L'attribut privé est donc le discriminateur**,
et il se lit sans aucun appel de plus :

| symbole | clés de `_underlying` | `regularMarketPrice` |
|---|---|---|
| `ZZZZ`, `AIXA` | **0** | — |
| `VUSA.L` | 62 | servi |
| `ISDW.L` | 69 | servi |
| `PETR4.SA` | 83 | servi |
| `RIO.L`, `AIXA.DE`, `6758.T` | 84 | servi (RIO.L : 7 126,0 GBp) |
| `AAPL`, `SAP`, `RIO`, `EOG` | 88 à 90 | servi |

`Ticker.options` **efface** cette différence : il réduit les deux cas au même
tuple vide. C'est pourquoi la lecture du dépôt ne passe pas par lui seul.

### Et « hors US » n'est pas le bon critère : c'est la PLACE

`SAP` sert **15 échéances et 658 lignes** sur sa cotation de New York, quand
`SAP.DE` n'en sert aucune. Dire « ce titre n'a pas de volatilité implicite »
serait donc faux pour l'émetteur ; seule la cotation est en cause.

Et `AIXA` — le ticker tel que `transactions.ticker` le stocke — est
**INCONNU de Yahoo** (0 clé). Sans `resolve_quote_ticker`, une ligne réellement
détenue sortirait en **404**.

---

## 4. LA SENTINELLE — `0.0` n'existe pas, et ce n'est pas rassurant

Le cadrage de ce chantier posait la question « combien de lignes portent
`impliedVolatility == 0.0` ? » comme LE point. La réponse mesurée est **zéro**.

| | mesure sur 4 907 lignes |
|---|---|
| `impliedVolatility == 0.0` | **0 ligne (0 / 4 907)** |
| `impliedVolatility` absent ou `NaN` | **0 ligne** |
| `impliedVolatility < 0.01` | **288 lignes, soit 5,87 %** |
| valeurs distinctes sous 0,01 | **UNE SEULE : `1.0000000000000003e-05`** |
| lignes dans l'intervalle ouvert `]1e-05 ; 1e-02[` | **0** |

**Les 288 occurrences sont le MÊME flottant, au dernier bit.** Une volatilité
réellement calculée ne retombe pas 288 fois sur les dix-sept chiffres du même
nombre : c'est un **plancher de solveur**, donc une **ABSENCE**.

### La cause est mesurée, pas supposée

| caractéristique des 288 sentinelles | taux |
|---|---|
| **`inTheMoney`** | **288 / 288 — 100,0 %** |
| `openInterest == 0` | 196 / 288 — 68,1 % |
| `ask == 0` ou absent | 185 / 288 — 64,2 % |
| `bid == 0` ou absent | 182 / 288 — 63,2 % |
| `volume` nul ou absent | 48 / 288 — 16,7 % |

**Un seul critère est à 100 %.** La source ne sait pas inverser une option
**dans la monnaie** dont la cotation est sous sa valeur intrinsèque. Exemple
mesuré, première ligne de la chaîne RIO du 2026-10-16 : strike 60 pour un cours
de ~95, `bid` 30,8, **`ask` 0,0**, `lastPrice` 36,54, `volume` `NaN`,
`openInterest` 0, dernier échange le **2026-08-17** — soit 54 jours.

Le `bid` à zéro, lui, est un marqueur d'absence beaucoup plus large et beaucoup
moins discriminant : **957 lignes sur 4 907 (19,50 %)** portent un `bid` nul ou
absent, et **294 (5,99 %)** un `ask` nul ou absent.

### Conséquence pour la décision

La garde ne peut pas porter sur une égalité de flottant : le dernier bit de
`1.0000000000000003e-05` est un détail d'implémentation du solveur de Yahoo, et
une égalité exacte redeviendrait fausse **en silence** le jour où il change. Le
plafond retenu est **`1e-4`**, soit 0,01 % de volatilité annualisée — aucune
option listée ne porte réellement un tel chiffre, et aucune ligne du panel ne
tombe dans l'intervalle entre les deux.

---

## 5. L'ÂGE — le vrai défaut de cette source

`lastTradeDate` date le **dernier échange du contrat**, pas la lecture.

| symbole | lignes | `bid` 0/absent | `ask` 0/absent | `volume` 0/absent | `OI == 0` | âge > 7 j | âge > 30 j | âge max |
|---|---|---|---|---|---|---|---|---|
| `RIO` | 407 | 25,8 % | 11,5 % | 5,7 % | 13,8 % | **59,0 %** | 29,5 % | 303,8 j |
| `EOG` | 593 | 23,1 % | 11,5 % | 11,5 % | 13,3 % | **60,9 %** | 30,4 % | 553,9 j |
| `TMDX` | 466 | 30,3 % | 9,0 % | 8,4 % | 11,8 % | **54,3 %** | 24,2 % | **689,9 j** |
| `TTAN` | 210 | 17,1 % | 1,9 % | 5,2 % | 5,2 % | 41,9 % | 14,3 % | 381,8 j |
| `AAPL` | 2 573 | 15,0 % | 2,4 % | 3,5 % | 6,0 % | 29,5 % | 8,7 % | 645,0 j |
| `SAP` | 658 | 23,1 % | 10,9 % | 12,2 % | 13,7 % | **67,8 %** | **37,5 %** | 507,8 j |
| **TOTAL** | **4 907** | **19,50 %** | **5,99 %** | **6,34 %** | **9,07 %** | **43,73 %** | **18,61 %** | **689,9 j** |

**43,73 % des lignes n'ont pas traité depuis plus de 7 jours ; 18,61 % depuis
plus de 30.** Une IV lue sur un strike qui n'a pas traité depuis 690 jours est
un prix périmé servi comme une mesure du présent, et **rien dans la ligne ne le
signale** — même classe de défaut que le facteur 100 des cotations en pence : un
chiffre plausible, dans le bon ordre de grandeur.

### Mais la fraîcheur se CONCENTRE au centre, et c'est ce qui rend quelque chose servable

Le taux global mélange des ailes mortes et un centre vivant. Mesuré séparément :

**Le point à la monnaie** — 77 points ATM mesurés (un par échéance servie) :

| | mesure |
|---|---|
| âge ≤ 1 jour | **41 / 77 — 53,25 %** |
| âge ≤ 3 jours | 51 / 77 — 66,23 % |
| âge > 7 jours | **19 / 77 — 24,68 %** |
| médiane | **0,98 jour** |
| maximum | **43,81 jours** (SAP, échéance 2028-06-16) |

Sur AAPL, **les 21 points ATM ont tous moins d'un jour** (0,77 à 0,99). Sur
SAP, la dispersion va de 0,79 à 43,81 jours.

**La bande 80-120 % du cours** :

| symbole | lignes dans la bande | âge > 7 j | âge > 30 j | âge max |
|---|---|---|---|---|
| `RIO` | 174 / 407 (42,8 %) | 36,2 % | 9,8 % | 79,8 j |
| `EOG` | 336 / 593 (56,7 %) | 41,7 % | 11,0 % | 226,9 j |
| `TMDX` | 174 / 466 (37,3 %) | 31,0 % | 2,9 % | 53,9 j |
| `TTAN` | 67 / 210 (31,9 %) | 17,9 % | 3,0 % | 31,0 j |
| `AAPL` | 934 / 2 573 (36,3 %) | **6,2 %** | **0,1 %** | 71,0 j |
| `SAP` | 268 / 658 (40,7 %) | 47,8 % | 16,0 % | 136,0 j |
| **TOTAL** | **1 953** | **23,30 %** | **5,38 %** | 226,9 j |

**23,30 % contre 43,73 %** : la bande divise presque par deux le taux de lignes
périmées. C'est la mesure qui justifie de borner le skew à cette bande plutôt
que de servir la chaîne entière.

---

## 6. La structure par terme de l'IV à la monnaie (calls)

Servie telle quelle, **sans aucune lecture**. Les chiffres sont des fractions.

| symbole | structure par terme ATM, de l'échéance la plus proche à la plus lointaine |
|---|---|
| `AAPL` | 0,1541 (2 j) · 0,2168 · 0,2345 · 0,2380 · 0,2522 · 0,2860 · 0,2811 · 0,2721 · 0,2714 · 0,2748 · 0,2849 · 0,2937 · 0,3063 · 0,3126 · 0,3318 · 0,3377 · 0,3357 · 0,3462 · 0,3517 · 0,3620 · 0,3675 (831 j) |
| `RIO` | 0,3257 · 0,3123 · 0,3204 · 0,3270 · 0,3992 · 0,3796 · 0,3390 · 0,3728 · 0,3663 · 0,3546 |
| `EOG` | 0,3262 · 0,3301 · 0,3190 · 0,3496 · **aucune** · 0,3412 · 0,3339 · 0,3279 · 0,3322 · 0,3614 · 0,3602 · 0,3685 · 0,3569 · 0,3542 · 0,3548 |
| `TMDX` | 0,5527 · 0,5784 · 0,7803 · 0,8997 · 0,8341 · 0,7955 · 0,7046 · 0,6609 · 0,6975 · 0,6986 · 0,7091 |
| `TTAN` | 0,5859 · 0,5383 · 0,6360 · 0,6586 · 0,6797 · 0,6729 |
| `SAP` | 0,3462 · 0,5309 · 0,5698 · 0,4893 · 0,4782 · 0,4376 · 0,4181 · 0,4109 · 0,4321 · 0,4284 · 0,4270 · 0,4457 · 0,4414 · 0,4517 · 0,4546 |

Deux observations qui comptent pour la décision, et **aucune des deux n'est une
lecture de marché** :

1. **L'échéance la plus proche n'est pas représentative.** AAPL à 2 jours sort
   à 0,1541 quand l'échéance suivante (4 jours) donne 0,2168. L'écart est réel
   et il est servi avec `days_to_expiry`, pour que la durée résiduelle soit
   lisible — mais la jambe de la confrontation reste **l'échéance la plus
   proche, sans autre critère** : choisir « la plus liquide » ou « celle à 30
   jours » serait un arbitrage financier que ce chantier ne prend pas.
2. **Une échéance peut n'avoir AUCUN point ATM.** `EOG` 2026-11-13 ne sert que
   **0 call et 2 puts** : il n'y a pas de strike call à servir. Le point sort
   avec `call_at_the_money: null` et la jambe put vivante.

### Le skew dans la bande, première échéance de chaque symbole

| symbole | échéance | IV min → max | points |
|---|---|---|---|
| `AAPL` | 2026-10-12 | 0,1541 → 1,4590 | 65 |
| `RIO` | 2026-10-16 | **1e-05** → 0,9902 | 24 |
| `EOG` | 2026-10-16 | **1e-05** → 2,2761 | 50 |
| `TMDX` | 2026-10-16 | 0,5054 → 1,2354 | 32 |
| `TTAN` | 2026-10-16 | 0,5410 → 1,1240 | 12 |
| `SAP` | 2026-10-16 | 0,3258 → 0,8980 | 40 |

**C'est ici que la sentinelle a été découverte** : le minimum brut de RIO et
d'EOG dans la bande vaut `1e-05`, c'est-à-dire la sentinelle, **à l'intérieur
même du périmètre qu'on voulait servir**. Sans le refus du §4, la courbe de
skew de RIO aurait commencé à 0,001 % de volatilité implicite.

---

## 7. La MALADIE ORDRE-DÉPENDANTE — mesurée, et absente

Le dépôt a payé `funds_data.description` le 2026-10-04 : il **lève** au premier
accès et **rend** à un accès ultérieur, donc un `try/except` avec réessai aurait
affiché le descriptif de Microsoft dans un panneau d'ETF, par intermittence.

Trois ordres, `AAPL`, échéance `2026-10-14`, empreintes `repr` de chaque
flottant :

| ordre | lignes calls | empreinte IV | empreinte strikes | cours |
|---|---|---|---|---|
| A — chaîne datée **directement** | 33 | identique | identique | 336,64 |
| B — `options` **puis** chaîne datée | 33 | identique | identique | 336,64 |
| C — chaîne **sans date** puis datée | 33 | identique | identique | 336,64 |

**Verdict : aucune dépendance à l'ordre.** Et le vide est stable au second
accès :

| symbole | 1er appel | 2e appel | `options` après |
|---|---|---|---|
| `RIO.L` | trois `None` | trois `None` | `[]` |
| `AIXA.DE` | trois `None` | trois `None` | `[]` |
| `ZZZZ` | trois `None` | trois `None` | `[]` |

La parade du dépôt est **quand même appliquée** : le cours de référence est lu
dans le bloc `underlying` de la réponse qui porte la chaîne, jamais dans un
`.info` séparé. **La sonde et la donnée sont la MÊME lecture**, donc le cours et
les strikes auxquels on le compare ne peuvent pas venir de deux instants —
quelle que soit l'évolution future de la lib.

---

## 8. La confrontation à `/volatility` — deux unités, et c'est un piège connu

| | mesure |
|---|---|
| unité de `impliedVolatility` chez la source | **FRACTION** (0,2345) |
| unité de `garch.volatility.annualized_pct` de `/volatility` | **POURCENTAGE** (23,45) |

C'est trait pour trait le défaut du ratio de frais d'ISDW (`0.006` contre
`0.6`) et celui du facteur 100 des cotations en pence : deux fois le même nombre
dans deux unités. Une soustraction directe rendrait un chiffre **plausible et
faux d'un facteur 100**. Les deux jambes sont donc servies en pourcentage sous
une **constante d'unité partagée**, et un test épingle l'égalité des deux
étiquettes.

### Profondeur d'historique du panel — la jambe modèle manque sur une ligne du portefeuille

`min_sessions_garch = 1000`.

| symbole | séances exploitables (5 ans) | jambe GARCH |
|---|---|---|
| `AAPL`, `RIO`, `EOG`, `TMDX`, `SAP` | 1 255 | servie |
| `TTAN` | **457** | **refusée**, `insufficient_history_for_garch` |

Vérifié bout en bout sur la route : `TTAN` sert 6 échéances et 210 contrats, et
sa jambe modèle sort à `null` avec sa raison. Symétriquement, `AIXA` et `RIO.L`
servent leur GARCH (**57,07 %** et **23,14 %** annualisés) alors qu'elles ne
portent aucune option. **Un refus d'une moitié n'effacera jamais l'autre.**

Exemple complet mesuré sur `AAPL` : jambe implicite **15,41 %** (échéance la
plus proche, 2 jours, dernier échange 0,78 jour), jambe modèle **22,16 %**,
écart **−6,76 points**, `comparable: false`, `mismatches: ["horizon_mismatch"]`.
Aucune lecture n'accompagne cet écart.

---

## 9. CE QUI A CONTREDIT LE CADRAGE DE CE CHANTIER

Quatre points, tous mesurés, et c'est pour cela que la Phase 0 précédait le code.

1. **« COMBIEN de lignes portent `impliedVolatility == 0.0` ? — c'est LE
   point »** → **ZÉRO ligne sur 4 907.** La sentinelle n'est pas zéro, elle vaut
   `1.0000000000000003e-05` et apparaît 288 fois (5,87 %). Un lot écrit contre
   le zéro aurait vérifié la mauvaise valeur et laissé passer les 288. Ce qui
   survit du cadrage, et qui était juste, c'est le **raisonnement** : une valeur
   sentinelle n'est pas une mesure. Seul le nombre était faux.
2. **« `option_chain(date)` → `(calls, puts)` »** → il rend **trois** champs,
   et le troisième (`underlying`) est celui sans lequel ni la moneyness, ni le
   discriminateur du §3 n'existent.
3. **« Mesure si `options` / `option_chain` a la même maladie
   [ordre-dépendante] »** → **non**, sur trois ordres et sur le second accès au
   vide. Le piège #2 ne se reproduit pas ici. Le piège #1, lui, se reproduit —
   et **en 0.2.66**, pas seulement dans la 1.7.0 refusée.
4. **« le comportement HORS US : sert-elle un tuple VIDE, ou lève-t-elle ? »**
   → elle sert un tuple vide, **6 cotations sur 6**, et c'est le même vide
   qu'un symbole inconnu. Mais le critère n'est pas « hors US » : c'est la
   **place**. `SAP` sert 15 échéances sur sa cotation américaine ; le même
   émetteur n'en sert aucune sur `SAP.DE`.

Un cinquième écart, plus discret : le panel du cadrage comptait `AIXA.DE` deux
fois (dans les lignes du portefeuille et dans la liste hors US) et ne prévoyait
pas que **`AIXA` seul est inconnu de Yahoo**. C'est ce qui a imposé
`resolve_quote_ticker` avant toute lecture.

---

## 10. Ce qui reste ouvert

- **Cboe n'a pas été mesuré.** Le cadrage l'offrait en alternative
  (« yfinance `option_chain` · Cboe ») ; elle n'a pas été sondée, donc elle
  n'est pas écartée — elle est **non mesurée**, et la différence compte. La
  question qu'elle trancherait est précisément celle que yfinance laisse
  ouverte : une source qui daterait ses IV, ou qui distinguerait l'absence du
  plancher de solveur, supprimerait les deux refus centraux de ce lot.
- **Les cotations hors US n'ont pas été sondées pour une place d'options
  locale** (Eurex pour AIXA.DE, LIFFE pour RIO.L). Yahoo n'en sert pas ; rien
  ne dit qu'elles n'existent pas.
- **Aucune mesure de stabilité intra-séance.** Le TTL de 15 minutes est
  justifié par la nature du payload (des prix), pas par une mesure de la
  vitesse à laquelle une IV ATM bouge en séance. C'est le chiffre qu'il
  faudrait pour le resserrer ou le desserrer sur autre chose qu'un
  raisonnement.
- **Le taux de sentinelles varie par symbole** (AAPL 3,65 % sur ses 2 573
  lignes contre 5,87 % sur le panel) et aucune hypothèse n'explique l'écart.
  Le payload sert le taux par chaîne et par réponse ; il n'est pas modélisé.
