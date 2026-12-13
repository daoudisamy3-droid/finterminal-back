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

## Mesures du 2026-12-13 (21:31 UTC, depuis le poste)

Rendements jusqu'à 2026-10 (base CRSP 202610), 713 mois ordinaires. Unités : points
de pourcentage, **somme** des écarts mensuels, pas un rendement composé.

- **R1 tenu.** Les 12 industries portent 14 entrées, de 1937-06 à 2020-03. En 48,
  toutes en portent au moins six ; `Soda`, `FabPr`, `Guns`, `Gold` huit, `Hlth` six,
  `Rubbr` douze.
- **R2 : le modèle de marché est écarté**, de peu. Écart-type médian du cumul :
  4,705 contre 4,690 (autour), 7,154 contre 7,113 (six mois), 10,439 contre 9,847
  (entière). On retranche donc le marché tel quel, plus simple à lire aussi.
- **R3 : 0,967.** Les mois de récession restent dans l'estimation (sans effet sur la
  variante retenue, qui n'estime rien).
- **R4 tenu dès quatre entrées** : 6,2 % au pire dans les six cas.
- **R5 tenu sur deux fenêtres** pour la variante retenue :

| fenêtre | au-delà du seuil | attendu par hasard | autant ou plus par hasard | même calcul, modèle de marché |
|---|---|---|---|---|
| autour (-1, +1) | 2 sur 12 | 0,66 | 16,1 % | 0 sur 12, 100 % |
| six mois (0, +5) | 5 sur 12 | 0,77 | **0,6 %** | 3 sur 12, 4,0 % |
| récession entière | 5 sur 12 | 0,88 | **0,6 %** | 3 sur 12, 6,3 % |

- **R6, récession entière, marché retranché** : santé +8,55 ± 2,54 (11 fois sur 14
  du même côté), commerce +8,23 ± 2,87 (12), consommation courante +7,20 ± 2,62
  (12), industrie lourde (`Manuf`) -3,94 ± 1,37 (11). Aucune récession ne fait à elle
  seule ces quatre moyennes. `Other` (-5,85 ± 2,40) repasse sous le seuil dès qu'on
  en retire une parmi six ; sur six mois, la consommation courante fait de même.
- **R7 non mesuré** : `nber.org` refuse la lecture automatique (403, deux pages). Le
  retard de l'annonce n'est pas chiffré ici.

## Ce qu'il faut lire avec prudence

1. **Une partie de l'écart n'est que de la prudence.** Avec le modèle de marché, qui
   retire la sensibilité propre de chaque industrie, R5 **manque** sur les trois
   fenêtres. La règle posée d'avance retient l'autre variante, pour un avantage
   petit. Les deux chiffres se servent donc côte à côte.
2. **L'ordre de lecture est écrit** : la première passe de la sonde jugeait R4 à R6
   sur le modèle de marché ; corrigée après lecture, parce que R2 l'écartait. Les
   critères n'ont pas bougé.
3. **Une récession n'est pas un krach** : le marché a monté sur 9 des 14, et nettement
   baissé sur deux (2008-01, -35,8 ; 1937-06, -18,9).
4. La moyenne cache des contre-exemples : en 1953-08, consommation courante -16,3 et
   commerce -10,3.

Contrôle : moyennes et erreurs-types de la récession entière recalculées à part, par
un autre lecteur des mêmes archives, **identiques au centième sur les 12 industries**.

## Ce que R82-3 code

Une route et un outil MCP, 12 industries, fenêtres « six mois » et « entière » ; la
fenêtre « autour » n'est pas servie (16,1 %). Par industrie : moyenne, erreur-type,
nombre du même côté, une ligne par récession, et le même cumul au modèle de marché.
Servis avec : source et copyright de French, millésime CRSP, dernière observation,
part du hasard de R5, durée de chaque récession. Dit en toutes lettres : date fixée
après coup par le NBER, somme et non rendement composé, ni prévision ni verdict.
