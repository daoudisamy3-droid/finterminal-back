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
