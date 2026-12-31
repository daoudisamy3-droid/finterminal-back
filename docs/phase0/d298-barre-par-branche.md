# D298 — la barre stockée par branche : ce que la mesure tranche

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
mesure. Rejouable par `python -m scripts.measure_d298_barre_fusion`.

## Le constat du 2026-12-27, et ce qu'il laissait ouvert

Trois CI rouges dans la même soirée (`#1404`, `#1406`, `#1407`), toutes sur
`tests/test_etat_chantiers.py::test_the_counters_are_the_ones_the_table_carries`,
**aucune branche fausse**. Cause de structure : `lots_livres`, `lots_total` et
`dettes_ouvertes` DÉRIVENT du tableau mais sont ÉCRITS dans la barre au moment
où la branche part, et la CI teste la FUSION.

La file posait trois voies et n'en tranchait aucune, parce que la barre est
servie au téléphone de Daoudi :

- **(a)** la barre cesse d'être stockée et devient dérivée à la lecture ;
- **(b)** le test compare la barre au tableau du même arbre, pas au tableau fusionné ;
- **(c)** la CI recalcule la barre avant de vérifier.

## Mesure 1 — le pire cas ne conflicte pas, et il est faux

Monté sur les octets réels de `docs/etat-chantiers.json` à `HEAD` (1 948 lignes),
les deux côtés fermant une dette **différente** et écrivant donc le **même**
compteur :

| fusion | compteur servi | tableau | marqueurs de conflit | verdict |
|---|---:|---:|---:|---|
| `git merge-file` seul — ce que GitHub calcule pour `refs/pull/N/merge` | 24 | 23 | **0** | **FAUX** |
| pilote de D289/D306 — ce que fait une fusion LOCALE | 23 | 23 | 0 | JUSTE |

`git merge-file` rend **0** : aucun conflit n'est signalé. Un conflit se verrait ;
celui-là, non. Le pilote recale `dettes_ouvertes` de 24 à 23.

Forme préservée des deux côtés : **CRLF 1 948 / LF 1 948**, homogène. Les blobs
du dépôt sont en LF (`core.autocrlf = true` au niveau **système** sur ce poste :
le dépôt stocke du LF et extrait du CRLF), donc les trois côtés sont reconvertis
avant la fusion — sinon la mesure porterait sur des fins de ligne que le pilote
ne voit jamais.

## Mesure 2 — le test du dépôt mord, sur une vraie fusion

Sur un clone jetable, branche partie de `56b5f222` fermant `D8`, puis
`git merge` des **six** commits de `main` qui touchent le fichier
(`56b5f222` → `19fcc3f6`), pilote enregistré :

```
compteurs écrits : lots_livres 657, lots_total 695, dettes_ouvertes 24
vérité du tableau : lots_livres 657, lots_total 695, dettes_ouvertes 24
marqueurs de conflit : 0      fins de ligne : CRLF 1948 / LF 1948
```

Et sur la fusion de la mesure 1, **sans** pilote, le test du dépôt sort en
`assert 24 == 23` ; **avec** pilote, `1 passed`. C'est la première vérification
de D306 sur le **vrai** fichier : son test (`tests/test_d306_pilote_recalcule.py`)
monte un dépôt synthétique de quelques lignes, et la bascule CRLF/LF qu'il avait
trouvée en route ne se joue pas à la même échelle.

## Mesure 3 — le coût réel d'un rouge, après D306

| | avant D306 | après D306 |
|---|---|---|
| réparation | `merge`, `format_etat_chantiers` sans `--check`, puis avec, puis un commit de recalcul | **un `git merge origin/main`**, le pilote recale |
| CI dépensée | job `etat` **61 s**, `pytest` **sauté** (`needs: etat` non satisfait) | idem |

Relevé sur deux passages réels : rouge `52832938483` — `etat` 20:23:39 → 20:24:40
(61 s), `pytest` `skipped` ; vert du 2026-12-31 00:05 — `etat` 56 s, `pytest`
`skipped`. Le rouge ne coûte donc **pas** la suite complète.

## Ce que ça tranche

**(a) n'est pas disponible.** La vue « Chantiers FinTerminal » est un artefact
**fait depuis un type** : son contenu vit dans sa base, pas dans une page que je
puisse écrire, et ses deux seuls fichiers appartiennent au type. Il n'y a pas de
« lecture » à rendre dérivée sans reconstruire l'artefact — hors périmètre, et
contraire aux instructions du type. Ce n'est donc plus « sa décision en
attente » : c'est une voie fermée, et c'est une mesure, pas un avis.

**(b) est à écarter, et pour une raison qui n'était pas écrite.** Le test compare
déjà la barre au tableau **du même fichier** ; ce qui change d'un arbre à
l'autre, c'est l'arbre que la CI reçoit. Le faire porter sur la tête de la
branche au lieu de la fusion laisserait un compteur faux atteindre `main` —
puisque la fusion est un squash de l'arbre fusionné. **Et c'est ce rouge qui
protège le téléphone** : `pilote/fusion.py` refuse de fusionner sur un `etat`
rouge, donc `main` ne peut pas recevoir un compteur périmé. Le garde-fou n'est
pas le défaut, il en est la contrepartie.

**(c) restait à écarter, et la file avait raison** : rendre la barre verte par
construction supprimerait le contrôle au lieu de le réparer.

**La quatrième voie a été livrée le 2026-12-30, trois jours après le constat :**
le pilote de fusion de D306. Elle ne supprime pas le rouge — un pilote de fusion
est une configuration **locale** (`.git/config`), que le calcul de fusion de
GitHub ne peut pas exécuter — mais elle ramène la réparation à un seul geste.

Séquence complète, mesurée :

1. la branche part de `main@T0`, compteurs justes ;
2. `main` avance à `T1` ;
3. la branche est poussée : GitHub fusionne côté serveur, **sans pilote**, et la
   CI sort rouge en 61 s ;
4. `git merge origin/main` en local : **le pilote recale** ;
5. nouvelle poussée : `T1` est un ancêtre, l'arbre testé est celui de la branche,
   la CI est verte.

## Ce qui reste, nommé plutôt que corrigé

Supprimer le rouge de l'étape 3 demanderait que quelque chose recale les
compteurs **après** la fusion, côté serveur ou côté pilote. La seule porte
disponible est que le moteur du pilote lance le formateur sur `main` après
chaque fusion et pousse le recalcul : c'est un changement de ce que le pilote
écrit sur `main`, donc **la décision de Daoudi, pas la mienne**. Pour 61 s de CI
et un `git merge`, elle n'est pas demandée.

Les deux compteurs de feuilles restent hors du recalcul de fusion (D306), et la
mesure dit pourquoi ça ne coûte rien : `derive_leaves` lit l'état de chaque
feuille dans le tableau **du JSON fusionné**, et ne prend de `docs/feuilles.json`
que le registre et `livrees_dans_la_copie` — un fichier qui a changé **une seule
fois**, le 2026-12-19 (`#1264`). Tant que le registre est complet (174/174), les
deux compteurs ne bougent pas.
