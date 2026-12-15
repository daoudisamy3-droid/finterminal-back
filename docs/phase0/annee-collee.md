# D192 (premier morceau) — « FiscalYear » en un mot vidait le tableau de paie de TTAN

## Constat, avant toute mesure de la règle

`TTAN` (détenu), circulaire du 2026-05-05, `0001638826-26-000038` : le tableau des
dirigeants est trouvé (grille gelée `entete-etale-brut.json`), l'en-tête porte
« FiscalYear » (retour à la ligne perdu). edgartools cherche `\byear\b` : la
colonne de l'année n'est pas reconnue, et les neuf lignes sont jetées. D172
rend déjà facultative l'espace entre deux mots, mais `\byear\b` n'a pas deux mots.

## Règle

La colonne de l'année se reconnaît aussi à « FiscalYear » (`\bfiscalyear\b`),
ajouté **en dernier** : il ne joue que sur un en-tête que rien d'autre n'a pris.

## Critères, écrits avant la mesure de la règle sur les gels

Panel : toutes les grilles des dirigeants de tous les gels `docs/phase0/*-brut.json`
(la règle n'est née que de `TTAN`, les autres ne l'ont pas vue).

- **C1** : aucune ligne servie aujourd'hui n'est changée ni perdue.
- **C2** : toute ligne neuve retombe sur son total publié (écart ≤ 2 $).
- **C3** : aucun nom neuf qui soit un intitulé ou un mot seul.
- **C4** : là où la SEC étiquette la paie du directeur général (`peo_total_comp`),
  une ligne neuve du dernier exercice la retrouve à 1 % près.
- **Témoin** : `TTAN` sert neuf lignes, Ara Mahdessian 2026 à 1 629 802 $ (la valeur
  étiquetée par la SEC).

Une société qui échoue à C2 ou C3 n'est pas servie, et la règle est revue.

## Première version de la règle, mesurée et refusée

Le motif simplement ajouté à la liste des colonnes d'edgartools, donc reconnu
partout : C1 tenu (rien de perdu), 1 646 lignes gagnées, mais **32 lignes hors
total** (`CSCO`, `GEN`, `AGM`, `TTC`, `PCTY`, `PCVX`, `FLY`, C2) et des noms
mêlés à un intitulé ou coupés (`ORCL`, `OKTA`, `NFG`, C3).

## Règle retenue

La colonne « FiscalYear » n'est reconnue que quand la lecture ne rend **rien**, et
le tableau n'est servi que si **chaque** ligne retombe sur son total et porte un
nom (deux mots au moins, aucun intitulé). Même philosophie que D188 et D191.

Elle est écrite **après** la lecture ci-dessus : C2 et C3 sont tenus par
construction, seuls C1, C4 et le témoin la jugent, et sur le panel déjà lu.

## Résultat (2 787 lectures de société dans les gels, `annee-collee.json`)

- C1 tenu : aucune ligne changée ni perdue.
- 121 lectures de société gagnent un tableau, 1 503 lignes (une société présente
  dans plusieurs gels compte plusieurs fois).
- C2, C3 : aucun écart.
- C4 : 73 retrouvent le chiffre étiqueté, **un** ne le retrouve pas : `KAI`, où
  la valeur étiquetée par la SEC (6 126 562 $) est la ligne **2024** de Powell,
  la ligne 2025 valant 5 519 261 $. Les deux lignes retombent sur leur total :
  la lecture est fidèle au tableau, l'écart n'est pas expliqué.
- Témoin tenu, et relu en direct à la SEC le 2026-12-15 : `TTAN` sert neuf
  lignes. `INTU` en sert aussi ; `CSCO` reste vide (totaux non retrouvés).

## Ce que ça ne fait pas

Les tableaux refusés faute de total (`GM`, `GS`, `MRK`, `CAT`, `WFC`), `CSCO` et
les lignes perdues de `RDN`, `MCHP`, `CRUS` : D195.

## Rejouer

    python -m scripts.measure_annee_collee
