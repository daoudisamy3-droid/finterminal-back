# D203-5 : des lignes de paie publiées ne sont pas servies, et rien ne le dit

Causes, règles et critères écrits le 2026-12-17, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_exercices_non_lus`.

## Constat

`ticker_governance("HWM")` relu au MCP le 2026-12-17 : quinze lignes, Neil Marchuk en 2025 et
2023 mais pas en 2024, sans aucun signal. `AZZ` en sert 5 sur 14. Leur tableau est loin de
son titre, et D188 refuse alors tout tableau dont UNE ligne ne tombe pas sur son total ;
Howmet imprime 4 459 105 sous des cases qui font 8 556 108.

Sur les 2 653 grilles de paie gelées, 41 servent une partie de leurs lignes (`ABT` 6 sur 16,
`EMN` 6 sur 14, `PJT` 4 sur 12) et 29 n'en servent aucune. Les causes sont trop diverses pour
une règle : colonne non lue (`CERT`, `THRY`, `BB`), montant mal écrit par l'émetteur
(`EFX` « 2,062.694 »), même exercice deux fois (`LFCR`).

## Règles

- **R1** : quand un tableau lointain sert déjà des lignes, la relecture de D203-4 lève le refus
  en bloc de D188 ; chaque ligne ajoutée reste prouvée seule (règle de D203-4, inchangée).
- **R2** : `executive_compensation.rows_not_read` compte les lignes payées (un exercice, deux
  montants) du tableau dont l'exercice et le total ne sont pas servis. `0` : tout est servi ;
  `null` : aucun tableau reconnu, on ne sait pas. Le compte n'ajoute ni ne retire aucune ligne.

## Critères (fixés avant lecture)

Panel neuf : même tirage que D203-4 (`measure_exercices_omis.panels`), moins les circulaires
lues par D203-4, D203-3 et D216.

- **C0** : `HWM` sert 16 lignes, `AZZ` 14, et leur compte vaut 0.
- **C1** : aucun montant ni aucune ligne déjà servis ne change ; administrateurs identiques.
- **C2** : chaque ligne ajoutée porte les montants publiés, sous le bon intitulé.
- **C3** : sur le panel neuf, chaque compte non nul est relu à la main ; au moins neuf lignes
  comptées sur dix sont une paie publiée et absente de la réponse.
- **C4** : au plus un titre servi sur dix à `null`.
- **C5** : le compte coûte moins de 3 s (plafond de la route : 18 s).
- **Refus** : un compte qui signale un trou sur un tableau entièrement servi, au-delà de C3.
  Aucune règle retouchée après lecture sans un panel de plus.

## Résultats (`scripts/measure_exercices_non_lus.py`, 2026-12-17)

| | grilles gelées | 21 titres vus, en direct | panel neuf |
|---|---|---|---|
| lus | 2 653 | 21 | 52 (108 titres n'en déposent pas) |
| dirigeants servis | | 16 | 31 |
| titres qui gagnent des lignes | 0 | 2 (`HWM` 15 à 16, `AZZ` 5 à 14) | 0 |
| servis en entier (compte à 0) | | 7 | 31 |
| servis en partie (compte positif) | 41 | 8 | 0 |
| rien de servi, tableau compté | 29 | 4 | 2 (`MC` 16, `PEBO` 15) |

- **C0 tenu** : `HWM` 16 lignes, `AZZ` 14, compte à 0.
- **C1 tenu** : aucun montant, aucune ligne, aucun administrateur déjà servi ne change.
- **C2 tenu** : Marchuk 2024 et Russell 2025 (`AZZ`) sont servis tels que publiés, hors de leur
  total chez l'émetteur ; les huit autres lignes d'`AZZ` tombent sur le leur.
- **C3 tenu** : les 31 lignes comptées (`MC`, `PEBO`) sont toutes des paies publiées et absentes.
  Panel mince : deux sociétés. Aucun tableau servi en partie n'y figure ; ce cas-là n'est
  vérifié que sur les titres vus.
- **C4 tenu** : aucun titre servi à `null` sur 31. `LFCR` l'est, parmi les titres vus.
- **C5 tenu** : 0,24 s au plus.
- **Durée, hors critères** : la première écriture de R1 triplait la lecture de `HWM` (3,4 s à
  10,2 s). Le tableau lointain était cherché une quarantaine de fois ; il ne l'est plus qu'une
  fois par relecture. `HWM` prend 5,3 s, `EFX` passe de 2,3 à 0,8 s. Les 33 titres du panel neuf
  qui ont un tableau et les 21 titres vus ont été relus à la SEC avec ce code : mêmes lignes,
  mêmes comptes, 5,9 s au plus contre 11,7.
- `EOG`, `CRWD`, `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`, `TTAN`, `TMDX`, `ARDX`, `KEX` : compte à 0.

## Limites

- Une ligne dont le seul montant est le salaire, égal au total, n'est pas comptée.
- Un tableau coupé en deux (`BCAL`) n'est compté que pour la moitié servie.
- Un exercice qui n'est pas écrit en quatre chiffres (« 2025T » chez `LFCR`) n'est pas reconnu.

Le compte dit le trou, il ne le comble pas : `ABT` (6 lignes sur 16, sans total), `EMN`, `MTN`,
`PJT`, `PHM`, `ROL`, `MC`, `PEBO` sont versés à D203-6. L'affichage est F140.
