# D220-5 — l'unité imprimée en tête de colonne, contre l'échelle balisée

Sonde : `python -m scripts.measure_unite_en_tete` (dernières circulaires), puis
`--panel neuf` (circulaires de 2025) ; `--fetch` relit la SEC.

## 1. Ce qui est relevé

Visteon imprime « Adjusted EBITDA ($ Millions) » et 492, et balise 492 $. D220-3 et D220-4
ne peuvent rien en dire : sous 1 000, un nombre peut être un cours, et la série entière est à
la même échelle. La circulaire, elle, dit l'unité au-dessus du nombre.

Population : sur 1 201 sociétés, les 528 dont une mesure encore servie est sous 100 millions
et que rien ne montre juste. Les 528 ont été lues ; **133 disent l'unité** dans l'en-tête
de la colonne. Chez 125, la balise est d'accord. Chez 8, non : Kelly Services, LSB Industries,
RadNet, Credit Acceptance, Visteon, IBEX, Ardent Health, et Alto Ingredients, déjà retirée par
D220-4.

## 2. Règle, écrite sur ces 528 circulaires

Un montant de la mesure choisie est retiré si :

1. les cases au-dessus de lui, dans sa colonne, annoncent une unité et une seule (milliers,
   millions, milliards) ;
2. elles ne parlent ni d'un montant par action, ni d'un pourcentage, d'un ratio, d'une marge,
   d'un rendement : « in millions, except per share » coiffe souvent tout le tableau ;
3. l'échelle balisée n'est pas celle de cette unité ;
4. le nombre imprimé n'est pas rond au millier : « 62,000,000 » est déjà en dollars.

Rien n'est recalculé. Aucune lecture de plus : la page est déjà en mémoire.

## 3. Critères, écrits avant d'ouvrir le panel neuf

Panel neuf : la circulaire déposée en **2025** par chacune des 1 201 sociétés, si ce n'est pas
la dernière et si elle balise une mesure entre 20 et 100 millions (au-dessous, presque tout est
montant par action ou pourcentage ; au-dessus, l'échelle balisée est là). Documents jamais
lus ; ce ne sont pas des sociétés nouvelles.

- **C1** — aucun montant égal à celui d'un rapport annuel du même exercice n'est retiré.
- **C2** — chaque société touchée est relue, en-tête et montant. **Aucune** erreur ; sinon la
  règle change et un autre panel est ouvert.
- **C3** — chaque montant gardé alors que l'unité dite et la balise diffèrent est nommé et relu.
- **C4** — au moins trois sociétés touchées hors des huit du §1 ; sinon la preuve est dite mince.
- **C5** — sur les 528 dernières circulaires, par la fonction servie, les mêmes huit sociétés.

## 4. Résultat (lecture du 2026-12-19, commit du protocole poussé avant)

| | dernières (servies) | 2025 |
|---|---|---|
| circulaires lues | 528 | 344 (sur 1 170, 826 sans mesure dans la fourchette) |
| disent l'unité dans l'en-tête | 133 | 203 |
| **sociétés touchées** | **8** | **22** |
| erreurs | 0 | 0 |
| unité dite, autre échelle, gardées | 0 | 0 |

- **C1** tient : aucun montant retiré n'est celui d'un rapport annuel.
- **C2** tient. Les 22 relues, en-tête et montants. Chez neuf, le rapport annuel publie le même
  montant une fois ramené, sur tous les exercices : MongoDB (2 006 443 pour 2 006 443 000),
  Elastic, AeroVironment, NRC Health, Planet Labs, Vital Farms, PROCEPT, Old Dominion, Ulta. Les
  treize autres publient surtout un résultat ajusté ; ramené, il pèse de 1 % à 168 % du plus gros
  montant du rapport annuel, ce qui est plausible sans le prouver : seule l'unité imprimée tranche.
- **C3** : aucun cas.
- **C4** tient : seize sociétés hors des huit du §1, dont Old Dominion, Ulta, MarketAxess,
  Fidelity National Information, Green Plains. Toutes sont trop petites : N-able imprime des
  millions et balise des milliers, Nutanix balise un seul exercice un million de fois trop petit.
  Une échelle trop grande serait retirée aussi, mais aucun cas n'a été vu.
- **C5** tient : les mêmes huit. Par la vraie route : `VC` et `RDNT` à `null`, `EOG` inchangée.

## 5. Ce qui est servi

`company_selected_measure_value` sort à `null`, nommé par `scale_errors`, sans recalcul. Le
champ n'est affiché nulle part à l'écran. Gain sur les circulaires servies : sept sociétés.

## 6. Ce que ça ne fait pas

- Une unité dite ailleurs que dans la colonne (note de bas de tableau, phrase d'avant) : `DNOW`
  (209). WESCO balise 1 496 000 pour 1,5 milliard, sous un en-tête qui ne dit que « ($) ».
- **Encore servis faux** : Covenant Logistics 2023 (2 080 pour un bénéfice par action de 2,08),
  Capital Southwest 2022 (15,7 parmi des 0,15), Clarus (61 503, en milliers). Hertz et Chimera ont
  corrigé d'eux-mêmes dans leur dernière circulaire.
- Les 673 sociétés dont la mesure est prouvée, ou dépasse 100 millions sur tous ses exercices,
  n'ont pas été relues ; la règle s'y applique quand même.

Laissés sans suite : des cas isolés, sur un champ que rien n'affiche.
