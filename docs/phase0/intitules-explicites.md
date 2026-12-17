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
