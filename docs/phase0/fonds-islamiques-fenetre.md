# D48 — SPUS, HLAL et UMMA sortent en `no_public_nport`

## 1. Le symptôme (2026-11-27, 15:30 UTC, MCP)

`ticker_islamic_funds("EOG")` et `("TMDX")` servent `held: null` /
`no_public_nport` sur `S000067283` (SPUS), `S000065986` (HLAL) et `S000074340`
(UMMA). Les quatre séries Amana répondent. Cause **supposée** :
`MAX_DOCS_PER_TRUST = 12` — la route lit les douze N-PORT les plus récents du
trust et ces trusts déposent pour beaucoup d'autres séries.

## 2. Protocole, fixé avant la lecture

`python -m scripts.measure_fonds_islamiques_fenetre --fetch` : le vrai
`EDGARService` (même client, même timeout de 15 s, même limiteur), sans cache.

- **Référence** : pour chaque trust, son index `submissions`, puis ses
  `NPORT-P` / `NPORT-P/A` dans l'ordre de la route (`nport_filings`) jusqu'à
  avoir trouvé chaque série voulue, 600 documents au plus. On note le **rang**
  de chaque série, le nombre de requêtes, les octets et la durée.
- **Voie A, `fenetre`** : relever la borne. Son prix EST la durée de la
  référence ; une seule lecture suffit à la refuser si elle dépasse 15 s.
- **Voie B, `atom`** : la liste `browse-edgar` de la série (celle de `#507`,
  quittée par D26 pour ses `ReadTimeout`), puis le document. Six tours.
- **Voie C, `efts`** : la recherche plein texte `efts.sec.gov` du `seriesId`,
  forme `NPORT-P`, le dépôt le plus récent par (date, accession), puis le
  document. Six tours.

Critères :

- **C1** — exactitude : sur les sept séries, la voie choisit le **même dépôt**
  (même accession) que la référence, et son document porte le `seriesId`.
- **C2** — la voie réussit **6 tours sur 6** (toutes ses requêtes en 200).
- **C3** — son tour le plus long reste **sous 15 s**.

Décision écrite d'avance : A passe C3 → la borne est relevée (le changement le
plus petit). Sinon, parmi B et C, celle qui passe C1, C2 et C3 (la moins de
requêtes si les deux). Si aucune ne passe : rien dans `app/`, et la suite est
une lecture planifiée hors de la requête, à écrire comme un lot à part.
