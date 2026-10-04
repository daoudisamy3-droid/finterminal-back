# Actualités générales de marché — décision

**2026-10-04.** Route `GET /api/v1/markets/news`, source Finnhub
`/news?category=general`.

Mesure qui justifie chaque arbitrage ci-dessous :
[`docs/phase0/market-news.md`](phase0/market-news.md), produite par
`scripts/measure_market_news.py` (mode positionnel, cinq sous-mesures).

Le terminal n'avait **aucun flux de marché général** : toutes ses routes
d'actualité partaient d'un symbole. Celle-ci part du marché.

---

## 1. Ce que la route sert

Des titres, des liens, des dates, le nom du média, et le résumé **de la
source** quand elle en fournit un. Rien d'autre.

| champ servi | origine | note |
|---|---|---|
| `id` | `id` | identifiant Finnhub |
| `headline` | `headline` | tel quel, jamais réécrit |
| `url` | `url` | lien externe |
| `published_at` | `datetime` | epoch -> ISO 8601 **UTC** |
| `source_name` | `source` | le média |
| `category` | `category` | étiquette interne de la source |
| `summary` | `summary` | **de la source**, jamais reformulé |
| `image` | `image` | URL, ou `null` |
| `related` | `related` | **toujours `null`** — voir §3 |

Plus trois compteurs et une fenêtre : `count`, `returned_by_source`,
`dropped`, `duplicates_removed`, `window`.

## 2. Ce que la route REFUSE de servir, et la mesure qui le disqualifie

### Aucun classement éditorial

La source rend déjà le lot **trié du plus récent au plus ancien** (vérifié :
l'ordre est strictement décroissant sur les 100 articles du relevé). Le seul
ordre appliqué est donc chronologique, et il ne fait que garantir celui qu'on
reçoit. Un classement par « importance » demanderait un critère que rien dans
le payload ne porte.

### Aucun sentiment, aucun score, aucun résumé généré

Hors doctrine : le terminal mesure, il ne juge pas. Et la source ne fournit
**aucun** champ de sentiment sur ce fil — les neuf champs sont connus et aucun
n'en est un. Produire un sentiment voudrait dire l'inventer.

### Aucun regroupement par thème

Le seul champ qui pourrait servir d'axe est `related`, et il est **vide sur
100 articles sur 100** (§3). `category` n'a que deux valeurs sur le relevé
(`business` 65, `top news` 35) : regrouper là-dessus produirait deux tas, dont
un de 65 articles. Ce n'est pas un thème, c'est un entonnoir de la source.

### Aucun filtre « aujourd'hui »

**C'est l'arbitrage le plus important, et la mesure le retourne contre
l'intuition.** Les 100 articles du relevé s'étalent sur **92,6 heures** et
**3 seulement** ont moins de 24 heures. Un filtre sur le jour courant
servirait 3 articles sur 100 et laisserait la page quasi vide la plupart du
temps.

On sert donc le lot entier, **et on rend sa date lisible partout** : chaque
carte porte sa date, et `window` donne l'amplitude réelle du lot servi. La
page ne s'intitule jamais « actualités du jour » — sur ce relevé, l'intitulé
aurait été faux sur 97 cartes sur 100.

## 3. `related` servi à `null`, et pas à `""`

Le champ existe dans la réponse de la source, sur les 100 articles, et il est
**vide sur les 100**. Finnhub ne le remplit jamais sur le fil « general »
(c'est sur `/company-news` qu'il porte un symbole).

Servir `""` laisserait croire à un champ renseignable momentanément vide.
Servir `null` dit l'absence. Le champ est **conservé** parce qu'il existe à la
source : le supprimer cacherait le fait qu'on l'a regardé.

## 4. Déduplication : appliquée sur l'URL, mesurée à zéro, et son compteur est servi

Mesuré sur les 100 articles : **0 doublon**, par identifiant, par URL, et même
par titre (100 valeurs uniques sur 100 dans les trois cas).

La déduplication est donc **inerte aujourd'hui**. Elle est conservée pour une
raison unique : **son compteur est servi** (`duplicates_removed`). Un lot qui
se mettrait à doubler se verrait dans le payload au lieu de gonfler la page en
silence. Sans ce compteur, la machinerie serait du code mort non mesuré — avec
lui, c'est une mesure continue.

Elle porte sur l'**URL**, et pas sur le titre : deux agences qui titrent
pareil sont deux articles, et les fusionner perdrait une source. L'identifiant
aurait suffi sur ce relevé ; l'URL est plus stricte (un même article republié
sous deux `id` serait vu).

## 5. Les trois champs obligatoires, et les articles écartés

Un article sans `url`, sans `headline` ou sans date **n'est pas servi**, et
`dropped` le compte. Un lien vide est un lien cassé ; un titre vide est une
carte muette ; une date absente est la seule chose que ce payload ne doit
jamais laisser deviner, sur un fil dont l'amplitude mesurée est de 92,6
heures.

Sur le relevé, `dropped` vaut **0** : les trois champs sont remplis partout.
Le garde-fou est donc inerte lui aussi — et, comme la déduplication, observable
par son compteur.

## 6. Cache : 900 secondes

La cadence du fil le fixe seule. Écart **médian** entre deux publications :
**19,4 minutes** (moyenne 56,1 min, trou maximal 23,1 h). Un quart d'heure
reste sous la médiane — au pire un article de retard dans le cas typique.

Et **pas** les 3 600 s de la clé `news` : celle-ci sert les actualités d'un
émetteur, consultées à la demande, où une heure de retard ne change rien. Ici
le panneau est la page elle-même ; une heure de cache sur un fil qui publie
toutes les 19,4 minutes cacherait jusqu'à trois articles, dont celui du haut —
le seul que l'on lise.

C'est aussi la valeur que `yahoo_movers` a déjà retenue, pour le même
raisonnement.

**Le BRUT est caché, pas le normalisé.** La normalisation est pure et
rejouable, et la clé de cache ne porte pas `limit` : la source rend le même lot
de 100 quelle que soit la troncature demandée, donc une clé par limite ferait
jusqu'à 100 appels là où un seul suffit. La troncature s'applique après
lecture du cache.

## 7. Quota : nommé, et JAMAIS caché

Mesuré : **60 appels** passent, le 61e rend un **HTTP 429** avec le corps
`{"error":"Too many requests. Please try again later."}`. **Aucun en-tête
`Retry-After`** ; en revanche `X-Ratelimit-Limit: 60`,
`X-Ratelimit-Remaining: 0` et `X-Ratelimit-Reset` en epoch, à la minute
suivante.

Un quota dépassé sort en `unavailable_reason: "finnhub_rate_limited"` avec
`data: null`. **Jamais une liste vide** : une liste vide sur un quota dépassé
est indiscernable d'une journée sans actualité, et c'est précisément le faux
vert que ce dépôt démonte partout.

Et le refus **n'est pas caché**. Le compteur se vide en moins d'une minute ;
le cacher 900 s transformerait une seconde de dépassement en un quart d'heure
de page vide.

### Le plafond est PAR ENDPOINT — correction de mesure

Contrairement à ce qu'on supposait, les 60 appels/minute **ne sont pas un
budget de compte partagé**. Dans la même seconde, après saturation de
`/quote` : `/quote` rend 429, et `/news?category=general` rend **200**.
`/news` saturé à son tour refuse à son propre 60e appel.

Conséquence : ce fil **ne peut pas être affamé** par les autres consommateurs
Finnhub du dépôt (`/ticker/{s}/news`, `/markets/ipo-calendar`, le calendrier
de résultats). Chacun a son compteur. Le refus reste néanmoins nommé — un
plafond propre reste un plafond, et un 429 doit se lire comme tel.

## 8. Les quatre refus, nommés et disjoints

| `unavailable_reason` | quand | caché ? |
|---|---|---|
| `finnhub_key_missing` | aucune clé ; aucun appel tenté | non |
| `finnhub_rate_limited` | HTTP 429 | **non** (§7) |
| `finnhub_unavailable` | réseau, clé refusée, 5xx, non-JSON | non |
| `source_returned_empty` | la source répond, rien n'est servable | non |

Tous rendent **200** avec `data: null`. **Jamais de 500** : back #130 a fermé
trois routes qui rendaient « Internal Server Error » en texte brut, et la
route porte une garde `except Exception` qui sort en
`finnhub_unavailable` plutôt qu'en trace.

Le seul code non-200 est un **422**, émis **avant tout appel réseau**, sur un
`limit` hors de `[1, 100]` — la règle de `/macro/us/series` et de
`/markets/sectors` : une faute de frappe ne doit pas se lire « Finnhub
indisponible ».

## 9. Pourquoi le client Finnhub existant, et pourquoi cette méthode ne passe pas par `_safe`

Le dépôt porte déjà `app/services/finnhub.py` (utilisé par
`/ticker/{s}/news`, `/markets/ipo-calendar` et le calendrier de résultats).
`get_general_news` y est **ajoutée** et réutilise `_get` : même cache, même
authentification, même traduction des statuts HTTP. Aucun second client.

Mais c'est la **seule méthode du client qui ne passe pas par `_safe`**, et
c'est volontaire. `_safe` écrase `RateLimitError` et `SourceUnavailableError`
en un même `None` : le caller ne peut plus distinguer « quota dépassé » de
« réseau mort ». Les autres méthodes s'en accommodent parce qu'elles
alimentent une chaîne de repli qui essaie une autre source. Ce fil **n'a pas
de seconde source** : son refus doit porter sa raison jusqu'à la route, sinon
le §7 est impossible à tenir.

## 10. Pourquoi cette page n'est pas redondante avec `/ticker/{s}/news`

Mesuré sur quatre émetteurs (AAPL, NVDA, EOG, CRWD) :
**571 articles** `/company-news` contre les 100 du fil « general », et
**0 URL commune**, **0 identifiant commun**. Les deux flux ne partagent aucun
article. La page se justifie par la mesure, pas par l'intention.

## 11. Hors périmètre, assumé

- **Aucun outil MCP.** Le compteur MCP est tenu par un autre chantier ; la
  question de l'exposition de ce fil à l'agent est posée, pas tranchée ici.
- **Aucune pagination.** Finnhub n'expose pas de curseur sur ce fil (le
  paramètre `minId` existe sur l'endpoint mais n'a pas été mesuré, donc il
  n'est pas utilisé). Le plafond servi est celui de la source : 100.
- **Aucune autre catégorie.** `forex`, `crypto` et `merger` existent sur le
  même endpoint et ne sont pas mesurés : les servir serait servir un flux dont
  on ne sait rien.
- **Aucune persistance.** Rien n'est écrit en base : pas d'historique
  d'actualités, donc pas de recherche en arrière. Le fil est un instantané
  caché 900 s.
