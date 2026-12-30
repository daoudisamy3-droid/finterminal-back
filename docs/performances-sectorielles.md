# Performances des onze secteurs (ETF SPDR)

`app/services/sector_performance.py` (pur), servi par
`GET /api/v1/markets/sector-performance` et l'outil MCP
`markets_sector_performance` (F12-1, `#401`). La mesure est dans
`docs/phase0/performances-sectorielles.md` ; rien n'est recopié ici.

## Décidé

- **Les onze ETF sectoriels SPDR, un par secteur GICS** : il n'y en a pas
  d'autre à choisir.
- **La série se lit en `2y`** : le `1y` de Yahoo commence après la borne d'un an.
- **`D` est la dernière séance complète** : la bougie encore en cours est écartée
  et nommée (`excluded_partial`).
- **Horizons calendaires** : la référence est la dernière séance au plus tard à
  la borne, jamais la plus proche d'après. Sinon `null` avec sa raison.
- **C'est un rendement, distributions réinvesties.** Le libellé n'est servi que
  si la clôture est bien ajustée (`source_adj_close`).
- **`as_of` seulement si les onze partagent la même date** : comparer deux jours
  différents sans le voir serait comparer deux marchés.
- **Le poids Yahoo s'apparie par `top_etfs`**, jamais par ressemblance de nom, et
  seulement si les onze secteurs Yahoo répondent. C'est une part du marché US
  selon Yahoo, pas le poids GICS du S&P 500.
- **Les secteurs Yahoo se lisent un par un** (à froid, les onze lectures
  simultanées en perdaient) ; les onze séries d'ETF restent lues ensemble.
- Aucun classement, aucune couleur, aucun mot de jugement.

## Un secteur en détail (R79)

`app/services/sector_detail.py` (pur), servi par
`GET /api/v1/markets/sector-performance/{symbol}` et l'outil MCP
`markets_sector_detail`. Mesure : `docs/phase0/detail-secteur.md`.

- **Une seule lecture** : la série quotidienne ajustée complète. Les mois en sont
  tirés (identiques aux bougies mensuelles de Yahoo) et les baisses se lisent sur
  les séances, pas en fin de mois.
- **Mois entiers seulement** : décembre 1998, amputé, ne sert que de départ ; le
  mois en cours est servi à part.
- **Ni asymétrie ni aplatissement** : l'aplatissement a manqué son critère.
- **La saisonnalité part avec sa note** : un ETF sur onze s'écarte du hasard.
- **Pas de table** : l'historique est gardé dans le cache commun (24 h, la séance
  dans la clé), donc lu une fois par séance et non à chaque affichage. Une table
  aurait demandé sa planification et son contrôle d'âge pour une lecture d'une
  demi-seconde. Conséquence : si Yahoo tombe, la vue tombe avec lui.
- Le poids, les fondamentaux et la valorisation du marché **ne sont pas recopiés** :
  `related` donne leurs routes.

## P30 étape 1 — Monde et Europe (2026-12-28)

`app/services/sector_markets.py` (pur), servi par les mêmes route et outil avec
`market=world|europe` ; `us` ou absent rend la réponse d'avant, à l'octet (test
sur la vraie réponse capturée avant la modification). Mesures :
`docs/phase0/p30-etf-sectoriels.md`.

- **Monde = dix Xtrackers MSCI World (GICS), Europe = dix-neuf iShares STOXX
  Europe 600 (ICB)**, tous cotés à Xetra en EUR : séance close lue sur XETR.
- **ICB n'est pas GICS** : la réponse le dit (`classification`), la table
  code ICB → libellé est testée, et chaque supersecteur est servi OU absent.
- **Un secteur sans ETF fiable est dans `absent` avec sa raison** : immobilier
  Monde ; en Europe, le supersecteur 4520 (aucun ETF) et les trois que seuls des
  indices HISTORIQUES approchent (6010, 4510, 4020) — ces trois ETF sont servis
  sous leur propre nom, sans code ICB.
- **Pas de poids Yahoo hors US** : c'est une part du marché américain.
- **Lectures en séquence**, pas en `gather` : dix-neuf appels simultanés sur un
  quota partagé n'ont pas été mesurés.

## P30 étape 2 — France, un calcul sur captures (2026-12-28)

Décision de Daoudi du 28/12 : go, et **STMicroelectronics compte pour la
France**. Même route et mêmes outils, `market=fr` ; le détail prend la clé GICS
du secteur (`/markets/sector-performance/financials?market=fr`).

- **Pas d'ETF sectoriel France gratuit** : la performance est un CALCUL
  (`method: "calcul"`), rendement de cours entre deux captures, hors
  dividendes, pondéré par la capitalisation de DÉBUT de période. Rien n'est
  reconstruit : tant qu'il n'existe pas de capture de référence, chaque
  horizon est `null` avec `capture_too_recent` et « capture commencée le … ».
- **La capture** : `scripts/refresh_sector_markets.py`, job `sector_markets`
  (`15 18 * * 1-5`), table neuve `sector_constituent_snapshot`. Onze appels à
  l'écran Yahoo (`exchange=PAR`, un par secteur), en séquence ; séance lue sur
  le calendrier XPAR, une heure après la cloche ; tout ou rien. Les lignes
  écartées sont écrites avec leur raison.
- **Rattachement** (`sector_markets.attachment_reason`) : une société par ISIN,
  domicile `universe.country` = France, OU exception nommée par ISIN
  (`NL0000226223`, STMicroelectronics). Exclus et comptés : domicile étranger,
  domicile absent, symbole inconnu de `universe`, doublon d'ISIN.
- **Secteur = écran Yahoo**, ramené au GICS par une table testée (six noms
  diffèrent) ; **industrie = FinanceDatabase** (`universe.industry`) : l'écran
  ne rend pas l'industrie d'une ligne, et la demander par industrie coûterait
  ~145 appels.
- **Composition de départ** : les sociétés retenues du groupe à la capture de
  référence ; une société absente à D, sans cours, sans capitalisation, d'une
  autre devise que l'euro ou portant une division annoncée dans la fenêtre est
  écartée et comptée (`excluded`). Moins de cinq sociétés : pas de valeur
  (`sample_too_small`). Première société au-delà de 50 % : `top_over_half`.
- **Devise** : Paris cote en euros, valeur locale = valeur en euros, aucun taux
  n'entre dans le calcul (Londres et ses GBp viendront avec leur conversion).

## P30 étape 2 — Allemagne, le même calcul sur Xetra (2026-12-28)

`market=de` : même route, mêmes outils, même forme de réponse que la France ;
place Yahoo `GER`, calendrier XETR, euros. **Un seul job** (`sector_markets`)
capture Paris puis Xetra ; chaque place a son tout ou rien, une place illisible
n'empêche pas l'autre d'être écrite, et le job sort alors en 1.

- **Mesure du 28/12** (12 appels, l'industrie passe 250 lignes) : 1 341
  cotations, **349 retenues**, 404 émetteurs étrangers (Apple, Microsoft,
  Nvidia, ASML…), 588 inconnues de `universe`, 0 domicile absent, 0 doublon
  d'ISIN, 0 sans cours, 0 sans capitalisation.
- **Les 588 inconnues** viennent d'un `universe` ingéré sur `GER.csv` de
  novembre (1 291 lignes ; le fichier amont en porte 2 212 depuis le 18/12).
  Recoupées avec FinanceDatabase du 27/12 : **46 sont allemandes** (ISIN DE ou
  domicile Allemagne), 9,1 Md EUR de capitalisation contre 2 666 Md EUR
  retenus (0,3 %) ; les autres sont des cotations étrangères (302 américaines).
  Elles restent exclues et comptées. Une ingestion de `universe` les rendrait
  connues ; la règle « ISIN du pays quand le domicile manque » n'y changerait
  rien aujourd'hui (aucune ligne retenue n'a de domicile absent).
- **Cotées d'abord à Xetra = Allemagne** (décision de Daoudi du 28/12, voir
  plus bas) : Aroundtown, Redcare, Befesa, Grand City, tonies, Stabilus… sont
  rattachées par une règle générale ; Qiagen, cotée aussi à New York, par une
  exception nommée.
- **Énergie : 3 sociétés** → `sample_too_small`, jamais de performance. SAP
  pèse 67 % de la Technologie et Deutsche Telekom 80 % de la Communication →
  `top_over_half`.
- **Mesure du 28/12, après dédoublonnage par émetteur** : 341 retenues.
- **Une société par ÉMETTEUR** (`share_class_duplicate`) : deux catégories
  d'actions d'un même émetteur ont deux ISIN, et Yahoo leur donne à chacune
  une capitalisation proche (~94 Md EUR comptés deux fois avant correction).
  Règle : même nom normalisé (`sector_markets.issuer_key` : formes juridiques
  et suffixes de catégorie retirés) ET même domicile = une société ; la plus
  forte capitalisation est gardée, à défaut le plus fort volume. Xetra : 8
  lignes écartées (VOW, HEN, SRT, FPE, SIX3, KSB3, DRW8, BYW6) ; Henkel, compté
  une fois, pèse 65 % de la Consommation de base (`top_over_half`). Paris :
  2 lignes écartées, les certificats de Robertet (CBE.PA, CBR.PA), RBT.PA
  gardée ; Matériaux passe de 26 à 24 sociétés, retenues 537 → 535.
- **Fraîcheur par place** : `/health` sert, sous `sector_constituent_snapshot`,
  la dernière séance capturée de chaque place (`venues.XPAR`, `venues.XETR`),
  chacune au seuil de 5 jours ; la ligne commune prend la plus vieille des
  deux, et une place jamais capturée interdit de dire « frais »
  (`venue_never_captured`).

## P30 étape 2 — Royaume-Uni, le même calcul sur Londres (2026-12-28)

`market=uk` : même route, mêmes outils, même forme de réponse ; place Yahoo
`LSE`, calendrier XLON, livres. Le même job (`sector_markets`, cron
`15 18 * * 1-5`) capture Paris, Xetra puis Londres.

- **Mesure du 28/12** (12 appels, la finance passe 250 lignes) : 1 415
  cotations, **920 retenues**, 299 émetteurs étrangers, 183 inconnues de
  `universe` (35 Md GBP en pence), 9 sociétés britanniques cotées dans une
  autre devise (`currency_not_local`), 1 doublon d'ISIN (DGED.L), 3 doublons
  d'émetteur, 0 IOB, 4 sans
  capitalisation. Londres était FERMÉE le 28/12 (jour férié qui remplace le
  lendemain de Noël) : la séance des cours est le 24/12, et le job n'écrit
  rien un jour fermé.
- **Pence et livres.** Le cours est en `GBp` (918 lignes retenues) ou en `GBP`
  (2), la capitalisation toujours en GBP. Une performance est un rapport de
  deux cours de la même ligne : le facteur 100 s'annule ; une ligne qui change
  d'unité entre deux captures est écartée (`price_unit_changed`), jamais
  ré-échelonnée ; toute somme ne porte que des capitalisations en GBP.
- **Autres devises** : Compass (CPG.L, 36,50 USD) et InterContinental (IHG.L,
  171,95 USD) n'ont sur l'écran Yahoo QUE leur ligne en dollars (capitalisation
  en USD, aucune ligne en pence) ; avec Baltic Classifieds, Metlen… elles sont
  britanniques mais cotées en USD ou EUR : écartées et comptées. La ligne en
  dollars de Diageo (DGED.L) porte le même ISIN que DGE.L, gardée en pence :
  elle est un doublon (`duplicate_isin`), pas une société écartée.
  Compass et IHG manquent donc à la Consommation discrétionnaire (≈ 87 Md USD,
  capitalisation servie dans la devise de cotation).
- **IOB** : Yahoo sert le carnet international sous `.IL`, hors de l'écran
  `LSE` (champ `exchange` = `LSE` sur les 1 415). Le motif
  `international_order_book` existe (code Yahoo `IOB`, suffixe `.IL` ou ligne
  `universe` IOB) et vaut 0. Les 84 codes `0xxx.L` (lignes internationales en
  dollars ou euros) tombent en `unknown_in_universe` (69) ou étrangères (15).
- **Dépendances de la Couronne** (Jersey 25, Guernesey 27, île de Man 11) :
  domiciles étrangers dans FinanceDatabase, donc écartées par la règle
  actuelle (63 lignes, 37 Md GBP). Variante MESURÉE, non appliquée, à
  arbitrer : comptées au Royaume-Uni, 974 retenues (+54, dont 9 cotées en
  dollars ou euros passent en `currency_not_local`), Finance 215 → 235,
  Énergie 49 → 57, Matériaux 101 → 113 ; les premières sociétés ne changent pas.
- **Premières sociétés** : Rio Tinto 50 % des Matériaux avec la capitalisation
  du groupe, 43,3 % sur les seules actions de plc (correction du 30/12), Shell 68 % de l'Énergie, AstraZeneca 61 % de la
  Santé (`top_over_half`).
- **Euros** : `value_eur` = (1 + `value`) × taux de début / taux de fin − 1,
  taux = fixing de référence BCE `EXR.D.GBP.EUR.SP00.A` (livres pour un euro),
  le dernier publié au plus tard à chaque séance et de moins de 5 jours ; les
  deux fixings sont servis par horizon (`fx`). BCE muette : `value_eur` absente
  avec `fx_unavailable`, jamais la valeur en livres recopiée. Le fixing (14:15
  CET) précède la clôture de Londres : l'écart d'heure est assumé.

## P30 étape 2 — Japon, le même calcul sur Tokyo (2026-12-28)

`market=jp` : même route, mêmes outils, même forme de réponse que Londres ;
place Yahoo `JPX`, calendrier `XTKS` (le nom que `exchange_calendars` donne à
la Bourse de Tokyo ; `XJPX` est le code de l'opérateur), yens. Le même job
(`sector_markets`, cron `15 18 * * 1-5` inchangé) capture Tokyo après Londres.

- **Pagination mesurée le 28/12 à 21:10 UTC** : 3 772 lignes, **21 appels**
  séquentiels de 250 (Industrie 980 lignes en 4 pages, Technologie 708 et
  Conso cyclique 640 en 3, Matériaux, Communication, Conso de base en 2, le
  reste en 1). Sous le plafond de 60 : **aucun seuil de capitalisation**,
  l'écran est lu entier.
- **Comptes** : **3 747 retenues**, 5 émetteurs étrangers (Singapour 2,
  États-Unis, Hong Kong, Malaisie), 15 inconnues de `universe` (introductions
  récentes `xxxA.T` et fonds d'infrastructure, 0,02 % de la capitalisation
  listée), 5 catégories d'actions (`share_class_duplicate`), 0 hors yen,
  1 sans capitalisation. Domicile Japon et ISIN JP sur toutes les retenues
  (18 sans ISIN dans FinanceDatabase).
- **Homonymes** : les noms anglais se répètent entre sociétés distinctes
  (Daiwa, Toho, Shinwa, TOA, JTEC — cinq paires, cinq émetteurs). À Tokyo, une
  catégorie d'actions doit AUSSI partager les neuf premiers caractères de
  l'ISIN (JP3 + code société) : SoftBank (deux actions de préférence), Ito En,
  INFRONEER, Japan Airlines.
- **Premières sociétés** : Shin-Etsu 17,6 % des Matériaux, SoftBank Group
  20,3 % de la Communication, Inpex 36,3 % de l'Énergie, MUFG 17,5 % de la
  Finance, Hitachi 8,5 % de l'Industrie, Sony 11,7 % de la Technologie, Japan
  Tobacco 17,1 % de la Conso de base, Mitsubishi Estate 12,5 % de
  l'Immobilier, Kansai Electric 19,6 % des Services aux collectivités, Chugai
  14,8 % de la Santé, Toyota 21,9 % de la Conso discrétionnaire. Aucune au-delà
  de 50 %.
- **Séance** : Tokyo clôt à 06:30 UTC. À 18:15 UTC il est 03:15 le lendemain à
  Tokyo, et la règle « séance du jour à l'heure de la place » ne verrait jamais
  rien : la séance se lit sur le jour UTC (`settle_tz`), une heure au moins
  après la cloche et avant l'ouverture suivante (00:00 UTC). Le cron actuel
  convient, sans nouvelle minute.
- **Euros** : la convention de Londres, fixing BCE `EXR.D.JPY.EUR.SP00.A`
  (yens pour un euro). Le fixing (14:15 CET) SUIT la clôture de Tokyo (07:30
  CET) : l'écart d'heure est assumé.
- **Plafond MCP** : le détail de l'Industrie pèse 393 ko entier (975
  sociétés), la Technologie 272 ko, la Conso discrétionnaire 261 ko. La route
  accepte `companies_limit` et `companies_offset` (bloc `companies_page`,
  poids sur le secteur entier) ; l'outil `markets_sector_detail` demande des
  pages de 250 (Industrie : 149 ko). Sans ces paramètres, la réponse REST
  est celle d'avant.

## P30 étape 2 — Australie, le même calcul sur l'ASX (2026-12-30)

`market=au` : même route, mêmes outils, même forme de réponse que Tokyo ;
place Yahoo `ASX`, calendrier `XASX`, dollars australiens. Le même job
(`sector_markets`, cron `15 18 * * 1-5` inchangé) capture l'ASX après Tokyo.

- **Pagination mesurée le 30/12 à 12:50 UTC** : 1 709 lignes, **13 appels**
  séquentiels de 250 (Matériaux 714 lignes en 3 pages, le reste en 1). Aucun
  seuil de capitalisation.
- **Comptes** : **1 533 retenues** ; 127 émetteurs étrangers
  (`foreign_domicile`, 17,8 % de la capitalisation listée, dont 45 sociétés
  néo-zélandaises et les CDI de Newmont, Glencore, Block, ResMed, Amcor, News
  Corp, James Hardie, Alcoa), 34 inconnues de `universe` (titres hybrides des
  banques, fonds cotés récents), 8 sans domicile ni ISIN AU (cinq
  obligations d'État `GSBxxx`/`GSIQ30`, deux titres de dette ou hybrides
  NFNG et NACGA, Jacaranda), 7 catégories d'actions (hybrides CBA, NAB,
  Westpac, Macquarie, BOQ, Ramsay connus de `universe` sous le nom de
  l'émetteur), 0 hors dollar australien ; 15 retenues sans domicile mais ISIN
  AU (`attached_by_isin`), 6 sans capitalisation.
- **Dollars, pas cents** : cours et capitalisation en `AUD` sur les 1 709
  lignes (BHP : 58,33 AUD le titre, 5,08 Md d'actions). `price_unit_changed`
  reste la garde si Yahoo changeait d'unité entre deux captures.
- **CDI d'étrangères** : ISIN AU, domicile étranger dans FinanceDatabase ;
  la règle du domicile les écarte, comme à Londres et à Tokyo.
- **Nouvelle-Zélande** : 45 sociétés (Fisher & Paykel Healthcare, Xero,
  Auckland Airport, Meridian, Infratil…) écartées comme étrangères. Variante
  MESURÉE, non appliquée : la règle « cotation d'origine » de Xetra
  rattacherait 48 émetteurs étrangers sans autre cotation dans `universe`
  (15,6 Md AUD, BSP Financial 4,0 Md en tête) ; Xero n'en est pas, sa ligne de
  Francfort (0XE.F) comptant comme cotation dans un pays tiers.
- **Rio Tinto Limited** (RIO.AX, domicile Australie, ISIN AU000000RIO1) compte
  en Australie. Yahoo lui sert la capitalisation du **groupe** (240 Md AUD =
  cours × 1,63 Md d'actions implicites), alors que Limited a 371,75 M
  d'actions (`sharesOutstanding`, lu le 30/12) : poids 26,4 % des Matériaux
  servi, 7,6 % sur les seules actions de Limited (BHP passerait de 32,6 % à
  41,0 %). **Corrigé le 30/12** (voir « Double cotation » ci-dessous).
- **Premières sociétés** : BHP 32,6 % des Matériaux, Telstra **51,9 %** de la
  Communication (`top_over_half`), Woodside 42,4 % de l'Énergie, CBA 27,2 % de
  la Finance, Transurban 19,1 % de l'Industrie, WiseTech 24,6 % de la
  Technologie, Woolworths 42,9 % de la Conso de base, Goodman 34,6 % de
  l'Immobilier, Origin 49,3 % des Services aux collectivités, CSL 42,4 % de la
  Santé, Wesfarmers 42,9 % de la Conso discrétionnaire.
- **Séance** : l'ASX clôt à 16:00 heure de Sydney, 05:00 UTC l'été austral et
  06:00 UTC l'hiver ; lue sur le jour UTC (`settle_tz`) comme Tokyo. Mais
  l'ouverture suivante (10:00 Sydney) tombe à **23:00 UTC l'été austral** :
  `settle_before_next_open` refuse la séance dès que la suivante a ouvert. Le
  cron de 18:15 UTC convient.
- **Euros** : fixing BCE `EXR.D.AUD.EUR.SP00.A`, convention de Londres ; le
  fixing (14:15 CET) suit la clôture de Sydney.
- **Plafond MCP** : le détail des Matériaux (676 sociétés) pèse 244 ko entier ;
  l'outil `markets_sector_detail` en demande des pages de 250 (102 ko).

## P30 étape 2 — Arabie saoudite, le même calcul sur Tadawul (2026-12-30)

`market=sa` : même route, mêmes outils, même forme de réponse ; place Yahoo
`SAU` (suffixe `.SR`), calendrier `XSAU` (`exchange_calendars` 4.13.3),
riyals. Le même job (`sector_markets`) capture Tadawul après l'ASX.

- **Mesure du 30/12 à 15:05 UTC** (un seul passage, `run(dry_run=True)`) :
  373 lignes, **11 appels** (aucun secteur ne passe 250 lignes). Aucun seuil
  de capitalisation.
- **Comptes** : **366 retenues** ; 4 inconnues de `universe` (Watani Iron,
  Saleh Al Rashed, Service Equipment, Alwaha REIT), 1 émetteur étranger
  (Americana Restaurants, domicile Émirats, double cotation ADX), 2 lignes
  sans devise servie par Yahoo (Armah Sports, Ladun : `currency_not_local`) ;
  1 exception nommée (Takween Advanced Industries, ISIN SA130G50IOH8, que
  FinanceDatabase domicilie à Taïwan : erreur de la source).
- **Semaine du dimanche au jeudi** : le cron du job passe de `15 18 * * 1-5`
  à **`15 18 * * 0-5`**. Sans le dimanche, la séance du dimanche n'était
  jamais capturée et la « séance » du lundi aurait comparé le lundi au jeudi
  (deux séances sous l'horizon `day`). Mesuré sur janvier-février 2027 : avec
  `0-5`, chaque séance XSAU est lue une fois et une seule. Le dimanche, les
  cinq autres places n'ont pas de séance (`no_settled_session`, aucun appel
  Yahoo) ; le vendredi, Tadawul non plus. Aucun autre job à 18 h aucun jour.
  Écart maximal entre deux passages : 2 jours (vendredi → dimanche), sous le
  seuil d'âge de 5. **Le service Railway `cronSchedule` doit être aligné**
  (`scripts/check_services.py` le signale tant qu'il ne l'est pas).
- **Séance** : 10:00-15:00 heure de Riyad (07:00-12:00 UTC, pas de
  changement d'heure) ; à 18:15 UTC il est 21:15 à Riyad : l'heure de la
  place suffit, ni `settle_tz` ni `settle_before_next_open`.
- **Nomu (marché parallèle) compris** : Yahoo sert Nomu et le marché
  principal sous la même place (`exchange` SAU, `market` sr_market, aucune
  autre clé) et `universe` n'a aucun champ de segment. Seule la numérotation
  des codes (95xx-96xx, convention de la place, pas une donnée) les sépare :
  100 sociétés retenues, 0,31 % de la capitalisation listée (5,0 % au plus,
  Technologie). Comptées, et écrit dans `attachment_rule`.
- **Premières sociétés** : Aramco **98,8 %** de l'Énergie, Saudi Telecom
  **69,6 %** de la Communication, Elm **74,7 %** de la Technologie, ACWA
  Power **61,2 %** des Services aux collectivités (quatre `top_over_half`,
  signalés, jamais corrigés) ; Maaden 41,1 % des Matériaux, Al Rajhi 34,5 %
  de la Finance, Kingdom Holding 26,0 % de l'Industrie, Almarai 40,5 % de la
  Conso de base, Umm Al Qura 22,9 % de l'Immobilier, Dr. Sulaiman Al Habib
  47,9 % de la Santé, Jabal Omar 19,0 % de la Conso discrétionnaire. Services
  aux collectivités : 5 sociétés, le seuil (5) est atteint.
- **Petro Rabigh** (2380.SR) : capitalisation de Yahoo 1,315 fois cours ×
  actions de la ligne ; gardée et nommée (`source_market_cap_above_line_shares`).
- **Euros : aucun**. La BCE ne publie pas le riyal (`EXR.D.SAR.EUR.SP00.A` :
  404, et la liste des devises de référence ne le porte pas, lu le 30/12).
  Le riyal est arrimé au dollar, mais aucun taux n'est déduit : `value_eur`
  est absente avec `value_eur_unavailable_reason` = `fx_not_published`, et la
  route ne demande rien à la BCE pour cette place.
- **Fraîcheur** : `/health` sert la place `XSAU` dans `venues`. Limite connue :
  les fermetures de l'Aïd durent jusqu'à 10 jours (XSAU : 21/05 → 31/05/2026,
  13/05 → 23/05/2027), au-delà du seuil de 5 : la place se dira vieille
  pendant quelques jours, comme Tokyo à la Golden Week (6 jours).
- **Plafond MCP** : la plus grosse page (Industrie, 60 sociétés) pèse 64 ko.

## Cotation d'origine : « cotée d'abord ici » compte pour le pays de la place (2026-12-28)

Décision de Daoudi du 28/12 : les sociétés cotées d'abord à Xetra mais
domiciliées ailleurs comptent pour l'Allemagne. Règle générale, testée
(`sector_markets.primary_listing_attached`), lue dans `universe` : une ligne au
domicile étranger est rattachée quand l'émetteur (même ISIN, ou même nom
normalisé et même domicile) n'a AUCUNE cotation sur une place de son pays de
domicile **ni sur une place d'un pays tiers**, hors segments qui accueillent
des titres étrangers par construction (OTC américain, marché global de Vienne,
SIC de Mexico, CEDEAR, BDR, IOB et lignes `0xxx.L` de Londres, Global Equity
Market de Milan). Motif compté : `attachment.attached.attached_primary_listing`.

- **Pourquoi la seconde condition** : la première seule rattachait 38 lignes à
  l'Allemagne, dont Linde, Alibaba, Airbus, Spotify, Medtronic, Johnson
  Controls, MercadoLibre, NXP, ArcelorMittal, STMicroelectronics et Stellantis
  (20 lignes écartées par la garde, 1 119 Md EUR) : un domicile sans place
  (Irlande, Luxembourg, îles Caïmans) ne dit pas où la société cote d'abord.
- **Rapprochement des cotations par nom** : `listing_key` retire aussi la
  catégorie d'actions (« Class D ») et « Ltd » : Haier Smart Home (actions D à
  Francfort, actions A à Shanghai sous un autre ISIN) est vue cotée chez elle
  et reste étrangère.
- **Allemagne, appliquée** : 18 lignes rattachées + Qiagen (26 Md EUR),
  retenues 341 → 360, étrangères 404 → 385. Qiagen (cotée à New York, même
  ISIN) : exception nommée. Deux refus nommés
  (`DE_PRIMARY_LISTING_REFUSALS`), parce que leur place d'origine manque à
  FinanceDatabase : Steyr Motors (marché principal de Vienne) et Shelly Group
  (Bourse de Sofia depuis 2016, Xetra depuis 2021).
- **France, mesurée, pas appliquée** : 15 lignes (1,8 Md EUR, petites
  valeurs), STMicroelectronics reste rattachée par son exception.
- **Royaume-Uni, mesurée, pas appliquée** : 111 lignes (37 Md GBP), dont 28
  des dépendances de la Couronne et Canal+ ; beaucoup de fonds cotés dont
  FinanceDatabase écrit le pays de leurs placements (Allianz Technology Trust
  « États-Unis ») : la règle y corrigerait surtout une donnée de domicile
  fausse, à arbitrer avant de l'activer.
- `universe` de production est ré-ingéré le 28/12 au soir (FinanceDatabase du
  27/12) : les fixtures des cotations (`listings_*.json`) sont FinanceDatabase
  du 28/12, les fixtures de domicile restent celles d'avant l'ingestion.

### Double cotation : la capitalisation de l'entité cotée, pas du groupe (30/12/2026)

**Le défaut** : Yahoo sert à chaque ligne d'un groupe à double structure (deux
sociétés cotées, une entreprise économique) la capitalisation du **groupe**.
Rio Tinto Limited (RIO.AX) : 240,1 Md AUD = cours × 1,63 Md d'actions
(`impliedSharesOutstanding`), alors que Limited a 371,75 M d'actions
(`sharesOutstanding`). Rio Tinto plc (RIO.L) : 98,8 Md GBP pour 76,2 Md sur
ses 1,25 Md d'actions.

**La mesure** (une lecture de l'écran par place, 30/12 vers 13:36 UTC) :
`marketCap / (cours × sharesOutstanding)` vaut 1 à 2 % près sur 7 124 des
7 188 lignes retenues qui servent les trois nombres ; 64 au-dessus (Australie
5, Londres 15, Paris 16, Xetra 20, Tokyo 8), aucune sous 0,9. Le ratio seul ne
sépare pas trois natures : la double cotation (Rio, ×4,38 à l'ASX et ×1,30 à
Londres, sous tout seuil de 1,5), les catégories multiples d'un même émetteur
(VOW3, HEN3, Merck KGaA, Porsche, CCI du Crédit Agricole, Shinkin Central
Bank : la capitalisation est celle de la SOCIÉTÉ, la bonne pour la peser), et
des nombres d'actions Yahoo douteux (SGH.AX, L1G.AX, AFG.AX à ×2,0). BHP
(unifiée), Unilever, Shell, Mondi, Investec : ratio 1,000, non touchées.

**La décision** : une liste nommée par ISIN (`DUAL_LISTED_ENTITIES` :
GB0007188757, AU000000RIO1) pour la correction, cours × `sharesOutstanding` de
l'entité ; sans ce nombre, la ligne est écartée et comptée
(`group_market_cap`), jamais pesée au groupe. Une règle générale pour le
signalement : toute ligne au-dessus de 1,02 sort en
`source_market_cap_above_line_shares` et est listée dans le rapport de
capture (`market_cap_above_line_shares`) — une nouvelle double cotation s'y
verrait. Chaque société du détail porte `market_cap_basis`, et la racine les
compte (`attachment.market_cap_basis`). La base est écrite dans `source`
(`yahoo_screener;<base>`) : aucune colonne neuve. Une capture antérieure
(`yahoo_screener` seul) se lit `source_market_cap_unchecked`, et une entité de
la liste y est écartée à la lecture (`group_market_cap`).

**Effet sur les Matériaux** (lecture du 30/12) : RIO.AX 26,4 % → 7,6 %, BHP
32,6 % → 41,0 % ; RIO.L 49,7 % → 43,3 %, Anglo American 17,3 % → 19,5 %. Rio
Tinto plc à Xetra (RIO1.DE) est corrigée aussi, mais reste écartée comme
étrangère. Paris et Tokyo : aucune ligne corrigée.
