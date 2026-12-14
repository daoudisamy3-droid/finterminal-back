# D180 — le rapport de paie dont edgartools ne garde qu'un morceau

Sonde : `python -m scripts.measure_ratio_tronque` (relit les gels ;
`--fetch` lit le panel neuf à la SEC, avec `EDGAR_IDENTITY`).

## 1. Ce qui est relevé (gels de D176)

| titre | lu | publié | morceau attrapé |
|---|---|---|---|
| `HOOD` | 5 | « 15.5 times that of » | les décimales |
| `BE` | 6 | « 35.6 to 1 » | les décimales |
| `XYZ` | 1 | « less than 0.00001 times that of » | les décimales |
| `USB` | 1 | « 1:178 » | le « 1: 1 » de « 1:178 » |

Les motifs d'edgartools n'acceptent ni le point décimal avant le nombre ni les
chiffres après le « 1 » d'une tournure inversée.

## 2. Règle T, écrite avant la lecture du panel neuf

Ne touche qu'un ratio lu entier qui n'est écrit nulle part dans le passage
(« N to 1 », « N:1 », « 1:N », « N times that of »).

1. **Décimales** : le passage publie un seul nombre « x.d » (sous l'une de ces
   tournures) dont les décimales « d » valent le ratio lu → servir « x.d ».
   S'il est précédé de « less than », c'est une borne et non une valeur : servir
   `null`, raison `published_as_bound`.
2. **Tournure inversée** : le ratio lu vaut 1 et le passage publie une seule
   valeur « 1:N » / « 1 to N » → servir N.

Sinon le ratio lu reste. Aucun ratio n'est calculé.

## 3. Critères

- **C0** (contrôle) : le gel relit `HOOD` 5, `BE` 6, `XYZ` 1, `USB` 1.
- **C1** : T rend 15,5, 35,6, `null` (borne) et 178.
- **C2** : sur les quatre gels et sur le panel neuf, chaque valeur que T change
  est relue dans son passage et est le ratio principal publié. Une seule
  fausse, et T est refusée.
- **C3** (hors de portée, à nommer) : les ratios lus qui ne sont écrits sous
  aucune de ces tournures et que T laisse.

Panel neuf : les sociétés de rang **361 à 480** de `company_tickers.json`.

## 4. Verdict (lecture du 2026-12-14) : règle retenue

- **C0, C1** tenus : `HOOD` 5 → 15,5, `BE` 6 → 35,6, `XYZ` 1 → `null`
  (`published_as_bound`), `USB` 1 → 178.
- **C2** tenu. Sur les quatre gels : `RDDT`, `SCCO`, `FTNT`, `WM`, `USB`,
  `HOOD`, `BE`, `ADSK`, `XYZ`. Panel neuf (rangs 361 à 480, 67 ratios lus) :
  neuf sociétés jamais lues, toutes relues dans leur passage — `COHR` 1 → 1381,
  `VEEV` 4 → 3,4, `RBLX` 2 → 62,2, `ZS` 43 → 0,43, `UI` 1 → 15,1, `TTWO`
  65 → 4,65, `FIX` 2 → 158,2, `TEAM` 23 → 0,23, `ROIV` 2 → 8,2. Aucune valeur
  fausse.
- `TTWO` publie deux ratios ; le servi (4,65) est celui de la rémunération du
  tableau, exigé par la règle 402(u), pas le maximum contractuel (467,15).
- **C3** : aucun ratio du panel neuf ne reste écrit sous aucune tournure.
- Limite connue, non traitée : une tournure inversée à deux chiffres (« 1:17 »)
  compte aussi comme un « 1: 1 », donc un « 1 » lu à sa place resterait.
