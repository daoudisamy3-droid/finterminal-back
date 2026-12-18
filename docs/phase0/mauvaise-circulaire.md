# D203-18 : une circulaire d'assemblée extraordinaire lue à la place de l'annuelle (Modine)

Cause, règle et critères écrits le 2026-12-18, après avoir lu l'index de dix titres nommés (`MOD`, `FFAI`, `ANVS`,
`JSPR`, `LKFN`, `FLNT`, `PGY`, `FORM`, `EOG`, `CRWD`) et **avant** de lire la population et un seul document.
Rejouer : `python -m scripts.measure_mauvaise_circulaire`.

## Constat

`select_proxy` prend la dernière `DEF 14A`. Une convocation extraordinaire se dépose sous la même forme : déposée
après l'annuelle, elle la cache, et toute la fiche gouvernance est vide (paie, ratio, administrateurs).

L'index de la SEC, déjà lu, porte `isInlineXBRL`. Depuis 2023 l'annuelle balise la paie contre la performance ;
une convocation extraordinaire ne balise rien. Chez `MOD`, `FFAI`, `ANVS` et `JSPR`, l'annuelle de 2026 est
balisée et la dernière ne l'est pas. `LKFN` a déposé un simple avis en `DEF 14A` et la vraie circulaire le même
jour en `DEFR14A`, balisée. `FLNT` n'a pas balisé son annuelle de 2026 : la dernière balisée est celle de 2025.

## Règle

- **R1** : la dernière `DEF 14A` balisée reste choisie, comme avant.
- **R2** : si la dernière `DEF 14A` n'est pas balisée, on prend la plus récente `DEF 14A` ou `DEFR14A` balisée
  déposée **au plus 300 jours avant elle**, ou après elle. À défaut, rien ne change.
- **R3** : 300 jours, parce qu'une annuelle suit la précédente d'environ un an : au-delà, la dernière non balisée
  peut être l'annuelle suivante (`FLNT`, 377 jours), et l'on servirait des chiffres périmés.
- **R4** : la circulaire écartée est nommée dans `proxy.later_filing` (forme, date, numéro, lien). Elle n'est pas cachée.

## Critères (fixés avant lecture)

- **C0** : `MOD`, `FFAI`, `ANVS`, `JSPR`, `LKFN` passent à leur circulaire annuelle de 2026 ; `FLNT`, `PGY`, `FORM`, `EOG`,
  `CRWD` ne changent pas.
- **C1** : population entière, toutes les sociétés de `company_tickers.json` dont les index trimestriels de la SEC
  (2025 T1 à 2026 T4) portent une autre `DEF 14A` ou `DEFR14A` à 300 jours ou moins de la dernière. Pour chaque
  société changée, le document écarté est lu : **aucun ne doit être une circulaire annuelle d'un exercice plus récent
  que celui du document choisi**. Le tri est fait par le texte (« annual meeting » contre « special meeting », tableau de
  paie), et tout document écarté qui porte un tableau de paie ou convoque une assemblée annuelle est relu à la main.
- **C2** : sur dix sociétés changées tirées à rang régulier, plus les cinq nommées, la chaîne complète lit la
  circulaire choisie : au moins treize sur quinze servent des dirigeants, et aucune n'en sert moins qu'avant.
- **C3** : le choix ne lit rien de plus que l'index déjà en cache.
- **Refus** : une seule société à qui la règle ferait servir un exercice plus ancien que celui qu'elle sert aujourd'hui.

## Première règle : refusée (2026-12-18)

4 539 sociétés ont une circulaire dans l'index, 539 en ont une autre à 300 jours ou moins, 98 changeaient. Les 23
documents écartés qui portent un tableau de paie ou convoquent une assemblée annuelle ont été relus : **quatre sont
la nouvelle annuelle, non balisée** (`ATXG` 287 jours, `ELAB` 200, `RHEP` 296, `VTSI` 246). La règle leur aurait servi
l'exercice précédent : C1 tombe, la règle est refusée. Aucune durée ne sépare : de vraies convocations vont jusqu'à
265 jours (`KLXE`). Et `OCSL`, un fonds, balise sa convocation extraordinaire et non son annuelle.

## Seconde règle (écrite après ce refus, avant de lire le second panel)

- **R5** : la circulaire balisée n'est prise que si **aucun rapport annuel (`10-K`, `10-KT`) n'a été déposé après elle et
  jusqu'à la dernière `DEF 14A`**. Un rapport entre les deux dit qu'un exercice de plus est clos : la dernière peut
  être la nouvelle annuelle. Dans le doute rien ne change. R3 (300 jours) reste.
- **R6** : un fonds (numéro de dossier SEC en `811-` ou `814-`) n'est pas concerné : il ne balise pas de paie.
- R1, R2 et R4 ne changent pas.

Critères, sur un **panel neuf** : la même population, telle qu'elle était au 31 décembre 2024 (index de 2023 et 2024).

- **C1 bis** : aucune société changée, dans les deux panels, dont le document écarté soit la circulaire annuelle d'un
  exercice plus récent. Même tri par le texte, même relecture à la main.
- **C4** : parmi les sociétés changées, la circulaire choisie convoque une assemblée annuelle dans au moins 95 % des cas ;
  les autres sont nommées.
- **C0** et **C2** inchangés ; C2 tire ses dix sociétés dans la nouvelle liste.
- **Refus** : le même. Une troisième règle demanderait un troisième panel.

## Résultats de la seconde règle (2026-12-18)

Règle non retouchée après lecture (`mauvaise-circulaire.json`, gel `mauvaise-circulaire-panels.json`).

| Critère | Résultat |
|---|---|
| C0 | tenu : `MOD`, `FFAI`, `ANVS`, `JSPR`, `LKFN` passent à leur annuelle de 2026 ; `FLNT`, `PGY`, `FORM`, `EOG`, `CRWD` ne changent pas |
| C1 bis | tenu : 84 sociétés changent sur 4 539 en 2026, 23 sur 4 174 en 2024. 31 documents écartés relus : convocations extraordinaires, avis et lettres, ou la même annuelle que sa révision balisée. Aucun n'est l'annuelle d'un exercice plus récent |
| C4 | tenu : 81 sur 84 (96,4 %) et 22 sur 23 (95,7 %). `GTBIF` convoque les deux assemblées à la fois ; `JAGX` et `CCAQ` balisent leurs convocations ; `OPK`, voir plus bas |
| C2 | tenu : 14 sur 15 servent des dirigeants, contre 1 avant ; aucune n'en perd. `MIR` reste à 0 (tableau non lu, administrateurs et paie contre performance gagnés) |
| C3 | tenu : l'index déjà en cache suffit |

`LKFN`, la plus lourde, se lit en 7,7 s seule et 18,4 s avec trois lectures en parallèle (plafond 18 s) : un premier
appel chargé peut sortir en 503, la relance répond.

## Limites

- **`OPK` en 2024** : un complément de 12 000 caractères, balisé et déposé en `DEFR14A` six mois après l'annuelle non
  balisée, aurait été pris à sa place, et la paie perdue. 1 cas sur 107, absent du panel de 2026. Non corrigé : une
  troisième règle demande un troisième panel.
- 14 sociétés gagnées par la première règle ne le sont plus. Quatre étaient fausses. Quatre sont des fonds (`ARCC`, `BTA`,
  `OCSL`, `PSEC`). Six (`ATCH`, `BENF`, `BRTX`, `FEED`, `NSLR`, `WETH`) gardent une fiche vide : un rapport annuel s'est
  glissé entre les deux circulaires, et l'index seul ne dit pas si la dernière est la nouvelle annuelle.
- Une annuelle jamais balisée, cachée par une convocation, reste cachée. 140 sociétés ont une dernière circulaire non
  balisée et une autre à 300 jours ou moins ; combien sont dans ce cas n'est pas mesuré.
- Les résolutions de la convocation écartée ne sont plus servies : son lien l'est (`proxy.later_filing`).
- `mauvaise-circulaire-brut.json` est le gel de la première règle, gardé comme preuve du refus ; le script ne le relit pas.
