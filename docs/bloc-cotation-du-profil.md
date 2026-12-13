# Place, fuseau et première séance, dans le profil

Fichier : `app/services/listing_metadata.py`, bloc `listing` de
`GET /api/v1/ticker/{symbol}/profile` (R33-1). Mesures :
`docs/phase0/metadonnees-cotation.md`.

FMP, en tête du profil, ne sert ni fuseau ni première séance (`ipoDate` est une
date d'introduction, pas une première cotation). Le bloc les lit dans `.info` de
yfinance, **à côté** de `data`. La date se convertit dans le fuseau de la place,
jamais en UTC ; sans fuseau servi, aucune date, et on ne le devine pas du
suffixe du symbole. Refus connu de yfinance : le profil reste servi avec la
raison.
