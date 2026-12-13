# R82-2 — les entrées en récession, par industrie (Phase 0)

Sonde : `python -m scripts.measure_recessions_industries` (`--fetch` relit les
sources ; sans option, réimprime le gel `recessions-par-industrie-gel.json`).

Question : quand les États-Unis sont entrés en récession, une industrie s'est-elle
écartée du marché au-delà de ce que le hasard produit ?

**Ce n'est pas une réaction.** Le NBER date le sommet après coup : personne ne
connaissait la date le mois même. L'étude décrit un passé daté rétrospectivement.

## Méthode candidate

- Industries de Kenneth French, rendements mensuels pondérés par la
  capitalisation, en 12 et en 48 industries ; marché : `Mkt-RF + RF` du fichier de
  facteurs de la même bibliothèque. Même univers des deux côtés (CRSP).
- Récessions : série `USREC` de FRED. **Mois 0** = premier mois à 1 (le mois qui
  suit le sommet) ; la récession finit au dernier mois à 1.
- Modèle de marché estimé sur 60 mois finissant au mois **-7** : le marché baisse
  souvent avant la date, l'estimation s'arrête donc six mois plus tôt.
- Trois fenêtres, cumul = somme des rendements anormaux : **autour** (-1, +1),
  **six mois** (0, +5), **récession entière** (du mois 0 à son dernier mois).

## Critères, posés le 2026-12-13 AVANT toute lecture des rendements

- **R1 — effectif.** Chacune des 12 industries porte au moins 12 entrées. En 48, on
  compte celles qui en portent au moins quatre, et les trous.
- **R2 — le modèle apporte-t-il quelque chose ?** Écart-type du cumul sur les mois
  ordinaires, modèle de marché contre marché retranché tel quel (b = 1). Le modèle
  est gardé si sa médiane sur les 12 industries n'est pas plus grande.
- **R3 — contamination.** Écart-type résiduel avec et sans les mois de récession
  tombés dans l'estimation. Retirés si la médiane baisse de plus de 5 %.
- **R4 — fausse alerte en mensuel.** Dates ordinaires (hors récession, et hors des
  six mois qui la précèdent), 2 000 tirages, graine 82, test de Student sur la
  dispersion entre événements, seuil 5 %. Nombre minimal : le plus petit de 4, 8,
  12 où le taux est d'au plus 7 % sur le panel et 10 % sur la pire industrie, et le
  reste au-delà. Aucun ne passe : aucune moyenne n'est servie.
- **R5 — y a-t-il autre chose que du hasard ?** Douze industries et trois fenêtres
  font 36 tests : on en attend 1,8 de « significatifs » pour rien. On compte, par
  fenêtre, les industries au-delà du seuil de 5 %, et on compare ce compte à celui
  de 2 000 jeux de dates ordinaires tirées ensemble pour toutes les industries (ce
  qui garde leurs corrélations, et les mêmes durées de récession). Tenu si une
  fenêtre au moins tombe sous **1,7 %** (5 % partagés entre trois fenêtres).
- **R6 — un seul épisode fait-il la moyenne ?** Pour chaque industrie au-delà du
  seuil, la moyenne est recalculée en retirant chaque récession une à une. Celle
  qui repasse sous le seuil est nommée.
- **R7 — le retard du NBER.** Mois écoulés entre le sommet et son annonce, lus sur
  la page du NBER, pour les récessions annoncées. Illisible : écrit comme tel,
  jamais rempli de mémoire.

**Décision fixée d'avance.** R1, R4 et R5 tenus : une route suit. R5 manqué : on
ne sert rien, et la feuille P19-2 se clôt sur quatre types sur cinq.
