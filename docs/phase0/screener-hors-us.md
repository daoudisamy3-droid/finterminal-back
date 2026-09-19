# Phase 0 — un screener financier hors US : ce que ça coûterait, et pourquoi c'est non à l'échelle de l'univers

**Date des mesures** : 2026-09-19. **Base** : `main` à `e1b6264`.
**Branche** : `docs/phase0-screener-hors-us`. **Aucun code applicatif** : rien
dans `app/`, aucune écriture en base, un seul script de mesure conservé
(`scripts/measure_screener_hors_us.py`, lecture seule).

Ce document ne décide rien, il mesure — et il rend un **non chiffré** à la
question posée, plus un **oui partiel défendable** dont le périmètre est nommé.

> `CLAUDE.md` n'est pas versionné. Ce fichier est une MESURE, pas une décision :
> la décision qu'il éclaire reste à prendre, et c'est son objet.

---

## Synthèse — pour décider sans lire le reste

| question | réponse mesurée |
|---|---|
| **Le dénominateur** | **54 490 émetteurs** hors US vivants (proxy de nom), pour **99 101 lignes** — facteur 1,82. 117 pays, 71 MIC. **58 445 émetteurs** de l'univers n'ont aucune ligne dans `financial_metrics` |
| **Le coût unitaire** | **6 appels sortants** vers Yahoo et **0,265 s** par émetteur, succès **comme** échec. Le cas caché : 0,0004 s, 0 appel |
| **Le taux de réussite** | **51,1 %** sur un tirage aléatoire de l'univers hors US (23/45, IC 95 % [37 % ; 65 %]) — pas 100 %. Le « 31/31 » de la PR #117 porte sur un panel choisi de grandes capitalisations |
| **Le coût total** | **326 940 appels et 4,0 h** pour tout l'univers ; **189 654 appels et 2,3 h** pour les places principales. Contre **1 requête** côté SEC : un rapport de **41 934 pour 1** en appels par émetteur |
| **Ce qui casse en premier** | le **débit Yahoo** et la **nature de l'usage** — pas le temps, pas le disque (67 à 116 Mo, sans objet). Puis la profondeur (4 exercices), puis le schéma (`market_cap` sans colonne de devise) |
| **Le verdict** | **NON à l'échelle de l'univers.** Deux des huit bornes ne suivraient pas de toute façon, une troisième est dégradée à 74 % |
| **Le oui partiel** | **la liste de places principales**, et non un seuil de taille : elle fait gagner 24,5 points de réussite, le seuil de taille 4,4 (non significatif). Si un chantier part, **piste F** — 1 948 émetteurs, 11 688 appels, **8 min 36 s**, ~1 558 servis |
| **Une source en masse ?** | **Non.** `filings.xbrl.org` sert 3 919 entités ESEF, gratuitement et sans restriction de licence, **mais zéro pour l'Allemagne et l'Irlande**, en 16 130 requêtes et 14 à 73 Go. ESAP n'ouvre qu'en **2027**, avec les comptes en **2028** |
| **En attendant** | **garder le 200 et ne pas refuser** — un refus jetterait les 9 lignes justes du cas Japon. Ajouter **un champ** : `rows_without_metrics_in_scope`, qui vaut **5 586 sur 5 617** au Japon, soit 99,4 %. Et corriger deux défauts gratuits : `exchange=LSE` seul rend 0, et `universe.delisted` est faux |

**Appels sortants émis par toute cette Phase 0 : 885 vers Yahoo, 39 vers
`filings.xbrl.org`. Aucun HTTP 429. Aucune écriture en base.**

---

## 0. La question, et ce qui la rend vive

Le screener porte huit bornes financières — ROE, Piotroski, Altman Z″, ROIC,
dette/capitalisation, rendement du dividende, capitalisation en montant, et le
classement qui en dérive. Toutes lisent `financial_metrics` ou
`discovery_metrics`, deux tables peuplées par `refresh_bulk_facts.py` depuis
l'archive SEC `companyfacts.zip` de 1,41 Go.

Conséquence servie en production, revérifiée le 2026-09-19 par l'outil MCP
`screener` (donc par le chemin que l'utilisateur atteint) :

```
country=Japan, mic=all, min_roe=15  ->  total 9, les neuf sur XNYS / XNAS
financial_filters.universe = "sec_xbrl_filers_us"
financial_filters.note     = « … une cotation hors US n'y a aucune ligne … »
```

La PR #117 a prouvé que les fondamentaux et huit familles de scores sur neuf se
servent **sans la SEC**, depuis les états annuels normalisés de Yahoo. La
question de cette Phase 0 est la suite : **peut-on amener ce chemin jusqu'au
screener, et à quel coût ?**

### 0.1 Les trois limites de l'environnement de mesure, à lire avant les tableaux

1. **`DATABASE_URL` résout depuis le poste.** Toutes les mesures de dénominateur
   sont faites en SQL sur la base de PRODUCTION, en **lecture seule** — le
   script ouvre son propre moteur plutôt que d'appeler `app.db.init_db`, dont le
   `create_all` toucherait le schéma. Aucun `INSERT`, aucun `UPDATE`, aucun DDL.
2. **Yahoo n'a pas de limiteur dans ce dépôt.** Le coût unitaire est donc mesuré
   sur des échantillons MODESTES et extrapolé. **Total émis sur toute cette
   Phase 0 : 885 appels sortants vers Yahoo** (73 + 361 + 451), et pas un de
   plus. Aucun HTTP 429 reçu.
3. **`REDIS_URL` n'était pas configurée**, donc le `Cache` du dépôt est un no-op.
   La phase « caché » du §2 utilise un cache MÉMOIRE écrit pour l'occasion :
   sans lui, le second appel refaisait les quatre requêtes et on aurait mesuré
   deux fois le cas à froid en croyant mesurer le cas chaud — **et doublé pour
   rien le nombre d'appels que cette Phase 0 existe pour borner**. Un cache
   mémoire est plus rapide que Redis : le chiffre du cas chaud est un
   **plancher**.

---

## 1. LE DÉNOMINATEUR — et il n'est pas celui des lignes

### 1.1 Les chiffres du brief, revérifiés

Le brief demandait explicitement de ne reprendre aucun de ses chiffres sans les
revérifier. Trois ont bougé :

| affirmation d'un autre chantier | mesuré le 2026-09-19 | verdict |
|---|---|---|
| « ~112 000 lignes d'univers » | **112 671** | juste |
| « les places secondaires allemandes pèsent ~35 000 lignes » | **40 028** | **périmé de +4 562 lignes** (+12,9 %) |
| « AIXTRON occupe jusqu'à 17 lignes » | **17**, dont **9** sur les places secondaires allemandes | juste, au détail près |
| « 84 places » (PR #117) | **84 codes `exchange`**, mais **71 MIC** | à préciser : ce sont deux colonnes |
| « 31 cotations locales sur 31 » (PR #117) | **ne se généralise pas** — cf. §2.3 | **c'est la mesure qui change le verdict** |

Le « 84 places avec leur MIC ISO 10383 » de `docs/non-us-coverage.md` confond
deux colonnes : `universe` porte **84** valeurs distinctes d'`exchange` et
**71** de `mic`, plus 347 lignes qui ont un `exchange` sans MIC. Le MIC est ce
sur quoi le screener filtre — c'est donc 71 qui compte.

### 1.2 Lignes contre émetteurs, et le facteur est de 1,82

L'identité d'émetteur est un **PROXY**, et il faut le dire avant de s'appuyer
dessus : `universe` ne porte ni ISIN ni LEI, le seul lien entre deux cotations
du même émetteur est le **nom**, normalisé (minuscules, espaces réduits).

| mesure | valeur |
|---|---|
| lignes d'univers | **112 671** |
| dont radiées (`delisted`) | 10 403 |
| dont sans nom (non regroupables) | 1 116 |
| **émetteurs distincts (proxy de nom)** | **65 091** |
| lignes sur une place US (`WHITELIST_MIC_US`) | 13 570 |
| **lignes sur une place hors US** | **99 101** |
| lignes de siège US | 29 975 |
| lignes de siège hors US | 82 696 |
| lignes de **siège US sur une place hors US** | **19 454** |

**Les deux définitions de « hors US » ne se recouvrent pas, et l'écart est de
19 454 lignes** : ce sont les américaines cotées à Francfort, Stuttgart, Berlin
ou Mexico. `country` est le pays du **siège**, pas de la place — le piège que
`docs/non-us-coverage.md` nomme déjà, et qui explique les neuf japonaises de
New York.

**Le dénominateur qui dimensionne un chantier est celui des ÉMETTEURS** :

| mesure | valeur |
|---|---|
| émetteurs avec au moins une ligne de place hors US | **57 272** |
| dont non radiés | **54 490** |
| émetteurs n'ayant **aucune** ligne sur une place US | **53 623** |
| émetteurs ayant au moins une ligne sur une place US | 11 468 |
| lignes par émetteur hors US — médiane | **1,0** |
| lignes par émetteur hors US — maximum | 257 |

Et le chiffre qui dit le trou de la façon la plus directe :

| mesure | valeur |
|---|---|
| émetteurs avec au moins une ligne dans `financial_metrics` | **6 646** |
| **émetteurs sans aucune ligne dans `financial_metrics`** | **58 445** |

**Le rapport lignes / émetteurs vaut 99 101 / 54 490 = 1,82.** Dimensionner sur
les lignes surestimerait donc le chantier de 82 %. Mais la médiane est à **1,0** :
la duplication est portée par une minorité d'émetteurs, pas répartie.

### 1.3 Le proxy de nom, audité — il surestime ET sous-estime

Ne pas s'appuyer sur un proxy sans en montrer les défauts. Les douze noms
normalisés les plus dupliqués, hors place US :

| nom normalisé | lignes |
|---|---|
| `ishares` | 257 |
| `two` | 111 |
| `rubis` | 57 |
| `credit agricole s.a.` | 48 |
| `posco` | 46 |
| `rh` | 41 |
| `chs inc.` | 39 |
| `volkswagen ag` | 34 |
| `bhp group` | 33 |
| `leverage shares public limited` | 31 |
| `alphabet inc.` | 30 |
| `arcelormittal` | 28 |

Deux défauts opposés, tous deux visibles là :

- **il SUR-regroupe** — `ishares` (257 lignes) et `two` (111) ne sont pas des
  émetteurs mais des noms tronqués d'ETF, écrasés en une seule clé. Le proxy
  compte donc **trop peu** d'entités là où les noms sont génériques ;
- **il SOUS-regroupe** — `bhp group` et `bhp group limited` sont deux clés
  distinctes, comme `aixtron se` et un éventuel `aixtron`. Le proxy compte donc
  **trop** d'entités là où les suffixes juridiques varient.

Les deux biais jouent en sens inverse et **aucun n'a été chiffré** : l'appariement
exact demanderait un identifiant que `universe` ne porte pas, et
`docs/non-us-coverage.md` §4 a déjà mesuré que `/discovery/search` ne le fait
que par heuristique de nom. **54 490 est donc un ordre de grandeur, pas un
compte** — et c'est suffisant pour un arbitrage à deux ordres de grandeur près
(cf. §3).

### 1.4 Répartition par pays de siège, hors place US

Les vingt premiers, sur 117 pays :

| pays | lignes | émetteurs |
|---|---|---|
| United States | 19 454 | 10 930 |
| Canada | 10 330 | 4 553 |
| China | 6 518 | 5 107 |
| (inconnu) | 6 264 | 4 944 |
| Japan | 5 815 | 4 003 |
| India | 5 660 | 4 012 |
| Germany | 4 737 | 1 417 |
| United Kingdom | 4 481 | 1 897 |
| Australia | 4 287 | 2 443 |
| France | 2 871 | 1 279 |
| Hong Kong | 2 358 | 1 569 |
| Sweden | 2 205 | 1 133 |
| South Korea | 1 841 | 1 676 |
| Thailand | 1 704 | 925 |
| Taiwan | 1 571 | 1 512 |
| Italy | 1 340 | 631 |
| Brazil | 1 262 | 652 |
| Norway | 1 099 | 439 |
| Indonesia | 1 004 | 779 |
| Singapore | 980 | 648 |

La queue est longue et fine : **54 pays sous 30 lignes**, dont le Botswana, le
Mozambique et les Malouines à une ligne. Les vingt premiers pays portent
**85 781 des 99 101 lignes hors US (86,6 %)** : au-delà du vingtième, un
chantier « tous pays » paierait 97 régimes comptables de plus pour **13,4 %** du
dénominateur.

L'Allemagne est un artefact : ses 4 737 lignes pour 1 417 émetteurs
(3,34 lignes par émetteur, contre 1,82 en moyenne) sont les sept places
régionales, pas sept sociétés.

### 1.5 Répartition par place — et les trois viviers de doublons

Les vingt premières places, sur 71 MIC :

| MIC | exchange | lignes | émetteurs |
|---|---|---|---|
| OTCM | PNK | 11 764 | 10 414 |
| **XFRA** | FRA | 11 587 | 10 880 |
| **XSTU** | STU | 8 968 | 8 768 |
| XNAS | NMS | 8 272 | 7 258 |
| **XBER** | BER | 7 767 | 7 571 |
| **XMUN** | MUN | 6 107 | 6 002 |
| XLON | LSE | 4 177 | 3 951 |
| XNYS | NYQ | 4 163 | 3 175 |
| XBOM | BSE | 3 856 | 3 730 |
| **XDUS** | DUS | 3 482 | 3 428 |
| XJPX | JPX | 3 061 | 3 054 |
| XSHE | SHZ | 2 248 | 2 220 |
| XASX | ASX | 2 047 | 1 968 |
| XNSE | NSI | 1 955 | 1 913 |
| XTSX | VAN | 1 668 | 1 627 |
| XSHG | SHH | 1 628 | 1 585 |
| XHKG | HKG | 1 625 | 1 615 |
| XMIL | MIL | 1 477 | 1 452 |
| BVMF | SAO | 1 454 | 1 273 |
| XWBO | VIE | 1 355 | 952 |

**Les cinq premières places par le volume hors US sont, dans l'ordre, un marché
de gré à gré et QUATRE places secondaires allemandes** — Londres n'arrive qu'en
sixième. Additionnées :

| vivier | lignes hors US vivantes |
|---|---|
| places secondaires allemandes (`SECONDARY_VENUE_MICS`) | **37 477** |
| OTCM (gré à gré) | **10 885** |
| total des deux | **48 362** |

Soit **52 % des 92 711 lignes hors US vivantes** dans deux viviers qui ne
portent, pour l'essentiel, aucun émetteur nouveau. Et
`XETR` — Xetra, la place PRINCIPALE allemande — n'en porte que **1 189**.

---

## 2. LE COÛT UNITAIRE — mesuré, appels comptés, pas supposés

### 2.1 Le chemin mesuré, et où est posé le compteur

`YFinanceService.get_fundamentals_long` est exactement le chemin de la PR #117 :
quatre récupérations en parallèle (`get_financials`, `get_balance_sheet`,
`get_cashflow`, `get_info`), puis un parcours pur par
`yf_fundamentals.build_fundamentals_long`.

Le compteur est posé sur la **session `curl_cffi`** que le service passe à
yfinance — `get`, `post` et `request` enveloppés — donc il voit ce qui part sur
le réseau, pas ce qu'on croit qui part.

### 2.2 Six appels par émetteur, et ce ne sont pas quatre

Mesure sur le panel de douze cotations (quatre continents, trois relations de
devise, une banque au bilan non classé), **73 appels émis au total** — la phase
« caché » n'en émet aucun, ce qui est la première chose que le tableau démontre :

| symbole | froid (s) | appels | caché (s) | appels | exercices | concepts servis | devise |
|---|---:|---:|---:|---:|---:|---:|---|
| ASML.AS | 0,624 | **7** | 0,000 | 0 | 4 | 34 | EUR |
| SAP.DE | 0,253 | 6 | 0,000 | 0 | 4 | 32 | EUR |
| MC.PA | 0,299 | 6 | 0,000 | 0 | 4 | 32 | EUR |
| RIO.L | 0,250 | 6 | 0,001 | 0 | 4 | 32 | USD |
| HSBA.L | 0,235 | 6 | 0,000 | 0 | 4 | 26 | USD |
| 7203.T | 0,281 | 6 | 0,000 | 0 | 4 | 30 | JPY |
| 2330.TW | 0,307 | 6 | 0,000 | 0 | 4 | 34 | TWD |
| BHP.AX | 0,284 | 6 | 0,000 | 0 | 4 | 30 | USD |
| NPN.JO | 0,285 | 6 | 0,001 | 0 | 4 | 33 | USD |
| VALE3.SA | 0,292 | 6 | 0,001 | 0 | 4 | 33 | BRL |
| AIXA.DE | 0,249 | 6 | 0,000 | 0 | 4 | 32 | EUR |
| IPS.PA | 0,254 | 6 | 0,000 | 0 | 4 | 30 | EUR |

**Froid : min 0,235 s, médiane 0,284 s, moyenne 0,301 s, max 0,624 s.
Caché : moyenne 0,0004 s, max 0,0008 s.**

**Six appels, pas quatre**, et l'écart compte parce qu'il se multiplie par le
dénominateur. Les URL exactes, relevées :

```
GET query2…/ws/fundamentals-timeseries/v1/finance/timeseries/{sym}   x4
GET query2…/v10/finance/quoteSummary/{sym}                           x1
GET query1…/v7/finance/quote                                         x1
```

Quatre appels `timeseries` pour trois états : `.info` en déclenche un
cinquième de son côté, et il s'y ajoute un `v7/finance/quote`. **Le premier
symbole de la session en paie un septième**, `v1/test/getcrumb` — bootstrap de
jeton, une fois par session, donc négligeable à l'échelle d'une ingestion.

**Un échec coûte les six appels autant qu'un succès** : les 42
`TickerNotFoundError` du §2.4 ont tous consommé 6 appels, sans exception. C'est
ce qui fait du taux de réussite une variable de **COÛT** et pas seulement de
couverture — et c'est sur ce point que repose tout le §4.

### 2.3 Le « 31 sur 31 » de la PR #117 ne se généralise pas — et c'est LA mesure

Le brief demandait de revérifier ce chiffre. Il est juste, et il ne dit pas ce
qu'on lui fait dire : les 31 cotations de la PR #117 sont un panel **choisi** de
grandes capitalisations (ASML, SAP, LVMH, Toyota, TSMC…). Un screener d'univers
ne rencontre pas ce panel, il rencontre 18 245 lignes de nano-capitalisations.

D'où un **tirage aléatoire reproductible** (`setseed`), un symbole par émetteur,
sur trois strates, en **deux graines indépendantes** (0,42 puis 0,77) :

| strate | graine 0,42 | graine 0,77 | **cumulé** | IC 95 % (Wilson) |
|---|---:|---:|---:|---|
| tout hors US, vivant | 8/20 (40 %) | 15/25 (60 %) | **23/45 = 51,1 %** | [37,0 % ; 65,0 %] |
| place principale, vivant | 14/20 (70 %) | 20/25 (80 %) | **34/45 = 75,6 %** | [61,3 % ; 85,8 %] |
| place principale, Large/Mega | 18/20 (90 %) | 18/25 (72 %) | **36/45 = 80,0 %** | [66,2 % ; 89,1 %] |

**Le taux de réussite sur l'univers hors US entier est de 51 %, pas de 100 %.**
Et sur ce qui est servi, la qualité tient : médiane **30 à 31 concepts sur 37**
(contre 32 sur le panel choisi), **4 exercices** partout sauf un cas à 2,
médiane **22,9 Ko** de JSON par émetteur.

La liste de places principales fait gagner **24,5 points** (51,1 → 75,6). Le
filtre de taille par-dessus n'en fait gagner que **4,4** (75,6 → 80,0), et son
intervalle de confiance recouvre entièrement celui de la strate précédente :
**à n = 45, la taille n'améliore rien de mesurable.** C'est le résultat le plus
utile du §4, et il contredit l'intuition du brief.

### 2.4 Pourquoi 49 % échouent — ce n'est pas Yahoo, c'est notre inventaire

Sur les **135 symboles tirés** (60 + 75), **93 servis et 42 en échec**, tous en
`TickerNotFoundError` (404 de Yahoo). Ils se rangent en cinq familles, et
**aucune n'est un trou de couverture de la source** :

| famille | exemples mesurés | lignes hors US vivantes concernées |
|---|---|---:|
| **symbole en forme d'ISIN** — ce n'est pas une action | `FI0009007306.SW`, `EGS38381C017.CA`, `PEGN0000.CM` | **3 091** |
| **ligne internationale de Londres** (`0XXX.L` / `.IL`) | `0KI5.IL`, `0TD1.L`, `0HG8.L`, `0XVU.L`, `0JOI.L`, `0KHE.L` | **1 781** |
| **place secondaire allemande** | `MLN.F`, `BOT.SG`, `P55.BE`, `1AQ1.MU`, `1JA2.F`, `6CY.F`, `4EG.BE`, `ND3.BE`, `0CZ.SG`, `TEE.SG` | 37 477 |
| **entrée périmée** — `delisted = false` est faux | `RPS.L` (racheté), `ENGI.MI`, `3390.T`, `005390.KS` | non mesuré |
| autres (obligations, notes, tranches) | `WBC010.NZ`, `ADETNQ.JO`, `PA0970.MI`, `OGZDD.BA`, `KNRE11.SA` | inclus dans les 4 838 symboles ≥ 10 caractères |

Compléments SQL, gratuits, sur les 92 711 lignes hors US vivantes :

| mesure | lignes |
|---|---:|
| symbole en forme d'ISIN (`^[A-Z]{2}[0-9A-Z]{9}[0-9]`) | 3 091 |
| symbole de ≥ 10 caractères avant le suffixe | 4 838 |
| ligne internationale de Londres | 1 781 |
| sans secteur renseigné | 8 327 |

**Conséquence de cadrage, et elle est décisive** : la moitié du coût d'un
chantier « tout l'univers » serait dépensée sur des lignes qui **ne pouvaient
pas répondre** — ni actions, ni vivantes, ni autre chose qu'un doublon de place.
Le levier le moins cher n'est donc pas d'aller chercher plus de données, c'est
de **nettoyer le dénominateur**, et ça se fait en SQL.

Un troisième constat, mesuré au passage : **`universe.delisted` n'est pas
fiable.** `RPS.L` (racheté par Tetra Tech en 2023) y est `delisted = false`. Le
compteur de 10 403 radiées est donc un plancher, et le filtre `not delisted` ne
protège pas de ce qu'il promet.

---

## 3. LE COÛT TOTAL, ET LE VERDICT

### 3.1 L'extrapolation

Constantes mesurées : **6 appels sortants** par émetteur (succès ou échec),
**0,265 s** par émetteur (médiane du tirage aléatoire ; 0,301 s de moyenne sur
le panel choisi), et **2,13 Ko par émetteur** en base — mesuré par
`pg_total_relation_size` en production, index compris :
`financial_metrics` **6 368 ko** et `discovery_metrics` **8 504 ko** pour 6 989
lignes chacune, soit 0,91 + 1,22 Ko. Un chantier hors US a besoin des **deux**
équivalents, donc des deux coûts.

| piste | émetteurs | appels Yahoo | heures (séquentiel) | émetteurs réellement servis | Mo en base |
|---|---:|---:|---:|---:|---:|
| **A** — tout hors US, vivant | 54 490 | **326 940** | **4,0 h** | ~27 850 (51,1 %) | 116 |
| **B** — hors US, hors places secondaires DE, hors OTCM | 35 486 | 212 916 | 2,6 h | non mesuré | 76 |
| **D** — place principale, vivant | 31 609 | **189 654** | **2,3 h** | ~23 882 (75,6 %) | 67 |
| **G** — place principale, Mid+Large+Mega | 4 647 | 27 882 | 0,34 h | non mesuré | 10 |
| **F** — place principale, Large+Mega | 1 948 | **11 688** | **8 min 36 s** | ~1 558 (80,0 %) | 4,2 |
| **H** — place principale, Mega seule | 64 | 384 | 17 s | ~51 | 0,1 |

Les heures sont **séquentielles et sans limiteur** : c'est un PLANCHER, mesuré
sur une connexion qui n'a jamais été ralentie. Le premier limiteur posé sur
Yahoo — et il en faudra un, cf. §3.3 — multiplie directement cette colonne.

### 3.2 Le rapport au chemin US — plus de quatre ordres de grandeur

| | chemin SEC (`companyfacts.zip`) | chemin Yahoo |
|---|---|---|
| requêtes sortantes | **1** pour 6 989 émetteurs | **6 par émetteur** |
| requêtes par émetteur | 0,000143 | 6 |
| secondes par émetteur | 0,040 (parse, ~280 s au total) | 0,265 |
| profondeur servie | **2006-2025**, jusqu'à 20 exercices | **4 exercices** |
| coût dominant | **le DISQUE** (1,41 Go écrits, 19,3 Go lus en flux) | **le DÉBIT sortant** |

**Le rapport en requêtes par émetteur est de 41 934 pour 1.** Le rapport en
temps n'est que de 6,6 pour 1 — ce qui dit précisément où est le problème : ce
n'est **pas** le temps.

### 3.3 Ce qui casse en premier, dans l'ordre

**1. Le débit Yahoo, et la nature de l'usage — c'est le verrou.**
189 654 à 326 940 requêtes par rafraîchissement, vers une source qui **n'a aucun
limiteur dans ce dépôt**, là où la SEC, FINRA, la CFTC et FRED en ont chacune
un, et où `CLAUDE.md` pose la règle « un limiteur par régulateur, sans exception
de commodité ». Ce que j'ai mesuré : **885 appels, 0 HTTP 429, à ~23 appels/s en
rafale**. Ce que je n'ai **pas** mesuré, et qui déciderait : le plafond horaire
ou journalier. Je ne l'ai pas mesuré délibérément — le mesurer demande d'émettre
quelques milliers d'appels, ce que le brief interdit, et le mauvais résultat
d'un tel test est un **bannissement par IP** qui priverait aussi tous les
endpoints de production qui dépendent de yfinance.

Et il y a plus grave qu'un quota : **le changement de NATURE de l'usage.**
yfinance interroge des points d'entrée privés de Yahoo, non documentés et non
contractuels. Aujourd'hui le dépôt les appelle pour servir ce qu'un utilisateur
a demandé. Une ingestion de 190 000 appels trimestriels est une **collecte
systématique** — autre usage, autre risque, et un risque qui ne se répare pas
par un limiteur mieux réglé. **C'est le premier point à trancher, et il n'est
pas technique.**

**2. La profondeur : 4 exercices, mesurés partout.**
Deux des bornes actuelles tombent mécaniquement : `min_revenue_cagr_5y` exige
six exercices et devient **impossible** ; `min_revenue_cagr_3y` et
`min_net_income_cagr_3y` en exigent quatre, donc passent **avec zéro marge** —
un exercice incomplet (le cas Rio Tinto 2025 de la PR #117, `Operating Cash
Flow` absent) les fait tomber. Et le dépôt a déjà refusé un quartile sur quatre
exercices côté XBRL (`docs/relative-valuation.md`, cas WMT) : accepter ici ce
qui a été refusé là-bas serait deux doctrines pour une même question.

**3. La capitalisation en MONTANT — un verrou de SCHÉMA, pas de données.**
C'est le plus discret et le plus dirimant. `discovery_metrics.market_cap` est
un `Float` **sans colonne de devise**, et sa clé de tri s'appelle littéralement
`market_cap_usd`. Or les émetteurs hors US publient et cotent en **13 devises
mesurées** sur le seul panel de la PR #117. Écrire une capitalisation en yens
dans cette colonne la ferait lire en dollars — **exactement** le défaut que
`financial_metrics` évite déjà en nullant ses quatre entrées brutes hors
`RAW_INPUTS_CURRENCY = "USD"`.

Trois issues, et aucune n'est gratuite :

- **convertir** — la décision que `docs/xbrl-ifrs-concepts.md` a déjà tranchée
  dans l'autre sens (« un montant converti ressemble trait pour trait à un
  montant publié »), et que `docs/non-us-coverage.md` a laissée en point ouvert
  n° 3 ;
- **ajouter une colonne de devise** — `ALTER TABLE` manuel sur une table
  peuplée, `create_all` n'émettant que du `CREATE` conditionnel ; et il faudrait
  ensuite décider ce que veut dire `min_market_cap=2e9` sur une colonne
  multidevise, ce qui ramène à la conversion ;
- **servir la borne de montant sur le seul périmètre US**, donc un screener à
  deux univers selon la borne active — ce qui est exactement ce que le §6
  recommande de dire plutôt que de faire.

Les six autres bornes sont des **ratios sans unité** et voyagent. Deux nuances
mesurées : `debt_to_market_cap` est bien sans unité, mais son numérateur et son
dénominateur viennent de deux devises différentes — il exige donc que
`total_debt_currency` et `price_currency` **coïncident** — 21 cas `same` et 13
`minor_unit` (un facteur 100, pas un change) le permettent, les 12 cas
`fx_needed` non, soit **74 % des cotations** de la PR #117 ; et le rendement du
dividende, lui, est entièrement dans la devise de cotation et passe partout, à
condition d'appliquer la règle des sous-unités qu'`app/services/total_return.py`
porte déjà.

**4. Le CIK, qui n'existe pas hors SEC — une refonte, pas une extension.**
`refresh_discovery_metrics.load_scope()` lit `(FinancialMetrics.symbol,
FinancialMetrics.cik)`, et les quatre étapes (`market`, `bulk`,
`classification`, `insiders`) sont **indexées sur le CIK** : les actions de la
page de garde viennent des cadres `dei` par CIK, la classification SIC de
`sub.txt` par CIK, les initiés des jeux Form 4 par CIK. Un émetteur hors US n'a
pas de CIK. Ce n'est donc pas une ligne de scope à élargir : c'est un **second
pipeline** dont deux étapes sur quatre (`classification`, `insiders`) n'ont
aucun équivalent hors US, et dont la troisième (`bulk`) change entièrement de
source.

**5. La cadence, qui fait partie de la livraison.**
`docs/doctrine-donnee-reconstruite.md` l'exige : une entrée dans `JOBS`, un
seuil dans `FRESHNESS_MAX_AGE_DAYS`, une source dans `_FRESHNESS_SOURCES`. Un
job de 2,3 h change de catégorie par rapport à tout ce qui existe : `estimates`
dure quelques dizaines de secondes, `universe` lit 93 Mo en flux, et
`quarterly_bulk` est déjà **hors Railway** — pour une raison de disque, pas de
temps. Un job de 2,3 h sur un conteneur Railway est un job qu'un redémarrage
coupe au milieu.

**6. Le disque et la mémoire ne sont PAS les contraintes, et il faut le dire.**
67 à 116 Mo en base, contre les 6,4 + 8,5 Mo mesurés des deux tables US et les
133 Mo *rejetés* au chantier 5 : même ordre de grandeur que ce que le dépôt a
déjà refusé une fois, donc discutable mais pas bloquant. Et l'ingestion lit un
émetteur à la fois, en 22,9 Ko médians : **la contrainte de mémoire du poste
(7,7 Go dont ~1 libre) ne mord pas ici.** Le seul chantier du dépôt dont le coût
était le disque reste `quarterly_bulk`, avec ses 1,41 Go ; celui-ci n'en a
aucun, et c'est justement pourquoi son coût est ailleurs.

### 3.4 Les huit bornes, une par une — trois ne suivraient pas

Même si le coût du §3.1 était payé, le screener hors US ne porterait pas les huit
mêmes bornes. Ce que la profondeur de 4 exercices et la devise autorisent :

| borne | ce qu'elle exige | hors US | pourquoi |
|---|---|---|---|
| `min_roe` / `max_roe` | 1 exercice, ratio sans unité | **passe** | `stockholders_equity` et `net_income` sur 48/48 (PR #117) |
| `min_piotroski` | 2 exercices comparés | **passe** | 9/9 mesuré sur ASML.AS ; la base d'actions déclarée règle le critère d'émission |
| `min_altman_z2` | 1 exercice, aucun prix | **passe** | c'est le Z″ (1995), pas le Z d'origine — celui-là reste `null` faute de code SIC |
| `min_roic` | 1 exercice + dette courante | **passe, et probablement MIEUX** | `Current Debt` est à 44/48 chez Yahoo, là où le ROIC SEC plafonne à 13,6 % faute de tag de dette courante |
| `min_dividend_yield` / `max_` | dividende ÷ cours, même devise | **passe**, au prix d'un appel de plus | les deux sont en devise de COTATION ; la règle des sous-unités d'`app/services/total_return.py` s'applique, et `get_dividends` n'est pas dans les six appels comptés |
| `max_debt_to_market_cap` | dette (devise de publication) ÷ capitalisation (devise de cotation) | **partiel — 74 %** | 21 cas `same` + 13 `minor_unit` (facteur 100, pas un change) passent ; les 12 cas `fx_needed` non |
| `min_market_cap` / `max_` | un MONTANT dans une devise | **NE PASSE PAS** | `discovery_metrics.market_cap` est un `Float` sans colonne de devise, et sa clé de tri s'appelle `market_cap_usd` |
| `min_revenue_cagr_5y` | **6 exercices** (`end_year − 5` et `end_year`) | **NE PASSE PAS** | la source en sert 4 |
| `min_revenue_cagr_3y`, `min_net_income_cagr_3y` | 4 exercices | **passe sans marge** | exactement les 4 servis ; un exercice incomplet (Rio Tinto 2025) les fait tomber |
| `sort=` | dérive des colonnes ci-dessus | suit | `sort=market_cap_usd` deviendrait un tri sur une colonne multidevise |

**Deux bornes tombent, une est dégradée à 74 %, deux passent sans marge.** Sur
les huit que le brief nomme, `min_market_cap` est celle qui coûte le plus à
perdre : c'est la question de départ d'un screener (« entre 2 et 10 Md€ »), et
son obstacle est un `ALTER TABLE` plus une décision de conversion que le dépôt a
déjà tranchée dans l'autre sens.

### 3.5 Le verdict

**NON à l'échelle de l'univers hors US.** Trois raisons, dans l'ordre de force,
et la première n'est pas une question de moyens :

1. **190 000 à 327 000 requêtes par rafraîchissement vers un point d'entrée
   privé, non contractuel, sans limiteur** — une collecte systématique là où le
   dépôt ne fait aujourd'hui que servir des requêtes. Le dépôt impose un
   limiteur par régulateur, « sans exception de commodité » ; il n'a rien à
   opposer à celui-là, et le mauvais résultat n'est pas un chantier raté mais un
   **bannissement par IP qui casse aussi les quinze familles de production** que
   `docs/phase0/non-us-coverage.md` mesure comme déjà servies par yfinance hors
   US.
2. **La moitié de ce coût serait dépensée pour rien** : 51,1 % de réussite
   mesurée, et les échecs coûtent les mêmes six appels. Un chantier qui paie
   327 000 requêtes pour 27 850 émetteurs servis paie **11,7 requêtes par
   émetteur effectivement obtenu**.
3. **Deux des huit bornes ne suivraient pas de toute façon** — le CAGR 5 ans par
   la profondeur, la capitalisation en montant par le schéma et par une doctrine
   déjà tranchée. Un screener « hors US » qui refuse deux de ses huit bornes et
   en dégrade une troisième n'est pas le screener qu'on croit livrer.

**Ce que ce non ne dit PAS** : il ne dit pas qu'une autre source ferait mieux.
Le §5 mesure qu'aucune n'existe aujourd'hui — l'index ESEF gratuit couvre
3 919 entités **sans l'Allemagne**, et le point d'accès unique européen n'ouvre
qu'en 2027, avec les comptes en 2028. Le choix réel n'est donc pas « Yahoo ou une
archive », c'est **« Yahoo, ou attendre 2028, ou un périmètre réduit »**.

**Le « oui » partiel existe, et il est mesurable.** Il est au §4.

---

## 4. LE OUI PARTIEL — où, et défendu par des chiffres

### 4.1 La piste du brief qui meurt en une requête

Le brief proposait de partir des « émetteurs qui portent déjà une capitalisation
dans `discovery_metrics` ». Mesuré :

```
émetteurs hors place US portant un market_cap dans discovery_metrics : 0
lignes d'univers hors place US jointes à financial_metrics           : 0
```

**Zéro, et par construction** : `discovery_metrics` est scopée par
`financial_metrics`, elle-même scopée par le CIK. La piste ne donne pas un
sous-ensemble, elle donne l'ensemble vide. Écartée, pour une raison nommée.

### 4.2 La liste de places principales, et ce qu'elle laisse dehors

Aucun champ de `universe` ne porte « place principale » : la liste est donc
**explicite, écrite à la main, et contestable ligne à ligne** — 49 MIC dans
`PRIMARY_VENUE_MICS` de `scripts/measure_screener_hors_us.py`. Ce qu'elle laisse
dehors et qui mériterait discussion, mesuré :

| MIC omis | place | lignes |
|---|---|---:|
| XKOS | Kosdaq (Séoul, croissance) | 1 092 |
| ROCO | Taipei Exchange | 758 |
| XCNQ | Canadian Securities Exchange | 597 |
| XCOL | Colombie | 432 |
| AQXE | Aquis (Londres) | 295 |
| MISX | Moscou | 248 |
| BVCA | Caracas | 110 |
| DSMD | Doha | 71 |
| XFKA, XSAP | Fukuoka, Sapporo | 45 |
| XLIT, XTAL, XRIS | Vilnius, Tallinn, Riga | 71 |
| NEOE | NEO (Canada) | 27 |

Soit **~3 750 lignes**, 4 % du dénominateur hors US. Les inclure ne changerait
aucun ordre de grandeur du §4.4 ; les omettre est un choix, pas une mesure, et
c'est dit ici pour qu'un lecteur puisse le refaire autrement.

### 4.3 Le critère qui marche, et celui qui ne marche pas

Deux hypothèses du brief, testées l'une contre l'autre sur le rendement
**marginal** en appels par émetteur réellement servi :

| piste | appels | servis | **appels par émetteur SERVI** |
|---|---:|---:|---:|
| **F** place principale, Large+Mega | 11 688 | 1 558 | **7,5** |
| **D** place principale, vivant | 189 654 | 23 882 | **7,9** |
| **A** tout hors US, vivant | 326 940 | 27 850 | **11,7** |
| marginal F → D | +177 966 | +22 324 | **8,0** |
| marginal D → A | +137 286 | +3 968 | **34,6** |

**Le rapport valeur/coût est PLAT entre F et D (7,5 contre 7,9) et s'effondre
au-delà de D (34,6).** Trois conséquences, toutes chiffrées :

1. **La liste de places principales est le critère qui porte.** Elle coûte 58 %
   des appels de la piste A et rend **86 %** de ses émetteurs servis.
2. **Le seuil de taille n'améliore pas l'efficacité, il réduit le périmètre.**
   7,5 contre 7,9 appels par émetteur servi : l'écart est dans le bruit, et le
   gain de taux de réussite (+4,4 points) a un intervalle de confiance qui
   recouvre entièrement celui de D. Choisir F **plutôt que** D serait un choix
   de périmètre assumé, pas une optimisation.
3. **Aller au-delà de D coûte 4,4 fois plus cher par émetteur obtenu.** C'est la
   frontière, et elle est mesurée.

**Une variante à préférer si la liste de places devait être contestée** : la
piste **B** — tout hors US, moins les places secondaires allemandes, moins
OTCM — rend **35 486 émetteurs pour 212 916 appels** sans exiger d'énumérer 49
MIC à la main. Elle est une **liste NOIRE** (trois viviers écartés) là où D est
une liste BLANCHE (49 places admises), et le dépôt a déjà tranché cette
opposition dans l'autre sens : « une liste noire devient fausse toute seule ; une
liste blanche exige qu'on vienne l'ouvrir » (`SECURITY_TYPES`, module
portefeuille). Son taux de réussite n'a pas été mesuré — il est nécessairement
entre 51,1 % et 75,6 % — donc **elle coûte 12 % de plus que D pour un rendement
au mieux égal.** Retenue seulement comme repli.

Et le critère de taille a un défaut propre, mesuré : `universe.market_cap` est
une **catégorie textuelle**, `null` sur **35 362 lignes hors US** (23 314
émetteurs, soit 43 % du dénominateur). Un seuil de taille appliqué là écarte en
silence deux émetteurs sur cinq pour absence d'étiquette, pas pour petite
taille — la doctrine `null ≠ 0` prise à revers sur le critère de sélection
lui-même.

### 4.4 Le sous-ensemble défendable, et ce qu'il coûte vraiment

**Piste D, la liste de places principales, non radiées** — 31 609 émetteurs,
189 654 appels, 2,3 h, 67 Mo, ~23 882 émetteurs servis.

Elle est défendable sur les chiffres. Elle **ne l'est pas** sur le §3.3 point 1 :
189 654 requêtes restent une collecte systématique. Le sous-ensemble résout le
gaspillage, pas la nature de l'usage.

**Si un chantier doit être engagé, c'est donc F, et pour une raison qui n'est
pas son efficacité** : **11 688 requêtes tiennent sous 30 requêtes par seconde
pendant 8 minutes, une fois par trimestre.** C'est le seul des six périmètres
dont le volume reste du même ordre que ce que le dépôt émet déjà en servant des
requêtes — donc le seul où le point 1 du §3.3 ne mord plus. (Le volume émis en
service courant n'a pas été mesuré ici ; ce qui est mesuré, c'est que 885 appels
en rafale à ~23 appels/s n'ont produit aucun 429.) 1 948 émetteurs, 8 min 36 s,
4,2 Mo, ~1 558 servis. C'est un screener hors US
**limité aux grandes capitalisations des places principales** — le périmètre
qu'un investisseur particulier européen regarde effectivement — et c'est le seul
périmètre où le coût ne pose aucune des six questions du §3.3, sauf la troisième
(la capitalisation en montant), qui reste entière.

Le chiffre à garder pour l'arbitrage n'est pas la part du dénominateur — elle est
mécaniquement égale à la part du coût, les deux étant proportionnelles au même
facteur 6. C'est celui-ci : **F rend 1 558 émetteurs servis, soit 5,6 % de ce que
rend A, pour 3,6 % de son coût.** Le rapport est donc favorable, mais d'un
facteur 1,6 seulement — ce n'est pas un compromis avantageux, c'est **un autre
produit**, et il faut le présenter comme tel plutôt que comme une première étape
vers A.

---

## 5. UNE SOURCE EN MASSE HORS US — ce qui a été sondé

L'archive SEC est ce qui rend le chemin US soutenable : **une requête** pour
6 989 émetteurs. La question est de savoir s'il existe un équivalent gratuit et
légal pour l'Europe et pour l'Asie. Les mesures ci-dessous sont de **première
main** sur la piste principale (§5.1), et documentaires sur les autres.

### 5.1 `filings.xbrl.org` — la seule piste sérieuse, et elle échoue sur la géographie

L'index des dépôts **ESEF** tenu par XBRL International. ESEF est obligatoire
depuis l'exercice 2020 pour tout émetteur d'un marché réglementé de l'UE : le
rapport annuel est déposé en **iXBRL**, taxonomie `ifrs-full`. C'est
structurellement le bon candidat.

**Mesuré en direct le 2026-09-19** (`mass-source` du script conservé ;
39 appels émis, aucune clé, aucun quota annoncé) :

| mesure | valeur |
|---|---|
| `GET /api/filings` → `meta.count` | **25 912 dépôts** |
| `GET /api/entities` → `meta.count` | **7 357 entités** |
| licence | `/docs/about` : « *there are no restrictions on the ways that the data can be used* » |
| réserve annoncée | `/docs/api` : « *we reserve the right to alter the API at any time, including applying rate limits or withdrawing it completely* » |

**Et ce sont des rapports COMPLETS, pas des métadonnées.** Chaque dépôt porte un
`json_url` (xBRL-JSON, format OIM) et le plus souvent un `package_url` (le zip
déposé). Un rapport ouvert au hasard sert bien des faits exploitables —
`ifrs-full:Assets`, `value`, `unit: iso4217`, période — donc de quoi calculer un
ROE ou un Z″.

Quatre pesées de rapports xBRL-JSON, mesurées :

| dépôt | octets | secondes |
|---|---:|---:|
| UA 2020-12-31 | 309 486 | 0,195 |
| UA 2020-12-31 | 1 189 138 | 0,506 |
| PL 2022-12-31 | **11 063 567** | 3,087 |
| PL 2022-12-31 | 2 644 390 | 0,906 |

**La répartition par pays est ce qui tue la piste**, et elle est mesurée pays par
pays :

| pays | dépôts | pays | dépôts |
|---|---:|---|---:|
| **UA** | **9 782** | PL | 877 |
| GB | 2 948 | IT | 872 |
| DK | 2 200 | BE | 709 |
| SE | 1 415 | NL | 657 |
| FR | 1 179 | AT | 601 |
| FI | 1 169 | ES | 542 |
| NO | 958 | LU | 266 |
| **DE** | **0** | **IE** | **0** |
| **BG** | **0** | **LI** | **0** |

Quatre constats, dans l'ordre de gravité :

1. **L'ALLEMAGNE EST À ZÉRO. L'IRLANDE AUSSI.** Confirmé par `/docs/about` : pas
   d'accès aux données DE et IE. Pas un DAX. Or l'Allemagne est le premier bloc
   européen de notre univers — **1 388 émetteurs de siège allemand vivants** et
   **979 sur XETR**. Une source européenne sans l'Allemagne n'est pas une source
   européenne.
2. **38 % des dépôts sont ukrainiens** (9 782), issus du régime national
   ukrainien (`UAIFRS`, pas ESEF), massivement des sociétés **non cotées**, et
   sans `package_url`. Le périmètre ESEF/UKSEF réel est de **16 130 dépôts pour
   3 919 entités distinctes** (identifiées par LEI), sur 27 pays et les exercices
   2020 à 2025.
3. **Il n'y a AUCUNE archive en masse.** L'index se télécharge en 13 requêtes et
   ~25 Mo — ça, c'est du bulk. Les rapports, non : **16 130 requêtes**, et
   148 à 225 Go de zips, ou 14 à 73 Go en xBRL-JSON. Contre **une requête et
   1,41 Go** côté SEC. Ce n'est pas le même objet.
4. **Le recoupement avec notre univers est impossible à mesurer exactement** :
   les entités sont identifiées par **LEI**, et `universe` ne porte ni LEI ni
   ISIN. Ce qui se compare, ce sont les ordres de grandeur : **3 919 entités
   ESEF contre 8 288 émetteurs de notre univers sur les places européennes
   couvertes** — au mieux 47 %, et zéro sur les 979 de XETR.

**Verdict : partiellement utilisable, pour un périmètre européen amputé de
l'Allemagne, et pour rien du tout en Asie.** 3 919 entités, c'est **7,2 % du
dénominateur hors US** — et c'est le même ordre de grandeur que la piste G du
§4 (4 647), obtenue en 27 882 appels Yahoo au lieu de 16 130 appels et 14 à
73 Go.

**Le point qui jouerait EN SA FAVEUR, s'il fallait un jour la retenir** : le
dépôt sait déjà lire `ifrs-full`. `xbrl_facts.CONCEPTS` porte un
`Concept(kind, period_type, usgaap, ifrs)` depuis la `v4`, et la règle de
priorité sémantique des chaînes de tags IFRS est écrite et testée. Ce qu'il
faudrait écrire est **l'enveloppe** — xBRL-JSON (OIM) n'a pas la forme des
companyfacts SEC — pas le mapping des concepts. Le chantier est donc plus petit
qu'il n'y paraît, et c'est la seule piste dont on puisse le dire.

### 5.2 ESAP — la bonne réponse, et elle n'existe pas avant 2028

Le **European Single Access Point** (règlement UE 2023/2859) est exactement
l'objet cherché : un point d'accès unique, machine, aux informations
réglementées de l'UE. Il **n'est pas en service**. Le calendrier légal, par
phases : collecte auprès des *collection bodies* à partir de juillet 2026,
**ouverture au public le 10 juillet 2027**, et les informations qui nous
intéressent — celles des directives comptable et CSRD — **en janvier 2028**,
puis 2029 et 2030 pour les phases suivantes.

**Écartée parce qu'elle n'existe pas encore**, et c'est le seul motif. À
réinterroger en 2028 : c'est la piste qui rendrait ce document caduc.

### 5.3 Les autres pistes, et le motif de chaque échec

| piste | ce qui existe | verdict |
|---|---|---|
| **EDINET** (FSA, Japon) | API v2 gratuite, **mais** une `Subscription-Key` est exigée et la documentation impose ~3 s entre deux appels | **écartée pour l'ACCÈS EN MASSE** : à 3 s par appel, les 3 054 lignes japonaises de XJPX coûteraient ~2,5 h pour l'index seul. Pas d'archive |
| **OpenDART** (FSS, Corée) | clé de 40 caractères obligatoire, plafond constaté ~20 000 requêtes/jour, **et une page de téléchargement en masse** des états financiers KOSPI/KOSDAQ en TXT | **la piste la plus prometteuse d'Asie**, et la seule à offrir quelque chose qui ressemble à un dump. Couvre **un pays** : 630 émetteurs XKRX + 1 089 XKOS dans notre univers |
| **OAM nationaux** (AMF/BALO, Bundesanzeiger, NSM du FCA) | 27 mécanismes nationaux, un par État membre, chacun avec sa propre interface | **écartée** : c'est la raison d'être d'ESAP. 27 intégrations pour couvrir ce qu'une archive couvrirait, et l'Allemagne — celle qui manque le plus — est précisément derrière le Bundesanzeiger |
| **Registres de comptes déposés** (INPI, Companies House) | comptes annuels déposés au greffe | **écartée pour ce besoin** : ces registres visent les sociétés au sens large, pas les cotées, et le format y est majoritairement non structuré ou dans un schéma national sans lien avec `ifrs-full` |
| **HKEX, SGX, ASX, SEDAR+, CVM, BSE/NSE** | portails de dépôt, par émetteur | **non mesuré en détail**, et aucun n'annonce d'archive complète gratuite. C'est le trou d'exploration de ce document, et il porte sur ~18 251 émetteurs de places asiatiques |
| **jeux de données académiques / Hugging Face** | non trouvé d'équivalent redistribuant ces dépôts en masse | **écartée faute d'objet** |

### 5.4 La réponse, en une ligne

**Non, il n'existe pas d'équivalent de `companyfacts.zip` pour l'Europe et
l'Asie.** Ce qui existe est (a) un index ESEF gratuit, permissif et
machine-lisible qui couvre **3 919 entités sans l'Allemagne ni l'Irlande**, au
prix de 16 130 requêtes et 14 à 73 Go ; (b) un point d'accès unique européen qui
**ouvrira en 2027 et ne portera les comptes qu'en 2028** ; (c) pour l'Asie, des
API nationales à clé et à quota, dont une seule — OpenDART — offre un semblant de
dump, pour un seul pays.

Ce que ça change pour le verdict du §3 : **l'alternative à Yahoo n'existe pas
aujourd'hui**, donc le choix n'est pas « Yahoo ou une archive », c'est « Yahoo, ou
attendre 2028, ou rien ». C'est ce qui rend la recommandation du §6 — dire la
limite plutôt que la combler — moins un pis-aller qu'une position tenable pour
dix-huit mois.

---

## 6. QUE FAIRE EN ATTENDANT — proposition, non implémentée

### 6.1 Ce qui est déjà servi, vérifié en production

Revérifié le 2026-09-19 par le chemin que l'utilisateur atteint :
`country=Japan&mic=all&min_roe=15` rend `total: 9`, les neuf sur XNYS/XNAS, avec
`financial_filters.applied: ["min_roe"]`,
`financial_filters.universe: "sec_xbrl_filers_us"` et la note complète.

Le front l'afficherait depuis sa PR #61 — **non vérifié ici**, le dépôt front
n'est pas atteignable depuis ce chantier, et `docs/non-us-coverage.md` ne le dit
pas non plus. La leçon de la clé partagée s'applique : vérifier une bascule
front, c'est lire le bundle réellement servi, pas l'état d'un dépôt. Le
recommander sans l'avoir lu serait le même faux vert.

**Le mécanisme fonctionne et il est honnête.** La question du brief est de savoir
s'il suffit.

### 6.2 Proposition : garder le 200, ajouter UN champ, ne pas refuser

**Ne pas passer au refus (409 ou 422).** Trois raisons, dans l'ordre :

1. **Un refus serait faux sur les lignes où le zéro est vrai.** La requête
   `country=Japan&mic=all&min_roe=15` rend 9 lignes réelles, correctement
   filtrées. Refuser la requête parce que l'univers est partiel jetterait des
   résultats justes. Le cas à zéro et le cas à neuf sont **la même requête** :
   on ne peut pas refuser l'un sans refuser l'autre.
2. **La requête est bien formée.** C'est la doctrine des codes du dépôt : 422
   pour un corps invalide, 404 pour une ressource qui n'existe pas, 200 pour une
   réponse partielle qui se nomme. Un univers partiel n'est aucun des deux
   premiers — c'est exactement la situation de `history_sampling: "weekly_last"`
   et de `coverage.gaps`, servies en 200 avec leur limite nommée.
3. **Le contrat est déjà servi.** Le remplacer par une erreur à gérer côté
   appelant est un coût certain pour un bénéfice non mesuré — et si le front
   n'affiche pas encore la note (cf. §6.1), le levier est de **le vérifier**,
   pas de changer le code de statut du back.

**Ce qui manque, en revanche, est un chiffre, et c'est ce que je propose
d'ajouter** : `financial_filters` dit *quel* univers il couvre, mais jamais
**combien la borne a écarté**. Mesuré sur le cas du brief :

| `country=Japan`, vivantes | lignes |
|---|---:|
| total | **5 617** |
| avec une ligne dans `financial_metrics` | **31** |
| **sans aucune ligne dans `financial_metrics`** | **5 586** |
| avec un `roe` non nul | 26 |

L'appelant lit aujourd'hui « total: 9 » et une note en prose. Il ne peut pas
savoir que **5 586 lignes sur 5 617 — 99,4 %** sont sorties parce que la borne
n'avait rien à leur appliquer, et non parce qu'elles échouaient au critère. La
note dit que ça arrive ; elle ne dit pas que ça arrive à 99,4 %.

Proposition, un seul champ additif :

```json
"financial_filters": {
  "applied": ["min_roe"],
  "universe": "sec_xbrl_filers_us",
  "rows_without_metrics_in_scope": 5586,
  "note": "…"
}
```

Le compte des lignes qui satisfont **tous les filtres catégoriels** et n'ont
**aucune ligne** dans `financial_metrics`. Il transforme « je ne sais pas » en un
nombre, ce qui est précisément ce que le brief reproche au zéro muet — et un
99,4 % se lit d'un coup d'œil là où trois phrases de note demandent d'être lues.

Coût : un `count(*)` de plus, seulement quand une borne est active. À **mesurer
avant de livrer** : `name` n'est pas indexé et le screener fait déjà un parcours
séquentiel sur 112 671 lignes, donc une jointure de plus ne se suppose pas
gratuite.

**Deux corrections gratuites, mesurées ici, et qui ne demandent aucune
ingestion** — elles valent probablement plus que le champ ci-dessus, et sont
inscrites au `docs/backlog.md` (entrées 3 et 4) plutôt que corrigées, puisque ce
chantier n'écrit rien dans `app/` :

- **`exchange=LSE` seul rend 0.** Le défaut `mic` reste sur la liste blanche
  américaine et `exchange` ne le lève pas, alors que 4 177 lignes portent
  `exchange = 'LSE'`. Déjà nommé au point ouvert n° 6 de
  `docs/non-us-coverage.md`, toujours ouvert, et c'est le piège de découverte le
  plus probable pour un utilisateur qui cherche Londres.
- **`universe.delisted` n'est pas fiable** (`RPS.L`, racheté en 2023, y est
  `false`). Se corrige dans `scripts/refresh_universe.py` et pas dans un
  consommateur, sinon chacun réinvente sa garde. Son effet est immédiat sur la
  qualité de toute découverte, financière ou non — et il déplace la moitié de
  l'écart mesuré au §4.3.

### 6.3 Et l'issue qui n'exige aucun chantier

`/fundamentals/long` et `/quality` répondent déjà sur toute cotation que Yahoo
couvre, et la note du screener y renvoie. Pour l'usage réel — « j'ai repéré
AIXTRON, est-elle de qualité ? » — **la chaîne est complète aujourd'hui** :
`/discovery/search` trouve la cotation locale, `/quality` sert huit familles de
scores sur neuf. Ce qui manque n'est pas la donnée d'un titre, c'est le
**balayage** de l'univers, et c'est exactement ce que le §3 chiffre à 190 000
requêtes.

---

## 7. CE QUE JE N'AI PAS MESURÉ, et ce qu'il faudrait faire

1. **Le plafond horaire ou journalier de Yahoo.** Délibérément : le mesurer
   demande d'émettre quelques milliers d'appels, et le mauvais résultat est un
   bannissement par IP qui casserait aussi la production. Pour le mesurer sans
   ce risque : le faire depuis une IP jetable, en montant par paliers, et
   s'arrêter au premier 429. C'est **le préalable** à tout chantier au-delà de la
   piste F.
2. **Le taux de réussite de la strate G** (Mid+Large+Mega). Interpolable entre
   75,6 % et 80,0 %, non mesuré — 4 647 émetteurs, 25 appels de plus par strate
   suffiraient.
3. **La précision du proxy de nom.** Les deux biais sont montrés (§1.3), aucun
   n'est chiffré. Il faudrait un identifiant que `universe` ne porte pas.
4. **Le coût d'un `count(*)` de `rows_without_metrics_in_scope`** sur les
   requêtes les plus larges. `name` n'étant pas indexé, le screener fait déjà un
   parcours séquentiel ; une jointure de plus doit être mesurée, pas supposée.
5. **La couverture du dividende et du prix hors US** pour les bornes
   `min_dividend_yield` et `min_market_cap`. Le chemin de la PR #117 sert les
   états, pas les dividendes : `get_dividends` est un appel de plus, non compté
   dans les six.
6. **Le nombre exact d'entrées périmées de `universe`.** `RPS.L` le prouve, le
   volume ne l'est pas.
7. **L'accès en masse aux états financiers en ASIE hors Corée et Japon.** HKEX,
   ASX, SGX, TWSE/TPEx, BSE/NSE, SEDAR+ et la CVM brésilienne n'ont pas été
   sondés en détail. C'est le trou d'exploration assumé de ce document, et il
   porte sur **18 251 émetteurs de places asiatiques vivants** — 33,5 % du
   dénominateur, contre 8 288 pour les places européennes. Si une de ces places
   publiait un dump, elle vaudrait plus que tout le §5.1.
8. **Le recoupement entre les 3 919 entités ESEF et notre univers.** Impossible
   sans LEI ni ISIN dans `universe` ; les 47 % du §5.1 sont un rapport d'ordres
   de grandeur, pas une intersection.

---

## 8. REPRODUIRE LES MESURES

`scripts/measure_screener_hors_us.py`, **lecture seule**, quatre sous-commandes :

```bash
python -m scripts.measure_screener_hors_us denominator     --out denominateur.txt
python -m scripts.measure_screener_hors_us unit-cost       --out cout_unitaire.txt
python -m scripts.measure_screener_hors_us random-success  --out reussite.txt --n 25 --seed 0.77
python -m scripts.measure_screener_hors_us mass-source     --out source_masse.txt
```

`mass-source` ne touche pas la base et n'appelle pas Yahoo : il interroge
`filings.xbrl.org` (39 appels, aucune clé). C'est la seule sous-commande qui
restera juste quand notre base aura changé, et la seule dont le résultat peut
changer sans que nous ayons rien fait — l'API annonce elle-même pouvoir être
retirée.

Trois propriétés à ne pas perdre en le modifiant :

- **il ouvre son propre moteur** plutôt que d'appeler `app.db.init_db`, dont le
  `create_all` toucherait le schéma de production ;
- **le tirage est reproductible** (`setseed`) : un échantillon qu'on ne peut pas
  refaire n'est pas une mesure ;
- **toute sortie va dans un fichier UTF-8**, jamais dans un `print`. La console
  Windows est en cp1252 et un nom d'émetteur hors cp1252 lèverait
  `UnicodeEncodeError` **au milieu d'un run** — c'est-à-dire entre la mesure et
  sa lecture, exactement ce que `CLAUDE.md` interdit.

`--n` et `--seed` bornent le nombre d'appels : à `--n 25`, trois strates, six
appels par émetteur, c'est **450 appels** par exécution. Le savoir avant de
lancer est la seule protection qui existe, faute de limiteur.
