# P9 · Fincept Terminal — fiche d'évaluation

Mesuré le 2026-12-15. Grille : [`docs/parallele/P0.md`](../../../../../dev/finterminal-back/docs/parallele/P0.md).

## Le nom du lot était FAUX

La ligne P9 annonce `fincept-corp/fincept-terminal`. **`gh api repos/fincept-corp/fincept-terminal`
rend 404.** Le dépôt réel, trouvé par `gh search repos "fincept terminal"`, est
**`Fincept-Corporation/FinceptTerminal`** — autre propriétaire, autre casse, pas de tiret.

## Fiche d'identité (`gh api`, 2026-12-15)

| | valeur mesurée |
| --- | --- |
| dépôt | `Fincept-Corporation/FinceptTerminal` |
| licence déclarée | **AGPL-3.0** |
| licence lue DANS le dépôt | `LICENSE`, **34 523 octets**, texte AGPL-3.0 intégral, non modifié |
| archivé | non |
| dernier commit de `main` | **2026-12-10T08:09:22Z** (`2ab7fe84`, merge de la PR #426) |
| créé le | 2024-08-29 |
| étoiles / forks | 34 770 / 4 973 |
| taille | **808 950 Ko** (~809 Mo) |
| langages | C++ 45,0 Mo · Python 15,2 Mo · CMake 356 Ko · Qt Script 72 Ko |
| issues ouvertes | 12 |

Les 34 770 étoiles sont à lire avec les 4 973 forks et les dizaines de copies homonymes
remontées par `gh search repos` (`fsdbtrenbzsern/FinceptTerminal`, `mastersyariq/…`,
`Toysoft/…`, `Liangwei-zhang/…`, toutes avec la même description) : le compte n'a pas été
recoupé et ne pèse rien dans la note.

## Les trois lectures

**1. Gitingest (ligne de commande).** Deux passes, et la première est une mesure à garder.

| passe | filtres | fichiers | jetons | octets |
| --- | --- | ---: | ---: | ---: |
| 1 | `-i "*.md" -i "*.toml"` | **0** | 15 | 72 |
| 2 | `-i "*.md"` | **19** | **22,4 k** | 86 524 |

La passe 1 a rendu un arbre vide (`└── fincept-corporation-finceptterminal/`) avec un clone
pourtant réussi sur le bon commit : deux `-i` combinés ont rendu 0 fichier là où un seul en rend
19. **Un gitingest qui rend « Files analyzed: 0 » sans erreur n'est pas un dépôt vide.**

Le dépôt entier n'a **pas** été ingéré : 809 Mo, dont 45 Mo de C++ jamais lus. Le compte de
jetons ci-dessus est celui de la documentation seule.

**2. GitDiagram.** `https://gitdiagram.com/Fincept-Corporation/FinceptTerminal` → HTTP **200**,
**205 487 octets**, `text/html`, `grep -c flowchart` = **1**. Diagramme **obtenu** :
`flowchart TD` avec cinq groupes — *Desktop product* (`main.cpp`, Embedded Python), *Research and
analytics*, *Trading and quant* (`AlgoEngine.cpp`, `BrokerInterface.h`, `ArenaEngine.cpp`), *AI
and workflows* (`LlmService.cpp`, `McpManager.cpp`), *Data and platform* (`DataHub.h`,
`AuthManager.h`, SQLite `Database.h`, `SecureStorage.cpp`, Cloud sync). Généré par IA, recoupé
seulement avec les chemins `fincept-qt/src/…` qu'il cite.

**3. `gh api`** : dans la table ci-dessus.

## Porte C — FERMÉE. AGPL, et c'est le premier mot à dire

**AGPL-3.0, vérifiée dans le dépôt et pas seulement déclarée** : le fichier `LICENSE` porte le
texte intégral de l'AGPL-3.0, identique au canonique (diff contre la copie AGPL de Ghostfolio :
seule l'annexe « How to Apply » diffère, présente ici, absente là ; aucune clause greffée).

Règle de Daoudi : **AGPL = idée seulement.** Aucune ligne de ce dépôt ne peut entrer dans
FinTerminal. Reprendre son code obligerait à publier tout le terminal sous AGPL, et comme le
terminal est **servi en ligne**, l'article 13 mord même sans distribution de binaire — c'est
exactement ce que la GPL-2.0 d'Open Source Asset Pricing ne déclenchait pas (P18) et que l'AGPL
déclenche.

**On ne note donc pas ce que cette porte a fermé.** Pas de total sur 20.

## Porte B — fermée aussi pour la case du lot

Indépendamment de la licence : c'est un **binaire de bureau natif**. Le README le dit lui-même —
« a native C++20 desktop terminal for financial research — Qt6 UI, embedded Python 3.11
analytics, one binary, no Electron ». Le `Dockerfile` (12 147 octets) le confirme : **43 paquets
apt**, Qt **6.8.3** installé par `aqtinstall`, **CMake 3.27.7** en tarball Kitware, `g++-13`,
Ninja, puis `COPY --from=builder /opt/Qt /opt/Qt` dans l'image d'exécution.

La case de P9 est « où l'équipe travaille » : un espace **partagé** où notes, registres et relevés
vivent ensemble, à côté de données déjà servies par une API. Un exécutable Qt installé sur un
poste n'est pas cet espace, et ne peut pas être servi depuis l'image Railway du back. La
sous-case que la ligne du lot lui attribuait — « y piocher des écrans » — reste ouverte, et c'est
la seule.

## Modèle commercial : une offre payante, et c'est le vrai modèle

À signaler, comme la règle l'impose :

- **Enterprise à 180–540 $ par utilisateur et par an**, facturation mensuelle (README, § Enterprise).
- **Pro à 10 $/mois** sur le compte du terminal lui-même : « Fincept account (this terminal):
  Free, or Pro at $10/month for monthly cloud credits, higher API limits and priority support ».
- **La build Enterprise a ses propres installeurs signés derrière un login** : « Enterprise needs
  its own account — free Fincept logins don't sign in to it ».
- **Fincept Data API** : « 500+ REST endpoints, 423 000+ instruments, 2 000+ sources. Free tier
  included with any account » — **un compte est exigé**, donc une inscription que cette campagne
  n'a pas faite et ne fera pas.
- Les fonctionnalités de compte (connexion, IA sur crédits Fincept, synchronisation des
  watchlists et portefeuilles) **passent par les serveurs de Fincept**.

À décharge, mesuré au README : les cours, carnets et chaînes d'options sont « fetched by the
terminal on your machine, directly from the source you pick », avec **vos** clés. La donnée n'est
donc pas imposée ; le compte, l'IA et la synchronisation le sont pour ces fonctions-là.

## Ce qui a été mesuré quand même, pour mémoire

| critère | mesure | **non noté : porte C fermée** |
| --- | --- | --- |
| maintenance | non archivé, dernier commit 2026-12-10 (5 jours) | — |
| tests et CI | **8 workflows** (`build-cpp`, `lint`, `pr-gate`, `test-setup`, `arch-ratchet`, `release`…), **283 chemins de test sur 4 985** | — |
| poids | **43 paquets apt + Qt 6.8.3 + CMake 3.27.7 + g++-13 + Python 3.11 embarqué** | — |
| provenance | Fincept Corporation, auteur identifiable, `funding.json` présent | — |

## Rendu

**S'INSPIRER — porte C fermée (AGPL-3.0), porte B fermée pour la case « espace de travail ».**

Reste utilisable comme **source d'idées d'écrans uniquement** : la liste de modules du diagramme
et du README (DCF, optimisation de portefeuille, VaR/Sharpe, dérivés, taux, suite QuantLib en 18
modules) est une liste de **noms d'écrans**, et une liste de noms se lit sans licence. Aucun
code, aucune copie, aucune capture de son interface.
