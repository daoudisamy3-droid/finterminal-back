# Phase 0 de la dette D14-b-2 — ajouter un tag standard à une chaîne, mesuré sur le bulk

**Protocole écrit et commité le 2026-11-23, avant toute lecture du bulk.** La
sonde est `python -m scripts.measure_chaines_bulk` ; ses critères sont fixés
ici et ne bougent plus une fois la lecture faite. Écrit depuis un réveil
cloud, qui n'atteint pas la SEC : la lecture se fait sur le poste.

## 1. La question

D14-b-1 (`instances-trous.md` §6) a trouvé **huit arrêts de queue prolongés par
un autre tag STANDARD**, tenus dans le dernier rapport, à l'écart **nul** sur
l'exercice de bascule. Mais aucun n'est le poste au mot près, et deux d'entre
eux ont déjà été **écartés sur mesure** par la v4 des fondamentaux longs
(`app/services/xbrl_facts.py`) : `ReceivablesNetCurrent` (« plus large », GE
2016 : 42,3 Md$ contre 24,1 Md$ de créances clients) et tout repli sur
l'actif et le passif courants (« ne pas chaîner de tags de repli ici »).

Un ajout à une chaîne vaut pour **tous** les émetteurs servis, pas pour ceux
qui l'ont motivé. La question est donc : **chez les autres émetteurs du bulk,
le tag candidat vaut-il le poste servi quand les deux sont déposés ?** Et
sinon, la règle d'égalité exacte observée en D14-b-1 (vrais prolongements à 0,
coïncidences à 0,05-0,29 %) suffit-elle à ne l'ajouter que là où il est le même
poste ?

## 2. Les candidats, fixés d'avance

Les six couples (concept, tag) des huit arrêts `standard_off_chain` tenus dans
le dernier rapport (`instances-trous.md` §6). MPWR (perdu depuis), les deux
tags maison de RS et les quatre coïncidences ne sont pas candidats.

| id | concept | taxonomie | tag | arrêts qui l'ont motivé |
|---|---|---|---|---|
| C1 | `interest_expense` | `ifrs-full` | `InterestExpenseOnBankLoansAndOverdrafts` | BHP 2018 |
| C2 | `assets_current` | `ifrs-full` | `CurrentAssetsOtherThanAssetsOrDisposalGroupsClassifiedAsHeldForSaleOrAsHeldForDistributionToOwners` | EQNR 2023 |
| C3 | `liabilities_current` | `ifrs-full` | `CurrentLiabilitiesOtherThanLiabilitiesIncludedInDisposalGroupsClassifiedAsHeldForSale` | EQNR 2023 |
| C4 | `ppe_net` | `ifrs-full` | `PropertyPlantAndEquipmentIncludingRightofuseAssets` | EQNR 2023, NVO 2023, SAP 2022 |
| C5 | `accounts_receivable` | `us-gaap` | `ReceivablesNetCurrent` | GE 2020 |
| C6 | `long_term_debt` | `us-gaap` | `OtherLongTermDebtNoncurrent` | TMDX 2022 |

C4 porte trois arrêts à lui seul : six couples pour huit arrêts.

## 3. Ce que la sonde lit

L'archive **`companyfacts.zip`** de la SEC
(`https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip`), déjà
téléchargée sur le poste, passée par `--archive`. Chaque membre `CIK*.json` est
un payload companyfacts, celui que lit la route.

Pour chaque émetteur, avec les fonctions **mêmes** de la route :

- `profile()` donne la taxonomie principale et la devise de présentation ; un
  émetteur sans devise est écarté et compté (`no_currency`) ;
- **la série servie** `V` : `build_concept(facts, CONCEPTS[concept], devise,
  taxonomy_order(principale))` ;
- **la série candidate** `W` : `series_for_tag(facts[taxonomie], tag,
  period_type, unit_for(kind, devise), taxonomie, kind)` — mêmes filtres
  (rapports annuels, période annuelle, unité, dépôt le plus récent).

Un candidat n'est lu que chez un émetteur dont `taxonomy_order` contient sa
taxonomie.

**Panel neuf** : tous les émetteurs du bulk **sauf les 23 CIK de D14-b-0**
(`trous-de-queue-brut.json` : 24 titres, AIXA n'a pas de CIK), qui ont motivé les candidats et ne peuvent pas
les valider. Ils sont comptés à part (`motivating`), jamais dans un critère.

## 4. Les mesures, par candidat (panel neuf)

- **Recouvrement** : les couples (émetteur, exercice) où `V` et `W` ont tous
  deux une valeur. Écart relatif `|W − V| / |V|` (`V = 0` : écart nul si
  `W = 0`, sinon infini).
- **Exact** : `|W − V| < 0,5` dans l'unité déposée — les companyfacts sont des
  entiers, une égalité au demi-dollar près est une égalité.
- **Zone grise** : les couples à `0 < écart ≤ 0,5 %` — ceux que le critère
  K2 de D14-b-1 laissait passer et qui y étaient TOUS des coïncidences.
- **Gain** : les couples où `V` est vide et `W` porte une valeur, séparés en
  `tail` (exercice postérieur au dernier exercice servi — le motif de D14-b)
  et `other`. Et parmi eux, ceux d'un émetteur **sans aucun recouvrement**
  (`fill_unverified`) : l'identité du poste n'y est vérifiable nulle part.
- **Stabilité de la règle exacte** : parmi les émetteurs d'au moins deux
  exercices de recouvrement dont le **premier** est exact, la part dont
  **tous** les suivants le sont aussi.
- **Gain sous le pont** : le gain restreint aux émetteurs dont tous les
  exercices de recouvrement (au moins un) sont exacts.

## 5. Les critères, fixés avant la lecture

Par candidat, verdict exclusif, dans cet ordre :

| verdict | condition | ce que D14-b-2 code |
|---|---|---|
| `insufficient` | moins de **30** couples de recouvrement, ou moins de **10** émetteurs | rien : le tag n'est pas ajouté, la limite est nommée |
| `append` | couples exacts ≥ **95 %** du recouvrement **et** `fill_unverified` ≤ **50 %** du gain | le tag en QUEUE de la chaîne, sans condition : il ne remplace jamais un tag existant |
| `bridge` | sinon, si la stabilité est ≥ **90 %** sur au moins **10** émetteurs | le tag en queue, servi **seulement** chez un émetteur dont tous les exercices de recouvrement sont exacts (au moins un) |
| `reject` | sinon | rien ; la décision de la v4 tient, et la limite est nommée |

Un `bridge` ne sert jamais un exercice d'un émetteur sans recouvrement : c'est
là que l'identité du poste ne se vérifie pas.

**Témoin, fixé d'avance** : C5 (`ReceivablesNetCurrent`) doit sortir avec une
part exacte **sous 95 %** — la v4 l'a écarté sur une mesure (GE 2016), et WMT,
DIS, COST n'ont que lui. S'il sortait `append`, la sonde serait suspecte :
**aucune conclusion n'est tirée**, on relit d'abord ses couples.

**Verdict d'ensemble** : `none` si aucun candidat n'est `append` ni `bridge`
(D14-b se clôt sans code, les dix arrêts restent `null`, servis à juste
titre) ; `some` sinon (D14-b-2 code ces candidats seuls).

La sonde sort en **3 sans rien écrire** si l'archive manque, n'est pas un zip,
ou n'a aucun membre `CIK*.json`. Un membre illisible est compté
(`unreadable`) et nommé, jamais ignoré.

## 6. Lancer

Sur le poste, depuis la racine du dépôt, l'archive téléchargée à côté :

```
curl -A "$SEC_EDGAR_USER_AGENT" -o mesures/companyfacts.zip https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip
.venv/Scripts/python -m scripts.measure_chaines_bulk --archive mesures/companyfacts.zip
```

fige `docs/phase0/chaines-bulk-brut.json` (par candidat, une ligne par
émetteur du recouvrement ou du gain : CIK, nom, exercices, écarts) et écrit
`docs/phase0/chaines-bulk.json`. Sans `--archive`, la mesure se rejoue sur le
figé. L'archive (environ 1,3 Go) ne se commite pas : `mesures/` est gitignoré.

## 7. Résultats

Lu le **2026-11-23 entre 02:46 et 02:58 UTC** depuis le pilote local, sur
l'archive téléchargée de 02:41 à 02:46 UTC avec le contact du poste (1 428 910 853
octets, HTTP 200). Figé dans `chaines-bulk-brut.json`, mesure dans
`chaines-bulk.json`. **20 609 membres, 15 919 émetteurs lus, 4 690 sans
devise de présentation (`no_currency`), 0 illisible.**

**Témoin tenu** : C5 (`ReceivablesNetCurrent`) sort à **28,3 %** d'exacts,
loin sous 95 %. La conclusion se tire.

| id | émetteurs avec le tag | recouvrement (émetteurs / couples) | exacts | zone grise | gain (queue) | gain invérifiable | stabilité | verdict |
|---|---|---|---|---|---|---|---|---|
| C1 `InterestExpenseOnBankLoansAndOverdrafts` | 117 | 57 / 222 | **3,2 %** | 6 | 364 (23) | 86,0 % | 33 % sur 3 | `reject` |
| C2 actifs courants hors cessions | 153 | 148 / 552 | **21,6 %** | 83 | 81 (51) | 25,9 % | 11 % sur 44 | `reject` |
| C3 passifs courants hors cessions | 77 | 74 / 263 | **40,3 %** | 24 | 55 (30) | 27,3 % | 15 % sur 34 | `reject` |
| C4 `PropertyPlantAndEquipmentIncludingRightofuseAssets` | 122 | 105 / 217 | **74,7 %** | 3 | 201 (156) | 25,9 % | **83 % sur 54** | `reject` |
| C5 `ReceivablesNetCurrent` (témoin) | 1 328 | 593 / 1 946 | **28,3 %** | 65 | 6 390 (417) | 79,9 % | 71 % sur 109 | `reject` |
| C6 `OtherLongTermDebtNoncurrent` | 596 | 447 / 1 557 | **18,8 %** | 10 | 653 (153) | 59,7 % | 41 % sur 85 | `reject` |

**Verdict d'ensemble : `none`.** Aucun candidat n'atteint 95 % d'exacts ; le
plus proche, C4, échoue aussi au pont (83 % de stabilité pour 90 % requis).

**Le sens des écarts dit pourquoi, et ce n'est pas la sonde** (relu sur le
figé, hors critère) : sur les 55 couples non exacts de C4, le tag candidat
dépasse le poste servi **42 fois** — il ajoute les biens loués (Unilever,
2022-2025 : +1,1 à +1,4 Md$ chaque année). C2 est plus petit que le poste
servi dans **426 cas sur 433**, C6 dans **1 123 sur 1 236** (médiane −94 %) :
des sous-totaux partiels. Chez les émetteurs qui déposent les deux, ce sont
**d'autres postes**. L'égalité nulle observée en D14-b-1 tenait à des
émetteurs sans actif loué ni actif en cession l'année de bascule, pas à
l'identité des tags.

**Conséquence, fixée au §5** : D14-b se clôt **sans code**. Les dix arrêts
de D14-b-1 restent `null`, servis à juste titre : le poste au mot près n'est
plus déposé, et le servir par un voisin mêlerait deux grandeurs sur la même
ligne. La décision de la v4 sur `ReceivablesNetCurrent` est confirmée sur
1 946 couples.

Ce que la mesure ne fait pas : elle ne juge pas un tag **maison** (les deux
de RS, que le bulk ne porte pas), ni une règle conditionnelle autre que le
pont du §5.
