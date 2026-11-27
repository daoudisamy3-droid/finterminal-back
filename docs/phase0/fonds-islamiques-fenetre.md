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

## 3. Résultat (2026-11-27, 15:39 UTC) — gel `fonds-islamiques-fenetre.json`

La cause supposée est **confirmée**. Rang du dernier N-PORT de chaque série dans
l'index de son trust, pour une borne de 12 :

| série | rang | trust | N-PORT dans l'index |
|---|---|---|---|
| SPUS | **17** | 1742912 (Tidal) | 352 |
| UMMA | **34** | 1683471 (Listed Funds) | 299 |
| HLAL | **37** | 1683471 (Listed Funds) | 299 |
| Amana (4) | 4 à 7 | 766285 | 125 |

| voie | C1 (même dépôt) | C2 | C3 (tour le plus long) | requêtes |
|---|---|---|---|---|
| A `fenetre` | référence | — | **19,4 s : refusée** | 3 index + 61 documents |
| B `atom` | aucun écart | **3 sur 6** | **34,6 s** : refusée | 14 |
| C `efts` | aucun écart | **6 sur 6** | **4,9 s** | 14 |

**Décision (§2) : la voie C.** `read_snapshot` cherche chaque `seriesId` dans la
recherche plein texte de la SEC, prend le `NPORT-P` / `NPORT-P/A` le plus récent
du trust, et vérifie que le document porte bien la série.

Forme de la réponse, relue après la décision : 19 à 32 résultats par série,
rectificatifs `NPORT-P/A` compris, tous du bon déclarant ; une page en montre
100. Au-delà (une quinzaine d'années de dépôts trimestriels) la série sort en
`document_unreadable` au lieu de choisir au hasard.

## 4. Vérifié après le correctif

`read_snapshot` avec le vrai `EDGARService`, sans Redis, 3,8 s : les sept séries
au rapport du 2026-08-31. EOG dans SPUS (0,199 %) et HLAL (0,197 %), CRWD dans
SPUS (0,605 %) — les valeurs relevées le 2026-11-23 ; TMDX dans aucune.

## 5. Prix nommé

- La route dépend d'`efts.sec.gov`, la recherche de la SEC, au lieu de l'index
  du trust. Déjà utilisée par d'autres familles du back.
- Le délai entre un dépôt et son apparition dans la recherche n'est **pas
  mesuré**. Pendant ce délai le rapport précédent serait servi, avec sa date.
