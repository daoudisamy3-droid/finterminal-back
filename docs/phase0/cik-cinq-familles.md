# Phase 0 — le CIK déclarant dans les familles SANS faits XBRL (mesures du 2026-09-19)

`CLAUDE.md` n'est pas versionné : les mesures de référence de ce chantier sont
ici, la décision dans `docs/cik-cinq-familles.md`.

Ce chantier est la suite directe de `docs/cik-entite-vide.md` (PR #124), qui a
réglé la résolution ticker → CIK **pour les seules familles qui lisent des
faits XBRL** et a explicitement refusé de l'étendre aux autres, faute de
mesure. Point de départ relevé en production le 2026-09-19 :

```
XOM   /filings     200  data.cik='0002115436'   29 dépôts, 6 214 octets
      /governance  200  unavailable_reason='no_proxy_filed'
CLBK  /governance  200  unavailable_reason='no_proxy_filed'
DMRC  /governance  200  unavailable_reason='no_proxy_filed'
AAPL  /governance  200  unavailable_reason=None
```

Les trois substitués de la PR #124 affirment « aucun proxy déposé ». **C'est
faux sur les trois** : le proxy existe sous le CIK déclarant (§4). Un
`no_proxy_filed` faux se lit comme un fait sur la société, donc il est pire
qu'un refus.

Toutes les mesures ci-dessous passent par `SEC_LIMITER`
(`app/services/rate_limiter.py`), index full-text compris.

---

## 1. Quelles familles dépendent RÉELLEMENT du CIK ? Trois réponses, pas deux

La question a été posée au code **et** à la production. Elle a trois réponses
distinctes, et c'est la troisième qui décide du périmètre.

| famille | d'où vient son CIK | dépend de `company_tickers.json` ? |
|---|---|---|
| `/filings` | `get_submissions` → `get_cik` | **oui** |
| `/filings/search` | `search_filings` → `ciks=<get_cik>` | **oui** |
| `/governance` | `get_submissions` puis `Filing(cik, accession)` | **oui** |
| `/filing-alerts` | `get_submissions` | **oui** — famille non listée au cadrage, trouvée ici |
| `/insiders` | `edgar.Company(symbol)` — mapping **d'edgartools** | non : autre mapping |
| `/ownership-filings` | `edgar.Company(symbol)` — mapping **d'edgartools** | non : autre mapping |
| `/holders` | table `thirteenf_breadth`, indexée par ticker | **non** — `grep -n "cik" app/services/holders.py` : aucune occurrence |
| `/short-interest` | FINRA, indexé par `symbolCode` | **non** — idem sur `finra.py` et `short_interest.py` |

`/holders` et `/short-interest` ne portent **pas une seule occurrence** de
`cik` dans leurs modules. Ils ne sont pas touchés, et les toucher « par
cohérence » serait exactement l'erreur que la PR #124 a évitée trois fois.

### La mesure qui change tout : edgartools ne résout PAS le même CIK que nous

`Company(symbol).cik`, mesuré le 2026-09-19 :

| ticker | `company_tickers.json` | **edgartools** | d'accord ? |
|---|---|---|---|
| `XOM` | 0002115436 (ExxonMobil Holdings Corp) | **34088** (EXXON MOBIL CORP) | non |
| `CLBK` | 0002115119 (Columbia Financial, Inc./MD/) | **1723596** (Columbia Financial, Inc.) | non |
| `DMRC` | 0002119322 (Digimarc Corp) | **2119322** (Digimarc Corp) | oui |
| `AAPL` | 0000320193 | 320193 | oui |

**Sur deux des trois tickers substitués, edgartools est DÉJÀ sur le CIK
déclarant.** `/insiders` et `/ownership-filings` ne servent donc pas le CIK de
notre table, et leur imposer notre CIK serait une **régression mesurable** :
le CIK de la table porte 0 Form 4 et 0 bloc 13D/G sur `XOM` et `CLBK` (§2). Le
détail du refus est au §6.

---

## 2. Sous quel CIK les tiers déposent-ils ? La réponse est « les DEUX », et la
   frontière est une DATE

Un Form 4 et un 13D/G sont déposés **contre** l'émetteur. Après une
réorganisation de holding, la question n'a pas de réponse unique. Mesuré sur
`submissions.filings.recent` des six CIK :

| ticker | forme | CIK de la table | CIK candidat |
|---|---|---:|---:|
| `XOM` | Form 3 | **0** | 28 |
| `XOM` | **Form 4** | **0** | **301** |
| `XOM` | SCHEDULE 13D/A + 13G + 13G/A | **0** | 8 |
| `XOM` | SC 13D + 13D/A + 13G + 13G/A | **0** | 27 |
| `XOM` | Form 144 | **0** | 3 |
| `XOM` | DEF 14A | **0** | **6** |
| `XOM` | 10-K | **0** | **7** |
| `CLBK` | Form 3 | **19** | 7 |
| `CLBK` | **Form 4** | **36** | **900** |
| `CLBK` | DEF 14A | **0** | 4 |
| `CLBK` | 10-K | **0** | 4 |
| `DMRC` | Form 3 | 2 | 26 |
| `DMRC` | **Form 4** | **18** | **585** |
| `DMRC` | SCHEDULE 13D/A | **2** | 2 |
| `DMRC` | SCHEDULE 13G | **1** | 0 |
| `DMRC` | 13D/G legacy + SCHEDULE 13G/A | **0** | 68 |
| `DMRC` | Form 144 | **0** | 13 |
| `DMRC` | DEF 14A | **0** | **16** |
| `DMRC` | 10-K | **0** | **14** |

Les dates disent le mécanisme, et il n'a rien d'ambigu :

| ticker | dernier Form 4 sous le candidat | premier Form 4 sous la table |
|---|---|---|
| `XOM` | 2026-07-01 | — (aucun) |
| `CLBK` | 2026-07-14 | **2026-07-22** |
| `DMRC` | 2026-05-18 | **2026-05-20** |

**Les initiés et les blocs visent l'ancien CIK AVANT la réorganisation et le
nouveau APRÈS**, avec une bascule nette de quelques jours. Aucun des deux CIK
ne porte l'histoire complète, et sur `XOM` — dont la holding n'est registrant
que depuis le 2026-07-01 — **aucun tiers n'a encore déposé sous le nouveau
CIK**. Pour ces deux familles, la bonne réponse serait une **union**, jamais
une substitution : substituer perdrait les 36 Form 4 de `CLBK` et les 18 Form
4 + 3 blocs courants de `DMRC`.

À l'inverse, **les rapports annuels et les proxies ne sont QUE d'un côté** :
0 DEF 14A et 0 10-K sous les trois CIK de la table, 6/4/16 DEF 14A et 7/4/14
10-K sous les trois candidats. C'est la famille documentaire qui se résout sans
ambiguïté, et c'est elle qui décide du périmètre retenu.

---

## 3. `/filings` — les deux volumes, et pourquoi ni l'un ni l'autre ne suffit

| ticker | CIK de la table | CIK candidat |
|---|---|---|
| `XOM` | **29** dépôts, 2026-07-01 → 2026-08-28, 0 page supp. | **3 554** dépôts (1 000 dans `recent` + 2 pages), 1994-03-04 → 2026-08-07 |
| `CLBK` | **82** dépôts, 2026-03-06 → **2026-09-09** | **1 900** (1 008 + 1 page), 2017-12-05 → 2026-07-21 |
| `DMRC` | **39** dépôts, 2026-03-12 → 2026-08-18 | **1 174** (1 000 + 1 page), 2008-06-23 → 2026-06-08 |

Les deux moitiés sont réelles et **aucune ne répond seule** :

- servir la table cache 30 ans d'histoire (`XOM` : 7 10-K, 6 DEF 14A, 20 10-Q
  rien que dans `recent`) ;
- servir le candidat cache l'entité qui dépose **aujourd'hui**, et perd le
  `8-K12B` — l'avis de successeur qui **documente la réorganisation
  elle-même** — plus 23 `S-8 POS`, 3 `8-K` et 1 `10-Q` sur `XOM` ;
- sur `CLBK` le point le plus RÉCENT est du côté de la table (**2026-09-09**,
  contre 2026-07-21 pour le candidat). Choisir le candidat rendrait `/filings`
  *plus ancien* qu'aujourd'hui.

### Deux pièges mesurés de la fusion

1. **Des accessions sont communes aux deux CIK** : **2 sur `XOM`**, **1 sur
   `DMRC`**, 0 sur `CLBK`. Une concaténation naïve servirait le même dépôt deux
   fois. La déduplication par `accessionNumber` est obligatoire.
2. **Le CIK doit être porté par la LIGNE, pas par l'en-tête.** Mesuré : en
   passant à `_fetch_governance_sync` l'accession du proxy du candidat avec le
   CIK **de l'en-tête**, chaque champ échoue en `FilingNotFoundError` et le
   payload revient **quasi vide en 0,36 à 0,46 s** — une réponse rapide,
   plausible, silencieusement dégradée. Avec le CIK de la ligne, les mêmes
   accessions rendent un proxy complet (§4).

L'en-tête, lui, n'est **pas** fabriqué : la PR #124 a mesuré que l'`ein` diffère
entre les deux CIK (135409005 contre 414104094 sur `XOM`) — ce n'est pas la
même personne morale, et aucun en-tête de synthèse ne serait défendable.

### Taille servie, et la colonne qu'il a fallu RETIRER

Mesuré sur le chemin réel (§10), payload complet `cik_source` compris :

| ticker | aujourd'hui | fusionné, servi | 200 Ko (204 800) ? |
|---|---:|---:|---|
| `DMRC` | 7 555 | **196 768** (1 038 lignes) | passe |
| `XOM` | 6 154 | **198 838** (1 027 lignes) | passe |
| `CLBK` | 14 111 | **208 828** (1 090 lignes) | **REFUSÉ par le transport MCP** |

La première version portait **deux** colonnes par ligne, `cik` et
`entityName` — la forme naturelle, chaque ligne entièrement auto-descriptive.
Mesurée, elle porte `XOM` à **217 367 octets** : les deux mêmes noms répétés
sur 1 027 lignes coûtent **~19 Ko**, et **les trois tickers passaient alors
au-dessus du plafond**. Le nom vit donc à la racine, dans
`cik_entity_names` — deux entrées, ~100 octets — et chaque ligne s'y rattache
par son CIK. Le CIK par ligne, lui, est **irréductible** : c'est lui que
`select_proxy` utilise pour construire le dépôt, et l'en-tête donnerait le
mauvais (cf. le piège ci-dessus).

C'est la mesure qui a tranché entre deux formes défendables, et elle a préservé
deux tickers sur trois côté MCP au lieu d'aucun.

Le refus de `CLBK` n'est pas une classe de problème nouvelle : `BAC`
(1 780 938) et `JPM` (4 568 807) sont déjà refusés, et `ticker_filings` nomme
déjà `ticker_filings_search` en `narrow_with`. Coût CPU de la fusion :
**3,8 à 6,8 ms**.

---

## 4. `/governance` — le proxy existe, et le voici

| ticker | accession retenue | `pay_ratio` servi | `pay_vs_performance` | résolutions |
|---|---|---|---|---|
| `XOM` | 0001193125-26-147614 (2026-04-08) | **181** — CEO 33 059 068 $, médiane 183 084 $, `consistent: true` | 5 exercices | 6, dont 6 avec recommandation |
| `CLBK` | 0001104659-25-039386 (2025-04-25) | **1** — CEO 2 759 021 $, médiane 101 757 $, `consistent: false` | 5 exercices | 3 |
| `DMRC` | 0001437749-26-009586 (2026-03-24) | **7** — CEO 2 449 771 $, médiane 210 175 $, `consistent: false` | 3 exercices | 5, dont 4 |

`parse_failed: 0` et `degraded_fields: []` sur les trois. Les recoupements
internes de `governance.py` fonctionnent sans modification — `CLBK` et `DMRC`
sortent en `consistent: false`, ce qui est exactement ce que ce champ existe
pour dire.

### Le budget de temps ne tient pas sur `XOM`, et on le dit plutôt que de
    remonter le plafond

`GOVERNANCE_HARD_TIMEOUT_SECONDS` vaut **18 s**, borné par les 20 s du front.
Mesuré, trois passes consécutives dans le même processus :

| ticker | passe 1 (à froid) | passe 2 | passe 3 |
|---|---:|---:|---:|
| `XOM` | **16,46 s** | 0,98 s | 0,88 s |
| `CLBK` | 2,42 s | 0,25 s | 0,23 s |
| `DMRC` | 1,78 s | 0,20 s | 0,18 s |

Témoins, chemin nominal inchangé : `EOG` 2,83 s, `KO` 7,66 s, `AAPL` 4,04 s.

**Le coût n'est pas le parse, c'est le téléchargement.** Décomposé sur l'objet
déjà chargé : `Filing(...)` 0,00 s, `.obj()` 0,00 s, `pay_vs_performance`
0,72 s, tous les autres champs sous 0,10 s — **0,93 s au total**. Les 16,46 s
sont les documents du proxy d'Exxon (document plus `xsd`/`lab`/`pre`/`def`)
tirés de la SEC, et ce cache est **par processus, pas sur disque** : deux
exécutions successives dans deux processus distincts ont payé 16,74 s puis
16,46 s.

Conséquence, assumée et nommée : **`XOM` est à 1,54 s du plafond en local, et
`CLAUDE.md` mesure la production 1,5× plus lente à froid sur ce chemin (2,5 à
14,7 s contre 0,9 à 9,9 s en local). Le premier appel sur un worker froid
sortira donc en 503 à 18 s.** Le plafond n'est **pas** remonté : il est borné
par le front. La relance répond 200 (mesuré : 0,98 s dans le même processus,
le thread orphelin ayant terminé son téléchargement), et le payload est alors
caché 7 jours. C'est le comportement que `CLAUDE.md` documente déjà sur `EOG`
(« un appel en rafale a rendu un 503 ; la relance a répondu 200 »).

Il n'y a **aucun levier sur le parse** : on ne lit pas le pay ratio d'Exxon
sans télécharger le proxy d'Exxon. Le seul levier serait une tâche de fond,
hors périmètre. **Et un 503 reste strictement meilleur qu'un `no_proxy_filed`
faux** : le premier dit qu'on n'a pas pu regarder, le second affirme une chose
fausse sur la société.

---

## 5. `/filing-alerts` et `/filings/search` — deux gains à coût nul

### `/filing-alerts` : la famille que le cadrage ne listait pas

Elle lit le même `submissions` et hérite donc de la fusion sans une ligne de
réseau en plus. Mesuré, `extract_alerts` sur l'index fusionné :

| ticker | alertes aujourd'hui | alertes sur l'index fusionné | CPU |
|---|---:|---:|---:|
| `XOM` | 3 | **30** | 0,7 ms |
| `CLBK` | 6 | **19** | 0,7 ms |
| `DMRC` | 6 | **58** | 0,6 ms |

Témoins : `EOG` 22, `KO` 29, `AAPL` 18 — aucun candidat, donc aucune fusion,
donc aucun changement.

### `/filings/search` : l'union tient dans UN SEUL appel

`efts.sec.gov` accepte plusieurs CIK séparés par une virgule dans `ciks`.
Mesuré sur `q=annual report` :

| ticker | table seule | candidat seul | **les deux** | octets |
|---|---:|---:|---:|---:|
| `XOM` | 79 | 1 049 | **1 120** | 58 577 |
| `CLBK` | 43 | 248 | **291** | 58 923 |
| `DMRC` | 16 | 479 | **494** | 55 537 |

Les totaux sont additifs (`CLBK` : 43 + 248 = 291 exactement ; `DMRC` : 495
annoncés contre 494 servis, un dépôt partagé), la réponse reste sous 59 Ko, et
le coût réseau est **identique** : un appel, comme aujourd'hui. C'est le seul
endroit du chantier où l'union est gratuite.

---

## 6. Ce qui est REFUSÉ, et la mesure de chaque refus

### `/holders` et `/short-interest` — aucune dépendance au CIK

Zéro occurrence de `cik` dans `holders.py`, `finra.py`, `short_interest.py`.
`thirteenf_breadth` est indexée par ticker, FINRA par `symbolCode`. Rien à
faire, rien à bumper.

### `/insiders` et `/ownership-filings` — trois raisons, toutes mesurées

1. **Nous ne contrôlons pas leur CIK.** edgartools résout `XOM` → 34088 et
   `CLBK` → 1723596 (§1). Leur imposer le CIK de notre table ferait passer
   `/ownership-filings` de 20 blocs à **0** sur `XOM` et de 1 à **0** sur
   `CLBK`, et `/insiders` de 1 transaction à **0** sur `XOM` : le
   comportement actuel est meilleur que tout ce que notre table peut produire.
2. **Une substitution perdrait la donnée fraîche.** Les tiers déposent des
   deux côtés selon la date (§2). Sur `DMRC`, substituer le candidat
   supprimerait les 18 Form 4 et les 3 blocs 13D/G les plus récents.
3. **L'union double le travail edgartools sous un plafond de 18 s déjà
   consommé.** Mesuré aujourd'hui : `ownership` `XOM` **6,30 s**, `KO`
   **6,53 s** ; `insiders` `CLBK` **8,72 s**, `KO` **10,45 s**. Le seul
   listing du second côté coûte 0,03 à 0,63 s, mais le **parse** des 20 blocs
   et 10 préavis supplémentaires du candidat `DMRC` s'ajouterait à un
   `PARSE_BUDGET_SECONDS` de 10 s déjà dimensionné pour un seul côté : le
   budget mordrait systématiquement, et la moitié de la donnée sortirait
   dégradée (`parse_skipped_budget`). Aujourd'hui il est à **0** sur les trois.

Le gain réel serait d'**un ticker sur trois** (`DMRC` seul) pour un doublement
du coût et une dégradation systématique. Refusé, et inscrit en point ouvert.

---

## 7. Le refus par défaut est-il préservé ?

Oui, et par construction : la décision servie est **exactement** celle de
`cik_resolution`, inchangée. Aucune nouvelle règle de substitution n'est
introduite. Les **531 tickers sur 534** que la PR #124 laisse en refus nommé
gardent leur comportement, parce qu'ils n'ont pas de candidat qui passe les
quatre conditions.

### Le pré-filtre gratuit ne se déclenche sur AUCUN émetteur normal

Le point délicat est le **déclencheur** : `/fundamentals/long` sait qu'il faut
chercher parce que son parse rend 0 concept. Ces familles-ci ne parsent aucun
fait. Le déclencheur retenu est gratuit — **le CIK de la table ne dépose
aucune forme de rapport annuel (`10-K`, `10-KT`, `20-F`, `40-F`, `/A` compris)
dans `submissions.filings.recent`** — et il est lu sur un document que ces
familles téléchargent déjà.

Mesuré sur un échantillon de **97** tickers réels (méga-capitalisations,
`20-F`, gros déposants, la population B/C de la PR #124, deux ETF) :

| | tickers |
|---|---|
| se déclenche | **15** |
| ne se déclenche pas | **82** |
| **faux positifs sur un émetteur normal** | **0** |

Les 82 silencieux incluent les pires déposants du dépôt — `JPM` (26 190
dépôts, 70 pages supplémentaires, **1** annuel dans `recent`), `BAC` (11 347,
21 pages, 1), `GS` (16 217, 38 pages, 1) — et les `20-F`/`40-F` (`RIO` 23,
`TM` 42, `SAP` 30, `DEO` 28, `BABA` 13). Les 15 déclenchés sont `XOM`, `CLBK`,
`DMRC` (les trois substitués, **3 sur 3**) plus `GORO`, `NVRI`, `RNA`, `OP`,
`HYAC`, `MTAL`, `ELEV`, `CBAT`, `XPRO`, `REAX`, `DTSS` — la population que la
PR #124 refuse déjà — et `SPY`, un trust d'ETF qui ne dépose pas de 10-K.

**C'est cette mesure qui garantit le coût réseau nul sur le chemin nominal**, et
c'est aussi elle qui borne le pré-filtre à un rôle de pré-filtre : il décide
seulement s'il vaut la peine de payer la décision, et les **quatre conditions
de `cik_resolution` tranchent ensuite**, condition (1) comprise. Remplacer la
condition (1) par ce pré-filtre serait inventer une règle — précisément ce
qu'on ne fait pas.

---

## 8. Coût réseau, mesuré des deux côtés

### Chemin nominal (un émetteur que la table résout bien) : **ZÉRO appel de plus**

Le pré-filtre se lit sur le `submissions` que la famille télécharge de toute
façon (caché 24 h). Il ne se déclenche sur aucun des 82 émetteurs normaux
mesurés. Un test le verrouille : un ticker non concerné ne doit émettre aucune
requête de plus.

### Chemin substitué : 3 appels, une fois par semaine et par ticker

La décision de `cik_resolution` rejouée à froid, décomposée :

| étape | appels | octets | `XOM` | `CLBK` | `DMRC` |
|---|---|---|---:|---:|---:|
| 1. companyfacts CIK de la table | 1 | 78 Ko – 188 Ko | 0,26 s | 0,22 s | 0,18 s |
| 2. `extract_fundamentals` (CPU) | 0 | — | 0,00 s | 0,00 s | 0,00 s |
| 3. `efts` `entity_filter` | 1 | 7 – 17 Ko | 0,25 s | 0,56 s | 1,43 s |
| 4. companyfacts CIK candidat | 1 | 3,0 – 3,5 Mo | 0,31 s | 0,33 s | 0,31 s |
| 5. `latest_fact_index` ×2 + `crosscheck` | 0 | — | 0,02 s | 0,02 s | 0,01 s |
| 6. `extract_fundamentals` candidat | 0 | — | 0,01 s | 0,01 s | 0,01 s |
| **total à froid** | **3** | **3,1 – 3,7 Mo** | **0,85 s** | **1,14 s** | **1,95 s** |

Le recoupement retombe sur les chiffres de la PR #124 à l'identique — `XOM`
138 points comparés / 0 contredit / 111 montants, `CLBK` 344 / 0 / 207, `DMRC`
155 / 0 / 82 — ce qui vérifie au passage que rien n'a été affaibli.

S'y ajoute **1 appel** pour le `submissions` du candidat (caché 24 h sous son
propre namespace), et **rien** pour `/filings/search`, dont l'union tient dans
l'appel qu'il émettait déjà.

La décision est cachée 7 jours (TTL `fundamentals`), **le négatif comme le
positif** : les 531 refus ne repaient pas leur appel `efts` à chaque requête.

---

## 10. Vérification LIVE du chemin complet, sur la vraie SEC

Les tests tournent sur fixtures et doublures : le chemin réel a été parcouru une
fois, en comptant les appels sortants au niveau du transport httpx.

| ticker | `/filings` | lignes | octets | fusion | **appels SEC** |
|---|---:|---:|---:|---|---:|
| `XOM` | 1,51 s | 1 027 | 198 838 | oui | **5** |
| `CLBK` | 3,62 s | 1 090 | 208 828 | oui | **5** |
| `DMRC` | 2,04 s | 1 038 | 196 768 | oui | **5** |
| `EOG` | **0,22 s** | 1 000 | 172 886 | **non** | **1** |
| `AAPL` | **0,24 s** | 1 001 | 180 561 | **non** | **1** |

Les 5 appels du chemin fusionné, dans l'ordre : `submissions` du CIK de la
table, ses companyfacts, l'index full-text, les companyfacts du candidat,
`submissions` du candidat. Le chemin nominal en paie **un seul** — celui qu'il
payait déjà. C'est la promesse du chantier, vérifiée sur la source et pas
seulement sur une doublure.

`select_proxy` rend, sur l'index fusionné, le CIK de la LIGNE : 34088, 1723596
et 1438231 — jamais celui de l'en-tête. Alertes extraites : 30, 19, 58 contre
22 (`EOG`) et 18 (`AAPL`) sur les témoins non fusionnés. Recherche plein texte :
1 120, 291, 494 documents sur `q=annual report`.

Le recoupement rejoué en live retombe exactement sur les chiffres de la
PR #124 : 138/0/111, 344/0/207, 155/0/82. Rien n'a été affaibli.

---

## 11. Ce qui reste ouvert

1. **`/insiders` et `/ownership-filings` restent sur le CIK d'edgartools**, et
   la donnée y est répartie sur les deux CIK selon la date (§2, §6). Le gain
   d'une union serait d'un ticker sur trois pour un doublement du coût sous un
   plafond de 18 s. Le jour où ce sera fait, c'est une **union** qu'il faudra
   écrire, jamais une substitution — la mesure du §2 est formelle.
2. **`/governance` sur `XOM` sortira en 503 sur un worker froid** (§4). Le
   plafond n'est pas remontable ; le levier serait une tâche de fond qui
   pré-chauffe les proxies lourds, pas une seconde de plus sur le mur.
3. **Le pré-filtre et la condition (1) de `cik_resolution` pourraient
   théoriquement diverger** : un ticker dont le CIK de la table dépose un
   rapport annuel dans `recent` mais ne porte aucune série XBRL annuelle serait
   substitué par `/fundamentals/long` et pas par `/filings`. Mesuré nul sur la
   population réelle (3 substitués sur 3 déclenchent le pré-filtre) ; à
   re-mesurer si un quatrième ticker entre dans la substitution.
4. **`SPY` paie 1 appel `efts` par semaine** pour un refus garanti : c'est un
   trust d'ETF, il ne déposera jamais de 10-K. Coût négligeable, mais c'est la
   trace qu'un pré-filtre calé sur le rapport annuel attrape aussi les
   véhicules qui n'en déposent pas par nature.
5. **Le bulk `financial_metrics` n'est toujours pas résolu** (point ouvert
   hérité de la PR #124, inchangé ici).
6. **Deux champs de la SEC nomment la même entité différemment, et les deux sont
   servis.** Relevé en live sur `DMRC` : `submissions.name` du CIK déclarant dit
   « Old Digimarc CORP », son `companyfacts.entityName` dit « Digimarc CORP ».
   `cik_entity_names` porte le premier (il vient de l'index servi),
   `cik_source.reporting_entity_name` le second (il vient de la preuve). Ce n'est
   pas une incohérence de notre part, ce sont deux champs de la source qui ne
   disent pas la même chose ; les aligner obligerait à choisir lequel a raison,
   et rien ne le dit. Nommé plutôt que masqué.
