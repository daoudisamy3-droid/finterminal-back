# Phase 0 — le CIK déclarant derrière une entité vide (mesures du 2026-09-19)

`CLAUDE.md` n'est pas versionné : les mesures de référence de ce chantier sont
ici, la décision dans `docs/cik-entite-vide.md`.

Point de départ, relevé en production le 2026-09-19 :

```
http 200 /ticker/XOM/profile
http 404 /ticker/XOM/fundamentals/long   entity_without_xbrl_facts
http 404 /ticker/XOM/quality             entity_without_xbrl_facts
```

`XOM` — l'une des plus grosses capitalisations du marché — ne sert aucune
donnée financière. Le refus de la PR #115 est exact et honnête ; il n'est pas
la meilleure réponse possible.

Outillage : `scripts/extract_cik_resolution_fixtures.py` fige ce qui est rejoué
par `tests/test_cik_resolution.py`. Tous les appels sortants de ce chantier
passent par `SEC_LIMITER` (`app/services/rate_limiter.py`).

---

## 1. Ampleur, reproduite sur la table du jour

Croisement des **10 438** entrées de `company_tickers.json` (2026-09-19) avec
les **20 378** entrées de l'archive bulk `companyfacts.zip` (2026-09-18),
extraction par `xbrl_facts.extract_fundamentals`, hors réseau.

| cas | tickers | dont regex US |
|---|---|---|
| **OK** — au moins une série | 8 186 | 7 737 |
| **A** — CIK absent de l'archive | 1 265 | 1 251 |
| **B** — CIK présent, aucune taxonomie extraite | 453 | 433 |
| **C** — CIK présent, taxonomie extraite, **0 série** | **534** | **474** |

La mesure du 2026-09-18 (`docs/phase0/xbrl-concepts-v7.md` §4) donnait
529 / 469 sur 10 422 tickers : la table a gagné 16 entrées, la population du
défaut 5. **Le défaut ne se résorbe pas tout seul** — il suit les
réorganisations de holdings, qui arrivent en continu.

Le cas **C** est le périmètre de ce chantier : ces CIK DÉPOSENT en `us-gaap` ou
`ifrs-full`, donc ils passent la gate de taxonomie ; ce sont leurs faits qui ne
viennent d'aucun rapport annuel.

---

## 2. Que publie la SEC sur le lien ticker → CIK ? Quatre sources, deux utiles

| source | ce qu'elle rend pour `XOM` | indépendante de `company_tickers.json` ? |
|---|---|---|
| `www.sec.gov/files/company_tickers.json` | CIK **2115436** « ExxonMobil Holdings Corp » | — (c'est elle) |
| `www.sec.gov/files/company_tickers_exchange.json` | CIK **2115436**, même titre | **non** — même table, autre forme |
| `www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=XOM&output=atom` | CIK **0000034088** « EXXON MOBIL CORP » | **oui** |
| `efts.sec.gov/LATEST/search-index?entityName=XOM` | `display_names` : `EXXON MOBIL CORP  (XOM)  (CIK 0000034088)` **et** `ExxonMobil Holdings Corp  (XOM)  (CIK 0002115436)` | **oui** |

Deux tables de tickers distinctes cohabitent donc chez la SEC, et elles ne
disent pas la même chose. Trois autres champs ont été relevés et **ne servent
pas** :

- **`submissions[0000034088].tickers` vaut `[]`.** Le CIK qui publie les
  comptes ne porte PAS le ticker dans son propre index de dépôts — c'est le
  contraire de ce que le bon sens suggère, et une règle « le `submissions` du
  candidat doit citer le ticker » aurait écarté XOM, DMRC et NVRI ;
- **`ein` diffère** (135409005 contre 414104094) : ce n'est pas la même
  personne morale, la succession n'est pas une identité fiscale ;
- **`entityName` des companyfacts est IDENTIQUE des deux côtés** — « Exxon
  Mobil Corporation » sous les deux CIK. Cf. §6 : c'est ce qui rend le
  rapprochement par nom non seulement risqué, mais inutile.

`browse-edgar` a été écarté comme **proposeur** de candidat : il est muet sur
`NVRI`, `CSDX` et `SPCX`, et c'est un CGI de l'ancien EDGAR. Il reste utile
comme recoupement indépendant — mesuré, il désigne le même CIK que l'index
full-text sur **11 des 15** candidats d'une première passe, et n'en contredit
que 2 (`CLBR`, un SPAC que la règle finale refuse de toute façon).

**Un 500 du full-text est transitoire.** Première passe : 44 tickers sur 987 en
HTTP 500, dont `XOM` et `CNI`, rejoués à l'identique en 200 quelques minutes
plus tard. Une reprise avec attente croissante ramène la population complète à
**987/987 en HTTP 200**. Le service, lui, ne réessaie pas : il renonce et
laisse le refus nommé (un refus retardé vaut mieux qu'un 503 fabriqué).

---

## 3. L'attachement de ticker seul aurait été un désastre

Un appel par ticker sur les 987 tickers des cas B et C
(`entityName=<T>&forms=10-K,20-F,40-F`), agrégat `entity_filter`, filtre sur le
**ticker exact** de `display_names`, dédupliqué par CIK, CIK de la table exclu :

| candidats distincts | tickers |
|---|---|
| 0 | **964** |
| 1 | **23** |
| ≥ 2 | 0 |

Les 23, avec ce qu'une substitution sur ce seul champ aurait servi :

| ticker | CIK de la table | candidat nommé par la SEC | ce que la substitution aurait servi |
|---|---|---|---|
| `XOM` | 2115436 Exxon Mobil | **34088** Exxon Mobil | ✅ les comptes d'ExxonMobil |
| `CLBK` | 2115119 Columbia Financial /MD/ | **1723596** Columbia Financial | ✅ |
| `DMRC` | 2119322 Digimarc | **1438231** Digimarc | ✅ |
| `NVRI` | 2104052 Enviri Corp | 45876 ENVIRI CORPORATION | ⚠️ des comptes **contredits** (§5) |
| `RNA` | 2093101 Atrium Therapeutics | 1599901 Avidity Biosciences | ⚠️ 1 688 M$ de fonds propres contre −63 M$ |
| `GORO` | 1515964 Goldgroup Mining | 1160791 Gold Resource Corp | ❌ 27 ans du **précédent porteur du ticker** |
| `OP` | 2119416 OpenPayd Global | 1869467 OceanPal Inc. | ❌ un armateur (SIC 4412) pour un prestataire de paiement (7389) |
| `SHOT` | 2104879 RMG ML Sports | 1760903 BONK, INC. | ❌ 218 M$ d'actif contre 31 M$ |
| `HYAC`, `HYAC-UN` | 2111838 Haymaker V | 1970509 Haymaker 4 | ❌ le SPAC **précédent** du même sponsor |
| `BRKH`, `BRKHU`, `BRKHW` | 2098707 Burtech II | 1871638 Blaize Holdings | ❌ la société issue de la fusion du SPAC précédent |
| `CLBR`, `CLBR-UN` | 2091024 Colombier III | 1995413 Colombier II | ❌ SPAC précédent |
| `MTAL` | 2107724 Metals Acquisition II | 1950246 MAC Copper | ❌ SPAC précédent |
| `AKTS` | 2035832 Aktis Oncology | 1584754 Akoustis Technologies | ❌ un fabricant de filtres RF pour un laboratoire |
| `ELEV` | 2131124 Elevation Acquisition | 1783032 Elevation Oncology | ❌ |
| `SHOT`, `REAX`, `XPRO`, `CBAT`, `DTSS`, `CIB` | … | … | cf. §5 |

**Au moins douze des 23 sont une autre société.** Le mécanisme est toujours le
même : un ticker est **réattribué**, et un index qui l'attache historiquement à
deux CIK ne dit pas lequel le porte aujourd'hui. C'est la mesure qui interdit de
s'arrêter à ce champ.

---

## 4. Trois discriminants structurels, essayés et REJETÉS

Chacun paraissait décisif. Chacun a été mesuré sur les 18 paires candidates.

### 4.1 Le numéro de dossier Exchange Act — rejeté, et il retenait le PIRE cas

Sous la Rule 12g-3, un successeur reprend l'enregistrement du prédécesseur :
on attend donc un `001-…` partagé. Mesuré sur `submissions.filings.recent.fileNumber` :

| ticker | numéros du CIK de la table | numéros du candidat | partagé |
|---|---|---|---|
| `XOM` | 001-43384 | 000-12627, **001-02256**, 001-38035 | **aucun** |
| `CLBK` | 001-43410 | 001-38456 | aucun |
| `DMRC` | 001-43301 | 001-34108 | aucun |
| `NVRI` | 001-43207 | 001-03970, **001-43207** | **001-43207** |

**Un seul partage existe, et c'est `NVRI`** — précisément la paire dont les
comptes se contredisent sur 116 points. La règle aurait refusé les trois vrais
cas et retenu le seul faux : elle est pire que rien.

### 4.2 Le `8-K12B` (avis de successeur) — rejeté

Le formulaire dit « je suis le successeur d'un émetteur enregistré », sans dire
de qui. Mesuré : `XOM`, `CLBK`, `DMRC`, `REAX`, `CBAT`, `XPRO` le déposent…
**et `GORO` aussi.** Goldgroup Mining est bien le successeur de quelqu'un ;
ce n'est pas Gold Resource Corp. Le champ prouve une succession, jamais
laquelle.

### 4.3 La continuité des dates de dépôt — rejetée

« Le dernier dépôt du candidat est postérieur au premier dépôt du CIK de la
table » sépare une reprise d'une réattribution… en théorie. Mesuré, elle écarte
3 paires (`CLBR`, `CLBR-UN`, `ELEV`) et **laisse passer `GORO`, `OP`, `HYAC`,
`BRKH`, `MTAL`, `SHOT` et `AKTS`** : le précédent porteur du ticker continue
généralement de déposer. Sept faux positifs sur douze ne se corrigent pas par
un seuil.

---

## 5. La preuve qui tient : les deux entités publient-elles les MÊMES comptes ?

Si les deux CIK décrivent la même société, alors les faits XBRL qu'ils
publient tous les deux sur le **même concept, la même unité et la même
période** portent la **même valeur**. C'est une contradiction vérifiable entre
champs — le seul type d'écart que la doctrine du dépôt autorise à trancher.

Déduplication par `filed` le plus récent de chaque côté, comme `xbrl_facts` :
sans elle, un retraitement passerait pour une contradiction.

Mesuré sur les 23 candidats, hors réseau, depuis l'archive bulk :

| ticker | points communs | identiques | **contredits** | montants > 1 M accordés | retenu |
|---|---|---|---|---|---|
| `CLBK` | 344 | 344 | **0** | 207 | **oui** |
| `DMRC` | 155 | 155 | **0** | 82 | **oui** |
| `XOM` | 138 | 138 | **0** | 111 | **oui** |
| `NVRI` | 457 | 341 | **116** | 256 | non |
| `RNA` | 112 | 14 | **98** | 13 | non |
| `BRKH`, `BRKHU`, `BRKHW` | 36 | 0 | **36** | 0 | non |
| `SHOT` | 35 | 0 | **35** | 0 | non |
| `AKTS` | 1 | 0 | **1** | 0 | non |
| `CBAT`, `CIB`, `CLBR`, `CLBR-UN`, `DTSS`, `ELEV`, `GORO`, `HYAC`, `HYAC-UN`, `MTAL`, `OP`, `REAX`, `XPRO` | **0** | 0 | 0 | 0 | non |

**La séparation n'a demandé aucun seuil arbitraire : 100 % ou rien.** Trois
tickers ont zéro contradiction, les vingt autres en ont ou n'ont aucun point
commun.

Ce que l'accord contient, sur `XOM` (extraits, les plus gros montants) :

| concept | période | valeur, des DEUX côtés | forme |
|---|---|---|---|
| `RetainedEarningsAccumulatedDeficit` | 2025-12-31 | 482 494 M$ | 10-Q / 10-Q |
| `Assets` | 2025-12-31 | **448 980 M$** | 10-Q / 10-Q |
| `PropertyPlantAndEquipmentNet` | 2025-12-31 | 299 373 M$ | 10-Q / 10-Q |
| `StockholdersEquityIncludingPortion…` | 2025-06-30 | 269 962 M$ | 10-Q / 10-Q |

Ce que le désaccord contient, sur `NVRI` — la paire la plus proche d'être
retenue :

| concept | période | CIK de la table | candidat |
|---|---|---|---|
| `Assets` | 2025-12-31 | 2 742 789 k$ | 2 708 671 k$ |
| `PropertyPlantAndEquipmentGross` | 2025-12-31 | 1 705 400 k$ | 2 124 622 k$ |
| `AccumulatedDepreciation…` | 2025-12-31 | 1 281 301 k$ | 1 424 958 k$ |

Et sur `SHOT`, où deux sociétés sans rapport partagent un ticker :

| concept | période | CIK de la table | candidat |
|---|---|---|---|
| `Assets` | 2026-06-30 | **218 190 044 $** | **31 590 964 $** |
| `NetCashProvidedByUsedInFinancingActivities` | S1 2026 | 217 788 924 $ | −100 000 $ |

### Le plancher de montants est mesuré, pas choisi

Un accord sur deux zéros ne prouve rien. Le plancher retenu est **10 montants
accordés au-dessus d'un million**, dans une unité de devise :

- chez les trois retenus : **82, 111, 207** ;
- chez tous les refusés : **0**.

Deux ordres de grandeur de marge des deux côtés. `NVRI` en compte 256 — ce
n'est pas le plancher qui l'écarte, ce sont ses 116 contradictions.

---

## 6. Pourquoi le rapprochement par NOM n'est pas seulement risqué : il est INUTILE

| paire | `entityName` du CIK de la table | `entityName` du candidat | comptes |
|---|---|---|---|
| `XOM` | « Exxon Mobil Corporation » | « Exxon Mobil Corporation » | s'accordent |
| `NVRI` | « ENVIRI CORPORATION » | « ENVIRI CORPORATION » | **se contredisent 116 fois** |

Les deux paires portent, dans leurs companyfacts, un `entityName` **identique
au caractère près**. Une règle de nom, même stricte, retient les deux — donc
elle retient `NVRI`, dont les comptes sont contredits. Et elle n'apporte rien
sur `XOM`, que le recoupement chiffré tranche déjà.

C'est la réponse mesurée à l'ouverture laissée par la PR #115
(`docs/phase0/xbrl-concepts-v7.md` §4.2, §7.3) : ce n'est pas la résolution qui
était refusée, c'est l'heuristique de nom. Elle reste refusée, et sur une
mesure plutôt que sur un principe.

---

## 7. Couverture, et ce que le chantier ne règle pas

| | tickers |
|---|---|
| cas C au 2026-09-19 | **534** (474 passent la regex US) |
| candidats nommés par l'index SEC | 23 (dont 21 en cas C ou B utile) |
| **substitutions retenues** | **3** — `XOM`, `CLBK`, `DMRC`, tous cas C, tous regex US |
| **refus conservés** | **531 sur 534** |

3 sur 534, c'est 0,6 % du défaut en nombre — et l'une des plus grosses
capitalisations du marché en valeur d'usage. Les 531 autres sont, par profil
mesuré au 2026-09-18 : 192 SPAC, 143 entités récentes, 72 fonds fermés et
trusts, 62 autres. Pour aucune, la SEC ne nomme un autre CIK dont les comptes
s'accordent.

**Le cas B (453 tickers) est hors d'atteinte par construction**, et ce n'est pas
un manque d'ambition : la preuve vit dans les faits du CIK de la table, donc une
entité qui n'en publie aucun d'exploitable ne peut rien recouper. `GORO` en est
l'illustration — il sort en `out_of_coverage` à la gate de taxonomie, sans qu'un
seul index soit interrogé.

**Le cas A (1 265 tickers) est un autre défaut** : le CIK n'est pas dans
l'archive, l'appel companyfacts rend 404, et la sortie est un 404 nu —
« ticker introuvable », sans étiquette. Non touché ici.

---

## 8. Coût en appels SEC

Sur le chemin nominal (un émetteur qui sert ses séries) : **zéro appel de
plus**. Un test le verrouille — un ticker servi ne doit déclencher aucune
résolution.

Sur le chemin d'échec, par ticker et **une fois par semaine** (la décision est
cachée sous le TTL `fundamentals`) :

| appel | quand |
|---|---|
| `efts.sec.gov` `entityName` + formes annuelles | toujours |
| `companyfacts/CIK{candidat}.json` | seulement si un candidat est nommé (23 tickers sur 987) |

Soit **1 appel** pour 964 tickers sur 987, et 2 pour les 23 autres. Le négatif
est caché comme le positif : sans cela, chacun des 531 refus repaierait son
appel à chaque requête. Plafond de 3 candidats examinés, jamais atteint dans la
population mesurée.

---

## 9. Ce qui reste ouvert

1. **`/filings`, `/governance`, `/ownership-filings`, `/insiders`,
   `/short-interest` continuent de lire le CIK de la table.** `XOM` y sert donc
   les 29 dépôts de l'entité holding — 6 Ko de `/filings` là où le vrai
   déposant en porte des milliers, et `no_proxy_filed` sur `/governance` alors
   que le proxy 2026 existe sous le 34088. Le recoupement chiffré ne s'applique
   pas tel quel (ces familles ne lisent pas de faits XBRL) : refermer ce trou
   demande sa propre Phase 0, et le faire « par cohérence » sans mesure serait
   exactement l'erreur que ce chantier a évitée trois fois (§4).
2. **Le bulk `financial_metrics` n'est pas résolu.** `scripts/refresh_bulk_facts.py`
   est centré CIK et ne connaît pas le ticker : les trois émetteurs substitués y
   restent sans ratios. Effet mesurable au prochain refresh trimestriel, pas
   avant.
3. **Les 453 tickers du cas B restent hors règle** (§7). Leur seule voie serait
   une preuve qui ne passe pas par leurs propres faits — aucune n'a été trouvée
   ici, et les §4.1 à 4.3 disent pourquoi les trois candidates évidentes ne
   valent rien.
4. **`RNA` est à re-mesurer après la prochaine saison de 10-K.** C'est une
   scission (`10-12B`), pas une réattribution : `Atrium Therapeutics` portera un
   jour ses propres comptes. Aujourd'hui le recoupement le refuse à juste titre
   (98 contradictions) ; il ne faudra pas conclure de ce refus que le ticker est
   condamné.
5. **Le comportement du full-text sous charge n'est pas mesuré.** 44 HTTP 500
   transitoires sur 987 appels lancés à 6 req/s. Le service renonce sans
   réessayer ; si ce taux se voyait en production, la parade serait un cache
   négatif plus court, pas un retry sous `SEC_LIMITER`.
