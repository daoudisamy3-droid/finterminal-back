# Phase 0 de D19 — les actions de classe à tiret et la règle `is_us_ticker`

Dette : *les actions de classe à tiret sont hors de toute donnée SEC* (mesurée
le 2026-11-17 en Phase 0 de R30 : `ticker_profile("BRK-B")` sort
`sec_entity: null`, `out_of_coverage`, sans que la SEC soit interrogée).

Protocole écrit et commité **avant** toute lecture au MCP (2026-11-17, pilote
local, réveil de 03:31 UTC). Script : `python -m scripts.measure_classes_tiret`,
qui relit sans réseau l'instantané de la table SEC (§1) et les réponses MCP
figées dans `docs/phase0/classes-tiret-brut.json`.

**Lu avant ce commit, et dit ici** : l'instantané de la table SEC (§1), dont le
recensement des 30 symboles à tiret et de leurs voisins par CIK a servi à
écrire le panel. Aucun appel MCP n'a été fait.

## 0. Ce que la règle décide, relevé dans le code avant la mesure

`app/routing.py` : `_US_TICKER_RE = ^[A-Z]{1,5}$`. Appelants de
`routing.is_us_ticker` (`grep -rn is_us_ticker app scripts`) :

| appelant | ce que la règle y décide | dépend de |
|---|---|---|
| `routing.get_data_sources` | plan de sources de **toutes** les familles (`_US_ROUTING` : FMP en tête de `profile`, `fundamentals`, `dividends_splits`… ; EDGAR pour `fundamentals_long`, `quality`, `insiders`, `filings`…) contre `_INTL_ROUTING` (Yahoo seul) | CIK, nombre d'actions, BPA |
| `routes/ticker._require_us_coverage` | 404 `out_of_coverage` des familles EDGAR, 13F et FINRA | CIK (FINRA : symbole sans tiret) |
| `services/sec_entity` | identité SEC de `/profile` | CIK seul |
| `services/shelf_registration` | étagères de `/quality` | CIK seul |
| `services/watchlist_filings` | dépôts récents de la watchlist | CIK seul |
| `services/holders` | `us_covered` (largeur 13F) | positions 13F |
| `services/discovery_metrics._market_cap_status` | **capitalisation** du filtre de découverte : la règle écarte `BAC-PL` (8 741 Md$) parce qu'une préférentielle pointe sur le CIK de la banque et rencontre le nombre d'actions ORDINAIRES | nombre d'actions |
| `scripts/snapshot_estimates` | univers du job `analyst_estimates_capture` | coût du job |

`utils/ticker_classifier.is_us_ticker` est une autre fonction (par suffixe de
place) : `BRK-B` y est déjà US. Hors périmètre.

La question n'est donc pas « faut-il admettre le tiret ? » mais **« pour
quelles familles le symbole à tiret désigne-t-il sans ambiguïté ce que la
famille lit ? »** Une famille qui ne lit que le CIK n'a besoin que de la table ;
une famille qui lit un nombre d'actions ou un BPA a besoin de savoir de quelle
CLASSE ils parlent.

## 1. Le panel : la table SEC, instantané d'`edgartools`

`www.sec.gov` refuse le poste sans contact déclaré (doctrine). La table lue est
celle qu'`edgartools` **5.49.0** (épinglé dans `requirements.txt`) embarque :
`edgar/reference/data/company_tickers.parquet`, SHA-256
`992d61ad828ae74192f261e4c2a891966c69928ca56bd092d636c7d001e0b562`, 10 365
lignes, colonnes `cik`, `ticker`, `exchange`, `name`. **Le fichier ne porte
pas sa date** : c'est un instantané d'une table qui bouge, pas la table du jour.
Chaque symbole est donc recoupé au MCP (§2) avant d'entrer dans un compte.

Formes recensées : 9 830 symboles `^[A-Z]{1,5}$`, **30** `^[A-Z]{1,5}-[A-Z]$`,
505 avec deux lettres ou plus après le tiret (`BAC-PL`…), 0 autre. Le panel est
les **30** à une lettre :

`AGM-A AKO-A AKO-B AXIA-P BF-A BF-B BH-A BIO-B BRK-A BRK-B CIG-C CRD-A CRD-B
DCOM-P ETI-P GEF-B GTN-A HEI-A HVT-A LEN-B MKC-V MOG-A MOG-B PBR-A PHXE-P
TAP-A TFIN-P TY-P UHAL-B WSO-B`

Six finissent par `-P`. Sept CIK n'ont **aucun** symbole sans tiret dans la
table (AKO, BF, BRK, CRD, ETI, MOG, PHXE) : leur émetteur est aujourd'hui
entièrement hors des données SEC.

## 2. Lecture au MCP

- `tickers_batch("ticker_profile", …)` sur les 30, par lots de 10. On garde
  par symbole : `http_status`, `source`, `quoteType`, `longName`,
  `shortName`, `exchange`, `sec_entity_unavailable_reason`.
- `ticker_fundamentals_long("BRK-B")` et `("BRK-A")` : `source`,
  `coverage.depth`, dernière valeur de `eps_diluted` et de `net_income`.

## 3. Critères, fixés avant la lecture

- **C1 — existence.** Symboles du panel que le MCP sert en 200 (le profil rend
  un 404 franc sur un symbole inexistant). Un 404 sort du panel, nommé.
- **C2 — classe ou préférentielle.** Parmi les servis, une ligne est
  `preferred` si `quoteType` n'est pas `EQUITY` ou si `longName`/`shortName`
  contient (casse ignorée) `preferred`, `pfd`, `pref`, `depositary`, `%` ou
  `series` — **sauf** s'il contient aussi `class`, auquel cas `common_class` ;
  sinon `common_class`. Comptés : combien de
  `-P` sont `preferred`, combien des 24 autres le sont. **Règle de décision** :
  si les six `-P` sont `preferred` ET aucun des 24 autres, la lettre `P` sépare
  les deux sur ce panel ; sinon aucune règle de lettre n'est retenue.
- **C3 — ce qui manque aujourd'hui.** Sur les servis : combien sortent
  `sec_entity_unavailable_reason: out_of_coverage` (attendu : tous).
- **C4 — le BPA par classe.** Sur le chemin Yahoo, rapport BPA `BRK-A` / BPA
  `BRK-B` (attendu ≈ 1 500, le ratio de conversion des statuts). Il nomme le
  risque de la bascule vers EDGAR : un BPA de companyfacts n'a **pas** de
  dimension de classe, donc servi sous `BRK-B` il serait celui que l'émetteur
  a tagué — **non mesurable d'ici** (SEC refusée), donc non admis.

## 4. Ce que la mesure décidera, écrit d'avance

- Les familles qui ne lisent **que le CIK** (`sec_entity`, `filings`,
  `filing_alerts`, `filings/search`, `ownership_filings`, `governance`,
  étagères, dépôts de la watchlist) s'ouvrent en D19-1 aux symboles à tiret
  **présents dans la table SEC servie** (le symbole exact, pas une forme) et,
  si C2 passe, hors `-P`. Un symbole absent de la table garde
  `not_in_sec_ticker_table`, comme aujourd'hui pour un symbole sans tiret.
- Les familles qui lisent un nombre d'actions ou un BPA (`fundamentals_long`,
  `quality` hors étagères, la capitalisation de la découverte) et le plan de
  sources de `get_data_sources` **ne bougent pas** tant que C4 n'est pas mesuré
  sur les companyfacts de Berkshire, là où la SEC répond.
- `snapshot_estimates` ne bouge pas (coût du job non mesuré).

## 5. Résultats (lus au MCP le 2026-11-17 à 03:34 UTC, après le commit `48aca13`)

`python -m scripts.measure_classes_tiret` (sortie 0) relit l'instantané et
`docs/phase0/classes-tiret-brut.json` ; résultat dans
`docs/phase0/classes-tiret.json`.

- **C1 — existence : 30 sur 30** servis en 200, tous par `yfinance`, tous
  `quoteType: EQUITY`. L'instantané sans date ne porte donc aucun symbole
  disparu du panel.
- **C2 — classe ou préférentielle : la règle de lettre n'est PAS tenue.** La
  règle écrite d'avance reconnaît **3 des 6 `-P`** comme préférentielles
  (`ETI-P` « 5.375% Series », `PHXE-P` « Series », `TY-P` « PFD $2.50 ») ;
  `AXIA-P` n'a aucun nom servi, `DCOM-P` porte le nom de l'émetteur seul,
  `TFIN-P` « Deposit… » (coupé, ne contient pas `depositary`). Et elle prend
  **1 des 24 autres** pour une préférentielle : `UHAL-B`, « Series N », qui est
  l'action ordinaire sans droit de vote d'U-Haul. Ni la lettre `P` ni le nom
  servi par Yahoo ne séparent une classe ordinaire d'une préférentielle.
- **C3 — ce qui manque : 30 sur 30** sortent `sec_entity_unavailable_reason:
  out_of_coverage`, la SEC jamais interrogée. **Sept émetteurs** n'ont aucun
  symbole sans tiret dans la table (Berkshire, Brown-Forman, Moog, Crawford,
  Andina, Entergy Texas, Phoenix Energy One) : ils sont entièrement hors des
  données SEC. Les 23 autres symboles ont un voisin sans tiret (`HEI`, `LEN`,
  `GEF`…) par lequel l'émetteur est déjà lisible.
- **C4 — BPA par classe :** sur le chemin Yahoo, BPA de `BRK-A` / BPA de
  `BRK-B` = **1 499,999** sur les quatre exercices (46 563 contre 31,04 en
  2025) : chaque cotation porte bien le BPA de SA classe. Le BPA des
  companyfacts de Berkshire, lui, n'a pas de dimension de classe et n'est pas
  lisible d'ici : **non mesuré**, donc la bascule de `fundamentals_long` et de
  `quality` vers EDGAR n'est pas admise.

**Trouvé hors protocole (dette D20).** Sous `BRK-B`, le même payload Yahoo de
`ticker_fundamentals_long` sert `shares_outstanding_diluted` dans la base de la
classe B (2 157 333 421 en 2025) et `shares_outstanding_end` dans la base de la
classe A (**1 438 223**, « Ordinary Shares Number ») : rapport **1 500,0** en
2025, 1 499,5 à 1 509,4 les autres années. Tout calcul qui multiplie un cours
de `BRK-B` par `shares_outstanding_end` est faux d'un facteur 1 500. Onze
modules lisent ce concept (`grep -rl shares_outstanding_end app`) ; lesquels
atteignent `BRK-B` par le chemin Yahoo n'est pas encore relevé.

## 6. Ce que la mesure décide (règle du §4 appliquée)

1. **D19-1 — les familles qui ne lisent que le CIK s'ouvrent** au symbole à
   tiret **exact présent dans la table SEC** : `sec_entity`, `filings`,
   `filings/search`, `filing_alerts`, `ownership_filings`, `governance`,
   étagères, dépôts de la watchlist. C2 n'étant pas tenu, **aucune exclusion
   par la lettre** : une préférentielle de la table (`TY-P`) recevrait l'index
   de son émetteur — ce qui est exact, ses dépôts SONT ceux de l'émetteur. La
   porte est la table, pas une regex élargie : un symbole à tiret absent de la
   table garde `out_of_coverage`, jamais un appel par une forme devinée.
2. **Ne bougent pas** : `get_data_sources` (plan FMP/Yahoo/EDGAR de toutes les
   familles), `fundamentals_long` et `quality` (C4 non mesuré côté SEC), la
   capitalisation de la découverte (une préférentielle y rencontrerait le
   nombre d'actions ordinaires, le défaut `BAC-PL` de 8 741 Md$), et le job
   `analyst_estimates_capture`. `routing.is_us_ticker` reste `^[A-Z]{1,5}$` ;
   D19-1 ajoute une porte à part, nommée, pour les seules familles du point 1.
3. **D20** entre dans la file : relever les lecteurs de `shares_outstanding_end`
   atteints par une cotation à tiret, puis décider (refus nommé ou base de
   classe) sur mesure.
