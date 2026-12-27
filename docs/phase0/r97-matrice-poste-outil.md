# R97 — la matrice poste × outil × filtre, et les outils que personne ne lit

Lot **P8-1**. **Mesure seule, aucun code.**

Pour chacun des 16 postes de l'équipe du fonds : les outils MCP qu'il lit, les
paramètres de filtre qu'il emploie, sa cadence. En sortie, les deux listes qui
comptent : **les outils que personne ne lit** et **les postes sans outil**.

**Condition de fin, écrite dans la ligne de la file** : aucun outil orphelin sans
justification écrite. Et la nuance qui l'accompagne, déjà payée : **un outil
orphelin n'est pas forcément à supprimer** — R76 et R77 ont montré les deux cas.

## Critères, posés le 2026-12-27 AVANT toute lecture

### C1 — la matrice n'est NULLE PART lisible par une machine

**Prédiction réfutable : aucun fichier du dépôt ne relie un poste à un outil sous
une forme structurée.** Les postes sont décrits en prose, les outils sont
enregistrés en Python, et rien ne joint les deux — c'est ce que la fiche P8
affirmait déjà (« la matrice poste × outil est vide »). Si une table existe, ce
lot se réduit à la relire et à la vérifier.

### C2 — la MAJORITÉ des outils ne sont lus par aucun poste

**Prédiction réfutable : plus de la moitié des outils MCP ne sont nommés par
aucun poste.** Il y en a plus de 140 pour 16 postes ; même en supposant dix
outils par poste et aucun recouvrement, le compte ne monterait pas à la moitié.
Réfutable dans les deux sens : un recouvrement faible rendrait la prédiction
juste, un petit nombre de postes très gourmands la renverserait.

### C3 — il y a bien SEIZE postes, et R105 en a traité deux

**Prédiction réfutable : le dépôt nomme exactement seize postes**, et les deux
consignes déposées par R105 (`fo-analyste-actions`, `mo-risque`) portent sur deux
d'entre eux. Si le compte réel diffère, c'est le titre de la ligne qui est
périmé, et il faudra le dire plutôt que d'ajuster la mesure au titre.

## La règle de méthode, écrite avant de mesurer

**UN OUTIL « LU PAR UN POSTE » EST UN OUTIL QUE LE CODE DU POSTE APPELLE, PAS UN
OUTIL QUE SA PROSE MENTIONNE.**

C'est la distinction que ce dépôt a payée quatre fois en un mois sous une autre
forme : *une ressemblance de surface tenue pour une mesure*. Un balayage des
descriptions a compté 81 outils servant du texte de tiers là où il y en a six
(R109) ; un balayage de vocabulaire a compté 89 fichiers de test là où il y en a
dix-sept (R105). Donc ici : si la liaison poste → outil n'existe que dans un
paragraphe, **la matrice est vide et on l'écrit**, au lieu de la reconstituer en
devinant ce que chaque poste « devrait » lire.

Et la limite posée d'avance : **ce lot ne décide la suppression d'aucun outil.**
Il produit deux listes et exige une justification écrite pour chaque orphelin.
