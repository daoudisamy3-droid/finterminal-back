# P9 · Ghostfolio (`ghostfolio/ghostfolio`) — fiche d'évaluation

Mesuré le 2026-12-15. Grille : [`docs/parallele/P0.md`](../../../../../dev/finterminal-back/docs/parallele/P0.md).

Nom vérifié avant ingestion : `gh api repos/ghostfolio/ghostfolio` répond 200. **Nom exact.**

## Fiche d'identité (`gh api`, 2026-12-15)

| | valeur mesurée |
| --- | --- |
| licence déclarée | **AGPL-3.0** |
| licence lue DANS le dépôt | `LICENSE`, **32 337 octets**, texte AGPL-3.0 |
| archivé | non |
| dernier commit de `main` | **2026-12-14T13:56:32Z** (`b005f138`, « Task/remove deprecated user endpoints (#8543) ») |
| créé le | 2021-04-13 |
| étoiles / forks | 9 867 / 1 469 |
| taille | 118 510 Ko |
| langage | TypeScript (Angular + NestJS + Prisma + Nx) |
| issues ouvertes | 384 |

## Porte C — FERMÉE. AGPL, et c'est le premier mot à dire

**AGPL-3.0, vérifiée dans le dépôt.** Le `LICENSE` fait 32 337 octets contre 34 523 pour la copie
AGPL de Fincept ; le diff explique l'écart et il est rassurant :

```
617a618,661
>                      END OF TERMS AND CONDITIONS
>             How to Apply These Terms to Your New Programs
>   [...44 lignes d'annexe...]
```

**Les 44 lignes manquantes sont l'annexe « How to Apply », pas une clause normative.** Les
617 premières lignes — tout le corps de la licence, article 13 compris — sont identiques.
Aucune clause greffée, aucun paragraphe retiré. Le README affiche d'ailleurs le badge
« License: AGPL v3 ».

Règle de Daoudi : **AGPL = idée seulement.** Rien de ce dépôt ne peut entrer dans FinTerminal.
Et l'article 13 est précisément celui qui mord ici : le terminal est **servi en ligne**, donc
l'obligation de publier la source se déclencherait sans même distribuer un binaire — à la
différence de la GPL-2.0 d'Open Source Asset Pricing (P18), qui ne se déclenche pas sur un
service en ligne.

**On ne note pas ce que cette porte a fermé.** Pas de total sur 20.

## L'offre hébergée payante EST le modèle du projet

À signaler, comme la règle l'impose. Ce n'est pas une option marginale : c'est la **deuxième
section du README**, avant même « Why Ghostfolio? ».

> « Our official **Ghostfolio Premium** cloud offering is the easiest way to get started. Due to
> the time it saves, this will be the best option for most people. **Revenue is used to cover
> operational costs for the hosting infrastructure and professional data providers, and to fund
> ongoing development.** »

Trois faits qui en découlent, tous lus dans le README :

- le lien **Pricing** est en première ligne de l'en-tête, à côté du logo ;
- l'offre payante finance explicitement des **« professional data providers »** — donc des sources
  de données que l'auto-hébergement n'a pas ;
- l'auto-hébergement est renvoyé en section secondaire (« If you prefer to run Ghostfolio on your
  own infrastructure »), avec un bouton « Buy me a coffee » au milieu.

**AGPL + offre hébergée payante = open core classique** : la licence contagieuse protège l'offre
commerciale contre un concurrent qui reprendrait le code sans publier le sien. C'est cohérent et
honnête de leur part, et c'est exactement ce qui le rend inutilisable chez nous.

## Porte B — fermée aussi pour la case du lot

Même sans la licence, ce n'est pas un espace de travail d'équipe : c'est un **suivi de
portefeuille mono-utilisateur**, « designed for personal use in continuous operation ». Il n'a ni
notion de poste, ni note, ni registre de propositions, ni rapport. La ligne du lot le classait
d'ailleurs comme « **point de comparaison** », pas comme candidat à reprendre.

Et il **double ce qui est déjà en production chez nous** : positions, PRU, P&L, dividendes,
performance, change, import/export de transactions — tout le module Portfolio du back, plus les
trois outils du portefeuille fictif.

## Les trois lectures

**1. Gitingest (ligne de commande).**

```
cd .../ingest/p9 && PYTHONIOENCODING=utf-8 python -m gitingest \
  https://github.com/ghostfolio/ghostfolio -i "*.md" -i "package.json" -e "CHANGELOG.md" -o ../ghostfolio.txt
```

Commit `b005f138ea084ab44a7f97a1324f1b84a7c2bc84`, **95 fichiers analysés**, **122,2 k jetons**,
552 383 octets. **Ingestion ciblée, pas le dépôt entier** (118 Mo ; `CHANGELOG.md` seul fait
362 367 octets et `package-lock.json` **1 164 145 octets**, les deux écartés exprès).

**2. GitDiagram.** `https://gitdiagram.com/ghostfolio/ghostfolio` → HTTP **200**, **195 605
octets**, `text/html`, `grep -c flowchart` = **1**. Diagramme **obtenu** : `flowchart TD` —
*Frontend Layer* (Angular PWA, `libs/ui`, deux suites E2E), *Backend Layer* (NestJS HTTP API
Gateway ; Auth JWT/API Keys/WebAuthn ; Account et Portfolio ; Import/Export et Data Provider
Services ; Cron Jobs et **queue processors BullMQ** ; **Redis Cache** ; **PostgreSQL via
Prisma**), *External Services* (Yahoo, CoinGecko, OAuth2 Google, Email/SMS), *Infrastructure*
(Prisma migrations, Docker Compose, GitHub Actions). Généré par IA ; recoupé avec les variables
d'environnement du README, qui citent les mêmes briques.

**3. `gh api`** : dans la table ci-dessus.

## Le poids, mesuré à sec

`package.json` (8 363 octets) :

| | compte déclaré |
| --- | ---: |
| `dependencies` | **100** |
| `devDependencies` | **68** |
| **total déclaré** | **168** |
| `engines.node` | **`>=22.24.0`** |

`package-lock.json` de **1 164 145 octets** : l'arbre résolu réel est bien plus large et **n'a pas
été mesuré**.

Et il ne se contente pas de Node. Les variables d'environnement **obligatoires** du README :
`DATABASE_URL`, `POSTGRES_DB`, `POSTGRES_PASSWORD`, `POSTGRES_USER`, `REDIS_HOST`,
`REDIS_PORT`, `REDIS_PASSWORD`. Le README le résume : « The backend is based on NestJS using
**PostgreSQL** as a database together with **Prisma** and **Redis** for caching. »

**C'est un conteneur de plus, avec sa propre base Postgres et son propre Redis** — pas les nôtres,
les siens, avec ses migrations Prisma.

## Ce qui a été mesuré quand même, pour mémoire

| critère | mesure | **non noté : porte C fermée** |
| --- | --- | --- |
| maintenance | non archivé, dernier commit 2026-12-14 (1 jour) | — |
| tests et CI | **3 workflows** (`build-code`, `docker-image`, `extract-locales`), **175 chemins de test sur 2 404** | — |
| poids | **168 paquets npm déclarés, Node ≥ 22.24, Postgres + Redis propres** | — |
| provenance | projet nommé, organisation `ghostfolio`, `SECURITY.md` présent | — |
| doublon | **doublon franc** du module Portfolio en production | — |

## Rendu

**S'INSPIRER — porte C fermée (AGPL-3.0), porte B fermée pour la case « espace de travail »,
offre hébergée payante signalée comme le vrai modèle du projet.**

Ce qu'on peut en tirer sans toucher au code : la **liste de ses variables d'environnement** comme
inventaire de ce qu'un suivi de portefeuille auto-hébergé doit déclarer, et le fait que son
`ENABLE_FEATURE_MCP` expose un serveur MCP sur `/mcp` — même choix d'architecture que le nôtre,
et une confirmation indépendante que la surface MCP est la bonne porte d'entrée pour un agent.
Rien d'autre.
