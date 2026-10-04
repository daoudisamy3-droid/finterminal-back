# Phase 0 — fil d'actualités générales de marché (Finnhub `general`)

Relevé du **2026-10-04**. Produit par `scripts/measure_market_news.py`.

**LECTURE SEULE.** Source : `GET https://finnhub.io/api/v1/news?category=general`.

## 1. Forme du flux

- **100 articles** par appel. Aucune pagination exposée sur ce fil.
- Champs servis : `category`, `datetime`, `headline`, `id`, `image`, `related`, `source`, `summary`, `url` (9 champs).
- Champs attendus absents : aucun.
- Champs inattendus : aucun.

| champ | présent | manquant | vide |
|---|---|---|---|
| `category` | 100/100 | 0 | 0 (0,0 %) |
| `datetime` | 100/100 | 0 | 0 (0,0 %) |
| `headline` | 100/100 | 0 | 0 (0,0 %) |
| `id` | 100/100 | 0 | 0 (0,0 %) |
| `image` | 100/100 | 0 | 0 (0,0 %) |
| `related` | 100/100 | 0 | 100 (100,0 %) |
| `source` | 100/100 | 0 | 0 (0,0 %) |
| `summary` | 100/100 | 0 | 1 (1,0 %) |
| `url` | 100/100 | 0 | 0 (0,0 %) |

**Aucun champ manquant sur les 100 articles** : les neuf clés sont présentes partout. Ce qui varie est le REMPLISSAGE :

- `related` est vide sur **100 articles** sur 100. Le champ existe et la source ne le remplit jamais sur ce fil — d'où `null` et non `""` dans le payload servi.
- `summary` est vide sur **1 article** sur 100 (1,0 %).
- `image` est vide sur **0 articles** sur 100 (0,0 %).

- Médias : {'Reuters': 60, 'CNBC': 33, 'Bloomberg': 7}.
- Catégories internes : {'business': 65, 'top news': 35}.

Ce que `market_news.normalize_feed` en retient (fonction de production, pas une copie) : **100 servis**, 0 écartés (URL, titre ou date absents), 0 doublon(s) retiré(s).

## 2. Fraîcheur, amplitude et cadence

Mesuré à 2026-10-04T17:59:35.686157+00:00.

- Horodatage nul ou absent : 0 article(s).
- Plus récent : 2026-10-04T15:33:05+00:00 — **146,5 minutes** d'âge.
- Plus ancien : 2026-09-30T18:57:02+00:00 — 95,0 heures d'âge.
- **Amplitude du lot : 92,6 heures.**
- Cadence moyenne : 1,07 articles par heure.
- Écart entre deux publications : médiane **19,4 minutes**, moyenne 56,1 minutes, maximum **1384,0 minutes** (soit 23,1 heures), minimum 0,1 minutes.
- Écarts supérieurs à 60 minutes : 19 sur 99.
- Déjà trié du plus récent au plus ancien par la source : **oui**.

Répartition par jour UTC :

| jour | articles |
|---|---|
| 2026-09-30 | 6 |
| 2026-10-01 | 47 |
| 2026-10-02 | 33 |
| 2026-10-03 | 11 |
| 2026-10-04 | 3 |

Décompte par fenêtre glissante :

| fenêtre | articles |
|---|---|
| 1h | 0 |
| 3h | 1 |
| 6h | 3 |
| 12h | 3 |
| 24h | 3 |

### Le fait qui commande toute la page

**3 articles seulement** sur 100 ont moins de **24 heures.** Le fil « general » n'est donc PAS une édition du jour : il mélange 92,6 heures d'actualité, avec un trou de 23,1 heures en son milieu. Une page intitulée « actualités du jour » qui afficherait ce lot affirmerait un faux sur 97 de ses 100 cartes.

Conséquences retenues (cf. `docs/market-news.md`) : la date est portée par CHAQUE article, l'amplitude du lot est servie dans `window`, et aucun filtre « aujourd'hui » n'est appliqué — il servirait 3 articles sur 100.

## 3. Doublons

| clé | valeurs uniques | clés dupliquées | articles en trop |
|---|---|---|---|
| `id` | 100/100 | 0 | 0 |
| `url` | 100/100 | 0 | 0 |
| `headline` | 100/100 | 0 | 0 |

**Aucun doublon**, sur les trois clés, sur 100 articles : ni par identifiant, ni par URL, ni même par titre. La déduplication est donc INERTE sur cette mesure.

Elle est pourtant conservée, pour une raison précise : son compteur est SERVI (`duplicates_removed`). Un lot qui se mettrait à doubler se verrait dans le payload, au lieu de gonfler la page en silence. `normalize_feed` en retire 0 sur ce relevé.

## 4. Comportement au dépassement de quota

- **60 appels** passent, puis l'appel n°61 rend un HTTP 429 (après 9.21 secondes).
- Corps exact du refus : `{"error":"Too many requests. Please try again later."}`
- `Retry-After` : **ABSENT**.
- `X-Ratelimit-Limit` : `60` — `X-Ratelimit-Remaining` : `0` — `X-Ratelimit-Reset` : `1791136901` (epoch).

### Le plafond est PAR ENDPOINT, pas par compte

C'est la mesure qui contredit le plus directement l'intuition de départ. Dans la même seconde, après saturation de `/quote` :

| appel | statut |
|---|---|
| `/quote` (saturé) | 429 |
| `/news?category=general` | 200 |
| `/quote` à nouveau | 429 |

- Buckets cloisonnés par endpoint : **OUI**.
- `/news` saturé à son tour après 59 appels ({'at_call': 60, 'status': 429}).

Conséquence : le fil **ne peut pas être affamé** par les autres consommateurs Finnhub du dépôt (`/ticker/{s}/news`, `/markets/ipo-calendar`, le calendrier de résultats). Chacun a son compteur de 60 appels par minute. Le refus reste néanmoins nommé (`finnhub_rate_limited`) : un plafond propre reste un plafond.

Le refus n'est **jamais caché** : `X-Ratelimit-Reset` tombe à la minute suivante, et cacher un 429 pendant 900 secondes transformerait une seconde de dépassement en un quart d'heure de page vide.

## 5. Redondance avec `/ticker/{symbol}/news`

Fenêtre `/company-news` : 2026-09-27 -> 2026-10-04.

| symbole | articles `/company-news` | URL communes | id communs |
|---|---|---|---|
| AAPL | 243 | 0 | 0 |
| NVDA | 250 | 0 | 0 |
| EOG | 6 | 0 | 0 |
| CRWD | 72 | 0 | 0 |

**0 URL commune(s)** et 0 identifiant(s) commun(s) entre les 100 articles du fil « general » et les 571 articles de `/company-news` sur quatre émetteurs.

Le fil « general » n'est donc **pas redondant** avec `/ticker/{s}/news` : les deux flux ne partagent aucun article. La page se justifie par la mesure, pas par l'intention.

## Rejouer

```
python -m scripts.measure_market_news forme      --out docs/phase0/market-news.md
python -m scripts.measure_market_news fraicheur  --out docs/phase0/market-news.md
python -m scripts.measure_market_news doublons   --out docs/phase0/market-news.md
python -m scripts.measure_market_news quota      --out docs/phase0/market-news.md
python -m scripts.measure_market_news redondance --out docs/phase0/market-news.md
python -m scripts.measure_market_news all        --out docs/phase0/market-news.md
```

`quota` consomme délibérément le plafond d'un endpoint : c'est la mesure. Laisser une minute avant de l'enchaîner.
