# Fiche d'ordre — ce qu'un ordre coûte, quand la place cote, sans avis

Fichiers : `app/services/order_ticket.py`, `app/services/fee_schedule.py`,
`app/services/market_session.py`, `app/services/spread_edge.py`. Route
`GET /api/v1/portfolio/order-ticket`, outil MCP `portfolio_order_ticket`.
Mesures : `docs/phase0/fiche-ordre.md`, `docs/phase0/cout-complet-ordre.md`,
`docs/phase0/edge-fenetre.md`, `docs/phase0/edge-plancher.md`.

**Décision** : un constat, jamais un conseil. La fiche ne dit pas s'il faut
passer l'ordre.

## Le frais

- Le frais servi est la **médiane des frais réellement payés** sur le compte,
  après rapprochement de chaque ordre au centime.
- Le barème publié (`fee_schedule.py`, seule copie de ses taux, chaque taux avec
  sa page) est servi **à côté, jamais à sa place** : il prévoit 0 EUR là où le
  compte a payé un euro (`#209`).
- Les ordres gratuits ne sont pas expliqués : aucune règle de gratuité n'est
  supposée.
- Le coût complet n'est qu'une **borne basse** : `limit_exceeded` vaut `true` ou
  `null`, jamais `false`.
- La conversion de change est proportionnelle : elle retire de la limite de 1 %,
  donc le montant d'équilibre monte.

## La place et l'écart

- La place est **donnée, jamais déduite du symbole**. Seules les places
  recoupées en Phase 0 sont acceptées ; hors des bornes du calendrier, `null`
  nommé, jamais « fermé ».
- L'écart acheteur-vendeur est **estimé** (EDGE, 252 séances, aucune séance
  écartée), servi avec sa bande, le pire saut de la fenêtre, et aucun mot comme
  « liquide ». Le plancher de mesure est celui du titre (2,6 erreurs types du
  carré estimé, D232) ; en dessous, `null`. C'est le cas courant d'un titre très
  échangé, et cela ne dit pas que son écart est nul.
- L'écart n'entre pas dans le verdict de frais : son bruit ferait franchir ou
  non le seuil.
