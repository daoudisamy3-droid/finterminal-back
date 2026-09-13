# Les colonnes payantes de la watchlist — PER, rendement, volatilité

**Chantier** : PR 2 sur quatre. Périmètre fermé.
**Mesures qui la justifient** : `docs/phase0/watchlist.md` §3, et les relevés
datés de ce document. **Décisions de la PR 1** : `docs/watchlist.md`.

---

## 1. La forme du différé — décidée avant d'écrire une ligne

Deux formes ont été chiffrées. Le coût ne les départage pas : il est le même.

| | **(a) endpoint séparé** | (b) `GET /watchlist?include=paid` |
|---|---|---|
| coût à 25 titres, à froid | **4,11 s** | 4,11 s — identique |
| coût à chaud | 0,50 s | 0,50 s — identique |
| le chemin gratuit | **intouché, par construction** | intouché **tant que personne ne passe le paramètre** |
| forme du payload | constante | **varie avec l'URL** |
| cache | aucune clé nouvelle | toute clé de réponse devrait porter le paramètre |
| ce que le front doit faire | un hook de plus, fusion par symbole | un second appel au même endpoint, clé de requête à distinguer |

**Retenu : (a).**

Ce qui départage, ce n'est pas le coût, c'est la nature de la garantie. Avec
(a), « la réponse gratuite n'est jamais ralentie » est un **fait** : pas une
ligne de son code ne s'exécute. Avec (b), c'est une **règle qu'il faut se
rappeler** — un signet, un préchauffage de cache, une faute dans un hook, et la
réponse à 0,85 s devient une réponse à 4,11 s, **4,8 fois plus lente**, sans
que rien ne le signale.

Second argument, décisif à lui seul : (b) casserait l'invariant que la PR 1 a
posé explicitement — une ligne porte TOUJOURS les mêmes clés. Avec un
paramètre, elle en porterait 12 ou 24 selon l'URL, et un front lisant
`row.pe_ratio` recevrait `undefined` ici et `null` là. C'est exactement la
confusion entre « clé absente » et « valeur absente » que la PR 1 refuse de
créer.

**Endpoint : `GET /api/v1/portfolio/watchlist/metrics`.** Mêmes symboles, même
plafond, même règle du 200 sur liste vide que son voisin.

## 2. Les trois colonnes — source, clé, TTL, limiteur

**Aucune clé de cache n'est posée par cette PR.** Les trois délèguent à du code
qui en a déjà une ; en superposer une seconde créerait deux durées de vie pour
une seule donnée.

| colonne | champ servi | source | clé | TTL |
|---|---|---|---|---|
| PER | `pe_ratio` | `yfinance.get_quote_snapshot` (`trailingPE`) | `yfinance:QUOTE:{SYM}` | **`quote`, 60 s** |
| Rendement | `dividend_yield_pct` | le **même** blob (`dividendYield`) | la même clé | **`quote`, 60 s** |
| Devise | `currency` | le **même** blob | la même clé | **`quote`, 60 s** |
| Volatilité | `volatility_annualized_pct` | `RiskService.compute_ticker_volatility` | `ticker:VOLATILITY:V1:{SYM}:{as_of}` | **`risk`, 7 j** |

### Pourquoi 60 s sur le PER et le rendement

Les deux se calculent **à partir du prix** : ils bougent à chaque séance à
bilan strictement inchangé. Le dépôt a déjà payé cette erreur — ces mêmes
champs vivaient sous le TTL `profile` de 7 jours, et `/ticker/{s}/ratios` les
en a sortis en disant pourquoi : « un PER d'il y a une semaine sur un titre qui
a bougé de 10 % est faux, pas approximatif ». Le TTL se cale sur la fréquence
de CHANGEMENT, et celle-ci est celle du prix.

### Pourquoi 7 jours sur la volatilité, et pourquoi ce n'est pas long

Le TTL n'y est pas le mécanisme d'invalidation : **la clé porte `as_of`**, la
dernière séance close du marché du ticker, donc une séance nouvelle produit une
clé neuve. Les 7 jours ne font que récupérer la mémoire des clés mortes.

### Le limiteur

yfinance n'a **pas** de limiteur de débit dans ce dépôt — seul SEC EDGAR en a
un, parce que sa politique est publiée et qu'un dépassement s'y paie d'un
bannissement par IP. Les deux paniers sont donc bornés en **concurrence**, à
`SERIES_CONCURRENCY = 8` requêtes en vol : **la même constante que les six
colonnes gratuites**, pour que les deux chemins ne puissent pas dériver l'un de
l'autre. `app/services/rate_limiter.py` explique pourquoi une borne de
concurrence n'est pas un limiteur de débit ; cette PR n'en invente pas un.

### Le routing

`ROUTING_POLICY["watchlist_metrics"] = ["yfinance"]`. FMP exclu pour les trois
raisons de `watchlist_series` — budget de 250 appels/jour, fenêtre inadaptée,
chiffrage fait sur yfinance — plus une quatrième propre à cette famille : **le
PER, le rendement et la devise sortent du même blob**. Router le PER vers FMP
paierait un second appel pour une donnée que le premier a déjà rendue, et les
deux pourraient diverger.

## 3. `null` ≠ 0, et trois raisons qui ne se confondent pas

Une colonne absente porte **sa** raison. `null` seul ne dirait pas laquelle des
trois, et elles n'appellent pas la même réaction.

| raison | ce qu'elle dit | se retentera ? |
|---|---|---|
| `not_published` | la source a **répondu**, sans ce champ — résultat négatif, ou aucun dividende versé | non, pas avant un changement de l'émetteur |
| `insufficient_history` | le GARCH n'a pas ses 1 000 séances | non, pas avant des années de cotation |
| `source_unavailable` | la source est muette | **oui**, demain |

Les confondre ferait re-sonder tous les jours un titre qui ne rendra jamais
rien. Mesuré sur les fixtures réelles du 2026-09-13 :

| symbole | PER | rendement | volatilité |
|---|---|---|---|
| `EOG` | 11,47 | 2,77 | 28,33 % |
| `AIXA.DE` | 72,19 | 0,40 | 55,91 % |
| `CRWD` | 5 168,50 | **`null`** — ne verse rien | 63,32 % |
| `TTAN` | `null` | `null` | **`null`** — 436 séances contre 1 000 |
| `BCTXL` | `null` | `null` | `null` |
| `SBBP` | `null` | `null` | `null` — source muette |

**Le rendement de `CRWD` est le cas d'école** : `null`, jamais `0.0`. Zéro
serait « un rendement de zéro pour cent », ce qui n'est pas « cet émetteur ne
distribue rien ». Sur 25 titres mesurés, **5 sont dans ce cas**.

**`dividend_yield_pct` arrive DÉJÀ en pourcentage** chez yfinance — EOG 2,77,
RIO 4,65, AIXA.DE 0,40. Le multiplier par 100 « pour convertir » donnerait
277 % sur EOG. Le nom du champ porte `_pct` pour cette raison.

## 4. Les coûts mesurés, et l'écart avec la Phase 0

Relevés le 2026-09-13 sur la vraie route, Postgres jetable, vrais services :

| | 10 titres | 25 titres |
|---|---|---|
| **gratuit, à froid** | 0,56 s | 0,85 s |
| **gratuit, à chaud** | 0,04 s | 0,04 s |
| **payant, à froid** | **2,26 s** | **4,11 s** |
| **payant, à chaud** | 0,04 s | 0,50 s |

**Ce que la Phase 0 annonçait, et l'écart.** Elle avait chiffré les deux
paniers séparément — `.info` à 1,30 s pour 25 titres, GARCH à ~2,1 s pour 10 —
mais **n'avait jamais mesuré le GARCH à 25 titres**. Le total mesuré, 4,11 s à
froid, est donc au-dessus de ce qu'une addition naïve aurait donné (~3,4 s), et
ce n'est pas une dérive : c'est une mesure qui manquait.

**Aucune colonne n'est abandonnée**, et voici pourquoi le coût reste tenable :
il est **hors du chemin critique** par construction, et il tombe à 0,50 s dès
le second chargement. Le seul scénario coûteux est le premier affichage après
une séance nouvelle — une fois par jour, sur un écran qu'on ne recharge pas en
boucle.

### La garantie de non-ralentissement, mesurée et verrouillée

Sur le même banc, `main` contre cette branche :

| | avant | après |
|---|---|---|
| gratuit à froid, 10 titres | 0,64 s | **0,56 s** |
| gratuit à froid, 25 titres | 0,91 s | **0,85 s** |
| poids du payload gratuit | 8,1 / 19,3 Ko | **8,1 / 19,3 Ko** |

Les écarts sont du bruit de banc ; le payload est identique à l'octet près.

Mais **la garantie ne repose pas sur ces chiffres**, qui dépendent du réseau et
de la machine. Elle repose sur un **compte d'appels** :
`test_the_free_endpoint_calls_nothing_paid` vérifie que l'endpoint gratuit fait
un `history` par titre et **zéro** relevé de cotation, **zéro** fit GARCH. La
propriété est binaire, donc le test est stable — et il échoue le jour où
quelqu'un glisserait une colonne payante dans la réponse gratuite.

La réciproque est verrouillée aussi : l'endpoint payant ne refait **pas** la
série d'un an dont il n'a aucun usage.

## 5. Ce que le front doit implémenter

1. **Un second hook**, `useWatchlistMetrics`, sur
   `GET /api/v1/portfolio/watchlist/metrics`.
2. **`staleTime` de 60 s**, pas une heure. Le hook des six colonnes gratuites
   est à une heure parce qu'il sert des clôtures ; celui-ci sert un PER et un
   rendement qui bougent avec le prix. Aligner les deux figerait le second sur
   la cadence du premier — l'erreur exacte que le back a déjà payée.
3. **Fusion par symbole**, jamais par index. Les deux réponses portent les
   mêmes symboles dans le même ordre aujourd'hui ; s'y fier ferait décaler
   toutes les colonnes le jour où l'une des deux tronquerait différemment.
4. **Le tableau s'affiche sans attendre.** Les trois colonnes arrivent en
   différé, et leur état de chargement doit être visible **par colonne**, pas
   par page : un tableau qui disparaît pendant 4 s pour trois colonnes serait
   pire que l'absence de ces colonnes.
5. **Les trois raisons se traduisent**, dans `labels.js`, table-driven comme le
   reste — `not_published`, `insufficient_history`, `source_unavailable`. Une
   clé inconnue rend `null` et l'écran n'affiche rien.
6. **La devise lève la limite de la PR 1.** `currency` est servi ici : la
   clôture de l'autre endpoint peut enfin s'afficher « 147,36 $ » au lieu d'un
   nombre nu. **Attention à la règle du dépôt** : EUR suffixé, USD préfixé
   (`utils/format.js`).
7. **`dividend_yield_pct` est déjà en pourcentage** — le passer à
   `formatPercent` avec `alreadyPercent: true`.

## 6. Ce que cette PR ne fait pas

- **Aucun graphe** (PR 3), **aucun calendrier des publications** (PR 4).
- **`transactions` n'est ni touchée ni approchée**, comme en PR 1.
- **Aucune écriture en production, à aucun titre.** Les fixtures ont été prises
  **à la source** par `scripts/extract_watchlist_metrics_fixtures.py`, qui ne
  touche ni Postgres ni un endpoint. La PR front #50 avait peuplé la watchlist
  de production pour se fabriquer un payload à relire ; ça ne se reproduit pas.
- **Le payload de volatilité n'est pas recopié en entier.** Une colonne de
  tableau a besoin de la volatilité annualisée, pas des onze paramètres du fit ;
  ceux-là restent sur `/ticker/{s}/volatility`.
