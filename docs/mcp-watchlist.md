# La watchlist en MCP — deux outils, en lecture seule

**Chantier** : exposition MCP des deux endpoints watchlist. Périmètre fermé.
**Contrats des endpoints** : `docs/watchlist.md` et
`docs/watchlist-paid-columns.md`.

---

## 1. Deux outils, et pas un — le motif

La question était : **un** outil qui fusionne les deux endpoints, ou **deux**
outils miroirs. Chiffrée avant d'écrire une ligne.

| | **(a) deux outils miroirs** | (b) un outil fusionné |
|---|---|---|
| « qu'est-ce que je suis ? » | **0,56 s** à froid, 10 titres | 2,26 s — on paie les trois colonnes qu'on n'a pas demandées |
| les neuf colonnes | deux appels, 0,85 + 4,11 s à 25 titres | un appel, ~4,11 s |
| en production, à chaud | 0,12 s et 0,12 s | ~0,12 s |
| ce que la description promet | **deux garanties distinctes** | **une garantie moyenne** |

Le coût penche déjà pour (a) — un agent qui veut seulement la liste des titres
suivis paie 0,56 s au lieu de 2,26 s — mais ce n'est pas l'argument décisif.

**L'argument décisif est que les deux endpoints ne portent pas la même
garantie, et qu'une description d'outil EST une garantie.**

- `/watchlist` promet six colonnes **toujours servies**, tirées d'un seul
  relevé. Quand l'une manque, la ligne le dit — `unavailable_reason`, ou le
  bloc `coverage` avec la fenêtre mesurée.
- `/watchlist/metrics` promet trois colonnes dont **chacune peut manquer pour
  trois raisons différentes**, et qui coûtent 4,11 s à froid.

Les fondre obligerait à écrire une description qui promet neuf colonnes dont
trois « parfois, et parfois pas, et parfois en quatre secondes ». Un agent
lisant `null` ne saurait plus s'il lit **un fait sur le titre** — cet émetteur
ne verse pas de dividende — ou **un échec de l'outil**. C'est précisément la
confusion que toutes les descriptions de ce dépôt s'attachent à empêcher.

**Retenu : (a), deux outils.** `watchlist` et `watchlist_metrics`.

Un test le verrouille (`test_they_are_two_and_not_one`) : les fondre plus tard
demandera de rouvrir l'arbitrage, pas seulement de modifier du code.

## 2. Lecture seule, et ce que ça exclut

La watchlist a **deux routes d'écriture** — `POST` pour suivre, `DELETE` pour
retirer. **Aucune des deux ne devient un outil**, et c'est la même règle que
`PUT /portfolio/dca/target` : le périmètre MCP du dépôt est en lecture seule, et
ajouter ou retirer un favori est un geste de l'utilisateur.

`test_no_watchlist_write_tool_exists` le vérifie sur les **noms** de tous les
outils, pas seulement sur les deux nouveaux — un outil d'écriture ajouté
ailleurs tomberait dessus aussi.

## 3. Les descriptions sont écrites à la main, et chaque phrase est testée

**Les outils ne se génèrent jamais depuis l'OpenAPI.** Une génération ferait
qu'une route ajoutée devienne un outil sans que personne l'ait décidé, et
produirait des descriptions qui résument des paramètres au lieu d'avertir.

Une description d'outil n'est pas de la documentation : c'est ce que l'agent
lit **pour décider s'il appelle**, et ce qu'il croit en lisant la sortie. Une
phrase fausse y coûte plus que dans un README — personne ne relit un README
avant d'agir.

D'où `tests/test_mcp_watchlist_tools.py` : **une affirmation, un test**. Les
30 tests couvrent, entre autres :

| affirmation | test |
|---|---|
| « `last_close` est une CLÔTURE, servie avec sa date » | les deux champs sont `null` ensemble ou servis ensemble, sur quatre titres |
| « AUCUNE DEVISE N'EST SERVIE ICI » | le champ `currency` est absent de la ligne gratuite |
| « annule `change_1y_pct`, `high_52w`, `low_52w` et `position_in_52w_pct` » | `BHAV`, 103 séances : les quatre sont `null`, les autres servies |
| « `position_in_52w_pct: 0.0` est une MESURE » | `TTAN` clôture sur son plus bas, la valeur vaut `0.0` et non `null` |
| « Mesuré sur `TTAN`, 436 » | la fixture porte bien `OutOfCoverageError`, et le seuil cité est `MIN_SESSIONS_GARCH` |
| « la source rend 2,77 pour EOG, pas 0,0277 » | la fixture donne 2,77, et l'ordre de grandeur est borné |
| « sans aucune conversion de change » | le payload porte `fx_converted: false` |
| « 4,11 s à froid sur 25 titres contre 0,85 s » | les deux chiffres sont ceux de `docs/watchlist-paid-columns.md` §4 |

Les descriptions sont lues **espaces normalisés** : une affirmation est une
phrase, pas une mise en page, et un reformatage à 79 colonnes ne doit pas
casser un test qui ne porte pas sur la largeur du texte.

## 4. Les trois raisons de `null`, nommées dans la description

`watchlist_metrics` les énumère, parce qu'un agent doit savoir **laquelle vaut
une nouvelle tentative** :

| raison | ce qu'elle dit | rappeler l'outil ? |
|---|---|---|
| `not_published` | la source a **répondu**, sans ce champ — résultat négatif, ou aucun dividende versé | **non**, rien ne changera |
| `insufficient_history` | moins de 1 000 séances pour le GARCH — mesuré sur `TTAN`, **436** | **non**, pas avant des années |
| `source_unavailable` | la source est muette | **oui**, plus tard |

Chaque colonne porte la sienne dans son propre champ, donc deux absences de
causes différentes peuvent coexister sur une ligne — c'est le cas de `TTAN`,
`insufficient_history` sur la volatilité et `not_published` sur le PER, et un
test l'exerce.

`watchlist`, lui, porte `unavailable_reason` au niveau de la **ligne** (une
source muette rend les six colonnes `null` d'un coup) et le bloc `coverage`
pour les absences de fenêtre.

## 5. Le compteur épinglé : 43 → 45

Le compteur est épinglé **à la main dans QUATRE fichiers**, et c'est voulu :
générer les outils depuis l'OpenAPI ferait qu'une route ajoutée devienne un
outil sans décision.

| fichier | compteur | avant | après |
|---|---|---|---|
| `tests/test_mcp_data_tools.py` | outils du module `data` | 18 | **20** |
| `tests/test_mcp_data_tools.py` | total | 43 | **45** |
| `tests/test_mcp_socle.py` | total | 43 | **45** |
| `tests/test_mcp_ticker_tools.py` | total | 43 | **45** |
| **`tests/test_portfolio_dca.py`** | total | 43 | **45** |

**ILS SONT QUATRE, PAS TROIS.** Ce chantier est parti sur « les trois fichiers
de test », et c'est le quatrième — `test_portfolio_dca.py` — qui a fait échouer
la suite. Son propre docstring l'annonçait déjà : « ce fichier est le QUATRIÈME
à l'épingler, alors que le `CLAUDE.md` en annonçait trois — la liste s'est
allongée sans que la doctrine suive ». L'avertissement a resservi, ce qui est
la meilleure preuve qu'il fallait l'écrire.

**Les retrouver se fait par `grep -rn "== 4[0-9]" tests/`, jamais de mémoire.**
C'est la consigne de ce même docstring, et elle est désormais la seule façon
fiable de les énumérer.

Le compteur **par module** compte autant que le total : un total juste peut
cacher une répartition fausse, et c'est déjà arrivé une fois dans ce dépôt.

## 6. RAPPEL OPÉRATOIRE — la liste d'outils est FIGÉE au démarrage du client

**Un client MCP lit la liste des outils une seule fois, à sa connexion.**
Déployer cette PR ne fait donc apparaître aucun outil dans une session déjà
ouverte, et rafraîchir la page n'y changera rien.

La marche à suivre, après déploiement :

1. **fermer le terminal** — pas seulement la conversation ;
2. **le relancer** ;
3. taper **`/mcp`** et compter.

Attendu : **45 outils**, dont `watchlist` et `watchlist_metrics`.

Sans cette manœuvre, un agent continuera d'appeler les 43 outils qu'il
connaissait, et l'absence des deux nouveaux ressemblera à un échec de
déploiement alors que le serveur les publie déjà. Le contrôle côté serveur, lui,
ne dépend d'aucun client :

```bash
curl -s -X POST "$API/mcp" \
  -H "X-FinTerminal-Key: $FINTERMINAL_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

## 7. Ce que cette PR ne fait pas

- **Aucun outil d'écriture**, ni maintenant ni plus tard sur cette famille.
- **Aucun paramètre** sur les deux outils : ils servent la watchlist de
  l'utilisateur, entière. Un `symbol` laisserait croire qu'on peut interroger
  un titre non suivi — `ticker_quote` et `ticker_volatility` sont là pour ça.
- **Aucune écriture en production**, fixtures comprises : les deux jeux
  réutilisés viennent de `extract_watchlist_fixtures` et
  `extract_watchlist_metrics_fixtures`, qui lisent la source et ne touchent ni
  Postgres ni un endpoint.

## Post-scriptum — un troisième outil, `watchlist_calendar` (45 → 46)

La règle du §1 a resservi dans l'autre sens : le panneau calendrier porte une
**troisième garantie** — un statut de recoupement entre deux routes — et elle
ne se fond dans aucune des deux premières. `test_they_are_two_and_not_one`
devient `test_they_are_three_and_never_fused`. Le motif complet, et pourquoi la
Phase 0 qui avait dit « non » est retournée par la règle d'accord :
`docs/watchlist-calendar.md` §5.
