# Le chantier watchlist, clos — l'état des quatre PR et l'abandon de la PR 4

**Décision datée** : 2026-09-14.
**Périmètre** : le découpage en quatre PR de `docs/phase0/watchlist.md` §6.
**Mesures** : `docs/phase0/watchlist.md` (2026-09-13). Ce document porte des
**décisions** ; les mesures vivent là-bas, elles sont datées et **ne se
réécrivent pas**.
**Décisions des PR livrées** : `docs/watchlist.md`,
`docs/watchlist-paid-columns.md`, `docs/mcp-watchlist.md`,
`docs/watchlist-chart.md`.

---

## 1. L'état final des quatre PR

| PR du découpage | | où est sa décision |
|---|---|---|
| **PR 1** — la watchlist existe et se charge | **livrée**, #88 `84902e7` | `docs/watchlist.md` |
| **PR 2** — les colonnes payantes | **livrée**, #92 `21bf495` | `docs/watchlist-paid-columns.md` |
| **PR 3** — la courbe comparative | **livrée**, #94 `44b2a01` | `docs/watchlist-chart.md` |
| **PR 4** — le calendrier des publications | **ABANDONNÉE** | ce document, §2 et §3 |

**Surface servie au terme du chantier** — cinq routes sous
`/api/v1/portfolio/watchlist` (`app/routes/watchlist.py`) :

| route | ce qu'elle sert |
|---|---|
| `GET ""` | les six colonnes gratuites, un appel `history(1y)` par titre |
| `GET "/metrics"` | PER, rendement du dividende, volatilité GARCH |
| `GET "/chart"` | les séries base 100 sur un an, plus `^GSPC` |
| `POST ""` | ajouter un titre |
| `DELETE "/{symbol}"` | en retirer un |

Deux plafonds, qui ne mesurent pas la même chose et ne doivent pas être
confondus : `WATCHLIST_MAX_SYMBOLS = 100` (borne de fan-out sur un appel) et
`MAX_SERIES = 10` (plafond de lisibilité du graphe). Aucune troncature n'est
muette : `total` et `count` diffèrent, et le payload porte sa borne.

### Ce que le découpage a produit en plus de ses quatre PR

Trois chantiers non planifiés s'y sont greffés, et les taire donnerait un bilan
faux — deux d'entre eux sont nés d'un **incident** de ce chantier :

| | | |
|---|---|---|
| Phase 0 du DDL de `lifespan` | #89 `1cc4395` | ouverte parce que la PR 1 a créé la table `watchlist` **en production** depuis un poste de développement |
| Sortie d'`oauth_authorization_codes` de `_RECREATED_WHEN_EMPTY` | #90 `94a8306`, vérification `4a085b7` | preuve par OID de la recréation à chaque démarrage |
| Garde de la suite de tests | #91 `7c44d01` | `pytest` depuis un poste pointant la production n'émet plus aucun DDL |
| Outils MCP en lecture seule | #93 `7e48a84` | `watchlist` et `watchlist_metrics`, compteur épinglé **43 → 45** dans ses **quatre** fichiers |

Côté `finterminal-front`, les trois écrans correspondants sont livrés : #50
`ae281a4` (l'onglet et les six colonnes), #51 `e072394` (les colonnes payantes
et la devise), #52 `c614890` (la courbe, au-dessus de la barre de recherche).

---

## 2. La PR 4 est abandonnée

### 2.1 Ce qui était prévu

Une colonne « prochaine publication » sur le tableau de la watchlist, ramenée
par la Phase 0 à un **panneau séparé** — « prochaines publications des titres
suivis », chargé à la demande, hors du chemin critique du tableau. Le rapport
concluait déjà : « **attendre.** À rouvrir seulement si l'usage réel de la
watchlist le réclame. » Ce document ferme la porte et **dit à quoi elle se
rouvre**, ce qu'une recommandation d'attente ne faisait pas.

### 2.2 La mesure qui le disqualifie

Le panier 3 (`get_earnings_dates`, un appel réseau par titre) mesuré en Phase 0
§3.1, comparé au panier 1 qui rend six colonnes **plus la série du graphe** :

| | panier 1 (six colonnes) | panier 3 (une colonne) | rapport |
|---|---:|---:|---:|
| N = 10 | 0,25 s | 2,13 s | **8,5×** |
| N = 25 | 0,44 s | 3,75 s | **8,5×** |

**Le rapport est le même aux deux points mesurés**, ce qui compte davantage que
le chiffre lui-même : 8,5× n'est pas l'artefact d'un N choisi, c'est une
propriété du panier. Une colonne coûte huit fois et demie ce que coûtent les six
autres réunies.

Deux aggravations, mesurées elles aussi :

1. **Le chemin de production n'est pas celui qui a été chronométré.** La mesure
   passe par yfinance. `GET /ticker/{s}/earnings-calendar` route Finnhub → FMP,
   et **Finnhub est explicitement sauté pour un ticker non US**
   (`app/routes/ticker.py:967-976`). Une watchlist d'européens retombe donc sur
   FMP, dont la couverture hors US est irrégulière. La watchlist réelle porte
   `AIXA.DE`.
2. **TTL d'une heure** (`app/config.py:214`, `earnings_calendar: 3600`) pour une
   date qui bouge quelques fois par an. C'est un TTL de confort, pas de
   fraîcheur, et il fait repayer les N appels toutes les heures.

**Le contre-argument, nommé plutôt que caché.** La watchlist réelle porte trois
titres, pas vingt-cinq ; à ce N le panier 3 coûterait bien moins que 3,75 s.
Trois réponses, dans l'ordre de force :

- N = 3 **n'a pas été mesuré**, et l'extrapoler fabriquerait un chiffre. Le
  rapport de 8,5×, lui, est mesuré deux fois ;
- une colonne qui ne tient que tant que la liste reste courte est une colonne
  qui **casse quand le produit marche**. Le plafond servi est de 100 titres ;
- le coût n'est pas le seul motif, et ce n'est pas le plus solide. Le motif de
  fond est au point 1 ci-dessus : une **couverture inégale entre les titres
  d'une même liste**.

### 2.3 Ce que l'abandon ne décide PAS

Aucune ligne de code n'est retirée, et **l'accès à la donnée est inchangé**.
Elle reste servie titre par titre, par trois chemins déjà en place :

| chemin | où |
|---|---|
| API | `GET /api/v1/ticker/{symbol}/earnings-calendar` |
| Front | l'onglet « Calendrier » d'une fiche titre (`CalendarTab.jsx`) |
| Agent | l'outil MCP `ticker_earnings_calendar` |

Ce qui est refusé est **l'agrégation** de cette donnée sur les titres suivis, pas
la donnée elle-même. La distinction est ce qui rend l'abandon peu coûteux :
personne ne perd l'accès à une date de publication.

`/ticker/{s}/earnings-surprises`, famille voisine, n'est pas concerné non plus :
il répond à une autre question — le passé publié, pas la prochaine date.

---

## 3. À quelle condition la décision se rouvre

Un abandon sans condition de réouverture se rediscute à la session suivante. Les
trois conditions ci-dessous sont **cumulatives** : la première lève le motif de
coût, la deuxième le motif de couverture, la troisième fixe la forme. Aucune ne
se satisfait d'une impression — chacune nomme ce qu'il faut **mesurer** avant
d'écrire quoi que ce soit.

### Condition 1 — une source dont le coût ne croît PAS avec le nombre de titres

Ce qui disqualifie la colonne est **un appel réseau par titre**. La rouvrir
suppose une source qui rende les publications de N titres en un nombre d'appels
**indépendant de N** — typiquement un calendrier interrogé par **fenêtre de
dates** (« toutes les publications entre aujourd'hui et J+60 »), filtré ensuite
en local sur les symboles suivis.

**À mesurer avant d'y croire**, et dans cet ordre : qu'un tel endpoint existe
chez un fournisseur **déjà câblé** ; son coût réel à froid ; sa couverture (cf.
condition 2). Aucune de ces trois choses n'est établie aujourd'hui — ce
paragraphe décrit la **forme** de la mesure à faire, jamais son résultat. Câbler
une source nouvelle pour cette seule colonne ne remplit pas la condition : ce
serait payer une intégration entière pour la moins utile des quatre PR.

### Condition 2 — la couverture est mesurée sur les titres RÉELLEMENT suivis

Une date sur `EOG` et une case vide sur `AIXA.DE` ne se lisent pas « la source ne
couvre pas ce titre », elles se lisent « **AIXA ne publie pas** » — ce qui est
faux. C'est la faute que le dépôt refuse partout ailleurs : une absence de
**source** servie comme une absence de **fait**.

La mesure à produire n'est donc pas un taux de remplissage sur un panel de
majors américaines, qui serait bon et hors sujet : c'est le taux sur les symboles
de la watchlist réelle, non-US compris.

**Il existe une seconde issue à cette condition, et elle est déjà éprouvée dans
ce chantier.** La PR 2 sert trois raisons distinctes — `not_published`,
`insufficient_history`, `source_unavailable` — plutôt qu'un `null` muet. Une
colonne « prochaine publication » qui distinguerait « **aucune date annoncée** »
de « **aucune source pour ce titre** » serait honnête même à couverture
partielle. Remplir la condition, c'est donc soit une couverture mesurée quasi
complète, soit ce vocabulaire de raisons.

### Condition 3 — un panneau à la demande, jamais une colonne

Même rouverte, elle ne revient pas sur `GET /watchlist`. C'était déjà la
recommandation de la Phase 0, et le chantier l'a validée d'une autre manière :
les colonnes payantes ont leur **propre endpoint** (`/watchlist/metrics`) et la
courbe le sien (`/watchlist/chart`), précisément pour que le tableau reste
rapide. Une quatrième route chargée à la demande est la seule forme recevable.

### Ce qui NE rouvre PAS la décision

- **Une demande formulée seule.** La donnée est accessible par trois chemins
  (§2.3) ; ce qui manque est l'agrégation. Le signal recevable est qu'on
  constate quelqu'un **faire cette agrégation à la main** — ouvrir l'onglet
  « Calendrier » de plusieurs titres suivis à la suite.
- **Une watchlist qui s'allonge.** Elle aggrave le coût, elle ne le lève pas.
- **Le fait que ce soit la dernière PR non livrée.** Compléter un découpage n'est
  pas une raison de livrer ce que ce découpage a lui-même recommandé d'écarter.

---

### Post-scriptum du 2026-09-14 — la décision est rouverte

Rouverte le jour même, sur mesure : `docs/phase0/watchlist-secteurs-calendrier.md`
partie B et son annexe `docs/phase0/watchlist-calendrier-arbitrage-sources.md`.
La condition 1 n'est littéralement pas remplie (un appel par route et par
titre) mais ce qu'elle protégeait l'est ; la condition 2 est remplie (8/8 en
union de deux routes) ; la condition 3 l'est par construction. Le motif réel de
l'abandon s'est révélé être la **contradiction** entre les deux routes, et la
règle retenue la sert au lieu de la masquer. Décisions :
`docs/watchlist-calendar.md`. Ce qui précède reste en place : c'est la trace du
raisonnement qui a mené à la réouverture.

---

## 4. Un effet déjà visible dans le code livré

La Phase 0 écrivait : « le plafond honnête d'une page est de **25 titres**, et il
est fixé par le **panier 3**, pas par les autres ». Sans ce panier, ce 25 cesse
d'être un plafond de coût et redevient une **recommandation d'affichage** — ce
que le commentaire de `WATCHLIST_MAX_SYMBOLS` (`app/services/watchlist.py:135`)
dit explicitement en refusant de tronquer à 25 : « tronquer à 25 déciderait à la
place de l'utilisateur de ce qu'il a le droit de suivre ».

Le 100 servi aujourd'hui n'est pas justifié par cet abandon — il borne une
fan-out, et son commentaire le dit. Mais il n'aurait pas été tenable avec le
panier 3 dans le chemin. La décision d'abandon et le plafond servi sont
cohérents ; rouvrir l'une sans regarder l'autre ne le serait pas.

---

## 5. Ce qui reste ouvert, et n'est pas de ce chantier

Deux constats attendent dans `docs/backlog.md`, tous deux issus des PR #90 et
#91 : la docstring de `_purge_expired` qui affirme un appel au démarrage que
`grep` ne montre pas, et `oauth_tokens` qui partage le mode de défaillance de la
table sortie en #90. Ils ne sont ni rouverts ni tranchés ici.

Reste également non planifié, et inchangé : **le lien watchlist ↔ positions**,
bloqué par l'identité des symboles (`AIXA` dans `transactions`, `AIXA.DE` dans
`universe`) — à rouvrir après ce chantier-là, pas avant.
