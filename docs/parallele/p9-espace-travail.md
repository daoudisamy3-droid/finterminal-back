# P9 — où l'équipe du fonds travaille (2026-12-15)

Quatre candidats mesurés. **Un seul est adopté, pour une seule surface.**

| Candidat | Licence **lue dans le dépôt** | Dernier commit | Dépendances déclarées | Décision |
| --- | --- | --- | ---: | --- |
| **marimo** | **Apache-2.0 canonique** (un seul fichier de licence dans tout l'arbre) | **2026-12-15 07:47 UTC** | 19 d'exécution → **12 paquets installés, 0 épingle déplacée** | **retenu, 18/20** |
| **Grist** | **Apache-2.0 au mot près** (différence avec le texte canonique : **une ligne**, le copyright) + un fichier de mentions à propager | **2026-12-15 08:42 UTC** | **110** d'exécution, 191 au total, + Node 22, bac à sable Python, SQLite/Postgres/Redis | **14/20 par la grille, NON ADOPTÉ pour ce lot** |
| **Ghostfolio** | **AGPL-3.0** | 2026-12-14 13:56 UTC | **100** d'exécution, 168 au total, + Node ≥ 22.24, **Postgres et Redis propres** | **s'inspirer** — porte C fermée |
| **Fincept Terminal** | **AGPL-3.0** (texte intégral, 34 523 o) | 2026-12-10 08:09 UTC | **43 paquets système** + Qt 6.8.3 + CMake + g++-13 | **s'inspirer, écrans seulement** — portes B et C |

**Un nom sur quatre était faux** : celui que la page donnait rend `404`. Le vrai dépôt porte une
autre casse et un autre nom d'organisation.

## Deux candidats sur quatre sont sous AGPL, et ça se dit avant tout le reste

**Ni Fincept ni Ghostfolio ne peuvent être réutilisés en code.** Et la raison est précise : la
clause de l'article 13 mord **parce que le terminal est servi en ligne**. C'est ce qui la
distingue de la GPL-2.0 rencontrée ailleurs, où la même situation ne déclenche rien.

**Aucune clause greffée n'a été trouvée sur les quatre dépôts eux-mêmes.** Mais un `NOASSERTION`
est apparu ailleurs : sur la **documentation** de Grist, qui est sous une licence imposant le
**partage à l'identique**. Leur code est libre ; **recopier leurs textes obligerait à republier à
l'identique**.

## Les offres payantes, signalées

- **Ghostfolio** : son offre payante est la **deuxième section de son README**, avec des revenus
  affectés à l'hébergement et à des fournisseurs de données professionnels.
- **Fincept** : **180 à 540 $ par utilisateur et par an** en entreprise, plus une formule à
  10 $/mois, et **des installeurs derrière une authentification**.
- **Grist** : son code libre porte **la mécanique d'activation d'un palier entreprise dont le
  dépôt n'est pas public**.
- **marimo** : **aucune offre payante trouvée.**

## La recommandation, et le chiffre qui la porte

**L'équipe travaille dans le terminal, dans un espace qu'on écrit nous-mêmes. Un seul candidat
extérieur entre — marimo — et pour une seule surface : les carnets de recherche du quant.**

**Le chiffre : 12 paquets installés, 0 épingle déplacée.** Mesuré **à sec**, par
`pip install --dry-run -c <nos épingles> marimo` : `fastapi`, `starlette`, `uvicorn` et `pydantic`
ressortent tous « déjà satisfaits ».

**Et ce n'était pas acquis.** Sans contrainte, le même `pip` prend une version plus récente de
marimo et **monte `uvicorn` de 0.32.0 à 0.57.0** — 13 paquets et **une épingle déplacée**. C'est
exactement le défaut d'octobre, où un paquet ajouté sans contrainte avait tiré une version de
`starlette` et cassé toute la suite de tests à la collecte. **La même porte, le même défaut.**

**Trois conditions, donc, et elles ne sont pas facultatives** : un fichier de dépendances de
recherche **séparé, jamais dans l'image qui sert les requêtes** ; un **épinglage à la version
mesurée** ; et un `--dry-run -c` **refait à chaque montée de version**.

## Pourquoi Grist n'est pas adopté alors qu'il passe le seuil

**C'est la première fois que le seuil de 14 départage réellement quelqu'un**, comme la grille
l'annonçait. Et le résultat demande une explication, parce qu'il a l'air contradictoire.

**Grist est un bon dépôt** : 1 067 chemins de test sur 2 856, dix chaînes d'intégration continue,
un commit du jour. **Sa note de 14/20 est juste.** Mais la grille note un dépôt, **elle ne tranche
pas une décision de conception**. Elle ne sait pas dire qu'**un second magasin de données ferait
vivre les chiffres du fonds à deux endroits**, alors que le registre en ajout seul **existe déjà
en production**.

**Le « non adopté » ne contredit pas le 14 : il répond à une autre question.** Et si Daoudi veut un
tableur à formules manipulable à la main, **Grist est la bonne option** — ce serait alors un
arbitrage de produit, pas une mesure.

## La question du lot reste ouverte

**P9 demande : « des documents que les agents écrivent, ou des outils financiers complets ? »
Daoudi n'a pas répondu.** La campagne a mesuré sous la **première** lecture. Sous la seconde,
Fincept redeviendrait central — **et resterait écarté pour la même raison, l'AGPL.**

## Cinq pièces qu'aucun des quatre ne porte

1. **Le registre des notes, propositions et rapports par poste** : aucun ne connaît les seize
   postes ni la chaîne de vetos ; Ghostfolio est explicitement « pour usage personnel ».
2. **La surface MCP de cet espace** : un espace non exposé en outils MCP est **invisible aux
   agents**.
3. **La discipline source + date + âge sur chaque nombre**, tenue par un test.
4. **Les contrôles de charte** des spécifications S4, S5 et S6.
5. **Le contrôle d'accès** : **P1 n'est pas fait**, et tout conteneur supplémentaire hériterait
   de la clé partagée.

## Ce que cette campagne ne prouve pas

- **Aucun dépôt n'a été téléchargé en entier** : ingestions ciblées sur les fichiers de
  documentation et les manifestes. Les dépôts pèsent de 57 à **809 Mo**.
- **Les 45 Mo de C++ de Fincept n'ont jamais été lus.** Et sa première ingestion a rendu
  **« 0 fichier analysé » sans la moindre erreur**, clone pourtant réussi au bon commit : deux
  filtres combinés ne ramènent rien là où un seul en ramène dix-neuf. **Une ingestion à zéro
  fichier n'est pas un dépôt vide** — c'est un piège de plus, du même genre que le `200` qui ne
  prouve rien.
- **Les comptes de dépendances sont DÉCLARÉS, pas résolus** pour trois des quatre : les fichiers
  de verrouillage de Grist et Ghostfolio pèsent 500 Ko et 1,1 Mo, et **les arbres réels n'ont pas
  été calculés**. **Seul marimo a été résolu pour de vrai.**
- **Rien n'a été exécuté.** Un `--dry-run` est une résolution, pas une installation : on ne sait
  **rien** du comportement de marimo à l'exécution sur ce poste.
- **Les montants des offres payantes sont repris des README, pas des pages de tarif** — aucune n'a
  été visitée. Ils datent donc du dernier commit, pas d'aujourd'hui.
- **Les « chemins de test » comptent des chemins dans l'arbre, pas des tests qui passent.** Aucune
  suite n'a été lancée. Et les dizaines de milliers d'étoiles de Fincept cohabitent avec près de
  cinq mille copies et une dizaine d'homonymes à description identique, **non recoupés** —
  **aucune étoile n'entre dans aucune note.**
