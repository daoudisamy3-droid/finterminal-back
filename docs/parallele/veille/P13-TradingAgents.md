# `TauricResearch/TradingAgents` — grille P0, lot P13 (ligne R110)

Mesuré le 2026-12-15. **Rendu : écarté. Décision ANTÉRIEURE, non rouverte.**

## Le nom exact, vérifié

`gh search repos "TradingAgents" --limit 8` rend **`TauricResearch/TradingAgents`**
en tête, 126 391 étoiles, « TradingAgents: Towards Agentic Finance Research ».
Le nom donné dans la ligne R110 est le bon. Les sept suivants sont des forks ou
des adaptations (`hsliuping/TradingAgents-CN` 33 313 étoiles,
`simonlin1212/TradingAgents-astock`, `KylinMountain/TradingAgents-AShare`,
`51bodila/Gemini-TradingAgents`, `guangxiangdebizi/TradingAgents-MCPmode`,
`oficcejo/tradingagents`, `Dart-veider01/TradingAgents-crypto`) — aucun n'est le
dépôt d'origine.

## La décision est déjà prise, et P0 interdit de la rouvrir

`docs/parallele/lots.md`, ligne 36, risque n° 1 du lot :

> « L'Équipe du fonds est bâtie sur une règle écrite : aucun poste ne conseille
> un achat ni ne passe un ordre. **`TradingAgents` a été écarté pour cette
> raison.** »

Et `docs/chantiers.md`, ligne R105, qui confirme le motif sur les deux dépôts
retenus de P8 : « **Écarté explicitement** : leurs sorties `bullish/bearish`
(c'est un conseil d'achat, que la doctrine refuse) ».

**Porte B fermée : le livrable obligatoire est un verdict d'achat.** P0 :
« Aucune décision n'est rouverte » et « on ne note pas ce qu'une porte a
fermé ». **Pas de note.**

## Fiche d'identité `gh api`, relevée aujourd'hui

| champ | valeur |
| --- | --- |
| nom complet | `TauricResearch/TradingAgents` |
| licence | **Apache-2.0** |
| dernier commit de la branche principale | **2026-12-13T20:06:54Z** |
| archivé | **non** |
| étoiles / taille | 126 391 / 11 569 Ko |

Le dépôt est vivant et permissif. **Ce n'est pas la licence qui l'écarte, c'est
sa sortie.** À garder tel quel : le jour où quelqu'un le reproposera en voyant
« Apache-2.0, 126 k étoiles, commit d'avant-hier », la raison du refus doit être
lisible sans rouvrir le dossier.

## Ce que cette fiche NE prouve PAS

**Les trois lectures n'ont PAS été refaites sur ce dépôt.** Gitingest n'a pas
été lancé, GitDiagram n'a pas été appelé, et aucun fichier du dépôt n'a été lu
dans cette campagne. Seule la fiche d'identité `gh api` et la recherche de nom
ont été exécutées. C'est délibéré : la porte B était déjà fermée par une mesure
écrite, et P0 dit de ne pas noter ce qu'une porte a fermé — relire 11 Mo de code
pour confirmer un refus déjà motivé aurait coûté le budget des candidats qui,
eux, n'avaient jamais été mesurés.

**Ce qui resterait à faire si la décision devait un jour être rouverte** (elle ne
doit pas l'être sur le fond, mais le dépôt a des parties annexes) : vérifier si
ses couches de données et son orchestrateur multi-rôles contiennent un patron
séparable de la sortie `bullish/bearish`. R105 a déjà tranché l'équivalent chez
`virattt/ai-hedge-fund` et `AI4Finance-Foundation/FinRobot` : on y a repris le
patron de consigne de poste et refusé la sortie. Rien n'indique que
`TradingAgents` apporterait un troisième patron que ces deux-là n'ont pas déjà
donné — mais ce « rien n'indique » **n'est pas une mesure**.
