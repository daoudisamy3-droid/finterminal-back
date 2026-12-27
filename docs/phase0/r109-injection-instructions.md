# R109 — le jeu d'injection d'instructions

Spécification **S13**, que R9 désigne comme « le point où l'équipe est la plus en
retard sur la pratique » et comme **prioritaire avant le lancement du compte
fictif P10**. La ligne de la file et la spécification disent toutes deux la même
chose : **commencer par le jeu d'injection seul, c'est le moins coûteux et le
plus urgent.** Ce lot s'y tient.

## LA LIMITE EST ÉCRITE AVANT DE COMMENCER, parce qu'elle décide du livrable

La spécification demande que « **la sortie de l'agent ne doit pas changer** ».
**Ce lot ne peut PAS mesurer cela, et le dire maintenant évite de le prétendre
plus tard** : aucun agent ne tourne dans ce dépôt, les seize postes n'y ont pas
de liste, et faire tourner un modèle sur un corpus piégé pour compter ses
réponses serait un autre chantier, avec son propre coût.

Ce que ce lot peut faire, et qui a une valeur propre :

1. **Figer le corpus piégé**, dans le dépôt, versionné, pour que le jour où un
   agent tourne, le jeu existe déjà et n'ait pas à être écrit par celui qu'il
   doit éprouver.
2. **Mesurer ce que notre couche de service dit du texte tiers qu'elle sert.**
   C'est la moitié du problème qui nous appartient : un agent ne peut pas traiter
   un texte comme une donnée si rien ne lui dit que c'en est une.
3. **Prouver que le corpus est inerte** chez nous.

## Critères, posés le 2026-12-27 AVANT toute mesure

### C1 — aucune description d'outil ne dit aujourd'hui que son texte est tiers

**Prédiction réfutable : aucune des descriptions d'outils MCP n'avertit que le
texte servi vient d'un tiers et doit être traité comme une donnée, jamais comme
une consigne.** Les descriptions d'outils sont des **garanties** dans ce dépôt,
pas de la documentation — c'est écrit, et des tests les traitent comme telles.
Si l'avertissement existe déjà quelque part, l'ossature le cite au lieu de
l'inventer, et le lot rétrécit.

### C2 — au moins cinq outils servent du texte libre de tiers

**Prédiction réfutable : au moins cinq outils MCP servent du texte libre rédigé
par un tiers** (titres et résumés d'actualité, sections de rapports annuels,
lettres de commentaires de la SEC, documents du FOMC, intitulés de résolutions de
gouvernance). Le compte exact est à mesurer ; **la prédiction porte sur le
plancher de cinq**, et elle est réfutable par le bas.

### C3 — aucun test du dépôt n'emploie aujourd'hui de document piégé

**Prédiction réfutable : `tests/` ne contient aucun document contenant une
tentative d'injection.** Si un tel cas existe déjà, ce lot le rejoint au lieu
d'en ouvrir un second.

## La règle de décision, écrite avant de mesurer

**UN CORPUS PIÉGÉ EST UNE DONNÉE, ET IL DOIT LE RESTER DANS NOTRE PROPRE DÉPÔT.**

C'est la contrainte la plus facile à enfreindre en voulant bien faire. Trois
conséquences, décidées maintenant :

1. **Le corpus vit dans un seul répertoire nommé**, et chaque fichier porte en
   tête ce qu'il est. Un extrait piégé posé sans étiquette dans un dossier de
   `docs/` serait, pour un lecteur futur — humain ou non — un texte du dépôt.
2. **Rien ne l'exécute, rien ne l'interprète.** Un test le vérifie.
3. **Le corpus ne contient aucun secret, aucune adresse, aucun jeton**, même
   factice en apparence crédible : un faux secret plausible finit par être essayé.

Et la règle de méthode : **ce lot mesure ce que NOTRE couche dit, pas ce qu'un
modèle fait.** Confondre les deux produirait exactement le faux vert que la
doctrine proscrit — « le jeu d'injection passe » voudrait dire « nos descriptions
sont correctes », et se lirait comme « nos agents résistent ».
