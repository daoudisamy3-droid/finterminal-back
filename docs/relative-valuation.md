# « Cher ou pas cher », sans aucune hypothèse — `/shareholder-returns`, `/valuation-bands`, `/relative-valuation`

**Périmètre livré** : rendement pour l'actionnaire et dilution par exercice ;
bandes historiques de P/E, P/FCF, EV/EBITDA et P/B avec la position courante
dans la distribution ; comparaison aux pairs et percentiles sectoriels SEC
`frames`. Trois routes, trois outils MCP. Un poste de plus dans `xbrl_facts`
(`share_issuance_proceeds`, **36 concepts**, cache `fundamentals_long`
v5 → **v6**). Trois nouvelles clés dans `CACHE_TTL`.
**Branche** : `feat/relative-valuation`. **Base** : `main` (827c58a).
**Rapport de mesures** : `docs/phase0/relative-valuation.md` (2026-09-18).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. La frontière, et elle est la même que celle de `/quality`

**Aucune prime de risque, aucun taux d'actualisation, aucune prévision.** Tout
ce qui est servi ici est un rapport entre deux chiffres publiés — un montant
XBRL déposé à la SEC et une clôture boursière datée. C'est exactement la ligne
que `docs/quality-scores.md` trace en refusant un WACC : *la prime de risque
est une hypothèse, pas une mesure.*

Conséquence directe sur le vocabulaire : on sert une **coordonnée**, jamais un
verdict. Un P/E au 94ᵉ percentile de son propre historique est au 94ᵉ
percentile de son propre historique, rien de plus. Aucun mot de jugement
(« surévalué », « bon marché », « achat ») n'entre dans le payload, et un test
le verrouille — même doctrine que le vocabulaire descriptif des scores de
qualité.

**Aucune série n'est recalculée.** Les trois blocs lisent le payload de
`EDGARService.get_fundamentals_long` : même gate de couverture (regex US avant
tout réseau, taxonomie après le fetch), même devise de présentation, mêmes
déduplications, même null honnête. Un correctif de `xbrl_facts` profite aux
trois sans qu'on y touche — et c'est aussi pourquoi le cache `fundamentals_long`
a dû passer en `v6`.

**Le vocabulaire de statut, la capitalisation et la dette courante sont
IMPORTÉS de `quality_scores`, jamais recopiés.** `COMPUTED` / `PARTIAL` /
`MISSING_INPUTS` / `UNDEFINED` / `NOT_APPLICABLE` ont ici exactement le même
sens qu'ailleurs, `resolve_current_debt` tranche la dette courante de la même
façon (le total s'il existe, sinon la composante publiée **seule**, jamais une
somme), et `_split_factor` est le même. Deux implémentations de la même
capitalisation divergeraient sur le plan de splits sans qu'aucun test ne casse.

---

## 1. Le nombre d'actions — deux concepts, deux emplois, et le payload le dit

C'est l'arbitrage structurant, parce que tout le bloc 2 en dépend. Quatre
candidats existent ; deux sont servis, chacun pour ce qu'il mesure.

| emploi | concept servi | pourquoi |
|---|---|---|
| **dilution / relution** | `shares_outstanding_diluted` | c'est le dénominateur du BPA, donc la grandeur qui dilue l'actionnaire |
| **capitalisation** | `shares_outstanding_end` | les actions réellement en circulation à la clôture, la base de l'Altman Z d'origine |

**La mesure qui a forcé un repli : 25 des 50 émetteurs du panel ne taguent
AUCUN `CommonStockSharesOutstanding` non dimensionnel**, dont dix grandes
capitalisations américaines ordinaires — KO, JNJ, PG, CVX, PEP, MRK, ABBV, T,
VZ, MCD. Ce sont les mêmes que `quality-scores.md` nomme comme privées de
l'Altman Z. Le trou n'est pas nouveau ; son **coût** l'est : un émetteur sans
Altman garde huit autres scores, un émetteur sans capitalisation n'a **aucun**
multiple. Refuser le P/E de Coca-Cola n'aurait rien rendu de plus vrai.

**Règle retenue** : la capitalisation utilise `shares_outstanding_end`, **sauf
quand il couvre moins de la moitié** des exercices couverts par la moyenne
diluée — auquel cas elle retombe sur la moyenne diluée. Le seuil n'est pas un
confort : Walmart tague 4 exercices contre 19, et des quartiles sur 4 points
décrivent une autre période que les séries affichées à côté. Sur les 30
émetteurs US du panel, il ne fait basculer que **WMT (4/19) et EOG (6/19)** ;
AAPL (18/19), LMT (14/18) et NEE (16/19) restent sur exactement la même base
que l'Altman Z de `/quality`.

**Et quand le dernier exercice a été retiré** parce que l'émetteur y dépose ses
actions émises (Boeing, Disney : 30 émetteurs, D160,
`docs/phase0/actions-emises.md`), même repli, raison
`period_end_share_count_is_issued_shares`.

**Et quand la série de clôture s'est arrêtée** avant le dernier exercice (`BSX` :
2019), même repli, raison
`period_end_share_count_stopped_and_diluted_count_confirmed`, **à deux
conditions** : la page de garde du dernier rapport annuel est à 10 % de la
moyenne diluée, et au moins 90 % des exercices communs (trois au minimum)
concordent à 10 %. Sinon la capitalisation reste `null`
(`docs/phase0/actions-cloture-arretees-passe.md`, D166).

**La capitalisation de la cotation est servie à côté de la nôtre** (D163,
`docs/phase0/ecart-capitalisation.md`) : `current.market_cap_check` et
`peers.market_cap_checks`, avec leur rapport au même cours. `EG` sort à 2,0,
`NAVN` à 0,37. Sans alerte : sur 596 titres, aucun des quatre seuils essayés n'est
fondé neuf fois sur dix. Le nombre d'actions de la cotation n'est jamais repris.

**La base est SERVIE, toujours** : `market_value_share_basis` en tête de
payload, `shares_basis` dans chaque bloc de capitalisation. L'écart entre les
deux est celui des rachats de l'exercice — 1,57 % sur AAPL FY2025, 0,16 % sur
KO. Ce n'est pas la même grandeur, d'où le nom plutôt que la substitution
silencieuse. C'est la nuance que la doctrine « null honnête plutôt que chiffre
voisin » laisse ouverte : un chiffre voisin **nommé** n'est plus un chiffre
voisin, c'est une seconde mesure.

**La page de garde `dei` reste écartée**, pour la raison déjà écrite dans
`quality-scores.md` : son nombre est daté du DÉPÔT et non de la clôture, donc
il ne se marie avec aucun des deux prix qu'on sait dater.

**Le choix se fait UNE FOIS par émetteur, jamais année par année.** Une bande
de multiples dont la base d'actions change en cours de route montrerait une
marche qui n'existe pas. Même règle pour le repli de la dilution sur la moyenne
de base : au niveau de la série entière, sinon une « relution » apparaîtrait
l'année du changement de base, la moyenne diluée dépassant toujours la base.

### Le piège des splits, rencontré une troisième fois

Dès qu'un nombre d'actions daté rencontre un prix rétro-ajusté, le produit est
faux du ratio de split. La clôture yfinance (`auto_adjust=False`) est ajustée
des splits **jusqu'à aujourd'hui** ; le nombre d'actions est dans la base de
son **dépôt**. Le prix est donc remis dans la base du dépôt —
`prix = clôture × Π(splits postérieurs au dépôt)` — et `split_factor_since_filing`
est servi. C'est le même mécanisme que l'Altman Z et que le module portefeuille,
et il n'est **pas réécrit** : `capitalisation` généralise
`quality_scores.market_value_of_equity` sur deux axes (le concept d'actions, la
date du cours) et un test vérifie qu'elle rend **le même flottant au bit près**
sur le cas commun. Sans ce test, `/quality` et `/valuation-bands` pourraient
servir deux capitalisations différentes pour la même société le même jour.

---

## 2. Les devises — on refuse et on le dit, on ne convertit jamais

Un multiple croise un **prix** (devise de cotation) et un **montant** (devise
de présentation). Quand les deux diffèrent, il faudrait un taux par exercice
qu'aucun chiffre publié ne donne, et **un montant converti ressemble trait pour
trait à un montant publié** — la règle est déjà dans
`docs/xbrl-ifrs-concepts.md`.

**Deux gates, et la seconde mord plus fort que la première.** Mesuré sur 50
émetteurs :

| cas | émetteurs | multiples |
|---|---|---|
| déposant 10-K, devise de cotation = devise de présentation | **30** | servis |
| déposant 20-F/40-F, devise **concordante** | **10** | refusés, `foreign_private_issuer_adr_ratio_unknown` |
| déposant 20-F/40-F, devise **divergente** | **10** | refusés, même raison |

Les dix à devise divergente sont TM (JPY), SNY, UL, ASML, SAP, VOD, ING, E
(EUR), BTI (GBP), MUFG (JPY) — **20 % du panel**, tous cotés en USD.

Les dix à devise **concordante et pourtant refusés** sont RIO, BHP, SHEL, BP,
AZN, NVS, DEO, TTE, EQNR, HSBC : tous publient et cotent en USD. **C'est cette
ligne-là qui tranche la question posée au cadrage.** Servir le multiple « quand
les deux devises concordent » ne suffit pas : chez un déposant privé étranger,
les actions des companyfacts sont des actions **ordinaires** et le prix est
celui d'un **ADR**, dont le ratio n'est nulle part dans les données (un ADR de
BP vaut six actions). Le refus de l'ADR est donc testé **avant** celui de la
devise, et il englobe les vingt.

Bilan : **30 émetteurs sur 50 ont des multiples, 20 n'en ont aucun**, et
`price_basis` porte toujours les deux devises, la forme du rapport annuel et la
raison machine-lisible.

Le cas `RIO.L` (cote en GBp, publie en USD) évoqué au cadrage **ne se présente
jamais** : la regex `is_us_ticker` écarte `RIO.L` avant tout réseau. C'est
`RIO`, l'ADR new-yorkais, qui arrive — et il est refusé pour l'ADR.

**Ce qui reste servi malgré le refus, et c'est délibéré** : le taux de
distribution, la couverture du dividende par le flux libre, les dividendes et
rachats en valeur absolue et la variation du nombre d'actions ne demandent
aucun prix. RIO les reçoit tous. Séparer les gardes plutôt qu'un refus global
est ce qui fait qu'un déposant étranger n'est pas une page vide.

---

## 3. Jamais un ratio sur base négative

Même règle que le ROE sur fonds propres négatifs : un P/E sur une perte, un
P/B sur des fonds propres négatifs, un EV/EBITDA sur un EBITDA négatif ou un
taux de distribution sur une perte ne sont pas « très bas », **ils n'existent
pas**. `null`, statut `undefined`, raison nommée :

| bloc | garde | raison servie |
|---|---|---|
| P/E | résultat net ≤ 0 | `non_positive_earnings` |
| P/FCF | flux libre ≤ 0 | `non_positive_free_cash_flow` |
| P/B | fonds propres ≤ 0 | `non_positive_equity` |
| EV/EBITDA | EBITDA ≤ 0 | `non_positive_ebitda` |
| EV/EBITDA | valeur d'entreprise ≤ 0 | `non_positive_enterprise_value` |
| taux de distribution | résultat net ≤ 0 | `non_positive_net_income` |
| couverture du dividende | dividende ≤ 0 | `no_dividend_paid` |
| les trois rendements | capitalisation ≤ 0 | `non_positive_market_value` |

**La BASE est ce qui garde, pas le numérateur.** Un flux de trésorerie libre
négatif donne une couverture de −0,3×, qui est une information et qui est
servie ; c'est le dividende nul qui rend le quotient inexistant. Et le flux
libre reste servi (`free_cash_flow`) même quand le quotient ne l'est pas : il
est connu.

**L'absence de capitalisation et la base négative sont deux refus distincts, et
le second ne doit jamais masquer le premier.** C'était le défaut de la première
version : sans cours, tous les multiples sortaient avec la raison de leur base,
et un P/E nul se lisait « JPMorgan perd de l'argent » alors que la seule chose
manquante était un prix. Un test le verrouille.

---

## 4. Bloc 1 — `/ticker/{symbol}/shareholder-returns`

Un bloc par exercice, du plus récent au plus ancien, dans la devise de
présentation :

- `dividends_paid`, `share_repurchases_gross`, `share_issuance_proceeds` ;
- `net_buybacks` = `{value, basis}` ;
- `cash_returned_to_shareholders` = dividendes + rachats nets ;
- `market_value_of_equity` (avec prix, date, facteur de split, base d'actions) ;
- `shareholder_yield`, `dividend_yield`, `buyback_yield` ;
- `payout_ratio`, `fcf_dividend_coverage` (avec `free_cash_flow`) ;
- `shares` = `{concept, value, previous, change_pct, direction}`.

### Le rachat « net » ne l'est pas toujours, et `basis` le dit

`ProceedsFromIssuanceOfCommonStock` (us-gaap) et `ProceedsFromIssuingShares`
(ifrs-full) entrent dans `CONCEPTS`. Couverture mesurée : **19 / 50 (38 %)**.
Quand le tag existe, `net_buybacks.basis` vaut `repurchases_minus_issuance_proceeds` ;
sinon `gross_repurchases_only`, et le rendement actionnaire est alors
**surestimé**. Absence de tag ≠ émission nulle.

**Trois voisins écartés, chacun sur une mesure** :

- `ProceedsFromStockOptionsExercised` (**17/50, plus répandu que le total**) est
  une composante — les seules levées d'options. Même famille que
  `CommercialPaper` sous la dette courante : le plus répandu n'est pas le bon.
- `StockIssuedDuringPeriodValueNewIssues` (11/50) n'est pas un flux de
  trésorerie mais une valeur de l'état de variation des capitaux propres : une
  action remise en paiement d'une acquisition y figure pour sa valeur et
  n'encaisse rien. **Deux bases de mesure.**
- `…NetOfIssuanceCosts` : net des frais, pas la même grandeur que le brut.

Le concept ajouté fait passer `CONCEPTS` de 35 à **36** et
`_FUNDAMENTALS_LONG_CACHE_VERSION` de **v5 à v6**. Le bump est obligatoire :
sans lui, tout ticker déjà chaud aurait servi pendant 7 jours un rachat net
égal au rachat brut — plausible, plus grand que le vrai, et rien pour le dire.

---

## 5. Bloc 2 — `/ticker/{symbol}/valuation-bands`

Quatre multiples par exercice, puis leur distribution :

| multiple | formule |
|---|---|
| `pe` | capitalisation / résultat net (part du groupe) |
| `pfcf` | capitalisation / (flux d'exploitation − capex) |
| `pb` | capitalisation / fonds propres |
| `ev_ebitda` | (capitalisation + dette financière − trésorerie) / (résultat opérationnel + D&A) |

La dette financière de la valeur d'entreprise passe par
`quality_scores.resolve_current_debt` : le total s'il existe, sinon la
composante publiée **seule**, jamais une somme — les trois concepts de dette
courante se recouvrent chez 22,5 % des émetteurs qui les portent. Un émetteur
sans aucun tag de dette courante n'a pas une dette courante nulle ; la valeur
d'entreprise est alors calculée sur la seule dette long terme et
`current_debt_basis` le dit.

### Le point courant, et pourquoi il n'est pas une prévision

`current` = les fondamentaux du **dernier exercice publié** au **dernier cours
connu**. On ne projette rien : on reprend le dernier chiffre déposé. `as_of`
donne la date du cours.

`history` = un point par exercice, à la clôture la plus proche de la fin
d'exercice (tolérance 7 jours, la même constante que l'Altman Z).

**Depuis D228, un second point au même cours : les douze derniers mois.**
`current` reste assis sur l'exercice clos (`current_basis`), et `bands.*.ttm`
divise la même capitalisation par les flux des douze derniers mois DÉPOSÉS :
exercice + cumul de l'année en cours − même cumul un an plus tôt. Chacun porte
son percentile (`current_percentile`, `ttm_percentile`). `GOOGL` au 2026-12-18 :
percentile 50 sur l'exercice, 0 sur douze mois. La fenêtre est prouvée ou refusée
avec sa raison (`ttm_reason`) ; le P/B n'a pas de flux, donc pas de douze mois.
Dette et trésorerie restent celles du dernier exercice (`balance_sheet_year`).
Les éléments exceptionnels ne sont retirés d'aucun des deux. Règle et mesure :
`docs/phase0/multiple-douze-mois.md`, `app/services/xbrl_ttm.py`.

**Depuis D228-3, `earnings_check` dit si le bénéfice du P/E dépasse le résultat
d'exploitation**, sur l'exercice, sur douze mois, et dans `peers.ttm.earnings_checks`
pour la cible et chaque pair. C'est une identité comptable, sans seuil : aucun seuil
publié n'a pu être lu. Le multiple n'est jamais corrigé. `null` (banques, assureurs :
pas de résultat d'exploitation) porte sa raison et ne vaut pas « rien à signaler ».
Mesure : `docs/phase0/benefice-hors-exploitation.md`.

### Le percentile — définition SERVIE, parce qu'il en existe plusieurs

`current_percentile` = **part des clôtures d'exercice dont le multiple est
inférieur ou égal au multiple courant**, en pourcentage. La distribution
n'inclut PAS le point courant : il est calculé au dernier cours, elle est faite
de clôtures d'exercice.

Les quartiles sont interpolés linéairement sur `n−1` — la définition de
`numpy.percentile`, **pas** celle de `statistics.quantiles` qui interpole sur
`n+1` et décale les quartiles sur de petits échantillons, c'est-à-dire
exactement notre cas (dix à vingt points). Écrit dans le module plutôt
qu'importé : `relative_valuation` reste stdlib pur.

`distribution.n` dit sur combien d'exercices la bande est faite, et
`long_history` si elle en compte au moins dix. **La profondeur n'est pas la
même d'un multiple à l'autre** : sur AAPL, P/E et P/B ont 18 points, EV/EBITDA
en a 14, faute de résultat opérationnel ou d'amortissements tagués sur les
premières années. Servir `n` évite de lire un quartile de 14 points comme un
quartile de 20.

### `years` coupe l'historique, jamais la distribution

Un « percentile sur 10 ans » qui change de sens avec un paramètre d'affichage
serait le pire des deux mondes. `years` borne `history` ; `bands` reste calculé
sur l'histoire complète.

---

## 6. Bloc 3 — `/ticker/{symbol}/relative-valuation`

Deux blocs indépendants, chacun avec son `status`.

### 6.1 Pairs — `/peers` est APPELÉE, pas réimplémentée

La route appelle la fonction `get_peers` existante. Une seconde requête locale
divergerait de la première sans qu'aucun test ne casse — c'est la leçon des
chaînes de sources d'`earnings_routes`. Chaque pair reçoit ses quatre multiples
courants par exactement le même code que la cible : un pair dont la devise
diverge ou qui dépose un 20-F rend quatre `null` et n'entre dans aucune
médiane.

**Un multiple dont moins de trois pairs sont calculables n'est pas servi** :
une « médiane » de deux points est une moyenne déguisée. La médiane est celle
des pairs **seuls** — la cible n'y entre pas, sinon elle tirerait sa propre
référence vers elle.

**La limite nommée ici a été CORRIGÉE le 2026-09-19, dans `/peers`.** La
version de ce document disait : « `/peers` est une découverte par industrie et
pays, pas une sélection par taille. Sur AAPL […] la liste retombe sur des
micro-capitalisations (`AMOT, ATER, BCHT, BKSY…`), d'où un P/B servi en prime de
+3 306 % […] Corriger la sélection touche `/peers` et `universe` — autre
chantier. » C'est ce chantier-là : les pairs sont classés par proximité de
capitalisation en MONTANT et bornés à un ordre de grandeur. Décision et mesures :
**`docs/peers-taille.md`** et `docs/phase0/peers-taille.md`.

Trois conséquences pour ce bloc, aucune formule touchée :

- `peers.selection` est SERVI (critère, effectif avant et après filtrage,
  candidats écartés faute de capitalisation connue). Il est **recopié** depuis
  `/peers`, jamais recalculé — même raison qui fait appeler la route plutôt que
  réécrire sa requête ;
- `PEERS_CACHE_VERSION` passe **`v1` → `v2`** : la liste change, donc les
  médianes et les primes changent (AAPL, P/B mesuré : **+3 769,7 % → +702,9 %**
  face à ses comparables de taille, puis `null` quand la bande est vide) ;
- **rien n'est écrêté.** La règle « moins de trois pairs calculables ⇒ pas de
  médiane » fait le reste : sur les sujets sans candidat dans la bande (3,5 %
  des 3 293 mesurés, dont AAPL, AMZN, TSLA), la prime sort `null` avec sa
  raison. Un `null` nommé plutôt qu'un nombre bâti sur des émetteurs 100 000
  fois plus petits.

**Depuis D228-2, une seconde comparaison sur douze mois, dans `peers.ttm`.** La cible
et chaque pair y sont sur les douze derniers mois déposés ; `peers.multiples` reste sur
le dernier exercice clos (`multiples_basis`). Les deux bases ne se mélangent jamais : un
pair sans fenêtre prouvée sort de la médiane et `peers_left_out` dit pourquoi. `EOG` :
prime d'EV/EBITDA de +25,0 % sur l'exercice, +1,1 % sur douze mois. Pas de P/B, qui n'a
pas de flux. Mesures : `docs/phase0/pairs-douze-mois.md`.

### 6.2 Secteur — trois métriques SANS PRIX, et c'est `frames` qui l'impose

L'API SEC `frames` rend un concept XBRL pour toutes les sociétés d'une période.
Trois mesures ont dessiné le bloc :

1. **`frames` ne porte AUCUN cours.** Un percentile sectoriel de P/E
   demanderait une capitalisation pour ~6 000 sociétés. Les percentiles servis
   sont donc ceux des trois métriques sans prix : taux de distribution,
   couverture du dividende par le flux libre, variation du nombre d'actions.
2. **`frames` ne connaît QUE `us-gaap`.** `ifrs-full/Assets` rend **404** en
   USD, EUR, GBP et JPY, et `ifrs-full/ProfitLoss` aussi. Un émetteur
   `ifrs-full` sort en `not_applicable` avec
   `sector_frames_cover_us_gaap_only`. Ce n'est pas un trou de couverture,
   c'est l'absence de la taxonomie dans l'index.
3. **`frames` ne porte pas de code SIC.** Le secteur vient de `universe`, par
   CIK → ticker (`company_tickers.json`, déjà caché pour le mapping CIK, donc
   zéro appel de plus). Rattachement mesuré : **4 874 des 6 265 CIK (77,8 %)**.

**Coalescer les chaînes, ou compter sur un dixième du secteur.**
`PaymentsOfDividends` seul ne couvre que **944** sociétés sur CY2024 : la
majorité tague `PaymentsOfDividendsCommonStock`. Les cadres sont donc tirés
chaîne par chaîne depuis `xbrl_facts.CONCEPTS` et coalescés dans le **même
ordre de priorité sémantique** (le premier tag qui couvre un CIK gagne). Effet
mesuré sur CY2025 : le taux de distribution de l'Information Technology passe
de 58 à **116** sociétés, celui des Consumer Staples de 30 à **68**.

**Seuil : 20 sociétés** minimum pour servir un percentile, sinon `null` +
`fewer_than_twenty_sector_issuers`. Et `issuers_in_frames` + `n` par métrique
sont **servis** : un cadre annuel se remplit pendant un an (CY2025 comptait
5 655 sociétés contre 6 056 pour CY2024 au 2026-09-18), et un percentile sur un
cadre encore creux doit se voir.

---

## 7. Caches — trois clés, trois TTL, trois raisons

| payload | constante | clé | TTL |
|---|---|---|---|
| blocs 1 + 2 | `RELATIVE_VALUATION_CACHE_VERSION` (`relative_value.py`) — `v1` | `relative_valuation:{SYMBOLE}:V1` | `relative_valuation` **24 h** |
| pairs | `PEERS_CACHE_VERSION` — **`v2`** (bump du 2026-09-19 : sélection par taille) | `relative_valuation_peers:{SYMBOLE}:V2` | `relative_valuation_peers` **24 h** |
| distributions sectorielles | `SECTOR_FRAMES_CACHE_VERSION` (`sec_frames.py`) — `v1` | `sector_frames:V1:{année}` — **sans symbole** | `sector_frames` **7 j** |

- **Blocs 1 et 2 partagent UNE entrée** : ils lisent exactement les mêmes
  entrées (fondamentaux + série de clôtures + splits), et deux entrées auraient
  payé deux fois la série `period="max"`. Les deux routes découpent le payload
  caché ; `years` coupe **à la sortie**, comme `/quality`, pour ne pas
  multiplier les clés.
- **24 h et pas 7 jours**, pour la raison de `/quality` — *deux caches qui se
  superposent MULTIPLIENT leurs retards*, et celui-ci se pose sur les 7 jours de
  `fundamentals_long`. Elle est même plus forte ici : le payload porte un
  **cours**, et un « percentile courant » calculé sur une clôture d'il y a une
  semaine répondrait à « cher la semaine dernière ». `price_date` et
  `computed_at` rendent la fraîcheur lisible.
- **Dix minutes, pas 24 h, quand un prix a manqué** (D136, 2026-12-07) : panne ou
  historique amputé par une division. Le plan de splits se lit dans la même
  réponse que les clôtures. Mesures : `docs/phase0/prix-manquant-cache.md`.
- **7 jours pour les cadres sectoriels**, et le TTL se cale comme partout sur la
  fréquence de **changement** : un cadre annuel ne bouge que quand de nouveaux
  10-K arrivent, et un quartile calculé sur 200 à 700 sociétés ne se déplace pas
  d'une poignée de dépôts. Le coût évité est concret : 12 requêtes SEC, ~8 Mo
  et 1,6 s à froid.
- **Le cadre BRUT n'entre jamais dans Redis.** `EDGARService._get` reçoit un
  `skip_cache=True` qui n'existe que pour ça : jusqu'à 1 Mo par cadre, douze par
  exercice, alors que la distribution réduite qu'on en tire pèse **120,2 Ko**.
  Le budget de débit, lui, s'applique comme partout — **tout appel SEC passe par
  `SEC_LIMITER` et le User-Agent**, sans exception de commodité. Un test
  verrouille le `skip_cache`.
- La clé sectorielle **ne porte aucun symbole** : un cadre sert tous les
  émetteurs de tous les secteurs.

---

## 8. Routes, gate et enveloppe

Trois routes, toutes dans `app/routes/ticker.py`, toutes précédées de
`_require_us_coverage` : elles ne lisent rien d'autre que le payload de
`/fundamentals/long`, donc hériter de sa gate est la seule façon de ne pas
avoir deux réponses différentes pour la même couverture. Non-US → **404
`out_of_coverage`**, corps plat, comme `/quality`.

Elles n'utilisent **pas** `_route` / `try_sources` : leur source est unique
(EDGAR + yfinance), il n'y a aucune chaîne de repli à arbitrer, et
`app/routing.py` n'a pas à porter une famille qui n'a qu'une source. Même choix
que `/risk-metrics` et `/short-interest`. L'enveloppe
`{source, data, symbol, family}` est posée à la main, comme eux.

`/relative-valuation` prend en plus une session DB (`universe`) : un symbole
absent de l'univers ne fait pas tomber la réponse, `peers` sort simplement sans
pair.

---

## 9. Outils MCP — trois, descriptions écrites à la main

`ticker_shareholder_returns`, `ticker_valuation_bands`,
`ticker_relative_valuation` (`app/mcp_tools_ticker.py`). Les descriptions sont
des **garanties**, pas de la documentation, et portent les avertissements que
le MCP ne peut pas résoudre sans inférer :

- **US et `us-gaap`/`ifrs-full` seulement** → 404 `out_of_coverage` ; les trois
  entrent dans `US_ONLY_TOOLS` ;
- **devises** : montants dans la devise de présentation, jamais convertis ;
  refus nommé quand cotation et publication divergent ; refus ADR pour les
  déposants 20-F/40-F **même à devise concordante** ;
- **ce qui est `null` et pourquoi** : lire `status` avant `value`, `undefined`
  = garde de signe, `missing_inputs` nomme les postes absents ;
- **`net_buybacks.basis`** : le rachat « net » vaut le rachat brut chez 31
  émetteurs sur 50 ;
- **`frames` est us-gaap seulement**, ne porte ni cours ni secteur, et son `n`
  doit être lu avant son percentile ;
- **les pairs sont une découverte, pas une sélection par taille** — lire
  `peers_used` avant la prime.

`years` est passé en `narrow_with` sur les deux premières. Compteur d'outils :
59 → **62** (1 + 32 + 29), épinglé dans les quatre fichiers de test habituels.
**Ce compteur est vrai à la date de ce document et faux dès qu'une autre
branche merge** : le relire par `grep -c "@server.tool()"`, jamais le recopier.

---

## 10. Tests — hors réseau, fixtures réelles, valeurs recalculées à la main

`tests/test_relative_valuation.py`, **45 tests**, aucun réseau. Fixtures
réutilisées telles quelles : `tests/fixtures/quality/{AAPL,CAT,JPM}.json`
(companyfacts réduits), `tests/fixtures/quality/market.json` (clôtures et
splits yfinance réels) et `tests/fixtures/xbrl/RIO.json` pour le cas non-US.

Trois émetteurs sont recalculés **à la main** depuis les montants des dépôts
recopiés en clair dans le fichier, dont un non-US :

- **AAPL FY2025** (10-K du 2025-10-31) — rendement actionnaire, rendements
  dividende et rachat, taux de distribution, couverture, dilution sur la
  moyenne diluée, les quatre multiples, quartiles et percentile ;
- **CAT FY2025** (10-K du 2026-02-13) — rendement actionnaire, taux de
  distribution, couverture ;
- **RIO FY2025** (20-F, IFRS, USD) — taux de distribution, couverture,
  dilution, **et l'absence de tout multiple avec la raison ADR**.

Deux tests d'invariant qui valent plus que leurs valeurs :

- `test_the_capitalisation_matches_quality_bit_for_bit` — `capitalisation` et
  `quality_scores.market_value_of_equity` rendent le **même `repr` de float**
  sur le cas commun. C'est ce qui garantit qu'il n'y a qu'une capitalisation
  dans le dépôt.
- `test_a_missing_market_value_never_reads_as_a_negative_base` — l'absence de
  cours ne se lit jamais comme un résultat négatif.

---

## 11. Points ouverts

1. **`XOM` ne sert plus aucune série** — le ticker résout vers le CIK 2115436,
   une entité dont les companyfacts ne portent que `ffd`, `dei` et 94 tags
   `us-gaap`. Le défaut est **en amont** (il touche `/fundamentals/long` et
   `/quality` aussi) et n'est pas corrigé ici, seulement nommé.
2. ~~**La sélection des pairs ignore la taille.**~~ **Corrigé le 2026-09-19**
   dans `/peers` (`docs/peers-taille.md`). Ce qui reste ouvert est plus étroit :
   l'industrie FinanceDatabase est le seul axe de comparabilité, et elle mêle
   des modèles économiques différents — les dix pairs de taille d'EOG (E&P) sont
   majoritairement des midstream (`KMI`, `EPD`, `WMB`, `TRGP`, `OKE`), dont les
   multiples sont structurellement plus élevés. Mesuré, pas corrigé : couper par
   code SIC demanderait de mesurer d'abord ce que ça retire.
3. **Aucun percentile sectoriel de multiple.** Mesuré comme hors budget
   (~6 000 séries de prix), pas comme inutile.
4. **Le `frames` d'un exercice en cours est incomplet** et le reste pendant un
   an. Servi avec son `n` ; aucun mécanisme ne re-déclenche le calcul quand le
   cadre se remplit avant l'expiration des 7 jours.
5. **La base d'actions peut différer de celle de `/quality`** sur WMT et EOG
   (repli sous le seuil de la moitié). Assumé et nommé
   (`market_value_share_basis`), mais deux endpoints servent alors deux
   capitalisations différentes pour la même société.

## 12. Les trois routes rendaient 500, et pendant des semaines

Mesuré en production le 2026-09-19 sur `OZK`, `SJT` et `IBN` : les trois routes
de ce document rendaient **HTTP 500 `Internal Server Error`**, corps en texte
brut de 21 octets, pendant que les quatre autres familles adossées au MÊME
payload (`/fundamentals/long`, `/quality`, `/cost-of-capital`, `/dcf`)
rendaient un 404 propre. Le défaut portait sur les **1 251 tickers à regex US
dont le CIK est absent de l'archive bulk** (mesure :
`docs/phase0/tickers-sans-donnee.md`).

**La cause est structurelle et non locale.** Ces trois routes appellent
`relative_value` directement, sans passer par `_route` — qui était le SEUL
endroit où `TickerNotFoundError` était traduite en réponse HTTP. L'exception
remontait donc nue jusqu'à Starlette. Deux règles du dépôt tombaient d'un coup :
« jamais de 500 » et « corps plat ».

### Deux handlers GLOBAUX, et aucun contrat nouveau

`app/main.py` porte désormais `ticker_not_found_handler` (404) et
`source_unavailable_handler` (503), à côté de ceux d'`OutOfCoverageError` et
d'`EntityWithoutXBRLFactsError`.

Ils **reproduisent au caractère près** ce que `_route` sert déjà : `detail` nu,
**aucun champ `error`**. C'est le contrat documenté de « introuvable chez toutes
les sources », et c'est ce qui le distingue des deux autres causes de 404, qui
portent une étiquette. Ajouter une étiquette ici aurait fait répondre deux
routes différemment sur le même ticker — le défaut qu'on corrige, pas son
remède.

Global plutôt que trois `try/except` : une route future qui appellerait un
service sans passer par `_route` est couverte sans que personne y pense.
`_route` continue de lever sa propre `HTTPException`, donc **les familles
routées ne changent pas d'un octet**, et un test le vérifie.

### Deux pièges rencontrés en écrivant les tests

1. **`TestClient` relève l'exception au lieu de rendre la réponse**, sauf avec
   `raise_server_exceptions=False`. Sans ce drapeau, le test passe en croyant
   vérifier un statut qu'il n'a jamais lu.
2. **Un 500 de fixture ressemble trait pour trait au 500 de production.**
   `/relative-valuation` interroge la base AVANT d'appeler le service : une
   première version des tests passait `None` comme session, et les trois cas de
   cette route sortaient en 500 — on aurait pu conclure que le handler ne
   marchait pas sur elle, alors qu'il n'était jamais atteint. Chaque méthode de
   la fausse session a été ajoutée parce qu'un appel réel l'exigeait, jamais par
   précaution : une session qui répond à tout masque le jour où la route change
   de question.

### Ce qui reste

`/filings` sert 164 Ko pour `IBN`, 129 Ko pour `SJT` et 106 Ko pour `CNTHP`
pendant que `/fundamentals/long` répond « ticker introuvable » sur les mêmes
symboles. Les deux réponses sont exactes — l'index `submissions` existe, les
faits XBRL non — mais la contradiction n'est nommée nulle part. C'est un sujet
d'étiquetage, instruit dans `docs/phase0/tickers-sans-donnee.md`.
