# D188 : le tableau de paie des dirigeants que la recherche n'atteint pas

Écrit le 2026-12-14, **avant** la lecture du panel (seul `UTHR` a été lu).

## Constat

`UTHR` sert `executive_compensation.rows: []`. edgartools prend le **premier**
passage de 150 caractères au plus qui cite « summary compensation table » (ici un
bout de phrase) et ne note que les dix tableaux suivants. Le tableau publié est le
172e du document. Dans les gels de `docs/phase0/`, **277 sociétés sur 1 149** qui
ont une circulaire n'ont aucun tableau de paie des dirigeants, dont `EOG`
(détenu), `KO`, `CSCO`, `PG`, `WMT`.

## Règle R

1. Elle ne joue **que** quand edgartools ne trouve aucun tableau : un tableau
   trouvé aujourd'hui n'est pas relu.
2. Le passage retenu **est le titre** du tableau (« Summary Compensation Table »,
   avec au plus un numéro, un exercice ou « (continued) »), pas une phrase qui le
   cite ; les entrées de sommaire sont écartées comme le fait edgartools.
3. Parmi les dix tableaux qui le suivent : l'en-tête porte « name » ou
   « principal », « year », « salary » et « total » (§ 229.402(c)).
4. Le tableau n'est servi que si **chaque** ligne lue a un total et que la somme
   de ses composantes le redonne à 2 $ près. Sinon, `rows: []` comme aujourd'hui.

## Critères (fixés avant lecture)

- **C0** : `UTHR` rend des lignes, et la ligne 2025 de sa directrice générale
  porte le total servi par ailleurs (`peo_total_comp` = 18 038 972 $).
- **C1** : aucune société dont le tableau est trouvé aujourd'hui ne change
  (par construction ; tenu par un test).
- **C2** : sur les sociétés du panel où R rend des lignes, la directrice ou le
  directeur général est recoupé par une seconde source du même dépôt : un total
  du dernier exercice égal à `peo_total_comp` (XBRL, tolérance 1 %) quand il est
  balisé. **Passe** si au moins 95 % de ces sociétés le retrouvent, et si chaque
  écart est relu et expliqué (co-dirigeant, départ) — aucun écart ne doit venir
  d'un mauvais tableau.
- **C3** : aucun « nom » servi n'est un intitulé de poste dans plus de 2 % des
  lignes ; chaque cas est nommé.

## Hors périmètre

Le tableau des **administrateurs** a le même défaut chez `EOG` : ligne à part.
Les sociétés dont le titre n'est pas écrit comme tel restent vides.

## Résultats (2026-12-14, `scripts/measure_tableau_lointain.py`)

277 sociétés lues, 0 erreur, aucune dont le tableau était trouvé avant R.

| | |
|---|---|
| sociétés qui retrouvent leur tableau | **112** (1 084 lignes) |
| aucun passage-titre suivi d'un tableau | 117 |
| tableau trouvé, aucune ligne lue (`CSCO`, `LRCX`, `INTU`…) | 19 |
| refusées par la règle 4, restent vides (`GM`, `GS`, `MRK`, `CAT`…) | 29 |

- **C0 passe** : `UTHR` rend 12 lignes, Martine Rothblatt 2025 = 18 038 972 $.
- **C1 passe** par construction (`found_today: 0`, et le test).
- **C2 passe** : 103 sociétés sur 103 qui balisent `peo_total_comp` retrouvent
  ce total sur le dernier exercice ; 9 ne le balisent pas (`ALGM`, `ALLY`,
  `LOGI`, `LPLA`, `NPO`, `QLYS`, `RHP`, `TWLO`, `V`).
- **C3 passe** : 3 lignes sur 1 084 portent « Director » collé au nom (`HAL`
  J. Shannon Slocum, deux lignes ; `QLYS` Sumedh S. Thakar) : ajoutées à D190.

## Ce qui reste

- `EOG` (détenu) n'est **pas** corrigé : son en-tête est étalé sur six lignes et
  la recherche n'en lit que trois (tableau 154 de sa circulaire) ; ses
  administrateurs sont vides aussi. Ligne D191.
- Les 29 tableaux refusés et les 19 sans ligne : ligne D192.
