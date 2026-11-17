# Phase 0 de R39 — les lettres de commentaires de la SEC : ce que l'index en dit

**Protocole écrit et poussé AVANT la lecture du panel** (2026-11-17). La sonde :
`python -m scripts.measure_lettres_commentaires`, qui relit l'index figé
`docs/phase0/lettres-commentaires-brut.json` et écrit
`docs/phase0/lettres-commentaires.json`. Aucun réseau, aucune base : rejouable
au bit près sur le fichier figé.

**Une lecture a précédé ce protocole, et c'est écrit** : `ticker_filings("EOG")`,
le 2026-11-17 à 13:34 UTC, pour savoir si l'index servi porte ces lignes. Il les
porte (9 `CORRESP` et 8 `UPLOAD` de 2021-06 à 2022-09, `core_type` `CORRESP` et
`LETTER`). Les critères ci-dessous ne sont pas tirés de ces dates : la règle de
fil est fixée sans seuil choisi sur EOG, et sa sensibilité est mesurée.

## 0. Ce que la feuille demande, et ce que cette page tranche

La feuille R39 de l'arborescence : « Lettres de commentaires de la SEC
(CORRESP) — Fiche ticker › Qualité — alerte comptable précoce ». Quand les
services de la SEC relisent un rapport, ils écrivent à l'émetteur (`UPLOAD`,
la lettre du régulateur), l'émetteur répond (`CORRESP`), et l'échange se clôt
par une lettre de fin. Les deux côtés sont rendus publics **après** la clôture
de la revue : la série est donc toujours en retard sur l'échange réel, et ce
retard ne se lit pas dans l'index (la date propre de chaque lettre est dans son
texte).

Découpage :

- **R39-0** (cette page) — sur l'**index** (`ticker_filings`, colonnes
  parallèles de `filings.recent`) : combien de lignes, jusqu'où l'index remonte,
  si les lignes se regroupent en **fils** lisibles, ce que pèse un bloc ;
- **R39-1** — le bloc servi, tiré de l'index déjà caché par `/filings` (aucun
  appel sortant de plus), dans la forme que les critères §4 autorisent ;
- **R39-2** — l'affichage dans Qualité.

Le **sujet** d'une lettre (quel rapport, quel poste comptable) est dans son
texte, sur `www.sec.gov`, qui refuse le poste sans contact déclaré (arbitrage
`#339`). Il est hors de cette Phase 0 et hors de R39-1.

## 1. Le panel, fixé avant lecture

Les titres SEC du panel des lots 12-0 et 13-0 (positions ouvertes et watchlist
au 2026-11-15) : **RIO, EOG, TMDX, TTAN, RS, MPWR, KEX, ARDX**. AIXA, AIXA.DE et
6525.T sont hors couverture SEC (mesuré à 13-0) et ne sont pas relus.

## 2. La lecture, fixée avant lecture

`ticker_filings(symbol)` par le MCP, une fois par symbole. Figés par symbole :
`http_status`, le nombre de lignes de `recent`, la plus ancienne et la plus
récente `filingDate` de `recent`, le nombre de pages `files` (l'histoire plus
ancienne, que l'outil ne sert pas), et **pour les seules formes `UPLOAD` et
`CORRESP`** : `form`, `filingDate`, `acceptanceDateTime`, `accessionNumber`,
`size`, `primaryDocument`, `core_type`.

## 3. Les mesures, fixées avant lecture

- **M1 — profondeur de l'index** : années couvertes par `recent` (de la plus
  ancienne `filingDate` au 2026-11-17) ; `complete` si aucune page `files`.
- **M2 — lignes** : nombre de `UPLOAD` et de `CORRESP`, date de la dernière,
  âge en jours au 2026-11-17.
- **M3 — fils** : lignes triées par `acceptanceDateTime` ; un écart de plus de
  **180 jours** entre deux lignes consécutives ouvre un nouveau fil. Par fil :
  forme de la première et de la dernière ligne, nombre de `UPLOAD` (les tours du
  régulateur), durée en jours. **Sensibilité** : le nombre de fils recompté à
  90 et à 365 jours.
- **M4 — poids** : octets en JSON compact (`separators=(",", ":")`) des lignes
  servies (`form`, `filingDate`, `accessionNumber`, `size`) pour le titre le
  plus chargé.

## 4. Les critères, fixés avant lecture

- **C1 — l'index suffit à dater** : pour chaque titre, `recent` remonte à au
  moins **3 ans** ou n'a aucune page `files`. Un titre qui échoue est nommé :
  R39-1 sert alors les bornes de la fenêtre lue, et « aucune lettre » n'y peut
  jamais signifier « aucune lettre depuis toujours ».
- **C2 — les fils sont lisibles** : sur tout le panel, au moins **80 %** des
  fils à 180 jours s'ouvrent par un `UPLOAD` et se ferment par un `UPLOAD`.
- **C3 — la règle de fil est stable** : le nombre de fils est le même à 90, 180
  et 365 jours pour au moins **80 %** des titres qui ont des lettres.
- **C4 — le bloc tient** : les lignes du titre le plus chargé pèsent moins de
  **20 Ko**.

**Règle de décision.** C2 et C3 tenus : R39-1 sert les lignes ET les fils. L'un
des deux tombe : R39-1 sert les lignes seules, datées, sans regroupement. C4
tombé : une borne `limit` s'ajoute. C1 ne bloque rien, il impose de servir la
fenêtre.

## 5. Résultats (lus le 2026-11-17 entre 13:34 et 13:40 UTC)

Huit index sur huit en 200 (TTAN a coupé la connexion au premier appel, rendu
au second). **98 lignes** figées : 47 `UPLOAD`, 51 `CORRESP`, `core_type`
toujours `LETTER` pour `UPLOAD` et `CORRESP` pour `CORRESP`.

| titre | `recent` | depuis | ans | pages `files` | `UPLOAD` | `CORRESP` | dernière ligne | âge (j) | fils 90/180/365 |
|---|---|---|---|---|---|---|---|---|---|
| RIO | 1 002 | 2008-02-06 | 18,78 | 1 | 18 | 20 | 2015-06-09 | 4 179 | 7 / 6 / 3 |
| EOG | 1 001 | 2020-04-14 | 6,59 | 2 | 8 | 9 | 2022-09-30 | 1 509 | 2 / 2 / 1 |
| TMDX | 632 | 2018-10-19 | 8,08 | 0 | 3 | 8 | 2020-05-19 | 2 373 | 3 / 2 / 2 |
| TTAN | 346 | 2015-06-16 | 11,42 | 0 | 5 | 4 | 2024-12-09 | 708 | 2 / 1 / 1 |
| RS | 1 000 | 2011-08-04 | 15,29 | 1 | 2 | 1 | 2013-06-10 | 4 908 | 1 / 1 / 1 |
| MPWR | 1 005 | 2019-12-17 | 6,92 | 2 | 0 | 0 | — | — | 0 / 0 / 0 |
| KEX | 1 002 | 2015-05-06 | 11,53 | 1 | 7 | 4 | 2020-12-14 | 2 164 | 3 / 3 / 2 |
| ARDX | 1 006 | 2016-01-14 | 10,84 | 1 | 4 | 5 | 2023-01-24 | 1 393 | 4 / 4 / 3 |

### Les critères

- **C1 tenu** : le plus court, EOG, remonte à 6,59 ans ; TMDX et TTAN sont
  complets. Mais l'index est une **fenêtre** : chez MPWR, « aucune lettre »
  veut dire « aucune depuis le 2019-12-17 », deux pages plus anciennes ne sont
  pas lues. R39-1 sert donc la fenêtre, toujours.
- **C2 tombé : 11 fils sur 19 (57,9 %)** s'ouvrent et se ferment par un
  `UPLOAD`. Les huit autres finissent par un `CORRESP`, et la cause se lit dans
  les dates : les quatre fils d'ARDX durent **1 à 17 jours** et finissent tous
  par un `CORRESP` — le profil d'une demande d'effet d'un enregistrement
  d'émission, qui se dépose aussi en `CORRESP`. TMDX 2018-2019 est la revue de
  son introduction en bourse. **Un `CORRESP` n'est donc pas toujours une
  réponse à une critique comptable**, et l'index ne dit pas lequel c'est : il
  faut le texte.
- **C3 tombé : 1 titre sur 7** garde le même nombre de fils à 90, 180 et 365
  jours (RS, qui n'en a qu'un). RIO passe de 7 à 3 fils selon le seuil.
- **C4 tenu** : RIO, le plus chargé, pèse **3 750 octets** pour 38 lignes en
  JSON compact (≈ 99 o par ligne).

### Ce qui est tranché pour R39-1

**Règle de décision §4 : les lignes seules, datées, sans regroupement en fils.**
R39-1 sert, depuis l'index déjà caché par `/filings` (aucun appel sortant de
plus) : chaque `UPLOAD` (« lettre de la SEC ») et `CORRESP` (« courrier de
l'émetteur ») avec sa date et son numéro, les deux comptes, la date de la
dernière ligne, et la **fenêtre lue** avec `complete`. Aucun « fil », aucun
« alerte » : le mot « réponse » n'est pas permis pour un `CORRESP`, qui peut
être une demande d'effet. Pas de borne `limit` (C4).

### Ce que l'index ne dit pas, écrit

- **Le sujet** (quel rapport, quel poste) : dans le texte, sur `www.sec.gov`,
  bloqué par `#339`.
- **La date de publication** : la SEC ne rend ces lettres publiques qu'après la
  clôture de la revue. La `filingDate` est celle de la lettre, pas celle de sa
  mise en ligne ; le retard ne se mesure pas dans l'index.
- **Le signal est rare sur ce panel** : la ligne la plus récente des huit
  titres a **708 jours** (TTAN, 2024-12-09) ; quatre titres n'ont rien depuis
  plus de cinq ans. Un bloc vide sera le cas courant, et il devra se lire
  « rien dans la fenêtre », jamais « rien à signaler ».
