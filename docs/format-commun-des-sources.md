# Une seule forme de réponse, quelle que soit la source

Fichier : `app/services/normalize.py`. Les réponses des sources de repli
(yfinance, Finnhub, TwelveData) sont mises au **format FMP**, pour que l'écran ne
voie pas de différence. Le repli entre sources est décidé dans
`docs/source-resilience.md`.

Ce qui prime sur l'uniformité :

- **un prix doit pouvoir être daté** : `priced_at`, `market_state`,
  `price_source`, ajoutés au contrat, chacun lu dans le champ de la source,
  jamais sur une horloge ; absent, il est `null` ;
- la base du plus haut et du plus bas d'un an est nommée, ou dite inconnue
  (D133, `docs/phase0/base-52-semaines.md`) ;
- `null` n'est pas `0` : un comptage d'avis absent reste `null`, un objectif de
  cours à 0 chez Yahoo est une absence ;
- quand une famille n'a pas de forme FMP mesurée (bougies, notes d'analystes),
  la forme est la nôtre, et c'est écrit dans la fonction.
