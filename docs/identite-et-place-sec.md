# Identité et place déclarées à la SEC — relayées, jamais corrigées

Fichiers : `app/services/sec_entity.py` (bloc `sec_entity` de `/profile`),
`app/services/sec_exchange.py` (`sec_exchange` de `/search`). Mesures :
`docs/phase0/profil-sec.md`, `docs/phase0/place-cotation-sec.md`.

**Identité** : relais léger de l'index `submissions`. Le CIK lu est celui de la
table SEC, pas le déclarant d'une fusion (mesuré sur XOM et DMRC : le déclarant
sert des listes vides) ; `cik_basis` le dit.

**Place de cotation** : un seul fichier SEC pour toutes les recherches, caché un
jour. Ce n'est pas une autorité d'existence : une ligne absente reste dans la
réponse avec `sec_exchange: null` et `not_in_sec_ticker_table`. Le libellé est
celui de la SEC, une place par ticker ; une place non renseignée vaut `null` et
`exchange_not_reported`.
