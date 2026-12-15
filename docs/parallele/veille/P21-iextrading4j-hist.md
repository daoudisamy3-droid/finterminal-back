# P21 — `WojciechZankowski/iextrading4j-hist` (Java)

Mesuré le 15/12/2026. Dépôt **lu** via Gitingest ; **aucun code exécuté, rien installé, aucun build Maven lancé**.

## Fiche d'identité (`gh api`)

| Champ | Valeur |
|---|---|
| Dépôt | `WojciechZankowski/iextrading4j-hist` |
| Langage | **Java** |
| Licence | **Apache-2.0** — **l'annonce de l'artefact est exacte**, confirmée par `.license.spdx_id` |
| Archivé | non |
| Étoiles | 24 |
| Créé | 2017-08-23 |
| **Dernier commit (branche `master`)** | **2022-01-04T18:20:38Z** — soit ~4 ans (le `pushed_at` dit 2023-06-14 : c'est un push annexe, probablement Dependabot, pas un commit de `master`. C'est exactement le piège que la règle « pas de `pushed_at` » vise) |
| Issues ouvertes | 3 |
| Taille | 232 Ko |
| **Tests** | **oui, largement** — **88 fichiers `*Test.java`** relevés dans l'ingest |
| **CI** | **oui** — `.github/workflows/main.yml` : GitHub Actions, JDK 11, `mvn clean package` avec JaCoCo (couverture) + analyse SonarCloud, déclenché sur push, PR **et cron quotidien** |

C'est, de loin, **le dépôt le mieux outillé des quatre** : 88 fichiers de test, couverture mesurée, analyse statique, CI programmée tous les jours.

## Ce qu'il fait

Bibliothèque de parsing des paquets multicast **TOPS et DEEP** d'IEX, découpée en modules Maven (`iextrading4j-hist-api`, `-all`, …). Le modèle de messages est complet et typé : `IEXMessageType`, `IEXPrice`, les messages administratifs (`IEXSecurityDirectoryMessage`, `IEXTradingStatusMessage`, `IEXShortSalePriceTestStatus`, …), les enchères (`IEXAuctionInformationMessage`), le trading (`IEXTradeMessage`, `IEXOfficialPriceMessage`), plus les utilitaires de conversion d'octets.

C'est la lecture la plus **exhaustive** de la spec IEX-TP des quatre : là où `iex_parser` décode ce dont il a besoin, celui-ci modélise tous les types de messages avec leurs énumérations.

## Schéma

**GitDiagram : non obtenu.** `WebFetch` sur `https://gitdiagram.com/WojciechZankowski/iextrading4j-hist` → **HTTP 404**. En `curl`, la même URL rend HTTP 200 / 52 254 octets de HTML, mais sans diagramme : uniquement des marqueurs « Loading » (le schéma est produit côté navigateur).
Structure Gitingest (135 fichiers) :

```
pom.xml  (multi-modules Maven)
iextrading4j-hist-all/pom.xml
iextrading4j-hist-api/src/main/java/pl/zankowski/iextrading4j/hist/api/
    IEXMessageType, IEXByteEnum, field/IEXPrice
    message/{IEXMessage, IEXMessageHeader, IEXMessageProtocol, IEXSegment}
    message/administrative/   (6 messages + 7 énumérations de champs)
    message/auction/          (IEXAuctionInformationMessage + IEXAuctionType, IEXSide)
    message/trading/          (IEXTradeMessage, IEXOfficialPriceMessage, IEXPriceType)
    util/{IEXByteConverter, IEXByteEnumLookupUtil}
.github/workflows/main.yml   (Actions + JaCoCo + SonarCloud, cron quotidien)
```

## Les trois portes

- **Porte A — Accès : ouverte.** Public, Apache-2.0, pas de clé, pas de compte, pas de service payant, aucune détection de robot.
- **Porte B — Utilité : FERMÉE.**
  1. **Le langage.** L'arbitrage 5 de l'artefact Parallèle est explicite : **C++ et Java n'entrent pas.** Le back est en Python/FastAPI. Brancher une bibliothèque Java exigerait une JVM dans l'image Railway, un build Maven et un pont (sous-processus ou service), pour accélérer un décodage dont la vitesse n'a aucune incidence sur un portefeuille tenu 3 à 10 ans. **Un lecteur Java est au mieux « s'inspirer » du format, pas « retenu ».**
  2. **L'entrée n'existe plus** : les pcap HIST actions d'IEX sont injoignables (403 sur `/api/1.0/hist` et sur l'ancien bucket, page officielle « not currently available for direct download » — voir `P21-IEX-source.md`).
- **Porte C — Licence : ouverte.** Apache-2.0.

## Note sur 20

**Non notée. Une porte fermée décide seule.**
Et le critère **coût réseau est « non mesuré »** (aucun `Content-Length` de séance DEEP lisible, 403 partout), ce qui interdit de totaliser quoi qu'il arrive.

C'est frustrant à écrire, parce que sur les critères qui se mesurent — licence 3/3, tests et CI 2/2, modélisation de la spec la plus complète — c'est le meilleur dossier des quatre. **Le langage le sort quand même.** La qualité ne rouvre pas une porte fermée.

## Décision

**Écarté. Au mieux « s'inspirer ».**

Franchement, comme demandé : **ce dépôt est en Java, donc il n'entre pas.** Aucune JVM n'a de raison d'arriver dans l'image Railway d'un back FastAPI pour lire un fichier qui, par ailleurs, n'est plus publié.

**Ce qu'on en garde** : c'est la meilleure référence de spec des quatre. Si un jour il faut décoder un message IEX-TP exotique (statut de halte opérationnelle, indicateur de liquidité retail, type d'enchère), `iextrading4j-hist-api` est l'endroit où la signification exacte de chaque octet est écrite et testée. Lecture de documentation, pas de dépendance.
