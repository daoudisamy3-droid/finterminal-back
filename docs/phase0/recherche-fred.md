# Phase 0 — R27 : recherche libre de séries FRED

Ligne **R27** de `docs/chantiers.md` (P2, Macro › Exploration, source annoncée
« FRED series/search », note de la feuille : « surtout utile à l'agent MCP »).
Découpée le 2026-11-17 : **R27-0** (cette mesure), **R27-1** (route et outil
MCP, si la mesure le permet). Pas de ligne front : la feuille ne demande pas
d'écran.

**Ce protocole est commité et poussé AVANT le script et avant toute lecture.**
Les sections 1 à 4 ne bougent plus après ce commit ; la section 5 reçoit les
résultats.

## 0. D'où part la ligne

- **Le terminal sert 60 séries FRED nommées** (`EXTENDED_SERIES`, plus le
  registre de base) et rien d'autre : `macro_us_series` refuse un identifiant
  hors liste par un `Literal`. Un agent MCP qui cherche « le taux de chômage
  des 16-19 ans » ou « les prêts bancaires aux entreprises » n'a aucun moyen de
  trouver l'identifiant FRED d'une série qui n'est pas dans la liste.
- **Ce que la route ferait, et ne ferait pas** : elle rendrait des
  **métadonnées de séries** (identifiant, titre, fréquence, unité, dates de
  début et de fin, popularité). Elle ne servirait **aucune observation** : une
  série trouvée n'entre pas pour autant dans `macro_us_series`, dont la liste
  fermée est une décision (`docs/macro-extended.md`). Le prix est nommé : une
  recherche qui trouve ce qu'on ne peut pas lire ensuite ne vaut que si la
  réponse le dit (voir R27-1).
- **Pourquoi pas mesuré ici** : `series/search` exige `api_key`. Mesuré le
  2026-11-17 vers 02:34 UTC depuis le poste, sans clé : HTTP **400**,
  `Variable api_key is not set`. Le pilote local n'a pas `FRED_API_KEY`
  (`docs/doctrine-agent.md`), le cloud non plus, et **aucun outil MCP ne sert
  la recherche**. L'export public `fredgraph.csv` ne sert que des
  observations ; la page HTML `searchresults` est une autre source, non
  documentée, qui ne dirait rien du comportement de l'API. Doctrine : la sonde
  se livre avec ses critères, sort en `3` quand la clé manque ou que FRED ne
  répond pas en 200, et la ligne passe `BLOQUÉ` avec sa commande.

## 1. Panel et lecture

Une seule passe, `python -m scripts.measure_recherche_fred --fetch`, depuis le
poste de Daoudi, là où `.env` porte `FRED_API_KEY`. Elle fige dans
`docs/phase0/recherche-fred-brut.json` les réponses BRUTES, **sans jamais écrire
la clé** (ni dans le gel, ni dans l'adresse enregistrée : seule l'adresse sans
`api_key` est gardée).

Appels, tous `GET https://api.stlouisfed.org/fred/series/search?file_type=json` :

- **douze requêtes** `search_text`, chacune avec la série qu'un lecteur
  attend, **écrite avant toute lecture** :

| requête | série attendue |
|---|---|
| `unemployment rate` | `UNRATE` |
| `consumer price index` | `CPIAUCSL` |
| `10-year treasury constant maturity` | `DGS10` |
| `effective federal funds rate` | `DFF` ou `FEDFUNDS` |
| `real gross domestic product` | `GDPC1` |
| `M2 money stock` | `M2SL` |
| `initial jobless claims` | `ICSA` |
| `high yield option-adjusted spread` | `BAMLH0A0HYM2` |
| `10-year breakeven inflation rate` | `T10YIE` |
| `broad trade weighted dollar index` | `DTWEXBGS` |
| `WTI crude oil price` | `DCOILWTICO` |
| `total assets of the federal reserve` | `WALCL` |

- chacune lue **deux fois**, `order_by=search_rank` (le défaut de FRED) puis
  `order_by=popularity`, `limit=20` ;
- **une requête sans réponse attendue** : `zzqxjwv` (`limit=20`) ;
- **la taille** : `unemployment rate` à `limit=100` (relevé pour fixer la borne
  haute) ;
- 0,6 s entre deux appels (FRED plafonne à 120 requêtes par minute).

## 2. Ce qui n'est PAS mesuré

- la pertinence au-delà des douze requêtes (aucune mesure ne la garantit) ;
- le contenu des séries trouvées (aucune observation n'est lue) ;
- la recherche `series_id` (`search_type=series_id`), `tag_names` et les
  filtres : hors lot, la route ne les expose pas d'emblée.

## 3. Critères, fixés d'avance

| | critère | seuil |
|---|---|---|
| C1 | FRED répond en 200 JSON, avec en tête `count`, `limit`, `offset`, `order_by` et, sur **chaque** ligne, `id`, `title`, `frequency`, `units`, `observation_start`, `observation_end`, `popularity`, `last_updated` | tous les appels lus |
| C2 | pertinence : la série attendue est dans les **5 premières lignes** | ≥ 10 requêtes sur 12, pour l'un au moins des deux ordres |
| C3 | l'ordre retenu est celui de C2 ; à égalité, `search_rank` (le défaut de FRED) | — |
| C4 | taille compacte (`separators=(",", ":")`) d'une page de 20 lignes | ≤ 25 000 o, **pire des 13 requêtes** |
| C5 | requête sans réponse : HTTP 200, `count` 0, liste vide | oui / non |
| C6 | lignes de `limit=20` portant `observation_end` et `last_updated` non vides | 100 % |
| C7 | latence d'un appel, médiane des 27 appels | ≤ 3 s |

Relevé SANS critère, servi tel quel : la part des lignes dont `observation_end`
a plus de deux ans (séries arrêtées) ; la taille à `limit=100` et la borne
`limit` qui en tient dans 204 800 o (plafond MCP) ; `popularity` min et max.

## 4. Décision, écrite avant la mesure

- **C1, C2, C4 et C6 passent** → R27-1 `PRÊT` : `GET /api/v1/macro/us/series/search?q=&limit=&order_by=`
  et l'outil `macro_us_search`, à la requête, cache court, `source`, heure de
  lecture et ordre servis. Chaque ligne dit si l'identifiant est **lisible par
  `macro_us_series`** (dans la liste fermée) ou non : une série trouvée mais
  non servie ne se présente jamais comme lisible. `limit` par défaut 20, borne
  haute tirée de la taille mesurée à 100. Un `observation_end` ancien est
  servi, jamais filtré ni commenté (aucun verdict « série morte »).
- **C2 échoue** (moins de 10 sur 12 dans les deux ordres) → R27 close sans
  code : une recherche qui ne retrouve pas `UNRATE` n'aide pas un agent ; la
  raison chiffrée entre dans la file.
- **C4 échoue** → `limit` borné plus bas, la borne tirée de la mesure.
- **C5 échoue** (400 ou erreur sur une requête sans résultat) → la route traduit
  ce cas en liste vide nommée `no_match`, jamais en erreur 5xx.
- **C6 échoue** → les champs vides sortent `null` avec la raison, jamais une
  chaîne par défaut.
- **C7 échoue** → pas de lecture synchrone dans le chemin d'un appel MCP sans
  cache ; le cache passe de 5 min à 1 h.

## 5. Résultats

Lecture `--fetch` du 2026-12-03 à 17:36 UTC, depuis le poste (`#843`), gel
`recherche-fred-brut.json`, analyse `recherche-fred.json`. 26 appels (la
requête vide n'est lue qu'une fois).

| | mesuré | verdict |
|---|---|---|
| C1 | 26 appels en 200, forme complète | passe |
| C2 | série attendue dans les 5 premières : **12/12** en `search_rank`, **12/12** en `popularity` | passe |
| C3 | égalité → `search_rank`, le défaut de FRED | — |
| C4 | pire page de 20 : **58 060 o** (25 000 autorisés) ; 89 477 o à 100 lignes | **échoue** |
| C5 | `zzqxjwv` : 200, `count` 0, liste vide | passe |
| C6 | dates non vides : 100 % | passe |
| C7 | médiane 0,403 s | passe |

Relevés sans critère : 13,2 % des lignes de `limit=20` ont un
`observation_end` de plus de deux ans ; `popularity` de 1 à 100.

**Application de §4 (R27-1).** C4 échoue seul, donc « `limit` borné plus bas,
la borne tirée de la mesure ». La charge brute vient des `notes` de FRED :
relayée telle quelle, la borne serait de 8 lignes. La route **projette** donc
neuf champs (`id`, `title`, `frequency`, `units`,
`seasonal_adjustment_short`, `observation_start`, `observation_end`,
`last_updated`, `popularity`) plus `series_key`. `seasonal_adjustment_short`
est gardé parce que `UNRATE` et `UNRATENSA` ont le même titre dans le gel.

Remesure sur la projection, `python -m scripts.measure_recherche_fred_projection`
(sans réseau, relit le gel et passe chaque ligne par la fonction même que la
route appelle) → `recherche-fred-projection.json` :

- page réelle de 20 la plus lourde : **7 124 o** servis (58 060 en brut) ; page
  de 100 : 28 893 o (89 477 en brut) ;
- page PESSIMISTE (les N lignes projetées les plus lourdes de tout le gel, dans
  l'enveloppe de la requête la plus longue) : sous 25 000 o jusqu'à
  **N = 69** ;
- **borne retenue : 50** (18 428 o au pire). La marge couvre un titre plus long
  que les 229 caractères du panel, qui n'est pas le pire cas de FRED ;
- 56 lignes sur 494 sont lisibles par `/macro/us/series` (`series_key` non nul).

Les séries arrêtées sont servies et comptées (`observation_end_over_2y`),
jamais filtrées ni qualifiées.
