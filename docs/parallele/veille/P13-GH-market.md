# P13 · `hong1yuan/market` — ÉCARTÉ (portes B et C)

Analysé le 2026-12-15, ligne R103, lot P13. **Le `data.sql` existe ; il ne contient aucune
donnée de marché.**

## Fiche d'identité (`gh api`, 2026-12-15)

| | |
| --- | --- |
| Licence | **AUCUNE** — `.license` est `null` = **tous droits réservés** |
| Dernier commit de `master` | **2018-07-26T07:25:04Z** (« Merge pull request #2 from chenpeng910917/master ») — **8 ans et 5 mois** |
| Archivé | non (mais inerte depuis 2018) — `fork` : non |
| Taille, étoiles | 4 252 Ko, **0 étoile** |
| Branche par défaut | `master` (et non `main` — interroger `main` aurait rendu 404) |
| Description GitHub | `后台管理小项目` = **« petit projet d'administration de back-office »** |

La description, en chinois, dit elle-même ce qu'est le dépôt. Elle n'avait pas été lue.

## Les trois lectures

1. **Gitingest** (CLI) : 58 fichiers, **242,7 k tokens** — au-dessus du seuil de 100 k, donc
   lecture de l'arbre, du README et des fichiers de contrat, puis ciblage. Le volume vient
   **entièrement des pièces du gabarit** : les dix plus gros fichiers sont trois JPEG (704 Ko,
   662 Ko, 598 Ko), `bootstrap.min.css.map`, les polices Font Awesome en quatre formats,
   `jquery-3.3.1.js`, `chartist.js`. **Aucun fichier de données.**
2. **GitDiagram** : `https://gitdiagram.com/hong1yuan/market` rend **HTTP 200, 51 596 octets,
   `text/html`**, `grep -c flowchart` = **0**. Coquille de l'application.
   **Le diagramme n'est PAS obtenu.**
3. **`gh api`** : ci-dessus.

Aucun `.sql` n'a été exécuté.

## Ce que le dépôt contient, mesuré

Un **Spring Boot + MyBatis** (Java, `pom.xml`, `mvnw`) de 15 classes, posé sur le thème
Bootstrap gratuit **Klorofil** (`assets/scripts/klorofil-common.js`, `panels.html`,
`page-lockscreen.html`, `typography.html`, `icons.html` — les pages de démonstration du thème
sont livrées telles quelles).

Les classes Java : `MarketApplication`, `CorsConfig`, `SysUserInfoController`,
`TestConfigController`, `SysUserInfoMapper`, `TestMapper`, `SysUserInfo`,
`SysUserInfoExample`, `Result`, et leurs services. **Il n'y a qu'un seul objet métier :
l'utilisateur du back-office.**

**`README.txt` est VIDE** (gitingest : `[Empty file]`).

### Le `data.sql`, lu ligne à ligne

**4 163 octets. Un export Navicat MySQL daté du 2018-07-25. 5 tables, 5 `INSERT`.**

| table | ce qu'elle porte (commentaires d'origine, en chinois) |
| --- | --- |
| `sys_menu_info` | `权限ID` / `菜单树连接路径` — identifiant de droit, arbre de menus |
| `sys_role_info` | `角色名称` — nom de rôle (une ligne : `管理员`, administrateur) |
| `sys_role_menu` | jointure rôle ↔ menu |
| `sys_user_info` | utilisateur |
| `sys_user_role` | jointure utilisateur ↔ rôle |

C'est un **schéma de contrôle d'accès (RBAC)**, rien d'autre. Les cinq `INSERT` posent un
menu de démonstration (`'菜单一'`, « menu un »), un rôle et leurs jointures. **Zéro colonne de
prix, de titre, de date de séance, de devise, de volume.** Le mot `market` du nom du dépôt
désigne une place de commerce en ligne, pas un marché financier.

La ligne de la Veille disait « contient un `data.sql` » : **c'est littéralement vrai et
entièrement trompeur.** La présence d'un `data.sql` dans un dépôt nommé `market` ne dit rien
de son contenu — et ici le contenu est l'exact opposé de ce que la ligne laissait espérer.

## Les trois portes

| porte | état | mesure |
| --- | --- | --- |
| **A. Accès** | ouverte | aucune clé ; `application.properties` pointe un MySQL `localhost` |
| **B. Utilité** | **FERMÉE** | aucune case à servir : 5 tables RBAC, 0 donnée financière |
| **C. Licence** | **FERMÉE** | aucune licence, **et** le thème Klorofil est redistribué sans sa propre licence |

Deux portes fermées : **aucune note n'est faite.**

**Un point de sûreté en plus.** Le dépôt redistribue jQuery 3.3.1, Bootstrap 3.3.7,
Font Awesome 4.7.0 et le thème Klorofil **sans aucun fichier de licence** à la racine. Même
si le code propre avait eu de la valeur, la pile embarquée serait à démêler une par une.
Et jQuery 3.3.1 (2018) porte des failles connues et corrigées depuis : **ce dépôt n'a rien à
faire dans une image qui sert des requêtes**, à aucun titre.

## Décision

**ÉCARTÉ**, deux portes fermées. **Rien à reprendre.** Le seul fichier que la Veille citait
comme motif d'examen (`data.sql`) est un schéma de droits d'accès de 4 163 octets, vieux de
huit ans, sans licence.

## Ce que cette fiche ne prouve pas

- Le diagramme GitDiagram n'a pas été obtenu.
- Les 242,7 k tokens n'ont pas été lus intégralement : l'arbre, `README.txt`, `data.sql` et la
  liste des 20 plus gros fichiers (par `gh api .../git/trees?recursive=1`, qui donne les
  tailles) ont suffi à fermer deux portes. **Le contenu des 15 classes Java n'a pas été lu
  en entier** — et aucune lecture de code ne rouvrirait une licence absente.
