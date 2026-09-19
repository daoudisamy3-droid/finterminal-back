# Sélection des pairs par TAILLE (`/peers`, et `/relative-valuation` en conséquence)

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision**. Mesures : `docs/phase0/peers-taille.md`. Logique :
`app/services/peer_selection.py`.

---

## 1. Le défaut, mesuré en production le 2026-09-19

`GET /api/v1/ticker/AAPL/peers` servait dix lignes **par ordre alphabétique**,
derrière un classement sur la catégorie textuelle `universe.market_cap` :
`ATER` (12,6 M$, soit **2,6e-06** fois AAPL) en quatrième position, `BCHT`
(46,3 M$) en sixième, et `market_cap_usd` à `null` sur toutes les lignes parce
que la route ne joignait pas `discovery_metrics`.

Ce n'était pas cosmétique. `GET /ticker/AAPL/relative-valuation` consomme cette
liste : le P/B y sortait en prime de **+3 769,7 %** face à la médiane de ces
pairs-là, et ce nombre s'affichait dans l'onglet Valorisation du front.

**Ce qui rend la correction possible** : la PR #113 a peuplé
`DiscoveryMetrics.market_cap` avec des **montants** (3 434 émetteurs mesurés),
là où `Universe.market_cap` n'est qu'une catégorie de six mots. La donnée
existait ; elle n'était pas utilisée.

## 2. La règle servie

Le pool ne change pas : même industrie, même pays, non délisté, périmètre de
cotation, une ligne par société. **Ce qui change est ce qui tranche ensuite.**

1. **Classement par PROXIMITÉ de taille**, sur `|ln(cap_pair / cap_sujet)|`.
   En rapport et non en écart de montants : deux fois plus gros doit être aussi
   loin que deux fois plus petit, ce qu'une différence de dollars ne dit pas.
   Égalité de distance ⇒ le symbole tranche, donc l'ordre reste total et
   reproductible.
2. **Borne à un ordre de grandeur** (`SIZE_BAND_FACTOR = 10.0`, bornes
   incluses). Les candidats hors bande ne sont pas servis.
3. **Candidats sans montant écartés et COMPTÉS**
   (`candidates_without_market_cap`). Une capitalisation nulle ou négative est
   traitée comme inconnue : `null` n'est pas `0`, et `0` n'est pas une petite
   taille.
4. **Capitalisation du SUJET inconnue ⇒ pas de classement par taille.** L'ordre
   historique est servi, et `selection.criterion` vaut
   `alphabetical_subject_market_cap_unknown`. C'est le même ordre qu'avant, à une
   différence près : il est **nommé** au lieu de passer pour un choix.
5. **Plafond inchangé, 10 pairs.** 83,0 % des sujets ont au moins dix candidats
   dans la bande.

## 3. Les trois arbitrages, et le chiffre qui les décide

### 3.1 Classer par taille n'est pas un biais de couverture

C'était le risque à écarter d'abord : si la plupart des candidats n'avaient pas
de montant, trier par taille écarterait surtout les émetteurs dont on ignore la
taille. Mesuré sur 3 293 sujets : la couverture des candidats est de **65,6 %**
en moyenne, **71,7 %** en médiane, et **11,2 %** seulement des sujets sont sous
50 %. Le tri porte donc sur la majorité du pool, pas sur son résidu.

Le contre-exemple existe et il dicte la règle 4 : **RIO** n'a pas de montant
(ADR, `share_basis_unverified`) et **aucun** de ses cinq candidats n'en a. Trier
par taille y écarterait tout le monde.

### 3.2 La borne et le classement font deux choses différentes

Il fallait choisir entre « classer par proximité » et « borner par ordre de
grandeur ». La mesure dit : **les deux**.

Sur KO, l'industrie « Beverages » n'a que 14 candidats avec un montant et **3** à
un ordre de grandeur. Les dix plus proches par taille comprennent donc encore
trois nano-capitalisations, et la médiane de P/B part à **+272,1 %** — plus loin
que les +154,1 % du défaut initial. Sur les seuls pairs de la bande (PEP, MNST,
KDP) elle vaut **+35,5 %**.

**Le classement ORDONNE, la borne FILTRE.** Un classement sans borne remplit la
liste avec ce qui reste ; une borne sans classement rendrait dix candidats
quelconques de la bande.

La largeur vient d'une mesure, pas d'une intuition : la bande garde au moins
trois candidats pour **93,1 %** des sujets (88,2 % à ×3 ; 94,5 % à ×30 ; 95,1 %
à ×100). ×3 coûte cinq points de couverture sans gain de pertinence mesurable ;
×100 accepterait un pair cent fois plus petit, ce qu'aucun analyste n'appelle un
comparable.

### 3.3 Combien de pairs servir : deux pertinents plutôt que dix dont six absurdes

**Aucun remplissage hors bande.** Trois raisons, dans cet ordre :

1. Un pair servi est une affirmation (« ceci est un comparable »). En servir un
   que la bande vient d'écarter serait se contredire dans le même payload.
2. `/relative-valuation` **lit cette liste** : un pair de remplissage rentrerait
   dans la médiane, et il faudrait un second filtre en aval pour la même règle.
3. Le coût est borné et mesuré : **6,9 %** des sujets gardent moins de trois
   pairs et **3,5 %** n'en gardent aucun (AAPL, AMZN, TSLA, LIN, CP). C'est un
   **fait de marché** — une mega-cap n'a pas de comparable de sa taille dans son
   industrie — pas un défaut de donnée.

Une liste courte ou vide reste donc une mesure : `candidates`,
`candidates_within_band`, `served` et surtout `nearest_candidate_ratio` (0,053
sur AAPL : le plus proche vaut un dix-neuvième) disent où on en est. C'est la
même doctrine que `min_sessions_garch = 1000` : servir `null` avec le seuil
manquant plutôt qu'un chiffre que rien ne soutient.

## 4. Ce qui n'est PAS fait

- **Aucun écrêtage de prime.** On corrige la sélection, jamais le résultat : le
  P/B d'AAPL vaut **+702,9 %** face à ses dix comparables de taille, et ce
  chiffre est réel. Même règle que `max_roe` au screener et que les Z″ à
  −5 000 000 de `/quality`.
- **Aucun verdict.** Un pair est une coordonnée ; un test vérifie qu'aucun mot
  de valeur n'entre dans le `notice` servi.
- **Aucune correction de `universe.market_cap`.** La catégorie textuelle reste
  servie (elle couvre des lignes que le montant ne couvre pas) ; elle ne
  tranche plus.
- **Aucun axe de comparabilité nouveau.** L'industrie FinanceDatabase reste le
  seul, avec sa limite mesurée (§6).

## 5. Contrat servi — ce qui change pour un consommateur

### `/peers`

`data` **reste une LISTE** : le front la consomme comme telle, et la changer en
objet pour ranger deux nombres aurait cassé les consommateurs. Deux ajouts :

1. **par ligne** — `market_cap_usd`, `market_cap_status` (déjà déclarés dans
   `UniverseItem`, servis `null` jusqu'ici faute de jointure) et
   **`market_cap_ratio`**, nouveau, propre à `PeerItem` ;
2. **au niveau de l'enveloppe** — `selection`, bloc additif :

```json
"selection": {
  "criterion": "market_cap_proximity_within_band",
  "band_factor": 10.0,
  "subject_market_cap_usd": 75652840813.4,
  "subject_market_cap_status": "computed",
  "candidates": 132,
  "candidates_with_market_cap": 79,
  "candidates_without_market_cap": 53,
  "candidates_within_band": 28,
  "served": 10,
  "nearest_candidate_symbol": "KMI",
  "nearest_candidate_ratio": 0.9372,
  "reason": null,
  "notice": "Pairs de même industrie et même pays, …"
}
```

Deux `criterion`, jamais interchangeables :
`market_cap_proximity_within_band` et
`alphabetical_subject_market_cap_unknown`. Deux `reason` possibles :
`subject_market_cap_unknown`, `no_candidate_within_market_cap_band`.
`selection` est **absent** (`null`) dans le seul cas où aucun candidat n'a été
examiné — industrie ou pays absent du dataset, celui que `reason` couvrait déjà.

### `/relative-valuation`

`data.peers.selection` porte le même bloc, **recopié** depuis `/peers` et jamais
recalculé (deux sélections calculées séparément divergeraient sans qu'aucun test
ne casse — la leçon d'`earnings_routes`). Aucune formule ne change. Les primes,
elles, changent : c'est l'objet du chantier.

### Front (`C:\Users\daoud\dev\finterminal-front`, lecture seule ici)

Rien ne casse — les champs ajoutés sont ignorés par les parseurs actuels — mais
quatre fichiers doivent évoluer pour que la sélection soit lisible à l'écran :

| fichier | ce qu'il fait aujourd'hui |
|---|---|
| `src/utils/tickerData.js` (`extractPeers`) | mappe six clés par ligne ; ignore `market_cap_usd`, `market_cap_ratio` et `selection` |
| `src/components/overview/PeersCard.jsx` | affiche la liste ; n'a rien pour dire « aucun comparable d'un ordre de grandeur » |
| `src/utils/valuation.js` (`relativeValuationView`) | porte en commentaire le `+3 816 %` d'AAPL ; ne lit pas `peers.selection` |
| `src/components/valuation/RelativeValuationBlocks.jsx` | affiche `peers_used` avant la prime ; la sélection est le bloc qui manque à côté |
| `src/components/valuation/labels.js` | traduit les `reason` ; les deux nouveaux codes n'y sont pas |

## 6. Points ouverts

1. **L'industrie mêle des modèles économiques.** Les dix pairs de taille d'EOG
   (E&P) sont majoritairement des **midstream** (`KMI`, `EPD`, `WMB`, `TRGP`,
   `OKE`), dont les multiples sont structurellement plus élevés : le P/E passe de
   +6,3 % à **−32,4 %**. Aucun des deux n'est faux, ils comparent deux choses.
   Couper par `discovery_metrics.sic` demanderait de mesurer d'abord combien de
   pairs ça retire — non fait.
2. **Les sujets hors périmètre US retombent tous sur l'ordre historique**, faute
   de montant dans `discovery_metrics`. Nommé dans le payload, pas corrigé.
3. **Rien ne relance la sélection quand l'étape `market` se rafraîchit.** Le
   bloc de pairs est caché 24 h (`PEERS_CACHE_VERSION` = `v2`) et le payload
   porte sa date ; un montant ingéré dans l'intervalle n'invalide rien.
4. **La liste vide n'a pas d'équivalent d'affichage prévu côté front.** Le back
   sert la raison et la distance du plus proche ; l'onglet Valorisation d'AAPL
   affichera des primes `null` tant que le front n'aura pas lu `selection`.

## 7. Tests — ce qu'ils verrouillent

- `tests/test_peer_selection.py` (14 tests, sans base ni réseau) : la
  disparition d'`ATER` des pairs d'AAPL, la symétrie du classement en rapport,
  la bande à ×10 bornes incluses, le cas KO où le classement seul ne suffit pas,
  le repli nommé de RIO, `0` et `null` traités comme des absences, l'absence de
  tout vocabulaire de jugement.
- `tests/test_peers_route.py` (11 tests, sans base) : la jointure en LEFT et non
  en INNER, l'absence de `LIMIT` dans le SQL du pool, `data` qui reste une liste,
  les effectifs servis, la liste vide d'une mega-cap qui s'explique elle-même.
- `tests/test_universe_endpoints.py` (vrai Postgres, skippé sans
  `TEST_DATABASE_URL`) : l'ordre servi sur le vrai SQL, la distance croissante le
  long de la liste, les micro-capitalisations écartées, `selection` absent quand
  il n'y a aucun candidat.
- `tests/test_relative_valuation.py` : le bump `v2` du cache de pairs (et
  l'absence de bump de l'autre), et le bloc de sélection recopié jusque dans
  l'entrée cachée.
