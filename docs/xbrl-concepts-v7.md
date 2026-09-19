# Fondamentaux longs v7 — capex complet, dettes fournisseurs, et l'entité vide

**Périmètre livré** : deux postes comptables qui manquaient (`capex` amputé de
son tag englobant côté énergie, `accounts_payable` absent) et un **refus
nommé** à la place du payload vide que servaient `XOM` et 528 autres tickers.
**Branche** : `fix/xbrl-concepts-and-entity-resolution`. **Base** : `main`
(03e5930).
**Rapport de mesures** : `docs/phase0/xbrl-concepts-v7.md` (2026-09-18).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. Ce qui ne change pas

Toute la doctrine v1-v6 tient, et c'est elle qui a dicté les trois décisions
ci-dessous plutôt que l'inverse :

- formes annuelles seulement (`ANNUAL_REPORT_FORMS`), filtrées **avant** la
  déduplication — les 6-K restent dehors, et la §3 montre ce que ça coûte ;
- déduplication INTRA-tag par `filed` le plus récent ;
- coalescence INTER-tags par **priorité sémantique**, jamais par `filed` :
  **le plus englobant avant sa composante** ;
- null honnête plutôt que chiffre voisin ;
- une devise par réponse, aucune conversion ;
- cache parsé consulté avant le brut, et **bumpé** dès que le contenu servi
  change.

**Contrôle de non-régression, mesuré sur les 7 007 émetteurs du bulk : aucun
point d'aucun concept non touché ne bouge** — ni sa valeur, ni son `tag_used`,
ni sa taxonomie, ni sa forme, ni sa date de dépôt. C'est ce contrôle qui
autorise le changement, pas la relecture du diff.

---

## 1. Capex — le tag englobant manquait, et le défaut était sectoriel

### Le défaut

La chaîne `capex` us-gaap retenait `PaymentsToAcquireOilAndGasProperty` — les
**acquisitions de gisements** — et ignorait
`PaymentsToAcquireOilAndGasPropertyAndEquipment`, l'**investissement de
développement**. Sur EOG, exercice 2025 : **269 M$ servis au lieu de
6 115 M$**, pour 4 461 M$ d'amortissements. Le flux de trésorerie libre sortait
à 9 190 M$ au lieu de 3 344 M$, soit **2,7 fois trop haut**, et la valeur par
action du DCF direct avec lui.

Le défaut était **servi mais pas corrigé** depuis le chantier DCF
(`docs/reverse-dcf-wacc.md` §9) : `free_cash_flow.capex_coherence` disait
l'écart, faute de la mesure sur l'univers qui autorise à toucher une chaîne.
Cette mesure est faite.

### La décision

```
PaymentsToAcquirePropertyPlantAndEquipment          (4 337 émetteurs)
PaymentsToAcquireProductiveAssets                   (  988)
PaymentsToAcquireOilAndGasPropertyAndEquipment      (   59)   ← nouveau
PaymentsToAcquireOilAndGasProperty                  (   58)
```

**Un seul tag entre, et sa position est mesurée, pas supposée.** Sur les 15
émetteurs qui déclarent les deux tags énergie sur un même exercice, l'englobant
est plus grand **29 fois**, plus petit 17 fois, égal 10 fois — la signature
d'un total et de sa composante, confondus quand l'émetteur n'achète pas de
gisement et disjoints quand il en achète. Il reste **derrière**
`PaymentsToAcquireProductiveAssets`, mesuré plus large (62 exercices contre 8).

### Ce que l'insertion déplace, mesuré sur les 7 007

| | |
|---|---|
| émetteurs dont la série `capex` change | **46** (sur 59 porteurs du tag) |
| points déplacés / ajoutés / **perdus** | 18 / 217 / **0** |
| amplitude médiane des points déplacés | ×1,001 |
| amplitude maximale | **×54,1** (EOG 2017 : 73,0 → 3 950,9 M$) |

Deux points **baissent** (HPK 2022, BSM 2018, ×0,1) : ce sont les cas où
l'englobant est plus petit que la composante sur cet exercice. Le chiffre servi
reste celui du tag le plus englobant, et `tag_used` dit lequel — trancher au
cas par cas sur la taille redonnerait à un `max` le rôle que la déduplication
INTRA-tag lui a retiré en v1.

### Les variantes sectorielles recensées et ÉCARTÉES

Le bulk porte **263 tags** de la famille `Payments*` / `Purchase*`, dont **50**
relèvent des actifs productifs.
Aucun autre n'entre, et chacun a son motif mesuré (détail :
`docs/phase0/xbrl-concepts-v7.md` §2). Quatre familles, quatre raisons :

| famille | tags | motif |
|---|---|---|
| **immobilier** | `PaymentsForCapitalImprovements` (226), `PaymentsToAcquireRealEstate` (169), `PaymentsToDevelopRealEstateAssets` (92) | décision v1 reconfirmée : entretien, acquisition et développement sont trois notions, et les mélanger donnait ×3,2 sur Prologis |
| **énergie** | `PaymentsToExploreAndDevelopOilAndGasProperties` (45), `PaymentsToAcquireOilAndGasEquipment` (12) | **disjoints**, pas englobants : l'exploration-développement vaut 3,56× les acquisitions (médiane), ce n'est pas le même flux |
| **minier, services publics, transport** | `PaymentsToAcquireMiningAssets` (35), `…MineralRights` (47), `…WaterAndWasteWaterSystems` (4), `PaymentsForFlightEquipment` (8) | composantes : 0,25× / 0,56× / 0,13× / 0,78× le tag corporel là où les deux coexistent |
| **composantes nommées et incorporels** | `…MachineryAndEquipment` (174), `…OtherPropertyPlantAndEquipment` (242), `…OtherProductiveAssets` (344), `PaymentsForConstructionInProcess` (76), `PaymentsToAcquireEquipmentOnLease` (92), `PaymentsToDevelopSoftware` (289), `PaymentsForSoftware` (228), `PaymentsToAcquireSoftware` (123) | « other », « machinery », « software » : le nom du tag dit qu'il est une part |

**La règle qui a tranché, et elle vaut au-delà de ce chantier** : un tag n'entre
dans une chaîne que s'il est **englobant par rapport à un tag déjà présent**.
Un tag qui couvrirait des années non couvertes mais mesurerait autre chose
ferait une série dont le sens change d'une ligne à l'autre — et `tag_used` le
dirait après coup, trop tard pour le CAGR qui aura mélangé les deux.

---

## 2. `accounts_payable` — la ressource du BFR, en face de ses deux emplois

### Ce que son absence bloquait

`/dcf` sert `free_cash_flow.components.working_capital_change: null`, parce que
les deux **emplois** du besoin en fonds de roulement étaient servis
(`accounts_receivable`, `inventory`) et pas la **ressource** qui les finance.
Un ΔBFR à sens unique ressemble trait pour trait à un ΔBFR complet.

### La chaîne retenue

```
us-gaap    AccountsPayableCurrent                          (3 929 / 5 739)
           AccountsPayableTradeCurrent                     (  525)
ifrs-full  TradeAndOtherCurrentPayablesToTradeSuppliers    (  312 /   585)
           TradeAndOtherPayablesToTradeSuppliers           (  161)
```

**Le miroir exact de la chaîne des créances, et c'est la moitié de la
décision.** Le ΔBFR est une DIFFÉRENCE : si la ressource est « dettes
fournisseurs **et autres** » pendant que les emplois sont « créances
**clients** », le résultat est faux et a l'air juste. La chaîne des payables a
donc la même profondeur et la même nature que celle des receivables — poste
courant et commercial d'abord, variante non bornée au courant ensuite.

### Trois tags écartés, tous plus larges

| tag écarté | émetteurs | mesure | conséquence |
|---|---|---|---|
| `AccountsPayableAndAccruedLiabilitiesCurrent` | 1 359 | rapport médian **0,463** sur 3 333 exercices communs : il vaut **2,2 fois** les dettes fournisseurs seules | **388 émetteurs n'ont que lui** et sortent à null |
| `AccountsPayableAndOtherAccruedLiabilitiesCurrent` | 604 | 0,803 | même motif |
| IFRS `TradeAndOtherCurrentPayables` | 422 | rapport médian **0,543** sur 1 313 exercices : la variante fournisseurs vaut 54 % de lui | le prendre gagnerait 110 émetteurs et casserait la symétrie |

Le dernier est le plus tentant : c'est **la meilleure couverture IFRS
disponible** (422 contre 312). Il est écarté parce que son jumeau côté
créances, `TradeAndOtherCurrentReceivables`, l'est déjà — mesuré à **1,262 fois**
les créances commerciales sur 1 159 exercices. Reprendre l'un sans l'autre
ferait un BFR dont la ressource est systématiquement plus large que ses
emplois : un ΔBFR biaisé, dans un seul sens, sans rien pour le dire.

### Ce que sa présence débloque, exactement

| | us-gaap | ifrs-full |
|---|---|---|
| émetteurs servis en `accounts_payable` | **4 193 / 6 053 (69,3 %)** | **405 / 587 (69,0 %)** |
| dont par le tag de repli | 344 | 105 (dont SAP et BHP) |
| émetteurs portant les **trois** jambes du BFR sur ≥ 2 exercices communs | **2 183** | **255** |

**2 438 émetteurs ont désormais, dans un seul payload `/fundamentals/long`, de
quoi calculer une variation de besoin en fonds de roulement complète** — même
devise, exercices alignés, `Δ(créances + stocks − fournisseurs)` sans quitter
la réponse.

**Ce que la v7 ne fait PAS : elle ne met pas le ΔBFR dans le flux.** Faire
entrer un terme dans `FCFF = EBIT×(1−t) + D&A − capex` déplace la valeur par
action, la croissance implicite du DCF inversé et la série historique de flux
libre de **tous** les émetteurs — exactement le genre de changement que ce
dépôt ne fait pas sans l'avoir mesuré sur l'univers, et cette mesure-là n'est
pas dans ce chantier. La raison servie change donc de nature au lieu de
disparaître :

```
avant : working_capital_reason = "accounts_payable_not_in_concepts"
après : working_capital_reason = "working_capital_change_not_in_flow"
```

Le **sens du biais** reste servi, inchangé : pour une société en croissance
dont le BFR augmente, exclure le ΔBFR **surestime** le flux libre, donc
surestime la valeur du DCF direct et **sous-estime** la croissance implicite du
DCF inversé ; pour une société financée par son poste fournisseurs, le biais
est inverse. Un trou nommé sans son sens laisse croire que l'erreur est
symétrique.

---

## 3. L'entité vide — un refus NOMMÉ, `entity_without_xbrl_facts`

### Le défaut, et son ampleur sur l'univers

`XOM` se résout vers le CIK **2115436**, créé en 2025, dont les seuls faits
viennent de 10-Q et d'un POSASR. Les dix-neuf exercices d'ExxonMobil vivent
sous le CIK **34088**, que `company_tickers.json` ne cite plus.
`/fundamentals/long`, `/quality`, `/valuation-bands` et `/dcf` servaient un
payload `currency: null`, séries vides — qui se lit **« société sans
données »**, une affirmation fausse.

Ce n'est pas un cas isolé. Croisement de `company_tickers.json` (10 422
tickers) avec le bulk, au 2026-09-18 :

| cas | tickers | dont passant la regex US | sortie AVANT | sortie APRÈS |
|---|---|---|---|---|
| CIK absent de l'archive | 1 262 | 1 248 | 404 `TickerNotFound` (SEC) | inchangé |
| CIK présent, **aucune** taxonomie extraite | 443 | 424 | 404 `out_of_coverage` | inchangé |
| CIK présent, taxonomie extraite, **0 concept servi** | **529** | **469** | **200, payload vide** | **404 `entity_without_xbrl_facts`** |
| servi | 8 188 | — | 200 | inchangé |

**469 tickers** atteignaient donc réellement un endpoint et recevaient un vide
muet. Leur composition : 192 SPAC, 143 entités récentes (CIK > 2 000 000),
72 fonds et trusts, 62 autres — et parmi les 54 dont le CIK est antérieur à
1 500 000, des sociétés parfaitement vivantes comme **CNI** (Canadian National
Railway, 7 028 faits us-gaap, **tous en 6-K**) et **EAI** (Entergy, 466 faits,
tous en 10-Q).

### Pourquoi un refus et pas une résolution vers « le bon CIK »

L'alternative était de préférer, à la résolution, le CIK porteur de faits. Elle
est **écartée sur mesure**, et pas par principe :

1. **Elle ne couvre presque rien.** En indexant l'`entityName` des 20 370
   entrées de l'archive et en rapprochant les noms normalisés, **5 tickers
   seulement** ont un CIK frère porteur de faits — `XOM` (34088), `DMRC`
   (Digimarc, 1438231), `NVRI` (Enviri/Harsco, 45876), `CLBK` (Columbia
   Financial, 1723596) et `CBAT` (CBAK Energy, 1117171). **4 cas sur 529**, soit
   0,8 %. Les 525 autres n'ont pas de « bon CIK » : ce sont des SPAC, des fonds
   et des coquilles qui ne publient réellement rien.
2. **Elle repose sur une heuristique de NOM.** Rapprocher « ENVIRI
   CORPORATION » de « ENVIRI CORPORATION » suppose une normalisation (retrait
   des suffixes juridiques, de la casse, de la ponctuation) dont chaque règle
   est un pari. Deux sociétés homonymes fusionneraient leurs comptes en
   silence — la faute la plus grave possible ici.
3. **Rien dans les companyfacts ne désigne le CIK frère.** Le service ne
   télécharge qu'UN CIK par requête : trouver le frère demanderait un index de
   toute l'archive, ou des appels SEC supplémentaires sous `SEC_LIMITER` pour
   469 tickers, au service d'un rapprochement par nom. Un budget de débit
   dépensé pour une heuristique.

**Un payload vide sans raison est le défaut à supprimer ; la raison est donc
servie, pour les 529, et pas une résolution qui en couvrirait 4.**

> **Post-scriptum du 2026-09-19.** Les points 2 et 3 tenaient : la résolution
> par heuristique de nom reste refusée, et sur une mesure plus dure encore — les
> deux CIK de `XOM` **comme** ceux de `NVRI` portent un `entityName` identique
> au caractère près, or `NVRI` se contredit sur 116 faits. Le point 3, en
> revanche, est tombé : la SEC publie bien un lien ticker → CIK indépendant de
> `company_tickers.json` (l'agrégat `entity_filter` du full-text), et un
> recoupement CHIFFRÉ des faits des deux entités remplace l'heuristique de nom.
> `XOM`, `CLBK` et `DMRC` sont désormais servis, **531 des 534 tickers du cas C
> restent en 404 `entity_without_xbrl_facts`**, et le payload porte la
> provenance du CIK dans `cik_source`. Décision :
> `docs/cik-entite-vide.md` ; mesures : `docs/phase0/cik-entite-vide.md`.

### La forme du refus

404, corps plat, **étiquette machine distincte** :

```json
{
  "error": "entity_without_xbrl_facts",
  "detail": "Le CIK 0002115436 « Exxon Mobil Corporation », sur lequel XOM se résout via company_tickers.json, ne porte aucun fait XBRL de RAPPORT ANNUEL (10-K, 20-F, 40-F et leurs /A). Formes réellement déposées sous ce CIK : 10-Q, POSASR. …",
  "symbol": "XOM"
}
```

**Pourquoi pas `out_of_coverage`** : cette étiquette affirme que la SEC ne
couvre pas le titre. Sur `XOM` c'est **faux** — la SEC le couvre, et vingt
exercices existent sous un autre CIK. C'est notre résolution ticker → CIK qui
tombe sur une entité muette. Servir la mauvaise raison envoie chercher la panne
au mauvais endroit : exactement la leçon du `reason` de FINRA (`BRKB` existe
bien chez le régulateur, c'est notre regex qui l'écarte). **Le statut est
partagé, la justification ne l'est pas.**

**Pourquoi les formes déposées sont DANS le message** : les trois causes
mesurées ne se distinguent que par elles. `XOM` porte des 10-Q — mauvais CIK,
la donnée est ailleurs. `CNI` porte 7 028 faits **tous en 6-K** — le bon CIK,
mais une forme que `ANNUAL_REPORT_FORMS` exclut délibérément (conventions
d'échelle). `TY` porte des N-CSRS — un fonds fermé. Un refus qui dirait la même
phrase aux trois n'apprendrait rien à personne.

**Pourquoi une SOUS-CLASSE d'`OutOfCoverageError`** : les huit routes adossées
à EDGAR portent déjà `except OutOfCoverageError: raise`, précisément pour que
cette famille ne tombe pas dans leur `except Exception` générique et ne sorte
pas en 500. Le refus hérite donc de ce passage sans qu'aucune route ne change ;
seul le handler diffère, et Starlette retient le plus spécifique en remontant
la MRO. Les six familles qui lisent ce payload — `/fundamentals/long`,
`/quality`, `/valuation-bands`, `/shareholder-returns`, `/dcf`,
`/cost-of-capital` — servent l'étiquette sans une ligne de plus.

**Le repli FMP n'est pas atteint.** `fundamentals_long` a `["edgar", "fmp"]`
pour plan de routing, et `try_sources` n'attrape pas `OutOfCoverageError` : un
historique FMP servi ici masquerait le défaut au lieu de le nommer. Un test le
verrouille avec un faux FMP qui lève si on l'appelle.

**L'ingestion bulk, elle, ne refuse pas** : un script qui doit finir écrit la
ligne vide. Mais il la **compte** — compteur `sans_fait_exploitable` dans
`scripts/refresh_bulk_facts.py`. Sans lui, ces émetteurs ressemblaient à des
sociétés sans ratios, ce qu'ils ne sont pas.

---

## 4. Bump de cache : v6 → v7

`EDGARService._FUNDAMENTALS_LONG_CACHE_VERSION` passe à **`v7`**, et pour les
deux raisons à la fois :

- **la forme change** : `coverage.concepts_requested` passe de 36 à **37**, un
  bloc `accounts_payable` de plus dans `concepts` ;
- **le contenu change** : le capex d'une partie des émetteurs bouge, et le
  payload est relu par `/quality`, `/valuation-bands`, `/shareholder-returns`
  et `/dcf`. Sans bump, EOG aurait servi 269 M$ de capex pendant les 7 jours du
  TTL, avec un DCF calculé dessus.

C'est le cinquième bump de cette clé, et le premier où le **contenu** d'un
concept existant change sans que le schéma l'impose — la raison qui a déjà
justifié la `v3`.

**Effet sur le bulk `financial_metrics` : aucun ratio ne bouge, sur aucun des
7 007 émetteurs**, et aucune entrée brute non plus. Ce n'est pas une
déception, c'est la vérification que la table du screener ne lit ni le capex ni
les dettes fournisseurs — `METRIC_COLUMNS` s'arrête aux marges, à l'endettement,
au ratio de liquidité et aux CAGR. Un chiffre non nul aurait signalé un effet
de bord ; l'absence d'effet de bord se mesure, elle ne se suppose pas. Coût
d'ingestion : **52,2 s de parse contre 55,0 s** en v6, soit un écart sous le
bruit de mesure (la v7 est extraite en second, sur un objet déjà chaud). Un tag
de plus et un concept de plus sur 37 ne coûtent rien de mesurable sur les
~280 s d'une ingestion.

---

## 5. Ce qui a été touché

| fichier | changement |
|---|---|
| `app/services/xbrl_facts.py` | chaîne `capex` (+1 tag), concept `accounts_payable` (+1), fonction `forms_present` |
| `app/services/edgar.py` | bump `v7`, troisième gate après le parse |
| `app/exceptions.py` | `EntityWithoutXBRLFactsError`, sous-classe d'`OutOfCoverageError` |
| `app/main.py` | handler 404 `entity_without_xbrl_facts` |
| `scripts/refresh_bulk_facts.py` | compteur `sans_fait_exploitable` |
| `scripts/extract_xbrl_fixtures.py` | `capex` dans le `FOCUS` d'EOG, fixtures `XOM_mapped` / `XOM_filer` |
| `scripts/extract_dcf_fixtures.py` | `--archive` / `--facts-only` : rafraîchir le XBRL sans toucher au cours ni aux taux |
| `app/services/dcf.py`, `app/routes/ticker.py`, `app/mcp_tools_ticker.py`, `app/services/valuation.py` | les phrases qui disaient « `accounts_payable` n'est pas dans les concepts » et « rien n'est corrigé chez EOG » étaient devenues fausses |

**Aucun outil MCP ajouté** (65 au moment de ce chantier, et ce compteur se
relit dans le code, jamais ici).

---

## 6. Limites connues

1. **Le ΔBFR n'est pas dans le flux** (§2). La donnée y est, la mesure non.
2. **Le 6-K reste dehors**, donc `CNI` et les déposants MJDS dont tout le XBRL
   est en 6-K restent sans séries — refusés avec leur raison, désormais, au
   lieu d'un vide. Élargir `ANNUAL_REPORT_FORMS` rouvrirait la porte aux
   conventions d'échelle du chantier v3 et demande sa propre mesure.
3. **Les 4 tickers à CIK frère** (`XOM`, `DMRC`, `NVRI`, `CLBK`) reçoivent un
   refus alors que la donnée existe ailleurs. Le refus le DIT (« les exercices
   existent peut-être sous un autre CIK ») ; il ne la sert pas.
4. **`capex` reste une chaîne**, donc `capex_coherence` reste servi : le
   sous-tagage n'est propre à aucun secteur et 7 007 émetteurs ne tiennent pas
   dans quatre tags.
