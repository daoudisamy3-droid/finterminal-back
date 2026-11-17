# Phase 0 de R32 — servir les indicateurs techniques : ce que le front calcule, et ce qu'il calcule faux

Feuille : « Indicateurs techniques servis par l'API (aujourd'hui calculés dans
le front) », Fiche ticker › Prix & Graphique, P3, calcul interne. Motif de la
feuille : « L'agent MCP ne voit ni RSI, ni MACD, ni moyennes mobiles. »
Rejouable par `python -m scripts.measure_indicateurs_techniques`.

**Ce document est d'abord un protocole.** Les §0 à §4 sont commités et poussés
avant la moindre lecture d'un cours ; les résultats vont au §5, la décision au §6.

## 0. La question

Le front calcule sept séries dans `src/utils/technicalIndicators.js` et les
affiche dans `PricesChart.jsx` et `TechnicalStats.jsx` : moyennes simples 50
et 200, bandes de Bollinger (20, 2), RSI 14, MACD (12, 26, 9) et ATR 14. Il les
calcule **sur la fenêtre affichée** : `PricesChart` filtre la série `1day`
servie (`period=max`) sur 1M, 3M, 1A, 5A ou MAX **avant** d'appeler les
fonctions. Trois questions, chacune avec son critère :

1. la valeur affichée pour une même séance change-t-elle avec la fenêtre
   choisie (C1) ? Lu dans le code : la moyenne 200 ne peut rien afficher sur
   3M ; le MACD part du premier cours de la fenêtre ;
2. les formules du front s'écartent-elles des définitions publiées (C3) ? Lu
   dans le code : RSI à 99,01 au lieu de 100 quand la perte moyenne est nulle ;
   EMA amorcée sur le premier cours au lieu d'une moyenne simple ;
3. la série servie est un **rendement total** (`adjustment_rule` :
   `source_adj_close`) : une moyenne 200 y est abaissée par les dividendes
   alors que la dernière clôture ne l'est pas (C4).

## 1. Le panel et la lecture

Six cotations, celles de R31 : **RIO, AIXA.DE, EOG, NVO, CRWD, TTAN**. Pour
chacune, `ticker_ohlcv(symbol, period="3y", timeframe="1day")` (le plafond MCP
interdit `max` au quotidien : 3 ans est la plus longue profondeur qui passe) et
`ticker_dividends_splits(symbol)`, lus par le MCP FinTerminal de production à
une date unique écrite au §5, figés dans `docs/phase0/indicateurs-techniques-gel.json`.
La bougie nommée en cours par `partial_candles.last` est **retirée** avant tout
calcul, et c'est écrit au §5.

**La référence de C1 est la série de 3 ans**, pas `max` : le §5 dit, par C2,
si 3 ans suffisent à ce qu'elle ne dépende plus de sa propre profondeur.

## 2. Les définitions de référence — fixées avant la lecture

Transcrites de StockCharts ChartSchool, passages déposés dans
`docs/sources/stockcharts-chartschool-indicateurs-2026-11-17.md` :

| Indicateur | Référence |
|---|---|
| SMA n | moyenne arithmétique des n dernières clôtures |
| EMA n | multiplicateur 2/(n+1) ; **amorce = moyenne simple des n premières valeurs** |
| MACD | EMA 12 − EMA 26 des clôtures ; signal = EMA 9 de la ligne MACD (amorcée sur ses 9 premières valeurs) ; histogramme = ligne − signal |
| Bollinger | SMA 20 ± 2 écarts-types sur 20 séances ; **population (÷ n)**, comme le front — la source ne tranche pas, c'est nommé |
| RSI 14 | première moyenne = moyenne simple des 14 premières variations, puis lissage de Wilder (×13 + courant) / 14 ; **RSI = 100 quand la perte moyenne est nulle** |
| ATR 14 | vrai range = max(H−L, \|H−C₋₁\|, \|L−C₋₁\|) ; premier ATR = moyenne simple des 14 premiers, puis (×13 + courant) / 14 |

Les algorithmes du front sont portés **à l'identique** en Python dans le script
(mêmes amorces, mêmes bornes, même filtre de fenêtre), sous le nom `front_*`.

## 3. Les critères — fixés avant la lecture

Indicateurs comparés, à la **dernière séance complète** : SMA 50, SMA 200,
Bollinger haute et basse, RSI 14, MACD ligne, signal et histogramme, ATR 14 —
neuf valeurs par titre. Écart *significatif* : plus de **1 point** de RSI ;
plus de **1 %** relatif pour SMA, Bollinger et ATR ; plus de **0,1 % de la
clôture** pour les trois composantes du MACD (elles passent par zéro, un écart
relatif n'y a pas de sens). Une valeur absente d'un côté et présente de
l'autre est un écart significatif.

- **C1 — dépendance à la fenêtre.** Pour chaque titre, chaque indicateur et
  chaque fenêtre du front 1M, 3M, 1A (filtre calendaire du front, compté depuis
  la date de la dernière séance), l'algorithme du front sur la fenêtre contre
  l'algorithme du front sur 3 ans. C1 **constate le défaut** si au moins
  **4 titres sur 6** portent un écart significatif sur au moins une fenêtre.
- **C2 — profondeur de la référence.** L'algorithme de référence (§2) sur les
  deux dernières années contre le même sur 3 ans. C2 passe si **aucun** écart
  significatif sur les 54 valeurs : 3 ans ne dépendent plus de leur profondeur,
  et le back peut calculer sur la série qu'il lit déjà.
- **C3 — écart de formule.** Algorithme du front contre référence, tous deux
  sur 3 ans. Compté par indicateur, sur le panel ; pas un critère d'échec : un
  écart significatif oblige R32-1 à servir la référence et à NOMMER l'écart
  dans la description de l'outil. Le RSI à perte nulle se teste en plus sur une
  série synthétique (14 hausses), pas sur le panel.
- **C4 — rendement total contre prix.** La clôture de prix est reconstruite de
  la série servie et des dividendes servis : en remontant le temps depuis la
  dernière séance (facteur 1), au passage d'une date de détachement *d* de
  montant *D*, `prix(d−1) = ajusté(d−1) / F + D`, puis
  `F ← ajusté(d−1) / prix(d−1)`. Comparés à la dernière séance : SMA 50, SMA 200
  et Bollinger sur l'une et l'autre série, et le **côté** de la dernière clôture
  par rapport à la SMA 200 (au-dessus ou au-dessous). Pas un critère d'échec :
  un écart significatif sur au moins **2 titres** oblige R32-1 à nommer la base
  servie (`close_basis`) ; un côté qui change sur un titre est écrit au §5.
- **C5 — poids.** Au format servi (JSON compact, quatre décimales) : le bloc
  des neuf dernières valeurs, et les neuf séries sur **252 séances**, par titre.
  C5 passe si les séries d'un an tiennent sous **102 400 octets** (la moitié du
  plafond MCP) sur chaque titre.

## 4. La décision, écrite d'avance

- **A** — C1 constate le défaut et C2 passe : R32-1 sert une route
  `/ticker/{s}/technicals` et un outil `ticker_technicals`, calculés par le
  back sur la série `1day` qu'il lit déjà (`max`), aux définitions du §2, avec
  `null` nommé quand l'historique manque (moins de 200 séances pour la SMA 200) ;
  la forme (dernières valeurs seules, ou séries) suit C5. R32-2 fait lire ces
  valeurs au front au lieu de les calculer sur la fenêtre.
- **B** — C1 ne constate pas le défaut et C2 passe : comme A pour la route et
  l'outil (le motif de la feuille est l'agent MCP) ; R32-2 se réduit aux écarts
  de formule de C3, s'il y en a.
- **C** — C2 tombe : 3 ans dépendent encore de leur profondeur. R32-1 mesure
  d'abord la profondeur à lire (au-delà de 3 ans, seul le back la voit, le MCP
  non) avant toute route.

## 5. Résultats — lus le 2026-11-17 à 06:46 UTC

Six appels `ticker_ohlcv(period="3y")`, tous `200`, `source: yfinance`,
`adjustment_rule.default: source_adj_close` ; 87 509 à 142 203 caractères
(arrivés en fichier). Six appels `ticker_dividends_splits`, recopiés dans
`DIVIDENDS_TOOL` : **les dividendes de la fenêtre sont identiques, titre par
titre, à la colonne `Dividends` des lignes servies.** Gel :
`docs/phase0/indicateurs-techniques-gel.json` ; résultats complets :
`docs/phase0/indicateurs-techniques.json`.

- **Bougie en cours** : `partial_candles.last` nul sur les six (lecture à
  06:46 UTC, toutes les places fermées), rien de retiré.
- **AIXA.DE : la ligne du 2026-11-16 arrive avec OHLC `null` et un volume
  (462 651)**. Retirée, comme le front le fait (filtre `close` non nul) ; la
  dernière séance d'AIXA.DE est donc le 13/11. R32-1 doit faire le même retrait,
  et le dire.
- **TTAN** : 483 séances seulement (cotée depuis le 2024-12-12).

### C1 — la fenêtre change ce que le front affiche : **défaut constaté, 6 titres sur 6**

| Fenêtre | Séances | Ce qui manque | Ce qui est faux (front sur la fenêtre contre front sur 3 ans) |
|---|---|---|---|
| 1M | 21 à 23 | SMA 50, SMA 200, MACD entier — sur les six | RSI de **−4,0 à +7,0 points** sur 5 titres (CRWD 47,46 contre 40,46 ; NVO 62,88 contre 57,89 ; EOG 49,30 contre 53,29) ; ATR de **−2,3 à +5,3 %** sur 5 titres (NVO −2,28 %, AIXA.DE +5,01 %, EOG +5,28 %) |
| 3M | 64 à 65 | SMA 200 — sur les six | signal MACD de TTAN : 2,379 contre 2,467 (0,11 % de la clôture) |
| 1A | 251 à 254 | rien | rien |

Sur 1M, l'écran « RSI 14 » affiche donc un autre chiffre que sur 1A pour la
**même séance** : sept points sur CRWD, de quoi passer d'une lecture à l'autre.
Le front ne le dit nulle part. 5A et MAX contiennent la fenêtre 1A ; ils n'ont
pas été rejoués, rien ne les en distingue.

### C2 — 3 ans suffisent : **passe**

Référence sur 2 ans (483 à 507 séances) contre référence sur 3 ans : **0 écart
sur les 54 valeurs**, à la quatrième décimale de l'unité du critère. Le back
peut calculer sur la série `1day` qu'il lit déjà ; aucune profondeur à
mesurer en plus.

### C3 — formules du front contre définitions publiées

- **Sur le panel, à la dernière séance et sur 3 ans : 0 écart**, aucun
  indicateur. L'amorce du MACD sur le premier cours s'efface en trois ans,
  comme ChartSchool le dit (« the more data points you use… »).
- **RSI à perte moyenne nulle** (série synthétique, 29 hausses) : front
  **99,0099**, référence **100**. Le défaut est réel mais ne se voit que sur
  une série sans aucune baisse sur la fenêtre de lissage.
- L'amorce du MACD compte, elle, **sur une fenêtre courte** : c'est une part de
  l'écart du signal de TTAN sur 3M (C1).

### C4 — rendement total contre prix : **la base doit être nommée (3 titres)**

Prix reconstruit des dividendes servis ; le premier cours de la fenêtre est
**19,5 %** au-dessus de sa valeur servie sur RIO, 11,3 % sur EOG, 9,1 % sur
NVO, 3,2 % sur AIXA.DE (CRWD et TTAN : aucun dividende, séries identiques).

| Titre | SMA 200 servie | SMA 200 sur le prix | Écart |
|---|---|---|---|
| RIO | 94,3608 | 96,0575 | **−1,77 %** |
| NVO | 42,4346 | 43,0936 | **−1,53 %** |
| EOG | 137,8418 | 139,4665 | **−1,16 %** (SMA 50 : −0,36 %) |
| AIXA.DE | 39,2575 | 39,2915 | −0,09 % |

Bollinger identiques : aucun détachement dans les 20 dernières séances. **Aucun
titre ne change de côté** par rapport à sa SMA 200 (RIO, AIXA.DE et NVO
dessous, EOG, CRWD et TTAN dessus) ; l'écart reste de la taille d'un cours qui
la frôle. Limite : la reconstruction n'est recoupée que par sa plausibilité
(RIO 68,19 $ reconstruit au 2023-11-17), pas par une clôture brute servie — le
quotidien n'en sert aucune.

### C5 — poids : **passe**

Neuf dernières valeurs : **160 à 166 octets**. Neuf séries sur 252 séances, en
lignes (la forme la plus lourde) : **45 907 à 47 007 octets**, sous le seuil de
102 400.

## 6. Décision : **A**

C1 constate le défaut (6 titres sur 6) et C2 passe. Pour R32-1 :

1. route `GET /ticker/{s}/technicals` et outil `ticker_technicals`, calculés
   par le back sur la série `1day` qu'il lit déjà, aux définitions du §2 (EMA
   amorcée par une moyenne simple, RSI = 100 à perte nulle) ;
2. `null` nommé quand l'historique manque (moins de 200 séances pour la
   SMA 200, de 34 pour le signal MACD) ; une ligne à clôture `null` retirée et
   comptée, comme celle d'AIXA.DE ;
3. **`close_basis` servi** (C4 sur 3 titres) : la série est un rendement total,
   la SMA 200 y est 1,2 à 1,8 % plus basse que sur le prix chez les payeurs de
   dividendes — écrit dans la description de l'outil ;
4. forme par C5 : les dernières valeurs, et les séries d'un an (47 Ko au pire)
   sous un paramètre, jamais par défaut ;
5. la bougie nommée en cours par `partial_candles` est exclue du calcul, ou
   servie à part ; une valeur calculée sur une barre qui bouge ne se présente
   pas comme close.

R32-2 fait lire ces valeurs au front : l'indicateur d'une séance ne dépendra
plus de la fenêtre affichée.
