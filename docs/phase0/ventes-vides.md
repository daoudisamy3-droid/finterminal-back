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

## 3. Mesure (2026-11-27, `scripts/measure_ventes_vides.py`, gel `ventes-vides-mesure.json`)

**C1 — cause : `zero_declare`, 16 lignes sur 16.** Le XML porte
`transactionShares` = 0 et un prix à 0 (`0.00` quinze fois, `0` une fois). Rien
n'est perdu par edgartools ni par `_coerce_shares` sur ces lignes. Les notes du
dépôt disent que ce sont des **fonds** Bessemer qui ont vendu (35 592, 42 805
et 1 912 titres le 2026-07-16, par exemple) ; le déclarant, associé, déclare
pour lui-même zéro titre. Les quantités des notes ne sont pas ses transactions :
elles ne sont pas lues.

**C2 — décision, par le critère fixé d'avance : la ligne est écartée** de
`transactions` et du signal, et **comptée** à part.

**C3 — étendue.** 18 symboles, dont 15 avec des Form 4 lus (`RIO` et `BGL` sans
Form 4, `AIXA` inconnue de la SEC) : **455** lignes de marché, **16** à zéro
titre, **toutes sur `TTAN`**. Aucun dépôt illisible.

| `TTAN` | servi | sans les lignes à zéro |
|---|---|---|
| vendeurs distincts | 7 | 7 |
| acheteurs distincts | 0 | 0 |
| cessions discrétionnaires (`n_disposals_discretionary`, relevé au MCP) | 61 | 45 (déduit) |

Les titres et la valeur ne bougent pas (zéro ajouté à une somme), donc ni le
verdict ni l'intensité : **ce qui était faux est le NOMBRE de ventes et les
lignes affichées**.

**C4 — achats groupés.** Jeu `2026q1`, le dernier publié (vérifié sur la page de
la SEC) : **5 935** lignes `P`, dont **16** à zéro titre et **0** vide.
**4 émetteurs** sur ceux qui ont un achat changent de nombre d'acheteurs sans
elles : ils n'avaient QUE des lignes à zéro (3, 1, 1 et 1 acheteurs comptés, 0
après). Aucun des quatre ne déclare de symbole. La même règle s'applique donc à
`aggregate_insider_buys`.

## 4. Pour D42-1

- `extract_market_transactions` : une ligne dont le XML dit zéro titre sort des
  transactions et se compte (champ additif du signal) ; saut de
  `_SMART_MONEY_CACHE_VERSION`.
- **Ne pas confondre avec « illisible »** : `_coerce_shares` rend aussi 0 pour
  un nombre absent. Aucun cas absent sur ce panel, mais la règle du dépôt vaut :
  absent → `null`, ligne gardée. Les deux se séparent avant d'écarter.
- `aggregate_insider_buys` : `TRANS_SHARES` = 0 n'est ni un achat ni un
  acheteur.
- Description de `ticker_insiders` (MCP) à compléter.

**Non mesuré** : les dépôts hors des 50 plus récents de chaque titre, et les
Form 4 amendés.

## 5. D42-1, ce qui a été codé (`#598`)

Rejoué le 2026-11-27 avec le code livré sur les dépôts réels de `TTAN`
(`_fetch_smart_money_sync`, 180 j) : 94 lignes servies, **16** écartées, 0 à
zéro, 0 sans quantité ; cessions discrétionnaires **45** ; 681 588 titres et
52 037 168 $ vendus, 7 vendeurs : inchangés.

- Une quantité absente rend `shares` et `value` à `null` ; les sommes de titres
  de son côté sont `null`. Le verdict lit toujours les quantités connues : limite
  nommée, aucun cas sur le panel.
- Une fraction sous 1 titre était tronquée à 0 : elle est gardée en fraction,
  sinon la nouvelle règle l'aurait écartée comme un zéro.
