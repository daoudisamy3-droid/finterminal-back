# La capitalisation brésilienne se calcule PAR LIGNE DE COTATION — décision

> `CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence
> de la décision.** Les mesures qui la fondent vivent dans
> `docs/phase0/b3-market-cap.md`, `docs/phase0/b3-api.md` et
> `docs/phase0/b3-univers-capitalisation.md` ; la règle exécutable dans
> `app/services/b3_market_cap.py` et `app/services/b3_listed.py`.

**Date** : 2026-09-20. **Branche** : `feat/b3-market-cap`, base `main` à
`44df9bc`.
**Périmètre** : `app/services/b3_listed.py` (neuf), `app/services/b3_market_cap.py`
(neuf), `scripts/refresh_b3_market_cap.py` (neuf),
`scripts/measure_b3_market_cap.py` (neuf), `scripts/extract_b3_fixtures.py`
(neuf), `app/services/ecb.py` (une constante devient un paramètre),
`app/services/discovery_metrics.py` (quatre statuts de plus),
`app/db/models.py` (trois colonnes de plus), la grille de planification et le
lecteur de fraîcheur.
**Aucune écriture en base, aucun DDL, aucune ingestion lancée.**

---

## 1. La question, et la réponse

`docs/screener-bresil.md` point ouvert n° 4 : « **aucune capitalisation
brésilienne**, donc pas de tri par taille ni de fourchette de capitalisation sur
B3 ». Mesuré, ce zéro coûte cher :
`country=Brazil&mic=all&min_market_cap=1e9` rend **0**,
`max_debt_to_market_cap=1` rend **0**, et `/peers` sert ses pairs brésiliens dans
l'ordre **alphabétique** — mesuré sur `PETR4.SA`, `VALE3.SA` et `WEGE3.SA`, et
vrai **par construction** puisque `candidates_with_market_cap` vaut 0 sur tout le
BVMF, faute de savoir laquelle est la plus grosse.

La cause était nommée : `cvm_facts` a écarté le nombre d'actions de la CVM parce
que **183 émetteurs sur 611 le déclarent en milliers sans rien qui les
distingue** (`docs/cvm-bresil.md` §5.2). Sans compte d'actions fiable, pas de
capitalisation.

**Réponse : B3 le publie, par CATÉGORIE, dans une seule unité — et 306 lignes
sur 421 reçoivent une capitalisation en dollars.**

| | aujourd'hui en base | ce que le `--dry-run` calcule |
|---|---:|---:|
| lignes `.SA` dans `discovery_metrics` | **0** | **421** |
| dont portant une capitalisation | **0** | **305** |
| capitalisation totale | — | **920,0 Md $** |
| refus **structurels**, stables d'une passe à l'autre | — | **60** |
| refus faute de cours servi par yfinance | — | **56** |

**La colonne de droite n'est pas encore en base, et c'est délibéré.** Le script
a tourné en `--dry-run` : il calcule les 421 lignes et n'écrit que des fichiers.
L'ingestion réelle, et l'`ALTER TABLE` qu'elle exige (§4.4), sont **deux
décisions du product owner** — nommées au point ouvert n° 3.

**Et les deux moitiés du refus ne se lisent pas pareil.** Les **60 refus
structurels** (§5) ne bougent pas d'une passe à l'autre : ils tiennent à ce que
B3 déclare. Les **56 refus faute de cours** tiennent à la couverture yfinance du
moment : **322 lignes servies sur 421 à quatre passes sur cinq, et 291 à la
cinquième**, le même jour. C'est une propriété du job et de la source, pas du
chantier, et le point ouvert n° 5 la nomme. **La cause de la passe à 291 n'est
pas établie** — la passe qui demandait le plus de témoins a servi 322 comme les
autres, donc ce n'est pas le nombre de requêtes qui l'explique.

---

## 2. LA DÉCISION STRUCTURANTE — par LIGNE, jamais par société

C'est l'arbitrage qui commande tous les autres.

```
capitalisation de la ligne = cours de la LIGNE
                           × actions B3 de la MÊME catégorie
                           × taux du jour de l'instantané
```

**Le `marketCap` de yfinance n'est jamais recopié.** Ce n'est pas de la
prudence, c'est une mesure : ce champ porte la société **entière**, pas la
ligne.

```
PETR4   264,16 Md BRL  (préférentielles)
PETR3   397,49 Md BRL  (ordinaires)
somme   661,64 Md BRL  ≈  `marketCap` 662,68 Md, servi IDENTIQUE sur les DEUX
```

Sur 60 lignes tirées au sort, l'écart entre `prix × sharesOutstanding` et
`marketCap` est **strictement bimodal** : 31 lignes sous 1 %, **zéro entre 1 %
et 10 %**, 28 au-dessus — et **25 de ces 28 sont des émetteurs multi-classes**.
Zéro cas intermédiaire : ce n'est pas du bruit, c'est une structure.

**118 des 306 lignes servies appartiennent à un émetteur multi-classes.** Ce
sont exactement celles que la recopie aurait faussées — et le défaut a déjà un
nom dans ce dépôt : `BAC-PL à 8 741 Md$`, une préférentielle qui héritait du
compte d'actions ordinaires.

Le recoupement dans l'autre sens ferme la démonstration : sur un **mono-classe**
notre ligne et le `marketCap` converti coïncident à 4 % près (VALE 1,038, WEGE
0,991, B3SA 1,013) ; sur un **multi-classes** il faut **additionner nos deux
lignes** pour retrouver le `marketCap`. `PETR4` pèse 51,59 Md $ quand le
`marketCap` servi sur cette même ligne annonce 129,03 Md $ : **un facteur 2,5
sur la ligne la plus échangée du pays.**

### 2.1 Ce que B3 sert, et pourquoi l'échelle n'est pas ambiguë

`GetListedSupplementCompany` sert trois nombres par émetteur —
`numberCommonShares`, `numberPreferredShares`, `totalNumberShares` — au format
brésilien (`.` = milliers), **en unités d'actions**. Deux recoupements
indépendants, mesurés sur 10 émetteurs sur 10 :

- **PETR4 : `numberPreferredShares` = 5 446 501 379 = le `sharesOutstanding` de
  yfinance, À L'ACTION PRÈS** (ratio 1,0000000) ;
- **ITUB4 : 5 409 126 215 contre 5 404 129 565**, soit 0,09 %.

Un ratio de 1,0000 sur dix chiffres significatifs n'est pas compatible avec une
échelle ambiguë. **C'est la différence de nature avec la CVM**, qui publie un
nombre dont l'unité n'est pas dans la donnée.

**Jamais `totalNumberShares`.** Le total est ON + PN : l'appliquer à une ligne PN
multiplierait sa capitalisation par 2,37 sur Petrobras.

---

## 3. B3 NE DIT JAMAIS « INCONNU » — quatre témoins, et le quatrième est gratuit

C'est la fragilité réelle de cette interface, et elle n'est pas la
disponibilité : **627 requêtes par exécution, 0 échec, latence médiane
0,23 s.** Le risque n'est pas qu'elle tombe, c'est **qu'elle réponde**.

| racine demandée | ce que B3 rend, en HTTP 200 |
|---|---|
| `QQQQQQ` | la fiche de l'ETF `QQQQ` — 30 000 actions, `codeCVM: "0"` |
| `ZZZZ` | « ISIN GENERIC » — 2 actions, `codeCVM: "0"` |
| `XXXX` | « RCS » — 1 action, `codeCVM: "0"` |
| **`EMBR`** | **« EMBRAST INDÚSTRIA E COMÉRCIO », `codeCVM: "917848"`** |

### 3.1 Les deux témoins de la fiche — obligatoires, et insuffisants

Sont refusées : toute fiche dont `codeCVM == "0"`, et toute fiche dont le `code`
servi diffère de la racine demandée (`QQQQQQ` est rabattu par **préfixe** sur
`QQQQ`). Un test verrouille les trois cas.

**Mais `EMBR` les passe tous les deux**, et la question n'est pas théorique :
`universe` porte **`EMBR3.SA` sous le nom « Embraer S.A. », non radiée**. La
garde à deux témoins est donc nécessaire et **pas suffisante** — c'est la
mesure la plus importante de ce chantier.

**Et `EMBR3.SA` n'est pas un symbole MANQUANT, c'est une ligne FAUSSE de notre
inventaire.** La distinction compte : les 180 symboles du point ouvert n° 3 sont
absents de l'amont, donc un consommateur ne les voit pas et ne conclut rien.
`EMBR3.SA` est présent, vivant, nommé « Embraer S.A. », et porte l'ISIN de
l'**ADR** (`US29082A1079`) sur une ligne que la place ne cote pas. Un
consommateur le voit et le croit. C'est très exactement le piège que
`docs/cvm-bresil.md` §6.1 décrivait **en théorie** depuis le chantier CVM —
« la racine n'est pas une clé » — attrapé ici **en vrai**, sur une ligne de
production, par une garde qui n'existait pas quand la théorie a été écrite.

### 3.2 Le troisième témoin — un capital social non nul

EMBRAST porte `stockCapital: "0,00"` et `totalNumberShares: "0"`. **Une société
sans aucune action n'est pas l'émetteur d'une ligne cotée.** `EMBR3.SA` sort en
`b3_issuer_not_corroborated` — et non en `price_unavailable`, qui serait vrai
aussi mais ne dirait pas la cause.

### 3.3 Le quatrième — le code de négociation, quand B3 le déclare

`GetDetail(codeCVM)` déclare les codes que l'émetteur cote. Sur 421 lignes :
**316 confirmées, 69 silencieuses, 2 CONTREDITES.**

Les deux contredites sont deux vraies prises :

- **`JBSS3`** — l'émetteur est « JBS N.V. » et ne déclare plus que `JBSS32`, un
  BDR. Second témoin indépendant : yfinance ne sert plus rien sur `JBSS3.SA`.
- **`PNVL4`** — DIMED ne déclare plus que `PNVL3`.

**Le silence n'est PAS une contradiction**, et le traiter comme telle coûterait
69 lignes dont COSERN et PETTENATI, deux émetteurs réels dont le `GetDetail`
rend un nom et un CNPJ mais aucun code. Confondre « la source dit non » et « la
source ne dit rien » est ce que la doctrine `null ≠ 0` interdit partout
ailleurs.

### 3.4 Et un cinquième, gratuit : le CNPJ contre l'index CVM

Quand la ligne a un enregistrement `cvm_financial_metrics`, le CNPJ que B3
déclare doit être le sien. Deux autorités, deux identifiants — le contrôle de
`docs/cvm-bresil.md` §6 réappliqué, zéro-remplissage à 14 chiffres compris.

Mesuré : **313 couples, 313 concordants, 0 désaccord.** Il n'arbitre donc rien
aujourd'hui, **et c'est exactement pour cela qu'il est écrit maintenant** :
gratuit tant qu'il ne tranche rien, impossible à ajouter sereinement le jour où
il faudra arbitrer une vraie donnée. Même argument que la règle de priorité de
`docs/screener-bresil.md` §3.3.

---

## 4. LE MONTANT EST ÉCRIT EN DOLLARS, ET LE TAUX PORTE SA DATE

`discovery_metrics.market_cap` est servi sous la clé `market_cap_usd`, dans
trois routes, deux modèles et `peer_selection`. Et le front **épingle le symbole
`$` sur le NOM du champ**, délibérément, avec son raisonnement écrit dans
`src/utils/peersSelection.js`. Y écrire des réaux afficherait « $ 264 Md » pour
une ligne qui en vaut 51,6 : **le défaut `RIO.L`, à un facteur 5,14 près**, sur
le chiffre le plus lu de la page.

La conversion se fait donc **à l'écriture**, et c'est l'issue la moins chère :
zéro changement de contrat, `market_cap_usd` reste vrai, le front reste juste,
`/peers` et `min_market_cap` fonctionnent sans une ligne de code de plus. La
seule alternative — servir des réaux avec une colonne de devise — **casserait
`/peers` par construction** : `peer_selection` classe par
`cap_candidat / cap_sujet` et bornerait un pool mêlant deux devises sans commune
mesure.

### 4.1 Le chemin de change : une constante devient un paramètre

La BCE ne publie pas de série USD/BRL, mais publie les deux jambes sur le
**même flux `EXR`**, à une lettre de clé près :

```
EXR.D.USD.EUR.SP00.A   1,1460 le 2026-09-18
EXR.D.BRL.EUR.SP00.A   5,8857 le 2026-09-18
=> 1 BRL = 0,19470921 USD
```

`EcbClient.FX_EURUSD_SERIES` devient
`FX_REFERENCE_SERIES = "EXR.D.{currency}.EUR.SP00.A"` et
`get_eurusd_reference_rates` devient un relais sur `get_reference_rates`.
**Parseur inchangé, forme de cache inchangée, TTL inchangé.**

**Et la clé de cache de l'EUR/USD ne bouge pas d'un caractère** :
`Cache.build_key` uppercase ses parts, donc `"eur" + "usd"` rend exactement le
`EURUSD` d'avant. Le dépôt ne bumpe pas un cache dont le contenu ne change pas,
et une clé neuve aurait invalidé toutes les entrées de change du bloc risque
pour une raison de refactoring. Un test l'épingle.

### 4.2 Le taux suit la séance de CHAQUE LIGNE

Une même passe ne porte pas une seule date de clôture. Mesuré le 2026-09-20 :
**229 lignes closent au 2026-09-16, 75 au 2026-09-18 et une au 2026-09-03**.
Un taux unique — celui du jour d'ingestion — aurait daté les 229 premières de
deux jours de trop, soit **0,19 %** d'inexactitude. Petit devant le facteur
5,14 que la conversion corrige, mais **connu et gratuit à supprimer** : la
série entière est déjà chargée, aligner coûte une lecture de dictionnaire.
Une inexactitude connue qu'on laisse est une dette qui se raconte mal.

Ce qui rend l'alignement honnête plutôt que cosmétique, c'est que la valeur
reste **auditable ligne à ligne** : `market_cap_fx_rate` et
`market_cap_fx_rate_date` sont écrits à côté du montant, donc le taux servi à
`PETR4` se vérifie sans rien savoir des 420 autres lignes.

**L'alignement a révélé un défaut, et c'est ce qui le valide** : la fenêtre
demandée à la BCE partait du jour d'ingestion, donc `SHOW3.SA`, close au
2026-09-03, sortait en `fx_rate_unavailable` — un refus pour une raison qui
n'était pas dans la donnée, puisque le fixing existait. La fenêtre part
désormais de la clôture la plus **ancienne** du lot.

### 4.3 Le fixing BCE, et pas un spot

Même arbitrage que `docs/phase0/etape0_fx.md` : le fixing est **figé une fois
publié**, là où « la barre yfinance du jour bouge d'une requête à l'autre ». Une
capitalisation d'instantané a exactement ce besoin de reproductibilité.

**Les deux jambes viennent du MÊME jour de fixing.** La BCE ne publie ni le
week-end ni les jours fériés TARGET, et les deux séries ne manquent pas
forcément les mêmes jours : chercher « la dernière date connue de chaque série »
fabriquerait un croisement entre deux jours, c'est-à-dire **un taux qui n'a
jamais existé**. C'est la règle de l'`as_of` unique de `/macro/us/curve`.

### 4.4 Trois colonnes, et un `ALTER TABLE` qui est une DÉCISION

`market_cap_fx_rate`, `market_cap_fx_rate_date`, `market_cap_fx_source`.
**Un taux ne se sert jamais sans sa date** — même règle que `fx_as_of` de
`/portfolio/summary`. Sans elles, le montant n'est pas rejouable et personne ne
peut dire de quel jour il date.

Elles restent `null` sur les 6 989 lignes américaines, qui cotent en dollars et
ne convertissent rien : un `1.0` y affirmerait une conversion qui n'a pas eu
lieu.

**`create_all` ne les ajoutera JAMAIS à une table qui existe déjà**
(`docs/no-nominal-ddl.md`), et le défaut ne se verrait qu'à la première
écriture, en production, en colonne inconnue. Le script d'ingestion **refuse
d'écrire** tant qu'elles manquent et rend le DDL exact :

```sql
ALTER TABLE discovery_metrics
  ADD COLUMN market_cap_fx_rate double precision,
  ADD COLUMN market_cap_fx_rate_date date,
  ADD COLUMN market_cap_fx_source varchar;
```

Un `ADD COLUMN` nullable ne réécrit pas la table en Postgres ≥ 11 : le coût est
technique nul et **procédural** — c'est une décision du product owner, pas un
effet de bord d'un script.

Les **trois** colonnes en un seul DDL plutôt qu'une, pour la raison que
`halal_status` et `cvm_financial_metrics` documentent déjà : une fois la table
peuplée, la colonne suivante coûte un second DDL manuel.

---

## 5. UNE LIGNE SANS CAPITALISATION DIT POURQUOI

`market_cap_status` existait déjà pour porter les quatre refus américains ; il
en porte quatre de plus, **disjoints**, pour que le mot se lise sans savoir de
quelle place vient la ligne. Un test vérifie la disjonction.

| statut | lignes | ce qu'il dit |
|---|---:|---|
| `computed` | **305** | capitalisation servie, en dollars |
| `price_unavailable` | 56 | yfinance ne sert aucune clôture sur douze mois |
| `b3_issuer_not_corroborated` | **37** | les témoins ne concordent pas (dont `EMBR3`, `JBSS3`, `PNVL4`) |
| `preferred_share_count_shared_between_classes` | **22** | un seul compte PN pour deux classes cotées |
| `share_count_contradicted_by_market_cap` | **1** | `JFEN3`, dont le décompte est démenti d'un facteur 18,6 |
| `price_currency_unexpected` | 0 | la devise lue n'est pas le réal |
| `fx_rate_unavailable` | 0 | la BCE n'a servi aucun fixing exploitable |

Les trois en gras — **60 lignes** — sont les refus **structurels** : ils
tiennent à ce que B3 déclare, et ils ne bougent pas d'une passe à l'autre :
**37 et 22 sont identiques sur les cinq exécutions** du 2026-09-20, et le refus
du décompte vaut **1** sur les trois où le contrôle existait.

### 5.1 Le compte préférentiel est PARTAGÉ — 12 racines, 24 lignes

B3 publie **un seul** `numberPreferredShares` pour toutes les classes
préférentielles d'un émetteur. Douze racines en portent deux vivantes —
`USIM5`/`USIM6`, `BRKM5`/`BRKM6`, `BRSR5`/`BRSR6`, `CESP5`/`CESP6`,
`UNIP5`/`UNIP6`, `BRGE5`/`BRGE8`, `CEBR`, `CEPE`, `CRPG`, `CSRN`, `EQPA`,
`SOND`. Attribuer le total à chacune compterait le même capital deux fois ; le
répartir demanderait une proportion que B3 ne publie pas.

**La ligne ordinaire de ces émetteurs n'est pas concernée** : `USIM3` est
servie.

### 5.2 Le décompte non daté devient un refus MESURÉ là où un témoin existe

B3 ne date pas son décompte : un split survenu depuis sa dernière mise à jour
interne le rend faux **d'un facteur**, et rien dans le payload ne le dit. Là où
l'émetteur n'a qu'**une** catégorie d'actions, il y a un témoin — le
`marketCap` de yfinance porte alors la même société que notre ligne.

Le quotient `(cours × actions B3) / marketCap` est pris **avant conversion**,
donc le change ne peut pas en être la cause. Mesuré sur les **160 lignes
corroborables** du 2026-09-20 :

| bande | lignes |
|---|---:|
| **0,918 → 1,108** | **159** |
| rien entre 0,11 et 0,91 | 0 |
| **0,054** | **1** — `JFEN3` |

**L'écart légitime maximal vaut 11 %** : c'est une différence de date
d'instantané entre le décompte de B3 et celui de Yahoo. La bande retenue,
**]0,5 ; 2,0[**, est **4,5 fois plus large** — elle ne peut pas refuser une
ligne pour une raison de calendrier — et elle attrape le plus petit split ou
regroupement qui existe, le facteur 2. On borne dans le vide, pas dans la
distribution.

**Elle écarte exactement UNE ligne sur 160.** `JFEN3` : B3 lui attribue
**2 560 549 actions** pour un capital social de **3,10 Md BRL**, soit 1 209 BRL
par action sur une ligne qui cote **0,43**. Facteur 18,6.

**Sur les 261 lignes sans témoin, il n'y a rien à mesurer, et on le dit.** Un
émetteur à deux catégories a un `marketCap` qui couvre ses deux lignes : le
comparer à une seule rendrait 0,4 ou 0,6 sur des lignes parfaitement justes.
Ces lignes sont servies **non corroborées**, et c'est le point ouvert n° 1.

**Le témoin n'est demandé que là où il peut exister** — 195 requêtes au lieu de
421 — et la raison se suffit à elle-même : une requête payée pour un nombre
qu'on jetterait n'a pas à être émise vers une source qu'on ne maîtrise pas.
**Ce n'est PAS justifié par la couverture** : la passe qui demandait 421 témoins
a servi 322 cours comme les autres. Les 291 d'une cinquième passe restent
inexpliqués, et ils sont au point ouvert n° 5 à ce titre.

### 5.3 Ce qui n'est PAS écrit, et pourquoi

- **Aucune ligne pour les 670 BDR, les 271 parts de fonds et les 11 droits.**
  Trois refus de **nature** : un BDR est le certificat d'un titre étranger, une
  unit un panier dont B3 ne publie pas la composition, un droit n'est pas un
  capital. Leur écrire une ligne de refus ferait en prime tomber à zéro le
  compteur `rows_without_metrics_in_scope` du screener sur `mic=BVMF` — une
  ligne qui ne porte qu'un refus n'est pas une métrique.
- **`shares_as_of` reste `null`**, et c'est la source qui ne date pas :
  `quotedPerSharSince` est la date de première cotation, le `lastDate` de
  `GetDetail` date la FICHE. Écrire la date de lecture y affirmerait un arrêté
  qui n'existe pas. La base servie le dit dans son nom :
  `b3_common_shares_undated` / `b3_preferred_shares_undated`.
- **`split_factor_since_shares` reste `null`.** Le facteur américain remet un
  nombre d'actions **daté** dans la base d'aujourd'hui ; ici le nombre n'a pas
  de date, donc il n'y a pas de base de départ à convertir. Écrire `1.0`
  affirmerait « aucun split depuis l'arrêté », ce qu'on ne peut pas savoir.
  **C'est le point ouvert n° 1.**
- **Ni dividende ni rendement.** La mesure amont a trouvé **10 des 55**
  rendements brésiliens recalculés invraisemblables (`AMER3` à 1 310 %,
  `PMAM3` à 288,9 %), faute d'ajustement des opérations sur titre. C'est un
  chantier à part, avec sa propre garde.
- **La devise n'est jamais présumée.** Elle est lue dans `history_metadata` de
  la **même** réponse que la série de prix, comme l'exige la règle des
  cotations en sous-unité — le suffixe `.L` porte du GBP, du GBp et de l'USD, et
  rien ne garantit que `.SA` soit plus homogène. Mesuré : **322 lignes servies,
  322 en `BRL`, 322 `instrumentType: EQUITY`**. La règle ne dépend pas de ce
  résultat, elle dépend de la méthode.
- **`price_date` est écrit PAR LIGNE.** Dans la même passe, 246 lignes closent
  au 2026-09-16 et 75 au 2026-09-18 : dater l'ensemble du jour de l'instantané
  aurait annoncé une fraîcheur que la moitié des lignes n'a pas.

---

## 6. LA CADENCE FAIT PARTIE DE LA LIVRAISON

Les trois obligations de `docs/doctrine-donnee-reconstruite.md` sont remplies.

| obligation | ce qui a été fait |
|---|---|
| une entrée dans `JOBS` | **`b3_market_cap`**, `30 21 * * 1-5`, sur Railway, `min_interval_days=1`, `lock_key` 4 200 007 |
| un seuil dans `FRESHNESS_MAX_AGE_DAYS` + `_FRESHNESS_SOURCES` | **`discovery_metrics_market_bvmf`, 4 jours** |
| une cadence calée sur la fréquence de CHANGEMENT | **chaque séance B3** — une capitalisation change à chaque clôture |

L'ordre invariant tient : `min_interval_days` **1** < cadence **1 à 3 jours** <
`max_age_days` **4**. Le test paramétré de `tests/test_scheduled_refresh.py` le
vérifie sur tout job planifié, donc sur celui-ci sans une ligne de plus.

**21:30 UTC, et l'heure est contrainte par trois choses.** B3 clôture à 17:00 à
São Paulo et son after-market à 17:55, soit 20:00 et 20:55 UTC — le Brésil n'a
plus d'heure d'été depuis 2019, donc l'écart ne dérive pas dans l'année,
contrairement à celui de New York. 21:30 UTC est après la séance, et c'est
encore le **même jour** à São Paulo (18:30), donc chaque exécution date la
séance du jour. Elle ne croise ni `estimates` (22:00) ni `discovery_market`
(23:00) : le run mesuré dure ~6 minutes.

### 6.1 Deux tranches d'une même table, deux âges

`discovery_metrics` est désormais écrite par **deux** jobs, sur deux places, à
deux cadences. Un `max(market_snapshot_date)` global rendrait la date la plus
fraîche des deux : **une tranche brésilienne morte depuis trois semaines se
lirait « 0 jour » derrière la tranche américaine du jour**, et le cron mort
serait invisible — exactement ce que le bloc `freshness` existe pour empêcher.

D'où un registre **additif** de filtres, dans `/api/v1/health` et dans
`scripts/scheduled_refresh.py` : un jeu sans filtre ne coûte rien de plus, et
l'entrée brésilienne lit `symbol LIKE '%.SA'`. Le discriminant est le suffixe de
cotation et non `price_currency` : une ligne brésilienne sans cours n'a pas de
devise, et elle doit quand même compter dans l'âge du jeu. Un test le vérifie
**sur un moteur réel**, pas seulement sur le registre.

Le même filtre existe côté planificateur, et il n'est pas décoratif : sans lui,
la garde d'âge lirait la tranche américaine du jour et **le job brésilien ne
travaillerait jamais**. Une garde qui lit la mauvaise ligne rend un job inerte
sans rien casser de visible. Un test vérifie que les deux registres restent en
phase.

> **CORRECTION du 2026-10-10 — « un jeu sans filtre ne coûte rien de plus » est
> FAUX, et c'est ce chantier-ci qui l'a payé sur sa propre table.** Le
> raisonnement ci-dessus ne va que dans UN sens : il protège la tranche
> brésilienne neuve d'être datée par l'américaine, et conclut que l'américaine
> peut rester sans filtre. Le sens inverse est arrivé en production. Les deux
> tranches sont écrites **à chaque séance**, et c'est `b3_market_cap` (21:30
> UTC) qui écrit le premier : 90 minutes plus tard, `discovery_market` (23:00
> UTC) lisait le `max()` non filtré, y trouvait la date du jour, et sautait —
> `skipped | frais : 0 j < 1 j` à chaque jour ouvré du 2026-10-02 au
> 2026-10-09, pendant que `/health` servait `stale: false` pour une tranche US
> vieille de 9 jours.
>
> **Laquelle des deux moitiés masque l'autre ne dépend pas de l'ordre d'arrivée
> des chantiers, mais de la CADENCE d'écriture.** La règle est donc : *deux jeux
> qui partagent une colonne de date doivent TOUS DEUX porter un filtre.* Le
> paragraphe original est conservé parce qu'il dit comment l'erreur a été
> raisonnée. Décision et mesures :
> `docs/discovery-metrics-symmetric-filter.md` et son homologue dans
> `docs/phase0/`.
>
> Et « un test vérifie que les deux registres restent en phase » **ne suffisait
> pas** : les deux ont vécu faux de la MÊME façon, donc en phase, et
> l'égalité passait sans rien attraper. La garde qui compte est la complétude
> des filtres par colonne partagée, dans les deux registres.

### 6.2 Ce que Railway demande, et que personne ne peut versionner à ma place

Un service cron de plus, même forme que les quatre autres
(`docs/scheduled-refreshes.md` §6) :

| champ | valeur |
|---|---|
| Start Command | `python -m scripts.scheduled_refresh --job b3_market_cap` |
| Cron Schedule | `30 21 * * 1-5` |
| domaine public | **aucun** |
| healthcheck | **aucun** |

---

## 7. LE TRANSPORT B3 EST PARTAGÉ, ET IL N'Y EN A QU'UN

`app/services/b3_listed.py` porte l'encodage base64 dans le chemin d'URL, le
**double décodage JSON** (nécessaire sur 2 des 9 points d'entrée, mesuré), la
lecture du charset dans l'en-tête, et **la pause de politesse de 0,20 s, à
l'intérieur du transport** — un appelant ne peut plus l'oublier.

`scripts/refresh_cvm_bresil.b3_detail` y délègue désormais, signature conservée.
Deux transports auraient divergé sur le double décodage sans qu'aucun test ne
casse : c'est l'interdiction que `app/services/total_return.py` pose déjà pour
la reconstruction du rendement total.

**B3 n'a toujours pas de limiteur.** Elle n'est pas un régulateur du dépôt, et
la règle « un limiteur par régulateur » interdit d'emprunter celui d'un autre
par commodité. Le budget est donc borné par la pause, et **le nombre d'appels
est journalisé à chaque exécution parce qu'aucune réponse ne le dira** : zéro
en-tête de quota sur 632 réponses mesurées, et Cloudflare en frontal. C'est la même
interface que le job `cvm_bresil` : un blocage d'IP coûterait les deux
chantiers, pas un seul.

---

## 8. DEUX CORRECTIONS DE FAIT PORTÉES DANS LES DOCS

### 8.1 `EMBR3` n'existe pas — Embraer cote `EMBJ3`

Quatre endroits du dépôt (`docs/cvm-bresil.md` §6.1, `docs/phase0/cvm-bresil.md`
§6.1, `scripts/refresh_cvm_bresil.py`, `scripts/measure_cvm_bresil.py`)
illustraient le piège de la racine par « `EMBR3.SA` aurait reçu les comptes
d'une autre société » — ce qui **supposait que `EMBR3` était le code d'Embraer**.

Il ne l'est pas. Embraer cote **`EMBJ3`** (ISIN `BREMBJACNOR1`), mesuré trois
fois de trois façons indépendantes : `GetDetail(codeCVM=20087)`, le portefeuille
de l'indice IBRA, et l'échec de yfinance sur `EMBR3.SA`. `cvm_financial_metrics`
porte d'ailleurs `EMBJ3.SA`. La ligne `EMBR3.SA` de `universe` vient de l'amont
FinanceDatabase, avec l'ISIN de l'**ADR** (`US29082A1079`).

La conclusion du paragraphe ne change pas, **son exemple devient plus fort** :
la voie courte aurait servi les comptes d'EMBRAST sous un symbole qui n'est pas
un code de négociation B3. **B3 est la seule des trois sources à être juste
ici**, et c'est un argument pour elle qu'aucune mesure de couverture n'aurait
produit.

### 8.2 Le point ouvert n° 3 de `docs/cvm-bresil.md` était FAUX

Il promettait qu'un `refresh_universe` à jour porterait la couverture de 251 à
~347 émetteurs « sans une seule requête de plus ».

| affirmation | mesure |
|---|---|
| 180 lignes CVM sans ligne d'univers | **180 / 512** — exact |
| déposants cotés absents | **95** (la doc disait 96) ; couverture **249 → 344** |
| un refresh comblerait le trou | **FAUX** |
| tranche BVMF d'`universe` vs `SAO.csv` amont | **1 454 = 1 454**, différence symétrique **vide dans les deux sens** |
| les 180 symboles manquants dans l'amont | **0 présent** |

Le refresh a en plus été **exécuté** le 2026-09-19, forcé à la main : 92 s de
travail réel, 112 688 lignes réécrites, **zéro ligne brésilienne ajoutée**. Le
script fait exactement ce qu'il annonce, sur une source qui ne porte pas la
donnée : **le trou est celui de FinanceDatabase, pas celui de notre cadence.**

Le point ouvert est réécrit avec sa mesure, la phrase de §6.3 est **barrée
plutôt que supprimée** — c'est la trace du raisonnement, comme
`docs/phase0/currency-conversion.md` a gardé une recommandation devenue caduque.

---

## 9. CE QUI N'EST PAS DANS CE LOT

- **Les dividendes brésiliens.** B3 les sert (`GetListedCashDividends`, 343
  lignes pour Petrobras avec ex-date), et les 10 rendements invraisemblables sur
  55 mesurés en amont disent qu'ils demandent leur propre garde.
- **Le flottant.** B3 ne le sert qu'au travers des portefeuilles d'indice —
  **148 lignes au plus**, soit un quart de l'univers, et uniquement les lignes
  indicielles.
- **Les FII.** `fundsProxy/fundsCall/GetListedFundsSIG` répond 200 et sert
  **0 ligne** sur les cinq corps sondés : c'est un **non mesuré**, pas un zéro.
- **Le front.** `C:\Users\daoud\dev\finterminal-front` n'est pas touché. Ce
  qu'il y aurait à y faire, et rien de plus : **rien n'est cassé**.
  `formatCapUsd` reste juste puisque le montant est en dollars, le tri par
  taille et la bande de `/peers` fonctionnent sans modification. Le seul ajout
  utile serait d'**afficher `market_cap_fx_rate_date` à côté d'une
  capitalisation convertie**, pour que l'utilisateur voie le jour du taux comme
  il voit déjà `fx_as_of` sur le portefeuille.

---

## 10. CE QUI RESTE OUVERT

1. **Le décompte d'actions de B3 n'est pas daté, et le risque n'est borné QUE
   là où un témoin existe.** `shares_as_of` et `split_factor_since_shares`
   restent `null`, et **41 des 421 lignes ont connu un split sur douze mois**.
   Sur les **160 lignes corroborables**, le `marketCap` coté transforme ce
   risque en refus mesuré (§5.2) et en écarte **une**. Sur les **261 autres** —
   les émetteurs à deux catégories — **il n'y a aucun témoin** : `marketCap`
   couvre leurs deux lignes à la fois. Ces lignes sont servies **non
   corroborées**, et rien dans le payload ne les distingue aujourd'hui des
   corroborées. Le lever demanderait deux relevés espacés du décompte B3, ce
   qu'une session ne peut pas faire.

2. ~~**Le taux est celui de l'instantané.**~~ **TRANCHÉ le 2026-09-20** : le
   taux suit la séance de CHAQUE ligne (§4.2), les 0,19 % ont disparu, et
   l'alignement a révélé puis refermé un défaut — `SHOW3.SA`, close au
   2026-09-03, sortait en `fx_rate_unavailable` parce que la fenêtre BCE
   partait du jour d'ingestion et non de la clôture la plus ancienne du lot.

3. **L'`ALTER TABLE` des trois colonnes de change, et l'ingestion elle-même.**
   Aucune écriture en production n'a eu lieu. Le script refuse d'écrire tant
   que les colonnes manquent et rend le DDL exact ; les deux sont des décisions
   du product owner.

4. ~~**Le screener ne promet rien de neuf, et rien ne le dira.**~~ **TRANCHÉ le
   2026-09-20 : la note servie est DÉRIVÉE de la donnée.** Elle était une
   constante de module affirmant « aucune capitalisation brésilienne n'est
   calculée » — c'est-à-dire, mot pour mot, le défaut que la PR #64 venait de
   corriger côté front, où une phrase en dur affirmait un univers devenu faux.
   `financial_filters_note` prend désormais un booléen lu **sur la base** —
   `discovery_metrics` porte-t-elle au moins une capitalisation hors des places
   américaines ? — dans la **même requête** que les quatre dates d'instantané,
   donc sans aller-retour de plus.

   **Et le test peut échouer.**
   `test_the_served_note_is_DERIVED_from_the_data_and_flips_with_it` monte une
   base réelle, y met une ligne `XNAS` puis une ligne `BVMF` capitalisée, et
   exige que la phrase BASCULE. Vérifié **en cassant le code**, pas en lisant
   le test : remettre la note en dur le fait tomber, et retirer le filtre de
   place de la sonde aussi.

5. **La couverture yfinance varie d'une passe à l'autre, et elle décide du
   nombre de lignes servies.** Mesurée cinq fois le 2026-09-20 : **322 lignes
   sur 421 à quatre passes, 291 à la cinquième**. **La cause n'est pas
   établie** — la passe qui demandait le plus de témoins Yahoo a servi 322
   comme les autres, donc ce n'est pas le volume de requêtes. Les 60 refus
   structurels, eux, ne bougent pas. Conséquence assumée : une ligne peut perdre sa capitalisation un soir
   de mauvaise passe, et sa ligne dira `price_unavailable` — ce qui est vrai.
   **Ce qu'on ne fera PAS**, c'est conserver le montant de la veille sous une
   `market_snapshot_date` du jour : ce serait servir un prix périmé sous une
   date fraîche, exactement ce que le dépôt refuse ailleurs.

6. **Les 60 lignes BVMF cachées par un `delisted` faux** (`docs/backlog.md`
   entrée 3) ne sont pas dans le périmètre et ne reçoivent rien. Le levier est
   l'univers, pas ce chantier.

7. **Les 99 lignes muettes chez yfinance n'ont pas été recoupées une par une**
   contre B3. Savoir lesquelles sont réellement radiées demanderait l'annuaire
   B3 complet.
