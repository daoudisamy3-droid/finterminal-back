# D203 : des tableaux de paie restent vides, PepsiCo d'abord

Causes, règles et critères écrits le 2026-12-16, **avant** la retouche et avant de lire
le panel neuf. Rejouer : `python -m scripts.measure_tableaux_vides`.

## Constat

`ticker_governance("PEP")` sert `executive_compensation.rows: []` (relu au MCP le
2026-12-16 vers 04:35 UTC). Les 27 circulaires de D203 ont été relues à la SEC avec la
chaîne de l'application : toutes rendent encore zéro ligne. Trois causes, sept titres :

| cause | titres |
|---|---|
| l'intéressement est publié en deux sous-totaux coiffés d'un « Total for … Payouts » : seul le premier sous-total était lu | `PEP` |
| la colonne de l'année ou celle du nom n'a pas d'intitulé, ou s'appelle « Fiscal » | `KEX`, `PBH`, `SRI`, `GPN` |
| le titre n'est pas reconnu : « Summary Executive Compensation Table », ou une phrase « The following summary compensation table sets forth … » | `RPAY`, `PATK` |

## Règles

Elles ne jouent qu'en **dernier**, quand toutes les lectures précédentes ne rendent
**aucune** ligne.

- **R1** : sous un même intitulé, des colonnes « Subtotal … » suivies d'un « Total for … »
  sont une seule colonne, celle du total publié. Rien n'est additionné.
- **R2** : une colonne sans intitulé (ou « Fiscal ») où la première ligne payée écrit son
  exercice est celle de l'année ; celle qui porte alors le premier texte est celle du nom.
- **R3** : les deux formes de titre ci-dessus désignent le tableau qui les suit.

Le contrôle de D191 reste entier : chaque ligne payée retombe sur son total publié, aucune
ligne payée ne manque. S'y ajoute : chaque nom a deux mots au moins et n'est pas un poste.

## Critères (fixés avant lecture)

Sans et avec les règles, sur les 27 titres, puis sur un **panel neuf** : les titres `[2::5]`
et `[3::5]` de la liste de D201 (aucun tableau de dirigeants trouvé), jamais lus.

- **C0** : les sept titres sont servis, chaque ligne payée sur son total.
- **C1** : aucun titre déjà servi ne change, ni dirigeants ni administrateurs.
- **C2** : chaque tableau gagné est relu contre sa grille : c'est le tableau de paie, chaque
  montant est sous son intitulé, chaque nom est une personne et porte sa paie.
- **C3** : le total du dirigeant principal est celui que l'émetteur balise dans
  `pay_vs_performance`, quand il le balise.
- **C4** : la lecture la plus lente ajoute moins de 3 s (plafond de 18 s de la route).
- **Refus** : un montant mal rangé, une paie donnée à un autre, ou un tableau qui n'est pas
  celui de la paie. Aucune règle n'est retouchée après lecture du panel neuf sans un panel
  de plus.
