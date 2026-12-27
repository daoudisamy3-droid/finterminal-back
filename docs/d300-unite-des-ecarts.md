# L'unité des écarts du catalogue macro (D300)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. La règle elle-même est celle de D268 (`docs/d268-unites-des-differences.md`
et `app/services/unit_labels.py`) ; ce lot l'applique au seul chemin qui lui avait
échappé.

**Aucune valeur ne change. Seule l'étiquette.**

## Ce qui était faux

`/macro/us/extended` et `/macro/us/series/{clé}` servaient onze séries d'écart
sous `unit: "percent"`. La valeur est juste ; l'étiquette ne l'est pas, et un
consommateur qui lit « 0,17 percent » sur un écart 10 ans − 2 ans peut en tirer
0,17 % **de** quelque chose au lieu de **17 points de base**. C'est le même
défaut que D268 a corrigé sur les courbes, ALFRED et la transformation `units` —
ce catalogue-ci était resté en dehors.

Le mot existait déjà dans le vocabulaire du dépôt : `SAHM_RULE` portait
`percentage_points` depuis l'origine, seule de son registre. C'est elle qui a
rendu l'écart visible.

## Les onze, et comment le compte s'est établi

| clé | série FRED | ce que c'est |
|---|---|---|
| `SPREAD_10Y_3M` | T10Y3M | écart de courbe |
| `SPREAD_10Y_2Y` | T10Y2Y | écart de courbe |
| `IG_OAS` | BAMLC0A0CM | OAS = écart à la courbe du Trésor |
| `BBB_OAS` | BAMLC0A4CBBB | OAS |
| `CCC_OAS` | BAMLH0A3HYC | OAS |
| `EM_CORP_OAS` | BAMLEMCBPIOAS | OAS |
| `EURO_HY_OAS` | BAMLHE00EHYIOAS | OAS |
| `HIGH_YIELD_SPREAD` | BAMLH0A0HYM2 | OAS |
| `BAA_SPREAD_10Y` | BAA10Y | Moody's Baa − Trésor 10 ans |
| `AAA_SPREAD_10Y` | AAA10Y | Moody's Aaa − Trésor 10 ans |
| `TERM_PREMIUM_10Y` | THREEFYTP10 | rendement ajusté − rendement neutre au risque |

**Le compte s'établit en relisant les QUARANTE séries en `percent` une par une,
pas par un mot-clé.** C'est le défaut du jour, et il mérite d'être écrit :

- D300 en nommait **neuf** ;
- mon premier balayage, par les mots « spread / oas / écart / premium », en a
  ramené **dix** — neuf de D300 moins `SPREAD_10Y_2Y`, plus `TERM_PREMIUM_10Y`
  que D300 ne nommait pas ;
- le compte réel est **onze**.

Les deux que le balayage a manquées vivent dans un **SECOND registre**,
`CORE_IN_GROUPS` : ce sont des clés historiques dont l'identifiant et le libellé
restent dans `FredClient`, donc leur `label` est **vide** dans le registre
étendu, et aucun mot-clé ne les attrape. *Une absence constatée sur un
sous-ensemble n'est pas une absence* — la même leçon que l'audit de l'adresse
e-mail limité à cinq extensions, deux jours plus tôt.

`test_the_set_spans_BOTH_registries_which_is_why_a_sweep_missed_two` épingle
précisément ce point, et tombe si quelqu'un range les onze dans un seul registre
en croyant nettoyer : la leçon est la structure, pas la liste.

Et les six OAS sont vérifiées **par leur identifiant FRED** (`BAML…`), pas par le
nom de la clé : `HIGH_YIELD_SPREAD` ne porte pas « OAS » dans son nom, et c'est
exactement celle qu'un tri par nom laisse passer.

## Ce que le correctif NE fait pas, et c'est une décision

Trois séries se **calculent** comme une différence mais se **lisent** comme un
taux, et elles restent en `percent` :

- `BREAKEVEN_5Y` et `BREAKEVEN_10Y` — FRED publie littéralement
  `T10YIE = DGS10 − DFII10`. Mais le nombre servi EST un taux d'inflation
  anticipée : « inflation à 2,3 % » est un pourcentage de hausse des prix, pas un
  écart entre deux rendements.
- `FORWARD_INFLATION_5Y5Y` en dérive et suit.

**Qu'une grandeur soit obtenue par soustraction ne fait pas de son unité celle
d'une différence** : c'est son sens qui tranche, pas sa formule. Un test épingle
ce choix dans les deux sens, pour que l'étiquette ne change pas sans décision.

Deux autres sont une **vraie question, inscrite et non tranchée** :
`SLOOS_CI_LARGE` et `SLOOS_CI_SMALL` servent un *solde net* de banques (part qui
durcit moins part qui assouplit), donc structurellement une différence de deux
pourcentages — mais aussi un indice de diffusion, que la convention de
publication appelle « percent ». Changer leur étiquette change ce que le front
affiche : la question part à la file (**D301**) plutôt que d'être réglée au
passage.

## Trois conséquences techniques

1. **L'étiquette est DÉRIVÉE, jamais recopiée.** `SPREAD_UNIT =
   unit_labels.difference_unit("percent")`. Écrire `"percentage_points"` en dur
   dans onze `SeriesSpec` aurait donné onze endroits à tenir en phase avec le
   module qui porte la règle. Un test le vérifie, et le défi « recopier la chaîne
   en dur » le fait tomber.
2. **`EXTENDED_CACHE_VERSION` passe `v1` → `v2`.** Le payload des groupes est
   caché 6 à 24 h : sans bump, un groupe déjà chaud aurait continué de servir
   `percent` jusqu'à expiration. C'est la règle du dépôt appliquée à la lettre —
   *on bumpe quand le CONTENU servi change*, pas seulement quand la forme change
   (précédent : `ownership` v1 → v2 → v3, schéma intact, contenu différent). La
   clé littérale `fred:EXTENDED:V2:STRESS` est épinglée par test, ce qui prouve
   que le bump atteint vraiment la clé.
   `/macro/us/series` n'avait **pas** besoin de bump : son unité est assemblée à
   la réponse depuis le registre, pas lue dans le cache.
3. **La variation servie reste en points, et c'est déjà garanti.**
   `change_*_abs` est une différence — des points moins des points en font
   encore, la règle est stable — et `change_*_pct` vaut `null` sur toute série
   `rate_like`, ce que les onze étaient déjà. Sans cela, un écart passant de 0,10
   à 0,20 point servirait « +100 % » : juste arithmétiquement, illisible
   financièrement.

## Ce qui reste nommé

Le payload ne porte **qu'un seul** champ `unit`, qui décrit `value`. Sur une
série de taux ordinaire, `change_3mo_abs` est donc en points alors que `unit` dit
`percent` : l'ambiguïté subsiste pour les 29 séries restées en `percent`. Le
signal existe (`change_*_pct` est `null`), mais il est indirect. Servir un
`change_unit` à côté serait additif et lèverait le doute — cela change le contrat
de 83 séries et ce qu'affiche le front, donc ce n'est pas fait ici, c'est écrit.
