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

## Mesures du 2026-12-13 (19:31 UTC, depuis le poste)

Dix titres sur douze portent les calculs de C1 à C5 : TTAN (2024-12) et NAVN
(2025-10) sont cotés depuis trop peu.

- **C1 : 120 séances.** Écart-type médian du cumul (-1, +1) : 3,563 % à 120,
  3,511 % à 250 et à 378, soit 1,5 % d'écart. La fenêtre courte laisse aussi plus
  d'événements aux titres récents.
- **C2 manqué, tranché par la médiane comme écrit.** Le modèle de marché n'est le
  meilleur que sur **5 titres sur 10** ; sur les cinq autres, retrancher l'indice
  tel quel fait aussi bien ou mieux, de 0,10 point au plus. Médianes : modèle de
  marché 3,511 %, indice retranché 3,639 %, moyenne constante 4,121 %. Modèle de
  marché gardé, pour un avantage petit.
- **C3 : exclure les résultats passés.** Sans eux, l'écart-type résiduel tombe à
  0,926 fois sa valeur en médiane (0,843 sur TMDX). Mesuré sur 250 séances.
- **C4 tenu : 10 titres sur 10.** Jour 0 contre la veille et le lendemain :
  TMDX 14,97 % (2,39 et 4,31), EOG 3,03 % (1,61 et 2,22). L'heure publiée par
  Yahoo et la règle de 16 h suffisent.
- **C5 : quatre événements.** Fausse alerte à 4 événements : 4,0 % sur le panel,
  4,4 % au pire ; à 40 : 4,9 % et 5,6 %. Contrôle **ajouté après lecture**, sur les
  résultats eux-mêmes, plus dispersés que les jours ordinaires : 5,1 % et 7,0 % au
  pire. Quatre suffisent pour que le test ne mente pas, pas pour qu'il voie un
  petit effet : l'erreur-type est servie à côté de la moyenne.
- **C6 : quatre types sur cinq.** Titres ayant au moins quatre événements :
  résultats 11 sur 12, détachements 4 sur 4, Fed 12 sur 12 (la page ne remonte
  qu'à 2021), dépôts SEC 9 sur 11. **Récessions refusées par titre** : un seul des
  douze (KEX) en porte quatre. À essayer sur les industries de French, où 14
  entrées en récession suivent 1931-07.
- **C7 : dépôts SEC confondus à 12,4 %** (43 sur 347) avec un résultat : marqués,
  et la moyenne est servie aussi sans eux. Détachements : 0 sur 167.

À ne pas perdre à l'écran : **l'ampleur bouge, pas le sens.** Au jour des
résultats la variance vaut 3,8 à 37 fois l'ordinaire, mais le cumul moyen n'est à
deux erreurs-types de zéro sur aucun des dix titres (TMDX +4,42 % ± 4,04). L'ampleur
moyenne se sert donc à côté de la moyenne signée. Un jour de Fed ou de détachement,
la médiane reste sous 0,6 fois l'ordinaire, pour 0,45 attendu d'un jour quelconque :
rien de net sur un titre seul.

## Ce que R82-1 code

Fenêtre de 120 séances finissant à -11, résultats passés exclus et comptés, modèle
de marché, rendement total du titre contre l'indice de `MARKET_INDEX_RULE`, fenêtre
(-1, +1). Servis avec le résultat : indice, fenêtre, séances retenues et exclues,
bêta, erreur-type. Moyenne à partir de quatre événements, sinon `null` et sa raison.
Types : résultats, détachements, Fed, dépôts SEC.

## Limites

- Le panel est fait de titres suivis aujourd'hui : il juge la méthode, pas un effet.
- C5 tire ses dates indépendantes ; des fenêtres qui se chevauchent (dépôts
  rapprochés) ne le sont pas.
- L'index SEC ne rend que ses dépôts récents (1 000 environ) : un gros déposant
  n'a pas toute la période.
