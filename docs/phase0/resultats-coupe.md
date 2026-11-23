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
