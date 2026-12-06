# D125-0 — L'évolution GDPNow du trimestre tient-elle en un seul bloc de colonnes ?

Rejouable : `.venv/Scripts/python -m scripts.measure_gdpnow_blocs <classeur.xlsx>`
(classeur téléchargé à `ATLANTAFED_GDPNOW_XLSX_URL`, `app/config.py`).

## Ce qui a déclenché la mesure

Le 2026-12-06 à 23:51 UTC, `macro_us_gdpnow` sert `current.value` 3,1036 daté
du 2026-12-01 par FRED, mais `workbook.evolution` s'arrête au 2026-11-25 et
`workbook_estimate_date` sort `null`, alors que le classeur venait d'être relu
(`read_at` 23:51:07, `Last-Modified` du 01/12 16:13 GMT). Un premier coup d'œil
au classeur téléchargé depuis le poste montre, dans `CurrentQtrEvolution`, deux
groupes d'en-têtes `Date / Major Releases / GDP*` (colonnes A-C et D-F).
`parse_workbook` ne lit que A-C.

## Critères, fixés AVANT de relire le classeur avec la sonde

- **C1 — les blocs.** Chaque bloc est un triplet de colonnes dont l'en-tête est
  `Date`, `Major Releases`, `GDP*`. Toute autre cellule d'en-tête non vide
  invalide la lecture (la sonde sort en 2 et le dit).
- **C2 — l'autorité.** L'onglet `TrackingArchives` du même classeur date chaque
  estimation et son trimestre. L'union des blocs doit redonner, date par date
  et à 1e-9 près, les estimations archivées pour le trimestre en cours (fin de
  trimestre = celle de la dernière ligne archivée). Si C2 échoue, la correction
  ne se fait pas par blocs : on relit ce que l'onglet veut dire.
- **C3 — FRED.** La dernière estimation de l'union égale la valeur FRED du
  même jour (3,1036, au `MATCH_TOL` de 1e-3 du code), à la date du 2026-12-01.

Décision attendue : C1, C2 et C3 passent → lire tous les blocs, triés par date ;
un en-tête inattendu rend le classeur `None` (panne nommée, jamais une lecture
partielle).

## Résultat

_Rempli par la sonde, voir plus bas._
