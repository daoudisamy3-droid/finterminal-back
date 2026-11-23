# Phase 0 du lot 13-2c — la coupe du communiqué d'EOG

**Protocole écrit et commité AVANT toute lecture d'un document** (2026-11-23).
Il part de ce que 13-1 a laissé (`resultats-texte.md` §5.1 à §5.3) : les 8
communiqués d'EOG font 210 508 à 370 014 octets au format servi, au-dessus du
plafond du relais MCP (204 800 octets), et 13-2b les sert `null` avec
`exceeds_payload_limit`. Les six autres titres et les 45 MD&A extraits passent.

La sonde : `python -m scripts.measure_resultats_coupe`. Deux temps :

- `--fetch` relit les 8 communiqués **par le chemin de l'application**
  (`pair_reports` sur l'index figé de 13-0, puis
  `app.services.edgar._fetch_earnings_document_sync`, celui que sert la route
  de 13-2b) et fige dans `docs/phase0/resultats-coupe-brut.json` le **profil
  ligne par ligne** de chaque texte — octets servis de la ligne, ligne vide ou
  non, ligne de tableau ou non — avec l'empreinte SHA-256 du texte entier.
  Jamais le texte lui-même ;
- sans option, elle relit ce profil et écrit `docs/phase0/resultats-coupe.json` :
  aucun réseau, rejouable au bit près.

Sans identité SEC dans l'environnement (`EDGAR_IDENTITY` ou
`SEC_EDGAR_USER_AGENT`, testée sans être imprimée), ou si un document reste en
erreur réseau après cinq essais à 30 s, `--fetch` sort en **3** sans rien
écrire.

## 1. Les documents, fixés avant lecture

Les 8 rapports d'EOG que `pair_reports` sert sur l'index figé de 13-0
(`resultats-index.json`), et leur communiqué (`document=release`). Rien
d'autre : les autres titres passent déjà entiers.

## 2. Les deux coupes candidates

- **A — en parties.** Le texte est servi en parties numérotées
  (`part` = 1 à `parts`). La coupe se fait à la **dernière ligne vide**
  (`\n\n`) avant le budget d'une partie ; s'il n'y en a aucune dans la seconde
  moitié du budget, à la dernière fin de ligne ; jamais au milieu d'une ligne,
  sauf une ligne qui dépasse seule le budget (comptée). Les parties mises bout
  à bout redonnent le texte **au caractère près**. Budget d'une partie :
  **192 × 1 024 = 196 608 octets** de texte au format servi, ce qui laisse
  8 Ko au reste du payload et à l'enveloppe sous les 204 800.
- **B — la prose seule.** Les lignes de tableau sont retirées. Est « ligne de
  tableau » une ligne qui porte au moins un caractère du bloc Unicode des
  traits de boîte (U+2500 à U+257F), qu'`edgartools` utilise pour dessiner les
  tableaux en texte. Le détecteur est approximatif, et c'est écrit : il ne sert
  qu'à chiffrer B.

## 3. Les mesures, fixées avant lecture

Par communiqué : caractères, octets servis, nombre de lignes, part des octets
dans les lignes de tableau, octets de la prose seule (B), et pour A : nombre de
parties, octets servis de chaque partie, nature de chaque coupe (ligne vide,
fin de ligne, milieu de ligne), et si la coupe tombe **entre deux lignes de
tableau** (au milieu d'un tableau).

Le rapport caractères / octets est relevé : un trait de boîte pèse 3 octets en
UTF-8 pour un caractère.

## 4. Les critères, fixés avant lecture

- **C1 — sans perte.** Pour 8 communiqués sur 8, les parties de A mises bout à
  bout ont la même empreinte SHA-256 que le texte lu (vérifié au `--fetch`, sur
  le texte, et figé).
- **C2 — sous le plafond.** Chaque partie de chaque communiqué, servie dans un
  payload de la forme de 13-2b augmenté de `part` et `parts`, tient sous
  204 800 − 1 024 octets.
- **C3 — peu de parties.** 3 parties au plus pour chacun des 8.
- **C4 — coupe propre.** Relevé, pas éliminatoire : combien de coupes tombent
  sur une ligne vide, combien au milieu d'un tableau.

**Règle de décision, écrite d'avance.** A est retenue si C1, C2 et C3 tiennent.
B n'est retenue que si A tombe : elle **retire les tableaux, qui portent les
chiffres du trimestre** — un communiqué de résultats sans ses chiffres n'est
plus le communiqué, et le servir sous ce nom serait une valeur fabriquée par
omission. B est chiffrée pour que ce refus soit mesuré et non supposé.

Le coût d'A est relevé aussi : la route doit relire le texte entier pour servir
une partie, donc c'est le **texte** qui se cache (et non le payload), sous la
borne de 1 Mo par entrée de cache fixée au lot 10c-1b.

## 5. Résultats

*(à remplir par la lecture ; rien au-dessus de cette ligne ne bouge après)*

Protocole commité et poussé à `da23bc2`, puis lecture le **2026-11-23 vers
04:30 UTC** depuis le pilote, `edgartools` 5.49.0 : **8 communiqués lus sur 8**,
2,3 à 3,6 s chacun, aucune erreur. Figé : `resultats-coupe-brut.json` (profil
ligne par ligne, 70 Ko), mesure : `resultats-coupe.json`.

### 5.1 Verdict

| dépôt du rapport | octets servis | parties | octets de chaque partie | coupes |
|---|---|---|---|---|
| 10-Q 2026-11-05 | 260 039 | 2 | 191 405 ; 68 636 | ligne vide |
| 10-Q 2026-08-04 | 260 985 | 2 | 192 357 ; 68 630 | ligne vide |
| 10-Q 2026-05-05 | 258 582 | 2 | 189 962 ; 68 622 | ligne vide |
| 10-K 2026-02-24 | 370 014 | **3** | 145 352 ; 188 491 ; 36 175 | 2 × ligne vide |
| 10-Q 2025-11-06 | 254 720 | 2 | 192 589 ; 62 133 | ligne vide |
| 10-Q 2025-08-07 | 250 636 | 2 | 188 506 ; 62 132 | ligne vide |
| 10-Q 2025-05-01 | 210 508 | 2 | 192 721 ; 17 789 | ligne vide |
| 10-K 2025-02-27 | 303 164 | 2 | 190 201 ; 112 965 | ligne vide |

- **C1 tenu** : 8 sur 8, les parties bout à bout ont l'empreinte SHA-256 du
  texte lu.
- **C2 tenu** : le plus gros payload de partie pèse **193 214 octets** (10-Q
  2025-05-01, partie 1), sous 203 776. Le reste du payload pèse 493 octets.
- **C3 tenu** : 2 parties, 3 pour le seul 10-K du 2026-02-24.
- **C4** : **9 coupes sur 9 à une ligne vide**, aucune en fin de ligne seule,
  aucune au milieu d'une ligne, aucune entre deux lignes de tableau.
- Les sommes du profil retombent sur les octets servis du texte, 8 sur 8 : le
  profil figé est fidèle.

**A est retenue**, par la règle écrite au §4.

### 5.2 Ce que le verdict cache

- **Le détecteur de tableaux du §2 ne trouve RIEN** : 0 ligne de tableau sur
  690 à 1 052 lignes, et le rapport octets / caractères vaut 1,004 — aucun
  trait de boîte. B, telle que définie d'avance, ne retire donc rien : la
  « prose seule » pèse autant que le texte, et la règle de décision n'en a pas
  besoin (A tient). Diagnostic hors protocole (`mesures/diag_13_2c.py`, non
  versionné), sur le 10-Q du 2026-11-05 : `edgartools` rend les tableaux du
  communiqué **en colonnes alignées par des espaces** — « Cash and Cash
  Equivalents at End of Period   6,599   5,216   3,530 … », et des lignes de
  **1 754 caractères**, presque toutes des espaces de remplissage (« Exploration
  Costs » suivi de blancs). Aucun séparateur ne les distingue de la prose.
- **Les espaces de fin de ligne pèsent 20 % (19,6 à 21,7 %)**, mesuré sur les
  8 par le même diagnostic. Les retirer ne suffit pas : **5 communiqués sur 8
  restent au-dessus du plafond** (206 838 octets pour le plus léger d'entre
  eux, 297 947 pour le 10-K du 2026-02-24). Et ce serait servir un texte
  différent de celui de la source, au caractère près : non retenu.
- **Le texte porte des balises d'image en clair** (`<img alt="…jpg" src=…>`,
  8 dans le 10-Q du 2026-11-05) : c'est ce qu'`edgartools` rend, servi tel
  quel comme le reste.
- **La première partie du 10-K du 2026-02-24 ne pèse que 145 352 octets** :
  aucune ligne vide entre là et le budget. C'est la règle « au moins la moitié
  du budget » qui joue, et elle coûte une troisième partie de 36 175 octets.

### 5.3 Ce que le code reçoit

- `earnings_documents.split_parts`, la règle du §2 A, budget 196 608 octets ;
  **rejouée par l'application sur les 8 textes réels** (`mesures/verif_13_2c.py`,
  non versionné, 2026-11-23 vers 04:45 UTC) : mêmes coupes que la sonde 8 sur 8,
  sans perte, payload de partie au plus 193 222 octets ;
- la route et l'outil MCP prennent `part` (1 par défaut) et servent `parts` ;
  une partie au-delà → 404 ;
- c'est la **lecture** qui se cache (texte entier, 370 274 octets au plus en
  JSON compact, sous la borne de 1 Mo), version de cache v1 → v2 : une partie 2
  ne relit pas la SEC.
