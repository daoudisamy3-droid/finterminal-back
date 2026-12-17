# D208-3 : une colonne de paie laissée vide alors que son intitulé est explicite (Enterprise Products)

Causes, règles et critères écrits le 2026-12-17, **avant** de lire les panels neufs.
Rejouer : `python -m scripts.measure_intitules_explicites`.

## Constat

Relu au MCP le 2026-12-17 : `ticker_governance("EPD")` sert 14 lignes **sans salaire ni attributions**, et
`rows_not_read` vaut `0`, puisque les lignes sont là. Le tableau publie « CashSalary » (987 500 pour Teague
en 2021) et « Equity-Based Awards » (5 197 500) ; la seconde n'est servie que si la ligne tombe juste, ce
que le salaire manquant empêche.

Compté sur les grilles gelées : la colonne oubliée porte exactement le montant qui manque à la ligne.

| Titre | Intitulé publié | Donnée |
|---|---|---|
| `EPD` | Cash Salary | salaire |
| `LMND`, `ASTC` | Options | options |
| `TOMZ` | Option / Warrant Awards | options |
| `ORMP` | RSUs and PSUs Awards | actions |
| `KRP` | Long-Term Restricted Units | actions |
| `CSR` | LTIP Share Awards ; STIP Incentive Cash Compensation | actions ; intéressement (« based on the period performance ») |
| `LCNB` | Non-Qualified Deferred Compensation Earnings | retraite |
| `NRXS` | Benefits (santé, dentaire, prévoyance, dit la note) | autres |
| `ORN`, `ALG` | Bonuses, Bonus Payments | prime |

## Règles

- **R1** : l'intitulé ENTIER, notes et « ($) » ôtés, est l'un de ceux-là. « Options (#) » est un nombre.
- **R2** : ne joue que si une ligne servie est SOUS son total, et si aucune autre colonne du tableau ne porte
  déjà cette donnée : un montant servi ne change jamais, seule une case vide se remplit.
- **R3** : chaque ligne complétée tombe sur son total, ou n'en est séparée que par UN montant imprimé dans une
  colonne qu'on ne range pas (`EPD`, attributions). Une ligne sur quatre au plus peut rester à côté d'un total
  mal additionné, si elle s'en rapproche (règle de D203-8).
- **R4** : administrateurs, « Value of Equity-Based Awards » (`EPD`) rejoint `equity_awards`.

**Laissés vides, exprès** : `PRK` (« Annual Incentive Compensation » : prime ou intéressement, l'émetteur ne le
dit pas), `KLC` (« Bonus Awards » : numéraire ou actions), « Awards » seul (`GRML`, `FEMY`), et quatre titres où il
faudrait changer un montant servi (`IMUX`, `OIS`, `QURE`, `CPTP`).

## Critères (fixés avant lecture)

Deux panels neufs, sans titre gelé ni relu par un lot de paie : `neuf`, le tirage de D203-7 (60 au plus) ;
`cible`, 60 circulaires que la recherche plein texte de la SEC rend pour « Cash Salary », « RSUs and PSUs »,
« Option/Warrant Awards » ou « Non-Qualified Deferred Compensation Earnings ».

- **C0** : en direct, `EPD` sert 14 salaires et 14 attributions, et ses six administrateurs les leurs.
- **C1** : sur le gel, aucun montant servi ne change, aucune ligne ne disparaît.
- **C2** : chaque société changée du gel est relue à la main.
- **C3** : sur les panels, aucun montant servi ne change ; chaque changement est relu.
- **C4** : le nombre de gains des panels est dit, même nul.
- **C5** : le lot n'ajoute pas plus d'une seconde à la lecture d'un titre.
- **Refus** : un seul montant servi sous un mauvais intitulé. Aucune règle retouchée après lecture sans un
  panel de plus.

## Résultats

| Critère | Mesure | Verdict |
|---|---|---|
| C0 | en direct, `EPD` : 14 salaires, 14 attributions, six administrateurs à 90 000 $ | tenu |
| C1 | 2 653 tableaux de dirigeants gelés : aucun montant servi changé, aucune ligne perdue | tenu |
| C2 | 12 sociétés complétées (82 lignes), `EPSN` servie (0 → 9 lignes), relues | tenu |
| C3 | 48 circulaires neuves lues, 20 servies : aucun montant changé | tenu |
| C4 | **aucun gain** sur les panels | dit |
| C5 | `EPD` +1,3 à 2,1 s (3,7 s au plus) ; `LMND` et `BE` dans le bruit | **manqué** |

Complétées : `ALG`, `ASTC`, `CSR`, `EPD`, `KRP`, `LCNB`, `LMND`, `NRXS`, `ORMP`, `ORN`, `POCI`, `TOMZ`.

Administrateurs, 2 471 tableaux gelés : deux changent, `BC` (9 attributions) et `AHRT` (8), vides avant.
Chacune tombe sur son total, relue en direct ; aucune autre case ne bouge. Effet non prévu par R4 : le mot
« fees », ajouté pour reconnaître l'en-tête d'`EPD`, reconnaît aussi les leurs.

## Limites

- Les panels prouvent l'absence de régression, **pas un gain** hors du gel : les intitulés sont rares.
- C5 : le surcoût ne touche que les titres complétés ; le plafond de la route est à 18 s.
- Restent à côté de leur total : `POCI` (colonne d'actions non lue), `ORMP` (Kidron 2025, 200 $) et `LCNB`
  (Ruppert 2023, 3 $), que l'émetteur additionne mal.
- Laissés vides : voir plus haut, plus `WOR` et `ALLO` (D208-4).
- Vu en relisant, antérieur au lot : `JBHT` sert des jetons payés en actions comme du numéraire (D208-5).
