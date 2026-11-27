# D42-0 — les ventes d'initiés de 0 action à 0 $

## 1. Le symptôme (MCP `ticker_insiders('TTAN')`, 2026-11-27)

16 transactions de `Byron B Deeter` (2026-06-11 au 2026-07-17) sortent
`type: sale`, `shares: 0`, `price: 0`, `value: 0`, et comptent dans
`signal.rule_10b5_1.n_disposals_discretionary`.

## 2. Critères, écrits et poussés AVANT toute lecture d'un Form 4

**C1 — la cause, ligne par ligne.** Le XML de chaque Form 4 concerné est lu à la
SEC. Chaque ligne servie à 0 est rangée dans UNE des trois causes :

- `zero_declare` : le XML porte `transactionShares` = 0 ;
- `absent` : le XML ne porte aucune valeur (case vide ou renvoi en note seul) ;
- `perdu` : le XML porte un nombre non nul qu'edgartools ou `_coerce_shares`
  perd.

**C2 — la décision, fixée d'avance par la cause.**

- `zero_declare` : une transaction de zéro titre n'est pas un échange. La ligne
  est **écartée** de `transactions` et du signal, et **comptée** à part (jamais
  retirée en silence).
- `absent` : `null` n'est pas 0. La ligne est **gardée**, `shares` et `value` à
  `null`, et les sommes de titres de son côté le disent.
- `perdu` : la lecture est **corrigée**.

**C3 — l'étendue.** Panel choisi par une règle : les titres du portefeuille, ceux
de la watchlist, et le premier pair (`ticker_peers`) de chacun ; seuls les titres
US qui déposent des Form 4 comptent. Mêmes bornes que le service (180 jours, même
cap de dépôts). Compté : lignes de marché, lignes à 0 titre, par cause, et les
titres où le retrait changerait `n_sellers`, `n_buyers` ou le verdict.

**C4 — les achats groupés.** `aggregate_insider_buys` lit les jeux trimestriels
de la SEC, pas edgartools. Sur le dernier trimestre publié, compter les lignes
`P` dont `TRANS_SHARES` vaut 0 ou est vide, et les émetteurs dont le nombre
d'acheteurs distincts changerait sans elles.
