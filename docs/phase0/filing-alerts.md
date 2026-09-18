# Phase 0 — alertes de dépôt SEC (mesures du 2026-09-18)

Mesures qui justifient `app/services/filing_alerts.py`,
`GET /api/v1/ticker/{symbol}/filing-alerts` et l'outil MCP
`ticker_filing_alerts`. La décision est dans `docs/filing-alerts.md`. Ce
document ne se réécrit pas : une mesure se date.

## 0. Méthode

- **Source unique** : `https://data.sec.gov/submissions/CIK{cik}.json`, le
  fichier que `EDGARService.get_submissions` télécharge déjà pour `/filings`,
  `/ownership-filings` et `/governance`, et qu'il cache 24 h sous la clé
  `edgar:SUBMISSIONS:{TICKER}:FILINGS`.
- **Panel** : 43 émetteurs US, choisis pour couvrir les trois axes du
  chantier — des majors sans incident (AAPL, MSFT, KO, JNJ, PFE…), des
  émetteurs à incidents connus (Quantum, SunPower, Core Scientific, Calumet,
  Immersion, Barnes & Noble Education, MARA, RIOT, PLUG), les cinq grandes
  banques de dépôt (JPM, MS, GS, C, BAC, plus WFC), un déposant étranger
  (RIO), un ETF (SPY) et une holding neuve (XOM / `ExxonMobil Holdings Corp`,
  CIK 2115436).
- **Toutes les requêtes portent le `User-Agent` du dépôt**, espacées de
  250 ms. Une requête par émetteur, plus `company_tickers.json`.
- **Fenêtre de référence** : 24 mois au 2026-09-18, soit à partir du
  2024-09-19.

---

## 1. Ce que `submissions` contient vraiment

`filings.recent` est un dictionnaire de **16 colonnes parallèles**, identique
sur les 43 émetteurs :

```
accessionNumber  filingDate   reportDate   acceptanceDateTime  act
form             fileNumber   filmNumber   items               core_type
size             isXBRL       isInlineXBRL isXBRLNumeric
primaryDocument  primaryDocDescription
```

### 1.1 `items` existe — et il est complet à 100,00 %

C'était **le** point à trancher : un 8-K ne vaut que par son item, et l'item
est réputé ne vivre que dans le document.

| | 8-K (toutes variantes) dans `recent` | dont `items` non vide |
|---|---:|---:|
| **43 émetteurs, toute la profondeur** | **4 050** | **4 050 (100,00 %)** |

Vérifié aussi sur les variantes : `8-K/A` (112 dépôts du panel) et `8-K12B`
portent leur `items` comme un `8-K` nu. La colonne sort les items séparés par
des virgules, dans l'ordre du dépôt :

```
"5.02"
"2.02,9.01"
"1.01,2.01,2.03,3.03,5.02,5.03,9.01"
```

**Conséquence directe** : aucun item n'est deviné. L'alternative — ouvrir le
document pour y lire les en-têtes d'item — coûterait **un appel réseau par
dépôt**, soit 105 appels pour la seule fenêtre 24 mois d'AAPL et 4 050 pour
reproduire ce tableau. Le chantier coûte donc **zéro appel supplémentaire dans
le cas nominal**.

Un 8-K dont `items` serait vide n'est jamais servi comme alerte : il est
compté dans `coverage.eight_k_without_items`, qui vaut **0** sur les 43
émetteurs. La branche existe pour les ~7 700 émetteurs jamais testés.

Hors 8-K, la colonne n'est renseignée que sur des formes sans rapport
(`EFFECT`, `CT ORDER`, `D`) — jamais sur un 10-K, un 10-Q ou un NT.

### 1.2 Ce que l'index ne dit PAS

**Le motif d'un `10-K/A`.** C'est la limite la plus importante du chantier,
parce qu'elle contredit l'intuition. Un `10-K/A` peut être un retraitement de
comptes ; c'est aussi, très souvent, la Partie III (rémunération des
dirigeants, administrateurs) déposée par avenant quand le proxy sort après le
10-K. La seule colonne qui pourrait trancher répète la forme :

| `primaryDocDescription` observée sur les `10-K/A` et `10-Q/A` du panel | occurrences |
|---|---:|
| `10-K/A` | 16 |
| `FORM 10-K/A` | 15 |
| `10-Q/A` | 11 |
| `AMENDMENT NO. 1 TO FORM 10-Q` | 4 |
| `FORM 10-Q/A` | 3 |
| `AMENDMENT TO ANNUAL REPORT` | 2 |
| vide | 4 |
| `FORM 10-K AMENDMENT NO. 1 / NO 2`, `FORM - 10-K/A`, `FORM 10-Q AMENDMENT NO 2` | 1 chacune |

**Aucune ne dit pourquoi.** L'étiquette servie est donc « rapport annuel
modifié après publication », jamais « retraitement ». Le retraitement a son
propre signal, explicite et daté : l'item 4.02.

Corollaire mesuré sur Immersion (IMMR) : **4 `10-K/A` et 1 item 4.02**, à des
dates différentes (le 4.02 est du 2025-09-09). Déduire l'un de l'autre serait
faux dans les deux sens.

**Le désaccord avec l'auditeur sortant** sur un item 4.01. Il vit dans l'Item
4.01(a)(1)(iv) du document. Le chercher coûterait un appel par dépôt, pour 3
dépôts sur 43 émetteurs et 24 mois. Écarté, et la description MCP le dit.

### 1.3 Les formes NT réellement présentes

| forme | occurrences (toute profondeur, 43 émetteurs) | retenue |
|---|---:|---|
| `NT 10-Q` | 40 | oui |
| `NT 10-K` | 23 | oui |
| `NT 11-K` | 5 | **non** — retard d'un plan d'épargne salariale |
| `NT 11-K/A` | 4 | **non**, même raison |
| `NT N-CEN` | 1 | **non** — rapport de fonds |

`NT 20-F`, `NT 10-KT` et `NT 10-QT` sont dans le périmètre du code sans être
apparus dans le panel : ce sont les homologues exacts pour un déposant
étranger et un exercice de transition, et les exclure ferait dépendre la
couverture de la forme d'exercice de l'émetteur.

---

## 2. La fenêtre `recent`, et le piège du gros déposant

`recent` n'est pas « les 1 000 derniers dépôts ». C'est **les 1 000 derniers
dépôts OU les 12 derniers mois, le plus grand des deux** — ce qui change tout
pour un émetteur qui dépose plus de mille fois par an.

| émetteur | dépôts dans `recent` | couverture | pages sup. | dépôts derrière |
|---|---:|---|---:|---:|
| **JPM** | **26 173** | 2025-09-18 → 2026-09-17 (**12,0 mois**) | 70 | 140 993 |
| MS | 19 849 | 12,0 mois | 45 | — |
| GS | 16 228 | 12,0 mois | 38 | — |
| C | 13 396 | 12,0 mois | 40 | — |
| BAC | 11 369 | 12,0 mois | 21 | — |
| **WFC** | 1 058 | 2025-09-17 → 2026-09-17 (**12,0 mois**) | 9 | 16 297 |
| AAPL | 1 001 | 2015-07-24 → 2026-09-17 (133,8 mois) | 1 | 1 247 |
| **XOM** (holding) | **29** | 2026-07-01 → 2026-08-28 (**2,6 mois**) | 0 | 0 |
| SPY | 275 | 1996-01-19 → 2026-08-28 (367,9 mois) | 0 | 0 |

**8 des 43 émetteurs ne couvrent pas 24 mois dans `recent`** : les six banques
(12 mois chacune, parce qu'elles déposent des milliers de `424B2`) et deux
entités jeunes. Descendre chercher les 24 mois coûterait **70 appels sur JPM**
et 9 sur WFC — hors budget, et sur une famille dont le TTL est de 6 h.

**Décision** : on sert ce qu'on a examiné, et on le dit. Le payload porte
`coverage.index_covers_from`, `depth_examined_months`,
`window_fully_covered`, `extra_pages_not_fetched` et
`filings_in_extra_pages`. Un « aucune alerte » sur JPM se lit alors « aucune
alerte sur les 12 mois examinés », pas « aucune alerte sur 24 mois ».

WFC porte exactement la même propriété que JPM pour **128 Ko de fixture au
lieu de 2 856** : c'est lui qui est figé dans `tests/fixtures/filing_alerts/`,
et JPM est vérifié par un test `network` (`tests/test_filing_alerts_network.py`).

---

## 3. Fréquence de chaque type — 43 émetteurs, 24 mois

| type | item ou forme | alertes | émetteurs concernés |
|---|---|---:|---:|
| `accounts_declared_unreliable` | 8-K 4.02 | **7** | 6/43 |
| `late_financial_report` | NT 10-K, NT 10-Q | **17** | 4/43 |
| `annual_report_amended` | 10-K/A, 20-F/A… | 6 | 4/43 |
| `quarterly_report_amended` | 10-Q/A | 9 | 4/43 |
| `auditor_change` | 8-K 4.01 | 3 | 3/43 |
| `cybersecurity_incident` | 8-K 1.05 | **0** | 0/43 |
| `asset_acquisition_or_disposition` | 8-K 2.01 | 12 | 6/43 |
| `material_agreement` | 8-K 1.01 | **131** | 24/43 |
| `officer_or_director_change` | 8-K 5.02 | **207** | 38/43 |
| **total** | | **392** | |

Trois lectures, et elles ont chacune conduit à une décision.

**Les signaux rares sont les signaux utiles.** 4.02 chez 6 émetteurs sur 43,
NT chez 4, 4.01 chez 3 : c'est exactement pour ça qu'ils méritent une famille
à eux plutôt qu'une ligne noyée dans `/filings`, qui sert 1 000 dépôts bruts.

**Les signaux fréquents ne sont pas du bruit, mais ils dominent le volume.**
5.02 et 1.01 font **86 % des alertes**. Les écarter rendrait la famille plus
« pure » et lui ferait rater l'arrivée d'un CEO ou une acquisition
structurante. Ils restent, et c'est le tri par `counts_by_type` — et non une
note de gravité — qui permet à l'appelant de les mettre de côté.

**L'item 1.05 est à zéro, et ce n'est pas un défaut de la mesure.** Il existe
bel et bien dans `items` : mesuré sur le panel, MSFT (2024-01-19 et 8-K/A
2024-03-08), UNH (2024-02-22 plus deux 8-K/A), T (2024-07-12) et HAL
(2024-09-03). Les quatre sont **juste hors** de la fenêtre de 24 mois au
2026-09-18. L'obligation ne date que de décembre 2023 ; sa fréquence sur un
panel de 43 grandes capitalisations est simplement faible.

---

## 4. Temps et tailles

### 4.1 Temps de traitement, index déjà en mémoire

| émetteur | index brut | lignes | `json.loads` | parcours `extract_alerts` |
|---|---:|---:|---:|---:|
| **JPM** | 4 525,5 Ko | 26 173 | **22,1 ms** | **18,1 ms** |
| MS | 3 834,7 Ko | 19 849 | 15,5 ms | 10,4 ms |
| GS | 2 512,4 Ko | 16 228 | 12,1 ms | 8,1 ms |
| BAC | 1 722,4 Ko | 11 369 | 9,7 ms | 7,5 ms |
| WFC | 194,5 Ko | 1 058 | 1,1 ms | 0,7 ms |
| **médiane du panel** | | | **1,0 ms** | **0,6 ms** |

Le parcours est linéaire et unique : une seule passe sur les colonnes, pas de
tri par dépôt, un `sort` final sur les seules alertes retenues. Le pire cas du
dépôt entier coûte **40 ms**, deux ordres de grandeur sous le budget d'un
endpoint.

C'est aussi ce qui justifie le cache dédié à 6 h **et pas son absence** : sans
lui, chaque appel sur JPM redescendrait 4,5 Mo depuis Redis pour 22 ms de
désérialisation — la même ornière que PR #25 (RDDT à 15,1 s sur un second
appel censé être servi par le cache), en plus petit.

### 4.2 Taille du payload, enveloppe `{source, data, symbol, family}` comprise

| | 24 mois (défaut) | 120 mois, `limit=400` |
|---|---:|---:|
| médiane du panel | **6,5 Ko** | — |
| minimum (SPY, RIO) | 4,1 Ko | 4,1 Ko |
| **maximum réel** | **19,3 Ko** (SPWR, 46 alertes) | **50,1 Ko** (RIOT, 139 alertes) |
| JPM | 5,1 Ko | 5,1 Ko |

Décomposition mesurée : **4,2 Ko** de bloc fixe (les 9 définitions, les 5
items écartés, l'avertissement) et **356 octets par alerte** au pire cas
(l'étiquette la plus longue, un CIK à dix chiffres).

| `MAX_LIMIT` | taille au pire cas synthétique | marge sous 200 Ko |
|---:|---:|---:|
| 500 | 178,0 Ko | 22,0 Ko |
| **400** (retenu) | **146,3 Ko** | **53,7 Ko** |

400 est retenu : 22 Ko de marge, c'est ce qu'un champ ajouté au format d'une
alerte suffirait à manger. Un test verrouille la borne **dans les deux sens** —
sous 200 Ko, et au-dessus de 140 Ko, pour que la marge reste mesurée et non
confortable par accident.

`/filings` sert le même fichier brut et va de 6 Ko (XOM) à 4,5 Mo (JPM),
refusé par le plafond MCP. Cette famille sert moins de 20 Ko à partir du même
JPM.

---

## 5. Ce qui a été écarté, et pourquoi

### 5.1 Cinq items 8-K hors périmètre

| item | occurrences sur JPM / 24 mois | motif |
|---|---:|---|
| `9.01` états financiers et pièces | 19 sur 25 8-K | accompagne presque tout 8-K, ne porte aucun événement propre |
| `2.02` publication de résultats | 4 | trimestriel et attendu ; servi par `/earnings-surprises` |
| `7.01` communication Reg FD | 6 | un communiqué de presse, sans fait qualifié par la SEC |
| `8.01` « autres événements » | 9 | fourre-tout dont le sens n'est **pas** défini par la SEC |
| `5.07` résultats du vote | 1 | annuel et attendu ; servi par `/governance` |

`8.01` est le plus tentant et le plus dangereux : c'est l'item le plus fréquent
après `9.01`, et le servir reviendrait à **qualifier nous-mêmes** un dépôt que
l'émetteur a précisément choisi de ne pas qualifier.

Les items écartés sont **nommés dans le payload** (`excluded_items`), avec leur
motif. Un périmètre fermé qui ne dit pas ce qu'il ferme se lit comme une
absence d'événement.

### 5.2 Une note de gravité

Envisagée, écartée. Un entier « 1 à 3 » ou un mot « élevé » serait lu comme une
appréciation de l'émetteur, et deux émetteurs avec le même chiffre passeraient
pour comparables. C'est exactement ce que `/quality` refuse avec ses seuils de
littérature, et ce que `/cot-positioning` refuse avec le mot « extrême ».

Ce qui est servi à la place : l'**ordre de lecture** des types, fixé à l'avance,
identique pour tous les émetteurs, porté par `definitions` — un ordre sur des
types d'événement, jamais sur un émetteur. La gravité est dans l'étiquette
elle-même : « comptes publiés déclarés non utilisables par l'émetteur » dit
tout ce qu'il y a à dire sans qu'on ajoute un adjectif.

### 5.3 Les pages supplémentaires de `recent`

70 appels sur JPM pour compléter une fenêtre de 24 mois, sur une famille cachée
6 h. Écarté ; la profondeur réellement examinée est servie à la place.

---

## 6. Points ouverts

- **La cybersécurité n'a aucun cas dans la fenêtre.** Le chemin est testé par
  la présence de l'item dans `ITEM_TO_TYPE` et par la structure, pas par une
  alerte réelle. À revérifier quand un 1.05 tombera sur le panel.
- **Le désaccord auditeur (4.01) reste hors portée** tant qu'on ne lit pas les
  documents. Un chantier « lecture de document sous budget » le rendrait
  accessible, en même temps que le motif d'un `10-K/A` — les deux se paieraient
  au même endroit.
- **Les émetteurs 6-K ne sont pas couverts.** RIO, qui passe la gate US à cinq
  lettres, n'a aucun 8-K : ses événements courants sont des 6-K, forme libre
  sans colonne `items`. Servir un 6-K supposerait de lire son texte.
- **Les 8 émetteurs à `recent` court** sont tous des banques à `424B2` ou des
  entités jeunes. Si le front veut vraiment 24 mois sur JPM, le levier est une
  tâche de fond qui descend les pages, pas l'endpoint synchrone.
