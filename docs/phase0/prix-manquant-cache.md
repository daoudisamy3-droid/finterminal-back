# Phase 0 — D136 : une réponse calculée sans prix, et gardée 24 h

Sonde `scripts/measure_prix_manquant_cache.py`, critères commités avant lecture ;
gel `prix-manquant-cache.json`, lundi 2026-12-07 à 16:43 UTC (jour de la
division de `SITM`, veille de celles de `RC` et `APRE`). Premier passage écarté en
partie : le compteur de requêtes et la coupure réseau étaient sans effet
(`curl_cffi` lie `get` au `request` de sa classe) ; instrument corrigé, critères
inchangés, les autres lectures sont identiques aux deux passages.

## Ce qui a été lu

- **P1, confirmé sur les trois services** (`EOG`, source coupée puis rétablie) :
  bandes, pairs et qualité rendent encore `price_source_unavailable` après le
  rétablissement, entrées écrites pour 86 400 s.
- **P2. Réseau coupé, yfinance ne lève pas** : `get_info` sort bien en panne,
  mais `get_history` rend une série vide, lue « introuvable », et `get_splits`
  un plan **vide, sans erreur**. « Introuvable » ne prouve donc pas une absence
  durable.
- **P3. Plan de divisions des titres amputés : 2 incomplets sur 5** (`APRE` 0 sur
  1, `VIVS` 1 sur 4, contre la série mensuelle). Sur les quatre témoins, le plan
  de `get_splits` égale la colonne `Stock Splits` du quotidien.
- **P4. Prix d'un recalcul des pairs** (cinq blocs, 55 places) :

| bloc | à froid | entrées en cache | historiques expirés |
|---|---|---|---|
| `SITM` | 66 requêtes, 7,4 s | 3, 1,0 s | 23, 4,6 s |
| `EOG` | 65, 9,5 s | 0, 0,9 s | 22, 5,8 s |
| `MPWR` | 51, 6,5 s | 0, 0,6 s | 18, 4,2 s |
| `TTAN` | 66, 5,3 s | 0, 0,5 s | 22, 2,5 s |
| `ARDX` | 66, 5,4 s | 0, 0,4 s | 22, 2,7 s |

  Un seul émetteur sans prix, `SITM`, amputé. `CBRS` n'a pas de comptes XBRL :
  absence durable, qui garde 24 h.

## Décision

- Raison propre, `price_history_truncated`, distincte de la panne.
- **Dix minutes** (`price_unavailable`) et non « ne rien écrire » : le recalcul le
  plus cher, 5,8 s, dépasse le seuil de 2 s fixé d'avance. Tout prix
  `unavailable` est tenu pour passager (P2) ; un pair dont les comptes ont
  manqué par une panne de la SEC aussi.
- **Le plan de divisions se lit dans la même réponse que les clôtures.** Sans
  cela, recalculer dix minutes après le retour de l'historique le croiserait avec
  un plan partiel gardé 24 h : une capitalisation fausse du rapport de la
  division, à la place d'un vide.
- `peers_not_comparable` nomme chaque pair sans aucun multiple, et pourquoi.

## Le code livré, sur le vrai réseau

Mêmes cinq blocs : P/E de la cible et médiane des pairs **identiques au dernier
chiffre** à la production (5 sur 5), comme la médiane des bandes d'`EOG`
(17,55795834464805, histoire qui traverse sa division de 2014) et l'Altman Z de
`MPWR` (42,59962591079006). `SITM` sort `price_history_truncated` aux trois
services, gardé 600 s ; les quatre autres, 86 400 s. Une requête de moins par
émetteur à froid : 55 au lieu de 65 sur le bloc d'`EOG`.

## Non mesuré, non traité

- Le retour réel de `SITM` le 08/12 : à relire au MCP.
- `get_splits` garde toujours un plan vide ou partiel 24 h pour ses autres
  lecteurs, dont le portefeuille : ligne D137.
- Un code SIC illisible (panne de la SEC) reste gardé 24 h dans `/quality`, et
  prive le titre de son Altman Z d'origine : lu dans le code, ligne D138.
- `valuation.load_market` (coût du capital, DCF) ne lit pas d'historique et ne
  garde que 15 min : inchangé.
