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

## 4. Résultats

*(rempli après la lecture)*
