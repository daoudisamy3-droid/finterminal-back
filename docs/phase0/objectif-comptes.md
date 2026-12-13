# D158 — le nombre d'analystes derrière un objectif de cours

## Le fait de départ (relevé le 2026-12-13 à 05:33 UTC, au MCP)

`ticker_price_target` sur `ADBE`, `AAPL`, `NVDA` sert `source: fmp`, quatre
montants, aucun `numberOfAnalystOpinions`. `price_target` est `["fmp",
"yfinance"]` et FMP ne publie pas ce compte.

## La question

Mettre yfinance en tête de cette famille (il publie le compte avec les
montants), ou garder FMP et ne servir aucun compte ? Un compte d'une source ne
s'accole jamais aux objectifs d'une autre.

## Critères, écrits AVANT toute lecture du côté yfinance

Panel choisi par une règle : les titres détenus et suivis, les sept de la mesure
du 2026-09-18 (`routing.py`), et les sept plus grosses capitalisations
américaines. FMP est lu au MCP (ce que la production sert), yfinance sur le
poste, au même moment. Seuls les titres que FMP sert jugent C1 à C4.

| critère | tient si |
|---|---|
| C1 couverture | yfinance rend les quatre montants ET un compte ≥ 1 sur 100 % des titres que FMP sert |
| C2 rien de perdu | aucun titre où yfinance est vide et FMP plein, sur tout le panel |
| C3 même grandeur | `|moyenne yf / moyenne FMP − 1| ≤ 10 %` sur au moins 80 % des titres servis par les deux |
| C4 cohérence | `bas ≤ moyenne ≤ haut` et `bas ≤ médiane ≤ haut` sur 100 % des lectures yfinance |

**Décision écrite d'avance** : les quatre tiennent → yfinance passe en tête, FMP
reste en repli. Sinon → FMP reste, aucun compte n'est servi, et la description de
l'outil le dit.

## Mesure (2026-12-13 vers 05:40 UTC)

`python -m scripts.measure_objectif_comptes` ; FMP figé dans
`objectif-comptes-fmp.json`, lectures yfinance dans
`objectif-comptes-yfinance.json`. 23 titres lus, 12 servis par FMP.

| critère | résultat |
|---|---|
| C1 couverture | **tient** : 12 sur 12, comptes de 22 à 61 |
| C2 rien de perdu | **tient** : aucun titre vide chez yfinance |
| C3 même grandeur | **tient** : 12 sur 12 à moins de 10 %, écart médian 4,1 %, au plus 9,4 % (CVX) |
| C4 cohérence | **tient** : 23 sur 23 |

Décision : yfinance en tête, FMP en repli. Les bas et les hauts, eux, diffèrent
parfois beaucoup (TSLA : 128 contre 345 en bas) : les deux sources n'agrègent
pas les mêmes analystes, et le compte servi est celui des objectifs qu'il
accompagne.

**Limite** : un vide muet de yfinance ne lève pas. La route redemande alors FMP,
qui sert les montants sans compte.
