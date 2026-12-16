# D203-4 : des exercices de paie manquent sans que rien ne le dise

Causes, règles et critères écrits le 2026-12-16, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_exercices_omis`.

## Constat

Sur les 2 653 grilles de paie gelées, 143 ont au moins une ligne payée (un exercice, deux
montants) dont le total n'est pas servi ; quelques-unes sont de faux positifs, un appel de
note collé au total (`VIRT`, `TBN`). Chez `EL`, seul le dernier exercice de chaque
dirigeant sort : cinq lignes sur onze, toutes justes, donc rien ne signale le trou.

| cause | exemples |
|---|---|
| les exercices antérieurs glissent à gauche, la case du nom n'étant pas répétée ; la relecture de D203-2 les lirait, mais ne joue que sur un tableau vide ou faux | `EL`, `SPGI`, `PTC`, `ECL`, `NCLH`, `PINS`, `XPO` |
| une seule ligne mal additionnée **par l'émetteur** fait refuser toutes les autres | `APH`, `AZZ`, `STC` |
| la ligne omise est elle-même celle que l'émetteur additionne mal | `EAF` (1 966 150 imprimé, 1 996 150 additionné), `HWM`, `AFG`, `TSCO` |
| « FiscalYear » en un mot, ou « Year » suivi de retours à la ligne | `CAKE`, `WTFC` |

## Règles

- **R1** : la relecture de D203-2 joue aussi quand une ligne payée du tableau lu (celui qui
  porte un total servi) n'est pas servie.
- **R2** : chaque ligne ajoutée est prouvée **seule**. Soit elle tombe sur son total. Soit
  elle est servie telle que publiée, si elle remplit exactement les mêmes cases qu'une ligne
  qui tombe sur le sien **et** si chaque montant publié sur la ligne est servi. Une colonne
  non lue (`CERT`) ou un montant mal écrit (« 1,575.000 », `NEE`) la fait écarter.
- **R3** : une personne absente jusque-là n'entre que si son nom en est un (deux mots, aucun
  mot de fonction), règle de D203-2.
- **R4** : « FiscalYear » et un « Year » à retours de ligne situent la colonne de l'exercice.
- **Garde** inchangée : aucun montant ni aucune ligne déjà servis ne change, sinon rien.

## Critères (fixés avant lecture)

Panel neuf : la moitié (`[::2]`) des titres gelés sans tableau de dirigeants et un huitième
(`[::8]`) des 5 000 premiers rangs de la SEC, jamais lus par D201, D203 ni D203-2.

- **C0** : `EL`, `SPGI`, `PTC`, `ECL`, `NCLH`, `PINS`, `HWM` servent tous leurs exercices.
- **C1** : aucun montant ni aucune ligne déjà servis ne change ; administrateurs identiques.
- **C2** : chaque ligne ajoutée porte les montants publiés sur sa ligne, sous le bon
  intitulé et au bon nom ; celles hors de leur total relues à la main.
- **C3** : le total du dirigeant principal est celui balisé dans `pay_vs_performance`, quand
  il l'est.
- **C4** : moins de 3 s de plus sur les circulaires les plus lentes (plafond de 18 s).
- **Refus** : un montant sous un autre intitulé, une paie donnée à un autre. Aucune règle
  retouchée après lecture sans un panel de plus.
