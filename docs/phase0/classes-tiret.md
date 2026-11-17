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
