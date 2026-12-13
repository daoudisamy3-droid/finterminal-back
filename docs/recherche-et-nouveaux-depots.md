# Chercher un dépôt, voir ce qui est arrivé

Fichiers : `app/services/filings_search.py`,
`app/services/watchlist_filings.py`. Mesures :
`docs/phase0/recherche-filtree.md`, `docs/phase0/depots-watchlist.md`.

**Recherche** : formulaires et dates sont filtrés par la SEC, qui ignore le
filtre par item ; celui-ci se fait donc chez nous, après lecture de toutes les
pages. Au-delà du plafond de pages, `complete` est faux, `relation` vaut `gte`
et la raison est écrite : jamais une coupe muette.

**Nouveaux dépôts des titres suivis** : l'index est relu sous 15 minutes (clé à
part, les 24 h de `/filings` ne bougent pas). « Nouveau depuis » se lit sur
l'heure d'acceptation, jamais sur la date de dépôt ; une ligne sans heure est
gardée avec sa raison. La famille (initiés ou autre) vient d'une liste fermée de
formulaires, ce n'est pas un jugement d'importance.
