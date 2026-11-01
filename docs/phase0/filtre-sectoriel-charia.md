# Phase 0 — filtre sectoriel (lot 3) : le vocabulaire bouge, et son échec est muet

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** du lot 3 du bloc « Priorité absolue — équipe du fonds ». Il ne décide
rien, et il refuse explicitement de décider une chose (§7).

> Mesures du **2026-11-01**, rejouables par
> `python -m scripts.measure_sector_screen` (sous-mesures `taxonomies`,
> `derive`, `ecran`, `pieges`, `portefeuille`).
> Résultats bruts : `docs/phase0/filtre-sectoriel-mesures.json`.
> Deux sources, **aucune lecture de la base de production** : les 88 CSV de
> FinanceDatabase en cache — exactement ce que `scripts/refresh_universe.py`
> ingère — et l'API publique. Les trois faits qui exigent la clé partagée ont
> été relevés **par les outils MCP** le même jour (`screener_options`,
> `screener_global_options`) ; avec `FINTERMINAL_API_BASE` et
> `FINTERMINAL_API_KEY` posées, la mesure les relit elle-même.

**Ce que ce document n'est pas** : un verdict de conformité. Le statut charia
d'un titre se vérifie à la main sur Musaffa et vit dans `halal_status` ; aucune
ligne de ce lot ne le calcule. L'écran **financier** d'AAOIFI (dette et revenus
illicites rapportés à la capitalisation) n'est pas non plus dans ce périmètre :
il demande des montants, pas une étiquette d'activité.

---

## 1. Il y a QUATRE vocabulaires d'activité servis, pas deux ni trois

Le lot 3 annonce couvrir « les DEUX taxonomies servies : FMP et Yahoo ». La
Phase 0 commune (`equipe-fonds.md` §5) en avait compté **trois**. Il y en a
**quatre**, et la quatrième est la seule qui vienne d'un régulateur.

| vocabulaire | secteurs | industries | couverture mesurée | provenance |
|---|---:|---:|---|---|
| FinanceDatabase (`universe.sector/industry`) | **11** | **75 en amont**, 69 servies | **94,55 %** des lignes amont portent une industrie | GICS **approximé par la communauté** |
| Yahoo (`/screener/global`) | 11 | **89 utilisables + 56 déclarées vides** | — | API interne Yahoo, sans contrat |
| FMP + Yahoo (`/profile`) | — | libellés propres | 13 fiches sur 14 symboles suivis | fournisseur |
| **SIC (SEC)** — `discovery_metrics.sic` | **9 divisions présentes** | code à **4 chiffres** | **6 353 émetteurs** | **la SEC classe le déposant elle-même** |

Le SIC était déjà ingéré (étape `classification` de
`refresh_discovery_metrics`, à partir de `sub.txt`), déjà indexé, déjà filtrable
dans le screener US par `sic_division`, et déjà servi à côté du GICS avec le
commentaire qui dit pourquoi les deux cohabitent. **Le lot 3 n'a pas à créer sa
source : il a à choisir laquelle mord où.**

Sa limite est sa couverture : **6 353 émetteurs**, c'est-à-dire les déposants US
XBRL, contre 114 935 lignes d'univers portant une industrie GICS. Le SIC est
donc *précis mais étroit*, le GICS *large mais approximé* — et c'est cet
arbitrage-là que le lot doit écrire, pas un autre.

---

## 2. LA MESURE QUI DÉCIDE : le vocabulaire d'industrie a été RÉÉCRIT en trois mois

Entre l'instantané servi en production (**2026-08-02**) et l'amont du
**2026-11-01** :

| | mesure |
|---|---:|
| industries servies par `/screener/options` | **69** |
| industries présentes en amont aujourd'hui | **75** |
| libellés servis **qui n'existent plus** en amont | **39** |
| libellés **apparus** en amont | **45** |
| secteurs servis / en amont | 11 / 11 |
| **les 11 secteurs sont-ils identiques ?** | **OUI** |

Quelques renommages, pour que l'ampleur se voie :

| servi en production | amont aujourd'hui | lignes |
|---|---|---:|
| `Hotels, Restaurants & Leisure` | `Hospitality & Leisure` | 2 749 |
| `Consumer Finance` | `Consumer Lending` | 1 062 |
| `Thrifts & Mortgage Finance` | `Mortgage Finance` | 226 |
| `Metals & Mining` | `Mining & Metals` | **11 228** |
| `Oil, Gas & Consumable Fuels` | `Oil, Gas & Fuels` | 4 142 |
| `Industrial Conglomerates` | `Conglomerates` | 730 |
| `Interactive Media & Services` | `Internet Media & Services` | 830 |
| `Food & Staples Retailing` | `Grocery & Drug Retail` | 972 |
| `Equity Real Estate Investment Trusts (REITs)` | **éclaté en 8 libellés** | 1 923 |

**Et l'échec est MUET.** Un libellé qui n'existe plus ne rapproche aucune
ligne : une table d'écran écrite contre les libellés servis cesserait d'écarter
les banques au prochain `refresh_universe` **sans qu'aucune erreur ne soit
levée**. Mesuré sur la table candidate du §3 : **8 de ses 19 libellés sont déjà
morts, soit 42,11 %** — dont `Hotels, Restaurants & Leisure`,
`Consumer Finance`, `Thrifts & Mortgage Finance` et
`Mortgage Real Estate Investment Trusts (REITs)`, c'est-à-dire **quatre des
cinq libellés de la catégorie `finance_a_interet`**.

C'est la même famille de défaut que trois autres du dépôt, et aucun n'avait été
trouvé par relecture : l'ISIN amont qui disparaîtrait sans `EXPECTED_COLUMNS`,
le `SC 13` de la SEC renommé `SCHEDULE 13` (zéro dépôt après novembre 2024), et
le flux HICP de la BCE arrêté à 2025-12. **Trois conséquences pour le lot, dans
cet ordre de priorité :**

1. **l'axe stable est le SECTEUR** (11, identiques), pas l'industrie ;
2. **toute table keyée sur un libellé d'industrie doit se VÉRIFIER** : un
   libellé de l'écran qui ne rapproche plus aucune ligne est une erreur
   d'ingestion, pas un résultat. Même forme que l'extracteur OHCHR, qui se
   vérifie contre 214 et non contre ce qu'il lit ;
3. **le SIC ne dérive pas** : c'est une nomenclature réglementaire figée depuis
   1987, et c'est son principal avantage sur les deux autres.

---

## 3. Ce que la table d'activités candidate attrape

La table est dans `scripts/measure_sector_screen.py` (`GICS_INDUSTRIES`,
`YAHOO_INDUSTRIES`, `SIC_CODES`) avec **trois niveaux**, et c'est le niveau du
milieu qui compte :

- `interdite` : le libellé ne désigne **que** l'activité en cause ;
- `a_verifier` : le libellé **mélange** des activités dont une seule est en
  cause — il ne tranche jamais seul ;
- absent : rien à dire.

Sur les **114 935 lignes** amont qui portent une industrie :

| niveau | lignes | part |
|---|---:|---:|
| `interdite` | **6 072** | **5,28 %** |
| `a_verifier` | **19 142** | 16,66 % |

Détail des plus gros libellés retenus : `Capital Markets` 7 380 (à vérifier),
`Banks` **4 216** (interdite), `Food Products` 3 051, `Pharmaceuticals` 3 382,
`Insurance` **1 680** (interdite), `Entertainment` 1 556, `Media` 1 439,
`Beverages` 1 015, `Aerospace & Defense` 1 001, `Tobacco` **176** (interdite).

**Côté screener mondial, la Phase 0 commune peut être précisée** : sur les 22
libellés de la table Yahoo, ceux qui sont réellement **filtrables** incluent
`Gambling`, `Resorts & Casinos`, `Tobacco`, `Credit Services`,
`Mortgage Finance`, `Insurance Brokers`, `Asset Management`, `Capital Markets`
et `Financial Conglomerates`. Ce qui n'est **pas** filtrable est précis :
`Banks Diversified`, `Banks Regional`, les cinq `Insurance *` et les trois
`Beverages - *` sont dans les 56 libellés **déclarés mais vides**. Donc le
screener mondial sait écarter les casinos et le crédit à la consommation, mais
**pas une banque de dépôt ni un brasseur**.

---

## 4. Trois pièges mesurés, et le premier condamne le filtre utilisé seul

### 4.1 La finance islamique est classée « Banks », donc un filtre sectoriel l'écarte

**28 lignes** d'univers portent dans leur **nom** « Islamic », « Takaful »,
« Shariah » ou « Islami ». Leur industrie :

| industrie | lignes |
|---|---:|
| `Banks` | 13 |
| `Insurance` | 7 |
| (vide) | 6 |
| `Real Estate Development & Services` | 1 |
| `Capital Markets` | 1 |

**20 de ces 28 lignes sont écartées par un libellé `interdite`** — Dubai Islamic
Bank, Qatar Islamic Bank, Qatar International Islamic Bank, Abu Dhabi Islamic
Bank/Egypt, Faisal Islamic Bank of Egypt, Al Khaleej Takaful, Qatar Islamic
Insurance Group… c'est-à-dire **exactement les établissements dont l'activité
est conforme par construction**.

Le filtre sectoriel est donc, pour cette population, **un faux positif à
100 %**. Et le repérage par le nom ne corrige rien : il attraperait 28 lignes
sur un univers de 127 143, et une banque islamique qui ne le dit pas dans son
nom resterait écartée. Conséquence pour le lot : **le filtre écarte des
CANDIDATS d'une présélection, il ne qualifie JAMAIS un titre**, et le chemin de
rattrapage est le statut saisi à la main — qui existe déjà.

### 4.2 Les libellés qui mélangent portent plus de lignes que ceux qui tranchent

19 142 lignes en `a_verifier` contre 6 072 en `interdite` : **le douteux pèse
trois fois le net**. `Capital Markets` (7 380) range la bourse et le courtier
avec le gestionnaire d'actifs ; `Hospitality & Leisure` (2 749) range le casino
avec la chaîne de restauration ; `Food Products` (3 051) range le charcutier
avec le producteur de riz. C'est ici que le SIC gagne, et c'est mesurable sur sa
nomenclature : 2082 (malt beverages) se distingue de 2086 (bottled soft
drinks), 5813 (drinking places) de 5812 (eating places), 7993 (coin-operated
amusement) de 7011 (hotels).

### 4.3 6 624 lignes n'ont AUCUNE industrie — et un filtre n'a rien à en dire

**5,45 %** des lignes amont, dont 2 190 sans pays non plus, 957 américaines,
634 sud-coréennes, 409 indiennes. Elles doivent sortir en `inconnu`, **jamais
en « rien à signaler »** : c'est la doctrine `null ≠ 0` appliquée à une
étiquette. (La Phase 0 commune annonce 86,69 % de couverture sur
`universe` ; cette mesure en annonce 94,55 % **sur l'amont**. Les deux sont
justes et ne comptent pas la même chose — `universe` garde les lignes que
l'amont a retirées depuis, et les 128 lignes `b3_listed` n'ont pas de GICS.)

---

## 5. Ce que le filtre dirait des lignes réellement détenues

| symbole | présent en amont | industrie | niveau |
|---|---|---|---|
| `RIO` | oui | `Mining & Metals` | — |
| `EOG` | oui | `Oil, Gas & Fuels` | — |
| `VOXR` | oui | `Mining & Metals` | — |
| `CRWD` | oui | `Software` | — |
| `NVO` | oui | `Pharmaceuticals` | **`a_verifier`** |
| `AIXA` | **non** | — | — |

Cinq lignes sur six ne déclenchent rien. `NVO` sort en `a_verifier` et **pas en
exclu** : c'est le comportement voulu — l'industrie pharmaceutique mélange des
activités dont certaines seulement sont en cause, et trancher ici serait rendre
le verdict que ce lot refuse de rendre.

`AIXA` **n'existe pas en amont** (c'est `AIXA.DE` qui y est), ce qui confirme le
§5 de la Phase 0 commune par un autre chemin : le filtre n'aurait **aucune
étiquette** pour une ligne ouverte du portefeuille. Un filtre muet sur une ligne
détenue doit le dire, pas la laisser passer pour propre.

---

## 6. Ce que cette Phase 0 n'a PAS mesuré

- **la distribution réelle des codes SIC à 4 chiffres** : les lectures directes
  de la base de production sont refusées à cette session, et l'API ne sert que
  la DIVISION (`sic_division`, lettre A à J). Le détail par code viendra du
  `sub.txt` de la SEC, le même fichier que l'ingestion lit déjà ;
- **le désaccord GICS / SIC sur un même symbole** : il faut les deux colonnes
  dans la même requête, donc la base ;
- **la part de revenus illicites** d'une société mixte — ce n'est pas une
  étiquette, c'est l'écran financier, hors périmètre (cf. l'en-tête) ;
- **la stabilité du vocabulaire Yahoo** : un seul relevé, aucune comparaison
  entre deux dates. Le §2 montre que l'hypothèse de stabilité est à mesurer, pas
  à supposer.

---

## 7. Ce que cette Phase 0 refuse de décider

**La liste des activités en cause est un arbitrage du product owner, pas d'un
agent.** Les trois tables de `measure_sector_screen.py` sont des **candidates
mesurées**, écrites pour chiffrer ce que chaque choix coûte en lignes — pas pour
être appliquées. Deux raisons, et la seconde est une règle du dépôt :

1. le classement d'une activité relève d'un référentiel religieux
   (l'écran d'activités d'AAOIFI), que ce dépôt ne redéfinit pas ;
2. **aucun verdict de conformité n'est rendu par le code** : Musaffa est
   vérifié à la main, et `halal_status` est la seule table qui porte un statut.

Ce que le lot peut faire sans trancher : servir **l'étiquette publiée**, la
**catégorie d'activité** qu'elle déclenche, le **niveau** (`interdite` /
`a_verifier` / `inconnu`) et le **vocabulaire** dont la décision vient — puis
laisser l'appelant décider. C'est la forme de `/exclusions/check`, qui sert
l'appartenance à une liste publiée et jamais un jugement.
