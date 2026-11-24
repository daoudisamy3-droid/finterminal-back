# Phase 0 de R30 — la place de cotation officielle dans la recherche

Feuille : *Place de cotation officielle (company_tickers_exchange)* (P3 ·
Recherche globale · source SEC). Note de la feuille : « Complète la table
universe, qui n'est pas une autorité d'existence. »

Protocole écrit et commité **avant** la lecture du panel (2026-11-17, pilote
local, réveil de 02:50 UTC). Script : `python -m scripts.measure_place_cotation_sec`,
qui relit les points figés `docs/phase0/place-cotation-sec-brut.json` sans
réseau.

**Lu avant ce commit, et dit ici** : `symbol_search("Rio Tinto", limit=5)` et
`ticker_profile("RIO")`, pour vérifier que les deux outils servent ce que la
mesure compare. Rien n'a été compté ; les deux réponses sont relues avec le
panel.

## 0. Ce qui est déjà servi, relevé dans le code avant la mesure

- `/search` (`symbol_search`) : Yahoo seul (API interne), `exchange_code`,
  `exchange` et `is_us_listing` par cotation. Aucune donnée SEC.
- `/profile` (`ticker_profile`) : bloc `sec_entity.listings` (R7-1), paires
  `{ticker, exchange}` lues dans `submissions.tickers` / `submissions.exchanges`
  du CIK de `company_tickers.json` — **un appel SEC par titre**.
- `company_tickers_exchange.json` n'est lu nulle part dans `app/`.
  `docs/phase0/cik-entite-vide.md` §2 l'a relevé comme « même table, autre
  forme » que `company_tickers.json` (sur XOM seul).

La question n'est donc pas « la SEC sait-elle la place ? » (R7 l'a mesuré) mais
**« la recherche, qui ne lit que Yahoo, sert-elle une place ou une existence que
la SEC contredit ou complète ? »** Si non sur le panel, rien à coder.

## 1. Panel

Requêtes par NOM, `limit=5` :

- les dix titres de `docs/phase0/ratios-solidite.md` §1, par leur nom :
  `Rio Tinto`, `AIXTRON`, `EOG Resources`, `TransMedics`, `Titan America`,
  `Reliance`, `Monolithic Power`, `Kirby`, `Ardelyx`, `Kokusai Electric` ;
- les biais nommés par la docstring de `/search` et les cas connus de la
  table SEC : `Toyota`, `Sanofi`, `Banco Santander`, `Taiwan Semiconductor`,
  `ASML`, `Exxon Mobil`, `Alphabet`, `Berkshire Hathaway`.

Dix-huit requêtes. Pour chaque cotation `is_us_listing: true` de
`by_name.matches` (toutes les sociétés rendues, pas la première seule), un
appel `ticker_profile(symbol)` dont on ne garde que `sec_entity` et
`sec_entity_unavailable_reason`. `by_symbol` n'entre pas dans la mesure (voie de
préfixe, autre question).

## 2. Correspondance des places, fixée avant la lecture

Code Yahoo → libellé SEC attendu :

| `exchange_code` Yahoo | libellé SEC |
|---|---|
| `NYQ` | `NYSE` |
| `NMS`, `NGM`, `NCM`, `NAS` | `Nasdaq` |
| `PNK`, `OQB`, `OQX`, `OEM`, `OBB` | `OTC` |
| `BTS`, `CBO` | `CBOE` |

Un code ou un libellé hors de cette table n'est **jamais forcé** : la paire est
comptée `unmapped` et nommée. Le libellé SEC est comparé tel que servi, casse
comprise.

## 3. Critères, fixés avant la lecture

- **C1 — accord.** Sur les cotations US de la recherche dont `sec_entity` est
  servi et dont `listings` porte le symbole, la place Yahoo (par la table du
  §2) est-elle celle de la SEC ? Compté : accords, désaccords (nommés),
  `unmapped`.
- **C2 — existence.** Cotations US de la recherche pour lesquelles la SEC ne
  sert rien (`not_in_sec_ticker_table`, ou `listings` sans le symbole) : la
  recherche propose alors une ligne que la table officielle ne connaît pas.
  Comptées et nommées, avec la raison servie.
- **C3 — complétude.** Symboles que `sec_entity.listings` d'un émetteur porte
  et que la recherche ne rend pas pour la même requête (cas attendu : `RTPPF`
  de RIO). Comptés et nommés.
- **C4 — coût.** Appels SEC qu'il faudrait par requête de recherche si l'on
  passait par `submissions` (un par cotation US), relevés sur le panel. Le
  poids de `company_tickers_exchange.json` (un seul fichier) **ne se mesure pas
  ici** : `www.sec.gov` refuse le poste sans contact déclaré (doctrine, lot
  12-0). Il reste à mesurer avant tout code.

**Règle de décision.** Si C1 n'a aucun désaccord **et** C2 est vide, la
recherche ne sert rien que la SEC contredise sur le panel : R30 se clôt sans
code, C3 étant un complément et non une erreur. Sinon, R30-1 ajoute la place
SEC à chaque cotation US de `/search`, lue dans `company_tickers_exchange.json`
(un fichier caché, pas un appel par titre) — **après** la mesure de son poids
par une sonde lancée là où le contact SEC existe.

## 4. Résultats — lus le 2026-11-17 entre 02:58 et 03:20 UTC, après le commit du protocole

Dix-huit requêtes, **32 cotations US** dans `by_name`, 32 appels
`ticker_profile`. Toutes les réponses sont arrivées en ligne : transcrites dans
`docs/phase0/place-cotation-sec-brut.json`, rejouées par le script
(`docs/phase0/place-cotation-sec.json`).

### C1 — accord : 23 sur 23, aucun désaccord, aucun code hors table

Partout où la SEC sert la ligne, la place de Yahoo (par la table du §2) est la
sienne : `NYQ`→`NYSE` 11 fois, `NMS`/`NGM`/`NCM`→`Nasdaq` 10 fois,
`PNK`→`OTC` 2 fois (`TOYOF`, `SNYNF`). **La recherche ne sert aucune place que
la SEC contredise.**

### C2 — existence : 4 lignes que la SEC ne connaît pas, 5 qu'on ne lui a jamais demandées

| requête | symbole | ce que c'est | raison servie |
|---|---|---|---|
| AIXTRON | `AIXXF`, `AIIXY` | ligne OTC et ADR non parrainé d'un émetteur non enregistré | `not_in_sec_ticker_table` |
| Kokusai Electric | `KOKSF` | ligne OTC d'un émetteur japonais non enregistré | `not_in_sec_ticker_table` |
| ASML | `ASMG` | un ETF à levier (la table de la SEC ne porte pas les fonds) | `not_in_sec_ticker_table` |

Ces quatre lignes existent (Yahoo et FMP les cotent) : **la table de la SEC
n'est pas plus une autorité d'existence que `universe`**. Ce qu'elle dit, c'est
« cet émetteur dépose à la SEC » — donc « des comptes SEC se liront, ou non ».

Les cinq autres **ne sont pas des absences** et ne sont pas comptées comme
telles : `ticker_profile` ne les a jamais demandées à la SEC
(`out_of_coverage`), parce que `routing.is_us_ticker` n'admet que
`^[A-Z]{1,5}$`.

- `BRK-B` et `BRK-A` — **deux actions de Berkshire Hathaway cotées au NYSE,
  sans aucune donnée SEC** sur `/profile`. Trouvé ici, hors du protocole : dette
  **D19**.
- `XOM-USD`, `BRKB-USD`, `BRKBB-USD` — des jetons crypto (`quote_type`
  `CRYPTOCURRENCY`, place `CCC`) que `/search` sert **`is_us_listing: true`** :
  sa règle (`"." not in symbol and "=" not in symbol`) laisse passer le tiret.
  3 cotations « US » sur 32. Trouvé ici : dette **D18**.

### C3 — complétude : 5 lignes que la SEC porte et que la recherche ne rend pas

`RTPPF` (Rio Tinto, OTC), `BCDRF` (Banco Santander, OTC), `TSMWF` (TSMC, OTC),
`ASMLF` (ASML, OTC), `GOOGM` (Alphabet, Nasdaq). Un complément, pas une erreur :
`limit=5` coupe la liste de Yahoo, et la SEC liste toutes les lignes d'un CIK.

### C4 — coût : jusqu'à 4 appels SEC par recherche par `submissions`

32 appels pour 18 requêtes (18 CIK distincts), 4 au plus pour une seule
(Berkshire Hathaway). Par `company_tickers_exchange.json`, ce serait **un**
fichier caché pour toutes les recherches — dont le poids reste à mesurer.

### Décision, par la règle écrite au §3

C1 sans désaccord, **mais C2 non vide** : R30 ne se clôt pas sans code. R30-1
ajoutera à chaque cotation US de `/search` la place lue dans
`company_tickers_exchange.json`, et `null` avec `not_in_sec_ticker_table` pour
une ligne que la SEC ne porte pas — sans jamais retirer la ligne (C2 : elle
existe). **Préalable** : le poids du fichier, que le poste ne peut pas lire
(pas de contact SEC). Et R30-1 vient **après D18 et D19** : ajouter une place
SEC à `BRK-B` sans réparer la règle qui l'exclut, ou à un jeton crypto marqué
US, servirait deux `null` faux.

## 5. Le poids du fichier — lu le 2026-11-24 (R30-1a)

`.venv/Scripts/python -m scripts.measure_poids_company_tickers_exchange`, lu sur
`https://www.sec.gov/files/company_tickers_exchange.json` avec le contact du
poste (`#339`), HTTP 200. Le fichier est déposé dans `mesures/` (gitignoré).

| mesure | valeur |
|---|---|
| champs | `cik`, `name`, `ticker`, `exchange` |
| octets (bruts = compacts) | **521 932** (522 Ko) |
| octets gzip | 178 133 |
| lignes | **10 400** |
| tickers dupliqués | 0 (un ticker = une ligne : la table se range par ticker) |
| `exchange` distincts | 6 : `Nasdaq` 4 353, `NYSE` 3 258, `OTC` 2 574, `null` 157, `CBOE` 44, `TXSE` 14 |

Lecture : **un seul fichier de 522 Ko pour toutes les recherches**, contre jusqu'à
4 appels `submissions` par recherche (C4). Il tient en mémoire (10 400 lignes) et
se relit à un rythme de cache de jour. Deux conséquences pour R30-1b :

- 157 lignes portent `exchange: null` : la place est absente, elle se sert `null`
  avec une raison (`exchange_not_reported`), jamais un défaut ;
- `CBOE` et `TXSE` ne figurent pas dans la correspondance du §2 : à lire dans le
  code de R30-1b avant d'y mettre un libellé, sinon `null` + raison.

## 6. Le code de R30-1b, rejoué sur le panel — 2026-11-24

`app/services/sec_exchange.py` appliqué au fichier complet (10 400 lignes) et
aux 32 cotations US du panel figé (`place-cotation-sec-brut.json`) :

- **24 places servies, 24 en accord** avec Yahoo par la table du §2 (13 `NYSE`
  dont `BRK-A` et `BRK-B`, rendues à la SEC par D19 ; 9 `Nasdaq` ; 2 `OTC`) ;
- **8 lignes `not_in_sec_ticker_table`**, toutes gardées : les quatre de C2
  (`AIXXF`, `AIIXY`, `KOKSF`, `ASMG`), les trois jetons crypto de D18 (qui
  sortent désormais `not_a_us_listing` dans `/search`, `is_us_listing` étant
  faux depuis `#324`), et **`EZRA`** ;
- **`EZRA` est un changement de symbole, pas une absence** : le 2026-11-17,
  `submissions` du CIK 1812727 (Reliance Global Group) portait `XGPU` et
  `EZRA` ; le 2026-11-24 la table ne porte plus que `XGPU`, et Yahoo sert
  encore `EZRA`. La raison servie dit ce que la SEC publie ce jour-là, et rien
  de plus : `sec_exchange` n'est pas un contrôle d'existence (C2).

Les libellés se servent tels que la SEC les écrit, donc `CBOE` (44 lignes) et
`TXSE` (14) n'exigent aucune correspondance. Une place par ticker : Energy
Transfer (`ET`) y est `TXSE`.
