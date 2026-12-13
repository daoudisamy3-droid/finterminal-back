# Identité d'un titre : de l'ISIN au ticker, du ticker détenu à la cotation

Fichiers : `app/services/isin_ticker.py`, `app/services/ticker_mapping.py` (la
réécriture des chemins : `app/quote_symbol.py`). Mesures :
`docs/phase0/isin-ticker.md`.

## De l'ISIN au ticker

- seul un ISIN **déjà saisi** impose son ticker (`source: transactions`) ;
- l'univers **propose** des cotations, il n'en choisit aucune (`chosen: false`) :
  il ne résout pas un ISIN, et pour un certificat de dépôt sa liste peut ne pas
  contenir la bonne ;
- un ISIN jamais saisi, ou saisi sous deux tickers : `null`, avec la raison ;
- à la saisie, un ISIN connu sous un autre ticker est refusé en 422.

## Du ticker détenu à la cotation

- la table est **explicite**, ligne par ligne : aucune règle « devise ou pays
  vers suffixe », fausse dès les premières places étrangères ;
- elle ne sert qu'aux lectures de marché : ni le ticker rangé en base ni ce qui
  y est rangé sous sa forme saisie ne sont traduits ;
- un titre absent de la table est lu tel quel.
