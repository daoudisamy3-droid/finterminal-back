# Le multiple COURANT se calcule sur la dernière séance CLOSE

**Périmètre livré** : le prix du multiple courant est borné à la dernière
séance close, horloge de New York, au point UNIQUE où ce prix est choisi
(`relative_valuation.capitalisation`, branche `at="latest"`). Deux sites
d'appel en bénéficient, servant **deux routes et onze émetteurs par appel**.
Aucun outil MCP ajouté, aucun TTL modifié, aucune route touchée, aucune
nouvelle règle de bordure créée.
**Branche** : `fix/current-multiple-partial-candle`. **Base** : `main` =
`24a798f` (après #162 et #163).
**Rapport de mesures** : `docs/phase0/multiple-courant-cloture.md` (2026-10-11).
**Sonde** : `scripts/measure_current_multiple_close.py`, mode positionnel.
**Tests** : `tests/test_current_multiple_close.py`.

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. Le défaut, et pourquoi ce n'est pas une date

`app/services/relative_valuation.py`, branche `at == "latest"` :

    if at == "latest":
        close_date, close = closes[-1]

**Sans aucune bordure.** Ce n'est pas une date qui est servie, c'est un
**PRIX** : de lui découlent, en élasticité exactement 1:1, la
**capitalisation** et **trois multiples courants** — P/E, P/FCF, P/B — donc
leurs **percentiles**. Mesuré sur `MPWR` avec le chemin intraséance réel du
09/10/2026 (bougies 1 h) :

| instant | prix | capitalisation (USD) | P/E | écart P/E |
|---|---:|---:|---:|---:|
| **SERVI (vraie clôture)** | 1 386,2900 | 66 371 408 200 | 106,7952 | — |
| 09:30 | 1 375,3550 | 65 847 870 400 | 105,9528 | −0,8424 |
| **10:30** | **1 361,0050** | **65 160 836 619** | **104,8473** | **−1,9479** |
| 15:30 | 1 385,2800 | 66 323 051 963 | 106,7174 | −0,0778 |
| BORNÉ (clôture du 08/10) | 1 369,8000 | 65 581 916 938 | 105,5249 | −1,2703 |

**Erreur relative max sur le P/E : 1,824 %. Écart max de capitalisation :
1 210 571 581 USD (1,21 Md).** Le tout sous l'étiquette `price_series:
"close_split_adjusted_only"`, un champ nommé `price_close_split_adjusted` et
un `price_date` qui porterait la date du jour.

**`ev_ebitda` n'est PAS 1:1**, et la nuance est une mesure : l'écart passe
intégralement dans la valeur d'entreprise, donc le multiple absorbe la dette
nette. Son EV bouge 1:1 en montant, son multiple non. Trois multiples, pas
quatre.

---

## 1. Ce que #163 avait DÉJÀ refermé, et ce qu'elle disait ne pas refermer

#163 a mis la séance dans le namespace de cache de la série quotidienne
(`yfinance:HISTORY_…_SESSION_<date>:<symbole>`). **Contamination inter-séance
128 → 0.** `relative_valuation` en est un consommateur INDIRECT — il lit
`closes` depuis le payload de `relative_value` — donc il en bénéficie sans
rien faire : **une bougie partielle d'HIER ne traverse plus la nuit.**

`docs/bougie-partielle-cache.md` écrit elle-même ce qu'elle ne ferme pas :
« Elle ne ferme PAS le fait qu'une bougie partielle soit servie **pendant sa
propre séance**. »

**Et c'est là que la mesure a déplacé le chantier.** Ces deux routes cachent
leur payload **24 h sous une clé qui ne porte AUCUNE date de séance** :

    relative_valuation:MPWR:V2          TTL 86 400 s
    relative_valuation_peers:MPWR:V2    TTL 86 400 s

À comparer aux **quatre** payloads dérivés que #163 recensait, qui la portent
tous : `portfolio:risk:{version}:{cutoff}:{empreinte}`,
`ticker:volatility:{…}:{cutoff}`, `ticker:volatility_cones:{…}:{cutoff}`,
`valuation:{kind}:{…}:{session}:{signature}`. **Ces deux-ci sont la
cinquième et la sixième, et ce sont les seules muettes.**

Conséquence, et c'est le mécanisme exact de #163 remonté d'un étage :
**#163 a mis la séance dans la clé de la SÉRIE, pas dans celle du MULTIPLE qui
en dérive.** Un défaut de cache à 10:30 ET y gèle le prix d'une barre non
close et le sert **86 400 s** — les 390 minutes d'exposition d'une séance en
redeviennent 1 440. La clé de #163 protège bien la série ; elle ne peut rien
pour un payload dérivé qui n'a pas sa propre clé datée.

**Le reste d'exposition n'est donc PAS nul**, et la mesure qui le dit est le
périmètre lui-même : `_require_us_coverage` impose `^[A-Z]{1,5}$`, donc
**100 % des symboles servis par ces routes sont des lignes américaines** — les
seules sur lesquelles #163 mesure **0** lecture résiduelle, parce que la
rotation de sa clé tombe à 16:00 EDT, exactement à la clôture. Les 78 lectures
résiduelles de #163 vivent toutes sur `6525.T`, `ISDW.L` et `AIXA.DE`, qui ne
sont servies par aucune de ces trois routes. **Les deux mesures ne portent pas
sur la même grandeur** : #163 compte ce qui est servi APRÈS la clôture,
celle-ci compte ce qui est servi PENDANT la séance puis figé 24 h.

---

## 2. L'ARBITRAGE : exclure comme `risk` et `watchlist`, pas nommer comme
`/ticker/ohlcv`

Le dépôt a tranché deux fois dans un sens et une fois dans l'autre. Voici
pourquoi c'est le premier qui s'applique, **et c'est une mesure qui le dit,
pas une préférence**.

### 2.1 Les trois noms servis promettent déjà une clôture

Imprimés depuis le payload réellement servi :

    price_basis.price_series                          = "close_split_adjusted_only"
    current.market_value_of_equity.price_close_split_adjusted
    current.market_value_of_equity.price_date          (et `as_of`, sa copie)

Trois noms, un seul objet. `/ticker/ohlcv` peut NOMMER sa bougie partielle
parce que **le produit qu'il sert EST la série de barres** : la barre en cours
est la chose demandée, et `partial_candles` la désigne. Ici le produit est un
**scalaire dérivé** — un multiple et son percentile — qu'aucun consommateur
n'a demandé en version intraséance. Renommer trois champs servis pour
autoriser une barre non close, c'est changer le contrat de deux routes pour
rendre honnête un chiffre dont personne n'a l'usage.

### 2.2 Et surtout : NOMMER ne peut pas rester vrai sous ce cache

C'est l'argument décisif, et il est mesuré. Supposons qu'on nomme au lieu
d'exclure, par exemple `price_state: "intraday"` à côté de `price_date`. Le
payload est caché **24 h sans séance dans la clé**. Une heure après la
clôture, l'étiquette « intraséance » devient **fausse** — et elle reste fausse
jusqu'à expiration du TTL. **Un nom ne reste vrai que si quelque chose le fait
expirer avec son objet.** Exclure reste vrai sans rien faire expirer : une
clôture close le demeure.

C'est exactement ce que #158 → #159 a payé une fois : un TEXTE changé sans
bump est resté sept jours en cache. Nommer ici reviendrait à créer un texte
qui se périme tout seul en quatre heures.

### 2.3 Un jour de retard contre un prix qui n'a jamais clôturé — chiffré

| | multiple à un jour de retard | multiple sur une barre non close |
|---|---|---|
| ce qui est faux | la fraîcheur | la VALEUR |
| visible dans le payload | OUI, `price_date` le dit | non : la date est juste, le prix non |
| amplitude mesurée | ±1,190 % (MPWR, 08 vs 09/10) | jusqu'à 1,824 % dans la MÊME séance |
| reproductible | oui : fonction de (`price_date`, composition) | non : change d'une requête à l'autre |
| détectable par un lecteur | oui, en lisant une date | non |

L'amplitude du retard et celle de la barre partielle sont du même ordre
(1,19 % contre 1,82 %) — **donc l'arbitrage ne se gagne pas sur la taille de
l'erreur, il se gagne sur sa LISIBILITÉ et sa REPRODUCTIBILITÉ.** Un retard
nommé par `price_date` est une information ; un prix qui n'a jamais clôturé
sous une étiquette de clôture est un chiffre faux qui ne se voit pas. C'est la
doctrine de `/portfolio/risk` depuis toujours (« `as_of` est la dernière
séance close ») et de `/watchlist` depuis #162 (« un jour de retard nommé vaut
mieux qu'un prix d'aujourd'hui sous un nom de clôture »).

---

## 3. LA RÈGLE : la troisième du dépôt, réemployée et non recréée

### 3.1 Pourquoi pas la règle calendaire de #162

`watchlist.session_cutoff` retire toute séance datée du jour UTC. Elle n'a
aucune table d'heures de clôture **parce que la watchlist sert des lignes de
quatre fuseaux et refuse un second appel réseau par titre**. Ici la contrainte
n'existe pas : la gate rend la population entièrement américaine, et New York
est tabulée dans `_MARKET_CLOSE_LOCAL`.

**Mesuré heure par heure sur une séance** (sonde, sous-mesure `bordure`) : les
deux règles **divergent 4 h sur 24**, exactement la fenêtre 16:00 ET → 00:00
UTC. Appliquer la règle de #162 coûterait donc **4 h de retard de plus par
séance en heure d'été, 3 h en heure d'hiver**, pour zéro gain : il n'y a pas
une seule ligne non new-yorkaise à protéger.

### 3.2 Pourquoi `valuation.current_session` est le bon précédent

`app/services/valuation.py` porte déjà cette règle, avec **exactement cette
justification écrite** :

> C'est la gate `_require_us_coverage` qui autorise le raccourci : les deux
> routes n'acceptent que des symboles `^[A-Z]{1,5}$`, donc des lignes cotées
> aux États-Unis […] Demander son fuseau à la source pour retrouver New York
> coûterait un appel avant même de regarder le cache.

Elle sert `/cost-of-capital` et `/dcf`, sous la MÊME gate. **Le dépôt a donc
déjà TROIS règles de bordure, et la troisième est la nôtre.** Ce lot n'en crée
pas une quatrième : `relative_valuation.price_cutoff` délègue à
`risk.last_closed_session_date` comme elle, et son docstring dit pourquoi.

### 3.3 Pourquoi un import, et pourquoi PAS celui qu'on attendait

`relative_valuation` est un module de **logique pure**. Il importe
`last_closed_session_date` — une fonction d'**horloge**, sans cache, sans
réseau, sans base — et **pas** `valuation.current_session`, qui vit dans un
orchestrateur portant son propre cache : un module pur ne dépend pas d'un
module qui écrit dans Redis. Le symbole importé est le même, le sens de la
dépendance est tenu.

Absence de cycle vérifiée comme #163 l'avait fait pour `yfinance_service →
risk` : `risk` importe `option_chain`, `risk_metrics`, `ticker_mapping` et
`total_return`, dont aucun n'importe `relative_valuation` ni
`relative_value`. L'import est acyclique, et la suite complète le confirme.

### 3.4 Ce que la règle coûte, nommé et non réparé

Le seuil de New York est à **16:00 PILE**, quand le commentaire du dépôt
(`risk.py:272-276`) mesure lui-même un dernier print régulier à **16:00:03**.
**Trois secondes par séance** où la barre peut encore bouger d'un print.
L'autre asymétrie de la table est du même genre : un fuseau **invalide**
retombe sur New York, un fuseau **valide mais non tabulé** retombe sur
« hier » — le nom cassé est traité **moins** prudemment que le nom correct
inconnu. **`_MARKET_CLOSE_LOCAL` n'est pas élargie par ce lot** : c'est un
autre chantier, et employée ici la table n'approxime rien, la place étant
tabulée.

---

## 4. Le bord du PERCENTILE : trois ACTIFS sur quatorze, et le brief disait un
seul conditionnel

Le brief de ce chantier posait que le percentile est un bord **conditionnel**,
sur la base d'une mesure juste : il faudrait **−5,5617 %** sur le P/E de MPWR
pour quitter 100, et l'amplitude intraséance mesurée sur MPWR est de
−2,826 %/+3,077 %. **Généraliser cette mesure était l'erreur.**

Panel NOMMÉ et DIMENSIONNÉ : les **cinq lignes US de la watchlist réelle**
(MPWR, RS, ARDX, KEX, TTAN), relues en production le 11/10/2026 avec leur
distribution COMPLÈTE. **14 multiples y portent un percentile servi.** Seuil
exact contre amplitude intraséance réelle **de même signe** :

| symbole | multiple | pct servi | seuil franchissant | amplitude réelle | bord |
|---|---|---:|---:|---:|---|
| **ARDX** | **pb** | 50,0 | **+0,0273 %** | +1,687 % | **ACTIF** |
| **KEX** | **pe** | 73,3 | **−0,0109 %** | −1,340 % | **ACTIF** |
| **MPWR** | **pfcf** | 93,8 | **+1,5318 %** | +3,077 % | **ACTIF** |
| MPWR | pe | 100,0 | −5,5617 % | −2,826 % | conditionnel |
| RS | pe | 100,0 | −23,5972 % | −0,369 % | conditionnel |
| TTAN | pfcf | 0,0 | +7,9212 % | +3,604 % | conditionnel |
| … | | | | | 11 conditionnels au total |

**Trois des quatorze percentiles servis sont des bords ACTIFS**, et le plus
serré bascule pour **trois centièmes de pourcent**. Ce qui le décide n'est pas
la volatilité du titre — c'est la **DISTANCE à la barre voisine de sa propre
histoire**, qui ne se devine pas.

**Les deux faits cohabitent, et le même émetteur les porte tous les deux** :
le P/E de MPWR est conditionnel (−5,56 %) quand son P/FCF est actif
(+1,53 %). On ne généralise donc ni dans un sens ni dans l'autre : « aucun sur
le panel mesuré » ne veut pas dire « jamais », et « actif sur trois multiples »
ne veut pas dire « toujours ».

**Pourquoi cette mesure a coûté une relecture complète** : un percentile à 0
ou à 100 a son seuil DANS les champs servis (`min`/`max`). Un percentile
strictement entre les deux ne l'a pas — `min`/`q1`/`median`/`q3`/`max` ne
donnent pas la barre voisine. Sur les 14 cas, **8 sont intérieurs**, et
**les trois bords actifs sont TOUS dans ces 8**. Une mesure bornée aux
quantiles servis aurait conclu « aucun bord actif », et se serait trompée
trois fois.

---

## 5. Ce qui N'est PAS touché, et chaque abstention a sa mesure

### `/ticker/shareholder-returns` n'est PAS une route affectée

Le brief la comptait parmi les deux. **Mesuré par observation des appels** (19
appels à `capitalisation`, `at` ne prenant qu'une seule valeur,
`fiscal_year_end`) : elle ne croise **aucun** prix courant. Son seul contact
avec la série est `market_data.history_end`, un en-tête décalé de +1 jour qui
ne borne aucun calcul en aval. Elle reçoit la borne pour que `price_basis`
nomme la même règle que les deux autres, et un test verrouille que son
contenu ne bouge pas.

### L'Altman Z de `/ticker/quality` est INATTEIGNABLE par ce défaut

`quality_scores.market_value_of_equity` borne par `bisect_right` sur la **fin
d'exercice** et refuse au-delà de `PRICE_MAX_GAP_DAYS = 7` jours. Vérifié sur
trois exercices d'AAPL : la clôture choisie est toujours antérieure ou égale à
la fin d'exercice. Une barre datée d'aujourd'hui n'est jamais candidate.
**`/ticker/quality` ne voit bouger que `history_end`.**

### `history_end` est NOMMÉ, pas corrigé

`quality.py:129` et `relative_value.py:139` ne tirent de la dernière ligne
qu'une **DATE**. C'est un en-tête, décalé de +1 jour, servi par trois routes,
lu en trois points du front, et il ne borne **aucun** calcul en aval. Le
borner changerait un champ servi pour rendre moins lisible ce que ce lot rend
plus lisible : **le payload porte désormais `history_end` (ce que la source a)
À CÔTÉ de `price_date` (ce qui a été choisi), et l'écart se lit au lieu d'être
masqué.** Un test verrouille cette coexistence.

### `app/routes/ticker.py` et `ohlcv_intervals.py` : intacts

`/ticker/ohlcv` ne borne pas À DESSEIN. Le défaut réel qui s'y trouve —
`partial_candles(rows, "1d", …)` **lève** `ValueError: intervalle sans
seau : 1d`, et la branche `1day` ne porte aucun bloc alors que la description
MCP promet que « le bloc `partial_candles` la nomme » — est **nommé et non
corrigé**. Lot à part.

### Les trois `parse_closes` ne sont pas fusionnés

Refus sur mesure, déjà écrit par #163 : leurs TYPES disent trois questions
différentes. Ce lot n'en touche aucun — il n'en appelle même aucun, le prix
passant par `quality._closes` puis `normalise_market`.

### `markets_enrichment.py` est hors défaut

Il ne consomme pas la série de `get_history` (il passe par
`_sync_fetch_market_history`, qui n'écrit aucun namespace `history_*`) et il
nomme son champ `price`, pas `last_close` : aucun écart entre le nom et la
chose.

### Un périmètre PLUS LARGE que le brief ne le croyait

Le brief annonçait que `market_data.status` peut valoir `"not_requested"`
(raison `no_domestic_share_count`), mesuré sur KEX. **C'est vrai de
`/ticker/quality`, pas de ces routes** : `relative_value._load_market` retire
le court-circuit « bilan non classé » et ne garde que le déposant non
domestique. Relevé en production le 11/10 : KEX sert `market_data.status:
"loaded"`, et c'est `market_value_share_basis` qui replie sur la moyenne
diluée avec `no_period_end_share_count`. **Le correctif couvre donc plus
d'émetteurs que prévu**, pas moins.

---

## 6. Les deux versions de cache sont bumpées, et la raison est écrite dans
les deux sens

`RELATIVE_VALUATION_CACHE_VERSION` **v2 → v3** et `PEERS_CACHE_VERSION`
**v2 → v3**.

**Pourquoi il FALLAIT bumper**, et c'est l'inverse de #163 : ici le **contenu
servi change** (le prix, donc la capitalisation, trois multiples et leurs
percentiles) **et la forme change** (`price_basis` gagne `session_boundary` et
`price_cutoff`). Et surtout, **l'invalidation n'est PAS structurelle** : ces
deux clés ne portent aucune date de séance, le TTL vaut 24 h, donc sans bump
tout ticker déjà chaud aurait servi l'ancien prix pendant toute cette durée.
C'est exactement #158 → #159.

**Deux constantes, deux décisions** — c'est la convention de ce module, et
elle a maintenant trois paliers d'histoire indépendants : `v2` côté pairs pour
le changement de critère de `/peers`, `v2` côté cœur pour l'arrivée de
`cik_source`, `v3` des deux côtés pour ce lot. Le bump des pairs n'est pas
cosmétique : `current_multiples` sert **onze émetteurs** par appel, donc les
médianes et les primes en % changent aussi.

**Ce qui n'est PAS bumpé** : aucun TTL, aucun namespace de série, aucune autre
version de forme. `CACHE_TTL` n'est touché par aucune ligne.

**Ce que ce lot ne fait PAS, et le nomme** : il ne met pas la séance dans ces
deux clés. Avec la borne, le payload redevient fonction de (`price_cutoff`,
composition) et le prix cessant de bouger en séance, le TTL de 24 h suffit —
une entrée écrite en séance porte désormais la clôture de la veille, ce que
`price_date` dit. Ajouter `cutoff` à la clé serait le choix structurellement
plus fort, mais il doublerait l'empreinte des deux caches, dont l'un coûte
15,1 s à froid pour dix pairs. **Arbitrage assumé, mesuré, nommable dans un
lot séparé.**

---

## 7. Le sort du test `tests/test_relative_valuation.py:516`

`test_the_current_multiple_uses_the_latest_close_not_the_fiscal_year_end`.

**Son intention survit à la bordure** — la dernière clôture reste la dernière
clôture, et ce qu'il interdit c'est de retomber sur la fin d'exercice. **Et sa
fixture ne tombe PAS**, contrairement à ce qu'on attendait : ses clôtures
s'arrêtent au 26/09/2025, soit plus d'un an avant la borne du jour, donc la
dernière ligne de la série reste éligible et le test reste vert sans qu'on y
touche.

**C'est le cas symétrique de `tests/test_portfolio_dca.py:490`, et il est
moins rassurant** : là, une épingle littérale était tombée sur un changement
qui n'avait rien à voir avec elle ; ici, un test survit à un changement qui
aurait dû le déplacer, et affirme désormais « la dernière ligne de la série »
quand le code sert « la dernière clôture éligible ». Il est donc **rouvert sur
son intention** — une ligne de plus, qui vérifie explicitement que la
dernière ligne de la fixture précède la borne, et un docstring qui dit
pourquoi. La garde elle-même vit dans `tests/test_current_multiple_close.py`.

**Deux autres épingles littérales sont, elles, réellement tombées** :
`test_the_peer_cache_version_was_bumped_when_the_peer_LIST_changed` épinglait
les deux constantes à `"v2"`. Son intention — « le bump obtenu pour le
changement de critère de `/peers` ne doit pas être défait » — est réécrite
comme telle, sans numéro figé.

---

## 8. Aucun chiffre neuf n'est SERVI

Le seul champ de valeur ajouté est `price_basis.price_cutoff`, une **date**,
au format ISO comme `price_date` et `as_of` qui l'entourent — pas en
jj/mm/aaaa, qui jurerait avec les deux champs voisins du même payload. Le seul
texte ajouté est `session_boundary`, une étiquette machine descriptive,
vérifiée sans mot de jugement par un test. Aucune description MCP, aucun
docstring de route, aucune note de payload ne gagne de nombre : il n'y a donc
aucun chiffre servi dont la mesure devrait être confrontée à `app.openapi()`
ou à `list_tools()`.

C'était l'option la plus simple, et le dépôt la préfère : **ne servir aucun
chiffre neuf.**

---

## 9. Aucun outil MCP, aucun compteur

Ce lot n'ajoute aucun outil. État inchangé : `mcp_tools_ticker` **38**,
`mcp_tools_data` **41**, global **80** par `build_server()`. Aucun compteur
épinglé ne bouge, et ce lot n'en épingle aucun — un compteur global mesure le
travail des autres chantiers.

---

## 10. L'exemplaire de la mesure

Tous les nombres de ce document sont rejouables :

    python -m scripts.measure_current_multiple_close all --out <f> --series <f>

La sonde est **positionnelle** (`mesure` est un argument positionnel, pas un
drapeau) : convention des trois plus gros `measure_*` du dépôt, et « pas de
septième convention » prime. Avec `--series` sur un JSON déjà constitué, cinq
des six sous-mesures n'émettent **aucun appel réseau**.

Détail complet, tableau par tableau : `docs/phase0/multiple-courant-cloture.md`.
