# Alertes de dépôt SEC — `/ticker/{symbol}/filing-alerts`

**Périmètre livré** : une route ticker et un outil MCP (`ticker_filing_alerts`,
**59 → 60 outils**, à revérifier par `grep -c "@server.tool()"` après merge),
qui lisent l'index `submissions` **déjà téléchargé et caché** par `/filings` et
en tirent neuf types d'événements datés. Logique pure dans
`app/services/filing_alerts.py`, fetch et cache dans
`EDGARService.get_filing_alerts`.
**Branche** : `feat/filing-alerts`. **Base** : `main` (827c58a).
**Rapport de mesures** : `docs/phase0/filing-alerts.md` (2026-09-18).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. La contrainte qui a dessiné le reste : zéro appel de plus

`submissions/CIK….json` est déjà téléchargé et caché 24 h par `/filings`,
`/ownership-filings` et `/governance`. Toute la famille en découle : dans le
cas nominal, elle ne coûte **aucun appel réseau supplémentaire**, seulement une
lecture de cache et un parcours pur de 0,6 ms (22 ms sur le pire cas du dépôt).

C'est cette contrainte qui a écarté, dans l'ordre : lire le document d'un 8-K
pour y trouver ses items (un appel par dépôt), descendre les pages
supplémentaires de `recent` (70 appels sur JPM), et chercher dans le texte d'un
4.01 s'il y a eu désaccord avec l'auditeur.

---

## 1. Les items d'un 8-K SONT dans l'index — mesuré, pas supposé

C'était le point à trancher avant tout le reste, et la mesure est nette.

**4 050 8-K sur 43 émetteurs, 4 050 portent un `items` non vide : 100,00 %.**
La colonne sort les items séparés par des virgules (`"2.02,9.01"`), et elle est
renseignée aussi bien sur `8-K`, `8-K/A` que `8-K12B`.

Conséquence, et c'est la règle de la famille : **aucun item n'est deviné.** Un
8-K dont `items` serait vide n'est jamais servi comme alerte ; il est compté
dans `coverage.eight_k_without_items` (0 sur tout le panel). L'alternative
coûterait un appel par dépôt — 105 pour la seule fenêtre 24 mois d'AAPL.

### Ce que l'index ne dit pas, et qu'on ne prétend donc pas servir

**Le motif d'un `10-K/A`.** Un `10-K/A` peut être un retraitement de comptes ;
c'est aussi, très souvent, la Partie III déposée par avenant quand le proxy
sort après le 10-K. La seule colonne qui pourrait trancher,
`primaryDocDescription`, répète la forme — mesurée sur 39 `10-K/A` et 21
`10-Q/A`, elle vaut « 10-K/A », « FORM 10-K/A » ou « AMENDMENT TO ANNUAL
REPORT », **jamais un motif**.

**L'étiquette servie dit donc « rapport annuel modifié après publication »,
jamais « retraitement ».** Le second mot serait vrai une fois sur deux, et un
mot faux dans une étiquette d'alerte est pire que pas d'alerte. Le retraitement
a son propre signal, explicite et daté : l'item 4.02. Immersion porte les deux,
à des dates différentes (4 `10-K/A`, un 4.02 le 2025-09-09) — déduire l'un de
l'autre serait faux dans les deux sens, et c'est la fixture qui l'interdit.

Le module ne lit donc **pas** `primaryDocDescription`. Un test le vérifie : une
colonne qu'on lit finit par être servie.

---

## 2. Neuf types, et le périmètre dit ce qu'il ferme

| type servi | lu dans | étiquette |
|---|---|---|
| `accounts_declared_unreliable` | 8-K **4.02** | comptes publiés déclarés non utilisables par l'émetteur |
| `late_financial_report` | **NT 10-K**, **NT 10-Q**, NT 20-F, NT 10-KT, NT 10-QT | comptes déposés en retard (avis de dépassement du délai) |
| `annual_report_amended` | **10-K/A**, 10-KT/A, 20-F/A, 40-F/A | rapport annuel modifié après publication |
| `quarterly_report_amended` | **10-Q/A**, 10-QT/A | rapport trimestriel modifié après publication |
| `auditor_change` | 8-K **4.01** | changement de commissaire aux comptes |
| `cybersecurity_incident` | 8-K **1.05** | incident de cybersécurité déclaré |
| `asset_acquisition_or_disposition` | 8-K **2.01** | acquisition ou cession d'actifs déclarée |
| `material_agreement` | 8-K **1.01** | conclusion d'un accord déclaré significatif |
| `officer_or_director_change` | 8-K **5.02** | départ ou arrivée d'un dirigeant ou d'un administrateur |

L'ordre du tableau est l'ordre de `ALERT_TYPES`, servi tel quel dans
`definitions`. C'est un **ordre de lecture sur des types d'événement**, fixé à
l'avance et identique pour tous les émetteurs — jamais une appréciation d'un
émetteur.

### Cinq items 8-K écartés, et ils sont NOMMÉS dans le payload

| item | motif |
|---|---|
| `9.01` | états financiers et pièces — accompagne 19 des 25 8-K de JPM, aucun événement propre |
| `2.02` | publication de résultats — servi par `/earnings-surprises` |
| `7.01` | communication Reg FD — un communiqué, sans fait qualifié par la SEC |
| `8.01` | « autres événements » — fourre-tout dont le sens n'est pas défini par la SEC |
| `5.07` | résultats du vote de l'assemblée — servi par `/governance` |

`8.01` est le plus tentant : deuxième item le plus fréquent. Le servir
reviendrait à **qualifier nous-mêmes** un dépôt que l'émetteur a précisément
choisi de ne pas qualifier.

Ils sortent dans `excluded_items` avec leur motif. **Un périmètre fermé qui ne
dit pas ce qu'il ferme se lit comme une absence d'événement.** Même raison que
`coverage.missing_concepts` de `/fundamentals/long` et que `dates_skipped` de
la liquidité nette.

Trois formes `NT` sont écartées et ce n'est pas un oubli : `NT 11-K` (retard
d'un plan d'épargne salariale, 9 dépôts du panel) et `NT N-CEN` (rapport de
fonds) n'annoncent pas un retard sur les **comptes de l'émetteur**.

---

### Amendement D89 (2026-12-04) : plus aucune rubrique tue

Le tableau et la liste des cinq écarts ci-dessus datent du 18/09 : 22 rubriques
sur 33 n'y étaient ni servies ni écartées, et le 8-K 2.05 d'`ARDX` du
2026-12-03 donnait **0 alerte**. La règle de tri est désormais celle du
formulaire (`docs/sources/sec-form-8-k.md`) : **les 22 rubriques d'événement
sont servies**, les 11 autres écartées avec leur motif (2.02 et 5.07 servies
ailleurs, 7.01, 8.01, 9.01, section 6). Seize types neufs, soit **25**, lus
après les neuf premiers dans l'ordre des numéros ; titres officiels dans
`reference`. La rubrique 1.03 est servie sous son titre, qui contient
« Bankruptcy » : citation, pas avis. Cache `v3`. Mesures :
`docs/phase0/rubriques-8k.md`.

---

## 3. Gravité, jamais verdict — cinquième vocabulaire du dépôt

Après `ACCUMULATION`/`DISTRIBUTION` (insiders), `BREADTH_*` (13F), la position
ouverte du short interest et la position déclarée du COT, celui-ci **ne porte
aucun verdict du tout**. Chaque alerte a exactement quatre choses : son
**type**, sa **date**, son **lien EDGAR** et une **étiquette factuelle**.

**Une note de gravité a été envisagée et écartée.** Un entier « 1 à 3 » ou un
mot « élevé » serait lu comme une appréciation de l'émetteur, et deux émetteurs
au même chiffre passeraient pour comparables. C'est exactement ce que
`/quality` refuse avec ses seuils de littérature et ce que
`/cftc/positioning` refuse avec le mot « extrême ». **La gravité est dans
l'étiquette** : « comptes publiés déclarés non utilisables par l'émetteur » dit
tout sans qu'on ajoute un adjectif.

Deux tests verrouillent l'absence de vocabulaire de jugement — un sur le
payload de tout le panel sur 120 mois (`danger`, `fraud`, `grave`, `alarm`,
`suspect`, `vendre`, `score`, `extrême`…), un sur les **étiquettes du module**,
parce que le premier ne voit que les types présents dans le panel. Les
vocabulaires des quatre autres familles sont vérifiés absents eux aussi.

Le **lien EDGAR est la page d'index du dépôt**, jamais le document primaire :
`primaryDocument` est parfois vide dans l'index, et un lien construit dessus
serait un 404. Les deux formes ont été vérifiées en HTTP 200.

Un dépôt qui porte plusieurs items du périmètre produit **plusieurs alertes**
partageant date, forme et accession. Un item est un événement, pas un dépôt :
le 8-K d'ExxonMobil Holdings du 2026-07-01 porte `1.01,2.01,2.03,3.03,5.02,
5.03,9.01` et rend trois alertes.

---

## 4. Fenêtre, volume, et ce que le payload cache

**24 mois par défaut**, bornés 1 à 120 ; **200 alertes servies** par défaut,
bornées 1 à 400. Les deux bornes sont refusées en **422 avant tout travail**,
et re-serrées dans le module en défense en profondeur.

Le bornage est en deux temps, et le payload distingue les deux :

- `window.truncated` / `alerts_hidden` — le plafond `limit` a mordu ;
  `alerts_in_window` dit combien il y en avait ;
- `coverage.window_fully_covered: false` — **l'index lui-même** ne remonte pas
  assez loin ; `index_covers_from` et `depth_examined_months` disent jusqu'où.

Les confondre ferait lire « rien d'autre » là où il faut lire « rien d'autre
**dans ce qui a été examiné** ».

**`months` et `limit` n'entrent PAS dans la clé de cache.** Le jeu complet
d'alertes est caché, la fenêtre est appliquée à la sortie — même arbitrage que
`/analyst-actions`. Élargir la fenêtre ne relit rien et ne recalcule rien.

Tailles mesurées, enveloppe comprise : médiane **6,5 Ko** sur 24 mois, pire cas
réel **19,3 Ko** (SunPower, 46 alertes), **50,1 Ko** sur 120 mois (RIOT, 139
alertes). Le pire cas *possible* — 400 alertes à l'étiquette la plus longue —
pèse **146,3 Ko**, soit 53,7 Ko de marge sous le plafond MCP. `MAX_LIMIT` est à
400 et pas à 500 parce qu'à 500 la marge tombe à 22 Ko, ce qu'un champ ajouté
suffirait à manger. Un test borne **dans les deux sens** : sous 200 Ko, et
au-dessus de 140 Ko, pour que la marge reste mesurée et non confortable par
accident.

---

## 5. L'absence d'alerte n'est pas une absence de risque — et le payload le dit

C'est le contresens naturel de la famille, et il a trois causes distinctes,
toutes mesurées et toutes servies.

**1. `recent` est une fenêtre glissante chez les gros déposants.** Ce n'est pas
« les 1 000 derniers dépôts » mais « les 1 000 derniers OU les 12 derniers
mois, le plus grand des deux ». JPM y tient **26 173 dépôts couvrant exactement
12 mois**, avec 70 pages supplémentaires et 140 993 dépôts derrière. Demander
24 mois n'en examine donc que 12. **8 des 43 émetteurs du panel** sont dans ce
cas — les six grandes banques (des milliers de `424B2`) et deux entités jeunes.

Descendre les pages coûterait 70 appels sur une famille cachée 6 h. Écarté :
on sert la profondeur réellement examinée, et on la nomme.

**2. Tous les émetteurs ne déposent pas de 8-K.** RIO passe la gate US à cinq
lettres et n'a **aucun 8-K sur 1 001 dépôts** : déposant étranger, il publie
des 6-K, forme libre sans colonne `items`. Zéro alerte y veut dire « aucun
dépôt de ces formes-là ».

**3. Le périmètre est fermé à neuf types**, listés dans `definitions`. Un
émetteur peut aller très mal sans déposer aucun des neuf.

Le champ `disclaimer` porte la phrase, comme `fx.approximation` du bloc risque :
un lecteur de l'API n'a pas à ouvrir le dépôt pour l'apprendre.

---

## 6. Cache : dédié, versionné, et plus court que l'index qu'il lit

| | clé | TTL |
|---|---|---|
| index brut (`/filings`) | `edgar:SUBMISSIONS:{T}:FILINGS` | `filings` — **24 h** |
| jeu d'alertes | `edgar:FILING_ALERTS:{T}:V1` | `filing_alerts` — **6 h** |

**6 h et pas 24, et c'est la règle de `/quality` : deux caches qui se
superposent MULTIPLIENT leurs retards.** 24 h de plus feraient 48 h au pire sur
la famille dont tout l'intérêt est la fraîcheur — un `NT 10-K` déposé lundi
matin invisible jusqu'à mercredi. 6 h plafonnent le retard ajouté à un quart de
journée.

**6 h et pas « aucun cache » non plus** : le payload parsé est consulté avant le
brut (la leçon de PR #25), sans quoi chaque appel sur JPM redescendrait 4,5 Mo
depuis Redis pour 22 ms de désérialisation. 6 h bornent cela à quatre fois par
jour et par ticker.

`_FILING_ALERTS_CACHE_VERSION` est à bumper dès qu'un **type entre ou sort** de
`ALERT_TYPES`, ou qu'une **étiquette change** : ce sont exactement les
changements que le schéma ne trahit pas. Sans bump, un type ajouté resterait
invisible sur tout ticker déjà chaud, et l'appelant lirait « aucune alerte de
ce type » là où il faut lire « ce type n'existait pas quand l'entrée a été
écrite ».

---

## 7. Gate et codes d'erreur

`_require_us_coverage` en première ligne de la route, raison par défaut (la
couverture SEC) — elle est exacte ici, contrairement au cas FINRA. Non-US →
**404 `out_of_coverage`**, corps plat. La famille rejoint les neuf autres
endpoints à source US : elle est la **dixième**.

| cause | statut |
|---|---|
| ticker non-US | 404 `out_of_coverage` |
| ticker US inconnu de `company_tickers.json` | **404 franc** (pas de champ `error`), jamais un 200 vide |
| EDGAR injoignable | 503, message stable, aucune trace interne |
| `months` ou `limit` hors bornes | 422, avant tout travail |

Le 404 franc sur un symbole inexistant distingue cette famille des douze qui
rendent 200 avec `data` vide : elle n'est donc **pas** dans
`EMPTY_ON_UNKNOWN_TOOLS`, et sa description MCP ne porte pas l'avertissement
correspondant.

---

## 8. Tests et fixtures

`tests/test_filing_alerts.py` — **37 tests, hors réseau**, sur des extraits
RÉELS figés par `python -m scripts.extract_filing_alerts_fixtures`. Chaque
émetteur protège une décision nommée, et un test vérifie que la liste ne se
vide pas :

| fixture | décision protégée |
|---|---|
| **QMCO** | l'émetteur complet — 6 des 9 types sur 24 mois |
| **SPWR** | pire cas de volume — 46 alertes sur 24 mois, 102 sur 120 |
| **IMMR** | un `10-K/A` n'est pas un 4.02 — 4 contre 1, dates différentes |
| **RIO** | déposant étranger, zéro 8-K sur 1 001 dépôts |
| **SPY** | rien du tout, sur 367 mois |
| **WFC** | gros déposant — fenêtre glissante de 12 mois, 9 pages non lues |
| **XOM** | holding neuve — 2,6 mois de profondeur, cause inverse de WFC |

**WFC plutôt que JPM, et c'est un arbitrage de poids au sens propre.** Les deux
portent exactement la même propriété ; WFC la prouve en 128 Ko, JPM la
prouverait en 2 856 Ko, soit dix fois le plus gros fichier de
`tests/fixtures/`. **On paie la taille là où elle achète une propriété, pas là
où elle en répète une.** Le cas JPM réel est vérifié par
`tests/test_filing_alerts_network.py` (une requête, sous `SEC_LIMITER`), qui
borne la taille du fichier, le temps de parcours et la profondeur examinée.

Suite complète au 2026-09-18, sur la branche : **2 057 passed, 151 skipped**
hors réseau ; **2 066 passed, 153 skipped, 0 failed** avec le réseau.

---

## 9. Points ouverts

- **Aucun item 1.05 dans la fenêtre du panel.** Le chemin est testé par
  structure, pas par une alerte réelle. Les quatre cas mesurés (MSFT, UNH, T,
  HAL) sont juste hors des 24 mois au 2026-09-18.
- **Le désaccord avec l'auditeur sortant (4.01) et le motif d'un `10-K/A`** se
  paieraient au même endroit : un chantier « lecture de document sous budget ».
  Ni l'un ni l'autre n'est dans l'index.
- **Les émetteurs qui déposent en 6-K ne sont pas couverts.** Un 6-K n'a pas de
  colonne `items` ; le servir supposerait de lire son texte.
- **24 mois sur un gros déposant** demanderait une tâche de fond qui descend
  les pages supplémentaires, pas un endpoint synchrone.
- **`/filings` n'a toujours aucun paramètre de bornage** et reste refusé par le
  plafond MCP sur JPM. Cette famille ne le remplace pas : elle répond à une
  autre question sur le même fichier.
