# Phase 0 du lot 12 — actualités classées par règles : ce que le fil sert, à qui il parle

**Protocole écrit et commité AVANT toute lecture du fil** (2026-11-15). La
sonde : `python -m scripts.measure_actualites_regles`, qui relit le fil figé
`docs/phase0/actualites-fil.json` et écrit `docs/phase0/actualites-regles.json`.
Aucun réseau, aucune base : rejouable au bit près sur le fichier figé.

## 0. Ce que le lot demande, et pourquoi on mesure d'abord le fil

La cellule du lot 12 : des actualités **classées par règles**, **aucun modèle
de sentiment** ; le modèle du comité reçoit la **liste figée d'événements**,
jamais le texte à juger.

Avant de choisir une liste d'événements, il faut savoir si le fil servi en
contient. Une règle qui classe un article suppose que l'article PARLE de la
société : un palmarès « 3 valeurs de dividende à acheter » qui cite RIO au
passage n'est un événement de RIO sous aucune liste. Le découpage du lot :

- **12-0** (cette page) — ce que `ticker_news` sert sur le panel réel, et la
  part des articles qu'une règle mécanique rattache à l'émetteur ;
- **12-1** — la liste fermée d'événements, transcrite d'une source publiée
  (candidate : les rubriques du formulaire 8-K de la SEC — `www.sec.gov` a
  refusé le client du poste en 403 le 2026-11-15, à déposer dans
  `docs/sources/` avant d'être citée) ;
- **12-2** et suivants — le module pur, puis la route et l'outil.

La sonde ne juge AUCUN texte : elle compte. Aucune lecture humaine ou de modèle
ne décide si un article « parle vraiment » de la société — c'est précisément
ce que le lot interdit.

## 1. Le panel, fixé avant lecture

Les positions ouvertes de `portfolio_summary` et la watchlist, au 2026-11-15,
dédoublonnées : **RIO, AIXA, AIXA.DE, EOG, TMDX, TTAN, 6525.T, RS, MPWR, KEX,
ARDX** (11 symboles). AIXA, AIXA.DE et 6525.T sont hors US : la route y saute
Finnhub et passe à FMP (`app/routes/ticker.py`, `get_news`).

Le nom de l'émetteur est le champ `company` servi par `portfolio_summary` ou
`watchlist`, tel quel.

## 2. La lecture, fixée avant lecture

`ticker_news(symbol, limit=30)` par le MCP, une fois par symbole. La route lit
**30 jours** (`from_date = today − 30`) et coupe à `limit`. `30` et non `100`
parce que chaque article pèse ~0,7 Ko avec son résumé et que le fil passe par
le contexte de l'agent ; la troncature est donc MESURÉE, pas évitée : si un
symbole rend 30 articles, sa fenêtre réelle est `now − date la plus ancienne`,
et son débit s'estime sur cette fenêtre.

Champs figés par article : `publishedDate`, `title`, `site`, `url`, et la
LONGUEUR de `text` (pas le texte : il n'entre dans aucune mesure, et il n'est
pas à nous). Par symbole : `source` et `http_status`.

## 3. Les mesures, fixées avant lecture

- **M1 — couverture** : source servie, nombre d'articles, date la plus récente
  et la plus ancienne, troncature (`n == 30`), fenêtre réelle en jours.
- **M2 — doublons** : titres identiques après la clé `nfkc_casefold_espaces`
  du lot 11d (`app/services/committee_risks.py`), au sein d'un symbole.
- **M3 — rattachement à l'émetteur**, deux règles mécaniques :
  - **R_nom** : le *nom court* de l'émetteur figure dans le titre, en mots
    entiers, après la clé `nfkc_casefold_espaces`. Nom court = `company` dont
    on retire, en fin de chaîne et tant qu'il en reste, la ponctuation finale
    et les mots de forme juridique ou de catégorie d'action de cette liste
    fermée : `inc`, `corp`, `corporation`, `co`, `company`, `group`, `plc`,
    `ltd`, `limited`, `se`, `ag`, `sa`, `nv`, `holdings`, `class`, `a`,
    `common`, `stock` ;
  - **R_symbole** : le symbole figure dans le titre entre parenthèses ou après
    `NYSE:`, `NASDAQ:`, `XETRA:`, `TSE:` (casse ignorée), suffixe de place
    retiré (`AIXA.DE` → `AIXA`, `6525.T` → `6525`).
  - Un article est **rattaché** s'il passe R_nom OU R_symbole.
- **M4 — débit rattaché** : articles rattachés ramenés à 30 jours
  (`rattachés × 30 / fenêtre réelle`).
- **M5 — sites** : répartition des articles par `site`.

## 4. Les critères, fixés avant lecture

- Un symbole est **alimenté** si son débit rattaché (M4) atteint **4 articles
  par 30 jours**, soit environ un par semaine — en dessous, une liste
  d'événements tirée du fil serait vide la plupart des semaines.
- **Le lot 12 continue sur le fil d'actualités si au moins 6 des 11 symboles
  sont alimentés.** Sinon il ne se code pas sur ce fil : les événements d'un
  émetteur se liront dans ses dépôts (lot 13), et le lot 12 se réécrit dans
  `docs/chantiers.md` avec la mesure.
- Quel que soit le verdict, la part rattachée du panel (M3) est servie, avec
  ses deux règles séparées, pour que 12-1 sache sur quoi la liste travaillera.

## 5. Résultats

Lecture faite le 2026-11-15 vers 22:30 UTC, **après** le commit du protocole
(`ec387a4`). `python -m scripts.measure_actualites_regles` rejoue tout depuis
`actualites-fil.json` ; `tests/test_measure_actualites_regles.py` épingle les
nombres ci-dessous.

**Deux écarts au §2, écrits ici et non corrigés en douce** : ni l'`url` (un
identifiant Finnhub opaque, qu'aucune mesure ne lit) ni la longueur de `text`
n'ont été figés — cette longueur ne se compte pas sans relire le fil hors du
MCP, et aucune mesure du §3 ne s'en sert.

### 5.1 Verdict : le critère est tenu, 8 symboles sur 11

| symbole | source | articles | fenêtre réelle | R_nom | R_symbole | rattachés | par 30 j |
|---|---|---:|---:|---:|---:|---:|---:|
| RIO | finnhub | 30 (tronqué) | 20,4 j | 12 | 2 | 12 | 17,7 |
| AIXA | **none** | 0 | — | — | — | — | `null` |
| AIXA.DE | **none** | 0 | — | — | — | — | `null` |
| EOG | finnhub | 30 (tronqué) | 9,3 j | 11 | 3 | 11 | 35,6 |
| TMDX | finnhub | 30 (tronqué) | 11,2 j | 26 | 10 | 26 | 69,7 |
| TTAN | finnhub | 11 | 30 j | 4 | 1 | 4 | **4,0** |
| 6525.T | **none** | 0 | — | — | — | — | `null` |
| RS | finnhub | 30 (tronqué) | 10,3 j | **0** | 2 | 2 | 5,8 |
| MPWR | finnhub | 30 (tronqué) | 9,9 j | 7 | 7 | 12 | 36,3 |
| KEX | finnhub | 30 (tronqué) | 23,3 j | 24 | 10 | 24 | 30,9 |
| ARDX | finnhub | 25 | 30 j | 24 | 9 | 24 | 24,0 |

**8 symboles alimentés sur 11, seuil 6 : le lot 12 continue sur ce fil.**
Panel : 216 articles, **115 rattachés (53,2 %)**, médiane par symbole 40 %.
Aucun doublon de titre au sein d'un symbole. Sites : Yahoo 152, Benzinga 37,
SeekingAlpha 19, ChartMill 7, Fintel 1.

### 5.2 Ce que le verdict cache

- **Les trois titres hors US n'ont AUCUN article** (`source: none`), dont
  AIXA et AIXA.DE, **19,6 % du portefeuille**. La route saute Finnhub hors US
  et FMP ne rend rien. Une liste d'événements tirée de ce fil sera donc
  **américaine** ; elle doit le dire, et une ligne vide hors US est une
  absence de couverture, pas une absence d'événement.
- **TTAN tient le seuil tout juste** : 4 articles rattachés en 30 jours non
  tronqués, sur 11 servis. Un article de moins et le verdict passait à 7 sur 11
  — toujours au-dessus de 6, mais c'est la marge.
- **Près d'un article sur deux ne parle pas de l'émetteur par son nom** : 101
  sur 216. Pour RIO, 18 sur 30 (palmarès de valeurs de dividende, marché
  londonien, communiqués d'autres minières). La liste d'événements de 12-1 ne
  peut donc PAS prendre le fil entier : sans le rattachement, elle classerait
  la nomination d'un directeur chez Energy Fuels comme un événement de RIO.
- **La forme juridique du nom ne protège pas d'un homonyme, et un nom trop
  court en fabrique** : sur RS, le nom court `reliance steel & aluminum`
  n'apparaît dans **aucun** titre (les titres disent « Reliance ») — seul le
  symbole rattache 2 articles. Raccourcir le nom à « Reliance » rattacherait
  aussi « Reliance Global Group Schedules… » (un autre émetteur, Nasdaq : XGPU
  selon son propre communiqué) et « Reliance plans $4.6bn investment in Andhra
  Pradesh… ». Le nom court reste donc celui du protocole, et RS est servi avec
  son débit réel, faible.
- **Un titre qui cite plusieurs sociétés est rattaché à chacune** : « Moderna,
  JFrog, TransMedics, Ubiquiti And Other Big Stocks Moving Higher On Friday »
  compte pour TMDX. Le rattachement dit « le titre nomme l'émetteur », jamais
  « l'article porte sur lui » — limite nommée pour 12-1.
- **R_symbole seule rattache 7 articles** (5 sur MPWR, 2 sur RS) que le nom
  manque : les deux règles se complètent, aucune ne suffit.

### 5.3 Ce que 12-1 reçoit

- Le fil Finnhub par titre, US seulement, rattaché par **R_nom OU R_symbole**
  telles qu'écrites au §3 ; hors US, `null` nommé.
- La liste fermée d'événements reste à fixer, **transcrite d'une source
  publiée**. Candidate : les rubriques du formulaire 8-K — que le dépôt utilise
  déjà pour les alertes de dépôts (`docs/filing-alerts.md` §2) sans avoir
  déposé le texte officiel. `www.sec.gov` refuse en 403 un client qui ne
  déclare pas de contact, et on ne déguise pas le client : le formulaire se
  dépose depuis un navigateur. **Fait le 2026-11-24 (12-1)**, le contact
  déclaré de `#339` ayant levé le refus : `docs/sources/sec-form-8-k.md`,
  24 rubriques retenues comme événements.
