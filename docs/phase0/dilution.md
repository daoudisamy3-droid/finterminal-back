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

## 5. Résultats

*(rempli après la lecture)*
