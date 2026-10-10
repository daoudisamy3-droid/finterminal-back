# Résilience des sources — décision

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Les mesures qui la justifient : `docs/phase0/source-resilience.md`.

Chantier du 2026-09-18, en réponse au trou n° 1 de `AUDIT_DATA.md` §5 —
« monoculture yfinance + FMP quasi mort sur le plan » — et à ses lignes 13
(aucun cache négatif), 14 (aucune alerte) et 15 (aucune alerte de péremption).

---

## 1. FMP n'est pas retiré, il est CESSÉ D'ÊTRE PAYÉ D'AVANCE

Mesuré le 2026-09-18 sur sept mega caps que l'application ne consulte jamais —
donc à cache froid par construction : **FMP a servi 2 appels sur 56**
(`analyst-estimates` sur ADBE et XOM). Les 54 autres consommaient le budget de
250 appels/jour pour rien, **et le reconsommaient à chaque requête**.

Les deux succès comptent autant que les 54 échecs : ils prouvent que la clé est
valide et le quota intact. **FMP ne tombe pas, il refuse** — il n'ouvre qu'une
liste fixe de couples (endpoint, symbole).

**La règle : on recule, on ne supprime pas.** Une source dernière de chaîne
n'est appelée que si tout ce qui précède a échoué : son coût tombe à zéro tant
que la tête répond, et le chemin de retour reste ouvert le jour où le plan
change. Supprimer aurait économisé la même chose et fermé la porte.

### 1.1 La contrainte qui décide OÙ le recul est possible

Elle n'est pas dans la couverture. **`try_sources` ne passe à la source suivante
que sur une EXCEPTION ; un résultat vide est un succès.** Reculer FMP derrière
une tête qui rend `{}` ou `[]` au lieu de lever ne le recule pas : ça le
supprime, définitivement et en silence, puisque la tête « réussit » toujours.

| famille | FMP à froid | tête yfinance | absence signalée ? | reculé |
|---|---|---|---|---|
| `quote` | 0/7 | `get_quote_snapshot` | `None` → chaîne | **oui** |
| `ratios` | 0/7 | `get_quote_snapshot` | `TickerNotFoundError` | **oui** |
| `ohlcv` (1day) | 0/7 | `get_history` | `TickerNotFoundError` | **oui** |
| `fundamentals` | 0/7 | `.financials` → `{}` | **non** | non |
| `dividends_splits` | 0/7 | `.dividends` → `{}` | **non** | non |
| `price_target` | 0/7 | normalizer → `[]` | **non** | non |
| `profile` | 0/7 | `.info` **brut, ~170 clés** | — | non (cf. 1.2) |
| `analyst_estimates` | **2/7** | 2 exercices contre 10 | — | non (cf. 1.2) |

Les trois « non » du milieu gardent FMP en tête bien qu'il soit mesuré à 0/7 :
c'est le **cache négatif** qui y paie l'addition. Les faire reculer aurait
demandé de changer la sémantique de trois fetchers de `app/routes/ticker.py` —
donc un contrat servi (« 200 avec une liste vide quand personne ne couvre le
titre », verrouillé par un test) — pour gagner ce que le cache négatif gagne
déjà.

### 1.2 Les deux têtes FMP conservées, et leur mesure

- **`profile`** — seule famille où le payload FMP est **normalisé** (36 clés)
  quand le repli sert `.info` **brut** (~170 clés, non normalisé,
  `AUDIT_DATA.md` §1.1). Et deux mesures se contredisent : « seul
  `/stable/profile` répond partout » (14/09) contre 0/7 (18/09). Deux mesures
  contradictoires ne justifient pas de fermer la porte, elles justifient de ne
  plus payer pour la garder ouverte — ce que fait le cache négatif.
- **`analyst_estimates`** — la seule famille que la mesure défend : **2/7 à
  froid**, contre 0/7 partout ailleurs. Et quand FMP répond, il sert **10
  exercices** là où le repli yfinance en sert **2**, EBITDA et résultat net
  compris. Une source deux fois sur sept mais cinq fois plus profonde vaut sa
  place en tête.

### 1.3 Autres déplacements

- **`ohlcv`** recule pour une raison qui lui est propre, en plus du 0/7 :
  quand FMP répond, il **ignore `period`**. Mesuré : `/ohlcv?period=1y` sur AAPL
  sort à **206 Ko** par FMP contre **48 Ko** par yfinance, 4,3× pour la même
  question.
- **`holders`** — FMP retiré de `ROUTING_POLICY`, et il n'y avait rien à
  recâbler : `app/services/holders.py` ne l'appelle plus depuis sa v2
  (« Restricted Endpoint », 100 % d'échec). L'entrée décrivait une chaîne que
  personne ne parcourt. Une des trois divergences de `AUDIT_DATA.md` §4.6 se
  referme ici, une deuxième avec `ohlcv_daily` (cf. §3) ; la troisième (`quote`
  et son client Finnhub câblé mais non utilisé) reste ouverte.
- **`news`** — TwelveData retiré (cf. §5).

---

## 2. Cache négatif FMP — trois espèces, jamais confondues, et la panne dehors

`FMPService._get` n'écrivait dans le cache qu'**après** tous ses garde-fous : ni
un 402, ni un 404, ni un corps vide ne laissaient de trace. Un refus coûtait un
appel **par requête**.

| espèce | ce que FMP a dit | exception rejouée | TTL |
|---|---|---|---|
| `refused` | 400, 402, 403, 405, 410, `Error Message` (« Legacy Endpoint », « Restricted Endpoint ») | `SourceUnavailableError` | **6 h** |
| `not_found` | 404 — symbole inconnu de FMP | `TickerNotFoundError` | **6 h** |
| `empty` | 200 avec un corps vide | `DataIncompleteError` | **1 h** |
| *panne* | erreur réseau, timeout, **429**, **5xx**, corps non-JSON, **401** | levée, **rien n'est mémorisé** | — |

**Trois choses distinctes, et les confondre coûterait trois fois.** Rejouer les
trois sous une seule exception ferait mentir les chaînes : `try_sources`
distingue « au moins une source a dit introuvable » de « toutes ont échoué »
pour choisir entre 404 et 503. Et cacher une panne comme un refus
transformerait une coupure de trente secondes en source éteinte six heures,
sans que rien dans la réponse ne dise pourquoi.

**401 est une panne, pas un refus** : une clé invalide est un problème de
configuration, et le figer six heures ferait survivre l'erreur à sa correction.
**403 est un refus** : c'est le statut de « Restricted Endpoint ».

### Quatre points de mise en œuvre, chacun sur une raison

1. **Clé dans un sous-namespace réservé** — `fmp:NEG:{NAMESPACE}:{SYMBOLE}`, un
   segment de plus que la clé positive. Un refus écrit sous la clé du succès
   serait relu comme une réponse.
2. **Granularité (endpoint, symbole)** — FMP refuse `analyst-estimates` sur EOG
   et le sert sur ADBE le même jour. Un cache par endpoint éteindrait la source
   pour tout le monde sur le refus d'un seul titre.
3. **Lu APRÈS le cache positif** — un succès mémorisé l'emporte toujours sur un
   refus plus ancien.
4. **Un succès EFFACE le refus** — et ce n'est pas décoratif : les deux TTL ne
   sont pas ordonnés (`quote` positif vaut 60 s, le refus 6 h). Sans cet
   effacement, un succès obtenu par `bypass_cache` serait suivi, une minute plus
   tard, du rejeu d'un refus que la source ne fait plus.

`bypass_cache` suit la **même asymétrie** que le cache positif : il saute la
lecture du refus, jamais son écriture. Le job de snapshot constate lui-même
qu'un refus tient encore ; l'API n'a aucune raison de le revérifier vingt fois
par heure.

**Sans Redis, rien n'est mémorisé et rien ne casse** — on retombe exactement
sur le comportement d'avant.

---

## 3. Première vraie redondance sur les prix : TwelveData est branché

`twelvedata.get_time_series` était **écrite et jamais appelée**
(`AUDIT_DATA.md` §1.4), pendant que `ROUTING_POLICY["ohlcv_daily"]` la déclarait
dans la chaîne. Elle y est maintenant, en **dernière** position, sur
`/ticker/{s}/ohlcv?timeframe=1day` — US **et** international.

**La forme cible n'est pas FMP, et c'est un choix mesuré.** `/ohlcv` est déjà
une famille dont la forme dépend de la source (`AUDIT_DATA.md` §1.1 : FMP rend
`date/open/…`, yfinance rend `Date/Open/…`). Depuis ce chantier, yfinance est en
tête : la forme que les consommateurs lisent réellement est la sienne, et c'est
celle qu'on imite — `Date`, `Open`, `High`, `Low`, `Close`, `Volume`, ordre
**ascendant**, floats. Normaliser vers FMP ferait ressembler le troisième repli
à une source que le premier n'imite pas.

Trois traits de la source, **mesurés avant d'écrire le normalizer** : valeurs en
**chaînes**, ordre **descendant**, ni `Dividends` ni `Stock Splits`. L'ordre est
le piège : `parse_closes` et `close_at_or_before` supposent tous l'ordre
croissant, et une série servie à l'envers ferait de `closes[-1]` le point le
plus vieux **sans qu'aucune garde ne le voie**.

**Ce que cette série n'est pas, et il faut le savoir** : TwelveData sert une
série ajustée des **splits** et pas des dividendes, sans paramètre d'ajustement
sur le plan gratuit. La voie yfinance, elle, sert un **rendement total**
reconstruit. Les deux ne répondent pas à la même question ; `source` dans
l'enveloppe est ce qui le dit, et c'est pourquoi ce repli est **dernier** — il
ne sert que là où aucune série de rendement total n'existe.

**Budget : `TD_LIMITER`, 4 requêtes/minute de débit, rafale 4.** Pire cas GCRA
sur 60 s = `rafale + débit × 60` = **8**, le plafond du plan à la requête près.
C'était le seul fournisseur à plafond publié sans budget câblé, alors que le
dépôt en a un par régulateur. **Il borne la minute, jamais le jour** : les 800
crédits sont tenus par la position en fin de chaîne et le cache de 24 h.

**Limite nommée** : TwelveData n'emploie pas les suffixes Yahoo (`AIXA.DE` s'y
écrit `AIXA` + `exchange=XETR`), et la couverture internationale n'a pas pu être
mesurée. Le repli rendra `None` sur un symbole non reconnu — le comportement
d'avant, pas une régression. Un mapping suffixe → `exchange` est un chantier
séparé, et il demande une mesure avant d'être écrit.

---

## 4. Récupération groupée pour la watchlist : ÉCRITE, MESURÉE, ABANDONNÉE

`yf.download(tickers, group_by="ticker")` est présenté partout comme « un appel
pour N titres ». **Il ne l'est pas** : `yfinance.multi.download` appelle
`_download_one` **par ticker** dans un pool de
`min(len(tickers), cpu_count() * 2)` threads. Il n'y a pas d'endpoint Yahoo
groupé derrière.

Mesuré sur 25 titres, un an, **processus neufs et cache vide**, trois
répétitions alternées :

```
per-ticker (code actuel, 8 en vol)   1,012   0,988   1,084  s
yf.download groupé                   1,023   1,112   1,133  s
```

**Aucun gain**, et le groupé est marginalement plus lent. Le 4,2× du premier
essai était un artefact : les deux mesures partageaient un processus, et le
groupé passait en second, caches chauds.

Ce que le groupé aurait coûté en regard de ce zéro : un **second namespace de
cache**, obligatoire parce que `yf.download` rend un index **sans fuseau**
(`'…T00:00:00'` contre `'…T00:00:00-04:00'`) et convertit en float32
(`Adj Close` 237.0045166015625 contre 237.00450134277344) — deux contenus
différents ne partagent pas une clé — **plus** un repli per-ticker pour les
symboles qu'un lot laisse vides. Deux chemins et deux caches pour 0 %.

Le chiffre de « ~4,5 s à froid pour 10 lignes » qui motivait ce chantier
appartient à **`watchlist_metrics`** (25 titres, `.info` + GARCH), pas à
`/watchlist`, dont la Phase 0 mesurait déjà **0,44 s pour 25 titres**. Il n'y
avait pas de temps à récupérer ici.

**Ce qui reste, et qui vaut pour tout futur chantier de ce genre** : sur fixture
réelle, quatre places, un an de séances, les **enregistrements diffèrent** mais
les **lignes de watchlist servies sont identiques** — parce que la watchlist ne
lit que `Date` (au jour près) et `Close`, et que `yf.download` garde **minuit
LOCAL**, pas minuit UTC (aucun décalage d'un jour sur XETRA ni à Londres ;
`ignore_tz=False`, lui, en fabrique un). Fixtures et test conservés : c'est le
temps qui a tranché, pas la justesse, et le jour où un vrai endpoint groupé
existera, la question de la forme est déjà réglée.

`WATCHLIST_SHAPE_VERSION` n'est pas bumpée — rien n'a changé.

---

## 5. Ménage mesuré

**`twelvedata.get_news` est supprimée et sort de la chaîne `news`.** Elle
interrogeait `/quote` — pas un endpoint news, `/quote` — brûlait un crédit et
rendait `[]` quoi qu'il arrive. Mesuré en production avant retrait :

```
GET /ticker/AIXA.DE/news  ->  {"source":"twelvedata","data":[],...}
GET /ticker/RIO.L/news    ->  {"source":"twelvedata","data":[],...}
```

Deux défauts en une ligne : un crédit payé pour rien, et **un nom de source posé
sur une liste vide**, ce que `tests/test_source_never_lies.py` interdit ailleurs.
La même requête rend maintenant `source: "none"` — c'est la vérité, et elle ne
coûte rien. **Rien n'est mis à la place** : `yfinance.get_news` existe mais
n'est pas câblé dans cette route, et l'écrire dans la politique sans l'y brancher
reproduirait le défaut qu'on referme.

**Sept des huit méthodes mortes de `AUDIT_DATA.md` §1.4 sont supprimées**,
vérifiées une par une par `grep` sur `app/`, `tests/` et `scripts/` — zéro
appelant :

| supprimée | module |
|---|---|
| `get_key_metrics` | `fmp.py` |
| `get_institutional_positions_summary` | `fmp.py` |
| `get_news_sentiment` | `finnhub.py` |
| `get_recommendation_trends` | `finnhub.py` |
| `get_insider_transactions` | `finnhub.py` — **la version Finnhub seulement** |
| `get_statistics` | `twelvedata.py` |
| `get_major_holders` | `yfinance_service.py` |

**La huitième n'est pas morte, elle est ressuscitée** : `get_time_series` est
maintenant dans la chaîne OHLCV (§3).

Le faux positif à connaître, et il était déjà nommé dans l'audit :
`get_insider_transactions` a un appelant (`ticker.py:739`), mais c'est celui de
**yfinance**, pas celui de Finnhub. Seul le second est supprimé.

---

## 6. Préchauffage de la macro étendue

Les 7 groupes de `/macro/us/extended` à froid coûtent **63 appels FRED et
28,7 s** d'attente imposée par `FRED_LIMITER`. Le front charge groupe par
groupe, l'outil MCP exige 1 à 3 groupes — deux bornes posées sur l'appelant. Il
restait le cas qu'aucune ne couvre : **le premier visiteur après expiration
paie tout**, sur une page qui répondait en 0 s la minute d'avant.

Une tâche de fond (`app/services/macro_prewarm.py`) réchauffe **un groupe à la
fois**, espacés de 20 s, en balayage toutes les 15 min, premier départ 30 s
après le boot.

**Quand tout est chaud, elle ne coûte AUCUN appel sortant** :
`get_extended_group` passe par `get_series_history`, qui lit le cache de chaque
série avant d'appeler FRED. Un balayage sur cache chaud, ce sont 63 lectures
Redis. Seul le groupe réellement expiré est repayé, et il l'est **avant** qu'un
visiteur ne le demande. C'est cette propriété qui rend le balayage fréquent
gratuit — et qui explique pourquoi le cycle est de 15 min et pas de 6 h.

**Quatre gardes, aucune décorative :**

1. **Redis absent ⇒ ne démarre pas.** Sans cache, ce n'est plus un
   préchauffage : c'est un client automatique qui consomme le budget FRED sans
   que personne ne lise le résultat.
2. **Clé FRED absente ⇒ ne démarre pas**, et l'application démarre comme avant.
   Sinon la tâche écrirait `fred_key_missing` en boucle sans émettre un appel.
3. **Le démarrage n'attend jamais** : la tâche est **créée**, pas attendue. Un
   `await` retarderait le healthcheck Railway, qui redémarre le service en
   boucle quand il échoue.
4. **`CancelledError` est relevée, jamais avalée.** Une tâche qui attrape sa
   propre annulation empêche le shutdown de se terminer, et Railway finit par
   tuer le process — un arrêt propre devenu brutal, par excès de robustesse.
   L'annulation a lieu **avant** la fermeture des clients httpx, et le
   `lifespan` attend la fin réelle de la tâche.

Séquentiel et non `gather` : sept groupes lancés ensemble, ce sont 63 appels
d'un coup dans `FRED_LIMITER`, donc 28,7 s pendant lesquelles un vrai visiteur
passe derrière. **`FRED_LIMITER` n'est pas touché** : son pire cas sur 60 s
(110 contre un plafond de 120/min) est la seule chose qui tienne le plafond.
On borne l'appelant, on ne desserre pas le budget — et une tâche de fond est un
appelant comme un autre.

`MACRO_PREWARM_ENABLED=0` la désactive sans déploiement de code.

---

## 7. Alertes de péremption — `/api/v1/health`, bloc `freshness`

Quatre jeux sont rebâtis par des scripts lancés à la main (ou par un cron
Railway jamais confirmé), et **rien n'avertissait qu'ils dataient**. La seule
trace était une `snapshot_date` au fond d'un payload de screener : visible par
celui qui la cherche, invisible par celui qui ne sait pas qu'il faut la chercher.

> **Post-scriptum du 2026-09-18 — trois choses de ce § ont bougé**, et le texte
> reste tel qu'il a été écrit. (1) Le cron d'estimations **est confirmé** : il
> tourne sur un service Railway dédié, configuré hors dépôt, et sa
> configuration exacte est retrouvée dans `docs/phase0/scheduled-refreshes.md`
> §1. (2) Le seuil `universe` passe de **90 à 100 jours** : un trimestre
> calendaire dure jusqu'à 92, donc 90 aurait crié la veille de chaque exécution
> normale une fois la cadence trimestrielle posée. (3) Un cinquième jeu rejoint
> le bloc, `discovery_metrics_market` (4 jours). Décision :
> `docs/scheduled-refreshes.md`.

> **Correctif du 2026-10-10 — le tableau ci-dessous était resté FAUX sous un
> post-scriptum qui le corrigeait en prose.** Le §(2) ci-dessus annonce le
> passage de 90 à 100 jours depuis le 2026-09-18 ; la ligne `universe` du
> tableau annonçait toujours 90, et c'est elle qu'on lit. **Une correction en
> prose au-dessus d'un tableau faux laisse le tableau faux** — le lecteur prend
> la cellule, pas l'astérisque, exactement comme pour le chiffre servi de
> `/screener`. Le tableau porte maintenant la valeur du code
> (`config.FRESHNESS_MAX_AGE_DAYS`), et il n'énumère plus un effectif de jeux :
> ils étaient quatre quand ce § a été écrit, **huit au 2026-10-10**, et un
> effectif se périme.

| jeu | seuil | pourquoi celui-là |
|---|---|---|
| `universe` | **100 j** | instantané FinanceDatabase ; la liste des cotées bouge lentement, mais au-delà d'un trimestre radiations et introductions se sont accumulées assez pour que `/peers` et le screener servent un univers qui n'existe plus. **100 et pas 90** : le job est trimestriel (`0 1 1 1,4,7,10 *`) et un trimestre calendaire va jusqu'à **92 jours**, donc 90 criait la veille de chaque exécution normale. Le budget qui reste pour l'âge de la tranche amont la plus vieille le jour de l'ingestion est donc de **8 jours**, et un test le vérifie désormais sans aucun nombre en dur (`docs/universe-withdrawn-upstream.md` §5) |
| `thirteenf_breadth` | **165 j** | trimestriel, **plus** le délai de publication des jeux structurés SEC (~65 j après la clôture). 92 + 65 = 157, arrondi. Un seuil trimestriel nu crierait à chaque trimestre pendant deux mois |
| `financial_metrics` | **120 j** | même cadence trimestrielle, calée sur la saison des 10-K, mais sans délai de publication propre (le bulk est republié quotidiennement) |
| `analyst_estimates_capture` | **3 j** | job quotidien à 22:00 UTC ; un consensus bouge d'un jour à l'autre. 3 jours couvrent un week-end plus une exécution manquée. C'est le seul des quatre dont le cron n'a jamais été confirmé — donc celui où l'alerte a le plus de chances de servir |

**Lecture seule, aucune écriture, aucun cron** : un `SELECT max(snapshot_date)`
par table, à la demande. Un booléen de péremption stocké serait faux dès le
lendemain et demanderait un job pour le retourner — même arbitrage que
`halal_status`, où l'état est DÉRIVÉ à la lecture et jamais stocké.

**Le seuil est SERVI à côté de l'âge**, jamais seulement le verdict : un lecteur
qui ne partage pas le seuil d'un jeu doit pouvoir juger lui-même — et le relire
dans la réponse (`max_age_days`) plutôt qu'ici, puisque ce document ne connaît
que sa propre base. Servir
« périmé » sans dire à partir de quand serait un verdict, et le dépôt sert des
mesures.

**`stale: null` n'est pas un `false` timide.** Table vide (`no_rows`), table
illisible (`table_unreadable`) ou base absente (`database_unreachable`) ne
disent pas qu'un jeu est frais — ils disent qu'on n'a pas pu regarder. Et le
bloc **dégrade au lieu de faire tomber le healthcheck** : Railway redémarre en
boucle un service dont le healthcheck échoue, donc un bloc d'observabilité ne
doit jamais pouvoir le faire tomber.

`transactions` n'y est pas : c'est la seule table **non reconstructible** du
dépôt, elle n'a pas de `snapshot_date`, et une transaction ancienne n'est pas
une transaction périmée.

Servi **sans `?deep`** : il ne coûte aucun appel sortant.

---

## 8. Ce que ce chantier n'a PAS fait

- **Aucun outil MCP ajouté** (57 inchangés), aucun compteur épinglé touché.
- **Aucune version de forme bumpée** : aucun payload caché ne change de forme
  ni de contenu. Le cache négatif vit dans un **namespace neuf**, donc il
  s'invalide par construction et n'a pas de version à porter.
- `app/routes/ticker.py` est touché en **trois endroits seulement** : un
  paramètre `extra_funcs` sur `_route` (c'était la signature à trois sources qui
  empêchait `ROUTING_POLICY["ohlcv_daily"]` d'être suivi), le fetcher TwelveData
  de `/ohlcv`, et le retrait du builder `_td` de `/news` devenu mort.
- **La divergence `quote` de `AUDIT_DATA.md` §4.6 reste ouverte** : le client
  Finnhub est câblé et la famille `quote` ne l'utilise pas. Le brancher demande
  un normalizer Finnhub → forme FMP, et une mesure de sa couverture — un
  chantier, pas une ligne de configuration.
- **La couverture internationale de TwelveData n'est pas mesurée** (cf. §3).
- **`/earnings-calendar` et `/earnings-surprises` ne sont pas touchés** : leurs
  chaînes vivent dans `app/services/earnings_routes.py`, partagé avec le panneau
  watchlist, et les réécrire ailleurs ferait diverger le statut
  `confirmed`/`estimated`. FMP y est mesuré à 0/7 à froid sur
  `earnings-surprises` — déplacement à faire dans ce module-là.
