# Filtre sectoriel charia — la fiche de décision du lot 3

Le lot 3 de `docs/chantiers.md` sert les filtres de deux méthodologies publiées,
**côte à côte et jamais mêlées** : MSCI Islamic Index Series (décembre 2025,
`docs/sources/msci-islamic-index-series-methodology-2025-12.md`) et S&P
Shariah Indices (décembre 2026,
`docs/sources/sp-shariah-indices-methodology-2026-12.md`). Ce n'est pas un
avis : chaque seuil est une citation, page donnée. Daoudi vérifie lui-même le
statut Musaffa au moment de décider (doctrine, règle 7).

Découpage : 3-0 (mesure, `docs/phase0/filtre-sectoriel.md`), 3-1a (le calcul
des ratios), 3-1b (route et outil MCP), 3-2a (les activités exclues, vocabulaires
des deux screeners), 3-2b (le vocabulaire des fiches), 3-3a (le vocabulaire que
`/screener` sert vraiment), 3-3b (la clause de `/screener`), 3-3c (la
vérification sur la fiche, pour le screener mondial).

## 3-1a — les ratios financiers, module pur

`app/services/shariah_ratios.py`. Ce que la mesure de 3-0 et la relecture des
deux PDF (2026-12-28) ont tranché :

- **Deux dénominateurs, deux lectures.** MSCI divise par l'actif total (p. 6),
  S&P par la capitalisation moyenne de 36 mois (p. 7). Sur `TMDX`, la même dette
  pèse 48,60 % de l'actif (au-delà de la zone de sortie MSCI, 35 %) et 14,84 %
  de la capitalisation (sous le maximum S&P, 30 %).
- **Seuils servis tels que publiés** : MSCI p. 7 — marge d'entrée 30 / 30 / 46 %,
  seuil 33,33 / 33,33 / 70 %, zone de sortie 35 / 35 % / aucune ; « do not
  exceed » met la borne du côté conforme. S&P p. 7 — maximum strict de 30 %
  (« < 30 % ») et tampon de deux points.
- **Une position par ratio, aucun statut d'ensemble.** Le statut exige l'état à
  la revue précédente, trois revues consécutives et, chez MSCI, la moyenne des
  quatre derniers rapports ; il exige aussi le filtre d'activité (3-2). Rien de
  cela n'est servi, et la réponse le dit (`not_served`).
- **La capitalisation se dérive chez nous** : clôture de fin de mois non ajustée
  des dividendes × dernier nombre d'actions connu, à l'échelle des divisions.
  Les pointes de `get_shares_full` s'écartent (règle `spikes` de la sonde, que
  la sonde importe désormais) : la moyenne de RIO baisse de 0,78 %, sa dette
  passe de 19,31 % à 19,46 % de la capitalisation.
- **Moins de 36 mois de cotation : dénominateur S&P `null`**, raison
  `fewer_than_36_months_listed`, premier mois et nombre de mois servis (TTAN 24,
  NAVN 14). Le texte S&P n'en dit rien ; MSCI M-Series moyenne les mois
  disponibles (p. 6), mais ce n'est pas la série servie.
- **Devises** : un ratio S&P divise une ligne de bilan par une capitalisation
  cotée. Comptes et cours dans deux devises (un ADR) : `null` nommé, aucune
  conversion. MSCI divise deux lignes du même bilan et n'est pas touché.
- **Les loyers dans la dette** : `Total Debt` de Yahoo les compte (EOG, 589 M
  sur 8 408 M) ; ni MSCI (p. 6) ni S&P (p. 7) ne disent s'ils entrent. Écrit
  dans la réponse, pas tranché.
- **Information manquante = `null` avec la ligne nommée**, jamais « non
  conforme ». MSCI (p. 4 §2) la compte comme une exclusion : la réponse le dit.
- **Part des produits d'intérêts** servie sous ce nom, minorant de la tolérance
  de 5 % qui, elle, ne se calcule pas (aucune source ne sert le revenu des
  activités interdites).

Vérifié : les onze titres du panel redonnent le tableau §2.1 de la Phase 0 à
deux décimales (RIO à part, pointe écartée), environ 4,2 Ko par titre en JSON
compact.

## 3-1b — les ratios servis : `GET /api/v1/ticker/{symbol}/shariah-ratios`, outil `ticker_shariah_ratios`

`app/routes/shariah_ratios.py` lit chez Yahoo ce que lisait la sonde 3-0, rien
de plus, et le passe à `shariah_ratios.from_sources` :

- bilan et compte de résultat annuels (`get_balance_sheet`, `get_financials`,
  déjà cachés 7 jours) : le dernier exercice qui porte une valeur ; le compte de
  résultat au même exercice quand il le porte, sinon à son propre dernier ;
- clôtures **mensuelles cotées** (`get_history`, `5y`, `1mo`,
  `auto_adjust=False`) ;
- divisions (`get_splits`), ramenées à leur jour comme les relevés d'actions ;
- **nombres d'actions datés : `get_shares_full`, méthode neuve du service**,
  cinq ans lus, clé `shares_full_v1`, TTL `fundamentals` (7 jours : le nombre
  change avec un dépôt) ; réponse vide gardée dix minutes ; un relevé à 0
  écarté comme le faisait la sonde (`spikes` diviserait par lui) ;
- devises de cotation et des comptes (`get_info`).

Le dernier mois clos se calcule à la requête, en UTC. Yahoo qui ne répond pas
est un 503 : aucun ratio sur une entrée manquante.

**Vérifié en vrai contre Yahoo, depuis le poste, le 2026-12-28** (lecture sans
cache, la même que la route) : TMDX 48,60 % de l'actif / 14,84 % de la
capitalisation ; RIO 18,36 / 5,82 / 7,89 et 19,46 / 6,17 (pointe des 22/01 et
04/02/2026 écartée) ; EOG 16,23 / 6,56 / 11,73 et 12,05 / 4,87 ; AIXA.DE
0,45 / 21,60 / 34,17 et 0,17 / 8,34 ; TTAN S&P `null`
(`fewer_than_36_months_listed`) ; NVO S&P `null`
(`statement_and_quote_currency_differ` : comptes en DKK, ADR en USD).
4,2 à 4,3 Ko par titre en JSON compact.

## 3-2a — les activités exclues, une table par vocabulaire : `app/services/shariah_activities.py`

Module pur, aucune route, aucun outil. Les activités sont recopiées des deux PDF
(texte extrait par `pypdf` le 2026-12-28, page imprimée citée) ; un test
retrouve le début et la fin de chacune sur sa page.

- **Les deux listes ne sont pas les mêmes.** MSCI (p. 4-5) : alcool, tabac (et
  cannabis non médical), porc, services financiers conventionnels, défense et
  armement, jeux et casinos, musique, hôtels, cinéma, divertissement adulte.
  S&P (p. 6-7) : publicité des activités interdites, musique / pornographie /
  divertissement adulte (cinémas et spectacles compris, hors chaînes
  d'information, de sport, pour enfants, éducatives), alcool, services
  financiers, jeux, porc, tabac et vapotage, cannabis récréatif, commerce de
  l'or et de l'argent au comptant à terme différé. **S&P ne cite ni la défense
  ni les hôtels** : `Aerospace & Defense` n'est rattaché qu'à MSCI.
- **Deux vocabulaires fermés** : les 69 industries GICS de FinanceDatabase
  (`/screener`, 14 rattachées) et les 145 libellés que yfinance déclare pour
  `/screener/global` (89 utilisables + 56 vides, 29 rattachés). Un test recoupe
  ces listes avec le gel de `equipe-fonds-mesures.json`, avec
  `INDUSTRIES_DECLARED_BUT_EMPTY` et avec ce que yfinance déclare : une
  montée de version de yfinance qui change la liste rend le test rouge.
- **Deux portées.** `whole` : le libellé ne désigne que l'activité citée
  (`Banks`, `Tobacco`, `Lodging`, `Beverages - Brewers`), sous réserve des
  exceptions publiées servies avec elle (institutions financières islamiques,
  MSCI p. 4 et S&P p. 6 ; hôtels des pays à majorité musulmane, MSCI p. 5
  note 7). `part` : le libellé regroupe l'activité avec d'autres
  (`Beverages`, `Aerospace & Defense`, `Media`, `Resorts & Casinos`) — il ne
  classe pas la société, sa fiche ou son revenu le feront. Chaque rattachement
  porte sa raison : le mot du texte publié, ou la sous-industrie GICS.
- **Rattachements écartés, et pourquoi.** `Gold`, `Silver` : une mine n'est
  pas « le commerce de l'or à terme différé » (S&P). `Restaurants`,
  `Grocery Stores`, `Packaged Foods` : ils vendent ou transforment parfois de
  l'alcool ou du porc, mais aucun texte ne nomme ces industries ; c'est la
  tolérance de 5 % du revenu qui en décide.
- **Une liste vide n'est pas un « conforme »** : aucune activité de la liste
  n'est NOMMÉE par le libellé, et la tolérance de 5 % (MSCI p. 4, S&P p. 7) ne
  se calcule pas depuis une industrie. Un libellé inconnu du vocabulaire rend
  `null` (on ne sait pas), jamais `[]`.
- `labels_naming(vocabulaire, méthodologie, portée)` rend la liste que la
  clause de `/screener` (3-3) lira : côté MSCI, portée `whole`, huit
  industries FinanceDatabase (banques, marchés de capitaux, crédit à la
  consommation, services financiers diversifiés, assurance, foncières de
  créances, caisses d'épargne et crédit immobilier, tabac) — 1 331 lignes du
  périmètre US par défaut d'après les comptes de `equipe-fonds.md` §5
  (Banks 495, Capital Markets 576, Insurance 159, Consumer Finance 86,
  Thrifts 11, Tobacco 4 ; les deux autres n'y étaient pas comptées).

## 3-2b — le vocabulaire des fiches (`/profile`)

Relevé le 2026-12-28 par le MCP sur 31 fiches (`docs/phase0/filtre-sectoriel-fiches.json`,
rejouable : `python -m scripts.measure_fiches_industries`) : le panel est le
portefeuille, la watchlist, puis le plus gros titre US par activité exclue.

- **30 fiches sur 31 viennent de FMP**, une seule de yfinance (`AIXA.DE`, hors
  couverture FMP). FMP écrit à sa façon : `Banks - Diversified`,
  `Gambling, Resorts & Casinos`, `Travel Lodging`, `Beverages - Alcoholic`,
  `Medical - Devices` — aucun n'est un libellé du screener Yahoo ni une
  industrie FinanceDatabase. 19 libellés vus, table `FMP_PROFILE` (10 rattachés,
  9 sans activité nommée, dont `Software - Application`, `Steel`, `Medical -
  Devices`).
- **Ce vocabulaire est OBSERVÉ, pas fermé.** La liste que FMP publie
  (`available-industries`) n'a pas pu être lue : 403 sur la page, 401 sur
  l'API sans clé. Un libellé FMP absent rend `label_known: false` et
  `activities: null` (on ne sait pas) — `Banks - Regional` ou `Insurance -
  Property & Casualty` y sont tant qu'une fiche ne les a pas servis. Pour
  fermer la liste : la coller depuis le navigateur ou une clé FMP.
- **Une fiche yfinance se lit par sa clé, pas par son nom** : `.info["industry"]`
  vaut `Semiconductor Equipment & Materials`, le screener déclare
  `Semiconductor Equipment Materials`. `industryKey`
  (`semiconductor-equipment-materials`) = libellé du screener en minuscules,
  séparateurs en tirets : `yahoo_label_from_key`, unique sur les 145
  libellés ; vérifié en vrai sur une seule fiche, `AIXA.DE`. Les 29
  rattachements du screener s'appliquent alors tels quels.
- **Portées FMP** : `Travel Lodging` = hôtels, `whole` (comme `Lodging`) ;
  `Gambling, Resorts & Casinos` = `part` (casinos et complexes hôteliers, comme
  `Resorts & Casinos`) ; `Beverages - Alcoholic` = `whole` ; `Aerospace &
  Defense` = `part`, MSCI seul.

## 3-3a — le vocabulaire que `/screener` sert VRAIMENT

Mesuré le 2026-12-28 au MCP avant d'écrire la clause de 3-3b
(`docs/phase0/filtre-sectoriel-screener.json`, rejouable :
`python -m scripts.measure_vocabulaire_screener`).

- **`screener_options` sert 99 industries, pas 69.** 45 viennent d'un second
  vocabulaire FinanceDatabase (`Consumer Lending`, `Mortgage Finance`,
  `Mortgage REITs`, `Hotel REITs`, `Hospitality & Leisure`,
  `Payments & Specialty Finance`, `Life Science Tools`…) ; 15 libellés
  d'octobre ne sont plus servis, dont `Thrifts & Mortgage Finance`, le seul
  qui était rattaché. Et c'est le nouveau vocabulaire qui porte les lignes :
  `Hospitality & Leisure` 109 contre 4 pour `Hotels, Restaurants & Leisure`,
  `Mortgage REITs` 103 contre 5.
- **Sans lui, la clause aurait manqué 238 lignes** sur les 2 337 qu'elle doit
  retirer côté MSCI (portée `whole`, périmètre US par défaut de 6 262 lignes),
  193 sur 2 292 côté S&P.
- **Le vocabulaire est l'UNION des deux relevés (114)** : une ligne radiée
  (`include_delisted`) peut encore porter un ancien libellé.
- **Rattachements neufs.** `whole`, les deux méthodologies : `Consumer
  Lending`, `Mortgage Finance`, `Mortgage REITs`. `whole`, MSCI seul : `Hotel
  REITs`. `part` : `Payments & Specialty Finance` (4 des 5 premières lignes sont
  des sociétés d'acquisition, SIC 6770 ; la 5e un prêteur, AFRM) et
  `Hospitality & Leisure` (ABNB, ACEL et ses terminaux de jeu, AMC et ses
  cinémas, ARKR). Les 39 autres ne nomment aucune activité de la liste, ce qui
  n'est pas un « conforme ».
- Ce lot ne touche à aucune route : la clause est 3-3b, la vérification sur la
  fiche pour le screener mondial 3-3c.

## 3-3b — la clause de `/screener`

`exclude_activities=msci` ou `sp` sur `/screener` et l'outil `screener`
(`app/routes/screener.py`, `activity_exclusion_clause`).

- **Seule la portée `whole` est retirée**, une méthodologie à la fois (toute
  autre valeur : 422 avant la base). `part` regroupe l'activité avec d'autres :
  retirer `Beverages` écarterait Coca-Cola (KO) avec les brasseurs.
- **Ce qui reste est compté, pas blanchi** : bloc `activity_exclusion` —
  `rows_removed`, `rows_kept_part`, `rows_kept_without_industry`,
  `rows_kept_label_not_in_vocabulary`. Comptés sur le périmètre de la requête
  (filtres et bornes compris), avant la clause, en une requête `FILTER`.
- **`industry IS NULL OR industry NOT IN (…)`** : sans le premier terme,
  `NULL NOT IN` vaut `UNKNOWN` et une ligne non classée tombait — l'exclusion
  par défaut d'information de MSCI (p. 4), que le dépôt ne reprend pas.
- **Non servi, et dit** : la tolérance de 5 % du revenu, les ratios
  (`ticker_shariah_ratios`), les exceptions publiées (institutions financières
  islamiques, MSCI p. 4 et S&P p. 6 ; hôtels des pays à majorité musulmane,
  MSCI p. 5 note 7), qu'un libellé ne distingue pas.
- Attendu sur le périmètre US par défaut (mesure 3-3a) : 2 337 lignes retirées
  côté MSCI, 2 292 côté S&P — à relire au MCP après déploiement.

## 3-3c — la vérification sur la fiche, pour le screener mondial

`exclude_activities=msci` ou `sp` sur `/screener/global` et l'outil
`screener_global` (`app/routes/screener_global.py`, `read_fiches` ;
`shariah_activities.fiche_exclusion`). Mesure :
`docs/phase0/global-screener.md` §15, gel
`docs/phase0/filtre-sectoriel-mondial.json`.

- **Après la recherche, ligne par ligne.** Le screener mondial ne sait pas
  écarter les banques, assurances, brasseurs ni la défense (industries
  déclarées mais vides chez Yahoo). La route lit la fiche yfinance de chaque
  ligne de la page (`industryKey`, cache 7 jours, huit à la fois) et la passe
  par `yahoo_label_from_key` à la table `YAHOO_SCREENER` : un seul
  vocabulaire, fermé, celui du screener lui-même — pas la table FMP, observée
  et non fermée.
- **Mesuré le 2026-12-28** sur 125 lignes de cinq régions : 119 fiches
  classées (95,2 %), les 6 autres sont des obligations cotées comme actions ;
  22 lignes retirées par méthodologie ; 125 fiches en 7,31 s à froid.
- **Rien n'est retiré en silence.** Les 8 banques saoudiennes du haut de
  `region=sa` comprennent Al Rajhi, Alinma et Albilad, que l'exception publiée
  des institutions financières islamiques exempte ; un libellé ne les
  distingue pas. Chaque ligne retirée est donc NOMMÉE (`removed` : symbole,
  nom, libellé, activités) avec le texte et les exceptions de chaque activité.
- **Gardées et nommées, jamais retirées** : portée `part` (Airbus, Safran,
  Thales côté MSCI), fiche sans industrie, libellé inconnu, fiche illisible.
- **La page, pas le périmètre.** `total` et `scope_total` restent les comptes
  de la source avant vérification ; la page servie peut être plus courte que
  `limit`. `limit` au plus 100 avec ce paramètre (422 sinon, avant tout appel).
- Attendu après déploiement : `screener_global(exchange="PAR", limit=25,
  exclude_activities="msci")` retire BNP, AXA, Société Générale et Crédit
  Agricole et les nomme.
