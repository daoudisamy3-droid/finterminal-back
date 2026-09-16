# Historique macro long et libellés honnêtes — `/macro/{us,eu}/series`

**Périmètre livré** : paramètres d'historique sur les deux routes de séries,
limiteur FRED à la vraie limite, libellés servis, taux directeur BCE = DFR.
**Branche** : `fix/macro-history-labels`. **Base** : `main`.
**Mesures** : `docs/phase0/macro-history.md`.
**Audit d'origine** : `AUDIT_DATA.md` §2.7, §2.8, synthèse #11 et #23.

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence.

---

## 1. FRED : l'historique complet, sans changer le défaut

`series/observations` n'était appelé qu'avec `sort_order=desc` et `limit` :
120 points, soit **5,5 mois** de DGS10 en production le 2026-09-16.

`GET /api/v1/macro/us/series/{key}` accepte désormais, tous optionnels :

| paramètre | valeurs | effet |
|---|---|---|
| `observation_start`, `observation_end` | `AAAA-MM-JJ` | bornent la période |
| `units` | `lin chg ch1 pch pc1 pca cch cca log` | transformation **calculée par FRED** (`pc1` = glissement annuel en %) |
| `frequency` | `d w bw m q sa a wef weth wew wetu wem wesu wesa bwew bwem` | agrégation vers une fréquence plus basse |
| `aggregation_method` | `avg sum eop` | exige `frequency` |
| `limit` | 1 → 100 000 | N points les plus récents |

**Sans paramètre, la requête envoyée à FRED est octet pour octet celle
d'avant** — un test compare l'ensemble des paramètres émis.

**Le piège : `limit` par défaut avec une date de début.** Le tri est
descendant ; garder `limit=120` avec `observation_start=2000-01-01` rendrait
les 120 DERNIERS points et ignorerait la date sans rien dire. Avec une date de
début et sans `limit`, la route demande donc le plafond FRED (100 000). La
réponse le dit dans `params.limit`.

**422 avant l'appel, jamais `source: "none"`.** Une valeur invalide envoyée à
FRED revient en 400, que le client traduisait en panne : l'appelant lisait
« FRED indisponible » pour une faute de frappe. Refusés en 422 : énumérations
hors liste (casse comprise), dates illisibles, date de début future, début
postérieur à la fin, `aggregation_method` sans `frequency` (FRED l'ignorerait
en silence), `limit` hors bornes. Un 400 de FRED sur une combinaison que la
route ne peut pas juger seule (fréquence plus haute que celle de la série)
remonte en 422 **avec le message de FRED** — sauf s'il mentionne `api_key` :
mesuré, une clé invalide sort aussi en 400, et c'est une panne de
configuration.

**Réponse** : enveloppe `{source, series_id, series, data}` inchangée, plus
`label`, `params` (paramètres effectivement appliqués) et `count`. `data` garde
la forme brute FRED.

## 2. Débit : 120 requêtes par minute, pas « ~10 req/s »

La docstring du client annonçait un chiffre faux. `FRED_LIMITER`
(`app/services/fred.py`) est un `RateLimiter` à **1,5 req/s, rafale de 20**
(`app/config.py`). Pire cas GCRA sur 60 s : 20 + 1,5 × 60 = **110**, sous le
plafond ; le débit brut de 2 req/s aurait autorisé 140. La rafale couvre les
14 séries du tableau de bord à froid sans attente. Injectable pour les tests
seulement, comme `SEC_LIMITER`.

## 3. Cache

- Observations FRED : la clé porte **tous** les paramètres et une version
  (`fred:OBSERVATIONS:V2:{id}:{limit}:{start}:{end}:{units}:{freq}:{agg}`).
  Deux transformations d'une même série ne partagent jamais une entrée. TTL
  `macro` (6 h) : la donnée ne change pas plus vite quand on en demande plus.
- Tableaux de bord : `fred:DASHBOARD:V2` et `ecb:DASHBOARD:V2`
  (`DASHBOARD_CACHE_VERSION` dans chaque client) — chaque indicateur gagne
  `series_id` et `label`, et côté BCE `ecb_main_rate` change de contenu.
- Séries BCE (`latest`, `obs`, `history`) : version `v2` **et identifiant
  SDMX complet** dans la clé. L'ancienne clé portait le seul NOM
  (`ECB_MAIN_RATE`) : sans bump, la MRR cachée aurait continué d'être servie
  sous l'étiquette DFR jusqu'à expiration. Avec l'identifiant dans la clé, un
  futur changement de série invalide le cache par construction.

## 4. Libellés

**`DXY` n'est pas l'ICE DXY.** `DTWEXBGS` est l'indice dollar **large**
nominal de la Fed (26 devises, base 2006 = 100, ~118 mesuré) ; l'ICE DXY
(6 devises, 57,6 % d'euro, base 1973) n'est pas sur FRED. **La clé reste**
(front, schéma MCP) ; le libellé servi dit ce qu'elle est :
« Indice dollar large nominal de la Fed (DTWEXBGS, 26 devises) — pas l'ICE
DXY ».

**Le taux directeur BCE est la DFR.** Le tableau de bord servait la MRR
(`MRR_FR`) sous `ecb_main_rate`, que le front affiche « Taux directeur ».
Depuis 2024 le taux pilote est la facilité de dépôt ; la MRR n'est plus que le
plafond du corridor (DFR + 15 pb : 2,50 % contre 2,65 % mesurés le
2026-09-16). Décision :

- **`ECB_MAIN_RATE` garde sa clé et pointe sur la DFR**
  (`FM.D.U2.EUR.4F.KR.DFR.LEV`). Le front devient juste sans modification :
  « Taux directeur » affiche le bon taux, et le régime de la bannière se
  calcule sur lui.
- **`ECB_MRR` est ajoutée** pour la MRR. Clé additive : le front ne lit que
  des clés nommées, il l'ignore.
- La sonde `health?deep` interroge `ECB_MAIN_RATE`, donc la DFR : alignée
  sans changement de code.

Pourquoi pas une nouvelle clé `ECB_DEPOSIT_RATE` en laissant
`ECB_MAIN_RATE` sur la MRR : le front aurait continué d'afficher le mauvais
taux sous « Taux directeur » tant qu'il n'aurait pas été modifié, et le
tableau de bord aurait servi deux taux dont un seul mérite ce nom.

Coût assumé : un consommateur de `/macro/eu/series/ECB_MAIN_RATE` voit la
série changer. `series_id` et `label` sont désormais dans la réponse pour que
ce soit lisible, et la description MCP le dit.

## 5. BCE : `start_period`, fait parce que c'est simple

`GET /api/v1/macro/eu/series/{key}` accepte `start_period` (`AAAA-MM-JJ`,
transmis en `startPeriod`) et `limit` (`lastNObservations`). Même règle qu'en
US, pour une raison mesurée : `startPeriod` + `lastNObservations` rend les N
derniers points postérieurs à la date. Sans `limit`, un `start_period`
n'envoie donc aucune limite. Date future ou illisible → 422 (la BCE rendrait
un 400 HTML, traduit en panne).

Pas d'équivalent de `units`/`frequency` : l'API SDMX ne transforme pas, la
transformation est portée par la clé de série elle-même (le HICP servi est
déjà un taux annuel). Seul le format jour est accepté, pour un contrat unique
avec FRED — mesuré, la BCE l'accepte aussi sur les séries mensuelles et
trimestrielles.

## 6. MCP

Aucun outil ajouté. `macro_us_series` et `macro_eu_series` gagnent les mêmes
arguments optionnels, énumérations dans le schéma (les `Literal` viennent de
la route, un test les compare aux tuples du client), `None` jamais transmis.
Les descriptions préviennent du **plafond de 200 Ko** : ~2 000 observations
FRED, ~1 300 BCE. DGS10 quotidien depuis 2000 (~660 Ko) et la DFR depuis
1999 (1,47 Mo) sont refusés, pas tronqués ; `narrow_with` suggère
`frequency` ou `start_period`/`limit`.

## 7. Changements front nécessaires (finterminal-front)

Aucun n'est bloquant — la forme lue par le front n'a pas bougé.

- `src/components/macro/labels.js:24` — `dxy.label` :
  « Indice du dollar (DXY) » → « Dollar large (Fed) » ou lire
  `usData.dxy.label`.
- `src/components/macro/PolicySection.jsx:30` — même libellé en dur sur la
  satellite `dxy`.
- `src/components/macro/PolicySection.jsx:17-19` et
  `MacroSituationBanner.jsx:68,99` — `ecb_main_rate` sert maintenant la DFR :
  « Taux directeur » est juste. Optionnel : préciser « (facilité de dépôt) »,
  et afficher `euData.ecb_mrr` en satellite.
- `labels.js:4` — optionnel, ajouter `ecb_mrr` à `EU_INDICATORS`.

## 8. Points ouverts

- **Message FRED sur fréquence invalide non mesuré** : aucune clé FRED dans
  le `.env` local. À vérifier au premier appel réel (voir Phase 0 §0).
- **HICP figé à 2025-12** (`ICP.M.U2.N.000000.4.ANR`) : série probablement
  remplacée côté BCE. Hors périmètre.
- La DFR étant une série « date of changes » quotidienne calendaire,
  `history_12mo` du tableau de bord porte ~365 points par taux BCE, comme la
  MRR avant elle.
