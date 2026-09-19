# Le CIK déclarant dans les familles SANS faits XBRL — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Les mesures qui la justifient sont dans
`docs/phase0/cik-cinq-familles.md` ; la règle exécutable et ses constantes
vivent dans `app/services/cik_resolution.py`.

Ce chantier est la suite directe de `docs/cik-entite-vide.md` (PR #124). Celle-ci
a réglé la résolution ticker → CIK **pour les seules familles qui lisent des
faits XBRL**, et a explicitement refusé de l'étendre : son recoupement chiffré
ne s'applique pas à une famille qui ne lit aucun fait. C'était la bonne
décision, et ce chantier ne la contredit pas — il mesure ce qu'elle avait laissé
ouvert.

## Le défaut

Les trois tickers que la PR #124 substitue affirmaient, sur `/governance`,
**« aucun proxy déposé »**. C'est faux sur les trois : le proxy existe sous le
CIK déclarant, et il est daté.

```
XOM   /governance  200  unavailable_reason='no_proxy_filed'   proxy réel : 2026-04-08
CLBK  /governance  200  unavailable_reason='no_proxy_filed'   proxy réel : 2025-04-25
DMRC  /governance  200  unavailable_reason='no_proxy_filed'   proxy réel : 2026-03-24
XOM   /filings     200  cik='0002115436'  29 dépôts           3 554 sous le CIK déclarant
```

Un `no_proxy_filed` faux se lit comme un **fait sur la société**. C'est pire
qu'un refus : un refus dit qu'on n'a pas pu regarder, celui-ci affirme qu'il n'y
a rien à voir.

## Le périmètre, et il est décidé par la mesure

| famille | d'où vient son CIK | décision |
|---|---|---|
| `/filings` | `get_submissions` → `get_cik` | **fusionné** |
| `/governance` | `get_submissions` puis `Filing(cik, accession)` | **fusionné** |
| `/filing-alerts` | `get_submissions` | **fusionné** (famille non listée au cadrage) |
| `/filings/search` | `ciks=<get_cik>` | **les deux CIK**, un seul appel |
| `/insiders` | `edgar.Company(symbol)` | **non touché** |
| `/ownership-filings` | `edgar.Company(symbol)` | **non touché** |
| `/holders` | `thirteenf_breadth`, par ticker | **hors sujet** |
| `/short-interest` | FINRA, par `symbolCode` | **hors sujet** |

`/holders` et `/short-interest` ne portent **aucune occurrence** de `cik` dans
leurs modules. Les toucher « par cohérence » serait exactement l'erreur que la
PR #124 a évitée trois fois.

### Pourquoi `/insiders` et `/ownership-filings` sont REFUSÉS

Trois raisons, toutes mesurées, et la première suffirait.

1. **Nous ne contrôlons pas leur CIK.** Elles passent par `edgar.Company(symbol)`
   et edgartools a son propre mapping : il résout `XOM` → **34088** et `CLBK` →
   **1723596**, c'est-à-dire déjà le CIK déclarant. Leur imposer le CIK de notre
   table ferait passer `/ownership-filings` de 20 blocs à **0** sur `XOM` et de 1
   à **0** sur `CLBK` : le comportement actuel est meilleur que tout ce que notre
   table peut produire.
2. **Une substitution perdrait la donnée fraîche.** Un Form 4 et un 13D/G sont
   déposés **contre** l'émetteur, et après la réorganisation les tiers changent
   de cible à une date précise : dernier Form 4 sous l'ancien CIK le 2026-07-14
   pour `CLBK`, premier sous le nouveau le 2026-07-22 (2026-05-18 / 2026-05-20
   sur `DMRC`). Substituer `DMRC` supprimerait ses 18 Form 4 et ses 3 blocs
   13D/G les plus récents.
3. **L'union ne tient pas dans le budget.** `ownership` coûte déjà 6,30 s sur
   `XOM` et 6,53 s sur `KO`, `insiders` 8,72 s sur `CLBK` et 10,45 s sur `KO`,
   sous un plafond dur de 18 s dont le `PARSE_BUDGET_SECONDS` de 10 s est
   dimensionné pour **un seul** côté. Doubler l'ensemble à parser ferait mordre
   le budget systématiquement et sortir la moitié de la donnée en
   `parse_skipped_budget`, aujourd'hui à **0** sur les trois.

Le gain réel serait d'**un ticker sur trois** (`DMRC` seul). Refusé, inscrit en
point ouvert, et le jour où ce sera fait, ce sera une **union** — jamais une
substitution.

## La règle : on HÉRITE, et on le dit

**Aucune nouvelle règle de substitution n'est introduite.** La décision servie
est exactement celle de `cik_resolution`, ses quatre conditions comprises. Ces
familles ne lisent aucun fait XBRL : elles n'ont rien recoupé, donc elles
**héritent** d'une preuve établie ailleurs. C'est défendable — la preuve porte
sur l'**identité des deux entités**, pas sur les dépôts servis — mais ça doit
être dit, et `cik_source` le dit :

```json
"cik_source": {
  "cik": "0002115436",
  "entity_name": "ExxonMobil Holdings Corp",
  "origin": "company_tickers_json",
  "substituted": false,
  "merged": true,
  "reporting_cik": "0000034088",
  "reporting_entity_name": "Exxon Mobil Corporation",
  "reporting_cik_origin": "sec_entity_index_and_fact_crosscheck",
  "rows": {
    "rows_from_mapped_cik": 29,
    "rows_from_reporting_cik": 998,
    "rows_total": 1027,
    "duplicate_accessions_dropped": 2
  },
  "row_columns": ["cik"],
  "entity_names_key": "cik_entity_names",
  "proof_inherited_from": "fundamentals_long_xbrl_fact_crosscheck",
  "proof_note": "Cette famille ne lit AUCUN fait XBRL : elle n'a rien recoupé elle-même…",
  "evidence": { "facts_compared": 138, "facts_contradicted": 0, "…": "…" },
  "decision_doc": "docs/cik-cinq-familles.md"
}
```

`substituted` reste **`false`**, et ce n'est pas un détail : rien n'a été
remplacé. Un `true` laisserait croire que les dépôts du CIK de la table ont
disparu, alors qu'ils sont tous là et nommés ligne à ligne. Le bloc est servi
sur **tous** les émetteurs, avec `merged: false` quand il n'y a rien à
fusionner — « pas de fusion » est une information, pas une absence.

## `/filings` : on FUSIONNE, et voici pourquoi ce n'est pas le choix par défaut

C'était la question la moins évidente du chantier. Trois réponses étaient
possibles ; deux sont mesurablement fausses.

| | ce que ça cache |
|---|---|
| servir le CIK de la table (statu quo) | 30 ans d'histoire — `XOM` : 3 554 dépôts contre 29, dont 7 10-K et 6 DEF 14A rien que dans `recent` |
| servir le CIK déclarant seul | l'entité qui dépose **aujourd'hui**, le `8-K12B` qui documente la réorganisation elle-même, et — sur `CLBK` — **le dépôt le plus récent des deux côtés** (2026-09-09 contre 2026-07-21) |
| **l'union, CIK par ligne** | rien |

La deuxième ligne est décisive : choisir le CIK déclarant rendrait `/filings`
*plus ancien* qu'aujourd'hui sur `CLBK`. Aucun des deux index ne porte
l'histoire complète, donc aucun « CIK nommé » n'est défendable sur les trois
cas.

Quatre propriétés de la fusion, chacune imposée par une mesure :

1. **Déduplication par `accessionNumber`.** Mesuré : **2** accessions communes
   aux deux CIK sur `XOM`, **1** sur `DMRC`. Une concaténation servirait le même
   dépôt deux fois.
2. **Le CIK est porté par la LIGNE.** Mesuré : la même accession lue avec le CIK
   de l'en-tête fait échouer **chaque** champ de gouvernance en
   `FilingNotFoundError` et rend un payload quasi vide **en 0,4 s** — rapide,
   plausible, silencieusement dégradé, sans qu'aucune exception ne remonte.
3. **Le NOM n'est pas une colonne.** La version naturelle — un `entityName` par
   ligne — coûte **~19 Ko** (deux valeurs répétées 1 027 fois) et fait passer
   `XOM` de 198 838 à **217 367 octets**, donc **au-dessus du plafond de
   transport MCP de 200 Ko**, comme les deux autres. Le nom vit à la racine dans
   `cik_entity_names`, deux entrées. La mesure a tranché entre deux formes
   défendables et a préservé deux tickers sur trois côté MCP au lieu d'aucun.
4. **L'en-tête n'est pas fabriqué.** Il reste celui de l'entité que le ticker
   désigne aujourd'hui. Les deux CIK n'ont pas le même `ein` (135409005 contre
   414104094, mesuré par la PR #124) : ce ne sont pas deux noms d'une même
   personne morale, et aucun en-tête de synthèse ne serait défendable.

Coût assumé : `/filings` sur `CLBK` pèse 208 828 octets et sera **refusé par le
transport MCP**, qui nomme `ticker_filings_search`. Ce n'est pas une classe de
problème nouvelle — `BAC` (1,78 Mo) et `JPM` (4,57 Mo) le sont déjà — et la
description de l'outil est corrigée en conséquence : elle annonçait « XOM 6 049
octets », ce qui est devenu faux, et **une description est une garantie**.

## Le déclencheur est gratuit, et c'est ce qui rend le coût nul

`/fundamentals/long` sait qu'il faut chercher parce que son parse rend 0
concept. Ces familles ne parsent aucun fait. Le déclencheur retenu est donc
**« le CIK de la table ne dépose aucune forme de rapport annuel (`10-K`,
`10-KT`, `20-F`, `40-F`, `/A` compris) dans `submissions.filings.recent` »**,
lu sur un document que ces familles téléchargent de toute façon.

Mesuré sur 97 tickers réels : **0 faux positif sur 82 émetteurs normaux**, `JPM`
(26 190 dépôts, 70 pages supplémentaires, **1** annuel dans `recent`), `BAC`,
`GS` et les 20-F/40-F compris. Les 15 qui déclenchent sont les 3 substitués, les
11 que la PR #124 refuse déjà, et `SPY` — un trust d'ETF qui ne déposera jamais
de 10-K.

**Ce n'est qu'un pré-filtre.** Il décide seulement s'il vaut la peine de payer
la décision ; les quatre conditions de `cik_resolution` tranchent ensuite,
**condition (1) comprise** — elle se lit sur les faits XBRL, pas sur l'index.
Remplacer la condition (1) par ce pré-filtre serait inventer une règle.

## Budget de débit

Tout passe par `SEC_LIMITER`, index full-text compris.

| chemin | appels ajoutés |
|---|---|
| `/filings`, `/governance`, `/filing-alerts` sur un ticker non concerné | **0** — le pré-filtre se lit sur l'index déjà téléchargé |
| `/filings/search` sur un ticker non concerné | **+1** (`submissions`) sur un cache froid, **0** sinon |
| chemin substitué, par ticker et par semaine | **3** (companyfacts × 2, index full-text) + **1** (`submissions` du candidat, caché 24 h) |
| `/filings/search` sur un ticker substitué | **0** — `efts` accepte une liste de CIK |

Trois tests verrouillent ces comptes, dont celui qui compte **exactement un**
appel SEC sur `/filings` d'un émetteur normal. Et le chemin réel a été parcouru
une fois, en comptant les appels au niveau du transport httpx :

| ticker | `/filings` | fusion | appels SEC |
|---|---:|---|---:|
| `XOM` | 1,51 s | oui | **5** |
| `CLBK` | 3,62 s | oui | **5** |
| `DMRC` | 2,04 s | oui | **5** |
| `EOG` | **0,22 s** | non | **1** |
| `AAPL` | **0,24 s** | non | **1** |

Le `+1` de `/filings/search` est le seul endroit où le coût n'est pas
strictement nul, et il est nommé plutôt que masqué : c'est la seule des quatre
familles à ne pas lire l'index `submissions`, dont le pré-filtre a besoin.
L'appel est le même objet, la même clé et le même TTL de 24 h que `/filings`.
L'alternative — laisser cette route sur le seul CIK de la table — aurait fait
qu'un 10-K listé par `/filings` serait introuvable par `/filings/search` :
deux endpoints de la même famille en contradiction.

Le pipeline complet, à froid : **3 appels, 3,1 à 3,7 Mo, 0,85 à 1,95 s**. La
décision est cachée 7 jours, **le négatif comme le positif**. Une panne de
l'index full-text ne devient jamais un 503 : le service renonce et sert l'index
de la table tel quel.

## Le budget de TEMPS de `/governance` ne tient pas sur `XOM`, et on le dit

`GOVERNANCE_HARD_TIMEOUT_SECONDS` reste à **18 s**. Il n'est pas remonté : il
est borné par les 20 s du front.

Mesuré, trois passes dans le même processus : `XOM` **16,46 s** puis 0,98 s et
0,88 s ; `CLBK` 2,42 s puis 0,25 ; `DMRC` 1,78 s puis 0,20. **Le coût n'est pas
le parse mais le téléchargement** — sur l'objet déjà chargé, tous les champs
réunis coûtent 0,93 s, dont 0,72 pour `pay_vs_performance`. Et ce cache est par
processus, pas sur disque : deux processus successifs ont payé 16,74 s puis
16,46 s.

Conséquence, nommée plutôt que masquée : **le premier appel sur un worker froid
sortira en 503 à 18 s sur `XOM`**, d'autant que `CLAUDE.md` mesure la production
1,5× plus lente que le local sur ce chemin. La relance répond (0,98 s, le thread
orphelin ayant terminé son téléchargement) et le payload est alors caché 7
jours — le comportement que `CLAUDE.md` documente déjà sur `EOG`. Il n'y a
**aucun levier sur le parse** : on ne lit pas le pay ratio d'Exxon sans
télécharger le proxy d'Exxon. Le seul levier serait une tâche de fond, hors
périmètre.

**Et un 503 reste strictement meilleur qu'un `no_proxy_filed` faux.**

## Versions de cache

| payload | constante | de | à | pourquoi |
|---|---|---|---|---|
| `governance` | `EDGARService._GOVERNANCE_CACHE_VERSION` | `v1` | **`v2`** | forme (`cik_source`) ET contenu : trois tickers passaient d'une affirmation **fausse** à un proxy réel |
| `filing_alerts` | `EDGARService._FILING_ALERTS_CACHE_VERSION` | `v1` | **`v2`** | contenu : 3 → 30, 6 → 19, 6 → **58** alertes |
| `filings_search` | `EDGARService._FILINGS_SEARCH_CACHE_VERSION` | (aucune) | **`v2`** | contenu : `ciks` peut porter les deux CIK (`XOM` : 79 → 1 120 documents). La clé n'avait pas de version ; l'ajouter invalide par construction |

**Non bumpés, et la raison vaut comme règle :**

- **`submissions`** — son entrée reste l'objet de la SEC, octet pour octet. La
  fusion est composée **à la requête** (3,8 à 6,8 ms), donc rien de nouveau n'est
  caché. On ne bumpe pas un cache dont le contenu ne change pas, même quand le
  code qui le consomme change — même règle que `history_…_raw` et
  `ticker:risk_metrics:v1` à la PR #104.
- **`holders` (`_CACHE_KEY_VERSION`), `smart_money`, `ownership`,
  `short_interest`** — ces familles ne sont pas touchées. Les bumper
  prétendrait qu'elles ont changé.
- **`quality`** — `load_issuer` continue de lire l'index brut pour le seul code
  SIC, identique sous les deux CIK (mesuré : 2911/2911, 6035/6035, 7373/7373).
  Passer par l'index résolu coûterait des appels pour un champ qui ne bouge pas.

**Aucun troisième cache n'a été ajouté** par-dessus les deux index : deux caches
superposés multiplient leurs retards.

## Aucun outil MCP ajouté

Le compteur épinglé dans les quatre fichiers de test reste à **73**
(`1 + 35 + 37`). Quatre descriptions changent — `ticker_filings`,
`ticker_filings_search`, `ticker_governance` et `ticker_filing_alerts` — parce
qu'une description est une garantie et que trois de leurs affirmations
devenaient fausses : les 6 049 octets de `XOM`, le `no_proxy_filed` présenté
comme un fait, et le périmètre d'un seul CIK.

## Ce qui reste ouvert

1. **`/insiders` et `/ownership-filings` restent sur le CIK d'edgartools**, et la
   donnée y est répartie sur les deux CIK selon la date. Une **union** le jour
   où le budget le permettra, jamais une substitution.
2. **`/governance` sur `XOM` sortira en 503 sur un worker froid.** Le levier est
   une tâche de fond, pas une seconde de plus au mur.
3. **Le pré-filtre et la condition (1) pourraient théoriquement diverger** sur un
   ticker dont le CIK de la table déposerait un rapport annuel sans porter de
   série XBRL annuelle. Mesuré nul sur la population réelle (3 sur 3) ; à
   remesurer si un quatrième ticker entre dans la substitution.
4. **`SPY` paie 1 appel `efts` par semaine** pour un refus garanti par nature.
5. **Le bulk `financial_metrics` n'est toujours pas résolu** — point ouvert
   hérité de la PR #124, inchangé.
