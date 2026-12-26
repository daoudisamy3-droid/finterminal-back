# D256 et D257 — le pilote se tait et ne se regarde pas : critères AVANT la mesure

**Poussé avant toute lecture.** Les deux dettes viennent de la même autopsie
(`docs/phase0/pilote-pause-silencieuse.md`) : une panne muette de **quatre
jours**, 830 tours `tour : pause` du 21/12 14:29 au 25/12, et pas un message.

Elles sont traitées ensemble parce qu'elles sont **les deux moitiés d'un seul
silence** : D256 est l'état qu'on oublie, D257 la cause qu'on n'a pas vue. Les
séparer ferait deux correctifs qui se croisent dans le même `un_tour`.

## Les quatre critères

### C1 — le silence de la pause est-il vraiment TOTAL ?

**Mesure** : lire la branche de pause de `un_tour`, et surtout **compter dans le
journal réel** les messages émis pendant les 830 tours de pause.

**Réfutation** : si le pilote a émis ne serait-ce qu'un rappel pendant cette
fenêtre, le constat est faux et le lot se réduit à régler une **fréquence**, pas
une absence.

### C2 — quel seuil de disque, et sur quelle mesure ?

C'est le critère qui empêche d'inventer un chiffre. Le dépôt proscrit les
constantes arbitraires.

**Mesure** : l'espace libre actuel, la taille réelle de ce que le pilote écrit
par jour (journaux, dépôts de travail, fichiers temporaires), et de là le délai
que laisse un seuil donné.

**Décision posée d'avance** : le seuil est fixé pour laisser **au moins 24 h**
entre l'avertissement et la saturation, au débit d'écriture mesuré. Un seuil qui
prévient trop tard ne sert à rien ; un seuil qui crie tous les jours est pire,
parce qu'on apprend à l'ignorer — et c'est exactement le défaut de D256.

### C3 — le rappel ne doit pas devenir le bruit qu'il remplace

**Mesure** : la cadence des tours du pilote, et donc le nombre de rappels qu'une
pause d'une semaine produirait.

**Décision posée d'avance** : **un rappel par jour au plus**, et il doit dire
depuis quand la pause dure — un message identique répété ne se distingue pas
d'un doublon, et le fil en porte plus de 150 par jour actif. Si la mesure montre
qu'un rappel quotidien dépasse les autres messages en volume, on espace.

### C4 — un relevé de disque ne doit pas coûter un tour

**Mesure** : la durée de `shutil.disk_usage` sur le volume du pilote, et la
taille de l'historique après un an de relevés à la cadence mesurée.

**Décision posée d'avance** : la mesure entre dans le tour si elle coûte **moins
de 50 ms** et si l'historique d'un an tient **sous 1 Mo**. Au-delà, elle est
reléguée hors du tour et on le dit.

## Ce que ces lots ne feront pas

- **Ils ne lèveront pas la pause.** C'est un état qu'un humain pose et qu'un
  humain seul retire ; le pilote qui se réveillerait tout seul serait un pilote
  dont la pause ne veut plus rien dire.
- **Ils ne supprimeront rien sur le disque.** Avertir n'est pas nettoyer, et un
  pilote qui efface des fichiers sous ses propres pieds est un autre incident.
- **Aucun seuil écrit avant sa mesure** : le chiffre vient du relevé, pas
  l'inverse.
- **D258 n'est pas traitée ici** : l'autopsie l'a mesurée **latente**, jamais
  empruntée, et un chemin jamais pris se corrige après ceux qui l'ont été.
