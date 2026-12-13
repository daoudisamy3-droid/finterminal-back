# Indicateurs techniques et profil de volatilité dans la journée

## Indicateurs (`app/services/technicals.py`, `GET /api/v1/ticker/{symbol}/technicals`)

Calculés ici sur la série **entière**, plus dans le navigateur sur la fenêtre
affichée (le même jour portait un autre RSI selon la fenêtre). Définitions de
StockCharts ChartSchool (moyennes exponentielles amorcées par la moyenne simple,
lissage de Wilder pour le RSI et l'ATR). La séance en cours et les clôtures
absentes sont retirées et comptées ; un historique trop court rend `null` avec
`insufficient_history`. Mesures : `docs/phase0/indicateurs-techniques.md`
(R32).

## Profil par heure (`app/services/intraday_volatility.py`, `/intraday-volatility`)

Amplitude moyenne du rendement horaire (moyenne de la valeur absolue), par case
en **heure locale** de la place. Aucune moyenne signée : la direction ne tient
pas hors échantillon. Le saut entre deux séances n'entre dans aucune case ; une
case sous 40 observations est retirée et nommée ; la dernière case de séance,
plus courte, est nommée et pas redressée. Mesures :
`docs/phase0/volatilite-horaire.md` (R48).
