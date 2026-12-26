# D293 — le moteur jeté sous la session qui le tient

## Une honnêteté d'abord : le protocole est ÉCRIT APRÈS la mesure, et c'est une entorse

La règle du dépôt est que le protocole part **avant** la lecture. Ici il ne l'a
pas fait, et la raison vaut d'être dite plutôt que maquillée : la mesure est née
d'un **contrôle de trois constats** notés mais jamais inscrits dans la file, et
la cause s'est trouvée en six commandes. Réécrire un protocole d'avance après
coup serait une mise en scène.

Ce qui est préservé, en revanche, c'est la **réfutabilité** : les quatre critères
ci-dessous sont écrits avant le correctif, et le constat de départ est **cité tel
qu'il était noté**, avec ce qu'il avait de faux.

## Le constat tel qu'il était noté — et il était FAUX

> « `tests/test_isin_ticker.py` ne passe qu'en compagnie (13 échecs seul,
> dépendant de l'ordre). »

Deux affirmations, **toutes les deux fausses** :

1. **Il ne passe pas en compagnie non plus.** Lancé avec `test_agenda.py` :
   13 échecs. Avec `test_universe_endpoints.py` : 13 échecs.
2. **L'ordre n'y est pour rien.** Un seul test, désigné par son identifiant,
   échoue aussi.

Ce qui est vrai : **la CI, elle, le voit passer.**

## Les critères, posés avant le correctif

- **C1 — la cause est nommée, pas devinée.** On doit pouvoir dire quelle ligne
  ferme quoi, et dans quel ordre. Une explication par « la version » sans le
  mécanisme ne compte pas.
- **C2 — l'étendue est mesurée, pas supposée.** Combien de fichiers portent le
  même motif ? Si la réponse est « beaucoup », le correctif change de nature.
- **C3 — le correctif tient sur LES DEUX versions.** Il doit passer sous celle du
  poste et sous celle de la CI ; un correctif qui échange un échec contre
  l'autre n'en est pas un.
- **C4 — la garde survit au lot.** Un correctif ponctuel sur un fichier laisse le
  motif réapparaître dans le suivant. Il faut un test qui refuse le motif,
  partout, ou dire pourquoi il n'est pas possible.
