# Couverture hors US — ce qui s'ouvre, ce qui reste fermé, et pourquoi

**Périmètre livré** : `/fundamentals/long` et `/quality` répondent sur toute
cotation que yfinance couvre, US comme hors US ; un normalizer pur
(`app/services/yf_fundamentals.py`) rend la forme exacte du chemin XBRL ; les
cinq familles de valorisation restent fermées et **changent de justification** ;
`/screener` nomme l'univers réel de ses bornes financières. Aucun outil MCP
ajouté, deux descriptions réécrites, deux sorties de `US_ONLY_TOOLS`.
**Branche** : `feat/non-us-coverage`. **Base** : `main` (483b295).
**Rapport de mesures** : `docs/phase0/non-us-coverage.md` (2026-09-18).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision.

---

## 0. Ce que la mesure a corrigé dans le cadrage

Le constat de départ était : « le terminal est massivement américain, un
investisseur qui cherche en Europe ou en Asie n'a presque rien ». La mesure
famille par famille (48 cotations, 33 familles) dit autre chose, et c'est elle
qui a décidé du chantier :

**Quinze familles sur trente-trois répondent déjà parfaitement hors US** — prix,
cotation, profil, fondamentaux courts, ratios, les cinq familles d'analystes,
dividendes, volatilité, mesures de risque, statut halal. Le terminal n'est pas
vide hors US. Il l'est sur la **profondeur fondamentale** et sur la
**valorisation** : exactement ce qui sert à décider.

**Et les quatorze familles derrière la gate n'y sont pas pour la même raison.**
C'est la ligne de partage que ce chantier avait à tracer, et elle est
mesurable — pas supposée :

| motif | n | familles |
|---|---|---|
| **héritage** — la source était la SEC, une autre existe | 2 | `fundamentals/long`, `quality` |
| **profondeur** — la source de repli sert 4 à 5 exercices | 5 | `shareholder-returns`, `valuation-bands`, `relative-valuation`, `cost-of-capital`, `dcf` |
| **source** — la donnée n'existe nulle part ailleurs | 7 | `filings`, `filings/search`, `filing-alerts`, `holders`, `insiders`, `ownership-filings`, `governance` |
| **source** — FINRA, autre régulateur | 1 | `short-interest` |

Les deux premières lignes s'ouvrent ou changent de motif. Les huit dernières
restent fermées, définitivement.

---

## 1. Ce qui s'ouvre — `/fundamentals/long` et `/quality`

### 1.1 La mesure qui l'autorise

Sur les 31 cotations locales du panel (Europe, Royaume-Uni, Japon, Canada,
Asie, Afrique du Sud, Brésil), yfinance sert :

- les **trois états annuels** sur **31/31** ;
- la **devise de publication** (`financialCurrency`) sur **31/31** ;
- **4 à 5 exercices** — 4 chez huit émetteurs, 5 chez vingt-trois ;
- `ttm_income_stmt` sur 31/31, `ttm_cashflow` sur 29/31.

Après ouverture, `/fundamentals/long` sert **26 à 35 concepts sur 37**, médiane
32, et `/quality` calcule **huit familles de scores sur neuf**. Les trois seuls
bilans non classés du panel sont trois banques (HSBA.L, 8306.T, RY.TO), et
elles reçoivent exactement ce qu'une banque américaine reçoit : le seul DuPont
3 facteurs.

**Le vocabulaire de Yahoo est standardisé, et c'est ce qui rend le mapping
honnête** : vingt lignes du compte de résultat, seize du bilan et neuf du
tableau de flux sont présentes sur **48/48** cotations mesurées, là où XBRL
demande une chaîne de tags par concept et un arbitrage par émetteur. Le
`Total Liabilities Net Minority Interest` à 48/48 est même un **gain net** sur
le chemin SEC, où le tag `Liabilities` manque chez EOG, KO et INTC — qui n'ont
donc ni Altman Z ni Z″.

### 1.2 Une seule forme, et c'est la moitié de la décision

`yf_fundamentals.build_fundamentals_long` rend **exactement** la forme
d'`xbrl_facts.extract_fundamentals` : les mêmes 37 clés de concepts, le même
`{unit, period_type, series}`, les mêmes clés par point, le même bloc
`coverage`. C'est la règle transverse du dépôt appliquée telle quelle —
*ajouter une source à une famille déjà normalisée = écrire son normalizer*.

Le bénéfice est immédiat et il est la raison du choix : **`/quality` n'a pas eu
à savoir d'où vient son payload.** Les neuf scores, les cinq statuts, les
gardes de signe, le vocabulaire descriptif, la doctrine `null ≠ 0` : rien n'a
été réécrit. Un test verrouille l'égalité des jeux de clés, et il tombera le
jour où un concept sera ajouté à `CONCEPTS` sans entrée dans `YF_LINES` — sans
lui, ce concept sortirait vide sans que personne l'ait décidé.

Quatre clés sont ajoutées au payload, et elles disent la provenance :
`source_kind: "yahoo_normalised_statements"`, `reporting_currency`,
`quote_currency`, `currency_basis`. Plus `taxonomy: "yfinance-normalised"` —
ni `us-gaap` ni `ifrs-full`, parce que prétendre le contraire ferait croire
qu'un tag est derrière chaque chiffre.

### 1.3 Trois pièges mesurés, et le premier est silencieux

**1. LE SIGNE.** Yahoo sert les sorties de trésorerie en **négatif** là où la
convention du dépôt est positive : `Capital Expenditure` −12 715 M$ chez AAPL,
`Cash Dividends Paid` −15 421, `Repurchase Of Capital Stock` −90 711. Les
consommateurs calculent `flux libre = flux d'exploitation − capex` : sans
retournement, le flux libre d'Apple sortirait à **124 197 M$** au lieu de
**98 767** — plausible, plus grand que le vrai, et rien pour le dire. Même
famille de défaut que le facteur 100 d'`Adj Close`. Le signe est porté **par
ligne** (`flip=True`), mesuré sur dix émetteurs, jamais par état : retourner
tout le tableau de flux mettrait le flux d'exploitation à l'envers.

**2. LA BASE DE SPLITS.** Yahoo **retraite** les nombres d'actions dans la base
du jour : il sert 24 640 M actions pour l'exercice NVDA clos le 2024-01-31,
quand le 10-K en déclarait 2 464 M — le 10:1 de juin 2024 a été appliqué
rétroactivement. C'est l'inverse du chemin XBRL, où le nombre d'actions est
dans la base de son dépôt et où le prix doit être remultiplié.

`quality_scores` lit désormais une base **déclarée** par le bloc de marché
(`share_basis`), au lieu de la deviner. La clé est **absente** du bloc construit
par `load_market`, donc le chemin XBRL est inchangé au bit près, et un test le
verrouille en lisant le source de la fonction. Ce que ça répare : le critère
« n'a pas émis d'actions » du Piotroski, qui compare deux exercices, sortait
refusé au motif `foreign_private_issuer_share_basis_unknown` — **une
justification fausse pour `ASML.AS`**, qui est la cotation d'Amsterdam d'un
émetteur néerlandais et non un certificat américain. Il est maintenant
`computed`, et `ASML.AS` rend un Piotroski **complet, 9 critères sur 9**.

**3. TROIS NOMBRES D'ACTIONS, QUI NE S'ACCORDENT PAS.** Sur Toyota au
2026-03-31 : `Share Issued` 15 794 987 460, `Treasury Shares Number`
2 761 602 986, `Ordinary Shares Number` **13 033 384 474**, et
`.info["sharesOutstanding"]` 11 841 833 660. Seul `Ordinary Shares Number`
entre dans `shares_outstanding_end` : substituer `Share Issued` gonflerait
toute capitalisation de **+21,2 %**. Recoupement contre le chemin SEC :
`/fundamentals/long` sert 13 048 930 000 pour l'exercice 2025 depuis
`ifrs-full/NumberOfSharesOutstanding`, et Yahoo 13 048 929 774 — les deux
sources se recoupent au millier près.

### 1.4 Quatre lignes de Yahoo écartées, chacune sur une mesure

- **`Free Cash Flow`** (48/48) — c'est un calcul de Yahoo, pas une ligne
  publiée. Le dépôt garde **une** définition du flux libre.
- **`Share Issued`** (48/48) — les actions émises, autodétention comprise
  (cf. ci-dessus). Deux grandeurs, pas un repli.
- **`Total Tax Payable`** (45/48) — plus large que l'impôt courant à payer.
  Seul `Income Tax Payable` (18/48) entre, et les trente autres sortent en
  `null` honnête : même arbitrage que le refus d'`InterestExpenseDebt`.
- **`Current Debt And Capital Lease Obligation`** (46/48) — agrège dette
  courante et loyers financiers. Seul `Current Debt` (44/48) entre.

Et **deux concepts restent systématiquement vides** : `long_term_debt_current`
et `short_term_borrowings`, les composantes de la dette courante que Yahoo ne
décompose pas. Le dépôt interdit de les reconstruire par soustraction — les
trois concepts se recouvrent chez 22,5 % des émetteurs qui les portent. Le
`coverage.notes` le dit en toutes lettres, pour que l'absence ne se lise pas
comme un oubli.

### 1.5 Ce que la source ne dit pas, et qui se voit

**Aucun `filed`, aucun `form`.** Yahoo ne date pas la publication et ne nomme
pas le document : chaque point porte `filed: null` et `form: null`. Trois
conséquences, toutes assumées :

1. un **retraitement** postérieur est invisible — là où le chemin XBRL le voit
   (Apple FY2009 : 5 704 M$ puis 8 235 M$, +44 %) ;
2. les deux déduplications d'`xbrl_facts` n'ont pas d'objet, puisque la source
   sert déjà une valeur par exercice ;
3. **l'Altman Z d'origine reste `null`**, avec la raison `sic_unavailable`. Sa
   population d'estimation de 1968 est définie par un code SIC, qui est une
   classification de la **SEC** : un émetteur sans dépôt n'en a pas, et le
   dépôt ne fabrique pas une population. Le Z″ (1995), lui, est servi — il ne
   lit aucun prix.

**Conséquence heureuse : `/quality` hors US ne fait AUCUN appel de prix.** Le
seul consommateur d'un cours dans cette famille est le Z d'origine, et il
échoue avant de le demander. Le bloc `market_data` sort donc en
`not_requested` avec la raison `altman_z_requires_a_sec_sic_code` — même
économie que le bilan non classé, qui faisait charger 46 ans de cours à JPM
pour rien. Un test vérifie qu'aucun accesseur de prix n'est appelé.

**Le dernier exercice peut être incomplet, et il n'est pas comblé.** Rio Tinto
2025 : chiffre d'affaires et capex servis, `Operating Cash Flow` **absent**. Le
trou reste un trou — même doctrine que les mercredis écartés de la liquidité
nette et les trous du short interest FINRA. Il coûte exactement les scores qui
lisent le flux.

**Le zéro d'un rachat est ambigu, et l'ambiguïté est nommée.**
`Repurchase Of Capital Stock` vaut exactement `0.0` chez RIO.L, 2330.TW et
VALE3.SA. Un émetteur qui ne rachète pas et une ligne non publiée y sont
indiscernables, là où XBRL rend l'un absent et l'autre à zéro. Le zéro est
relayé tel quel — c'est ce que la source dit — et `coverage.notes` le signale
plutôt que de trancher à notre place.

### 1.6 Le 404 qui reste, et il n'est pas celui de la gate

Une cotation dont la source ne sert **aucun** état sort en **404 « ticker
introuvable »**, sans champ `error`. Jamais un 200 portant 37 séries vides :
cela se lirait « société sans données » là où la vérité est « symbole inconnu
de la source ». C'est la troisième cause de 404 du dépôt, celle qui existait
déjà, et non une quatrième.

---

## 2. Les devises — nommer la relation, ne jamais convertir

Un multiple, une capitalisation ou un rendement croisent un **prix** (devise de
cotation) et un **montant** (devise de publication). Mesuré sur 46 cotations :
**25 divergent**. Mais la distinction utile n'est pas « divergent ou non » :

| relation servie | n | ce que ça veut dire |
|---|---|---|
| `same` | 21 | rien à faire |
| **`minor_unit`** | **13** | **la MÊME devise, une autre unité** — GBp face à GBP, ZAc face à ZAR, ILA face à ILS. Un facteur 100, pas un change |
| `fx_needed` | 12 | deux devises distinctes ; `fx_pair_needed` nomme la paire |
| `unknown` | 1 | la source ne sert pas l'une des deux |

**Les treize `minor_unit` sont la découverte de ce chantier côté devise.**
TSCO.L, LGEN.L, BATS.L, GSK.L, NG.L, BARC.L, LLOY.L, RR.L, BA.L, SSE.L, REL.L
cotent en pence et publient en livres ; SOL.JO en cents et publie en rands ;
LUMI.TA en agorot et publie en shekels. Confondre ce cas avec `fx_needed`
coûterait **deux fois** : on refuserait un multiple parfaitement calculable, et
si l'on ignorait l'écart on servirait **tout multiple faux d'un facteur 100**.
C'est le piège de `docs/pence-total-return.md`, rencontré une seconde fois sur
un autre chemin — et la liste des sous-unités n'est pas recopiée, elle est
**importée** de `total_return` (un test le verrouille : une seconde liste
divergerait au premier ajout).

**Rien n'est converti, et le fixing BCE n'y change rien.** La source existe —
le dépôt sert déjà l'historique quotidien de l'euro contre une trentaine de
devises — donc le refus n'est pas technique. Il est doctrinal, et
`docs/xbrl-ifrs-concepts.md` l'a déjà tranché : *un montant converti ressemble
trait pour trait à un montant publié.* Ce qui est livré est l'inverse d'une
conversion silencieuse : la paire manquante est **nommée**, pour que l'appelant
sache exactement ce qui lui manque et décide lui-même.

---

## 3. Ce qui reste fermé, et la justification CHANGE

### 3.1 Cinq familles de valorisation — la profondeur, plus la SEC

`shareholder-returns`, `valuation-bands`, `relative-valuation`,
`cost-of-capital` et `dcf` lisent le payload de `/fundamentals/long`, qui
répond maintenant hors US. **Continuer à leur faire dire « la couverture SEC
est limitée aux émetteurs US » serait donc faux** — la donnée existe, c'est ce
que ces blocs en exigent qui manque. C'est la règle du dépôt appliquée à la
lettre : *le statut est partagé, la justification ne l'est pas.*

Elles passent donc un `reason` explicite à `_require_us_coverage`, et il dit la
vraie raison :

- **`_SEC_DEPTH_REASON`** pour quatre d'entre elles : une bande, un percentile
  ou un DCF se calculent sur **dix exercices au moins**, et la source hors SEC
  en sert **4 à 5** — le dépôt refuse déjà un quartile sur quatre exercices
  côté XBRL (`docs/relative-valuation.md`, cas WMT). Et la capitalisation par
  exercice exige un nombre d'actions **daté de son dépôt** pour être remise
  dans la base du cours ; la source hors SEC ne date aucune publication. Le
  message dit en prime où aller : `/fundamentals/long` et `/quality` répondent.
- **`_SEC_FRAMES_REASON`** pour `/relative-valuation` : son bloc sectoriel
  s'adosse à l'API SEC `frames`, qui ne connaît **que** `us-gaap` — mesuré,
  `ifrs-full/Assets` rend **404** en USD, EUR, GBP et JPY. Ce n'est pas un trou
  de couverture, c'est l'absence de la taxonomie dans l'index, et aucune source
  gratuite n'en fournit l'équivalent.

Un test vérifie que le mot « couverture SEC limitée » n'apparaît plus dans ces
cinq refus, et qu'ils parlent bien d'exercices ou de `us-gaap`.

**Ce qui serait partiellement ouvrable et ne l'est pas** :
`shareholder-returns` sans ses trois rendements (taux de distribution,
couverture du dividende par le flux libre, variation du nombre d'actions,
dividendes et rachats en valeur absolue) ne demande **aucun prix** et
fonctionnerait sur 4 exercices. C'est le point ouvert n° 2 : le faire demande
de décider si un bloc à moitié servi vaut mieux qu'un refus nommé, et cette
question n'a pas été mesurée ici.

### 3.2 Huit familles — la source, définitivement

| famille | pourquoi aucune source de repli n'existe |
|---|---|
| `filings` | l'index `submissions` est un index de dépôts **SEC**. Aucune source gratuite ne publie l'équivalent pour un régulateur étranger — et il y en a un par pays |
| `filings/search` | recherche plein texte de `efts.sec.gov`, même périmètre |
| `filing-alerts` | la colonne `items` d'un **8-K** ; le formulaire n'existe qu'aux États-Unis |
| `holders` | les jeux structurés 13F déclarent les positions d'un gérant **américain**. Un titre non coté aux US n'y figure pas — ce n'est pas un trou, c'est l'objet du dépôt |
| `insiders` | les **Form 4** de la section 16. Et la gate n'est pas le seul obstacle : les émetteurs privés étrangers en sont **exemptés**. Mesuré sur les lignes américaines du panel, qui passent la gate : **7 sur 15 rendent 200 avec une liste vide** (DDL, SPOT, STLA, TSM, BABA, NVS, MUFG). Ouvrir la gate ne rendrait donc rien |
| `ownership-filings` | 13D/13G et Form 144 visent les émetteurs enregistrés à la SEC |
| `governance` | le proxy **DEF 14A**. Un émetteur privé étranger dépose des 6-K, pas de proxy |
| `short-interest` | le dépôt **FINRA** Rule 4560, par les membres FINRA, sur les marchés américains. Sa raison était déjà distincte de celle de la SEC et le reste |

Ces huit refus gardent la justification qu'ils avaient, parce qu'elle était
déjà exacte.

---

## 4. Le ratio ADR — verdict, et il est négatif

**Il n'existe aucune source gratuite et fiable du ratio ADR**, au sens d'une
donnée publiée, datée et lisible par machine. Quatre pistes ont été sondées,
les quatre sont documentées dans `docs/phase0/non-us-coverage.md` §6 :

1. **la page de garde du 20-F** (`dei:Security12bTitle`, lue dans le `R1.htm`
   de la SEC) porte le ratio pour **12 émetteurs sur 25** à programme ADR —
   SHEL « two », HSBC « 5 », BABA « eight », VOD « ten », SNY « one half of
   one », BCS « four », et six à « one ». Elle ne dit **rien** pour les treize
   autres (RIO, BP, TM, DEO, BTI, E, ING, EQNR, BHP, SONY, GSK, ABEV, PBR),
   dont le titre servi est « American Depositary Shares », sans plus. Quand il
   est là, il est en **anglais littéral**, jamais en fait numérique. Et — c'est
   ce qui disqualifie la piste — **son silence ne veut rien dire** :
   l'extraction ne rend que « Common Shares » pour TSM et « Ordinary Shares of
   25p » pour AZN, qui ont pourtant tous deux un programme ADR. Une règle « pas
   de dépositaire ⇒ ratio 1 » serait fausse sur des cas mesurés.
2. **aucun fait XBRL** ne l'expose : `companyfacts` ne sert que du numérique.
3. **le recoupement XBRL / Yahoo se trompe d'un facteur 2 à 30** : TM rend 2,65
   au lieu de 10, BABA 0,90 au lieu de 8, SHOP 0,03 au lieu de 1 — le tag
   d'actions en circulation n'est plus publié depuis 2008 à 2020 selon
   l'émetteur, et il est absent chez huit des vingt-un testés.
4. **le recoupement Yahoo / Yahoo est exact** — `actions(cotation locale) /
   actions(ligne américaine)` reproduit le ratio publié sur **13 couples sur
   13** (TM 10, TSM 5, BABA 8, SHEL 2, HSBC 5, VOD 10, SNY 0,5, et six à 1), et
   rend 6,0 sur BP, ce qui recoupe l'affirmation déjà écrite dans `CLAUDE.md`.
   **Mais il exige de connaître la cotation locale du même émetteur**, un
   appariement que nos données ne portent pas et que `/discovery/search` ne fait
   que par une **heuristique de nom**, déjà nommée comme telle dans son payload.

**Le refus nommé actuel reste donc en place, et il vaut mieux qu'un facteur
deviné.** Rien n'a été inventé.

Ce que la mesure déplace, en revanche : elle prouve que **Yahoo exprime chaque
ligne de cotation dans sa propre base**. Sur un chemin où le prix et les actions
viennent de la même ligne, le ratio ADR **n'est pas nécessaire** — la question
disparaît au lieu d'être résolue. Ce chantier ne l'exploite pas, parce que les
4 à 5 exercices de la source interdisent les bandes de multiples qui en
auraient eu besoin. C'est le point ouvert n° 1.

---

## 5. La découverte hors US — déjà ouverte, et désormais dite

**`universe` est massivement non américaine, et personne ne le savait** :
112 671 lignes, dont **29 975 américaines (26,6 %)**, **117 pays**, **84 places**
avec leur MIC ISO 10383, et **71 911 lignes hors US portant un secteur**. La
recherche par place de cotation était donc déjà exprimable —
`mic=XPAR&country=all` rend 849 lignes, `country=Japan&mic=all` en rend 5 617.
Aucune ingestion à faire.

**Mais une borne financière ramenait tout aux États-Unis, en silence.** Mesuré
en base réelle :

| requête | total | contenu |
|---|---|---|
| `country=all&mic=all` | **102 268** | 117 pays, 84 places |
| `country=all&mic=all&min_roe=15` | **1 064** | **zéro symbole à suffixe de place** ; MIC : BATS, XASE, XNAS, XNYS |
| `country=Japan&mic=all&min_roe=15` | **9** | et les neuf cotent à New York |
| `country=Japan&mic=all&min_piotroski=7` | **0** | — |

La cause n'est pas un trou : `financial_metrics` et `discovery_metrics` sont
bâties depuis les companyfacts SEC, donc une cotation hors US n'y a **aucune
ligne**, et un LEFT JOIN plus une borne active l'écarte toujours. Un zéro muet
se lisait « aucune société japonaise ne franchit ce seuil » — faux.

**`/screener` sert donc `financial_filters`** sur chaque réponse : les bornes
réellement appliquées, l'univers qu'elles couvrent (`sec_xbrl_filers_us`), et —
**seulement quand une borne est active** — une note qui dit les chiffres et
donne la sortie (`/ticker/{s}/fundamentals/long` ou `/quality`, qui répondent
désormais). Sans borne active la jointure ne retire rien, et l'avertissement
serait du bruit sur chaque réponse de découverte catégorielle.

Deux pièges mesurés et **non corrigés**, nommés ici : `country` est le pays du
**siège**, pas celui de la place — d'où les neuf japonaises cotées à New York ;
et `exchange=LSE` seul rend **0**, parce que le défaut `mic` reste sur la liste
blanche américaine et qu'`exchange` ne le lève pas. Les deux relèvent de
`/screener`, pas de ce chantier.

**`/discovery/search` fait déjà le travail hors US et son biais est déjà
nommé** : la route groupe les cotations par société et porte `is_us_listing`
par ligne, précisément parce que l'ADR américain remonte systématiquement avant
la cotation principale chez Yahoo (RIO avant RIO.L, TM avant 7203.T, SNY avant
SAN.PA). C'est la voie d'entrée hors US du terminal, et rien n'y a été touché.
`/markets/sectors` reste en revanche un univers **US**, ce que
`universe: "us_listings"` disait déjà dans chaque réponse.

---

## 6. Routes, cache et outils MCP

**Aucune route nouvelle.** Deux routes existantes changent de couverture :

| route | chaîne US | chaîne hors US |
|---|---|---|
| `/ticker/{s}/fundamentals/long` | `edgar`, `fmp` (inchangée) | **`yfinance`** |
| `/ticker/{s}/quality` | `edgar` (inchangée) | **`yfinance`** |

Un ticker US ne touche **jamais** le chemin yfinance sur ces deux familles, et
un test le verrouille : 20 exercices contre 4, et des points datés de leur
dépôt. Un repli silencieux amputerait l'historique sans que personne le voie.

**Aucune clé de cache nouvelle pour `/fundamentals/long`.** Le payload est
recomposé par un parcours **pur** à chaque appel, depuis trois états et un
`.info` déjà cachés chacun sous sa clé (`fundamentals` 7 jours, `profile`
7 jours) : on ne cache pas ce qui ne coûte rien à reconstruire. La constante
`yf_fundamentals.SHAPE_VERSION` (`v1`) est **documentaire** et servie dans le
payload — elle date un changement de contrat, comme `SUMMARY_SHAPE_VERSION`,
et ne prétend pas invalider quelque chose.

**Une clé nouvelle pour `/quality` hors SEC** : `quality_yf:{SYMBOLE}:V1`, TTL
`quality` (24 h), délibérément **distincte** de `quality:{SYMBOLE}:V1`. Deux
sources, deux profondeurs : sous une clé commune, un changement de source pour
un même symbole servirait l'ancien payload jusqu'à expiration. Le TTL de 24 h
est celui du chemin SEC, pour la même raison — *deux caches qui se superposent
multiplient leurs retards*, et celui-ci se pose sur les 7 jours des états.

**Aucun outil MCP ajouté : le compteur reste à 73** (1 + 35 + 37 au 2026-09-18,
`grep -c "@server.tool()"` sur les trois modules — à relire dans le code, jamais
de mémoire). Trois descriptions sont réécrites **à la main**, et elles disent
l'univers réellement couvert :

- **`ticker_fundamentals_long`** — deux univers, deux profondeurs, `source` dit
  laquelle a répondu ; 4 à 5 exercices hors US et l'interdiction du percentile
  qui en découle ; les quatre relations de devise ; les deux concepts toujours
  vides ; les deux causes de 404 distinguées.
- **`ticker_quality`** — huit familles sur neuf hors US, le Z d'origine `null`
  avec `sic_unavailable` et pourquoi, les trois raisons de `market_data` qui ne
  se confondent pas, et les trois cas mesurés (ASML.AS 9/9, RIO.L 7/9, 8306.T
  le seul DuPont 3).
- **`screener`** — les deux univers, avec leurs chiffres.

**`ticker_fundamentals_long` et `ticker_quality` quittent `US_ONLY_TOOLS`**
(15 → 13). Les treize qui restent n'y sont plus « par héritage » : le commentaire
du test dit désormais que huit y sont par leur **source** et cinq par la
**profondeur**, et renvoie ici.

---

## 7. Données reconstruites — ce chantier n'en crée aucune

**Explicitement, comme la règle permanente de
`docs/doctrine-donnee-reconstruite.md` l'exige.** Aucun script d'ingestion,
aucune table, aucune colonne, aucune écriture. Les deux familles ouvertes
composent leur payload **à la requête**, depuis des caches qui existaient déjà.
Il n'y a donc :

- **aucune entrée à ajouter** dans `JOBS` de `app/services/scheduled_refresh.py` ;
- **aucun seuil** dans `FRESHNESS_MAX_AGE_DAYS`, **aucune source** dans
  `_FRESHNESS_SOURCES` de `app/routes/health.py` ;
- **aucune cadence** à caler sur une fréquence de changement.

La fraîcheur de ce qui est servi est celle des TTL de cache (7 jours pour les
états, 24 h pour les scores), et elle est déjà la règle du dépôt. Le seul
fichier de fixtures ajouté (`tests/fixtures/yf_fundamentals/`, 152 Ko) est une
entrée de test figée par `scripts/extract_yf_fundamentals_fixtures.py`, à
relancer à la main quand on veut des états plus récents — ce n'est pas une
donnée servie.

---

## 8. Tests

`tests/test_yf_fundamentals.py`, **35 tests**, aucun réseau. Entrées : les états
annuels **réels** de cinq cotations, figés par
`python -m scripts.extract_yf_fundamentals_fixtures` — AIXA.DE (EUR/EUR),
RIO.L (GBp/USD), TSCO.L (GBp/GBP), 8306.T (banque, bilan non classé) et
7203.T (exercice clos au 31 mars). Les valeurs de référence sont recalculées à
la main depuis les montants recopiés en clair dans chaque test.

Quatre tests valent plus que leurs valeurs :

- `test_cash_outflows_are_served_positive_like_the_sec_path` — le piège de
  signe, avec le flux libre d'AIXTRON recalculé des deux façons ;
- `test_the_share_issuance_criterion_is_COMPUTED_not_refused` — le critère de
  Piotroski passe de « refusé pour un faux motif » à `computed`, valeur
  vérifiée à la main (+0,101 % d'émission chez AIXTRON) ;
- `test_the_declared_share_basis_is_absent_from_the_sec_path` — il lit le
  **source** de `load_market` pour vérifier que la clé n'y apparaît pas, donc
  que le chemin XBRL est inchangé ;
- `test_the_valuation_families_stay_closed_and_say_WHY_without_blaming_the_sec`
  — les cinq refus ne contiennent plus « couverture SEC limitée ».

Trois tests anciens ont été **réécrits, pas supprimés** :
`test_route_gates_non_us_tickers_before_any_call` devient
`test_route_serves_a_non_us_listing_from_yfinance_without_touching_edgar`,
`/fundamentals/long` quitte la liste paramétrée de `tests/test_edgar.py` (avec
le commentaire qui dit pourquoi les quatre restantes y restent), et le test de
`tests/test_xbrl_concepts_v7.py` vérifie désormais qu'`AIXA.DE` ne reçoit
**jamais** l'étiquette `entity_without_xbrl_facts` — une affirmation qui
prétendrait qu'on a lu ses dépôts SEC.

Suite complète : **2455 → 2492 passed**, 151 skipped, 11 deselected,
`-m "not network"`.

---

## 9. Points ouverts

1. **Le ratio ADR reste inconnu, mais il est CONTOURNABLE.** La mesure prouve
   que Yahoo exprime chaque ligne dans sa propre base : un multiple calculé
   entièrement depuis une même ligne de cotation n'a pas besoin du ratio. Non
   exploité ici, faute de profondeur. Le jour où une source servira dix
   exercices hors US, c'est cette voie qu'il faudra mesurer — pas la recherche
   du ratio.
2. **`shareholder-returns` sans ses rendements est ouvrable.** Taux de
   distribution, couverture du dividende par le flux libre, variation du nombre
   d'actions, dividendes et rachats en valeur absolue ne demandent aucun prix,
   et fonctionneraient sur 4 exercices. Reste à décider si un bloc à moitié
   servi vaut mieux qu'un refus nommé — c'est exactement l'arbitrage que RIO
   reçoit déjà sur le chemin SEC, où il obtient ces quatre postes et aucun
   multiple.
3. **La conversion de devise n'est pas tranchée, elle est repoussée.** Le
   fixing BCE couvre l'euro contre une trentaine de devises en historique
   quotidien : convertir est techniquement possible pour les douze cotations
   `fx_needed`. Ce qui manque est la décision, et elle demande son propre
   chantier — avec la question « quel taux pour un exercice clos », qui n'a pas
   de réponse unique.
4. **Aucun trimestre pour six cotations du panel** (MC.PA, NESN.SW, RIO.L,
   VOD.L, BHP.AX, NPN.JO) : ces émetteurs ne publient qu'en **semestriel**.
   Toute fonctionnalité trimestrielle hors US devra compter avec un cinquième
   du panel sans données — une absence réglementaire, pas technique.
5. **`peers` a un trou d'inventaire, pas de couverture.** `TTE.PA` sort en 404
   `data_unavailable` parce qu'il est absent de `universe`, alors que `TTE` y
   est. Se corrige dans `scripts/refresh_universe.py`, pas ici.
6. **`exchange=LSE` seul rend 0** au screener : le défaut `mic` reste sur la
   liste blanche américaine, et `exchange` ne le lève pas. Piège de découverte,
   à corriger dans `/screener`.
7. **Un retraitement est invisible hors US.** La source ne date pas ses
   publications ; un chiffre corrigé remplace l'ancien sans trace. Le chemin
   XBRL, lui, voit les deux.

---

## 10. Texte à recopier dans `CLAUDE.md`

`CLAUDE.md` n'est pas versionné : le texte ci-dessous est à recopier tel quel,
**en remplacement** du paragraphe d'ouverture de la section « Gate
« couverture US » », et en ajout juste après son tableau des trois causes de
404.

---

### Gate « couverture US » — 13 endpoints, et TROIS motifs distincts

`_require_us_coverage` (`app/routes/ticker.py`) est appelée par **13** routes,
et le nombre se vérifie par `grep -c "_require_us_coverage("` moins la
définition, jamais de mémoire. Il a valu 9, puis 15, puis 13 : le 2026-09-18,
`fundamentals/long` et `quality` en sont **sorties**.

**Les 13 ne sont pas gatées pour la même raison, et confondre les trois motifs
fait dire à l'API quelque chose de faux.**

| motif | n | endpoints | justification servie |
|---|---|---|---|
| **la source EST la SEC** | 7 | `filings`, `filings/search`, `filing-alerts`, `holders`, `insiders`, `ownership-filings`, `governance` | défaut : « couverture SEC limitée aux émetteurs US » — exact |
| **la source est FINRA** | 1 | `short-interest` | `reason` propre : c'est notre regex qui écarte `BRK-B`, pas la SEC |
| **la PROFONDEUR manque** | 5 | `shareholder-returns`, `valuation-bands`, `relative-valuation`, `cost-of-capital`, `dcf` | `_SEC_DEPTH_REASON` / `_SEC_FRAMES_REASON` |

Les cinq derniers lisent le payload de `/fundamentals/long`, **qui répond
désormais hors US**. Leur faire dire « la SEC ne couvre pas ce titre » serait
donc faux : la donnée existe, c'est ce qu'ils en exigent qui manque — dix
exercices au moins et un nombre d'actions daté de son dépôt, là où la source
hors SEC sert 4 à 5 exercices et ne date aucune publication. Pour
`/relative-valuation` s'ajoute un motif propre : son bloc sectoriel s'adosse à
l'API SEC `frames`, qui ne connaît que `us-gaap` (mesuré : `ifrs-full/Assets`
rend 404 en USD, EUR, GBP et JPY). Un test vérifie que ces cinq refus ne
contiennent plus « couverture SEC limitée ».

**`insiders` mérite une note, parce que la gate n'y est pas le seul obstacle.**
Les émetteurs privés étrangers sont **exemptés** de la section 16 : mesuré sur
les 15 lignes américaines du panel, qui passent pourtant la gate, **7 rendent
200 avec une liste vide** (DDL, SPOT, STLA, TSM, BABA, NVS, MUFG). Ouvrir la
gate ne rendrait rien.

### Fondamentaux SANS la SEC — `/fundamentals/long` et `/quality` hors US

**Ces deux familles répondent sur toute cotation que yfinance couvre.** Mesuré
sur 31 cotations locales (Europe, Royaume-Uni, Japon, Canada, Asie, Afrique du
Sud, Brésil) : les trois états annuels sur **31/31**, la devise de publication
sur **31/31**, **4 à 5 exercices**, et après ouverture **26 à 35 concepts sur
37** (médiane 32) plus **huit familles de scores sur neuf**. Décision :
`docs/non-us-coverage.md`, mesures : `docs/phase0/non-us-coverage.md`.

`app/services/yf_fundamentals.py` est le **normalizer**, et il rend exactement
la forme d'`xbrl_facts.extract_fundamentals` — mêmes 37 clés, même
`{unit, period_type, series}`, même `coverage`. C'est ce qui a permis de ne
**rien** réécrire dans `quality_scores` : `/quality` ne sait pas d'où vient son
payload. Un test verrouille l'égalité des jeux de clés, et il tombe le jour où
un concept est ajouté à `CONCEPTS` sans entrée dans `YF_LINES`.

**Quatre pièges mesurés, et le premier est silencieux :**

1. **LE SIGNE.** Yahoo sert les sorties de trésorerie en **négatif** quand la
   convention du dépôt est positive (`Capital Expenditure` −12 715 M$ chez
   AAPL). Sans retournement, le flux libre d'Apple sortirait à 124 197 M$ au
   lieu de 98 767 — plausible, plus grand que le vrai, et rien pour le dire.
   Le signe est porté **par ligne** (`flip=True`), jamais par état : retourner
   tout le tableau mettrait le flux d'exploitation à l'envers.
2. **LA BASE DE SPLITS EST L'INVERSE DE CELLE DU XBRL.** Yahoo **retraite** les
   nombres d'actions dans la base du jour : 24 640 M actions servies pour
   l'exercice NVDA clos le 2024-01-31, quand le 10-K en déclarait 2 464 M.
   `quality_scores` lit donc une base **déclarée** par le bloc de marché
   (`share_basis`), au lieu de la deviner. La clé est ABSENTE du bloc du chemin
   XBRL, qui est inchangé au bit près. Ce qu'elle répare : le critère « n'a pas
   émis d'actions » du Piotroski sortait refusé au motif
   `foreign_private_issuer_share_basis_unknown` — **faux pour `ASML.AS`**, qui
   est la cotation d'Amsterdam d'un émetteur néerlandais.
3. **TROIS NOMBRES D'ACTIONS QUI NE S'ACCORDENT PAS.** Toyota au 2026-03-31 :
   `Share Issued` 15 794 987 460, `Ordinary Shares Number` 13 033 384 474,
   `.info["sharesOutstanding"]` 11 841 833 660. Seul le deuxième entre —
   substituer le premier gonflerait toute capitalisation de +21,2 %.
4. **AUCUN `filed`, AUCUN `form`.** La source ne date pas ses publications :
   un retraitement est **invisible** hors US, et l'Altman Z d'ORIGINE sort
   `null` avec `sic_unavailable` (sa population de 1968 est définie par un code
   SIC, une classification de la SEC). Le Z″ est servi. Conséquence heureuse :
   `/quality` hors US ne fait **aucun** appel de prix, puisque le Z est son
   seul consommateur de cours.

**Le trou reste un trou.** Rio Tinto 2025 : chiffre d'affaires et capex servis,
`Operating Cash Flow` absent — l'exercice le plus récent peut être incomplet et
n'est pas comblé par le précédent. Et le zéro d'un rachat est **ambigu** chez
Yahoo (`Repurchase Of Capital Stock` vaut 0,0 chez RIO.L, 2330.TW, VALE3.SA) :
relayé tel quel, ambiguïté nommée dans `coverage.notes`.

**`long_term_debt_current` et `short_term_borrowings` sont TOUJOURS vides** sur
ce chemin : Yahoo ne décompose pas la dette courante, et le dépôt interdit de
reconstruire une composante par soustraction.

Cache : **aucune clé neuve** pour `/fundamentals/long` (parcours pur sur trois
états déjà cachés) ; `yf_fundamentals.SHAPE_VERSION` est **documentaire**.
`quality_yf:{SYMBOLE}:V1`, TTL `quality` 24 h, **distincte** de
`quality:{SYMBOLE}:V1` : deux sources, deux profondeurs.

### Devises hors US — quatre relations, et la troisième est un piège à 100

`info["financialCurrency"]` est l'homologue exact de la devise de présentation
XBRL, servi sur 31/31. Il **diverge** de la devise de cotation sur **25 des 46
cotations mesurées**, et `currency_basis.relation` distingue quatre cas :

- `same` (21) ;
- **`minor_unit` (13)** — la MÊME devise dans une autre unité : GBp/GBP
  (TSCO.L, BARC.L, GSK.L, NG.L, LLOY.L, BA.L…), ZAc/ZAR (SOL.JO), ILA/ILS
  (LUMI.TA). **Un facteur 100, pas un change.** Le confondre avec le cas
  suivant refuserait un multiple calculable ; l'ignorer rendrait **tout
  multiple faux d'un facteur 100** — le piège de `docs/pence-total-return.md`,
  sur un autre chemin. La liste des sous-unités est **importée** de
  `total_return`, jamais recopiée ;
- `fx_needed` (12) — deux devises, et `fx_pair_needed` **nomme la paire** ;
- `unknown` (1).

**Rien n'est converti, et ce n'est pas un manque de source** : le fixing BCE
que le dépôt sert déjà couvre l'euro contre une trentaine de devises en
historique quotidien. Le refus est doctrinal — *un montant converti ressemble
trait pour trait à un montant publié* — et ce qui est livré est l'inverse d'une
conversion silencieuse : la paire manquante est nommée.

### Le ratio ADR — pas de source gratuite fiable, et le refus reste

Quatre pistes mesurées le 2026-09-18, détail dans
`docs/phase0/non-us-coverage.md` §6 :

1. la page de garde du 20-F (`dei:Security12bTitle`, lue dans le `R1.htm`)
   porte le ratio pour **12 émetteurs sur 25** à programme ADR, **en anglais
   littéral** (« two », « eight », « one half of one »). Et **son silence ne
   prouve rien** : l'extraction ne rend que « Common Shares » pour TSM et
   « Ordinary Shares of 25p » pour AZN, qui ont pourtant tous deux un
   programme. Une règle « pas de dépositaire ⇒ ratio 1 » serait fausse ;
2. **aucun fait XBRL** ne l'expose (companyfacts ne sert que du numérique) ;
3. le recoupement XBRL / Yahoo **se trompe d'un facteur 2 à 30** (TM rend 2,65
   au lieu de 10, SHOP 0,03 au lieu de 1) ;
4. le recoupement Yahoo / Yahoo est **exact sur 13 couples sur 13** — mais il
   exige de connaître la cotation locale du même émetteur, un appariement que
   nos données ne portent pas et que `/discovery/search` ne fait que par
   heuristique de nom.

**Le refus nommé reste en place : il vaut mieux qu'un facteur deviné.** Ce que
la mesure déplace : Yahoo exprime chaque ligne de cotation dans **sa propre
base**, donc un multiple calculé entièrement depuis une même ligne n'a pas
besoin du ratio — la question disparaît au lieu d'être résolue. Non exploité,
faute de profondeur.

### `/screener` — deux univers dans un seul endpoint

**Les filtres CATÉGORIELS couvrent le monde, les bornes FINANCIÈRES non**, et
sans le dire un zéro se lisait comme un verdict. Mesuré en base réelle :
`country=all&mic=all` rend **102 268** lignes (117 pays, 84 places) ; la même
requête avec `min_roe=15` en rend **1 064, dont zéro à suffixe de place** (MIC :
BATS, XASE, XNAS, XNYS) ; `country=Japan&mic=all&min_roe=15` en rend **9**, et
les neuf cotent à New York. La cause : `financial_metrics` et
`discovery_metrics` viennent des companyfacts SEC, donc une cotation hors US
n'y a aucune ligne, et un LEFT JOIN plus une borne active l'écarte toujours.

`financial_filters` est servi sur chaque réponse — bornes appliquées, univers,
et une note **seulement quand une borne est active**, qui donne la sortie
(`/fundamentals/long`, `/quality`). Deux pièges nommés et non corrigés :
`country` est le pays du **siège** et pas de la place, et `exchange=LSE` seul
rend 0 parce que le défaut `mic` reste sur la liste blanche américaine.

`universe` porte **112 671** lignes dont seulement **26,6 % d'américaines**,
117 pays et 84 places avec leur MIC : la découverte par place de cotation était
déjà exprimable, elle n'était simplement pas dite.
