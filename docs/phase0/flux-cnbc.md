# Phase 0 — R28 : les flux RSS de CNBC

Ligne **R28** de `docs/chantiers.md` (P2, Actualités, source annoncée « CNBC
RSS », note de la feuille : « RSS publié pour la syndication ; titres et liens
seulement, cache 30-60 min »). Découpée le 2026-11-17 : **R28-0** (cette
mesure), **R28-1** (route et outil MCP), **R28-2** (affichage), si la mesure
le permet.

**Ce protocole est commité et poussé AVANT le script et avant toute lecture
complète.** Les sections 1 à 4 ne bougent plus après ce commit ; la section 5
reçoit les résultats.

## 0. D'où part la ligne

- **Le terminal sert un seul fil d'actualités générales** : `/markets/news`,
  Finnhub `category=general` (`docs/phase0/market-news.md`), dont CNBC fait
  déjà 33 articles sur 100 au relevé du 2026-10-04 — mais **sans rubrique** :
  ni « Economy », ni « Earnings », ni « Market Insider ». La feuille demande
  ces quatre rubriques, lues à la source.
- **Une lecture a précédé ce protocole, et c'est écrit** : le 2026-11-17 vers
  02:45 UTC, un `curl` sur le flux « Top News » pour savoir si le poste joint
  CNBC — HTTP 200, 19 881 octets, `application/xml`, `<ttl>60</ttl>`, en-tête
  de canal « US Top News and Analysis ». Seuls la joignabilité et l'en-tête ont
  été lus ; aucun comptage, aucune date, aucune autre rubrique.
- **Ce que le cloud ne dira pas** : la production (Railway) n'est pas
  joignable depuis un script, et aucun outil MCP ne lit CNBC. Que Railway
  joigne `search.cnbc.com` se vérifiera sur le payload de R28-1, après
  déploiement — une panne y sort nommée, jamais en liste vide.

## 1. Panel et lecture

Une passe, `.venv/Scripts/python -m scripts.measure_flux_cnbc --fetch`, depuis
le poste. Elle fige dans `docs/phase0/flux-cnbc-brut.json` les corps BRUTS
reçus, puis `docs/phase0/flux-cnbc.json` les mesures.

**Quatre rubriques, identifiant et titre de canal attendu écrits avant toute
lecture** (identifiants de la page RSS publique de CNBC) :

| rubrique | identifiant | le titre du canal doit contenir |
|---|---|---|
| Top News | `100003114` | `Top News` |
| Economy | `20910258` | `Economy` |
| Earnings | `15839135` | `Earnings` |
| Market Insider | `20409666` | `Market Insider` |

Chaque rubrique est lue sous **deux adresses** :

- `https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=<ID>`
  (celle de la page RSS) ;
- `https://www.cnbc.com/id/<ID>/device/rss/rss.html` (celle que le flux
  déclare lui-même en `atom:link rel="self"`).

Huit appels, `curl_cffi` (`impersonate="chrome124"`), 1 s entre deux.

**Et les conditions d'usage** : la page `https://www.cnbc.com/rss-feeds/` est
lue une fois, son empreinte SHA-256 relevée, et les passages qui disent ce
qu'on a le droit de faire des flux sont **transcrits mot pour mot** dans
`docs/sources/cnbc-rss-conditions-2026-11-17.md` (règle de la doctrine : une
page web n'est pas déposée, ses phrases utiles le sont). Si la page ne porte
aucune condition, on suit son lien de conditions générales et on transcrit le
passage sur les flux ; on ne résume jamais.

## 2. Ce qui n'est PAS mesuré

- **la cadence de mise à jour** : une lecture unique n'en dit rien ; le `ttl`
  que le flux déclare est relevé, il fixe le cache (§4) ;
- **le recouvrement avec le fil Finnhub** : `FINNHUB_API_KEY` n'est pas sur le
  poste et aucun outil MCP ne sert `/markets/news` ;
- **la joignabilité depuis Railway** (§0) ;
- **le texte des articles** : aucune page d'article n'est lue.

## 3. Critères, fixés d'avance

| | critère | seuil |
|---|---|---|
| C1 | forme : HTTP 200, XML lisible, `rss/channel` présent, titre du canal conforme au §1, et sur **chaque** `item` : `title`, `link`, `guid`, `pubDate` non vides | les quatre rubriques, adresse `search.cnbc.com` |
| C2 | dates : `pubDate` lisible en RFC 822 | ≥ 95 % des items, toutes rubriques |
| C3 | fraîcheur : l'item le plus récent a moins de 24 h à l'heure de lecture | ≥ 3 rubriques sur 4 |
| C4 | les deux adresses rendent le même ensemble de `guid` | relevé, sans seuil (décide la redondance, §4) |
| C5 | taille du payload que R28-1 servirait — par item `guid`, `title`, `link`, `published_at` (ISO), `type`, `rubrique`, en JSON compact (`separators=(",", ":")`), les quatre rubriques ensemble | ≤ 51 200 o (le quart du plafond MCP) |
| C6 | latence d'un appel, médiane des huit | ≤ 3 s |
| C7 | conditions d'usage : la page publiée permet l'usage d'un lecteur personnel (titres et liens, renvoi vers CNBC) | oui / non / introuvable |

Relevé SANS critère, servi tel quel : nombre d'items par rubrique ; amplitude
(plus ancien → plus récent) ; `ttl` déclaré ; répartition de
`metadata:type` ; nombre d'items `metadata:sponsored` à `true` ; items
présents dans plusieurs rubriques (par `guid`) ; présence et longueur de
`description`.

## 4. Décision, écrite avant la mesure

- **C1, C2, C5 et C7 passent** → R28-1 `PRÊT` :
  `GET /api/v1/markets/news/cnbc?section=` et un outil MCP en lecture, à la
  requête. Par item : titre, lien, date, `guid`, type — **jamais la
  `description`** (la feuille dit « titres et liens seulement » ; c'est le
  texte de CNBC, on renvoie vers lui). La rubrique, `source: cnbc_rss`, l'heure
  de lecture et le `ttl` déclaré sont servis. **Cache = le `ttl` déclaré**
  (minutes), 30 min s'il manque ; une panne n'est jamais cachée. Un item
  `sponsored` est **écarté et compté** (`sponsored_removed`), quel qu'en soit
  le nombre : une publicité n'est pas une actualité. Les doublons entre
  rubriques ne sont pas retirés (chaque rubrique est servie seule). Aucun
  classement, aucun sentiment, aucun verdict.
  R28-2 `PRÊT` derrière : affichage dans la page Actualités, lien vers CNBC.
- **C3 échoue** → la date de chaque item est servie avec son âge, et le titre
  de la section ne dit jamais « du jour » (leçon du fil Finnhub) ; R28-1
  reste `PRÊT`.
- **C4 vrai** → une seule adresse codée (`search.cnbc.com`, celle de la page
  publique) ; **C4 faux** → l'adresse qui passe C1 sur les quatre rubriques,
  l'autre nommée dans la décision ; aucun repli silencieux de l'une à l'autre.
- **C5 échoue** → un `limit` par rubrique, sa borne tirée de la mesure.
- **C6 échoue** → le cache passe à 60 min quel que soit le `ttl`.
- **C1 échoue** sur une rubrique → elle n'est pas servie, son nom et sa cause
  entrent dans la file ; les autres continuent.
- **C7 « non »** → R28 close sans code, la phrase qui l'interdit citée.
  **C7 « introuvable »** → R28-0 `BLOQUÉ` : Daoudi enregistre la page de
  conditions depuis son navigateur ; aucune route avant.

## 5. Résultats

*À remplir après la lecture `--fetch`.*
