# Phase 0 — R22 : alertes de nouveaux dépôts SEC sur les titres suivis

Ligne **R22** de `docs/chantiers.md` (feuille « Alertes de nouveaux dépôts
SEC », P2, Portefeuille › Watchlist, source annoncée « SEC flux Atom / RSS
XBRL », note : « Quasi temps réel sur les titres suivis »).

**Ce protocole est commité et poussé AVANT l'analyse.** Les sections 1 à 4 ne
bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

- **Le dépôt lit déjà l'index des dépôts de chaque émetteur US** :
  `submissions/CIK….json` (`data.sec.gov`), servi par `/filings` et par
  l'outil `ticker_filings`, caché **24 h** (`app/config.py`, `"filings":
  86400`). `/filing-alerts` en tire neuf types d'événements, sur une autre
  question (événement qualifié, pas « nouveau dépôt »).
- **La SEC publie que cet index est à jour en temps réel.** Page « EDGAR
  Application Programming Interfaces » (`https://www.sec.gov/search-filings/edgar-application-programming-interfaces`),
  lue le 2026-11-16 à 21:58 UTC : « The JSON structures are updated
  throughout the day, in real time, as submissions are disseminated » et « The
  submissions API is updated with a typical processing delay of less than a
  second », avec la réserve « these processing delays may be longer during
  peak filing times ». La même page ne mentionne aucun flux Atom.
- **Conséquence à vérifier, pas à supposer** : si l'index porte l'heure
  d'acceptation de chaque dépôt, le flux Atom n'apporte rien que l'index n'a
  pas, et le retard « quasi temps réel » vient de NOTRE cache de 24 h, pas de
  la source. Le flux Atom vit sur `www.sec.gov`, qui refuse le poste sans
  contact déclaré (403, doctrine 2026-11-15) : il n'est pas mesurable ici.
- **La watchlist** (`watchlist`, lue le 2026-11-16 à 21:55 UTC) : six titres,
  `RS`, `MPWR`, `KEX`, `ARDX`, `TTAN` (US) et `6525.T` (Tokyo, hors couverture
  SEC : la famille rend 404 `out_of_coverage`, le titre sera nommé, jamais
  omis en silence).

Lus avant ce commit : `watchlist`, et `ticker_filings` sur les cinq titres US
(gelés tels quels, pas encore analysés), dont les quinze premières lignes
d'ARDX pour constater la forme des colonnes.

## 1. Panel

Les cinq titres US de la watchlist, lus par le MCP `ticker_filings` le
2026-11-16 entre 21:55 et 22:00 UTC. Le script
`scripts/measure_depots_watchlist.py --freeze <fichiers>` fige dans
`docs/phase0/depots-watchlist-brut.json`, par titre : la taille de la réponse
MCP, le nombre de lignes de `filings.recent`, `cik_source`, et les lignes dont
`filingDate` tombe dans les 90 jours avant le 2026-11-16 (colonnes
`accessionNumber`, `filingDate`, `acceptanceDateTime`, `form`, `items`,
`core_type`, `primaryDocument`). Puis il écrit
`docs/phase0/depots-watchlist.json`.

## 2. Ce qui est mesuré

1. **D1 horodatage** : part des lignes à 90 jours dont `acceptanceDateTime`
   est présent et se lit en instant UTC.
2. **D2 volume** : par titre, nombre de dépôts à 1, 7, 30 et 90 jours ; la
   somme sur la watchlist.
3. **D3 composition** : part des formes d'initiés (`3`, `4`, `5`, `144` et
   leurs `/A`) dans les dépôts à 90 jours — formes déjà servies par
   `ticker_insiders`.
4. **D4 taille** : poids, en JSON compact, d'une ligne servie (symbole, forme,
   items, date, heure d'acceptation, numéro, lien d'index EDGAR) ; poids d'un
   flux à 30 jours sur la watchlist, et extrapolation à 25 titres sur le titre
   le plus chargé.
5. **D5 coût d'une lecture fraîche** : taille de l'index brut par titre (la
   réponse MCP en est la borne haute), soit ce que coûterait une relecture à
   chaque rafraîchissement.

## 3. Ce qui n'est pas mesuré ici, et pourquoi

- Le retard RÉEL de l'index sur la diffusion : il faut lire `data.sec.gov` en
  direct, refusé au poste. On s'en tient au chiffre publié par la SEC (§0).
- Le flux Atom : `www.sec.gov` refusé au poste ; et, §0, la SEC le documente
  nulle part comme plus frais que l'index.

## 4. Critères, fixés d'avance

- **C1** — D1 ≥ 99 % : l'index suffit à dire « nouveau depuis telle heure »
  à la seconde ; sinon le lot doit trouver une autre source d'horodatage.
- **C2** — somme à 30 jours ≤ 200 lignes sur la watchlist : une liste sans
  pagination ; sinon une borne `limit` servie avec son compte caché.
- **C3** — D3 > 50 % : les formes d'initiés NOYENT le reste, la route doit
  servir la famille de chaque ligne (`core_type` ou équivalent) pour qu'on
  puisse les replier ; ≤ 50 % : liste brute.
- **C4** — le flux à 25 titres extrapolé ≤ 100 Ko compact (moitié du plafond
  MCP de 200 Ko).
- **C5** — fraîcheur : le cache de 24 h n'est pas « quasi temps réel ». Le lot
  R22-1 lit l'index par une clé de cache dédiée et COURTE, dont la durée se
  tranche sur D5 (taille relue) et la limite SEC publiée de 10 requêtes par
  seconde déjà tenue par `SEC_LIMITER`. Aucune durée n'est choisie avant D5.

## 5. Résultats

(rempli après l'analyse)
