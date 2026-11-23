# D26 — `/islamic-funds` sort en 503 : la lecture des quatorze documents SEC

## 1. Le symptôme (2026-11-23, 15:35 UTC)

- **Production** : `ticker_islamic_funds("EOG")` au MCP rend **503** deux fois
  de suite (« toutes les sources ont échoué »), quelques heures après la
  fusion de `#507`. Aucune réponse n'a donc jamais été mise en cache : le
  résultat réduit ne se cache qu'après une lecture complète.
- **Poste du pilote** (vraie route, application montée, sans Redis), en
  préparant la fixture de R14-2 : **un appel sur deux** sort en 503 —
  EOG, NVO, VOXR, ZZZZQ en 503, CRWD, RIO, AIXA.DE, ZZZZQ en 200, en
  alternance. Le journal dit `erreur réseau : ` avec un message vide, 13 à
  15 s après la dernière requête servie : la signature d'un `ReadTimeout`
  httpx (timeout du client `EDGARService` : 15 s).
- La route lit **quinze** documents (la table des fonds, puis sept listes Atom
  et sept N-PORT) en `asyncio.gather` : **une seule** requête qui traîne fait
  tomber toute la réponse. La Phase 0 de R14-0 les avait lus **un par un**,
  avec un timeout de 60 s : la lecture concurrente n'a jamais été mesurée.

## 2. Protocole, fixé avant la lecture

`scripts/measure_fonds_islamiques_lecture.py --fetch` : le vrai
`EDGARService` (même client, même timeout de 15 s, même limiteur), sans cache,
six tours, chaque tour en `parallele` (l'ordonnancement de `#507`) puis en
`serie` (les mêmes requêtes une à une). Chaque requête est notée : URL,
durée, issue, type d'exception et sa cause.

- **C1** : un tour réussit si ses quinze requêtes (hors table) rendent 200.
- **C2** : l'ordonnancement retenu réussit **6 tours sur 6**.
- **C3** : son tour le plus long reste **sous 15 s**.

Décision écrite d'avance : si `serie` passe C2 et C3 et que `parallele`
échoue C2, la route lit en série. Si les deux échouent C2, la cause n'est pas
l'ordonnancement : on regarde les requêtes en erreur avant de coder.

## 3. Première lecture (2026-11-23, 14:42 UTC) — gel `fonds-islamiques-lecture-1.json`

| ordonnancement | tours réussis | médiane | tour le plus long |
|---|---|---|---|
| `parallele` (#507) | **4 sur 6** | 9,94 s | 15,13 s |
| `serie` | **4 sur 6** | 15,27 s | 28,08 s |

**Les deux échouent C2**, donc la cause n'est pas l'ordonnancement. Les
**quatre** erreurs sont des `ReadTimeout` à 15 s, et **toutes** tombent sur la
liste Atom `cgi-bin/browse-edgar` (séries S000022508, S000074340,
S000026568, S000067283) — jamais sur un N-PORT (`Archives/`), jamais sur la
table des fonds. Les listes qui répondent le font en 0,3 à **13,76 s** ; les
documents en moins d'une seconde. La lenteur est celle de la page
`browse-edgar` elle-même. Lire en série la rend seulement plus visible (une
attente s'ajoute aux autres au lieu de les recouvrir).

## 4. Second protocole, fixé avant la seconde lecture : la voie `submissions`

La liste Atom ne sert qu'à trouver le dernier N-PORT d'une série. L'index
JSON `data.sec.gov/submissions/CIK##########.json` du **trust** liste ses
dépôts (forme, accession) sans passer par `browse-edgar` ; il ne porte pas la
série, mais chaque N-PORT dit la sienne (`genInfo/seriesId`, déjà relu par la
route pour C2 de R14-0). Voie `submissions` : un index par trust (trois :
SP Funds, Wahed, Amana), puis ses `NPORT-P` / `NPORT-P/A` du plus récent au
plus ancien jusqu'à trouver chaque série voulue, douze documents au plus par
trust.

Même sonde, troisième mode, six tours. Critères :

- **C2** et **C3** comme au §2 ;
- **C4** : sur chaque tour où la voie Atom est aussi complète, la voie
  `submissions` choisit le **même dépôt** (même accession) pour chaque série.

Décision écrite d'avance : `submissions` passe C2, C3 et C4 → la route quitte
`browse-edgar`. Sinon, ticket : la route resterait en 503 la moitié du temps,
et ce n'est pas à moi de choisir entre un timeout plus long et autre chose.

## 5. Seconde lecture (2026-11-23, 14:46 UTC) — gel `fonds-islamiques-lecture.json`

| voie | tours réussis | médiane | tour le plus long |
|---|---|---|---|
| `parallele` (#507) | 4 sur 6 | 7,82 s | 15,23 s |
| `serie` | 4 sur 6 | 17,14 s | 21,54 s |
| **`submissions`** | **6 sur 6** | **1,73 s** | **1,90 s** |

- **C2 et C3 passent** pour `submissions` ; sa requête la plus lente a pris
  0,25 s. Les cinq erreurs des deux autres voies sont encore toutes des
  `ReadTimeout` sur `browse-edgar`. Sur les deux lectures : **8 tours sur
  24 en échec** par la liste Atom, **0 sur 6** par l'index.
- **C4 passe** : sur les tours où les deux voies sont complètes, la voie
  `submissions` choisit le même dépôt pour **56 séries sur 56**.
- Prix : 16 requêtes au lieu de 14 (trois index au lieu de sept listes, et
  six N-PORT d'autres séries de SP Funds lus pour rien avant celui de SPUS).

**Décision (§4) : la route quitte `browse-edgar`.** `read_snapshot` lit un
index par trust, l'un après l'autre comme mesuré, puis ses N-PORT du plus
récent au plus ancien, douze au plus. Une série reconnue dans son document
n'a plus de `series_mismatch` possible : la raison disparaît. Un document
illisible fait tomber les séries encore cherchées dans son trust
(`document_unreadable`) — on ne sait pas de quelle série il était, et un
dépôt plus ancien ne le remplace pas.

## 6. Vérifié après le correctif

Vraie route, application montée, vrai `EDGARService`, **sans Redis** (chaque
appel relit la SEC), huit appels de suite le 2026-11-23 à 14:50 UTC : **8
sur 8 en 200**, 2,8 s chacun. Présences du §4 de R14-0 retrouvées : EOG dans
SPUS (0,199 %) et HLAL (0,197 %), CRWD dans SPUS (0,605 %), RIO dans Amana
Developing World (3,688 %).
