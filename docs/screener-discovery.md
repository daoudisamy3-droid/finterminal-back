# Le screener devient l'outil de DÉCOUVERTE — `discovery_metrics`

**Périmètre livré** : la capitalisation en **montant** filtrable, le rendement
du dividende, la dette rapportée à la capitalisation, quatre scores de qualité
pré-calculés pour tout l'univers, le classement **SIC** de la SEC à côté du
GICS approximé, et une famille **achats groupés d'initiés** servie depuis les
jeux trimestriels de la SEC. Une table neuve (`discovery_metrics`), un script
d'ingestion neuf à quatre étapes, une route neuve, un outil MCP neuf, treize
paramètres de filtre en plus sur `/screener`. **Aucune table peuplée n'est
modifiée, aucun `ALTER TABLE`.**
**Branche** : `feat/screener-discovery`. **Base** : `main` (03e5930).
**Rapport de mesures** : `docs/phase0/screener-discovery.md` (2026-09-18).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. L'intention, et pourquoi elle tranche tous les arbitrages

> « Je veux que tu prennes des décisions pour les marchés et les actions dans
> lesquels nous n'avons pas encore investi, pour anticiper mes prochains
> investissements. »

Le screener est le seul endroit du terminal qui rend trouvable un titre que le
portefeuille ne détient pas. Chaque mesure de ce chantier porte donc sur
**l'univers** — 112 671 lignes, 6 985 émetteurs résolus en CIK, 5 470 avec au
moins un ratio — et jamais sur les six lignes du portefeuille.

Conséquence directe sur ce qui a été refusé : **un chiffre faux et plausible
est pire qu'une absence.** Quatre capitalisations mesurées à plus de
10 000 Md$ (VIK, BBD, BBDO, LTM) ne ressemblaient pas à des pannes — elles
ressemblaient à de grosses sociétés, et elles seraient arrivées en tête de
chaque tri par capitalisation.

---

## 1. La capitalisation était une CATÉGORIE. C'était le premier obstacle.

`universe.market_cap` est une colonne `String`. Mesuré sur la base de
production le 2026-09-18, sur le périmètre US par défaut du screener
(9 557 lignes) :

| catégorie | lignes |
|---|---:|
| Nano Cap | 3 044 |
| Small Cap | 2 058 |
| Mid Cap | 1 288 |
| Micro Cap | 1 273 |
| Large Cap | 1 007 |
| *(aucune)* | 797 |
| Mega Cap | 90 |

**« Toutes les sociétés entre 2 et 10 Md$ » n'y est pas exprimable.** Le
dataset ne publie aucune borne chiffrée derrière ces étiquettes, et la
question tombe à cheval sur « Mid Cap » et « Large Cap ».

Et l'étiquette ne recoupe pas la réalité : sur les 1 131 lignes « Mid Cap »
pour lesquelles un montant a pu être calculé, **913 seulement (81 %) sont
réellement entre 2 et 10 Md$** ; les 218 autres vont de 0,3 M$ à 3 083 Md$.
Filtrer par catégorie n'est donc pas une approximation acceptable de la
question, c'est une autre question.

### La chaîne retenue : `cours × actions × facteur de splits`

Trois termes, et le troisième est celui qu'on oublie.

| terme | source | coût |
|---|---|---|
| actions en circulation | cadres SEC `frames` `dei/EntityCommonStockSharesOutstanding`, puis les concepts XBRL du bulk | **3 requêtes** pour tout le marché, 0,5 à 0,8 s pièce |
| cours de clôture | yfinance par lots de 300 | 24 lots, **261 s** pour 6 985 symboles |
| facteur de splits | la MÊME réponse yfinance (`actions=True`) | zéro requête de plus |

**Le budget réseau a dessiné la solution.** Un cours par émetteur en 6 985
appels individuels était hors de question ; en lots de 300, c'est 24 appels.
Et la même réponse porte les trois choses dont on a besoin — dernier cours,
splits de l'année, dividendes sur douze mois glissants — donc le rendement du
dividende est arrivé **gratuitement** avec la capitalisation.

**Le facteur de splits n'est pas une précaution.** Mesuré : **278 émetteurs sur
6 985 (4,0 %)** ont subi au moins un split dans les douze mois, presque tous
des regroupements de micro-capitalisations. ALCE a fait 1 pour 2 500, ADTX
trois regroupements successifs. Sans le facteur, la capitalisation d'ALCE
serait 2 500 fois trop grande. C'est le piège des splits du module
portefeuille, rencontré ici pour la **quatrième** fois (portefeuille, Altman Z
de `/quality`, bandes de `/relative-valuation`, et maintenant le screener) :
**dès qu'un nombre d'actions daté rencontre un prix d'une autre date, le
produit est faux du ratio.**

### La page de garde `dei` passe DEVANT la clôture XBRL — le contraire de `/quality`

`docs/quality-scores.md` écarte `dei:EntityCommonStockSharesOutstanding` parce
que son nombre est daté du **dépôt** et non de la clôture d'exercice. Ici il
passe en premier, et ce n'est pas une contradiction : **c'est le même
raisonnement appliqué à une autre question.** L'Altman Z croise ce nombre avec
un cours de fin d'exercice, donc être daté du dépôt le disqualifie ; la
capitalisation le croise avec le cours d'**aujourd'hui**, donc être daté du
dépôt le plus récent est exactement ce qu'on cherche.

La base est **servie** (`shares_basis`, `shares_as_of`), jamais substituée en
silence. Mesuré sur 5 932 émetteurs pourvus d'un nombre d'actions :

| base | émetteurs |
|---|---:|
| `dei_cover_page` | 4 877 |
| `xbrl_period_end` | 539 |
| `xbrl_diluted_average` | 516 |

### Quatre refus, et chacun corrigeait un chiffre FAUX ET PLAUSIBLE

C'est la partie du chantier qui a le plus changé le résultat. Avant ces
gardes, le classement par capitalisation décroissante commençait ainsi :

| symbole | capitalisation calculée | ce que c'était réellement |
|---|---:|---|
| VIK | 37 561 Md$ | ADR d'un déposant 20-F |
| BBD | 36 491 Md$ | idem |
| BBDO | 34 164 Md$ | idem, seconde ligne du même CIK |
| LTM | 29 443 Md$ | idem |
| TSM | 11 264 Md$ | ADR 1 pour 5 |
| BAC-PL | 8 741 Md$ | **action préférentielle** à 1 250 $, multipliée par le nombre d'actions ORDINAIRES |

1. **Ticker qui n'est pas une action ordinaire** → `non_common_share_ticker`.
   La garde est la regex stricte `app.routing.is_us_ticker` (`^[A-Z]{1,5}$`),
   pas une liste de suffixes : elle existe déjà, elle écarte la même chose sur
   les neuf endpoints à couverture US, et `company_tickers.json` fait bel et
   bien pointer `BAC-PL` sur le CIK de Bank of America.
2. **Déposant privé étranger (20-F/40-F)** →
   `foreign_private_issuer_adr_ratio_unknown`. Les companyfacts comptent des
   actions **ordinaires**, le cours est celui d'un **ADR**, et le ratio (1 pour
   5 chez TSMC) n'est nulle part dans les données. C'est mot pour mot le refus
   que `docs/relative-valuation.md` applique aux multiples, pour la même
   raison, et il est **importé** de `quality_scores.DOMESTIC_ANNUAL_FORMS`
   plutôt que réécrit.
3. **Second ticker du même CIK** → `secondary_ticker_of_the_same_cik`. Le
   périmètre compte 6 985 symboles pour **5 763 CIK** : 1 222 lignes sont des
   secondes cotations du même émetteur. `GOOG` et `GOOGL` recevaient tous deux
   la capitalisation du groupe, donc la même société apparaissait deux fois à
   4 300 Md$ ; `HQWWW`, un bon de souscription, héritait du compte d'actions de
   `HQ`. Le symbole le plus **court** l'emporte — c'est presque toujours la
   ligne principale, et c'est déjà le départage que la recherche `q` applique.
4. **Base d'actions non vérifiée** → `share_basis_unverified`. Sans les
   companyfacts, la forme du dépôt est inconnue, donc on ne sait pas distinguer
   un 10-K d'un 20-F. `null` plutôt qu'un nombre dont on ignore s'il est faux
   d'un facteur cinq.

**Le statut est SERVI** (`market_cap_status` dans chaque ligne). Une absence
muette enverrait chercher la panne au mauvais endroit — c'est la leçon que
`docs/relative-valuation.md` tire de sa première version, où un P/E nul se
lisait « JPMorgan perd de l'argent » alors que seul le prix manquait.

Résultat sur le périmètre complet, après gardes :

| statut | émetteurs |
|---|---:|
| **`computed`** | **3 919** |
| `foreign_private_issuer_adr_ratio_unknown` | 1 021 |
| `secondary_ticker_of_the_same_cik` | 1 020 |
| `share_count_unavailable` | 624 |
| `non_common_share_ticker` | 218 |
| `share_basis_unverified` | 178 |
| `price_unavailable` | 5 |

**Le prix est réel et il est nommé** : on passe de 5 930 capitalisations dont
plusieurs fausses de deux ordres de grandeur à **3 919 dont aucune n'est
aberrante**. Le classement par capitalisation décroissante commence désormais
par NVDA, AAPL, GOOG, MSFT, AMZN, META, AVGO, TSLA. Et **900 émetteurs** sont
dans la bande 2-10 Md$ que le propriétaire du produit a nommée.

### Le rendement du dividende : le piège supposé n'existait pas, D223

La réponse yfinance porte déjà les dividendes : le rendement n'a coûté aucun
appel. Le 2026-09-18, on avait cru que les coupons d'avant une division
étaient à ramener dans la base d'aujourd'hui, et chaque coupon était multiplié
par les divisions postérieures. **L'audit du 2026-12-19 a mesuré le contraire**
(`docs/phase0/audit-donnees-2026-12-19.md`, C2) : Yahoo sert des coupons DÉJÀ
ajustés (BKNG, division 25 pour 1 du 2026-04-06 : 0,384 $ en décembre 2025 et
0,42 $ ensuite ; rapport 1,0, `scripts/measure_dividende_ajuste.py`). Le
multiplicateur comptait la division deux fois : BKNG 7,68 % contre 1,10 %,
PIPR 11,45 % contre 3,68 %, 18 payeurs sur 1 001. Il est retiré ;
`dividends_ttm` somme les coupons tels que servis. L'explication « GMEX
à 13 340 % » ne tient pas : l'audit y lit 8 618,4 = 50,4 × 171, deux
regroupements déjà appliqués par Yahoo.

### Ce qui n'a PAS été fait, et pourquoi

- **Une colonne sur `financial_metrics`.** La table porte 6 985 lignes en
  production ; `create_all` ne sait pas altérer une table existante, donc il
  aurait fallu un `ALTER TABLE` manuel sur la table qui porte tous les ratios
  du screener. Une table **neuve** naît vide et n'a rien à migrer. C'est
  l'argument déjà employé pour les deux tables OAuth.
- **Modifier `refresh_bulk_facts.py`.** Deux autres chantiers y travaillaient
  en parallèle ; et la cadence n'est pas la même — un cours change tous les
  jours, un rapport annuel une fois par an.

---

## 2. Les scores de qualité en filtres : c'est tenable, et le chiffre le dit

La question posée était : combien coûte le pré-calcul de Piotroski, Altman,
ROIC et DuPont pendant l'ingestion bulk ?

**Mesuré sur 500 émetteurs réels tirés de `companyfacts.zip` :**

| étape | par émetteur | sur 6 985 |
|---|---:|---:|
| lecture de l'entrée du ZIP | 4,5 ms | 31 s |
| `xbrl_facts.extract_fundamentals` | 29,2 ms | 204 s |
| `financial_metrics.compute_metrics` | 0,13 ms | 1 s |
| **`quality_scores.compute_quality(years=1)`** | **0,54 ms** | **4 s** |

**+1,6 % sur un parse de 236 s.** Le calcul n'était pas le coût ; le coût
était de lire les companyfacts, et l'ingestion les lit déjà. La réponse est
donc oui, sans réserve.

Couverture obtenue sur les 6 985 émetteurs du périmètre :

| score | émetteurs | part |
|---|---:|---:|
| Piotroski (au moins un critère) | 4 897 | 70,1 % |
| Altman Z″ | 3 755 | 53,8 % |
| ROE DuPont | ≈ 4 662 (= `roe` de `financial_metrics`) | 66,7 % |
| ROIC | 890 | 12,7 % |
| Beneish | 392 | 5,6 % |
| dette totale (USD) | 2 884 | 41,3 % |

**Exposés en filtres : Piotroski, Altman Z″, ROIC.** Beneish est stocké — il
ne coûte rien de plus — mais **pas offert en filtre** : 5,6 % de couverture
ferait d'un filtre actif un écran qui retire 94 % de l'univers, et l'appelant
lirait ce vide comme une rareté du critère plutôt que comme un trou de
données.

**Le Z d'ORIGINE (1968) n'est pas pré-calculé**, et c'est une décision. Il
exige un cours daté à sept jours de la clôture, un code SIC 2000-3999 et un
déposant domestique : trois entrées qui appartiennent à trois étapes
d'ingestion différentes. Mesuré sur 500 émetteurs sans bloc de marché, il sort
à **0 %**. Une colonne toujours nulle n'est pas un filtre. Le Z″ (1995)
n'exige aucun prix — c'est lui qui se filtre, et `/quality` reste la route qui
sert le Z d'origine titre par titre.

**Deux règles héritées, non négociables et vérifiées par test :**

- `piotroski_criteria_evaluated` accompagne TOUJOURS le score. **6 sur 7 n'est
  pas 6 sur 9** : compter un critère non calculable comme un échec
  transformerait un trou de données en jugement défavorable.
- ROIC et ROE sont convertis de la **fraction** que `/quality` sert vers le
  **pourcent** que `financial_metrics` sert. Mélanger les deux unités dans une
  même ligne de screener rendrait « ROIC ≥ 10 » ambigu, et l'ambiguïté se
  trancherait au détriment de l'appelant. Un test vérifie que le `dupont_roe`
  aplati **est** le `roe` du screener, à la précision du flottant près.

---

## 3. Achats groupés d'initiés — une famille de découverte, et une mesure

Aujourd'hui les initiés se lisent titre par titre : `/insiders` coûte 10,6 s à
froid. « Sur quels titres du marché plusieurs dirigeants ont-ils acheté ? »
n'était donc pas une question posable.

Le jeu **Insider Transactions Data Sets** de la SEC la rend posable en une
requête. Mesuré le 2026-09-18 sur `2026q1` :

| | |
|---|---|
| poids | **13,9 Mo** compressés (`NONDERIV_TRANS.tsv` 11,5 Mo décompressé) |
| lecture + agrégation | **1,5 s** |
| transactions non dérivées | 103 733 |
| dépôts | 69 259 |
| émetteurs avec au moins un achat de marché | 1 129 (dont **929 dans le périmètre**) |
| **au moins 2 initiés acheteurs** | **504** |
| au moins 3 | 294 |
| au moins 5 | 92 |

### Trois décisions, trois mesures

1. **Seul le code `P` (achat sur le marché) est compté.** Répartition mesurée :
   `F` (retenue d'actions pour l'impôt) 27 019, `A` (attribution) 24 690, `S`
   (vente) 22 822, `M` (exercice d'option) 16 300, **`P` 5 935**. Compter les
   attributions ferait passer chaque vesting de RSU pour une conviction.
2. **Les initiés sont comptés DISTINCTS, par leur CIK de déclarant.** Un
   dirigeant qui achète trois fois dépose trois Form 4 ; le compter trois fois
   ferait passer une conviction individuelle pour un mouvement collectif,
   c'est-à-dire précisément ce que la famille prétend mesurer.
3. **La jointure se fait par CIK émetteur, pas par symbole.**
   `ISSUERTRADINGSYMBOL` vaut littéralement **« NONE » sur 141 dépôts** et
   « N/A » sur 34. Ce ne sont pas des chaînes vides : un traitement qui ne
   teste que la vacuité les laisse passer, et « NONE » arrivait **en tête** du
   classement avec 141 initiés acheteurs et 1,04 Md$ — un fantôme au sommet de
   la famille de découverte. La jointure par CIK supprime les sentinelles, les
   symboles vides et les changements de ticker d'un coup, et elle fait *monter*
   la couverture : 504 émetteurs à deux acheteurs contre 469 en joignant par
   symbole.

### La fenêtre est dans le payload, en tête, et c'est la garantie principale

Le jeu le plus récent publié au 2026-09-18 est **`2026q1`**, fenêtre de dépôt
**2026-01-02 → 2026-03-31** (`2026q2` et `2026q3` rendent 404). « Récemment »
veut donc dire *janvier-mars 2026*, pas cette semaine. `window_start`,
`window_end` et `dataset` sont en tête de la réponse, la description MCP
l'écrit en majuscules, et un test verrouille leur présence. **Servir cette
famille sans dater sa fenêtre serait la seule vraie façon de mentir ici.**

### Le vocabulaire, comme partout

Une **mesure**, jamais un signal d'achat. Même doctrine que `/insiders`,
`/ownership-filings` et `/quality` : on sert une coordonnée, l'appelant
décide. Un test épingle la phrase servie et refuse les mots de jugement — mais
**pas** le mot « recommandation » lui-même, puisque la phrase dit « pas une
recommandation » : interdire le mot interdirait le démenti.

---

## 4. Les filtres qui manquaient — ce qui existait, ce qui a été ajouté

| filtre | état avant | après |
|---|---|---|
| secteur, industrie | déjà là (GICS approximé) | inchangé |
| pays | déjà là (`country`, siège) | inchangé, + `country_incorporation` stocké |
| croissance du CA 3 et 5 ans | **déjà là** (`min_revenue_cagr_3y/5y`) | inchangé |
| capitalisation | catégorie textuelle seulement | **montant** (`min/max_market_cap`) |
| rendement du dividende | absent | **`min/max_dividend_yield`** |
| dette / capitalisation | absent (`lt_debt_to_equity` = dette/fonds propres) | **`max_debt_to_market_cap`** |
| SIC de la SEC | absent | **`sic`, `sic_division`** |
| scores de qualité | absents du screener | **`min_piotroski`, `min_altman_z2`, `min/max_roic`** |
| achats groupés d'initiés | inexistant | **`min_insider_buyers`, `min_insider_buy_value`** + route dédiée |

**La dette/capitalisation ne remplace pas `lt_debt_to_equity`.** Les deux ne
mesurent pas la même chose : le levier comptable ne dit rien du levier tel que
le marché le valorise, et la garde de signe sur les capitaux propres rend le
premier `null` chez 760 émetteurs là où le second reste lisible. C'est une
**expression SQL** et non une colonne, parce que ses deux termes viennent de
deux étapes d'ingestion : une colonne figée vieillirait à la vitesse de la
plus lente des deux. Le `CASE WHEN market_cap > 0` n'est pas du style —
sans lui, une capitalisation nulle fait **lever Postgres** en division par
zéro et rend le screener indisponible pour tous.

**Le SIC ne remplace pas le secteur.** Le GICS de FinanceDatabase est approximé
par la communauté ; le SIC est le classement que la SEC applique elle-même au
déposant, et c'est lui qui décide si l'Altman Z d'origine s'applique. Les deux
sont servis côte à côte. Source : `sub.txt` des **Financial Statement Data
Sets**, dont seule cette entrée est décompressée — 2,3 Mo sur une archive de
60 Mo qui contient un `num.txt` de 600 Mo. Trois trimestres unis couvrent
**6 352 émetteurs sur 6 985 (90,9 %)**, en 15 s.

---

## 5. Ce qui a été volontairement laissé de côté

- **Aucune heuristique d'invraisemblance.** Douze des treize rendements de
  dividende au-dessus de 50 % mesurés sont **réels** : ELME 894 %, AIV 226 %,
  NLOP 183 % — des distributions de liquidation de foncières, sans aucun
  split. Même arbitrage que le ROE de 649 % de HALO : `max_dividend_yield` est
  le levier offert à l'appelant, pas un écrêtage imposé. Le treizième, GMEX, ne s'explique pas par les divisions (voir D223
  plus haut) : il se relit au MCP après le prochain passage de `discovery_market`.
- **Pas de filtre Beneish** (5,6 % de couverture), pas de filtre sur le Z
  d'origine (0 % sans bloc de marché).
- **Pas de `q` dans l'outil MCP `screener`** : la recherche par nom sert un
  humain qui tape dans une barre, pas un agent qui sait déjà quel univers il
  veut.
- **Pas de plafond sur le Piotroski ni sur le Z″.** « Au plus 3 au Piotroski »
  n'est pas une question de découverte, c'est une liste de titres à éviter, et
  le dépôt ne sert pas de verdicts.

---

## 6. Migration — aucune, et c'est la propriété qu'on a cherchée

`discovery_metrics` est une table **neuve**. `init_db` appelle
`Base.metadata.create_all` au démarrage, qui crée les tables manquantes :
**le déploiement la crée tout seul, sans DDL manuel.**

Elle n'est **pas** dans `_RECREATED_WHEN_EMPTY`, exactement pour la raison qui
en écarte `financial_metrics` : son `refresh_*` la régénère, et une recréation
au boot masquerait une ingestion oubliée derrière une table vide mais neuve.

Pour la créer à la main (base sans l'application, ou rôle sans droit DDL au
boot), l'ordre exact est dans `docs/phase0/screener-discovery.md` §8.

**Ordre d'ingestion recommandé** — les étapes sont indépendantes, mais
`--stage bulk` exige l'archive :

```bash
python -m scripts.refresh_bulk_facts --keep-zip          # ~280 s, garde companyfacts.zip
python -m scripts.refresh_discovery_metrics --stage all --archive companyfacts.zip
```

Total mesuré pour les quatre étapes : **~15 min**, dont 9 pour l'étape
`market` (deux lectures de l'archive et 24 lots de cours).

---

## 7. Ce que ça change pour `/screener`

- **Deux LEFT JOIN** au lieu d'un. Sans borne active sur les colonnes de
  découverte, la présence de la jointure ne retire aucune ligne. Le
  `select_from(Universe)` explicite reste obligatoire : avec trois tables, une
  inférence de FROM ne produirait plus un produit cartésien mais **deux**,
  signalés en simple `SAWarning`.
- **`/screener/options` agrège les deux tables SÉPARÉMENT.** Mettre les
  colonnes de `discovery_metrics` dans l'agrégat existant joindrait 5 763 ×
  6 985 lignes et fausserait chaque `min`, `max` et `count` en silence.
- **Quatre dates de snapshot en plus** (`market_snapshot_date`,
  `quality_snapshot_date`, `classification_snapshot_date`,
  `insider_snapshot_date`), une par étape. Les fondre ferait passer un jeu
  d'initiés vieux d'un trimestre pour aussi frais que le cours du jour — c'est
  la faute que `metrics_snapshot_date` a déjà été créée pour éviter, un cran
  au-dessus.
- **422 avant tout travail sur une fourchette inversée.**
  `min_market_cap=1e10&max_market_cap=2e9` est du SQL valide qui ne matche
  rien : l'appelant lirait « aucune société entre 10 et 2 milliards », un
  fait, là où il a échangé deux bornes. La garde couvre aussi les fourchettes
  **antérieures** au chantier (`roe`, `current_ratio`), qui servaient une liste
  vide depuis toujours.
- **`null` n'est toujours pas `0`.** Un filtre de découverte actif écarte les
  émetteurs sans la métrique, et un test refuse par avance le « correctif »
  `COALESCE(dividend_yield, 0)` — qui ferait entrer toutes les sociétés sans
  dividende dans « rendement au plus 3 % ».

---

## 8. Points ouverts

1. **`market_cap_status = share_basis_unverified`** sur toute ligne jamais
   qualifiée par une passe avec archive. Un `--stage market` sans archive ne
   qualifie rien de neuf : il faut une passe avec `--archive` par trimestre.
2. **Un ancien déposant privé étranger passé au 10-K garde son ADR.** AKTX
   (Akari Therapeutics) dépose en `10-K` — ses faits portent `10-K` et `20-F` —
   mais son titre coté reste un ADR : il sort à **872 Md$**, ce qui est faux.
   La forme du dépôt ne suffit pas à reconnaître un ADR dans ce cas, et rien
   dans les companyfacts ne donne le ratio. Les bons de souscription et units à
   4-5 lettres qui ne partagent pas leur CIK avec une ligne plus courte
   échappent pour la même raison.
3. **Les doubles cotations perdent leur seconde ligne** : `GOOGL` n'a pas de
   capitalisation, `GOOG` l'a. C'est voulu (une société, une capitalisation),
   mais l'appelant qui filtre sur `GOOGL` ne la trouvera pas par
   `min_market_cap`.
4. **Le jeu d'initiés a un trimestre de retard** et la SEC ne publie pas plus
   vite. Un complément à la demande par `/insiders` reste le seul moyen de
   savoir ce qui s'est passé depuis.
5. **`financial_metrics` porte deux dates de snapshot** en production
   (2026-09-07 et 2026-08-18) : une ingestion a été partielle. Hors périmètre
   de ce chantier, mais elle se voit dans `metrics_snapshot_date`.
6. **Aucun index composite** n'a été créé. Les filtres de découverte portent
   sur 6 985 lignes ; si le périmètre s'élargit, c'est le premier levier.
