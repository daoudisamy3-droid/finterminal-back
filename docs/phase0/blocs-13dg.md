# Phase 0 de R16 — accumulation d'un bloc 13D/G : la comparaison au dépôt précédent

**Protocole écrit et poussé AVANT toute lecture** (2026-11-16). La sonde :
`python -m scripts.measure_blocs_13dg`, qui relit le gel
`docs/phase0/blocs-13dg-brut.json` et écrit `docs/phase0/blocs-13dg.json`.
Aucun réseau, aucune base : rejouable au bit près sur le fichier figé.

## 0. Ce que la feuille demande, et ce que cette page tranche

La feuille (« Reste à faire », P2, Fiche ticker › Smart Money, source annoncée
`edgartools`) : « Accumulation d'un bloc 13D/G (comparaison au dépôt
précédent) — repère un activiste qui monte ».

`/ownership-filings` sert DÉJÀ les blocs > 5 % (`app/services/ownership.py`) :
jusqu'à 20 dépôts `SCHEDULE 13D/G` et `SC 13D/G`, chacun avec son détenteur,
son CIK, `percent_of_class` et `aggregate_shares` — mais chaque ligne seule.
`www.sec.gov` refuse le poste sans contact déclaré (12-0, 13-1, R12-0), donc
`edgartools` ne lit rien ici ; le payload servi, lui, se lit par le MCP
(`ticker_ownership_filings`). La question de R16-0 : **la comparaison d'un
dépôt au dépôt précédent DU MÊME DÉTENTEUR se calcule-t-elle sur les seules
lignes déjà servies ?** Si oui, R16-1 est un module pur à côté de `blocks`,
sans aucune lecture de plus ; sinon R16-1 doit lire plus loin dans l'index.

Découpage : R16-0 (cette page), R16-1 (back), R16-2 (front).

## 1. Le panel, fixé avant lecture

Celui de R13-0 (`docs/phase0/dilution.md` §1) : **RIO, AIXA, AIXA.DE, EOG,
TMDX, TTAN, 6525.T, RS, MPWR, KEX, ARDX**. Une réponse 404 (hors US) est
comptée comme telle, jamais comme « aucun bloc ».

**Deux témoins**, choisis avant lecture, qui n'entrent dans aucun compte du
panel et servent seulement à savoir si la comparaison TROUVE une paire quand il
doit y en avoir une :

- **CVI** (CVR Energy) : Carl Icahn y dépose des `13D/A` répétés — témoin
  ACTIF ;
- **AAPL** : les grands gestionnaires y déposent des `13G/A` réguliers —
  témoin PASSIF.

## 2. La lecture, fixée avant lecture

**L1** — `ticker_ownership_filings(symbol)`, une fois par symbole, le
2026-11-16. Figés par symbole : `http_status` (et `error` sinon), `counts`
entier ; par ligne de `blocks`, dans l'ordre servi : `filed_date`, `form`,
`schedule`, `is_amendment`, `era`, `holder`, `holder_cik`,
`percent_of_class`, `aggregate_shares`, `degraded`, `degraded_reason`,
`accession_number`. Les préavis (`planned_sales`) ne sont pas figés : hors
feuille. Une réponse arrivée en ligne et non en fichier est transcrite dans
`--extra`, champ par champ (doctrine, R7-0) — et c'est écrit dans le gel.

## 3. Les mesures, fixées avant lecture

Une ligne est **lisible** si `percent_of_class` n'est pas `null`. Le
**précédent** d'une ligne est la ligne du MÊME détenteur dont `filed_date` est
la plus récente STRICTEMENT antérieure (même jour : pas de précédent, compté à
part en M6). Deux clés de détenteur, mesurées côte à côte :

- **K1** = `holder_cik` sans zéros de tête (une ligne sans CIK n'a pas de
  clé K1) ;
- **K2** = `holder` passé par `app.services.committee_risks.label_key`
  (`nfkc_casefold_espaces`, lot 11d).

- **M1 — composition** : par symbole, lignes servies, `counts.blocks_available`,
  par `era`, par `schedule`, lisibles, et la plus ancienne `filed_date`.
- **M2 — paires** : par clé, lignes lisibles qui ont un précédent ; parmi
  elles, **comparables** (précédent lisible aussi) et **précédent illisible**
  (legacy ou dégradé).
- **M3 — sans précédent** : lignes lisibles sans précédent par K1, séparées
  selon que la liste est **pleine** (20 lignes servies = `MAX_BLOCKS`, le
  précédent peut être au-delà) ou **non pleine** (premier dépôt du détenteur
  dans l'histoire servie).
- **M4 — les deux clés** : paires trouvées par K1 seule, par K2 seule, par les
  deux ; pour celles des deux, le précédent est-il le même `accession_number` ?
- **M5 — pourcentage et actions** : sur les paires comparables par K1, signe
  de Δ`percent_of_class` contre signe de Δ`aggregate_shares` ; les paires où
  les deux signes diffèrent (le dénominateur a bougé : rachat, émission) sont
  listées avec leurs chiffres.
- **M6 — bascules** : paires (K1) dont `schedule` passe de `13G` à `13D`
  (passif → actif) ou l'inverse ; et lignes d'un même détenteur au même
  `filed_date`.

## 4. Les critères, fixés avant lecture

- **C1 — les témoins trouvent une paire** : passe si **chacun des deux
  témoins** a au moins une paire comparable par K1. Tombe sinon : la
  comparaison ne se calcule pas sur les lignes servies, et R16-1 doit lire plus
  loin dans l'index.
- **C2 — la clé** : passe si, sur les paires trouvées par K1 ou K2 (panel et
  témoins), **K1 seule et K2 seule sont toutes deux à 0**, et le précédent
  identique dans 100 % des paires des deux. Sinon les paires en désaccord sont
  nommées, et **K1 est retenue par règle** (identifiant SEC, pas un nom) ;
  K2 n'est jamais un repli silencieux.
- **C3 — la profondeur** : passe si aucune ligne lisible du panel n'est sans
  précédent sur une liste pleine (M3). Sinon : la profondeur de 20 coupe des
  paires, chiffré, et le choix (servir `previous_not_in_window` nommé, ou lire
  plus loin) revient à R16-1 avec ce prix.

**Règles décidées avant lecture, quel que soit le résultat** :

1. **Δ des actions servi à côté de Δ du pourcentage, jamais l'un sans
   l'autre** si M5 trouve au moins une paire où leurs signes diffèrent.
2. Un précédent **illisible** (legacy, dégradé) donne une comparaison `null`
   avec sa raison, jamais un Δ calculé contre `0`.
3. Aucun mot « activiste », « accumulation » ni « signal » dans le payload :
   un `13D` est déjà nommé `intent: active` par la route ; R16-1 sert un écart
   daté entre deux dépôts, pas un jugement.

## 5. Résultats (lecture du 2026-11-16, après le protocole `97e2e52`)

Gel : `docs/phase0/blocs-13dg-brut.json`, 200 lignes. Les treize réponses sont
**toutes arrivées en ligne**, aucune en fichier : elles sont transcrites champ
par champ (`transcribed_inline`), et `schedule`, `is_amendment`, `era` sont
rendus par `ownership.classify_form`, la fonction même de la route.
`python -m scripts.measure_blocs_13dg` rejoue tout ce qui suit.

**Couverture** : AIXA (404 « introuvable »), AIXA.DE et 6525.T (404
`out_of_coverage`). Huit titres couverts, **160 lignes servies, 64 lisibles**.

| | lisibles | avec `holder_cik` | paires K1 comparables | paires K2 comparables |
|---|---|---|---|---|
| RIO | 3 | 2 | 1 | 1 |
| EOG | **0** | 0 | 0 | 0 |
| TMDX | 5 | 0 | 0 | 1 (+2 précédent illisible) |
| TTAN | 18 | 0 | 0 | 7 |
| RS | 4 | 0 | 0 | 0 |
| MPWR | 10 | 0 | 0 | 4 (+1) |
| KEX | 8 | 0 | 0 | 2 (+2) |
| ARDX | 16 | 0 | 0 | 10 (+1) |
| *CVI (témoin)* | 7 | 6 | **5** | 5 (+2) |
| *AAPL (témoin)* | 2 | 0 | **0** | 0 |

### 5.1 Les critères

- **C1 tombe sur AAPL.** CVI trouve 5 paires par K1 (Icahn : 67,2 → 68,7 →
  69,8 → 70,8 → 70,8 → 64,1 %). AAPL n'en trouve aucune, par aucune clé : ses
  deux lignes lisibles sont `Vanguard Capital Management` (2026-04-29) et
  `The Vanguard Group` (2025-07-29), deux entités, et le `13G/A` de
  `The Vanguard Group` du 2026-03-26 est servi **sans aucun chiffre**.
- **C2 tombe, et pour une raison que le protocole n'avait pas prévue : K1
  n'existe presque pas.** Sur 64 lignes lisibles du panel, **2 seulement**
  portent un `holder_cik` — et ce sont les deux lignes où RIO se déclare
  lui-même (§5.3). **Toutes les autres lignes structurées sortent
  `holder_cik: null`**, alors que les lignes legacy du même détenteur, lues par
  l'en-tête, en ont un (`FMR LLC` 0000315066, `VANGUARD GROUP INC`
  0000102909…). Cause, lue dans le code : une ligne structurée prend le CIK de
  `reporting_persons[0]` (`edgar.py`, `_parse_block`), que `edgartools` rend
  vide ; seule une ligne legacy passe par `pick_holder`, qui lit les `filers`
  de l'en-tête. Comptes : K1 seule **0**, K2 seule **31**, les deux **7**, et
  sur ces 7 le précédent est **le même 7 fois sur 7**.
- **C3 tombe sur RIO seul**, et sur une ligne qui ne devrait pas être servie
  (§5.3). Aucun autre titre n'a de ligne lisible sans précédent sur une liste
  pleine : la profondeur de 20 ne coupe aucune paire du panel.

### 5.2 Le dénominateur bouge (M5) : la règle 1 s'applique

Deux paires sur les 30 comparables (panel et témoins, K2) ont un pourcentage
qui bouge **sans qu'une seule action change** :

- **CVI**, Icahn, 2026-11-03 → 2026-11-06 : 71 201 875 actions les deux fois,
  **70,8 % → 64,1 %** (−6,7 points) ;
- **RIO**, 2025-06-18 → 2026-04-01 : 19 004 925 actions, **9,5 % → 8,42 %**.

Un « Δ du pourcentage » seul aurait dit qu'Icahn vendait. La règle décidée
avant lecture tient donc : **Δ des actions servi à côté de Δ du pourcentage,
jamais l'un sans l'autre.**

### 5.3 Trois constats hors protocole, nommés comme tels

1. **Sur RIO, deux « blocs » sont des participations DE Rio Tinto dans une autre
   société**, pas des détenteurs de RIO : `holder` `Rio Tinto plc`,
   `holder_cik` 0000863064, le CIK même de l'émetteur (lu dans le chemin de
   `edgar_url`), `13D/A`, 19 004 925 actions. `Company(symbol).get_filings`
   rend les dépôts où la société est déclarante autant que ceux où elle est
   visée, et `pick_holder` n'écarte l'émetteur que sur le chemin legacy. La
   société visée ne se lit pas dans le payload. Dette **D16**.
2. **EOG sort 20 lignes sur 20 sans chiffres** (`parse_budget_exhausted`,
   `parse_skipped_budget` 20) : les préavis passent d'abord et le budget de
   10 s est épuisé avant le premier bloc. Un titre du portefeuille n'a donc
   aucun bloc lisible ce jour-là. Dette **D17**.
3. **Le `13G/A` de `The Vanguard Group` de fin mars 2026 sort sans chiffres sur
   six titres sur sept** (AAPL, TMDX, RS, MPWR, KEX, ARDX ;
   `partial_disclosure`), juste avant les premiers `13G` de
   `Vanguard Capital Management` et `Vanguard Portfolio Management`.
   Hypothèse **non vérifiée** (aucune lecture SEC ici) : un dépôt de sortie à
   0 %, que `coerce_disclosed` change en `null` parce qu'un zéro y est lu comme
   une absence — vrai pour l'ère legacy, peut-être faux pour l'ère
   structurée. À trancher en lisant un de ces dépôts sur le poste.

## 6. Ce que la mesure tranche pour R16-1

**La comparaison ne se sert pas sur les lignes telles qu'elles sont servies
aujourd'hui** : par K1, la clé retenue par règle, elle trouverait **1 paire sur
64 lignes** du panel, et cette paire est une ligne fausse (§5.3.1). K2 en
trouverait 25, mais sur un nom (`BlackRock, Inc.` / `BlackRock Inc.`, deux
entités Vanguard), et le protocole interdit d'en faire un repli silencieux.

Découpage qui en sort :

- **R16-1a** — le CIK du détenteur sur une ligne structurée, pris dans les
  `filers` de l'en-tête comme sur le chemin legacy (même `pick_holder`, qui
  écarte l'émetteur) quand `reporting_persons[0]` n'en a pas ; la règle se
  vérifie sur le payload MCP après déploiement : `holder_cik` non nul sur les
  lignes structurées de CVI, TTAN, ARDX ;
- **R16-1b** — le module pur de comparaison sur K1 : précédent du même CIK,
  Δ des actions et Δ du pourcentage côte à côte, précédent illisible = `null`
  nommé, aucun mot « activiste » ;
- **R16-2** — l'affichage dans Smart Money.

D16 et D17 sont des défauts de la route existante, indépendants de R16 :
ils passent par la file des dettes.
