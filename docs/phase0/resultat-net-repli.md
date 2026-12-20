# D226-2 — le résultat net lu en repli sur `NetIncomeLossAvailableToCommonStockholdersBasic`

Mesure rejouable : `python -m scripts.measure_resultat_net_repli mesures/companyfacts.zip`
(bulk SEC `companyfacts.zip` du 23/11/2026, 20 609 déposants, aucun réseau).
Résultat complet : `resultat-net-repli.json`.

| | déposants |
|---|---|
| balise de repli qui va plus loin que `NetIncomeLoss` / `ProfitLoss` (absentes, ou en retard d'au moins un an) | **143** sur 20 609 |
| dont clôture annuelle depuis le 01/06/2025 (encore vivants) | **4** : Booking (dernière lecture actuelle 2015), Trupanion (2014), Wisconsin Electric (2018), Excelerate Energy (aucune) |
| dont dividendes préférentiels déclarés la même année | **1** (Wisconsin Electric) |

Choix : la balise vient **en dernier rang** de la chaîne US (`xbrl_facts.CONCEPTS["net_income"]`),
après `NetIncomeLoss` et `ProfitLoss`. Elle ne remplace jamais une année que ces deux
couvrent. Elle est NETTE des dividendes préférentiels : `tag_used` la nomme sur chaque
ligne qu'elle fournit, et la source le dit.

Vérifié sur les vrais dépôts de Booking : 2025 = 5 404 M$, 2024 = 5 882 M$,
2023 = 4 289 M$, 2022 = 3 058 M$, tous sous la balise de repli (avant : série arrêtée en 2015).

Ce que ça ne fait pas : le filtre d'actions et les ratios déjà calculés ne bougent qu'à
leur prochaine relance (voir D227).
