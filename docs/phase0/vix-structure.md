# Phase 0 — R23 : structure par terme des futures VIX, SKEW, instantané des indices Cboe

Ligne **R23** de `docs/chantiers.md` (feuille « Structure par terme des
futures VIX, SKEW, instantané des indices », P2, Marchés › Volatilité, source
annoncée « Cboe (JSON du CDN) », fiabilité « non officiel », note : « Absent du
terminal ; stable dans les faits mais non documenté »).

**Ce protocole est commité et poussé AVANT la mesure.** Les sections 1 à 4 ne
bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

- **Le terminal sert déjà le VIX au comptant**, jamais sa courbe : `VIX`
  (FRED `VIXCLS`, clôture) dans `macro_us_series` et le bloc `stress`, et
  `^VIX` dans les indices (yfinance, TwelveData). Aucun contrat à terme, aucun
  SKEW, aucun autre indice Cboe de volatilité.
- **L'adresse que la feuille sous-entend n'existe pas.** Sondé le 2026-11-16
  à 22:54 UTC depuis le poste : `cdn.cboe.com` redirige (307) vers
  `cdn-api.cboe.com`, et
  `api/global/delayed_quotes/term_structure/VIX.json`,
  `…/futures/_VIX.json`, `…/futures/VX.json`, `…/quotes/VX.json`,
  `…/term_structure/_VIX.json` rendent **403 `AccessDenied`** au format S3,
  c'est-à-dire un objet absent, pas un refus du client. Répondent en 200 :
  `…/delayed_quotes/quotes/_VIX.json` (498 o), `…/quotes/_SKEW.json`,
  `…/charts/historical/_VIX.json` (1,1 Mo), `…/options/_VIX.json`, et les
  historiques `us_indices/daily_prices/VIX_History.csv` (475 Ko) et
  `SKEW_History.csv` (depuis le 1990-01-02).
- **La courbe des futures se lit ailleurs, chez Cboe aussi, sur deux
  documents** :
  1. le fichier des **cours de règlement du jour**
     (`https://www.cboe.com/us/futures/market_statistics/settlement/csv?dt=<AAAA-MM-JJ>`),
     colonnes `Product,Symbol,Expiration Date,Price`, tous produits Cboe
     Futures confondus (VX, VXM, VA, crédit, crypto) ;
  2. la **liste des contrats VX** avec le chemin CDN de l'historique de
     chacun (`…/historical_data/product/list/VX/`, JSON par année), puis
     `https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_<échéance>.csv`.
- **Vu avant ce commit, et dit ici pour que la mesure ne s'en cache pas** :
  le fichier de règlement du 2026-11-16 (14 lignes VX : 7 mensuelles, 7
  hebdomadaires) et la cotation `_VIX` (22,91, `last_trade_time`
  `2026-11-16T16:15:01`, `timestamp` `2026-11-16 22:53:43`). Deux constats
  déjà visibles, que la mesure doit chiffrer et non supposer : **les
  hebdomadaires y portent le prix de la mensuelle voisine** (VX47/X6 = VX/X6 =
  22,5309), et **aucun des deux horodatages ne dit son fuseau** (le premier
  ressemble à l'heure de New York, clôture du VIX à 16:15 ; le second à l'UTC
  de la lecture).
- **Licence** : ces fichiers sont publics et sans clé, mais Cboe n'en publie
  aucune documentation d'API ; c'est le « non officiel » de la feuille. Le prix
  est nommé, pas tranché ici.

## 1. Panel et lecture

Une seule passe, `python -m scripts.measure_vix_structure --fetch`, depuis le
poste (le cloud ne joint pas Cboe, la production n'est pas sondée ici). Elle
fige dans `docs/phase0/vix-structure-brut.json` :

- le fichier de règlement pour **cinq dates** : la dernière séance (2026-11-16,
  lundi), la précédente (2026-11-13, vendredi), un dimanche (2026-11-15), un
  jour férié US où Cboe Futures est fermé (2026-09-07, Labor Day), et le
  lendemain (2026-11-17, pas encore réglé au moment de la lecture) ; lignes
  `VX` seules, plus le compte des lignes des autres produits ;
- la liste des contrats VX (années de l'année courante et suivante) ;
- l'historique CSV de chaque contrat **mensuel** VX non échu, ses 10 dernières
  lignes seulement, plus son compte de lignes ;
- les cotations différées `_VIX`, `_VIX9D`, `_VIX3M`, `_VIX6M`, `_VVIX`,
  `_SKEW`, `_VIX1D` (corps entier ; un 403 est noté, jamais remplacé) ;
- les 10 dernières lignes de `VIX_History.csv` et `SKEW_History.csv`, leur
  compte de lignes et leur première date.

Puis, sans réseau, `python -m scripts.measure_vix_structure` relit le brut et
écrit `docs/phase0/vix-structure.json`. Le témoin externe (critère C3) est le
`^VIX` servi par le MCP `markets_indices`, lu à la même heure et transcrit dans
le brut par `--temoin <valeur> <source> <heure>`.

## 2. Ce qui est mesuré

1. **S1 courbe** : nombre de contrats VX mensuels non échus portant un prix
   numérique dans le fichier du 2026-11-16 ; échéance la plus lointaine.
2. **S2 accord des deux documents** : pour chaque mensuelle, écart entre le
   prix du fichier de règlement du 2026-11-13 et la colonne `Settle` de la
   ligne datée 2026-11-13 de son historique CDN.
3. **S3 hebdomadaires** : part des contrats hebdomadaires dont le prix est
   égal, au 1e-9 près, à celui d'une mensuelle du même fichier.
4. **S4 jours sans séance** : ce que rend le fichier pour le dimanche, le jour
   férié et le lendemain non réglé — vide, erreur, ou des prix ; et, s'il y a
   des prix, s'ils sont identiques à ceux d'une séance voisine.
5. **S5 fuseaux** : `last_trade_time` et `timestamp` de chaque cotation,
   rapprochés de l'heure UTC de la lecture et de la clôture connue de chaque
   indice.
6. **S6 indices** : quels indices Cboe répondent ; pour `_VIX` et `_SKEW`,
   écart entre `close`/`current_price` de la cotation et la dernière ligne de
   l'historique CSV de même date.
7. **S7 taille** : poids en JSON compact (`separators=(",", ":")`) d'une
   réponse qui servirait la courbe (contrats mensuels : symbole, échéance,
   prix, jours restants), l'instantané des indices (symbole, valeur, variation,
   heure) et un an de SKEW.

## 3. Critères, fixés avant la mesure

- **C1** — la courbe est servable si **S1 ≥ 7** mensuelles.
- **C2** — le fichier de règlement est la source de la courbe si **S2 ≤ 0,0001
  point sur toutes** les mensuelles comparables, et au moins 6 comparables ;
  sinon l'historique CDN devient la source, et l'écart est servi en réserve.
- **C3** — la cotation `_VIX` de Cboe est recevable si son écart au témoin
  `^VIX` du MCP est **≤ 0,05 point** à la même séance.
- **C4** — un jour sans séance doit être **distinguable** : fichier vide, en
  erreur, ou prix identiques à une séance voisine **et** détectés comme tels.
  Si le fichier rend des prix NEUFS pour un dimanche ou un jour férié, la date
  demandée n'est pas une date de séance et la route devra la lire ailleurs
  (calendrier `exchange_calendars`, déjà épinglé au lot 8b-2).
- **C5** — une réponse sous **20 Ko** en JSON compact (instantané et courbe),
  et l'historique d'un an de SKEW sous **200 Ko** (plafond MCP).
- **C6** — les hebdomadaires ne sont servies que si **S3 = 0 %** (aucune ne
  recopie une mensuelle) ; sinon la courbe ne sert que les mensuelles, et la
  raison est écrite.

Un critère que la passe ne peut pas lire (source muette) sort `null` avec sa
raison, et le script sort en **3** au lieu de conclure.

## 4. Ce qui n'est pas mesuré

- La disponibilité depuis Railway : la production n'est pas sondée par la
  Phase 0. Elle se vérifie au premier appel servi (R23-1), et un refus y sera
  nommé.
- Le contango comme signal de marché : aucune règle de lecture n'est tirée de
  la pente. La courbe se sert, elle ne se juge pas.
- Les options sur le VIX (`options/_VIX.json`) : hors feuille.

## 5. Résultats

*(rempli après la passe)*
