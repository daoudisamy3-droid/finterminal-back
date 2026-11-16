# Phase 0 de R13 — dilution à venir : enregistrement S-3 et programme ATM

**Protocole écrit et commité AVANT toute lecture** (2026-11-16). La sonde :
`python -m scripts.measure_dilution`, qui relit le gel `docs/phase0/dilution-brut.json`
et écrit `docs/phase0/dilution.json`. Aucun réseau, aucune base : rejouable au
bit près sur le fichier figé.

## 0. Ce que la feuille demande, et ce que cette page tranche

La feuille (« Reste à faire », P2, Fiche ticker › Qualité, source annoncée
`edgartools Prospectus424B`) : signaler la **dilution à venir** — une
**étagère** S-3 (l'émetteur peut émettre sans nouvel enregistrement pendant
trois ans) et un **programme ATM** (vente d'actions au fil de l'eau sur le
marché, Rule 415(a)(4), annoncé par un supplément de prospectus 424B).

`www.sec.gov` refuse le poste sans contact déclaré (12-0, 13-1, R12-0) :
`edgartools` ne peut rien lire ici. Ce que le MCP sert déjà de la SEC, en
revanche, se mesure : l'**index** des dépôts (`ticker_filings`) et la
**recherche plein texte** (`ticker_filings_search`). La question de R13-0 :
**ces deux lectures suffisent-elles à signaler une étagère et un ATM, sans lire
un seul document ?** Si oui, R13-1 est un module sur des lectures déjà
servies ; sinon R13-1 lit le texte et se bloque comme 13-1.

Découpage : R13-0 (cette page), R13-1 (back), R13-2 (front).

## 1. Le panel, fixé avant lecture

Celui de 13-0 (`docs/phase0/resultats-documents.md` §1) : **RIO, AIXA,
AIXA.DE, EOG, TMDX, TTAN, 6525.T, RS, MPWR, KEX, ARDX**. AIXA, AIXA.DE et
6525.T rendent 404 `out_of_coverage`, compté comme tel.

**Deux témoins positifs**, choisis avant lecture parce que leurs programmes ATM
de 2024-2025 ont été publics et répétés : **MSTR** et **RIOT**. Ils ne
servent qu'à savoir si la lecture TROUVE un ATM quand il y en a un ; ils
n'entrent dans aucun compte du panel.

## 2. Les lectures, fixées avant lecture

**Fenêtre : 36 mois** (durée de vie d'une étagère, Rule 415(a)(5)), du
2023-11-16 au 2026-11-16 inclus, sur la date de dépôt.

- **L1 — index** : `ticker_filings(symbol)`, une fois par symbole. Figés par
  ligne de `filings.recent`, pour les seules formes de la famille étagère
  (`S-3`, `S-3/A`, `S-3ASR`, `S-3MEF`, `S-3D`, `S-3DPOS`, `POS AM`, `EFFECT`,
  `F-3`, `F-3/A`, `F-3ASR`) et prospectus (toute forme qui commence par
  `424B`) dans la fenêtre : `form`, `filingDate`, `accessionNumber`, `fileNumber`.
  Par symbole : `http_status` ou `error`, le nombre de lignes de `recent` et la
  plus ancienne `filingDate` — postérieure au 2023-11-16, la fenêtre est
  **tronquée** et c'est écrit. Un refus de taille du client est un refus,
  nommé, jamais un « aucun dépôt ».
- **L2 — plein texte** : `ticker_filings_search(symbol, q)` avec deux requêtes
  fixées, **Q1 = `"at-the-market"`** et **Q2 = `"at the market offering"`**
  (guillemets compris : expression exacte). Figés par réponse :
  `hits.total.value` et `hits.total.relation`, le nombre de résultats rendus ;
  par résultat : `adsh`, `form`, `root_forms`, `file_date`. Union par `adsh`.

## 3. Les mesures, fixées avant lecture

- **M1 — étagère** : par symbole, nombre de dépôts de chaque forme de la
  famille étagère dans la fenêtre, date de la plus récente `S-3`, `S-3ASR` ou
  `F-3*`, et si une `S-3ASR` (enregistrement automatique, émetteur bien établi)
  en fait partie.
- **M2 — prospectus** : par symbole, nombre de 424B par forme (`424B2`,
  `424B3`, `424B5`, `424B7`…) dans la fenêtre.
- **M3 — ATM au plein texte** : par symbole, documents de Q1 ∪ Q2 dans la
  fenêtre, par forme racine ; ceux dont la forme commence par `424B` à part.
- **M4 — mention sans programme** : symboles du panel dont les documents de M3
  ne sont que des `10-K`, `10-Q` ou `8-K`, sans aucun `424B`.

## 4. Les critères, fixés avant lecture

- **C1 — l'étagère se lit sur l'index** : passe si aucun symbole couvert
  (panel et témoins) n'a sa fenêtre tronquée ni sa lecture refusée. Sinon les
  symboles sont nommés : l'index seul ne suffit pas pour eux.
- **C2 — l'ATM se trouve au plein texte** : passe si **chacun des deux
  témoins** a au moins un document `424B*` dans la fenêtre sur Q1 ∪ Q2.
  Tombe sinon : signaler un ATM exige de lire le texte, et R13-1 se bloque sur
  `www.sec.gov` comme 13-1.
- **C3 — la recherche est complète** : passe si, pour chaque symbole et
  chaque requête, le nombre de résultats rendus égale `hits.total.value` avec
  `relation` = `eq`. Sinon la réponse est coupée (une page d'efts) et le
  symbole est nommé : R13-1 devrait paginer, ce que la route ne fait pas.

**Règle décidée avant lecture, quel que soit le résultat** : seul un document
`424B*` qui contient l'expression compte comme **signe de programme** ; une
mention dans un `10-K`, `10-Q` ou `8-K` se servirait comme « mentionné dans »,
jamais comme un programme (M4 compte ce que la règle évite).

Aucun verdict de dilution, aucun seuil de « risque » : la feuille demande un
signal daté et sourcé.

## 5. Résultats (lus le 2026-11-16 entre 17:50 et 18:00 UTC, par le MCP)

`python -m scripts.measure_dilution` → `C1 True [] | C2 True [] | C3 False ['MSTR']`.
Gel : `docs/phase0/dilution-brut.json` (57 lignes d'index, 13 symboles).

**Écarts au protocole, nommés.** (1) Neuf symboles ont rendu leurs recherches
EN LIGNE, sans fichier (même cas que R7-0) : leurs documents de la fenêtre ont
été transcrits à la main, **un par dépôt** (`adsh`), dans le `--extra` ; ceux
arrivés en fichier gardent un résultat par pièce. L'union par `adsh` rend les
deux formes équivalentes (test `test_union_counts_one_document_per_filing`).
(2) MPWR, Q2 : premier appel en 503 (« toutes les sources ont échoué »), le
second en 200 ; seul le second est figé. (3) AIXA rend 404 « introuvable » et
non `out_of_coverage` — déjà vu en 13-0.

### 5.1 Ce que dit l'index (M1, M2) — C1 passe

Aucune fenêtre tronquée sur les 10 symboles couverts : sur 36 mois, l'index
`recent` porte toute l'étagère.

| titre | étagère (fenêtre) | dernier enregistrement | 424B (fenêtre) |
|---|---|---|---|
| ARDX | `S-3ASR` ×1 | `S-3ASR` 2025-11-03, 333-291230 | aucun |
| EOG | `S-3ASR` ×1 | `S-3ASR` 2024-12-20, 333-283988 | `424B2` ×3, `424B5` ×4 |
| RIO | `F-3ASR` ×1, `EFFECT` ×1 | `F-3ASR` 2026-05-07, 333-295627 | `424B2` ×1, `424B5` ×1 |
| TTAN | `EFFECT` ×1 | aucun | `424B4` ×1 (2024-12-12) |
| TMDX, RS, MPWR, KEX | aucune | aucun | aucun |
| *MSTR (témoin)* | `S-3ASR` ×2 | `S-3ASR` 2025-01-27 | `424B5` ×31, `424B2` ×2, `424B3` ×2 |
| *RIOT (témoin)* | `S-3ASR` ×1 | `S-3ASR` 2024-08-09 | `424B5` ×2, `424B7` ×2 |

**Une étagère n'est pas une dilution.** EOG a une `S-3ASR` et sept 424B, et
**aucun** document ne contient l'une des deux expressions : ses 424B2/424B5
vont avec des émissions que la phrase ATM ne touche jamais. L'index ne dit pas
si une étagère sert des actions ou de la dette. TTAN : `424B4` + `EFFECT` le
même mois = l'introduction en bourse de décembre 2024, pas une étagère.

### 5.2 Ce que dit le plein texte (M3, M4) — C2 passe

**Les deux témoins sont trouvés** : RIOT a deux `424B5` dans la fenêtre qui
contiennent l'expression, le 2024-02-26 et le 2025-12-31 — **chacun le même
jour qu'un 8-K** qui la contient aussi (accord de vente) ; MSTR en a neuf. Chaque
424B trouvé au plein texte est aussi dans l'index (0 manquant).

**Mais la règle « seul un 424B compte » manque le seul ATM probable du panel.**
ARDX : 14 documents dans la fenêtre — **neuf 10-Q, trois 10-K, une `S-3ASR`**
(2025-11-03, avec une pièce `EX-1.2` qui contient l'expression) et une
`DEF 14A` — **aucun 424B**. Un émetteur bien établi peut loger le prospectus de
l'ATM DANS l'enregistrement automatique, sans supplément 424B ; l'enregistrement
le porte alors seul. Appliquée telle qu'écrite, la règle classe ARDX « mentionné
dans », jamais « programme ».

**Et un 424B n'est pas toujours le supplément d'un ATM** : les deux `424B7`
de RIOT (revente par des actionnaires, 2024-12-20 et 2025-04-24) contiennent
l'expression en passant.

**Bruit hors émetteur** : RIO a un seul document, une pièce d'un `SC 13D/A`
(2023-11-29) déposé sur **Western Copper & Gold**, dont RIO est co-déposant —
l'ATM est celui de l'autre société. Le filtre par CIK ne l'écarte pas.

M4 : ARDX et RIO sont les deux titres du panel « mentionnés sans 424B ».
TMDX : 7 et 6 documents, **tous antérieurs à 2023** (étagères de 2020 et 2022,
expirées). EOG, MPWR, RS, KEX, TTAN : zéro document, sur les deux requêtes.

### 5.3 Complétude de la recherche — C3 tombe sur MSTR

| titre | Q1 total / rendus | Q2 total / rendus |
|---|---|---|
| MSTR | **275 / 100** | **194 / 100** |
| RIOT | 94 / 94 | 68 / 68 |
| ARDX | 73 / 73 | 41 / 41 |
| autres | ≤ 7, complets | ≤ 6, complets |

La route sert **une page de 100** classée par pertinence, toutes dates
confondues. Sur MSTR, l'index porte **31** `424B5` dans la fenêtre ; le plein
texte en rend **9**. Un émetteur très actif est donc sous-compté sans que rien
ne le dise.

### 5.4 Ce que R13-0 tranche pour R13-1

1. **L'étagère se sert depuis l'index, sans lecture** (C1) : forme, date,
   numéro de dossier et fin de validité (+ 3 ans) du dernier `S-3`, `S-3ASR`,
   `F-3` ou `F-3ASR`, avec `S-3ASR` nommé. Servie comme **capacité d'émettre**,
   jamais comme dilution (cas EOG).
2. **Le signe d'ATM se trouve au plein texte, sans lire un document** (C2), mais
   la règle du protocole est **trop étroite** (ARDX) et **trop large** (424B7 de
   RIOT, 13D de RIO). Règle à tester en R13-1 sur ce même gel, et seulement
   alors adoptée : un document de l'expression dont la forme racine est
   `424B5` **ou** un enregistrement (`S-3`, `S-3ASR`, `F-3`, `F-3ASR`) — ce qui
   retient RIOT ×2, ARDX ×1, MSTR, et écarte 424B7, `SC 13D`, rapports et
   circulaires. Les 10-K et 10-Q restent servis comme « mentionné dans ».
3. **La lecture plein texte ne peut pas être celle de la route actuelle**
   (C3) : une page de 100 sans borne de date coupe MSTR à 9 suppléments sur 31.
   R13-1 doit borner la requête (formes et dates côté `efts`) ou paginer, et
   **mesurer d'abord** que la borne rend les 31 de MSTR — sans quoi un
   compteur coupé se servirait sans le dire.
4. Hors couverture SEC (AIXA, AIXA.DE, 6525.T) : `null` nommé, jamais
   « aucune étagère ».

Aucun verdict de dilution, aucune note de risque.

## 6. R13-1a — l'étagère servie, et sa limite de trois ans (2026-11-16)

R13-1 est découpé : **R13-1a** (l'étagère, depuis l'index — C1), **R13-1b**
(le signe d'ATM au plein texte borné — C3 à lever d'abord). `efts.sec.gov`
répond **403** au poste sans contact déclaré (remesuré le 2026-11-16 à 18:30
UTC, requête bornée `forms=424B5` + dates sur MSTR) : la mesure que §5.4.3
exige ne se fait pas ici, R13-1b attend sa sonde.

**La limite de trois ans court depuis la date d'effet** (17 CFR
230.415(a)(5)), que l'index porte de deux façons :

- étagère **automatique** (`S-3ASR`, `F-3ASR`) : effective au dépôt — c'est le
  cas des **sept** enregistrements de la fenêtre au §5.1, tous automatiques ;
- **non automatique** (`S-3`, `F-3`) : un avis `EFFECT` du même numéro de
  dossier. Aucun cas au panel ; **mesuré sur les index entiers de
  `tests/fixtures/cik_cinq_familles/`** : DMRC dépose une `S-3` le 2023-06-23
  (333-272903), effective le **2023-07-19**, et le même dossier reçoit un
  second `EFFECT` le **2026-05-21** (amendement après effet). La limite part
  du PREMIER avis daté du dépôt ou après : **2026-07-19**. DMRC dépose sa
  `S-3` suivante le 2026-07-07, effective le 2026-07-13 — six jours avant la
  limite de l'ancienne, ce qui recoupe la règle. Sans avis dans l'index : limite
  `null` + `no_effect_notice_in_index`.

Une étagère dont la limite est passée sort du bloc : EOG `S-3ASR` du
2021-12-16 (fin le 2024-12-16), XOM `S-3ASR` du 2023-03-10 (fin le
2026-03-10). **Complétude** : une page de `files` dont `filingTo` atteint la
fenêtre (ou sans `filingTo`) rend `index_complete_for_window: false` — vrai
sur aucun index réel lu, construit sur celui de CLBK reculé au 2025-01-01. Taille
au format compact : **250 o** sans étagère (TMDX), 546 o pour une (ARDX),
**843 o** pour deux (MSTR) — contre 49 à 169 Ko pour `/quality` lui-même. Non lus, nommés : un retrait (`RW`) ou un
remplacement avant la limite — la limite reste une borne haute.

Tout est rejoué par `tests/test_shelf_registration.py` (gel du §5 et index
entiers).
