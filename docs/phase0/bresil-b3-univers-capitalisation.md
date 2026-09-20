# Phase 0 — l'univers brésilien, la capitalisation, et l'âge PAR FICHIER amont

**Date des mesures** : 2026-09-20. **Base** : `main` à `44df9bc` (après la PR
#136). **Branche** : `fix/universe-freshness-per-file`.

> `CLAUDE.md` n'est pas versionné. Ce fichier est une **MESURE** ; la décision
> qu'il justifie vit dans `docs/universe-freshness.md`.

Ce document a deux moitiés, et une seule a été implémentée à ce jour :

- les **parties 1 à 5** sont la Phase 0 du chantier « Brésil par l'API B3 »,
  reprise telle quelle de la session de mesure du 2026-09-20 (trou d'univers,
  capitalisation, change BRL→USD). Elles restent une mesure sans décision ;
- la **partie 6**, ajoutée par la branche `fix/universe-freshness-per-file`,
  mesure le défaut nommé au §1.2 — `snapshot_date` est un âge de DOSSIER
  appliqué à 85 fichiers d'âges différents — et le coût de sa correction.

---


**Date de mesure : 2026-09-20.** Mesure seule, aucune écriture : aucun `INSERT`,
`UPDATE`, `DELETE`, aucun `create_all`, aucun `refresh_*` lancé. Les scripts de
mesure ouvrent leur propre moteur SQLAlchemy en `engine.connect()` (jamais
`app.db.init_db`), sur le modèle de `scripts/measure_screener_bresil.py`.

**L'API B3 n'a pas été sondée** (un autre agent la mesure en parallèle). Les
sources touchées sont : la base de production, le dépôt, la source amont
d'`universe` (FinanceDatabase sur GitHub), yfinance, et **une** requête à l'API
statistique de la BCE pour la question du change.

Scripts rejouables, tous dans ce répertoire :

| script | ce qu'il mesure | sortie |
|---|---|---|
| `m_db.py` | 26 requêtes de comptage sur la production | `m_db_out.json` |
| `m_overlap.py` | recoupement `universe` ↔ source amont `SAO.csv` | `overlap_out.json`, `manquants_180.json` |
| `m_yf.py` | 28 symboles `.SA` nommés, champ par champ | `yf_out.json`, `yf_table.txt` |
| `m_yf_sample.py` | 60 symboles tirés au sort (graine 20260920) du périmètre réel | `yf_sample_out.json`, `perimetre_324.json` |
| `m_debloque.py` | pools `/peers`, multi-classes, recoupement de l'écart | `debloque_out.json` |
| `m_bvmf_classes.py` | découpage BVMF par code de classe B3 | `bvmf_classes.json` |
| `m_screener.py` | 15 sondes du screener de production | `screener_table.txt`, `screener_out.json` |

---

## Résumé — les six nombres qui tranchent

1. **180 / 512** lignes CVM sans ligne d'univers : **le chiffre de `cvm-bresil.md` §6.3 tient exactement.**
2. **95** déposants absents (la doc dit 96) ; couverture **249 → 344** (la doc dit 251 → ~347). Écart d'un cran, la doc est *presque* juste.
3. **Mais la conclusion de §6.3 est FAUSSE** : `universe` est **déjà à jour**, et la source amont **ne porte aucun** des 180 symboles. Relancer `refresh_universe` changerait **0 ligne**.
4. Le `snapshot_date` figé au 2026-09-13 malgré le run forcé du 2026-09-19 est un **no-op légitime et documenté**, pas un échec silencieux — mais il **surestime de 42 jours** la fraîcheur de la tranche brésilienne.
5. yfinance sert `.SA` remarquablement bien (**60/60** cours en BRL, **59/60** `sharesOutstanding`, 0 erreur), mais `prix × actions` et `marketCap` divergent de **≥ 10 % sur 28 des 59** comparables — et **25 de ces 28 sont des émetteurs multi-classes**.
6. Aucun chemin de change BRL→USD daté n'existe dans le dépôt ; le **moins cher** est la généralisation d'une constante de `app/services/ecb.py` (mesuré : la BCE publie EUR/BRL sur le même flux, même parseur).

---

## 1. LE TROU D'UNIVERS

### 1.1 Les trois nombres de `docs/cvm-bresil.md` §6.3, vérifiés

Requêtes dans `m_db.py` (`q05`, `q06`, `q07`), rejouables telles quelles.

| affirmation §6.3 | mesuré le 2026-09-20 | verdict |
|---|---:|---|
| « 180 des 512 lignes CVM n'ont aucune ligne d'univers » | **180 / 512** | **exact** |
| « 96 déposants CVM cotés totalement absents de `universe` » | **95** | **–1** |
| « la couverture passerait de 251 à ~347 émetteurs » | **249 → 344** | **–2 / –3** |

```sql
-- 180 / 512
SELECT count(*) AS total_cvm, count(u.symbol) AS avec_univers,
       count(*) - count(u.symbol) AS sans_univers
FROM cvm_financial_metrics c LEFT JOIN universe u ON u.symbol = c.symbol;
-- -> total_cvm=512, avec_univers=332, sans_univers=180

-- 95 déposants absents, 249 couverts, 344 au total
WITH par_cnpj AS (
  SELECT c.cnpj, count(*) AS symboles, count(u.symbol) AS dans_universe
  FROM cvm_financial_metrics c LEFT JOIN universe u ON u.symbol = c.symbol
  GROUP BY c.cnpj)
SELECT count(*) AS deposants_total,
       count(*) FILTER (WHERE dans_universe = 0) AS absents,
       count(*) FILTER (WHERE dans_universe > 0) AS presents,
       count(*) FILTER (WHERE dans_universe > 0 AND dans_universe < symboles) AS partiels
FROM par_cnpj;
-- -> 344, 95, 249, 39
```

**L'écart d'un cran n'est pas du bruit, c'est une définition.** Un déposant
(CNPJ) porte en moyenne 1,49 symbole ; **39 déposants sont *partiellement*
couverts** — au moins un symbole dans `universe`, au moins un absent. Selon
qu'on compte un déposant partiel comme couvert ou non, on obtient 249 ou moins.
La doc a mesuré la veille (2026-09-19) sur la même table ; l'écart vient soit de
cette frontière, soit de l'ingestion CVM qui a tourné ce jour-là. **Les trois
ordres de grandeur tiennent ; les unités ne sont pas reproductibles au chiffre
près, et §6.3 ne dit pas quelle règle il applique.**

### 1.2 Le `snapshot_date` figé : un no-op LÉGITIME, et un défaut d'une autre nature

Le fait, relu dans `/api/v1/health` :

```json
"universe": {"snapshot_date": "2026-09-13", "age_days": 7,
  "schedule": {"last_run": {"job": "universe", "outcome": "ok",
    "reason": "forcé (--force) ; 1 étape(s) exécutée(s)",
    "started_at": "2026-09-19T19:35:32Z", "finished_at": "2026-09-19T19:37:04Z",
    "exit_code": 0}}}
```

**Ce n'est pas un échec silencieux, et trois mesures le prouvent :**

1. **Le run a duré 92 secondes** (19:35:32 → 19:37:04). Le coût documenté en
   tête de `scripts/refresh_universe.py` est « 1 min 47 s, dont 59 s de
   téléchargement des 85 CSV et 43 s d'écriture ». Un run qui n'aurait rien fait
   sortirait en quelques secondes. Les 85 fichiers ont bien été lus et les
   112 688 lignes bien réécrites.

2. **`snapshot_date` ne date pas le run, il date la DONNÉE.** C'est explicite
   dans `resolve_snapshot()` : « Date du dernier commit touchant
   `database/equities`. C'est l'âge réel de la donnée, pas l'heure du run. » Le
   champ `snapshot_date_source` vaut `github_commit` sur les 112 688 lignes, et
   non `run` — donc la date *vient bien de l'amont* et n'est pas un repli.

3. **La date amont est exactement celle-là.** Vérifié ce jour :

   ```bash
   curl -s "https://api.github.com/repos/JerBouma/FinanceDatabase/commits?path=database/equities&per_page=5&sha=main"
   # 2026-09-13T15:08:25Z  a0c8b199  Update database with new tickers
   # 2026-09-11T11:28:27Z  bea441b9
   ```

**Un `refresh` qui réussit sans faire bouger `snapshot_date` est donc le
comportement NORMAL du script quand l'amont n'a pas bougé.** C'est la même
propriété que la garde d'âge de `scheduled_refresh` : rejouable sans coût.

**Le défaut réel est ailleurs, et il n'avait pas été nommé : `snapshot_date`
est un âge de DOSSIER appliqué à 85 fichiers qui n'ont pas le même âge.**

```bash
curl -s "https://api.github.com/repos/JerBouma/FinanceDatabase/commits?path=database/equities/SAO.csv&per_page=5&sha=main"
# 2026-08-02T17:21:02Z  9fb0311c  Update database with new tickers
# 2026-08-02T17:20:12Z  bf0a6c13  Enhance Database Quality (#164)
```

**`SAO.csv` n'a pas été touché depuis le 2026-08-02, soit 49 jours ; `universe`
annonce 7 jours** (`age_days: 7`, `max_age_days: 100`, `stale: false`). Le
commit du 2026-09-13 a touché *d'autres* places. **La tranche brésilienne est
donc datée 42 jours trop jeune dans `/health`**, sous un champ que le screener
sert à l'utilisateur (`snapshot_date: "2026-09-13"` dans la réponse
`/api/v1/screener`). Ce n'est pas faux au sens du contrat écrit — le contrat dit
« dernier commit du dossier » — mais c'est un chiffre qui se lit comme une
promesse de fraîcheur par place, et qui n'en est pas une. **Arbitrage ouvert, à
trancher par le product owner** : soit une date par fichier (85 dates, une
colonne de plus), soit la mention explicite que la date est celle du dossier.

### 1.3 D'où vient l'univers

| question | réponse, et où elle est vérifiable |
|---|---|
| **source** | `github.com/JerBouma/FinanceDatabase` (MIT), dossier `database/equities` de `main`, lu en CSV bruts via `raw.githubusercontent.com`. Le paquet pip `financedatabase` n'est **pas** une dépendance. 85 CSV, un par code de place, ~93 Mo. La liste est résolue par l'API GitHub, jamais codée en dur (`list_equity_files`). |
| **cadence** | Job `universe` de `JOBS` (`app/services/scheduled_refresh.py`) : cron `0 1 1 1,4,7,10 *` (trimestriel, 01:00 UTC un 1er de trimestre), sur Railway, `min_interval_days=60`, `lock_key=4_200_003`. Seuil de péremption `/health` : 100 jours. Le dernier run est celui du 2026-09-19, **forcé à la main**, pas un cron : `next_run_at: 2026-10-01T01:00:00Z`. |
| **ce qui décide qu'une ligne est vivante ou radiée** | **Rien de chez nous.** `_as_bool` recopie la colonne texte `delisted` du CSV amont : `str(value).strip().lower() == "true"`, défaut `False`. Aucune règle, aucun croisement, aucune date de radiation. `universe.delisted` est **exactement** ce que FinanceDatabase déclare, sans second témoin. |
| **clé** | `symbol` (clé primaire). Upsert `ON CONFLICT (symbol) DO UPDATE` sur toutes les colonnes sauf `symbol`. Une ligne dont l'amont cesse de parler **n'est jamais supprimée** : elle reste avec sa dernière valeur connue et son ancien `snapshot_date` jusqu'au prochain run qui la réécrit. |

**Conséquence non écrite ailleurs : `refresh_universe` n'efface rien.** Il n'y a
pas de `DELETE`. Un symbole retiré de l'amont resterait indéfiniment en base.
Ce n'est pas le cas ici (cf. §1.4 : les deux ensembles coïncident exactement),
mais la propriété mérite d'être connue avant tout chantier de nettoyage.

### 1.4 La mesure qui tranche : l'amont NE PORTE PAS les sociétés manquantes

C'est le résultat décisif de cette Phase 0, et il **contredit la conclusion de
§6.3**.

```bash
curl -s "https://raw.githubusercontent.com/JerBouma/FinanceDatabase/main/database/equities/SAO.csv" -o SAO.csv
python m_overlap.py   # -> overlap_out.json
```

```json
{"sao_csv_lignes": 1454, "universe_bvmf_lignes": 1454,
 "universe_bvmf_egal_sao": true,
 "universe_moins_sao": [], "sao_moins_universe": [],
 "cvm_manquants": 180,
 "cvm_manquants_presents_amont": [],
 "cvm_manquants_absents_amont": 180,
 "deposants_couverts_amont": 249, "cvm_lignes_couvertes_amont": 332}
```

**La tranche BVMF de `universe` est rigoureusement identique au `SAO.csv`
d'aujourd'hui** : 1 454 lignes de part et d'autre, différence symétrique **vide
dans les deux sens**. Et **les 180 symboles manquants sont absents de l'amont —
les 180, sans exception.**

**Donc : relancer `refresh_universe` écrirait 0 ligne nouvelle, et la couverture
resterait à 249 déposants.** « Le levier le moins cher de ce chantier » annoncé
par §6.3 n'existe pas. Le trou n'est pas un retard de notre cadence : **c'est un
trou de FinanceDatabase.**

### 1.5 Les dix sociétés nommées, cherchées DANS la source amont

Recherche par symbole exact dans `SAO.csv` (2026-09-20) :

| société | symbole | dans `SAO.csv` ? | dans `universe` ? | ligne CVM ? |
|---|---|---|---|---|
| Azul | `AZUL4.SA` | **oui, `delisted=True`** | oui, `delisted=true` | **non** |
| Azul | `AZUL3.SA`, `AZUL19.SA`, `AZUL97/98/99.SA` | **absents** | absents | **oui** (CNPJ 09305994000129) |
| Americanas | `AMER3.SA`, `AMER11.SA` | **absent** | absent | oui |
| Grupo Casas Bahia | `BHIA3.SA` | **absent** | absent | oui |
| Allos | `ALOS3.SA` | **absent** | absent | oui |
| Auren | `AURE3.SA` | **absent** | absent | oui |
| Azzas 2154 | `AZZA3.SA` | **absent** | absent | oui |
| Brava Energia | `BRAV3.SA` | **absent** | absent | oui |
| Petrobras *(témoin)* | `PETR4.SA` | oui | oui | oui |
| Vale *(témoin)* | `VALE3.SA` | oui | oui | oui |
| WEG *(témoin)* | `WEGE3.SA` | oui | oui | oui |

**Six des sept sociétés nommées par §6.3 sont absentes de la source elle-même.**

**Azul est le septième cas, et il est d'une autre nature — un DÉSACCORD DE
SYMBOLE, pas une absence.** L'amont porte `AZUL4.SA` (marqué radié) ; la table
CVM porte `AZUL3.SA`, `AZUL19.SA`, `AZUL97/98/99.SA` — **et aucun de ces cinq
n'est dans l'amont.** Le déposant Azul (CNPJ 09305994000129) compte donc dans
les 95 « absents » alors qu'il a bel et bien une ligne d'univers, sous un
symbole que la CVM n'utilise pas. Et yfinance ne sert plus rien sur `AZUL4.SA`
(`AttributeError` sur `.info`, cf. §2.1) : la radiation déclarée par l'amont est
**corroborée par une seconde source**. **Ce n'est donc pas le « 1 marqué radié à
tort » que §6.3 et le point ouvert n°3 supposent, et je n'ai pas pu identifier
le symbole que cette formule visait.**

Ce cas mérite d'être retenu pour le chantier B3 : **le trou d'univers n'est pas
qu'un trou de lignes, c'est aussi un désaccord de nomenclature entre B3/CVM et
FinanceDatabase.** Une simple union de symboles le manquerait.

Les 8 lignes CVM marquées radiées dans `universe` (`m_db.py` `q09`,
`overlap_out.json`) sont : `CEEB5.SA` (COELBA), `ENMT4.SA` (Energisa Mato
Grosso), `JOPA4.SA` (Josapar), `MSPA3.SA` (Melhoramentos SP), `MWET3.SA`
(Wetzel), `PATI4.SA` (Panatlântica), `RPAD6.SA` (Alfa Holdings), `SNSY3.SA`
(Sansuy). **Toutes déposent encore à la CVM. Vérifier leur cotation réelle
demanderait l'API B3, hors périmètre de cette mesure** — c'est exactement ce que
l'agent parallèle peut trancher.

### 1.6 Ce que cela implique pour le prochain chantier

Le trou d'univers **ne se referme pas par une relance**. Les deux seules voies
ouvertes, et leur coût :

1. **Une seconde source d'univers pour BVMF** — l'annuaire des sociétés cotées
   de B3, déjà utilisé par `scripts/measure_cvm_bresil.py match` pour
   l'appariement CNPJ ↔ code de négociation. Il porte le triplet
   `issuingCompany` / `cnpj` / `codeCVM` et couvrait **1 218 déposants
   interrogés** lors de la mesure de `cvm-bresil.md`. C'est la voie que le
   chantier « Brésil par l'API B3 » ouvre de toute façon. **Sa fragilité est
   déjà documentée** (`cvm-bresil.md` §8 point 6 : interface interne, JSON
   doublement encodé, sans quota annoncé, sans repli).
2. **Remonter le trou en amont** (une PR chez FinanceDatabase). Gratuit pour
   nous, hors de notre contrôle, et sans délai garanti.

**Ce qu'il ne faut PAS faire, et c'est mesuré ici : écrire dans `docs/` qu'un
`refresh_universe` suffirait.** Le point ouvert n°3 de `cvm-bresil.md` (« Se
corrige dans `scripts/refresh_universe.py` ») est faux : le script fait
exactement ce qu'il annonce, sur une source qui ne porte pas la donnée.

---

## 2. LA CAPITALISATION BRÉSILIENNE

### 2.1 (a) Ce que yfinance sert sur `.SA`

**Deux mesures : 28 symboles nommés (`m_yf.py`) et 60 tirés au sort dans le
périmètre réel (`m_yf_sample.py`, graine fixe 20260920, sur les 324 lignes
BVMF vivantes portant des ratios CVM).**

**La couverture est excellente.** Sur les 60 de l'échantillon aléatoire :

| mesure | résultat |
|---|---:|
| erreurs yfinance | **0 / 60** |
| cours servi | **60 / 60** |
| devise servie, toutes `BRL` | **60 / 60** |
| `sharesOutstanding` servi | **59 / 60** |
| `marketCap` servi | **59 / 60** |
| série de dividendes non vide | **55 / 60** |

Sur les 28 nommés, deux symboles ne rendent rien du tout
(`AttributeError: 'NoneType' object has no attribute 'text'`) : **`JBSS3.SA`** et
**`AZUL4.SA`**. Les 26 autres servent un cours en `BRL` et un `financialCurrency`
en `BRL`.

**Le résultat qui décide de tout : la capitalisation recalculée et le
`marketCap` de Yahoo ne mesurent PAS la même chose, et l'écart est bimodal.**

```
symbole      prix      actions          marketCap        prix x actions    écart
VALE3.SA    73.37   4 255 762 795   312 245 321 728   312 245 316 269    -0.00 %
ABEV3.SA    15.38  15 416 486 524   237 105 577 984   237 105 562 739    -0.00 %
BBAS3.SA    23.20   5 708 873 364   132 445 863 936   132 445 862 045    -0.00 %
WEGE3.SA    51.78   4 195 829 691   217 260 064 768   217 260 061 400    -0.00 %
PETR4.SA    48.50   5 446 501 379   662 679 060 480   264 155 316 882   -60.14 %
PETR3.SA    53.41   7 442 231 382   688 387 194 880   397 489 578 113   -42.26 %
ITUB4.SA    42.33   5 404 129 565   466 555 863 040   228 756 804 486   -50.97 %
BBDC4.SA    17.99   5 277 491 247   190 167 105 536    94 942 067 534   -50.07 %
```

Sur l'échantillon de 60, la distribution des écarts absolus est **strictement
bimodale, sans aucun cas intermédiaire** :

| bande d'écart | effectif |
|---|---:|
| < 1 % | **31** |
| 1 % – 10 % | **0** |
| ≥ 10 % | **28** |

**Zéro cas entre 1 % et 10 % : l'écart n'est pas du bruit, c'est une
structure.** Le recoupement le nomme (`m_debloque.py`) :

```json
"ecart_>=10pct": {"n": 28, "dont_multi_classes": 25,
                  "mono_classe_malgre_tout": ["ENMT3.SA","RAIZ4.SA","RSUL4.SA"]},
"ecart_<1pct":   {"n": 31, "dont_multi_classes": 0}
```

**`sharesOutstanding` est le compte d'actions DE LA CLASSE ; `marketCap` est la
capitalisation de TOUTE la société.** La preuve arithmétique tient en une ligne,
sur Petrobras : 264,16 Md (PN) + 397,49 Md (ON) = **661,64 Md**, contre un
`marketCap` de **662,68 Md** servi identiquement sur les deux lignes. Les deux
chiffres sont justes ; ils répondent à deux questions.

**Les 3 exceptions mono-classe sont expliquées, et chacune l'est par le trou
d'univers de la partie 1** : `ENMT3.SA` a une classe sœur `ENMT4.SA` **présente
dans `universe` mais marquée radiée**, donc exclue de mon périmètre ;
`RAIZ4.SA` et `RSUL4.SA` sont des lignes PN dont l'ordinaire (`RAIZ3.SA`,
`RSUL3.SA`) est **absente de `SAO.csv`**, donc invisible pour nous. **La règle
ne connaît aucune exception réelle : les trois « mono-classes » sont des
multi-classes dont nous ne voyons qu'une moitié.**

**L'arbitrage que cela pose est exactement celui que le dépôt a déjà tranché
pour `BAC-PL`.** `discovery_metrics.market_cap_status` porte déjà, sur 6 989
lignes US, les quatre refus mesurés :

| `market_cap_status` | lignes |
|---|---:|
| `computed` | 3 434 |
| `share_count_unavailable` | 1 529 |
| `secondary_ticker_of_the_same_cik` | 1 021 |
| `share_basis_unverified` | 783 |
| `non_common_share_ticker` | 218 |
| `price_unavailable` | 4 |

Servir le `marketCap` de Yahoo sur `PETR4.SA` attribuerait **662,68 Md à la
ligne préférentielle** — le défaut `BAC-PL à 8 741 Md$`, à l'identique.
Servir `prix × actions` donne **264,16 Md**, honnête pour la classe et trompeur
pour qui compare des sociétés. **Le registre `market_cap_status` existe déjà
pour porter ce refus ; il n'y a aucun code neuf à inventer, seulement une valeur
à choisir. Décision du product owner, pas de cette mesure.**

**Les 137 lignes concernées sont comptées** : sur les 324 lignes BVMF vivantes
avec ratios CVM, **61 déposants sur 248 portent plusieurs classes, pour 137
lignes** (`m_debloque.py`, `multi_classes`).

### 2.2 (b) Le chemin de change BRL→USD daté : il N'EXISTE PAS

**Recherche exhaustive du dépôt, `app/services/` et routes comprises.** Aucune
occurrence de `BRL` dans un contexte de change, aucune paire `BRL=X`,
`USDBRL=X`, aucune série FRED `DEXBZUS`.

| chemin existant | paire | daté ? | généralisable ? |
|---|---|---|---|
| `app/services/fx.py` — `FXService` | **EUR/USD seule** (`_PAIR = "EURUSD=X"`) | oui, `get_eurusd_rate_at_date(at_date)` | la paire est une **constante de module**, pas un paramètre |
| `app/services/ecb.py` — `ECBService` | **EUR/USD seule** (`FX_EURUSD_SERIES = "EXR.D.USD.EUR.SP00.A"`) | oui, `get_eurusd_reference_rates(start, end)` → `{date ISO: taux}` | **oui, et c'est le moins cher** |
| `app/services/yfinance_service.py` — `YAHOO_FOREX` | 10 paires, **aucune avec BRL** | non, **snapshot du jour seul** (`/markets/forex`) | non |
| `app/services/fred.py` — `CORE_SERIES` + `macro_extended` | `DTWEXBGS` (indice dollar large) | oui | ce n'est pas un taux bilatéral |

**Le moins cher est mesuré, pas estimé.** La BCE publie un taux de référence
EUR/BRL quotidien **sur le même flux `EXR`, avec la même clé de série à une
lettre près** — vérifié ce jour, une requête, sans clé ni compte :

```bash
curl -s -H "Accept: application/json" \
  "https://data-api.ecb.europa.eu/service/data/EXR/D.BRL.EUR.SP00.A?startPeriod=2026-09-14&endPeriod=2026-09-19"
# EUR/BRL : 2026-09-14 5.9564 | 09-15 5.9440 | 09-16 5.9368 | 09-17 5.8905 | 09-18 5.8857
```

Croisé par l'euro avec la série USD déjà servie :

```
2026-09-18 : USD/EUR = 1.1460 (EXR.D.USD.EUR.SP00.A)   BRL/EUR = 5.8857
          => 1 BRL = 0.194709 USD
             PETR4  264 155 316 882 BRL  ->  51,4 Md USD
             VALE3  312 245 316 269 BRL  ->  60,8 Md USD
```

**Le coût est donc : transformer une constante en paramètre.**
`FX_EURUSD_SERIES` devient `EXR.D.{devise}.EUR.SP00.A`, et
`get_eurusd_reference_rates` devient `get_reference_rates(currency, start, end)`.
**Parseur inchangé** (`_parse_history`), **forme de cache inchangée**
(`{date ISO: taux}`, sérialisable), **clé de cache déjà versionnée par série**.
La conversion BRL→USD passe par l'EUR : `USD/BRL = (USD/EUR) ÷ (BRL/EUR)`.

**Et c'est le taux qu'il faut, pas le spot.** `etape0_fx.md` a déjà tranché
l'arbitrage pour l'EUR : le fixing BCE est **figé une fois publié**, là où « la
barre yfinance du jour bouge d'une requête à l'autre ». Une capitalisation
d'instantané écrite avec `market_snapshot_date` a exactement le même besoin de
reproductibilité. **Ce que je n'ai pas mesuré : la profondeur d'historique de la
série EUR/BRL à la BCE, ni son comportement sur les jours fériés brésiliens qui
ne sont pas des jours fériés TARGET.**

### 2.3 (c) Les colonnes existantes, et ce que coûterait une colonne de devise

**`discovery_metrics`** (32 colonnes, 6 989 lignes, `market_snapshot_date`
2026-09-19) porte déjà **tout l'appareillage** :

| colonne | type | ce qu'elle fait |
|---|---|---|
| `price` | `double precision` | cours |
| `price_currency` | `varchar` | **devise du cours — la colonne existe déjà** |
| `shares_outstanding`, `shares_as_of`, `shares_basis` | | compte d'actions, sa date, sa base |
| `split_factor_since_shares` | `double precision` | facteur de splits |
| `market_cap` | `double precision` **indexé** | le montant, **sans colonne de devise** |
| `market_cap_status` | `varchar` **indexé** | **pourquoi la capitalisation est absente** |
| `dividend_ttm_per_share`, `dividend_yield` | | dividende et rendement |

**État mesuré de `price_currency` : `USD` sur 6 980 lignes, `NULL` sur 9. Aucune
autre devise. 0 ligne avec `market_cap` non nul et `price_currency ≠ 'USD'`.**
La colonne existe, elle n'a jamais servi à distinguer.

**Le coût d'une colonne de devise à côté du montant : un DDL manuel sur une
table peuplée.** `docs/no-nominal-ddl.md` est formel et `cvm-bresil.md` §2
l'applique déjà : `create_all` crée une table absente mais **n'ajoute jamais une
colonne à une table existante**, Alembic a été retiré, et un `ALTER TABLE` sur
une table peuplée est « une décision du product owner et pas un effet de bord de
`create_all` ». `discovery_metrics` porte 6 989 lignes. **C'est un
`ALTER TABLE discovery_metrics ADD COLUMN market_cap_currency VARCHAR` à la
main, une fois** — techniquement trivial (`ADD COLUMN` nullable ne réécrit pas la
table en Postgres ≥ 11), procéduralement une décision.

**Mais la colonne de devise ne suffit PAS, et c'est le point qui coûte.** La clé
de tri servie s'appelle `market_cap_usd` :

```
app/routes/screener.py:223   "market_cap_usd": DiscoveryMetrics.market_cap,
app/routes/screener.py:240   DiscoveryMetrics.market_cap.label("market_cap_usd"),
app/routes/ticker.py:1580    DiscoveryMetrics.market_cap.label("market_cap_usd"),
app/models/universe.py:208   market_cap_usd: float | None = None
app/models/universe.py:364   subject_market_cap_usd: float | None = None
app/services/peer_selection.py:129,163,171   tri et bande sur market_cap_usd
```

**Et le front épingle le dollar SUR LE NOM DU CHAMP**, délibérément, avec le
raisonnement écrit :

```js
// src/utils/peersSelection.js
/**
 * La capitalisation de l'émetteur est SERVIE EN DOLLARS — le nom du champ le
 * dit (`subject_market_cap_usd`) […]. Le dollar est donc épinglé par le CHAMP
 * et non déduit d'un profil : y faire passer la devise de cotation mettrait
 * « £ » devant un montant que le back a converti en dollars.
 */
function formatCapUsd(value) { return formatLargeNumber(value, currencySymbol('USD')); }
```

**Écrire des réaux dans `discovery_metrics.market_cap` afficherait donc
« $ 264,15 Md » pour PETR4 — soit le défaut RIO.L exactement, à un facteur
5,14 près** (`1 BRL = 0,1947 USD`). C'est la même famille que « $ 7 327,00 »
pour un prix en pence, sur le chiffre le plus lu de la page, et `format.js`
porte le correctif et sa doctrine : « UNE DEVISE INCONNUE OU ABSENTE NE DEVIENT
JAMAIS UN DOLLAR ».

**Les deux issues, et leur coût mesuré :**

| issue | coût | ce qu'elle préserve |
|---|---|---|
| **Convertir en USD à l'écriture** | le chemin de change de §2.2 (une constante → un paramètre) + une colonne pour la date du taux, sinon le montant n'est pas rejouable | **zéro changement de contrat**, `market_cap_usd` reste vrai, le front reste juste, `/peers` et `min_market_cap` marchent sans une ligne de code de plus |
| **Servir en BRL avec une colonne de devise** | 1 `ALTER TABLE` manuel **+ renommer `market_cap_usd` dans 3 routes, 2 modèles, `peer_selection`, et 2 modules du front** | l'absence de conversion, donc l'absence d'un taux à dater — mais un tri par taille devient **faux** dès que deux devises se mélangent dans le même pool |

**La seconde issue casse `/peers` par construction** : `peer_selection` classe
par `_distance(cap_candidat / cap_sujet)` et borne à un ordre de grandeur. Un
pool mêlant BRL et USD comparerait des nombres sans commune mesure. **La
première issue est la seule qui laisse le tri honnête, et elle est aussi la
moins chère.**

---

## 3. CE QUE ÇA DÉBLOQUERAIT, CHIFFRÉ

### 3.1 Le périmètre BVMF réel

`m_bvmf_classes.py`, découpage par code de classe B3 (3 = ON, 4–8 = PN,
11 = unit ou part de fonds, 31–35 / 39 = BDR) :

| famille | total | vivantes | vivantes avec ratios CVM |
|---|---:|---:|---:|
| **BDR** (titre étranger) | 704 | 670 | **0** |
| **action ON** | 320 | 306 | **226** |
| **unit / part de fonds** | 272 | 271 | 9 |
| **action PN** | 126 | 115 | **87** |
| sans code numérique | 21 | 21 | 1 |
| droit / reçu | 10 | 10 | 0 |
| autre | 1 | 1 | 1 |
| **TOTAL** | **1 454** | **1 394** | **324** |

**Le périmètre honnête est de 421 actions vivantes, dont 313 portent déjà des
ratios CVM** — et non 1 394, dont 670 BDR et 271 parts de fonds. Même
dénominateur que `cvm-bresil.md` §6.2, à 2 lignes près.

### 3.2 `min_market_cap` / `max_market_cap` — de 0 à 421 lignes

**Aujourd'hui : zéro.** Mesuré en production ce jour (`m_screener.py`) :

| requête | `total` |
|---|---:|
| `country=Brazil&mic=all` | 1 233 |
| `country=Brazil&mic=all&min_roe=10` | 179 |
| `country=Brazil&mic=all&min_market_cap=1e9` | **0** |
| `country=Brazil&mic=all&max_market_cap=1e12` | **0** |
| `country=Brazil&mic=all&max_debt_to_market_cap=1` | **0** |
| `country=Brazil&mic=BVMF&min_market_cap=1e9` | **0** |
| `country=United States&min_market_cap=1e9` *(témoin)* | 1 605 |

La cause est nette : **`discovery_metrics` ne porte AUCUNE ligne `.SA`.**

```sql
SELECT count(*) FROM discovery_metrics WHERE symbol LIKE '%.SA';  -- 0
SELECT count(*) FROM universe u JOIN discovery_metrics d ON d.symbol = u.symbol
WHERE u.mic = 'BVMF';                                             -- 0
```

**Ce que ça débloquerait :** **421 lignes** d'actions vivantes (306 ON + 115 PN),
**dont 313 rejoindraient les ratios CVM déjà servis**. Les 670 BDR et 271 parts
de fonds n'ont pas à en recevoir — un BDR n'a pas de capitalisation propre et une
part de FII n'en a pas au sens des sociétés.

**Sous réserve de la couverture yfinance sur l'ensemble du périmètre :** je l'ai
mesurée sur **60 lignes tirées au sort parmi les 324 avec ratios CVM** (59/60
exploitables, soit **98,3 %**). **Je n'ai PAS mesuré les 97 actions vivantes sans
ratios CVM** ni les BDR : ce sont majoritairement des micro-capitalisations peu
liquides, où la couverture Yahoo est empiriquement plus faible. **Plancher
défendable : 313 lignes. Plafond : 421. L'écart de 108 n'est pas mesuré.**

### 3.3 `/peers` — la prémisse à corriger

**`/peers` ne rend PAS « rien » au Brésil. Il rend des pairs, mais sans
classement par taille.** Mesuré en production :

| sujet | `data` | `criterion` | `candidates_with_market_cap` |
|---|---:|---|---:|
| `PETR4.SA` | **9** | `alphabetical_subject_market_cap_unknown` | **0 / 9** |
| `VALE3.SA` | **10** | `alphabetical_subject_market_cap_unknown` | **0 / 10** |
| `WEGE3.SA` | **7** | `alphabetical_subject_market_cap_unknown` | **0 / 7** |
| `AAPL` *(témoin)* | 0 | `market_cap_proximity_within_band` | 69 / 109 |

Le `reason` servi est `subject_market_cap_unknown`, et la route le nomme
explicitement — c'est le repli documenté « quand la capitalisation de la CIBLE
est inconnue […] l'ordre historique est servi et `selection.criterion` le
NOMME ». **Le Brésil tombe dans ce repli à 100 %, sur les trois sujets testés et
par construction, puisque `candidates_with_market_cap` vaut 0 pour tout le
BVMF.** Le témoin AAPL montre l'inverse : 0 pair servi mais un classement par
taille bien réel (`nearest_candidate_ratio: 0.053`).

**Ce que ça débloquerait** (pools reconstruits avec la requête de
`app/routes/ticker.get_peers` : même industrie, même pays, même MIC, non
délisté, une ligne par raison sociale) :

| périmètre | sujets | ≥ 1 pair | ≥ 3 pairs | candidats moyens |
|---|---:|---:|---:|---:|
| **BVMF vivantes avec ratios CVM** | **318** | **311 (97,8 %)** | **285 (89,6 %)** | **12,71** |
| BVMF vivantes (tout, BDR compris) | 1 127 | 1 044 | 947 | — |

**311 sujets brésiliens passeraient d'un ordre alphabétique à un classement par
proximité de capitalisation**, sur des pools de 12,7 candidats en moyenne —
assez pour que la bande à un ordre de grandeur morde. **6 des 324** sont exclus
faute d'industrie ou de pays dans le dataset ; ceux-là recevraient le `reason`
existant, pas un tri faux.

**Un piège quantifié pour ce chantier :** les pools BVMF ne sont **jamais**
pollués par des lignes américaines (`bvmf_dans_pool_us` = 0, le périmètre US
est verrouillé par `WHITELIST_MIC_US`) — mais ils contiennent **les deux classes
du même émetteur dès que leurs raisons sociales diffèrent d'un caractère**. Avec
137 lignes multi-classes sur 324, c'est le premier contrôle à écrire.

### 3.4 `min_dividend_yield` — la donnée existe, les trois sources se contredisent

**Aujourd'hui : zéro sur BVMF.** `country=Brazil&mic=BVMF&min_dividend_yield=3`
→ **0**. Les `country=Brazil&mic=all&min_dividend_yield=0` → 24 lignes sont
**toutes des ADR américaines** (`PBR`, `VALE`, `ITUB`, `ABEV`, `BBD`, `VIV`,
`SBS`… `metrics_source: sec_xbrl`, `mic` `XNYS` ou `XNAS`), **aucune ligne
BVMF**. Témoin US : 1 184.

**La donnée de dividende existe pour `.SA`, et elle est abondante :** série
`dividends` non vide sur **55 / 60** de l'échantillon (91,7 %), rendement TTM
recalculé médian **9,64 %** — cohérent avec un marché à *juros sobre capital
próprio*.

**Mais les trois champs de rendement de Yahoo se contredisent gravement.**

| symbole | `dividendYield` (Yahoo) | `trailingAnnualDividendYield` | recalculé (somme TTM ÷ cours) |
|---|---:|---:|---:|
| `ITUB4.SA` | **2,11** | 6,94 | **7,36** |
| `BBDC4.SA` | **1,27** | 7,27 | **8,74** |
| `BBAS3.SA` | **0,59** | 2,83 | **2,82** |
| `MGLU3.SA` | **0,44** | 1,40 | **6,36** |
| `VALE3.SA` | 8,54 | 7,35 | **10,23** |
| `CSNA3.SA` | **`null`** | **0,0** | **21,66** |

**Jusqu'à un facteur 14 entre deux champs du même objet** (MGLU3 : 0,44 contre
6,36). **`dividendYield` n'est pas utilisable sur `.SA`, et `trailingAnnual…`
non plus** — le seul chemin honnête est de recalculer depuis la série
`dividends`, comme le fait déjà l'étape `market` de
`scripts/refresh_discovery_metrics.py` pour les États-Unis.

**Et même recalculé, il faut une garde.** **10 des 55** rendements recalculés
(18,2 %) sont invraisemblables : `PMAM3.SA` **288,9 %**, `TCSA3.SA` **231,6 %**,
`PCAR3.SA` 74,3 %, `CTSA4.SA` 74,0 %, `RAIZ4.SA` 74,5 %, `AMER3.SA` **1 310 %**
(62,10 BRL distribués pour un cours de 4,74). Ce sont des opérations sur titre
non ajustées — restructurations, regroupements, distributions
exceptionnelles. **C'est la quatrième rencontre du piège des splits déjà nommée
dans le modèle `DiscoveryMetrics`** (« mesuré sur 600 émetteurs du périmètre,
6,7 % ont subi un split sur douze mois »), à une fréquence **2,7 fois plus
élevée** au Brésil.

**Chiffre à retenir : sur 55 lignes servies, 45 (81,8 %) donneraient un
rendement plausible sans garde supplémentaire, 10 exigeraient un
`market_cap_status`-like sur le rendement.** Le registre existe déjà pour la
capitalisation ; il n'existe pas pour le rendement.

---

## 4. CE QUE JE N'AI PAS PU MESURER, NOMMÉ

1. **La couverture yfinance hors des 324 lignes à ratios CVM.** Échantillon tiré
   dans ce seul périmètre. Les **97 actions vivantes sans ratios CVM** et les
   670 BDR ne sont pas mesurés. L'écart 313 → 421 de §3.2 est donc **borné, pas
   mesuré**.
2. **La cotation réelle des 8 lignes marquées radiées** (`CEEB5`, `ENMT4`,
   `JOPA4`, `MSPA3`, `MWET3`, `PATI4`, `RPAD6`, `SNSY3`). Trancher demande
   l'API B3, explicitement hors périmètre. Je ne sais donc pas si le « 1 marqué
   radié à tort » de `cvm-bresil.md` est l'un de ceux-là.
3. **Le symbole que §6.3 visait par « 1 marqué radié à tort ».** Azul, la seule
   des sept sociétés nommées présente et radiée, est **corroborée radiée** par
   yfinance (aucune donnée servie). L'hypothèse de §6.3 n'est pas reproduite.
4. **La profondeur d'historique de la série BCE EUR/BRL** et son comportement
   sur les jours fériés brésiliens hors calendrier TARGET. Une seule fenêtre de
   5 jours a été sondée.
5. **Le coût en temps d'une étape `market` brésilienne.** ~421 appels `.info`
   Yahoo, non chronométrés. L'étape US met 6 min 29 s pour 6 989 lignes
   (`discovery_market` du 2026-09-19, 08:18:57 → 08:25:26), soit ~56 ms/ligne
   — **extrapolation, pas mesure**.
6. **L'écart entre le compte d'actions de la CVM et celui de Yahoo.** `5.2` de
   `cvm-bresil.md` a écarté le nombre d'actions CVM (183 émetteurs sur 611 le
   déclarent en milliers sans rien qui les distingue). Je n'ai pas croisé les
   deux : ce serait le second témoin qui manque à `shares_basis`.
7. **La raison des deux échecs yfinance** (`JBSS3.SA`, `AZUL4.SA`). L'exception
   `AttributeError` vient de l'intérieur de yfinance, pas d'un 404 lisible.

---

## 5. RECOMMANDATION, EN TROIS LIGNES

1. **Corriger `docs/cvm-bresil.md` §6.3 et son point ouvert n°3** : `universe`
   est à jour, l'amont ne porte pas les 180 symboles, une relance écrirait
   0 ligne. Le levier annoncé n'existe pas.
2. **Le chantier B3 est la seule voie** pour refermer le trou d'univers — ce qui
   renforce l'arbitrage, et rend d'autant plus critique le point ouvert n°6
   (fragilité de l'API B3, sans repli).
3. **La capitalisation est le chantier le moins cher et le mieux outillé** :
   yfinance couvre 98,3 % du périmètre mesuré, le change BRL→USD daté tient dans
   la généralisation d'une constante de `ecb.py`, `market_cap_status` porte déjà
   le refus multi-classes, et **convertir en USD à l'écriture ne change aucun
   contrat**. Gain : **421 lignes** sur `min_market_cap`, **311 sujets `/peers`**
   qui passent d'un ordre alphabétique à un classement par taille, **45 lignes**
   de rendement de dividende plausible sur 55 servies.

---

## 6. L'ÂGE PAR FICHIER AMONT — mesure et coût de la correction

Ajoutée le 2026-09-20 par la branche `fix/universe-freshness-per-file`. Elle
mesure ce que le §1.2 laissait « arbitrage ouvert ».

### 6.1 Les 85 fichiers n'ont pas le même âge, et l'écart va jusqu'à 103 jours

Les 85 dates ont été résolues **une par une** (`m_walk.py` + `m_tail.py`,
`dates_85.json`), pas échantillonnées.

| tranche amont | dernier commit | âge au 2026-09-20 |
|---|---|---:|
| `NYQ.csv`, `NMS.csv` | 2026-09-13 | **7 j** |
| 19 fichiers | 2026-08-07 | 44 j |
| 58 fichiers, dont **`SAO.csv`** et `BER.csv` | 2026-08-02 | **49 j** |
| `SAP.csv` | 2026-07-12 | 70 j |
| `BTS.csv`, `NAE.csv`, `OBB.csv`, `OEM.csv`, `OQX.csv` | 2026-06-02 | **110 j** |

**L'âge servi par `/health` était 7 jours pour les 85.** L'écart maximal entre
la date annoncée et la date réelle est donc de **103 jours** (`BTS.csv`), et de
**42 jours** sur `SAO.csv` — la tranche que le screener sert depuis la PR #136.

**Cinq dates distinctes, pas quatre-vingt-cinq.** Les commits de
FinanceDatabase sont des lots : un seul commit du 2026-08-02 (`bf0a6c13`,
« Enhance Database Quality (#164) ») touche **79 CSV**. C'est cette propriété
qui rend la correction bon marché (§6.3).

### 6.2 Les cinq fichiers les plus vieux n'ont QU'UN SEUL commit — l'âge est non borné

C'est la mesure qui interdit de régler le problème par un seuil (`m_cadence.py`,
`cadence_out.json`) :

```
BTS.csv    age=110 j | 1 commit  | aucun ecart mesurable
NAE.csv    age=110 j | 1 commit  | aucun ecart mesurable
OBB.csv    age=110 j | 1 commit  | aucun ecart mesurable
OEM.csv    age=110 j | 1 commit  | aucun ecart mesurable
OQX.csv    age=110 j | 1 commit  | aucun ecart mesurable
SAO.csv    age= 49 j | 5 commits | ecarts 0, 7, 14, 40 j -> max 40 j
```

**Ces cinq fichiers ont été créés le 2026-06-02 et jamais retouchés.** Leur âge
croît d'un jour par jour, indéfiniment. Trois conséquences, et elles ferment
trois portes :

1. **Aucun `refresh_universe` ne fera baisser cet âge.** C'est le no-op du §1.2
   généralisé : l'âge d'une donnée que l'amont n'écrit plus ne dépend pas de
   notre cadence.
2. **Aucune valeur de `max_age_days` ne contient durablement cet âge.** Relever
   le seuil de 100 à 130, ou à 200, ne fait que déplacer la date à laquelle
   l'alerte repart, tout en émoussant le seuil pour les tranches qui méritent
   qu'on crie. C'est pourquoi le seuil n'a **pas** été retouché — et pourquoi
   la solution n'est pas un seuil mais un **partage** : « en retard » et
   « abandonné par l'amont » sont deux faits, et le §6.5 mesure le critère qui
   les sépare.
3. Le poids de ces cinq tranches est dérisoire : **7 lignes sur 112 688**
   (`BTS` 3, `NAE` 1, `OBB` 1, `OEM` 1, `OQX` 1), soit **4 425 octets sur
   93 269 538** du dataset — 0,005 %.

### 6.3 Le coût réseau, MESURÉ — le quota anonyme condamne la forme évidente

**L'API GitHub anonyme plafonne à 60 requêtes par heure.** Mesuré le
2026-09-20, sans clé ni compte :

```bash
curl -s "https://api.github.com/rate_limit"
# {"limit": 60, "remaining": 56, "used": 4, ...}
```

Ce seul nombre tranche entre les deux formes possibles :

| forme | appels API | tient dans le quota ? |
|---|---:|---|
| avant ce chantier (date du dossier) | **2** | oui, mais date 85 fichiers avec une seule date |
| un appel `?path=<fichier>` par fichier | **85** | **non** — 85 > 60, le run attendrait la remise à zéro horaire |
| **marche descendante + appels nominatifs** | **21** | **oui**, avec 39 appels de marge |

**La marche descendante, mesurée appel par appel** (`m_walk.py`,
`walk_out.json`) : on remonte le journal du DOSSIER du commit le plus récent au
plus ancien, et on attribue la date d'un commit à tout fichier qu'il touche et
qui n'est pas encore daté.

| appels cumulés | date du commit | fichiers nouvellement datés | couverture |
|---:|---|---:|---:|
| 2 | 2026-09-13 | +2 | 2 / 85 |
| 11 | 2026-08-07 | +19 | 21 / 85 |
| 12 | 2026-08-02 | +2 | 23 / 85 |
| **13** | 2026-08-02 | **+56** | **79 / 85** |
| 22 | 2026-07-12 | +1 | 80 / 85 |
| 26 | 2026-06-28 | +0 | 80 / 85 |

**13 appels datent 79 fichiers sur 85, `SAO.csv` compris.** Puis la marche
s'essouffle : neuf commits de plus ne rendent qu'un fichier. C'est la mesure
qui justifie la **bascule** vers un appel nominatif par fichier restant — un
appel, un fichier, contre un fichier tous les neuf appels. Les 6 restants
coûtent 6 appels (`m_tail.py`).

**Total : 1 (listing) + 1 (date du dossier) + 1 (journal) + 12 (détails de
commits) + 6 (nominatifs) = 21 appels**, contre 2 avant. **Surcoût : +19
appels, une fois par run trimestriel**, jamais par requête HTTP servie. La
durée du run n'est pas mesurablement affectée : 21 appels API face aux 59 s de
téléchargement des 93 Mo de CSV.

**Ce que la mesure n'a pas eu à trancher, et pourquoi.** L'API GitHub plafonne
`files` à **300 entrées par commit**, sans le signaler. Le plus gros commit
rencontré en porte **154** — la troncature n'a donc pas été observée. Elle est
tout de même gérée, et le sens de sa dégradation est ce qui compte : un fichier
absent d'une liste tronquée n'est **pas** daté par ce commit-là, donc il tombe
sur un commit plus ANCIEN ou sur l'appel nominatif. **La troncature dégrade vers
le trop vieux et vers le coût, jamais vers le trop jeune.** Un test le verrouille
(`test_une_liste_de_fichiers_TRONQUEE_ne_rajeunit_jamais_un_fichier`).

### 6.4 Le consommateur front, relu et NON touché

`finterminal-front` est resté en lecture seule. Le point qui a dicté la forme
de la correction s'y trouve — `src/components/screener/ScreenerFooter.jsx` :

```js
const COMMIT_SOURCE = 'github_commit';
const isRunDate = snapshotDateSource && snapshotDateSource !== COMMIT_SOURCE;
// -> « (date d'ingestion, la date du dataset amont n'a pas pu être lue) »
```

**Marquer les tranches ENTRETENUES d'une valeur autre que `github_commit`
aurait fait afficher au front « la date du dataset amont n'a pas pu être lue » —
une affirmation FAUSSE, précisément au moment où la lecture est devenue plus
fine.** D'où la décision : `github_commit` reste la valeur de tout ce qui est
entretenu, et c'est la règle `ECB_MAIN_RATE` appliquée à une colonne — corriger
la donnée sous une étiquette stable rend le consommateur juste sans le toucher.

La seule autre valeur écrite, `github_commit_never_updated` (§6.5), ne porte que
sur les 5 fichiers abandonnés et **n'atteint jamais le front** : `read_snapshot`
écarte ces tranches, donc la source servie au screener reste `github_commit`.
Le test `!== 'github_commit'` continue de ne s'allumer que sur un vrai repli
d'ingestion, ce pour quoi il a été écrit.

### 6.5 Le critère d'ABANDON, vérifié avant d'être écrit

Le §6.2 montre que l'âge des cinq tranches les plus vieilles croît sans borne.
L'arbitrage du product owner (2026-09-20) en tire la conséquence : `stale` doit
continuer de vouloir dire « notre rafraîchissement est en retard », donc une
tranche que l'amont a abandonnée ne doit pas le rougir — mais elle doit être
**nommée**. Reste à mesurer le critère qui sépare les deux.

**Critère proposé** : l'historique amont du fichier tient en **un seul commit**
ET son âge dépasse `max_age_days` (100 jours, le même seuil, pas un second).

**(a) Combien de fichiers dépassent le seuil aujourd'hui ? Cinq.** Les 85 dates
du §6.1 donnent directement la réponse : `BTS`, `NAE`, `OBB`, `OEM`, `OQX`, à
110 jours. Tous les autres sont à 70 jours ou moins.

**(b) Ces cinq n'ont-ils qu'un commit ? Oui, les cinq** (`m_critere.py`,
`critere_out.json`, `per_page=30`).

**(c) Le critère capture-t-il une petite place légitimement stable ? Non.**
C'est la vérification qui compte, et elle tient dans un tableau :

| fichier | taille | commits amont | âge | verdict |
|---|---:|---:|---:|---|
| `OBB.csv` | 233 o | **1** | 110 j | **abandonné** |
| `SAT.csv` | **258 o** | **2** | 49 j | entretenu |
| `NAE.csv` | 260 o | **1** | 110 j | **abandonné** |
| `OEM.csv` | 321 o | **1** | 110 j | **abandonné** |
| `OQX.csv` | 901 o | **1** | 110 j | **abandonné** |
| `ENX.csv` | 969 o | **2** | 49 j | entretenu |
| `PCX.csv` | 2 280 o | 5 | 44 j | entretenu |
| `BTS.csv` | 2 710 o | **1** | 110 j | **abandonné** |
| `OQB.csv` | 4 137 o | 5 | 44 j | entretenu |
| `SAP.csv` | 13 545 o | **2** | 70 j | entretenu |

**La taille ne sépare rien.** `SAT.csv` pèse 258 octets — moins que `NAE.csv`
(260) — et porte deux commits : une petite place entretenue reste entretenue,
et le critère ne l'approche même pas (49 jours, très loin du seuil).

**Le contrôle décisif est `SAP.csv`.** Son historique : `2026-07-12`, puis
`2026-06-02`. **Il est né dans le MÊME lot de création que les cinq
abandonnés** — le 2026-06-02, FinanceDatabase a créé six fichiers de place.
L'amont est revenu sur un seul d'entre eux. Le critère distingue exactement
celui-là des cinq autres, et il le distingue par la bonne raison.

**(d) Combien des 85 sont hors de portée de la marche ?** Six — les cinq plus
`SAP.csv` — et 30 fichiers ont été touchés **au moins deux fois** en seulement
14 commits, donc ne peuvent structurellement pas être candidats.

**(e) Ce que les fichiers abandonnés contiennent**, lu dans les CSV bruts :

```
NAE.csv : YTESTQFTACHYON, "TACHYON HEARBEAT"   <- ligne de TEST de l'amont
OBB.csv : TESTM, (aucun nom)                   <- ligne de TEST de l'amont
OEM.csv : GPKE, Graystone Park Enterprises Inc.
OQX.csv : SLVRF, Silver One Resources Inc.
BTS.csv : CATG, CBOE, VXZ                      <- 3 lignes
```

**Deux des cinq ne portent qu'une ligne de test de l'amont.** Ce ne sont pas
des places de cotation abandonnées au sens métier : ce sont des artefacts que
FinanceDatabase a produits une fois et n'a jamais nettoyés. Le critère les
attrape pour la bonne raison — personne n'y est jamais revenu.

**(f) Le surveillant, dans les deux sens**, sur la production reconstituée
(`m_surveillant.py`) :

| scénario | `age_days` | `stale` | `scripts/check_schedules.py` |
|---|---:|---|---|
| 5 tranches abandonnées (7 lignes) + 800 lignes entretenues | **49** | **`false`** | **pas d'alerte de péremption** |
| 1 tranche ENTRETENUE à 150 j + 500 lignes à 7 j | **150** | **`true`** | **`JEU PÉRIMÉ / âge 150 j >= seuil 100 j`** |

**Le partage éteint l'alerte inagissable sans mettre en sourdine celle qui
sert.** C'était la condition posée par l'arbitrage, et elle est vérifiée dans
les deux sens.

### 6.6 Ce que la partie 6.5 n'a PAS mesuré

1. **Combien des 85 fichiers sont à un commit unique tout en restant sous le
   seuil.** Le savoir coûterait ~85 appels, au-dessus du quota anonyme de 60/h.
   Je sais que 30 fichiers ont ≥ 2 commits et que 6 sont hors de portée de la
   marche ; les 49 restants ne sont pas départagés. **Conséquence : je ne peux
   pas dire combien de tranches basculeraient si l'amont s'arrêtait demain.**
2. **La profondeur d'historique avant le 2026-06-02.** `per_page=30` ne rend
   qu'un commit pour les cinq : je n'ai pas vérifié qu'aucune réécriture
   d'historique amont n'a effacé des commits antérieurs.
3. **Le comportement d'une place SUPPRIMÉE en amont** (fichier retiré du
   listing), qui est un cas différent de l'abandon et qu'aucun champ ne couvre.

### 6.7 Ce que je n'ai PAS mesuré, nommé

1. **La profondeur de l'historique des 5 fichiers abandonnés avant le
   2026-06-02.** `per_page=10` ne rend qu'un commit pour chacun ; je n'ai pas
   vérifié s'il s'agit de leur création ou d'une réécriture d'historique.
2. **Le comportement sous une liste `files` réellement tronquée à 300.** Le sens
   de la dégradation est démontré par construction et par un test sur fixture,
   pas par une observation amont.
3. **La stabilité de l'étalement des dates dans le temps.** Une seule photo, le
   2026-09-20. Je ne sais pas si « 5 dates distinctes » est la norme ou un
   accident du calendrier de FinanceDatabase.
4. **Le coût avec un `GITHUB_TOKEN`** (5 000 req/h au lieu de 60). Aucun jeton
   n'est posé sur le service et la correction n'en demande pas ; la forme
   retenue tient dans le quota anonyme.
5. **Le run réel.** Aucun `refresh_universe` n'a été lancé : cette branche ne
   touche pas la base. Les 85 dates ci-dessus viennent de l'API GitHub, pas
   d'une ingestion.
