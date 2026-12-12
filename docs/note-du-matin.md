# La note du matin, faits seuls — `GET /api/v1/morning-note`

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Les mesures qui la justifient : `docs/phase0/note-du-matin.md`.

Premier lot livré depuis l'artefact Parallèle (onglet Veille, fiche
`docs/parallele/veille/anthropic-financial-services.md` §6). Ordre de lecture
inspiré du gabarit `morning-note` d'`anthropics/financial-services`,
**Apache-2.0**, sa colonne d'opinion retirée. Aucune ligne de code reprise.

## Ce que la route sert

Six blocs, dans un ordre de lecture fixe, composés de panneaux **déjà servis** :

| bloc | panneau composé |
|---|---|
| `marches_secteurs` | `/api/v1/markets/sector-performance` |
| `matieres_premieres` | `/api/v1/markets/commodities` |
| `devises` | `/api/v1/markets/forex` |
| `notes_analystes` | `/api/v1/ticker/{s}/analyst-actions`, un appel par titre suivi couvert |
| `resultats_a_venir` | `/api/v1/portfolio/watchlist/calendar` |
| `agenda_macro` | `/api/v1/macro/us/calendar` |

`?blocks=devises,agenda_macro` borne l'appelant ; un identifiant inconnu sort
en **422 avant tout appel sortant**. Tout le reste est **toujours 200**.

## Les quatre décisions, et la mesure derrière chacune

### 1. Ce n'est PAS un fil d'actualités — c'est le relevé de la dernière séance

La proposition de départ annonçait « ce qui a bougé pendant la nuit ». Mesuré
le samedi 2026-12-12 : la prochaine publication de résultats de la watchlist
était à **46 jours** (2027-01-27), les notes de courtier sur MPWR à **0 dans le
mois** pour 253 disponibles depuis 2012, et l'agenda macro à **0 publication
sur deux jours** pour 36 lignes FRED lues sur 36. Trois blocs d'événements sur
trois étaient vides, **et aucun ne l'était par panne**.

Servie comme un fil, la note serait vide la plupart des matins sur une liste de
sept titres — et un écran vide se lit comme un écran cassé. Elle est donc le
**relevé de la dernière séance complète, plus ce qui vient**.

### 2. Le vide a DEUX causes, et c'est toute la valeur du lot

`rows_in_window: 0` avec `rows_available: 253` dit **« il ne s'est rien
passé »**. La même liste vide sans ce compte dirait **« on ne sait pas »**.
Deux étiquettes, jamais confondues :

- `nothing_in_window` — la source a répondu, la fenêtre est vide : un FAIT ;
- `source_unavailable` — la source est muette : rappeler plus tard peut servir.

C'est la doctrine `null ≠ 0` du dépôt, appliquée à un compte de lignes au lieu
d'un montant. Un test vérifie que les deux ne produisent pas le même payload.

### 3. Une note n'est pas UNE séance, contrairement à une courbe

`/macro/us/curve` et `/macro/eu/curve` imposent « une courbe est UNE séance ».
Une note du matin **ne peut pas** tenir cette règle : le change ferme du
vendredi 17:00 au dimanche 17:00 à New York, donc sa dernière ligne n'est pas
celle des actions, et l'agenda macro porte des dates À VENIR.

Donc : l'ancre (`as_of`) est la séance **actions**, chaque bloc porte **sa**
séance, `aligned_on_anchor` dit si elles coïncident, et `sessions_distinct`
liste les dates réellement présentes. Forcer une ancre unique rendrait la note
nulle la plupart des jours ; la taire ferait lire deux dates comme une seule.
`aligned_on_anchor` vaut `null` quand une date manque — **jamais `false` par
défaut**, qui accuserait un bloc d'une séance qu'on ignore (même arbitrage que
le `consistent` de `/governance`).

### 4. Aucun avis, et l'ordre lui-même en serait un

`opinion` est `null` et `opinion_policy` dit la règle. Les blocs sortent dans
l'ordre de lecture déclaré, les lignes dans l'ordre servi par la source —
**jamais triées par variation** : un tri par amplitude met en avant, donc juge.
Un test interdit le vocabulaire de verdict dans tout le payload.

Le gabarit repris dit l'inverse : *« Be opinionated — morning notes that just
summarize news without a view are useless »* (`morning-note`, 3 091 octets).
**Cette ligne ne passe pas** : elle produirait un verdict d'achat dans un
terminal qui n'en sert aucun.

## Les lignes des deux panneaux sont rangées par NOM (D154)

`/markets/forex` et `/markets/commodities` servent `data["EUR/USD"]`, pas une
liste. La note y cherchait un `items` : à la livraison (`#1023`), les blocs
`devises` et `matieres_premieres` sortaient **vides à chaque appel**, étiquetés
`source_unavailable` alors que la source avait répondu. Les tests portaient une
forme qu'aucune route ne sert. Mesuré par la vraie route le 2026-12-12 : 0 et 0
ligne avant, **10 devises et 9 matières** après, séance du 11/12 ; note entière
44,8 Ko. Chaque ligne porte son nom sous `key`. La séance du bloc est la date
commune des lignes cotées, `null` sinon.

Même relecture : `resultats_a_venir.session` portait l'`as_of` du calendrier,
c'est-à-dire le jour de la lecture (un samedi) ; il vaut `null`.

## Deux pièges que la route traite, et qu'une recopie aurait manqués

**La couverture de `/analyst-actions` n'est pas celle de la watchlist.** La
route ne couvre que les cotations américaines, ADR compris — RIO.L et AIXA.DE
ne sont pas servis — et la watchlist porte `6525.T`. Un appel sur une cotation
non américaine rend 200 avec une liste vide, donc `nothing_in_window`, ce qui
serait **faux** : il ne s'est pas « rien passé », la source ne couvre pas la
ligne. Les titres hors US sont donc écartés **avant appel** et nommés dans
`window.skipped_symbols`, exactement comme Finnhub l'est dans
`calendar_route_sources`.

**Le compte du bloc `notes_analystes` porte sur les NOTES, pas sur les titres.**
Six titres interrogés et zéro note est un bloc vide, et c'est un fait.

## La route COMPOSE, elle ne recopie pas

Elle appelle les fonctions de route des panneaux. C'est le même arbitrage que
`earnings_routes.py`, partagé entre la fiche titre et le panneau calendrier
« pour que le panneau voie exactement ce que la fiche sert » : une recopie
ferait diverger la note des écrans **sans qu'aucun test ne casse**.

Et ce n'est **pas** `mcp_server.relay_get` : ce relais journalise chaque appel
dans `mcp_call_log` et applique le plafond de 200 Ko — une composition interne
polluerait le journal des appels de l'agent.

**Un panneau muet ne peut pas emporter la note** : chaque appel est isolé, le
bloc sort `served: false` avec sa raison, les autres vivent. Un panneau qui
refuse garde son statut dans l'étiquette (`panel_http_503`), parce qu'un refus
permanent et une panne passagère ne se traitent pas pareil.

## Le trou, et il reste un trou

**Les révisions de prévisions données par les directions d'entreprise.** Aucune
source gratuite ne les publie proprement : `analyst-estimates` sert le
CONSENSUS DES ANALYSTES et `estimate-revisions` nos captures de ce consensus.
Les servir ici donnerait une provenance fausse — « un taux revenait juste, sa
provenance revenait fausse, et une provenance fausse ne se remarque pas,
contrairement à une absente ».

La case est donc **absente du payload et nommée dans `known_gaps`**, avec sa
raison `no_free_source`. Un test vérifie qu'elle y est et qu'elle n'est pas
comblée par le consensus.

## Budget, et ce qui reste ouvert

Le coût à froid est la SOMME des panneaux non cachés, dominée par les **onze
lectures Yahoo séquentielles** du bloc sectoriel (D22-0 : à froid, onze
lectures simultanées rendent 1 à 9 secteurs sur 11, Yahoo répondant 401). Les
caches en place (24 h, 12 h, 6 h) rendent un deuxième appel de la matinée quasi
gratuit, mais **le premier appel de la journée n'est pas borné par
construction** : d'où `?blocks=`, qui borne l'appelant. On ne desserre aucun
budget de débit pour accélérer une note.

**Pas encore fait, volontairement :**

- **aucun outil MCP** dans ce lot. En ajouter un oblige à relever **dix-neuf**
  compteurs épinglés dans les tests, de trois formes différentes (total global,
  par module, par préfixe de nom), et `CLAUDE.md` dit la leçon : « ne jamais
  croire la liste, et lancer la suite entière avant de dire que c'est fini ».
  C'est un lot à lui seul, pas un à-côté de celui-ci ;
- **aucun écran front** : il vit dans l'autre dépôt ;
- **aucun cache propre à la note.** Elle n'ajoute aucune donnée : tout ce
  qu'elle sert est déjà caché par son panneau. Un cache de plus
  **multiplierait** les retards, ce que le dépôt proscrit (`quality` à 24 h et
  non 7 jours, par-dessus `fundamentals_long`).
