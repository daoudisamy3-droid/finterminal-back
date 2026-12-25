# D264 — `/ratios` mélangeait les unités, et la watchlist servait ce que la fiche retire

Mesuré le 2026-12-25. **Deux défauts corrigés, deux faux positifs vérifiés et
laissés intacts.**

## Défaut 1 — un seul dictionnaire, trois unités, aucun champ pour le dire

Relevé de production, `ticker_ratios` sur KO, source `yfinance` :

| clé servie | valeur | unité RÉELLE |
|---|---:|---|
| `profitMargins` | 0,28654 | **fraction** (28,65 %) |
| `payoutRatio` | 0,6195 | **fraction** |
| `dividendYield` | 2,25 | **déjà un pourcentage** |
| `debtToEquity` | 107,449 | **déjà un pourcentage** (1,07× les fonds propres) |
| `trailingPE` | 27,58651 | **sans unité** |

**Le suffixe ne dit rien.** `payoutRatio` est une fraction, `dividendYield` n'en
est pas une, et aucun des deux ne porte de marque. `returnOnEquity` (0,40593)
est une fraction quand `debtToEquity` (107,449) n'en est pas une. Un lecteur qui
applique la même règle aux quatre se trompe d'un facteur 100 sur la moitié des
clés.

La divergence annoncée par l'audit — `debtToEquity` à 150 chez Yahoo contre 1,5
chez FMP, donc un facteur 100 **selon la source qui répond** — n'a PAS pu être
mesurée : FMP sert `/ratios` **0 fois sur 7** et `/stable/ratios` ne répond plus
pour aucun titre, AAPL compris, depuis le 2026-09-14 (`app/routing.py:151-153`).
Le risque est donc **latent**, et c'est exactement pourquoi la table d'unités est
servie **uniquement sur la voie yfinance** : déclarer les unités de FMP
reviendrait à affirmer ce qu'on n'a jamais vu.

**Correctif** : `app/services/ratio_units.py`, un bloc `units` servi à côté de
`amounts` et `currency_check`, qui porte l'unité des **18** clés servies, le
**sens** de chaque unité (un code nu obligerait chaque consommateur à deviner
s'il multiplie), et `converted: false`. Une clé servie que la table ne connaît
pas est **nommée** dans `keys_without_measured_unit`, jamais rangée par défaut
dans un des trois groupes — un défaut silencieux ici serait précisément le
facteur 100 que le bloc existe pour empêcher.

Rien n'est converti : l'unité est NOMMÉE, jamais appliquée. Même doctrine que
`price_currency` (D261) et `currency_basis`.

## Défaut 2 — la watchlist servait brut ce que la fiche du même titre retire

`watchlist_metrics.py` servait `trailingPE` et `dividendYield` **sans** la garde
`withhold_mixed_currency_ratios` que `/ticker/{s}/ratios` applique depuis D13.
Les deux clés sont dans `MIXED_CURRENCY_RATIOS`, mesurées fausses de **−26 % sur
SONY** et **−6,5 % sur NVO**. Deux réponses contradictoires sur un seul
émetteur : latent sur la liste du jour (6 titres US), faux dès qu'un NVO y entre.

**Correctif** : la MÊME fonction, pas une seconde implémentation — deux lectures
diraient deux choses du même titre. `currency_check` est servi à côté, **même sur
une ligne muette**, et `shape_version` passe à **v4**.

### Et le point qui demandait une mesure : on ne retire PAS sur une absence

`/ratios` retire aussi sur `currency_unknown`. Reporter cette règle ici aurait
été une **régression** : relevé sur les blobs de cotation gelés du dépôt,

| blobs de cotation gelés | compte |
|---|---:|
| les deux devises servies | 46 |
| **cotation seule, pas de `financialCurrency`** | **7** (dont `info_EOG.json`) |
| ni l'une ni l'autre | 2 |

Sept relevés servent la devise de cotation sans celle des comptes, **dont celui
d'EOG, un titre américain**. Retirer sur une absence aurait effacé un PER juste
au motif qu'un champ dont on n'a pas besoin manque — alors que la doctrine du
dépôt ne signale que les **contradictions vérifiables entre champs**. La
production sert 5 PER sur 6 aujourd'hui ; la garde naïve en aurait effacé 5.

Le retrait n'a donc lieu que sur `quote_and_financial_currency_differ`. Une
sous-unité n'est pas une autre devise : RIO.L cote en pence et publie en livres,
même devise, autre unité.

## Les deux faux positifs, vérifiés

| point de la file | verdict |
|---|---|
| `tear_sheet.py:180` | **rien à corriger** — il lit déjà `data.get("currency_check")` et `check.get("withheld")`, donc la garde y est appliquée |
| `yahoo_global_screener.py:371` | **rien à corriger** — les pages amont gelées servent `dividendYield` de **3,31 à 6,08** ; une fraction de 6,08 vaudrait 608 %, impossible sur BTI.JO. Le champ `dividend_yield_pct` est correctement nommé |

Deux points sur quatre étaient déjà justes. C'est la même proportion que le
point (7) de D263 — un audit automatique nomme des candidats, pas des défauts.

## Vérifications

- `tests/test_d264_unites_ratios.py` — **21 tests**, dont deux qui figent les
  faux positifs pour qu'ils ne soient pas « corrigés » plus tard.
- Cassés exprès, deux défis : retirer la garde de devise de la watchlist, et
  retirer `payoutRatio` de la table d'unités → **4 tests tombent** (dont celui
  des suffixes trompeurs) ; remis, les 21 passent.
- `-k "d264 or ratios or watchlist or ratio_currency or tear or mcp_ticker or
  screener_global or chantiers or etat or inventaire"` → **405 passed,
  31 skipped**.

## Reste ouvert, et nommé plutôt que fait

La notice MCP de `ticker_ratios` n'est **pas** touchée par ce lot : D263
(PR #1350) la réécrit et n'est pas encore fusionnée. Y toucher créerait un
conflit. Le bloc `units` porte son propre `meanings`, donc la réponse se lit
sans la notice ; l'amender est un suivi à faire une fois #1350 fusionnée.
