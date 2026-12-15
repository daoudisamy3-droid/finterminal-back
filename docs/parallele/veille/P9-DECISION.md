# P9 — DÉCISION : où l'équipe du fonds travaille-t-elle ?

Campagne du 2026-12-15, ligne **R99**. Quatre candidats mesurés par les trois lectures de
[`P0.md`](../../../../../dev/finterminal-back/docs/parallele/P0.md) : Gitingest en ligne de
commande, GitDiagram, fiche d'identité `gh api`. **Aucun code des dépôts n'a été lancé, rien
installé, aucun conteneur démarré, aucun compte créé.**

## Le tableau des quatre

| candidat | licence **lue dans le dépôt** | dernier commit de `main` | dépendances (déclarées) | note | décision |
| --- | --- | --- | ---: | ---: | --- |
| **marimo** `marimo-team/marimo` | **Apache-2.0** canonique (`LICENSE`, 11 358 o, un seul fichier dans l'arbre) | **2026-12-15** 07:47 UTC | **19** d'exécution ; **12 paquets installés, 0 épingle déplacée** sous les épingles du back | **18/20** | **RETENU** |
| **Grist** `gristlabs/grist-core` | **Apache-2.0** verbatim (`LICENSE.txt`, 11 351 o ; diff canonique = **1 ligne**, le copyright) + `NOTICE.txt` à propager | **2026-12-15** 08:42 UTC | **110** d'exécution, **191** au total ; Node 22 + bac à sable Python + SQLite/Postgres/Redis | **14/20** | retenu par la grille, **non adopté pour P9** |
| **Ghostfolio** `ghostfolio/ghostfolio` | **AGPL-3.0** (`LICENSE`, 32 337 o ; corps identique au canonique, seule l'annexe manque) | 2026-12-14 13:56 UTC | **100** d'exécution, **168** au total ; Node ≥ 22.24 + **Postgres et Redis propres** | **non notée** (porte C fermée) | **s'inspirer** |
| **Fincept Terminal** `Fincept-Corporation/FinceptTerminal` | **AGPL-3.0** (`LICENSE`, 34 523 o, texte intégral) | 2026-12-10 08:09 UTC | **43 paquets apt** + Qt 6.8.3 + CMake 3.27.7 + g++-13 + Python 3.11 embarqué | **non notée** (porte C fermée) | **s'inspirer** (écrans seulement) |

**Un nom sur quatre était faux.** La ligne du lot écrivait `fincept-corp/fincept-terminal` :
`gh api` rend **404**. Le dépôt réel est `Fincept-Corporation/FinceptTerminal`, trouvé par
`gh search repos`.

## Ce qui décide, dans l'ordre

**1. La licence, et elle écarte la moitié du champ avant tout le reste.**
**Deux des quatre candidats sont sous AGPL-3.0** — Fincept et Ghostfolio — et les deux ont été
vérifiés dans le dépôt, pas seulement par la déclaration de `gh api`. **Un candidat sous AGPL ne
peut PAS être réutilisé en code.** L'article 13 est celui qui mord ici précisément parce que le
terminal est **servi en ligne** : l'obligation de publier la source se déclencherait sans même
distribuer de binaire, là où la GPL-2.0 d'Open Source Asset Pricing (P18) ne se déclenche pas.
Pour les deux, porte C fermée ⇒ **on ne note pas**, et le rendu plafonne à « s'inspirer ».

Les deux autres licences ont été **diffées contre le texte canonique**, et aucune clause n'est
greffée. `gh api` n'a rendu `NOASSERTION` sur aucun des quatre. Il l'a rendu sur un **cinquième**
dépôt, allé chercher exprès : `gristlabs/grist-help`, la documentation de Grist, qui est en
**CC BY-SA 4.0** — du partage à l'identique. Leur **code** est libre de contrainte ; **recopier
leurs textes** obligerait à republier sous la même licence.

**2. Le poids, et l'écart est d'un facteur dix.**

| | ce qu'il faut installer |
| --- | --- |
| **marimo** | **12 paquets Python, 0 épingle déplacée** — mesuré par `pip install --dry-run -c <épingles> marimo` ; `fastapi 0.115.0`, `starlette 0.38.6`, `uvicorn 0.32.0` et `pydantic 2.9.2` tous « already satisfied » |
| Grist | **un conteneur de plus** : 110 dépendances npm d'exécution, Node 22, yarn, un bac à sable **Python distinct du nôtre**, SQLite + Postgres + Redis déclarés dans `publiccode.yml` |
| Ghostfolio | **un conteneur de plus**, avec **sa propre base Postgres et son propre Redis** (`DATABASE_URL`, `POSTGRES_*`, `REDIS_*` tous obligatoires) et ses migrations Prisma |
| Fincept | **43 paquets apt**, Qt 6.8.3, CMake 3.27.7, g++-13 — et ce n'est pas un service, c'est un **binaire de bureau** |

Le précédent du chantier était un candidat écarté pour **288 paquets plus .NET plus Java contre
3**. Ici l'écart est du même ordre et dans le même sens.

**3. Les offres payantes, signalées comme la règle l'impose.**
Deux des quatre ont une offre hébergée payante qui **est** le modèle du projet :
**Ghostfolio Premium** (deuxième section du README, revenus affectés à l'hébergement et à des
« professional data providers »), et **Fincept Enterprise à 180–540 $ par utilisateur et par an**,
plus un palier Pro à 10 $/mois sur le compte du terminal, avec des installeurs derrière un login.
Grist porte, dans son code libre, la **mécanique d'activation** d'un palier entreprise dont le
dépôt n'est pas public (`gristlabs/grist-ee` → 404). marimo est le seul des quatre dont la
campagne n'a trouvé **aucune** offre payante.

## La recommandation

> **L'équipe du fonds travaille dans le terminal, dans un espace qu'on écrit nous-mêmes.
> Un seul candidat extérieur est adopté — marimo — et pour une seule surface : les carnets de
> recherche du quant.**

**Le chiffre qui porte la décision : 12 paquets et 0 épingle déplacée.**

C'est la seule mesure de la campagne qui dise « oui » sans réserve. Elle dit deux choses à la
fois : que marimo peut entrer (coût nul sur la pile servie) et que **les trois autres ne peuvent
pas** (un conteneur de plus chacun, ou un binaire de bureau). Et elle n'était pas acquise :
sans contrainte, le même `pip` prend marimo **0.26.1** et monte **`uvicorn` de 0.32.0 à 0.57.0** —
13 paquets et une épingle déplacée. C'est le défaut d'octobre 2026 (`gitingest` tirant
`starlette 1.10.0`, toute la suite de tests cassée à la collecte) qui se représente par la même
porte. **La mesure sous contrainte est ce qui transforme un candidat acceptable en candidat sûr,
et elle n'est valable que pour la version qu'elle a résolue.**

### Les trois conditions, non négociables

1. **marimo dans un fichier d'exigences à part** — `requirements-research.txt`, **jamais**
   `requirements.txt`, **jamais** dans l'image qui sert les requêtes, et dans un `.venv` de
   recherche distinct (la leçon de `gitingest` : deux projets ne partagent pas l'interpréteur).
2. **Épinglé à 0.26.0.** À chaque montée, refaire `pip install --dry-run -c` : c'est la seule
   mesure qui dise si `uvicorn` bouge.
3. **Un carnet ne devient jamais une source de vérité.** Il lit nos routes et nos outils MCP ; il
   n'écrit rien que l'équipe citerait. Ce qui doit être cité entre au registre, par l'API.

### Pourquoi pas Grist, alors qu'il passe la grille à 14/20

Il faut le dire franchement, parce que c'est la première fois que le seuil de 14 départage
quelqu'un — `P0.md` l'annonçait : « le premier candidat qui tombe entre 12 et 15 est celui qui le
mettra à l'épreuve ».

**La grille note un dépôt ; elle ne rend pas une décision de conception.** Grist est un bon dépôt
et la note le dit justement : licence propre, **1 067 chemins de test sur 2 856**, dix workflows,
commit du jour même. Rien à lui reprocher.

Ce que la note ne sait pas dire : **adopter Grist, c'est faire vivre les chiffres du fonds à deux
endroits.** Les modèles du quant y seraient dans un magasin SQLite ou Postgres **qui n'est pas le
nôtre**, et le registre en ajout seul du fonds est **déjà en production** (`fund_book`,
`fund_proposals`, `fund_scorecard`, back `#177`). Le dépôt sépare partout ailleurs les
valorisations et refuse les doubles lectures d'une même donnée ; un second magasin de données est
exactement la forme la plus silencieuse de ce défaut. La décision est donc **« non adopté »**, et
elle **ne contredit pas le 14/20** : elle répond à une autre question.

Grist reste la meilleure option **si** Daoudi veut un tableur à formules Python manipulable à la
main. C'est un arbitrage de produit, pas une mesure, et il lui appartient.

### La question du lot est toujours ouverte, et elle conditionne tout

`lots.md` pose : « entends-tu par “suite Office” des documents que les agents écrivent (notes,
modèles, présentations) ou des outils financiers complets à reprendre ? » **Daoudi n'a pas
répondu.** Cette campagne a mesuré sous la **première** lecture. Sous la seconde, Fincept
redeviendrait le candidat central — et resterait écarté pour la même raison : AGPL.
**Le signe de fin du lot reste sa réponse.**

## Ce qu'il faut écrire nous-mêmes, quel que soit le choix

Aucun des quatre ne porte ces cinq pièces, et aucun ne pourrait les porter sans être réécrit :

1. **Le registre des notes, propositions et rapports, par poste.** Aucun des quatre n'a la notion
   de **seize postes**, ni de chaîne de vetos, ni de comité. Ghostfolio est explicitement
   « designed for personal use » ; Grist ne sait rien d'un poste ; marimo est un carnet, pas un
   registre. En ajout seul, chaque pièce datée, signée de son poste, reliée à sa proposition :
   c'est le contrat **S1** déjà écrit, et il n'existe nulle part ailleurs.
2. **La surface MCP de cet espace.** L'équipe lit par outils MCP. **Un espace de travail qui n'est
   pas exposé en outils MCP est invisible aux agents** — ni Grist, ni marimo, ni Ghostfolio
   n'exposent nos registres. (Ghostfolio a bien un `ENABLE_FEATURE_MCP` sur `/mcp`, et c'est une
   confirmation indépendante que c'est la bonne porte d'entrée — mais il expose *ses* données,
   pas les nôtres.)
3. **La discipline des sources et des dates.** Chaque nombre porte sa source, sa date de
   publication et son âge. Aucun tableur et aucun carnet ne l'impose ; c'est une règle du dépôt,
   et seule une écriture maison peut la faire tenir par un test.
4. **Les contrôles de charte** — limites après opération (**S4**), validation indépendante des
   modèles (**S5**), registre des écarts entre sources (**S6**). Les quatre candidats n'en portent
   aucun.
5. **Le contrôle d'accès.** **P1 n'est pas fait** : l'accès repose sur une clé partagée dont
   `CLAUDE.md` dit qu'elle n'est pas un secret fort. Tout conteneur supplémentaire hériterait de
   cette faiblesse et élargirait la surface — raison de plus de ne pas en ajouter avant P1.

## Ce que cette campagne ne prouve pas

- **Aucun des quatre dépôts n'a été ingéré en entier.** Les ingestions sont **ciblées**
  (`*.md` plus les manifestes) et les comptes de jetons mesurés sont ceux de ces filtres, pas des
  dépôts : **Fincept 22,4 k** (19 fichiers), **Grist 32,8 k** (27), **Ghostfolio 122,2 k** (95),
  **marimo 224,8 k** (322). Les dépôts pèsent 57 à 809 Mo.
- **Les 45 Mo de C++ de Fincept n'ont jamais été lus.** Son verdict repose sur sa licence, son
  README et son `Dockerfile`. Et sa première ingestion a rendu **« Files analyzed: 0 » sans la
  moindre erreur**, sur un clone pourtant réussi au bon commit, parce que deux `-i` combinés
  (`"*.md"` et `"*.toml"`) ne ramènent rien là où un seul ramène 19 fichiers. **Un gitingest qui
  rend zéro fichier n'est pas un dépôt vide.**
- **Les comptes de dépendances sont des comptes DÉCLARÉS**, lus dans `package.json` et
  `pyproject.toml`, pas des arbres résolus. Le `yarn.lock` de Grist fait **500 430 octets** et le
  `package-lock.json` de Ghostfolio **1 164 145 octets** : les arbres réels sont bien plus larges
  et **n'ont pas été mesurés**. Seul marimo a été résolu pour de vrai, par `pip --dry-run`.
- **Rien n'a été exécuté.** Le `--dry-run` est une résolution, pas une installation : on ne sait
  **rien** du comportement de marimo à l'exécution sur ce poste — ni mémoire, ni démarrage, ni
  compatibilité réelle avec Python 3.13. La recommandation porte sur un coût d'installation
  mesuré, pas sur un outil essayé.
- **Les quatre diagrammes GitDiagram sont générés par IA.** Ils ont été recoupés avec les chemins
  qu'ils citent et avec l'arbre `git/trees`, pas avec le code.
- **Le contrôle prescrit sur GitDiagram donne un faux négatif.** Sur Grist, `grep -c flowchart`
  rend **0** et la consigne ferait écrire « diagramme NON obtenu » — alors que la page sert bien
  un diagramme, en **`graph TB`** et non en `flowchart TD`. Le contrôle honnête est
  `grep -ci 'flowchart\|graph T[BD]\|subgraph'`, suivi de la lecture du bloc. Les quatre
  diagrammes ont été obtenus.
- **Le palier entreprise de Grist n'a pas été lu** : `gristlabs/grist-ee` rend 404. On sait que
  grist-core porte la mécanique d'activation ; on ne sait pas ce que le palier ajoute.
- **Les comptes d'étoiles ne sont pas une mesure.** Les 34 770 étoiles de Fincept cohabitent avec
  4 973 forks et une dizaine de copies homonymes portant la même description ; rien n'a été
  recoupé, et aucune étoile n'entre dans aucune note.
- **Les pages de tarif n'ont pas été visitées.** Les montants cités (180–540 $/an, 10 $/mois) sont
  **repris du README du dépôt**, pas lus sur `fincept.in/pricing`. Ils datent du dernier commit,
  pas d'aujourd'hui.
- **Les « chemins de test » ne sont pas des tests qui passent** : c'est un comptage de chemins
  dans l'arbre git correspondant à un motif (`tests?/`, `.spec.`, `test_*.py`…). Personne n'a
  lancé une suite.
- **Aucun verdict d'achat n'est rendu**, et aucune inscription n'a été faite nulle part.
