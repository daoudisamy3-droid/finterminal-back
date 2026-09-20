# Capitalisation brésilienne — les mesures du chantier

**Date : 2026-09-20.** Branche `feat/b3-market-cap`, base `main` à `44df9bc`.

**LECTURE SEULE de bout en bout.** Aucun `INSERT`, `UPDATE`, `DELETE`, aucun
`create_all`, aucun `ALTER TABLE`. Les deux seules écritures de cette session
sont des fichiers : `tests/fixtures/b3/` et les documents. Les lectures de la
base de production passent par un moteur ouvert à la main (`engine.connect()`),
jamais par `app.db.init_db`.

Décision : `docs/b3-market-cap.md`. Les deux mesures amont sont
`docs/phase0/b3-api.md` (la surface de l'API, les trois faux verts) et
`docs/phase0/b3-univers-capitalisation.md` (le trou d'univers, le change, ce que
ça débloquerait).

Ce qui se rejoue :

| commande | ce qu'elle mesure |
|---|---|
| `python -m scripts.measure_b3_market_cap perimetre --out <f>` | le périmètre, les racines, les classes préférentielles partagées |
| `python -m scripts.measure_b3_market_cap faux-verts --out <f>` | les quatre racines inventées, et ce que B3 en dit |
| `python -m scripts.refresh_b3_market_cap --dry-run --dump <dir>` | **l'entonnoir complet**, ligne par ligne, taux et témoin compris, sans écrire nulle part |
| `python -m scripts.extract_b3_fixtures` | refige les fiches B3 et les taux BCE réels des tests |

---

## Résumé — les huit nombres qui tranchent

1. **421** lignes d'action vivantes sur BVMF (306 ON + 115 PN), **328** racines.
2. **305** reçoivent une capitalisation (920,0 Md $) ; **116** sont refusées,
   chacune avec sa raison servie — dont **60 refus STRUCTURELS** invariants
   d'une passe à l'autre.
3. **118 des lignes servies** appartiennent à un émetteur multi-classes : ce
   sont exactement celles que recopier le `marketCap` de yfinance aurait
   faussées. Ce sont aussi celles qui n'ont **aucun témoin** pour corroborer
   leur décompte d'actions.
4. **La garde à deux témoins ne suffit pas, et c'est mesuré** : `EMBR`
   (« EMBRAST ») les passe tous les deux. Il en faut **quatre**.
5. Le quatrième témoin — le CNPJ contre l'index CVM — rend **313 couples, 313
   concordants, 0 désaccord**. Il n'arbitre rien aujourd'hui.
6. **627 requêtes B3 par exécution, 0 échec**, latence médiane **0,23 s** ;
   421 cours yfinance en **34,7 s** à 8 fils.
7. Le taux BCE est résolu **par ligne** : 229 lignes au fixing du 2026-09-16,
   75 au 2026-09-18, 1 au 2026-09-03 — les deux jambes du même jour à chaque
   fois.
8. La bande du corroborateur est **mesurée** : 159 lignes sur 160 entre 0,918
   et 1,108, **rien entre 0,11 et 0,91**, une seule à 0,054.

---

## 1. LE PÉRIMÈTRE — 421 lignes, et trois refus de nature

`scripts/measure_b3_market_cap.py perimetre`, sur la base de production.

| | |
|---|---:|
| lignes BVMF en base | **1 454** |
| dont vivantes (`delisted = false`) | **1 394** |
| **lignes d'action (ON + PN)** | **421** |
| racines distinctes | **328** |
| dont portant déjà des ratios CVM | **313** |
| lignes `.SA` déjà présentes dans `discovery_metrics` | **0** |

Découpage par suffixe du code de négociation :

| famille | suffixe | lignes vivantes |
|---|---|---:|
| **action ordinaire (ON)** | `3` | **306** |
| **action préférentielle (PN)** | `4` à `8` | **115** |
| BDR (certificat de titre étranger) | `31`-`35`, `39` | 670 |
| unit / part de fonds | `11` | 271 |
| droit, reçu, autre | `10`, `12`, `13` | 11 |
| code non reconnu | — | 21 |

**Les trois exclusions sont des refus de NATURE, pas des trous** : un BDR est le
certificat d'un titre étranger dont la capitalisation appartient à l'émetteur
étranger, une unit est un panier d'ON et de PN dont B3 ne publie pas la
composition, un droit n'est pas un capital.

### 1.1 Le piège de la racine à quatre CARACTÈRES

Une première passe a lu la racine comme `[A-Z]{4}` et a rendu **420** lignes au
lieu de 421. La manquante est **`B3SA3`** — la bourse elle-même, dont la racine
porte un chiffre. Une ligne perdue en silence, sans aucune erreur, sur la
huitième capitalisation du pays. La regex est `[A-Z0-9]{4}`, et un test
l'épingle.

### 1.2 Les 12 racines à deux classes préférentielles

B3 publie **un seul** `numberPreferredShares` par émetteur, pour toutes ses
classes préférentielles confondues.

| racine | lignes PN vivantes |
|---|---|
| `BRGE` | `BRGE5.SA`, `BRGE8.SA` |
| `BRKM` | `BRKM5.SA`, `BRKM6.SA` |
| `BRSR` | `BRSR5.SA`, `BRSR6.SA` |
| `CEBR` | `CEBR5.SA`, `CEBR6.SA` |
| `CEPE` | `CEPE5.SA`, `CEPE6.SA` |
| `CESP` | `CESP5.SA`, `CESP6.SA` |
| `CRPG` | `CRPG5.SA`, `CRPG6.SA` |
| `CSRN` | `CSRN5.SA`, `CSRN6.SA` |
| `EQPA` | `EQPA5.SA`, `EQPA7.SA` |
| `SOND` | `SOND5.SA`, `SOND6.SA` |
| `UNIP` | `UNIP5.SA`, `UNIP6.SA` |
| `USIM` | `USIM5.SA`, `USIM6.SA` |

**24 lignes.** Attribuer le total à chacune compterait le même capital deux
fois ; le répartir demanderait une proportion que B3 ne publie pas. Elles sont
refusées sous `preferred_share_count_shared_between_classes` — 22 y arrivent
effectivement, les 2 autres étant déjà refusées pour un motif plus structurel.

**La ligne ON de ces émetteurs n'est PAS concernée** : `USIM3` est servie,
`USIM5` et `USIM6` ne le sont pas. Il n'y a qu'une classe ordinaire.

---

## 2. LES GARDES — deux témoins ne suffisent pas, et c'est mesuré

### 2.1 Le fait fondateur, reproduit

`scripts/measure_b3_market_cap.py faux-verts`, quatre racines demandées :

| racine demandée | `codeCVM` | `code` servi | `tradingName` | actions | les deux témoins |
|---|---|---|---|---:|---|
| `QQQQQQ` | `0` | `QQQQ` | ETF QQQQ | 30.000 | refusée |
| `ZZZZ` | `0` | `ZZZZ` | ISIN GENERIC | 2 | refusée |
| `XXXX` | `0` | `XXXX` | RCS | 1 | refusée |
| **`EMBR`** | **`917848`** | **`EMBR`** | **EMBRAST** | **0** | **PASSENT** |

Les trois premières reproduisent exactement `docs/phase0/b3-api.md` §4.4.
**La quatrième est neuve, et c'est le résultat qui a changé le code.**

### 2.2 `EMBR` passe les deux témoins, et la question n'est pas théorique

`EMBR` est une racine **réelle** : « EMBRAST INDÚSTRIA E COMÉRCIO », `codeCVM`
917848. La fiche porte donc un code CVM valide **et** le `code` demandé — les
deux témoins du §4.4 de la mesure amont passent tous les deux.

Et la ligne existe chez nous : **`universe` porte `EMBR3.SA` sous le nom
« Embraer S.A. », non radiée**, héritée du `SAO.csv` de FinanceDatabase avec
l'ISIN de l'**ADR** (`US29082A1079`). Embraer cote en réalité `EMBJ3`
(`BREMBJACNOR1`), et c'est bien sous `EMBJ3.SA` que `cvm_financial_metrics` la
connaît.

**Ce n'est pas une contradiction de l'arbitrage, c'en est la limite** : la garde
à deux témoins reste obligatoire et attrape les trois faux verts ; elle ne voit
pas une racine qui existe et appartient à quelqu'un d'autre.

Ce qui ferme le cas est un troisième contrôle **dans la donnée** :
`stockCapital: "0,00"` et `totalNumberShares: "0"`. Une société sans aucune
action n'est pas l'émetteur d'une ligne cotée. `EMBR3.SA` sort donc en
`b3_issuer_not_corroborated`, et non en `price_unavailable` — les deux seraient
vrais, seul le premier dit la cause.

### 2.3 Le troisième témoin, et ses deux cas

`GetDetail(codeCVM)` déclare les codes de négociation de l'émetteur. Confronté
aux 421 lignes du périmètre :

| verdict | lignes |
|---|---:|
| **confirmé** — notre code figure dans `GetDetail` | **316** |
| **silencieux** — `GetDetail` ne déclare AUCUN code | **69** |
| **contredit** — `GetDetail` déclare d'autres codes, pas le nôtre | **2** |
| fiche déjà refusée par les deux témoins en amont | 34 |

**Les deux contredits sont deux vraies prises :**

- **`JBSS3`** — B3 dit que l'émetteur est « JBS N.V. » et ne déclare plus que
  **`JBSS32`**, un BDR. Deuxième témoin indépendant : yfinance ne sert plus rien
  sur `JBSS3.SA` (`docs/phase0/b3-univers-capitalisation.md` §2.1 le compte
  parmi ses deux seuls échecs). La ligne aurait reçu les 868 204 227 actions que
  B3 attribue à JBS N.V.
- **`PNVL4`** — DIMED ne déclare plus que `PNVL3`. La ligne préférentielle
  aurait reçu un `numberPreferredShares` pour une classe que la place ne cote
  plus.

**Le silence n'est PAS une contradiction, et le refuser coûterait 69 lignes.**
COSERN (`CSRN3`) et PETTENATI (`PTNT3`) sont dans ce cas et sont des émetteurs
réels : leur `GetDetail` rend un nom et un CNPJ, mais aucun code. Confondre « la
source dit non » et « la source ne dit rien » est exactement ce que la doctrine
`null ≠ 0` interdit partout ailleurs.

### 2.4 Le quatrième témoin — deux autorités, zéro désaccord

`cvm_financial_metrics.cnpj` vient d'un appariement à deux autorités déjà
vérifié (`docs/cvm-bresil.md` §6). Confronté au CNPJ que `GetDetail` déclare :

| | lignes |
|---|---:|
| **confirmé par `GetDetail` ET CNPJ concordant** | **313** |
| confirmé par `GetDetail`, aucune ligne CVM à confronter | 3 |
| contredit par `GetDetail`, aucune ligne CVM | 2 |
| `GetDetail` silencieux, aucune ligne CVM | 69 |
| **désaccords de CNPJ** | **0** |

**La corrélation est parfaite : les 69 lignes au `GetDetail` silencieux sont
exactement celles qui n'ont aucun enregistrement CVM.** Le contrôle de CNPJ
n'arbitre donc rien aujourd'hui — et c'est précisément la raison de l'écrire
maintenant, pendant qu'il est gratuit, plutôt que le jour où il faudra trancher
une vraie donnée (`docs/screener-bresil.md` §3.3, même argument).

Le zéro-remplissage à 14 chiffres est repris tel quel du chantier CVM : B3 sert
le CNPJ de Banco do Brasil comme `191`, la CVM comme `00.000.000/0001-91`.

---

## 3. L'ENTONNOIR COMPLET — 306 servies, 115 refusées

`python -m scripts.refresh_b3_market_cap --dry-run --dump <dir>`, au 2026-09-20.

| statut servi | lignes | stable ? | ce qu'il dit |
|---|---:|---|---|
| **`computed`** | **305** | non | capitalisation servie, en dollars |
| `price_unavailable` | 56 | **non** | yfinance ne sert aucune clôture sur douze mois |
| `b3_issuer_not_corroborated` | **37** | **oui** | les quatre témoins ne concordent pas |
| `preferred_share_count_shared_between_classes` | **22** | **oui** | un seul compte PN pour deux classes |
| `share_count_contradicted_by_market_cap` | **1** | **oui** | `JFEN3`, décompte démenti d'un facteur 18,6 |
| **total** | **421** | | |

Somme des 305 capitalisations servies : **920,0 Md USD**.

**LES DEUX MOITIÉS DU REFUS NE SE LISENT PAS PAREIL.** Les **60 refus
structurels** (37 + 22 + 1) tiennent à ce que B3 déclare : ils sont
**invariants d'une passe à l'autre** : 37 et 22 sur les cinq exécutions du
2026-09-20, et 1 sur les trois où le contrôle du décompte existait. Les 56 refus
faute de cours
tiennent à la couverture yfinance du moment : **322 lignes servies sur 421 à
quatre passes sur cinq, 291 à la cinquième**, dans la même journée.

**La cause de la passe à 291 n'est PAS établie**, et il faut le dire parce que
l'explication commode était fausse : la passe qui demandait un témoin sur les
421 lignes au lieu des 195 utiles a servi **322** cours comme les autres. Le
volume de requêtes n'explique donc rien. C'est une propriété du job et de la
source, pas du chantier, et elle est au point ouvert n° 5 de la décision.

Les dix premières :

| ligne | capitalisation servie |
|---|---:|
| `PETR3.SA` | 78,00 Md $ |
| `VALE3.SA` | 63,10 Md $ |
| `PETR4.SA` | 51,59 Md $ |
| `ITUB3.SA` | 51,05 Md $ |
| `ABEV3.SA` | 47,12 Md $ |
| `ITUB4.SA` | 44,89 Md $ |
| `WEGE3.SA` | 41,91 Md $ |
| `BPAC3.SA` | 33,75 Md $ |
| `BBAS3.SA` | 25,34 Md $ |
| `ITSA4.SA` | 20,35 Md $ |

---

## 4. POURQUOI PAS LE `marketCap` DE YFINANCE — le recoupement

### 4.1 Les lignes concernées sont comptées

**118 des 306 lignes servies appartiennent à un émetteur multi-classes** (81
racines portent une ON et une PN vivantes). Ce sont exactement les lignes que
recopier `marketCap` aurait faussées — l'homologue de la mesure amont, qui en
comptait 137 sur son périmètre de 324.

### 4.2 Le recoupement, multi-classes et mono-classe

`marketCap` de yfinance converti au même taux, contre la somme des deux lignes
servies :

| émetteur | somme de nos deux lignes | `marketCap` converti | rapport |
|---|---:|---:|---:|
| PETR3 + PETR4 | 129,60 Md $ | 134,04 Md $ | 0,967 |
| ITUB3 + ITUB4 | 95,94 Md $ | 99,51 Md $ | 0,964 |
| BBDC3 + BBDC4 | 35,37 Md $ | 32,50 Md $ | 1,088 |
| GGBR3 + GGBR4 | 9,32 Md $ | 8,32 Md $ | 1,120 |
| ITSA3 + ITSA4 | 31,02 Md $ | 30,93 Md $ | 1,003 |

Et sur les mono-classes, ligne contre `marketCap` :

| ligne | notre capitalisation | `marketCap` converti | rapport |
|---|---:|---:|---:|
| `VALE3.SA` | 63,10 Md $ | 60,80 Md $ | 1,038 |
| `ABEV3.SA` | 47,12 Md $ | 46,17 Md $ | 1,021 |
| `WEGE3.SA` | 41,91 Md $ | 42,30 Md $ | 0,991 |
| `BBAS3.SA` | 25,34 Md $ | 25,79 Md $ | 0,983 |
| `B3SA3.SA` | 17,27 Md $ | 17,06 Md $ | 1,013 |

**C'est le contraste qui prouve la règle.** Sur un mono-classe, notre ligne et
le `marketCap` disent la même chose à 4 % près. Sur un multi-classes, il faut
**additionner nos deux lignes** pour retrouver le `marketCap` — donc chaque
ligne prise seule en est très loin : `PETR4` pèse 51,59 Md $ quand le
`marketCap` servi sur cette même ligne annonce 129,03 Md $, soit **un facteur
2,5 sur la ligne la plus échangée du pays**.

**Un écart de 3 à 12 % subsiste sur les sommes**, et il n'est pas masqué : nos
comptes d'actions sont ceux de B3, ceux de Yahoo sont pris à une autre date. La
mesure amont l'avait déjà chiffré par émetteur (VALE à 1,043, SUZB à 1,026).
C'est un écart d'instantané, pas de définition.

---

## 4.3 LE TÉMOIN DU DÉCOMPTE — une bande mesurée, un seul refus

B3 ne date pas son décompte. Là où l'émetteur n'a qu'**une** catégorie
d'actions — lu dans la donnée, pas déduit de notre univers : le compte de la
catégorie cotée vaut le `totalNumberShares` — le `marketCap` de yfinance porte
la même société que notre ligne et sert de témoin.

Quotient pris **avant conversion**, donc le change ne peut pas en être la
cause. Sur les **160 lignes corroborables** :

| bande de `(cours × actions B3) / marketCap` | lignes |
|---|---:|
| < 0,10 | **1** |
| 0,10 → 0,90 | **0** |
| 0,90 → 0,96 | 3 |
| 0,96 → 1,04 | **134** |
| 1,04 → 1,10 | 19 |
| 1,10 → 1,25 | 3 |
| ≥ 1,25 | **0** |

**L'écart légitime maximal vaut 11 %** (0,918 sur `MEAL3`, 1,108 sur `LPSB3`),
et il n'y a **rien entre 0,11 et 0,91**. La bande retenue — **]0,5 ; 2,0[** —
est 4,5 fois plus large que l'écart légitime et attrape le plus petit split qui
existe, le facteur 2.

**Elle écarte exactement une ligne :** `JFEN3`, à **0,0538**. B3 lui attribue
**2 560 549 actions** pour un `stockCapital` de **3 095 855 579,15 BRL**, soit
1 209 BRL par action sur une ligne qui cote **0,43**. Le contrôle de cohérence
du product owner est tenu : la borne écarte **1** ligne, très loin des 41 à
split connu — donc elle ne refuse pas sur le calendrier.

**261 lignes n'ont AUCUN témoin** : un émetteur à deux catégories a un
`marketCap` qui couvre ses deux lignes, et le comparer à une seule rendrait 0,4
ou 0,6 sur des lignes justes. Servies non corroborées, et nommées comme telles.

Le témoin n'est demandé qu'aux **195 lignes** qui peuvent en avoir un, et pas
aux 421 : une requête payée pour un nombre qu'on jetterait, sur une source dont
la couverture se dégrade quand on la pousse.

---

## 5. LE CHANGE — un taux PAR LIGNE, et deux jambes du même jour

La BCE ne publie pas de série USD/BRL. Les deux jambes viennent du **même flux
`EXR`**, à une lettre de clé près, et sont prises **à la même date de fixing**.

| | 2026-09-16 | 2026-09-17 | 2026-09-18 |
|---|---:|---:|---:|
| `EXR.D.USD.EUR.SP00.A` (USD pour 1 EUR) | 1,1537 | 1,1481 | 1,1460 |
| `EXR.D.BRL.EUR.SP00.A` (BRL pour 1 EUR) | 5,9368 | 5,8905 | 5,8857 |
| **USD pour 1 BRL** | 0,1943303 | 0,1949240 | **0,1947092** |

Le 0,194709 du 2026-09-18 reproduit exactement la mesure amont
(`docs/phase0/b3-univers-capitalisation.md` §2.2).

**LE TAUX EST RÉSOLU PAR LIGNE, À LA DATE DE SA CLÔTURE.** Une passe ne porte
pas une seule date : mesuré le 2026-09-20, les taux réellement servis sont

| fixing servi | lignes |
|---|---:|
| 2026-09-16 | **229** |
| 2026-09-18 | **75** |
| 2026-09-03 | **1** |

Un taux unique — celui du jour d'ingestion — aurait daté les 229 premières de
deux jours de trop : **0,19 %**. Petit devant le facteur 5,14 que la conversion
corrige, mais connu, et gratuit à supprimer puisque la série entière est déjà
chargée.

**L'alignement a révélé un défaut que le taux unique cachait.** `SHOW3.SA`,
close au 2026-09-03, sortait en `fx_rate_unavailable` : la fenêtre demandée à
la BCE partait du jour d'ingestion moins 15 jours, soit le 2026-09-05. Le
fixing existait, on ne l'avait pas demandé. La fenêtre part désormais de la
clôture la plus **ancienne** du lot — 23 fixings communs au lieu de 10.

**Un croisement entre deux jours fabriquerait un taux qui n'a jamais existé.**
La BCE ne publie ni le week-end ni les jours fériés TARGET, et les deux séries
ne manquent pas forcément les mêmes jours ; la résolution cherche donc la
dernière date où **les deux** publient, et sert cette date à côté du taux.

Le coût de la généralisation, mesuré : `FX_EURUSD_SERIES` devient
`FX_REFERENCE_SERIES = "EXR.D.{currency}.EUR.SP00.A"`. **Parseur inchangé, forme
de cache inchangée, TTL inchangé**, et la clé de cache de l'EUR/USD ne bouge pas
d'un caractère (`Cache.build_key` uppercase ses parts, donc `"eur" + "usd"` rend
le `EURUSD` d'avant). Le dépôt ne bumpe pas un cache dont le contenu ne change
pas.

### 5.1 Ce que la conversion à l'écriture évite

`discovery_metrics.market_cap` est servi sous la clé `market_cap_usd`, et le
front épingle le `$` **sur le nom du champ** (`peersSelection.js`, raisonnement
écrit dans le fichier). Y écrire des réaux afficherait « $ 264 Md » pour une
ligne qui en vaut 51,6 — **le défaut `RIO.L`, à un facteur 5,14 près**.

---

## 6. LE COÛT, MESURÉ

| étape | volume | durée |
|---|---:|---:|
| périmètre (2 `SELECT`) | 1 454 + 512 lignes | < 1 s |
| **B3** (328 `supplement` + 299 `detail`) | **627 requêtes** | ~5 min |
| cours yfinance, 8 fils | 421 séries + **195 témoins** | **34 s** |
| change BCE | 2 requêtes | < 1 s |

Côté B3 : **627 requêtes par exécution, 0 erreur réseau, 0 HTTP 5xx, 0 HTTP
429** — et **632 requêtes sur la session de mesure**, sondes de faux verts
comprises, toutes servies. Latence médiane **0,232 s**, maximum **13,65 s** :
une seule réponse très lente, absorbée par le `timeout` de 30 s. Aucun en-tête de quota, comme
mesuré en amont : le nombre d'appels est journalisé à chaque exécution parce
qu'aucune réponse ne le dira.

Côté yfinance : **322 lignes servies sur 421**, **322 en `BRL`**, **322
`instrumentType: EQUITY`**, zéro autre devise. Les 99 muettes sont des tickers
morts que l'univers porte encore. Deux dates de clôture cohabitent dans la même
passe — 246 lignes au 2026-09-16 et 75 au 2026-09-18 : **c'est pourquoi
`price_date` est écrit par ligne** et non déduit du jour de l'instantané.

**41 des 421 lignes ont connu un split sur douze mois**, cohérent avec la
fréquence 2,7 fois supérieure à celle du périmètre américain mesurée en amont.
Aucun facteur de split n'est appliqué ici, et la raison est au §7.

---

## 7. CE QUI N'A PAS ÉTÉ MESURÉ, ET CE QUI RESTE OUVERT

1. **La fréquence de mise à jour du décompte d'actions chez B3.** La mesure
   amont l'avait déjà nommée non mesurée ; elle le reste. Conséquence assumée :
   `shares_as_of` est servi **`null`**, et `split_factor_since_shares` aussi —
   un facteur suppose une base de départ datée, et il n'y en a pas. Le risque
   résiduel est un split survenu entre la mise à jour interne de B3 et la
   séance servie ; il n'est **pas** borné ici.
2. **Le taux est celui de l'instantané, pas celui de la séance de chaque
   ligne.** Les 246 lignes closes au 2026-09-16 portent le fixing du
   2026-09-18 : l'écart entre les deux taux vaut **0,19 %**, contre le facteur
   5,14 que la conversion corrige. C'est l'arbitrage tel qu'il a été tranché ;
   l'alignement par ligne est possible sans une requête de plus et reste ouvert.
3. **Les 99 lignes muettes chez yfinance n'ont pas été recoupées une par une**
   contre B3 : 37 sont déjà refusées comme émetteur non corroboré, les autres
   sortent en `price_unavailable`. Savoir lesquelles sont réellement radiées
   demanderait l'annuaire B3 complet, hors périmètre.
4. **La couverture au-delà des 421 lignes d'action.** Les 670 BDR et 271 parts
   de fonds ne sont pas mesurés, et ne recevront pas de capitalisation.
5. **Les 60 lignes BVMF cachées par un `delisted` faux** (`docs/backlog.md`
   entrée 3) : elles ne sont pas dans le périmètre, donc elles ne reçoivent
   rien. Le levier est l'univers, pas ce chantier.
6. **Aucune écriture en production n'a eu lieu.** Le `--dry-run` calcule les
   421 lignes et n'écrit que des fichiers. L'ingestion réelle exige d'abord
   l'`ALTER TABLE` des trois colonnes de change, qui est une décision du
   product owner.
