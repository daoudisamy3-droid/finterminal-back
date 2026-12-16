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

## Résultats (`scripts/measure_exercices_omis.py`, 2026-12-16)

| | grilles gelées | 24 titres vus, en direct | panel neuf |
|---|---|---|---|
| lus | 2 653 | 24 | 275 (150 titres n'en déposent pas) |
| dirigeants servis | — | 24 | 110 |
| titres qui gagnent des lignes | 82 | 22 | 3 (`JCI`, `HUN`, `NBR`) |
| lignes gagnées | 258, dont 71 hors de leur total chez l'émetteur | | 3, toutes hors de leur total |
| montants déjà servis qui changent | 0 | 0 | 0 |

- **C0 MANQUÉ** pour `HWM` : six témoins sur sept (`EL` 11 lignes, `SPGI` 14, `PTC` 13, `ECL`
  12, `NCLH` 16, `PINS` 14). `HWM` gagne sur sa grille, pas sur sa page : son tableau est loin
  de son titre, et D188 refuse alors tout tableau dont une ligne ne tombe pas juste. `AZZ`
  de même : 5 lignes servies sur 14. Règle non retouchée : D203-5.
- **C1 tenu** : ni montant, ni ligne, ni administrateur ne change.
- **C2 tenu** : les trois lignes neuves relues sur la page (`JCI` Brandt 2023, `HUN`
  Huntsman 2025, `NBR` Petrello 2024), et à l'œil `KR`, `HWM`, `MAIA`, `PPTA`, `NYC`, `OEC`.
- **C3** : retrouvé partout où il est balisé, sauf `HUN` : la page imprime 14 666 623, ses
  cases font 14 664 623, et c'est ce second montant qui est balisé. La page est servie.
- **C4 tenu** : au plus 2,1 s de plus (`BE`), hors réseau. `CITR` prend 15,8 s, et 15,6 s avant.
- `EOG`, `CRWD`, `TMDX`, `TTAN`, `ARDX`, `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`, `KEX` identiques.
- **Limite** : la forme d'`EL` (tous les exercices antérieurs perdus) n'apparaît pas dans le
  panel neuf. Sa preuve vient des grilles qui ont servi à écrire la règle.

## Restent (D203-5)

61 des 143 grilles ne changent pas, dont au moins quatre faux positifs (`VIRT`, `TBN`,
`OUT`, `FTAI`). Les autres : tableau loin de son titre (`HWM`, `AZZ`), colonne non lue
(`CERT` ; « Options ($) » chez `FSLY`), montant mal écrit par l'émetteur (`CSBB`
« 399.278 », `EFX` « 2,062.694 »), même exercice deux fois (`LFCR`, période de transition).
Rien ne signale encore ces lignes manquantes à l'écran.
