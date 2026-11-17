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
