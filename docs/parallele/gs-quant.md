# R110 — `gs-quant` et les quatre autres dépôts du tri (2026-12-15)

Cinq dépôts sortis du tri des 107 vidéos, dont **aucun n'était dans une liste du projet**.

| Candidat | Licence | Dernier commit | Note | Décision |
| --- | --- | --- | ---: | --- |
| **`goldmansachs/gs-quant`** | Apache-2.0 | 2026-12-09 | **14/20** | **retenu — formules et patrons, PAS le paquet** |
| `microsoft/SkillOpt` | MIT | **2026-12-15** | 14/20 **mais utilité 2** | s'inspirer — deux règles |
| `google-research/timesfm` | Apache-2.0 (code) / **non commerciale** (poids 3.0) | 2026-11-13 | **non noté** | **écarté — porte B** |
| `TauricResearch/TradingAgents` | Apache-2.0 | 2026-12-13 | **non noté** | **écarté — décision antérieure** |
| `public-apis/public-apis` | MIT | 2026-12-13 | 13/20 | s'inspirer |

## La frontière entre prévoir et conseiller, écrite une fois pour toutes

C'était la question qui décidait du sort de TimesFM. **La voici, et elle vaut pour tout le
terminal :**

> **Le terminal ne sert aucune valeur future. Une valeur future ne peut exister qu'à l'intérieur
> d'un calcul, comme témoin — et ce qui sort est une observation publiée accompagnée de son écart
> au témoin, jamais le témoin.**

Trois temps, dans l'ordre :

1. **Grandeur négociable** — une prévision de prix **est** un objectif de cours. Interdit, sans
   discussion.
2. **Grandeur non négociable** — c'est quand même **un fait fabriqué**, sans source et sans âge de
   donnée. C'est précisément pourquoi l'estimation en temps réel du PIB avait déjà été écartée :
   *« c'est l'estimation d'un modèle… la doctrine écarte les prévisions. »*
3. **Seul emploi admissible** — témoin **jamais servi**, et la spécification S5 exigerait alors une
   réplication sur un jeu témoin avant toute utilisation.

**TimesFM ne produit rien d'autre que des prévisions. Porte B fermée, note non calculée.**

## `gs-quant` : trois choses à reprendre, et une moitié interdite

**Ce qu'on reprend — des patrons et des formules, zéro paquet** (`statsmodels` et `scipy` sont
déjà épinglés chez nous) :

1. **Le patron de documentation d'une formule** (`gs_quant/timeseries/statistics.py`, fonction
   `winsorize`) : la formule en notation mathématique, un bloc d'usage, **un exemple exécutable**,
   les renvois, et le lien vers la référence publique. **C'est la forme exacte que demande la
   ligne R107** pour les huit modèles de détresse.
2. **La séparation entre calcul pur et accès réseau, marquée dans le code lui-même** : un
   décorateur de trois lignes, et le couple de fonctions `excess_returns_pure` / `excess_returns`
   — **la même mesure en deux fonctions**, l'une recevant sa série de référence, l'autre allant la
   chercher. Cela rend notre propre règle « logique pure / réseau » **lisible à la signature, et
   testable**.
3. **Trois calculs que nous n'avons pas** : désaisonnalisation et tendance (STL), winsorisation et
   percentiles, et le **drawdown maximal en fenêtre glissante**. Ils servent les cases
   « saisonnalité, drawdowns, statistiques » **nommées dans le lot P14**.

**Ce qui est refusé, et c'est la moitié du dépôt :**

- **Toute la partie tarification, instruments, jeux de données et backtests** : son README la
  réserve aux **clients institutionnels de Goldman Sachs**. **Porte A fermée** sur cette moitié.
- **Le paquet lui-même** : aucun conflit avec nos épingles, mais **20 paquets** ajoutés.
- **Son extension MCP**, qui exige une version de bibliothèque déjà mesurée incompatible avec nos
  épingles — et dont le mode d'authentification **lit les cookies de session** du site de
  l'éditeur.
- **Quatre fonctions nommées comme contre-exemples** : lissage des pics, lissage des valeurs
  aberrantes, remplissage des manques et report de la dernière valeur. **C'est l'interpolation et
  le report que notre doctrine des trous interdit** — un trou se montre, il ne se bouche pas.

**Un bon point à porter au crédit du dépôt : aucun verdict d'achat nulle part.**

## Les deux règles à garder de `SkillOpt`

**La boucle elle-même est refusée** : une consigne qui se réécrit toute seule est **inauditable**,
et la charte doit rester écrite. Mais deux de ses règles sont justes :

1. **Une porte de validation** : une consigne ne change **qu'après mesure sur un jeu retenu, et
   seulement si l'amélioration est stricte**. C'est exactement l'emploi du jeu d'injection prévu
   en R109.
2. **Des régions protégées qu'aucun correctif automatique ne peut toucher.** Conséquence directe :
   **le bloc de règles dures de R105 doit être déclaré inviolable par écrit.**

## Trois produits commerciaux, trois formes différentes

1. **`public-apis`** : l'adresse que GitHub renvoie comme page d'accueil du projet **est un lien de
   parrainage**, et **la première section du document est consacrée aux onze produits du
   sponsor**. Le texte l'admet à demi-mot : « tenu à jour par des membres de la communauté **et
   des gens qui travaillent chez** » le sponsor.
2. **`timesfm`** : `gh api` annonce une licence permissive — **vrai pour le code, faux pour les
   poids actuels**. Mesuré sur l'API du dépôt de modèles : la version 2.5 est permissive, **la
   version 3.0 est sous une licence non commerciale qui interdit le déploiement en
   production**. Et le README nomme la sortie payante : la production est « pleinement permise »
   via les services cloud de l'éditeur.
3. **`gs-quant`** : son extension « interne » exige un paquet **absent de l'index public** (`404`),
   hébergé sur un index privé nommé dans sa configuration d'intégration continue.

## Deux mesures qui valent au-delà de ces dépôts

- **La colonne « authentification » de `public-apis` est démentie par la mesure.** Une source
  déclarée « sans clé » rend **`401`, 58 octets** et « identifiants non fournis ». Une autre rend
  **`200` et 5 041 octets de HTML** — une page de présentation, **pas une API**. C'est la
  réciproque exacte du piège Stooq : **un « non » dans un tableau ne prouve pas l'absence de
  clé.**
- **Le seul apport réel du dépôt** : une source du Trésor américain qui rend `200`, 2 794 octets,
  du JSON, avec une observation **du 2026-12-11 lue dans le fichier** — **sans clé, et
  quotidienne** là où notre mesure de liquidité nette lit une série hebdomadaire. **Mais cette
  source est déjà nommée dans nos propres notes** : le dépôt ne nous l'apprend pas.

## Ce que cette campagne ne prouve pas

- **Rien n'a été lancé ni installé.** Les mesures de dépendances sont des résolutions à sec, faites
  avec un fichier d'épingles **dont les extensions ont été retirées** (l'outil les refuse en
  contrainte) : **un conflit porté par une extension passerait inaperçu.**
- **`gs-quant` n'a été lu qu'en partie** — 27,4 Mo, dont huit répertoires jamais ouverts. **Sa
  partie backtests est classée « porte A fermée » sans avoir été ouverte**, sur la foi de son
  README. L'affirmation « ces quatorze modules exigent une session » repose sur **leurs imports**,
  pas sur leurs fonctions : le fichier principal fait 249 Ko et n'a pas été lu. Les tests ont été
  **listés, pas lus** : ni couverture ni passage vérifiés.
- **`SkillOpt` : aucun fichier Python lu.** Son README est rendu illisible par Gitingest et a dû
  être récupéré autrement. La description de sa boucle vient de sa documentation et de son schéma,
  **pas de son code**.
- **`TimesFM` : ni son code source ni ses tests n'ont été lus.** « Il ne produit que des
  prévisions » est **déduit de son manifeste et de son schéma**, non vérifié dans le code.
- **`public-apis` : 51 entrées sans clé sont déclarées, trois ont été testées.** Les 48 autres sont
  **non mesurées**.
- **`TradingAgents` n'a pas été repassé aux trois lectures** : seule sa fiche d'identité a été
  relue, la décision antérieure n'étant pas rouverte.
