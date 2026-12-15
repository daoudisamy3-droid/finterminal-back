# P9 · Grist (`gristlabs/grist-core`) — fiche d'évaluation

Mesuré le 2026-12-15. Grille : [`docs/parallele/P0.md`](../../../../../dev/finterminal-back/docs/parallele/P0.md).

Nom vérifié avant ingestion : `gh api repos/gristlabs/grist-core` répond 200. **Nom exact.**

## Fiche d'identité (`gh api`, 2026-12-15)

| | valeur mesurée |
| --- | --- |
| licence déclarée | **Apache-2.0** |
| licence lue DANS le dépôt | `LICENSE.txt`, **11 351 octets** + `NOTICE.txt`, **141 octets** |
| archivé | non |
| dernier commit de `main` | **2026-12-15T08:42:05Z** (`a6df4758`) — le jour même |
| créé le | 2020-05-22 |
| étoiles / forks | 12 201 / 705 |
| taille | 57 152 Ko |
| langage | TypeScript |
| issues ouvertes | 773 |

## La licence : vérifiée dans le dépôt, et l'« histoire particulière » n'est pas où on l'attend

**`gh api` ne rend pas `NOASSERTION` ici : il rend `Apache-2.0`, et le fichier le confirme.**
`LICENSE.txt` a été téléchargé et **diffé contre une copie canonique d'Apache-2.0** (celle de
marimo, 11 358 octets) :

```
190c190
<    Copyright 2014-2022 Grist Labs Inc.
---
>    Copyright [yyyy] [name of copyright owner]
```

**Une seule ligne de différence, et c'est la ligne de copyright de l'annexe.** Aucune clause
greffée, aucun paragraphe retiré, aucun « Commons Clause ». Le balayage de l'arbre complet ne
trouve que trois fichiers de licence : `LICENSE.txt`, `NOTICE.txt` et
`static/icons/locales/LICENSE` (1 109 octets, icônes tierces).

Ce que l'histoire a vraiment laissé, et qui est mesuré :

1. **`NOTICE.txt` existe** — « Grist Software / Copyright 2014-2022 Grist Labs Inc. ». Apache-2.0
   § 4(d) **oblige à propager ce NOTICE** dans toute redistribution. C'est une obligation réelle,
   légère, et la seule que la licence nous impose.
2. **Le code d'entreprise n'est pas ici, et il n'est pas public.** `gh api repos/gristlabs/grist-ee`
   rend **404**. Le balayage de l'organisation (`orgs/gristlabs/repos`) ne montre aucun dépôt
   d'entreprise ouvert.
3. **grist-core porte pourtant la mécanique du palier payant** : le README documente une table
   `activations` avec « the enterprise activation key, if any » et « when enterprise activation
   was first enabled (so the trial date can be counted from then) », et une section « Billing and
   enterprise tables » volontairement absente du schéma. Le dépôt est libre ; il est **conçu pour
   qu'un palier non libre se greffe dessus**, et ce palier, on ne l'a pas lu.
4. **La documentation, elle, est en partage à l'identique.** `gristlabs/grist-help` est le dépôt
   `NOASSERTION` de l'organisation : son `LICENSE.txt` (16 029 octets) est une
   **Creative Commons Attribution-ShareAlike 4.0**. Recopier leur documentation obligerait à
   republier sous la même licence. Leur **code** n'a pas cette contrainte ; leurs **textes**, si.
5. Contribuer exige une **ICLA signée** (le texte est dans le dépôt). Sans effet sur la reprise.

**Porte C : OUVERTE.** Apache-2.0 permissive, vérifiée octet par octet.
**Porte A : OUVERTE** — aucune clé, aucun abonnement, aucune détection de robot ; auto-hébergeable.
**Porte B : OUVERTE** — il existe une case (le tableur à formules Python du quant), même si ce
n'est pas toute la case du lot.

## Les trois lectures

**1. Gitingest (ligne de commande).**

```
cd .../ingest/p9 && PYTHONIOENCODING=utf-8 python -m gitingest \
  https://github.com/gristlabs/grist-core -i "*.md" -i "package.json" -i "publiccode.yml" -o ../grist-core.txt
```

Commit `a6df47580edde69d2cad0407b13c66a0d1c62186`, **27 fichiers analysés**, **32,8 k jetons**,
138 326 octets. **Ingestion ciblée, pas le dépôt entier** (57 Mo, `yarn.lock` seul fait 500 430
octets) : l'arbre, les README, la licence et les manifestes, comme la méthode l'impose pour un
gros dépôt.

**2. GitDiagram — et ici le contrôle prescrit donne un FAUX NÉGATIF.**
`https://gitdiagram.com/gristlabs/grist-core` → HTTP **200**, **158 015 octets**, `text/html`.
**`grep -c flowchart` = 0.** Appliquer la consigne à la lettre ferait écrire « diagramme NON
obtenu ». C'est faux : la page sert bien un diagramme, **en `graph TB` et non en `flowchart TD`**
(`grep -c subgraph` = 1, `grep -c mermaid` = 1, et la source décodée tient 4 200 octets de
Mermaid). Le diagramme **est obtenu** : *Client Layer* (UI, Models, Components, Widgets, Client
APIs), *Server Layer* (Home Server, Doc Worker, Static Server ; Authentication System, Plugin
System, Real-time Sync, API Layer, Document Processing, WebSocket Handler, Import/Export, Formula
Engine), *Storage Layer* (Document Storage, Metadata DB, Redis Cache, File Storage), *Security*
(Sandbox, Access Control), *External Integration* (Webhooks, Google Drive, Custom Widgets, AI
Assistant). Les `click` pointent vers `app/server/lib/ActiveDoc.ts`, `DocWorker.ts`,
`Authorizer.ts`, `sandbox/` — recoupé avec l'arbre du dépôt, les chemins existent.

> **Règle à retenir pour les prochaines fiches : tester `flowchart` seul ne suffit pas.**
> Le contrôle honnête est `grep -ci 'flowchart\|graph T[BD]\|subgraph'`, puis la lecture du bloc.

**3. `gh api`** : dans la table ci-dessus.

## Le poids : un second conteneur, un second runtime, un second magasin

Mesuré dans `package.json` (10 725 octets) :

| | compte déclaré |
| --- | ---: |
| `dependencies` | **110** |
| `devDependencies` | **81** |
| **total déclaré** | **191** |

`packageManager: yarn@1.22.22`, `yarn.lock` de **500 430 octets** — le vrai arbre résolu est bien
plus large et **n'a pas été mesuré**.

Et ce ne sont pas que des paquets npm. Le dépôt exige, mesuré dans ses scripts et son
`publiccode.yml` :

- **Node** (`@types/node 22.18.12`) et une construction yarn complète ;
- **un Python à part** : `"install:python": "buildtools/prepare_python.sh"`, tests par
  `sandbox_venv3/bin/python sandbox/grist/runtests.py` — le moteur de formules est un **bac à
  sable Python** distinct du nôtre ;
- **SQLite** (`@gristlabs/sqlite3`), et `publiccode.yml` déclare en plus **PostgreSQL** et
  **Redis** ;
- des exemples `docker-compose` dont un
  `grist-with-keycloak-postgres-redis-rustfs/` — c'est-à-dire quatre services de plus.

**C'est une application entière à côté de la nôtre, pas une bibliothèque.** Le back tourne dans
une image Railway ; Grist serait un **conteneur supplémentaire** avec son propre runtime et son
propre magasin de données.

## Note sur 20

Portes A, B et C **ouvertes** : la note se fait.

| critère | note | ce qui la fixe |
| ---: | ---: | --- |
| Utilité pour une case précise | **3**/5 | Sert une sous-case réelle — le tableur à formules Python du quant, auto-hébergeable, avec API. Ne sert **pas** la case telle quelle **données comprises** : nos registres vivent dans Postgres derrière FastAPI, rien n'est dans Grist, et les y mettre est un chantier de recopie. |
| Licence | **3**/3 | Apache-2.0 vérifiée verbatim dans le dépôt. Seule obligation : propager `NOTICE.txt`. |
| Poids des dépendances | **0**/3 | 110 dépendances d'exécution déclarées, 191 au total, Node 22, un bac à sable Python propre, SQLite plus Postgres et Redis annoncés : **un conteneur de plus**. L'ancrage « zéro » de la grille vise une pile dans l'image qui sert les requêtes ; une application complète à côté est au moins aussi lourde. |
| Maintenance | **2**/2 | Non archivé, dernier commit **le jour de la mesure**, dépôt vivant depuis 2020. |
| Tests et CI | **2**/2 | **10 workflows** (`main.yml`, `docker.yml`, `self-hosted.yml`, `cla.yml`, trois `fly-*`…), **1 067 chemins de test sur 2 856** — la proportion la plus forte des quatre candidats. |
| Provenance | **2**/2 | Grist Labs Inc. nommée dans le NOTICE et le copyright, `publiccode.yml` renseigné, CLA public. |
| Doublon avec l'existant | **1**/2 | Aucun tableur chez nous, donc apport réel. Mais le **registre en ajout seul** du fonds existe déjà en production (`fund_book`, `fund_proposals`, `fund_scorecard`, back `#177`) : la moitié de ce qu'on irait y mettre est déjà faite ailleurs. |
| Coût réseau | **1**/1 | Aucun appel sortant imposé : auto-hébergeable, l'assistant IA de formules est optionnel et demande **votre** clé OpenAI (ou un Llama local), aucune télémétrie par défaut mesurée dans les manifestes. |
| **total** | **14/20** | |

**Seuil franchi : 14 avec 3 en utilité ⇒ RETENU** au sens de la grille.

## Le seuil de 14 est mis à l'épreuve pour la première fois, et il faut le dire

`P0.md` se termine sur : « le seuil de 14 n'a encore départagé personne. Le premier candidat qui
tombe entre 12 et 15 est celui qui le mettra à l'épreuve. » **C'est celui-ci, à 14 pile.**

Et l'épreuve est instructive : la grille note un **dépôt**, pas une **décision**. Grist est un bon
dépôt — licence propre, tests, maintenance exemplaire — et la grille le dit justement. Elle ne
sait pas dire qu'adopter un second magasin de données ferait vivre les chiffres du fonds à deux
endroits. **Ce verdict-là appartient au lot, pas à la note** ; il est rendu dans
[`P9-DECISION.md`](P9-DECISION.md), et il ne contredit pas la note : il répond à une autre question.

## Rendu

**RETENU — 14/20** (porte A, B, C ouvertes ; licence Apache-2.0 vérifiée dans le dépôt).
Réutilisable en code sans restriction autre que la propagation du `NOTICE`.
**Non adopté pour P9** pour une raison de conception, chiffrée et séparée de la note : voir la
décision du lot.
