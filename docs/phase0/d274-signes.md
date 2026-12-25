# D274 — deux conventions de SIGNE, mesurées sur les données du dépôt

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du **2026-12-25**, inscrites par l'audit des unités
(`docs/phase0/audit-unites-2026-12-25.md`).

Les deux points sont **latents** : aucun chemin servi ne les lit aujourd'hui. Ils
sont corrigés parce qu'ils sont INVISIBLES — un taux d'impôt nul sur un émetteur
bénéficiaire et un flux libre plus haut que le flux d'exploitation sont deux
nombres que personne ne vient vérifier.

## 1. L'impôt de la CVM : la convention est RETOURNÉE, pas forcée

La CVM écrit une CHARGE en **négatif** ; `us-gaap`, `ifrs-full` et Yahoo
l'écrivent en **positif**. Mesuré sur `tests/fixtures/cvm/dfp_2024.json`, qui est
dans le dépôt, couples (avant-impôt, impôt) de Petrobras :

| exercice | avant-impôt (3.07) | impôt CVM (3.08) | taux SERVI | taux JUSTE |
|---|---:|---:|---:|---:|
| N | 177 481 000 | −52 315 000 | **−29,48 %** | 29,48 % |
| N−1 | 54 730 000 | −17 721 000 | **−32,38 %** | 32,38 % |

### Pourquoi le taux, et pas l'impôt

Le défaut ne se voit pas sur l'impôt seul. Il se voit là où le taux est
CONSOMMÉ : `quality_scores.roic` et `dcf.effective_tax_rate` bornent tous deux le
taux à **[0 ; 0,5]**. Un taux négatif y devient donc **zéro**, et le NOPAT
devient l'EBIT entier :

| exercice | taux appliqué SERVI | taux appliqué JUSTE | surévaluation du NOPAT |
|---|---:|---:|---:|
| N | 0,0000 | 0,2948 | **+41,80 %** |
| N−1 | 0,0000 | 0,3238 | **+47,88 %** |

Un taux d'impôt nul sur un émetteur brésilien bénéficiaire est exactement le
genre de chiffre plausible et faux que ce dépôt refuse de servir.

### La négation n'aplatit rien, et c'est ce qui la valide

La même fixture porte des valeurs **positives** : `3.08` à **+217 383** chez
ALPARGATAS en face d'un avant-impôt de **−2 084 867**, donc une PERTE. C'est un
CRÉDIT d'impôt, et la CVM l'écrit positif parce que sa convention met les charges
en négatif.

Dans la convention XBRL un crédit s'écrit négatif. `-value` le rend bien à
**−217 383**. La règle respecte les deux conventions parce qu'elle retourne un
SENS ; elle ne force pas un signe. **Un `abs()` l'aurait rendu à +217 383,
c'est-à-dire une CHARGE** : le dépôt aurait servi un impôt payé là où l'émetteur
en a reçu un.

### Déclarée sur le concept, appliquée au seul chemin d'écriture

`Account` gagne un champ `negate`. Déclaré par CONCEPT plutôt que testé sur le
nom de la clé dans la boucle d'ingestion : un second poste à retourner se
déclarerait au même endroit, là où un `if concept == "income_tax"` perdu dans la
boucle serait à retrouver. **Un seul concept le porte**, et un test l'épingle :
retourner un poste de plus est un choix à mesurer, pas un effet de bord d'une
garde trop large.

## 2. Le capex : un négatif est une ANOMALIE DE SIGNE, pas un net

`info_amounts.trailing_free_cash_flow` calcule `operating − capex` sans garde.
Les six tags de la chaîne `capex` (`xbrl_facts.CONCEPTS`) sont tous des
**paiements** — `PaymentsToAcquirePropertyPlantAndEquipment`,
`PaymentsToAcquireProductiveAssets`, `PaymentsToAcquireOilAndGasProperty…`,
`PurchaseOfPropertyPlantAndEquipment…` — que XBRL publie POSITIFS. Un négatif
n'est donc pas un solde de cessions : c'est un balisage retourné.

Et il **gonfle** le flux au lieu de le réduire : `1 000 − (−300)` rend 1 300, un
flux libre plus haut que le flux d'exploitation lui-même, donc un P/FCF d'autant
plus bas — un titre d'autant plus « bon marché ».

### On refuse en nommant, on ne corrige pas en silence

`abs()` aurait rendu le bon nombre **sans jamais dire qu'il avait corrigé** : ce
serait décider qu'on sait mieux que la source ce qu'elle voulait dire, sur la foi
d'un seul signe. Le flux libre sort donc `null` avec
`freeCashflow_unavailable_reason: "capex_sign_reversed_at_source"`.

**Une raison antérieure garde la priorité.** Une fenêtre sans flux
d'exploitation publié n'a pas de problème de signe : annoncer
`capex_sign_reversed_at_source` là serait une fausse piste, et enverrait chercher
la panne au mauvais endroit.

### Aucune occurrence TROUVÉE

Le cas est latent. La garde est posée parce qu'il est **invisible**, pas parce
qu'il a été observé. Ne pas lire sa présence comme la trace d'un émetteur fautif.

## 3. Vérifications

12 tests (`tests/test_d274_signes.py`), tous sur la fixture réelle du dépôt pour
la partie CVM. Six défis :

| défi | tests tombés |
|---|---:|
| retournement de signe retiré | 2 |
| **`abs()` à la place du retournement** | **1** |
| `negate` débordant sur toute la DRE | 1 |
| garde capex retirée | 2 |
| `abs()` sur le capex (correction muette) | 2 |
| **garde écrasant une raison antérieure** | **1** |

`-k "d274 or cvm or info_amounts or free_cash or ratios or relative_val or
valuation_band or quality or dcf"` → **445 passed, 2 skipped**.

## 4. Deux tests ont d'abord été MAL VISÉS, et les défis l'ont dit

Les deux lignes en gras du tableau tombaient d'abord à **ZÉRO**, et pour deux
raisons différentes. C'est la même leçon que D268 et D275, sous deux formes de
plus :

1. **Le test du crédit d'impôt recopiait la transformation.** Il asserait
   `-217_383 == -217_383` en dur, de l'arithmétique écrite dans le fichier de
   test : il passait donc aussi bien avec `abs()` qu'avec `-value`. Réécrit sur
   la CHAÎNE, en lisant les séries servies d'ALPARGATAS et en exigeant qu'un
   exercice déficitaire existe dans la fixture, sans quoi il ne prouve rien.
2. **Le test d'ordre ne pouvait pas déclencher la garde.** Le capex y était à
   `None`, donc `(None or 0) < 0` était faux : la priorité des raisons n'était
   jamais mise à l'épreuve. Réécrit avec un capex NÉGATIF et un flux
   d'exploitation absent, les deux conditions réunies.

**Un test qui recopie la transformation teste la copie ; un test qui ne peut pas
déclencher la garde ne teste rien du tout.** Les deux se reconnaissent au même
signe : un défi qui ne fait tomber aucun test.
