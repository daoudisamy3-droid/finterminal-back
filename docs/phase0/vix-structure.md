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

Passe unique le 2026-11-16 à 22:56:47 UTC (`--fetch`), depuis le poste ;
gel `docs/phase0/vix-structure-brut.json` (29 Ko), résultats
`docs/phase0/vix-structure.json`. Toutes les adresses ont répondu 200, les
sept cotations comprises. **Cinq critères sur six passent ; C6 tombe.**

**Correction du §0** : le fichier du 2026-11-16 porte **9 mensuelles et 5
hebdomadaires**, pas 7 et 7 (compte fait à l'œil avant le protocole ; le
script compte les symboles `VX/<mois><an>`).

### 5.1 La courbe (S1, C1 passe)

**9 contrats mensuels** de novembre 2026 (échéance le 18/11) à juillet 2027,
prix à quatre décimales, plus 41 lignes d'autres produits Cboe (VXM, VA,
crédit, crypto) à écarter. Au 2026-11-16 : 22,5309 (novembre), 21,1059
(décembre), puis 21,28 à 21,88 — courbe inversée sur le premier mois, le
jour où le VIX au comptant a pris 3,61 points.

### 5.2 Deux documents, mêmes chiffres (S2, C2 passe)

Séance du 2026-11-13 : **9 contrats comparables sur 9, écart maximal 0,0**
entre le fichier de règlement et la colonne `Settle` de l'historique par
contrat. Un seul contrat (mai 2027) écrit `21.30` à deux décimales dans
l'historique, pour `21.3` dans le fichier : même nombre. **Le fichier de
règlement est la source de la courbe** (une requête pour toute la courbe, au
lieu de neuf).

### 5.3 Les hebdomadaires recopient une mensuelle (S3, C6 tombe)

**5 hebdomadaires sur 5** portent exactement le prix d'une mensuelle :
VX47, VX48 et VX49 celui de novembre (22,5309), VX51 et VX52 celui de
décembre (21,1059). Ce n'est donc pas un règlement propre à chaque contrat,
et le servir comme tel fabriquerait cinq points de courbe. **R23-1 ne sert
que les mensuelles**, et le payload le dit (`weekly_excluded_reason`).

### 5.4 Le fichier ne porte pas sa date (S4, C4 passe sous condition)

- Dimanche 2026-11-15 et Labor Day 2026-09-07 : **200, en-tête seul** (38
  octets, aucune ligne) — distinguable.
- **Lendemain 2026-11-17, pas encore réglé : 200 et les 14 lignes VX du
  2026-11-16, identiques à la virgule.** Le fichier n'a aucune colonne de
  date : demandé pour un jour non réglé, il rend la veille **sans le dire**.

C4 passe parce que ce cas se détecte, mais **seulement de l'extérieur** :
`exchange_calendars` (épinglé au lot 8b-2) porte le calendrier `XCBF` (Cboe
Futures) — 2026-09-07 et 2026-11-15 hors séance, 2026-11-26 fermé, clôture du
2026-11-16 à **21:15 UTC**. Règle pour R23-1 : la date servie est la dernière
séance `XCBF` **dont la clôture est passée**, et c'est elle qu'on demande au
fichier ; jamais la date du jour, jamais une date déduite du contenu.

### 5.5 Fuseaux (S5)

- `last_trade_time` est l'**heure de New York sans fuseau** : `16:15:01`
  pour VIX, VIX3M, VIX6M, VVIX (clôture `XCBF` 21:15 UTC), `17:00:21` pour
  SKEW, qui se publie après la séance.
- `timestamp` est l'**UTC de la réponse** (`22:56:43` pour une lecture à
  22:56:47), pas l'heure de la donnée. R23-1 sert `last_trade_time` converti
  en UTC depuis `America/New_York`, et nomme la conversion.

### 5.6 Indices et témoin (S6, C3 passe)

Sept cotations servies : VIX 22,91 ; VIX9D 23,15 ; VIX3M 23,02 ; VIX6M 23,79 ;
VVIX 114,23 ; SKEW 146,33 ; VIX1D 19,78. **Témoin** : `^VIX` du MCP
`markets_indices` (yfinance, 22:56 UTC) = 22,91, **écart 0,00**. Les
historiques CSV s'arrêtent au **2026-11-13** à la lecture (la séance du jour
n'y est pas encore) ; leur dernière ligne égale `prev_day_close` de la
cotation, **écart 0,0** pour VIX (19,30) et SKEW (147,14). Profondeur : VIX
9 316 lignes, SKEW 9 270, tous deux depuis le **1990-01-02**.

### 5.7 Taille (S7, C5 passe)

Courbe de 9 mensuelles + instantané de 7 indices : **1 251 octets** en JSON
compact. Un an de SKEW (252 points) : **9 295 octets**. Loin des deux
plafonds.

### 5.8 Ce qui en découle pour R23-1 (route back)

1. Courbe = fichier de règlement de la dernière séance `XCBF` close, lignes
   `VX/<mois><an>` seules ; `days` jusqu'à l'échéance servi, aucune pente
   qualifiée.
2. Instantané = les sept cotations, `last_trade_time` converti en UTC.
3. SKEW sur un an depuis `SKEW_History.csv` ; la séance du jour n'y est pas
   avant la nuit, donc `history_last_date` est servi à côté de la cotation.
4. Prix nommé : ces adresses ne sont **documentées nulle part** par Cboe
   (l'adresse `term_structure` de la feuille n'existe déjà plus) ; une
   réponse vide ou un 403 se sert `null` avec sa raison, jamais un défaut.
   La joignabilité depuis Railway reste à vérifier au premier appel servi.
