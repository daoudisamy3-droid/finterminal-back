# R82-0 — études d'événements : quelle méthode tient (Phase 0)

Sonde : `python -m scripts.measure_etudes_evenements` (`--fetch` relit les
sources ; sans option, rejoue le gel `etudes-evenements-gel.json`).

Une étude d'événements mesure ce qu'un titre a fait autour d'une date, une fois
retiré ce que l'indice explique. Elle décrit le passé ; elle ne prévoit rien.

## Méthode candidate

Modèle de marché (MacKinlay 1997) : `R_titre = a + b x R_indice`, ajusté sur une
fenêtre d'estimation qui finit **11 séances avant** l'événement. Rendement
anormal = rendement observé moins rendement prédit ; cumulé = leur somme sur la
fenêtre d'événement. Titre en rendement total, indice en prix (celui de
`MARKET_INDEX_RULE`), séances communes seulement.

**Jour 0** = la première séance dont la clôture suit l'instant publié : après
16 h à la place, la séance suivante. Une date sans heure garde son jour.

Panel : EOG, TMDX, TTAN, ADBE, BSX, PODD, NAVN, RS, MPWR, KEX, ARDX, AIXA.DE
(titres détenus ou suivis nommés dans la file), clôtures depuis 2014.

## Critères, posés le 2026-12-13 AVANT toute lecture

- **C1 — longueur de la fenêtre d'estimation.** 120, 250 ou 378 séances. Écart-
  type du cumul (-1, +1) sur toutes les dates ordinaires (hors résultats à cinq
  séances près), prédit hors échantillon. Retenue : la plus courte dont l'écart-
  type médian du panel est à moins de 2 % du meilleur.
- **C2 — le modèle apporte-t-il quelque chose ?** Même écart-type pour le modèle
  de marché, la moyenne constante, et l'indice retranché tel quel (b = 1). Le
  modèle de marché est gardé s'il a le plus petit écart-type sur au moins huit
  titres sur douze ; sinon l'écart est écrit et on tranche par la médiane.
- **C3 — contamination.** Écart-type résiduel d'estimation avec et sans les
  séances (-1, +1) des résultats antérieurs. Si les retirer le baisse de plus de
  5 % en médiane, elles sont exclues de l'estimation et leur nombre est servi.
- **C4 — le jour 0 est-il le bon ?** Sur les résultats, l'ampleur moyenne du
  rendement anormal doit être la plus forte au jour 0 parmi (-1, 0, +1), sur au
  moins 90 % des titres ayant huit événements. Sinon la règle d'heure est fausse
  ou l'heure publiée l'est, et seul le cumul (-1, +1) peut être servi.
- **C5 — combien d'événements pour une moyenne.** Dates ordinaires tirées au
  hasard (2 000 tirages par titre, graine 82), moyenne du cumul (-1, +1) testée
  par Student sur la dispersion ENTRE événements, seuil 5 %. Nombre minimal : le
  plus petit de 4, 8, 12, 20, 40 où le taux de fausse alerte est d'au plus 7 %
  sur le panel et 10 % sur le pire titre, et le reste au-delà. En dessous, les
  événements sont servis un par un, sans moyenne.
- **C6 — les cinq types.** Résultats, détachements, réunions de la Fed, dépôts
  SEC (rubriques de `ITEM_TO_TYPE`), récessions NBER. Un type est servable en
  quotidien si la moitié des titres qu'il concerne a au moins le nombre minimal
  de C5. Les récessions sont datées au MOIS : jamais en quotidien ; en mensuel
  (60 mois d'estimation), même règle de nombre.
- **C7 — événements confondus.** Part des dépôts SEC et des détachements à une
  séance ou moins d'un résultat. Au-dessus de 10 % pour un type, chaque événement
  confondu est marqué et la moyenne est servie AUSSI sans eux.
