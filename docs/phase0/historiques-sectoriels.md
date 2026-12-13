# R78 — les deux historiques longs sectoriels (Phase 0)

Sonde : `python -m scripts.measure_historiques_sectoriels` (`--fetch` relit les
sources ; sans option, rejoue le gel `historiques-sectoriels-gel.json`).

## Critères, posés le 2026-12-13 AVANT toute lecture

Aucun chiffre ci-dessous n'a été lu avant ce commit. Rien n'entre dans `app/`.

### A. Portefeuilles sectoriels de Kenneth French

Périmètre : les découpages 5, 10, 12, 17, 30, 38, 48 et 49 industries, en
mensuel et en quotidien, soit seize archives.

- **A1 — c'est bien une archive** : signature zip et CSV lisible dedans. Un 200
  ne prouve rien ; octets, type de contenu et empreinte sont relevés.
- **A2 — début réel, portefeuille par portefeuille** : première ligne dont la
  valeur n'est pas un marqueur d'absence (`-99.99`, `-999`), lue dans le premier
  bloc du fichier (rendements pondérés par la capitalisation). La date de début
  du fichier ne vaut pas pour ses colonnes.
- **A3 — continuité** : entre le début et la fin d'une colonne, combien
  d'absences, et combien de mois manquent au fichier mensuel.
- **A4 — fraîcheur** : dernière observation de chaque archive.
- **A5 — condition d'utilisation** : la ligne de copyright du fichier est
  recopiée. Aucune valeur de rendement n'est gelée dans le dépôt, seulement des
  dates et des comptes.
- **A6 — tient sous le plafond** : un portefeuille mensuel depuis son début, en
  JSON compact `[date, valeur]`, doit peser moins de 204 800 octets. Même mesure
  pour les douze industries ensemble.

### B. ETF sectoriels SPDR

Périmètre : XLB, XLC, XLE, XLF, XLI, XLK, XLP, XLRE, XLU, XLV, XLY.

- **B1 — profondeur quotidienne** (yfinance, `period=max`) : première et
  dernière séance, nombre de séances. L'annonce « depuis 1998 » est tenue pour
  un ETF si sa première séance est au plus tard le 1999-01-04. XLC et XLRE,
  plus récents, sont mesurés et non supposés.
- **B2 — trous** : séances de SPY absentes de l'ETF entre son début et sa fin.
  Tenu à zéro.
- **B3 — divisions d'actions** : aucune variation quotidienne de plus de 30 % de
  la clôture ajustée. Chaque division publiée par la source est listée.
- **B4 — mensuel et hebdomadaire** : première bougie de chaque intervalle. Un
  intervalle qui commence plus de 31 jours après le quotidien est refusé comme
  porteur de l'historique long (défaut mesuré sur huit actions le 2026-10-04).
- **B5 — ce que la production sert** : `ticker_ohlcv` du MCP en `1month` sur
  `max` : source, première bougie, taille. Relevé à la main, transcrit ici.
- **B6 — autres fournisseurs branchés** : le poste n'a aucune clé (FMP,
  TwelveData) ; leur profondeur n'est pas mesurée et ne sera pas supposée.

## Mesures du 2026-12-13 (17:10 UTC, depuis le poste, sans clé)

Rejouer : `python -m scripts.measure_historiques_sectoriels`.

### A. French

- **A1 tenu** : seize archives sur seize, zip lisibles
  (`application/x-zip-compressed`), de 66 523 à 4 180 758 octets. Toutes bâties
  sur la base CRSP 202610.
- **A2** : dans les découpages 5, 10, 12, 17 et 30, **toutes les colonnes partent
  de juillet 1926**. Dans 38, 48 et 49, non : en mensuel, `Gold`, `Guns` et
  `Soda` (48 et 49) partent de 1963-07, `Hlth` de 1969-07, `Softw` (49) de
  1965-07, `Garbg` (38) de 1972-07, `Water` (38) de 1985-07.
- **A3** : aucun mois ne manque aux fichiers, et aucune absence dans 5 à 30.
  Dans 38, des colonnes sont trouées (`Govt` 272 mois, `Other` 126, `Steam` 115
  et arrêtée en 2000-03, `Agric` 20) et `Water` ne vit que douze mois
  (1985-07 à 1986-06). Dans 48 et 49, seul `Rubbr` est troué (12 mois).
- **A4** : dernière observation **2026-10** (mensuel) et **2026-10-30**
  (quotidien), soit six semaines de retard à la lecture.
- **A5** : les seize fichiers portent « Copyright 2026 Eugene F. Fama and Kenneth
  R. French » et aucune condition d'utilisation.
- **A6** : un portefeuille mensuel pèse au plus **21 194 octets**. Ensemble, seul
  le découpage en 5 passe (104 473) ; **10 industries dépassent (209 338), 12
  aussi (251 249)**.

### B. ETF SPDR

- **B1 tenu** : les neuf ETF d'origine commencent le **1998-12-22** (7 036
  séances au 2026-12-11) ; **XLRE le 2015-10-08** (2 811), **XLC le
  2018-06-19** (2 133).
- **B2 tenu** : aucune séance de SPY ne manque à l'un des onze.
- **B3 tenu** : variation quotidienne maximale 20,14 % (XLE). La source publie
  une division 2 pour 1 au 2025-12-05 sur XLB, XLE, XLK, XLU et XLY, et 1,231 au
  2016-09-19 sur XLF (sans doute le détachement de l'immobilier vers XLRE, non
  vérifié contre un avis de l'émetteur).
- **B4 tenu** : hebdomadaire et mensuel commencent avec le quotidien. La
  première bougie mensuelle, datée 1998-12-01, ne couvre que les séances à
  partir du 22.
- **B5** : `ticker_ohlcv("XLK", "1month", "max")` sert `source: yfinance`, 337
  bougies de 1998-12-01 à 2026-12-01, **70 947 octets** reçus. En `1week`, refus
  nommé `payload_too_large` (309 733 octets). `partial_candles.first` vaut `null`
  avec sa raison : le mois amputé de décembre 1998 n'est pas signalé.
- **B6** : non mesuré, faute de clé sur le poste.

## Ce que ça tranche pour la suite

1. **Les deux trous du lot P14 sont fermés.** French donne un siècle (1926) en
   rendements mensuels, les SPDR 28 ans de cours.
2. **Une vue secteur (R79) sert les ETF en mensuel** : le mensuel passe, pas
   l'hebdomadaire. Le premier mois (décembre 1998) n'est pas un mois entier et
   ne doit pas entrer dans un rendement mensuel ni une saisonnalité.
3. **French ne se raccorde pas aux ETF.** Ce sont des rendements de portefeuilles
   définis par code SIC, pas des cours, et le découpage diffère du GICS. S'ils
   sont servis un jour, c'est à côté, avec source et copyright, un portefeuille
   à la fois, et ses absences en `null`.
4. **Le passé de French se réécrit** à chaque millésime CRSP : le millésime se
   sert avec la série.
