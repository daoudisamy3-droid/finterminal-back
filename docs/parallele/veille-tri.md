# Veille — les 107 liens triés sur leur légende (2026-12-15)

**Étape 1 du protocole V2**, et rien de plus : la légende et le titre seuls, **aucune vidéo
téléchargée, aucune image extraite**. Commande utilisée, une par lien, deux secondes d'attente
entre deux :

```
yt-dlp --skip-download --print "%(title)s\t%(uploader)s\t%(duration)s\t%(description)s"
```

**Résultat brut : 107 liens interrogés, 103 résolus, 4 refusés par Instagram** — contenu
restreint ou retiré : **IG-69, IG-81, IG-89, IG-95**, et ce sont exactement ces quatre-là.
**Zéro échec technique de l'outil.**

Pourquoi ce tri avant tout : passer les 107 à `claude-watch` en entier — téléchargement,
détection de scènes, transcription, captures — coûterait des heures de machine pour en retenir
une poignée. **La légende suffit à écarter ce qui n'a rien à voir.**

## Le bilan

| Étiquette | Nombre | Ce qu'on en fait |
| --- | ---: | --- |
| **dépôt ou outil** | **11** | passent à la grille P0 |
| **notion ou cours** | **14** | passent à `claude-watch` en entier |
| **doublon** | 9 | déjà couvert par le terminal ou par un lien mieux noté |
| **sans intérêt** | **68** | rien de mesurable : signaux, aimants à commentaires, outils de développement sans rapport |
| **refusé par Instagram** | 4 | pas rejugeable |

**68 sur 107, soit 64 %, ne valaient pas une seconde de machine de plus.** C'est le résultat
principal de ce tri.

## Les onze à passer à la grille P0

| Réf | Ce que la légende annonce | Pourquoi il entre |
| --- | --- | --- |
| **IG-42** | **`goldmansachs/gs-quant`** — la boîte à outils Python des quants de Goldman Sachs, publique et sous licence ouverte | **La plus grosse trouvaille du tri.** Ce dépôt **n'est dans aucune de nos listes** : ni dans la Veille de l'artefact, ni dans les 17 déjà mesurés. À passer à la grille en priorité. |
| **IG-17** | **`microsoft/skillopt`** — des compétences qui se réécrivent elles-mêmes à partir de leurs résultats | Touche P13 **et** S13 : si une consigne de poste peut s'optimiser seule, **il faut d'abord savoir contre quoi on la mesure.** |
| **IG-55** | **TimesFM** de Google — modèle de prévision de séries, poids ouverts | Utile pour les séries macro. **Attention : prévoir un prix n'est pas conseiller un achat — la frontière doit être écrite avant d'y toucher.** |
| **IG-48** | Deux agents débattent haussier contre baissier **sur de vrais dépôts SEC**, un troisième juge | **Le même schéma que le juge de FinRobot, déjà écarté.** À regarder pour savoir **comment ils tranchent sans conclure à l'achat** — ou constater qu'ils ne le font pas. |
| **IG-61** | `public-apis` — plus de mille API publiques, dont la bourse | Un annuaire, pas une bibliothèque. Utile pour P6 (sources de niche) et P24. |
| **IG-79** | Trois dépôts libres « ce que font les fonds », dont `TradingAgents` | Recoupe P8. |
| **IG-37** | Un serveur MCP pour piloter un espace de travail quantitatif **depuis l'extérieur** | Touche **P9** (l'espace de travail de l'équipe), lot encore ouvert. |
| **IG-12 / IG-22** | **Finova Terminal** — annoncé gratuit et **sans carte bancaire** | Un terminal concurrent. **Une seule lecture, pour ses idées d'écrans** — et pour vérifier l'absence de carte, qui est notre règle. |
| **IG-32** | Trois projets bâtis sur de vrais systèmes bancaires, dont un gestionnaire de blanchiment en graphe | Le modèle en graphe peut servir à S16. |
| **IG-71 / IG-43** | Des dépôts qui remplacent des logiciels payants | **Exactement la demande : trouver le libre là où on paie.** Une lecture, sans illusion sur la qualité. |
| **IG-49** | `find-skills` — une compétence dont le seul rôle est de trouver les autres | Touche P13 : notre catalogue grossit, il faudra le router. |

## Les quatorze à passer à `claude-watch` en entier

Ce sont des **notions**, pas des produits. Six d'entre elles tombent pile sur un lot ouvert.

| Réf | Sujet | Lot touché |
| --- | --- | --- |
| **IG-68** | **Comment savoir qu'un backtest n'est pas de la chance** : mêmes transactions, mille ordres tirés au hasard, et on regarde ce qui survit | **S8, en plein cœur.** C'est précisément le test de surajustement que S8 exige et que **ni le PBO ni le Sharpe dégonflé de `ffn` ne couvrent**. **Corrigé le 2026-12-21 par R112 (`#1311`)** : l'affirmation d'origine disait « aucun des neuf moteurs mesurés ne fournit de test de surajustement », et c'était FAUX — `ffn` en fournit deux, sourcés (Bailey-López de Prado 2017). Ce qui reste vrai, et seulement cela : aucun ne rebat l'ORDRE de transactions existantes, `bt.benchmark_random` tirant des STRATÉGIES au hasard. |
| **IG-82** | **Comment fonctionne le carnet d'ordres**, expliqué pas à pas | **P21, en plein cœur** — le lot est justement en cours d'arbitrage. |
| **IG-90** | Le *footprint* : ce qui s'est échangé à chaque tick et de quel côté | P21 également. |
| **IG-86** | Le mouvement que les options avaient chiffré avant qu'il arrive | Recoupe `ticker_implied_volatility`, déjà servi : à vérifier comme doublon. |
| **IG-4** | Un bêta de marché qui passe de 0,57 à 1,37 selon la fenêtre | Touche le bêta OLS déjà servi : **l'argument est qu'un bêta unique ment.** |
| **IG-8** | Le portefeuille de variance minimale **buté sur sa borne** | Touche le lot portefeuille. |
| **IG-10** | Une couverture Brent qui laisse 52,90 $ le baril à découvert | Le risque de base — absent du terminal. |
| **IG-11** | Pourquoi l'échéance déplace le point sensible d'un livre couvert en delta | Options, niveau avancé. |
| **IG-7** | Un pic de volatilité déplacé de 15 jours que le VIX ne voit pas | Volatilité. |
| **IG-5** | Deux rythmes opposés également stables pour trois cycles | Régimes — à relier à `macro_regime_*`. |
| **IG-56** | Trois projets quantitatifs : Black-Scholes contre Monte-Carlo | Pédagogique, recoupe S8. |
| **IG-65** | Le cours de Stanford sur le fonctionnement réel des modèles, 1 h 44, gratuit | Formation. |
| **YT-1 à YT-4** | **Les tutoriels officiels du terminal Bloomberg** : connexion, fonctions actions, Launchpad, et **`PORT` pour l'attribution de performance** | **Le plus utile du lot YouTube.** Ce n'est pas de la publicité : c'est la liste de ce qu'un terminal professionnel fait vraiment. **`PORT` recoupe directement l'attribution de Brinson** retenue chez `pyvar`. |
| **YT-12** | La présentation d'Anthropic pour les services financiers | Recoupe `anthropics/financial-services`, déjà retenu 16/20. |

## Ce que le tri a écarté, et pourquoi c'est une information

**Soixante-huit liens sur cent sept ne contiennent rien de mesurable.** Le détail compte, parce
qu'il dit quelle est la qualité réelle de cette veille :

- **Une dizaine d'aimants à commentaires** (« commente TERMINAL / QUANT / TRADING et je t'envoie
  le lien en DM »). La légende ne nomme **jamais** le produit : impossible de savoir ce qu'on
  reçoit sans écrire à l'auteur. **On n'écrit à personne.**
- **Une vingtaine de vidéos de signaux de trading** : niveaux, *setups*, « les 3 seuls sites pour
  trader la macro », classements de métriques. **Aucune méthode, aucune donnée, aucun code.**
- **Une trentaine d'outils de développement sans rapport avec la finance** : navigateurs pour
  agents, simulateurs de cloud, clones de logiciels audio, outils de sécurité offensive. Hors
  sujet pour un terminal financier.
- **IG-66**, « les ETF halal les plus performants sur 12 mois » : un **classement par
  performance passée, sans méthode**. C'est la forme même du conseil d'achat déguisé. Écarté —
  et le terminal sert déjà les frais des ETF halal, ce qui est une information, pas un palmarès.
- **IG-19 doit être nommé à part : sa légende annonce un outil « pour passer les détecteurs ».**
  **Contourner une détection est interdit par la règle, sans exception et quel que soit l'usage
  annoncé.** Écarté, et consigné ici pour qu'il ne soit pas repêché par erreur.

## Les limites de ce tri

- **Il juge une légende, pas une vidéo.** Une bonne vidéo sous une légende creuse est écartée à
  tort, et l'inverse arrive aussi. C'est le prix de l'étape 1, assumé.
- **Quatre liens sont refusés par Instagram** et ne sont pas rejugeables : ils ne sont ni retenus
  ni écartés, ils sont **inconnus**, et comptés comme tels.
- **Aucun des onze dépôts n'est encore noté.** Ce fichier dit seulement lesquels méritent la
  grille. `gs-quant` passe en premier.
- **Le compte de 102 résolus n'est pas un compte de 102 utiles** : c'est un compte de légendes
  obtenues.
