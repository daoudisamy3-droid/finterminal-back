# D47 — un achat d'un autre papier que l'action compté comme un achat de l'action

## 1. Le symptôme

- **`PRHI`** (D46-0, jeu `2026q1`) : 1 600 actions de **Series C Preferred
  Stock** à 5 000 $, soit 8,0 M$, comptées dans les 17,1 M$ d'« achats
  d'initiés » servis pour l'action ordinaire. **`GPUS`** : 33 titres de
  **13 % Series D Preferred**.
- **`KYN`** (D46-1, jeu `2025q4`) : des achats d'**obligations** (4,43 % Series
  AAA Notes, 4,60 % Series BBB Notes) déclarés dans le tableau non dérivé du
  Form 4. D46-1 les a écartés parce que le prix était le montant total ; au
  bon prix, ils entreraient dans la valeur.
- `aggregate_insider_buys` ne lit pas `SECURITY_TITLE` pour décider ce qu'est
  un achat : tout code `P` du tableau non dérivé compte. Le tableau non dérivé
  du Form 4 porte pourtant tout titre qui n'est pas un dérivé — actions
  ordinaires, de préférence, obligations.

## 2. La règle candidate, écrite AVANT toute lecture des libellés

Le libellé du papier (`SECURITY_TITLE`) est découpé en mots (lettres et
chiffres, sans casse). Un achat porte sur **un autre papier que l'action** si
l'un de ses mots est dans cette liste fermée, tirée des catégories de titres
qu'un Form 4 peut déclarer, non de ce que le jeu contient :

`preferred`, `preference`, `pref`, `note`, `notes`, `debenture`,
`debentures`, `bond`, `bonds`, `warrant`, `warrants`.

Tout autre libellé, vide compris, reste l'action : « Common Units » d'une
société en commandite, « American Depositary Shares », « Class B », « Units »
ne sont pas écartés — un libellé sans mot de la liste n'est pas une preuve.

**Effet** : un tel achat n'est **pas un achat de l'action** — ni achat, ni
acheteur, ni valeur. Il est compté à part (`other_paper_excluded`). C'est
plus large que D46, qui gardait l'achat et l'acheteur : une obligation ou une
action de préférence n'est pas le titre dont la famille mesure les achats
groupés. Un acheteur qui n'achète que des obligations n'est pas un acheteur
de l'action.

Ce que la règle ne fait pas : elle ne regroupe pas les classes d'actions
(Class A et Class B restent l'action), et ne touche pas la référence de D46-1
(elle est déjà par papier).

## 3. Critères, poussés AVANT la lecture

**Jeu jugé : `2025q2`**, qu'aucune mesure du dépôt n'a lu (téléchargé après
ce commit). Lu par `read_form345`, le code servi.

- **P1 — précision, 100 % exigé** : chaque libellé distinct écarté est relu
  (libellé, et notes du dépôt s'il est ambigu). **Aucun** ne doit désigner
  l'action ordinaire ou une part ordinaire (un libellé comme « Common Stock
  (see Note 1) » serait un faux écart). Un seul suffit à refuser la règle.
- **P2 — rappel, 90 % exigé en lignes ET en valeur** : parmi les achats
  gardés, chaque libellé distinct qui ne contient ni `common` ni `ordinary`
  est relu ; ceux qui désignent un autre papier que l'action sont des
  **manqués**, nommés avec leur valeur. Rappel = écartés ÷ (écartés +
  manqués), en lignes et en valeur.
- **P3 — innocuité** : aucun émetteur sans ligne écartée ne change de valeur,
  d'acheteurs ni d'achats.
- **P4 — la règle a été mise à l'épreuve** : au moins **3 lignes écartées**.
  En dessous, elle n'est ni acceptée ni refusée, et rien n'entre dans `app/`.

**Puis en contrôle**, sur les jeux déjà lus par D46 :

- **P5** : `2026q1` — les lignes de préférence de `PRHI` et `GPUS` écartées ;
  `2025q4` — les obligations de `KYN` écartées ; P1 et P3 tiennent sur ces
  deux jeux aussi.

Servi aussi, sans seuil : la part de la valeur totale des achats que les
lignes écartées portaient, et les émetteurs qui perdent tous leurs achats.

P1 à P5 tiennent, ou rien n'entre dans `app/`.

Rejouer : `python -m scripts.measure_papier_ordinaire --quarter 2025q2`
(lecture seule, `SEC_EDGAR_USER_AGENT` requise et jamais imprimée ; sortie 3,
rien d'écrit, si le jeu ne se lit pas), puis
`--zip mesures/form345-2026q1.zip` et `--zip mesures/form345-2025q4.zip`.

## 4. Mesure (2026-11-27) — la règle est REFUSÉE (P2 en lignes)

Critères poussés à 14:43 UTC (`2a97207`), `2025q2` téléchargé à 14:44 UTC. Gels :
`papier-ordinaire-2025q2.json`, `-2026q1.json`, `-2025q4.json`.

**`2025q2`** (dépôts d'avril à juin 2025) : 6 443 achats `P` ; **60 lignes
écartées** sous 23 libellés, **500,8 M$**, soit **10,5 %** de la valeur
totale servie (4,77 Md$ → 4,27 Md$). 20 émetteurs changent, 14 perdent tous
leurs achats (`MSTR`, `DPG`, `TAKAX`, `PMNT`, `GAM`, `AMH`…). Les plus gros :
`PTN` 454 M$ de Series D Preferred, `DPG` 25 M$ et `TAKAX` 15 M$ d'actions de
préférence remboursables.

- **P1 tient** : les 23 libellés écartés sont tous des actions de préférence
  (ou leurs certificats de dépôt, ou des « Preferred Units ») ; aucun ne
  désigne l'action.
- **P2 tombe en lignes** : 38 libellés gardés sans `common` ni `ordinary` relus
  (parts de fonds de classe I, parts de société en commandite, « Registered
  Shares », « Subordinate Voting Shares », « CommonStock », « commmon »…
  l'action, chaque fois). **Quatre sont des certificats de dépôt d'actions de
  préférence dont le libellé ne le dit pas** — la note du dépôt le dit :

  | émetteur | libellé | lignes | montant | note du dépôt |
  |---|---|---|---|---|
  | `XOMA` | Depositary Shares - 8.375% Series B Cumulative Stock (et « … B Cumulative Stock ») | 4 | 579 364 $ | (la série B de préférence, écartée sous son autre libellé) |
  | `TFIN` | Depository Shares | 4 | 50 238 $ | « 1/40th interest in a share of the Issuer's 7.125% Series C … Preferred Stock » |
  | `CFR` | Depositary Share | 1 | 31 659 $ | « 1/40th interest in a share of our 4.450% … Preferred Stock Series B » |
  | `BWB` | Depositary Shares | 1 | 3 562 $ | « 1/100th interest in a share of the Issuer's 5.875% … Preferred Stock, Series A » |

  Rappel : **60 sur 70 lignes, 85,7 %** (90 % exigés) ; en valeur 99,87 %.
  Le critère exige les deux : **refusée**.
- **P3 tient** : aucun émetteur sans ligne écartée ne bouge.
- **P4 tient** : 60 lignes ≥ 3.
- **P5 tient** (contrôle) : `2026q1`, 66 lignes, 31,4 M$ (dont `PRHI` 8,0 M$
  → 17,07 M$ servis passent à 9,07 M$ ; `GPUS` 1 ligne) ; `2025q4`, 68 lignes,
  dont les deux obligations de `KYN` (3 acheteurs → 2) ; P1 et P3 tiennent sur
  les deux. **Le même manque y revient** : `XOMA` 2,5 M$ et `FCNCA` 0,3 M$
  (« Depositary Shares », 1/100 d'une Series D Preferred) en `2025q4`.

**Rien n'entre dans `app/`.** Ajouter « depositary » à la liste serait
l'ajuster au jeu qui l'a refusée, et attraperait les « American Depositary
Shares », qui sont l'action (`QFIN`, `SBSW`, `ZLAB`, `IPX`, `TOUR` en
`2026q1`). La règle réécrite (un certificat de dépôt qui ne se dit pas
« American » ni d'actions ordinaires, ou dont la note du dépôt nomme une
action de préférence) se juge d'abord sur un jeu **non lu** (`2025q1`),
critères poussés avant : D47-1.

## 5. D47-1 — la règle réécrite, écrite AVANT la lecture de `2025q1`

Les mots du libellé sont ceux de §2 (lettres et chiffres, sans casse). Un
achat `P` porte sur **un autre papier que l'action** si :

- **(a)** l'un de ses mots est dans la liste fermée de §2, inchangée ; **ou**
- **(b)** ses mots contiennent `depositary` ou `depository`, et **aucun** de
  `american`, `common`, `ordinary` : un certificat de dépôt qui ne se dit ni
  « American » (l'ADS d'un émetteur étranger, qui EST l'action) ni d'actions
  ordinaires ou communes ; **ou**
- **(c)** ses mots contiennent `depositary` ou `depository`, et l'une des notes
  du même dépôt (`FOOTNOTES.tsv`, toute note du numéro d'accession, pas
  seulement celles que la ligne appelle) contient le mot `preferred`.

L'effet est celui de §2 : ni achat, ni acheteur, ni valeur, compté dans
`other_paper_excluded`. Rien d'autre ne change : ni la liste de (a), ni les
classes d'actions, ni la référence de D46-1.

**Ce qu'on sait d'avance du prix de (c)** : une note qui dit « preferred » dans
le dépôt d'un ADS l'écarterait. C'est P1 qui le jugera, sur un jeu non lu.

## 6. Critères de D47-1, poussés AVANT la lecture

**Jeu jugé : `2025q1`**, qu'aucune mesure du dépôt n'a lu (téléchargé après
ce commit). **P1 à P4 de §3, inchangés** (précision 100 % sur les libellés
écartés ; rappel 90 % en lignes ET en valeur sur les libellés gardés sans
`common` ni `ordinary` ; innocuité ; au moins 3 lignes écartées).

**Puis en contrôle (P5'), sur les trois jeux déjà lus :**

- `2025q2` : les **dix** lignes manquées par D47-0 (`XOMA` 4, `TFIN` 4, `CFR`
  1, `BWB` 1) sont écartées ;
- `2025q4` : les certificats de `XOMA` et `FCNCA` sont écartés, les obligations
  de `KYN` aussi ;
- `2026q1` : **aucun** ADS écarté (`QFIN`, `SBSW`, `ZLAB`, `IPX`, `TOUR` gardés),
  `PRHI` et `GPUS` écartés ;
- P1 et P3 tiennent sur les trois.

P1 à P5' tiennent, ou rien n'entre dans `app/`. Si elles tiennent : le code
dans `aggregate_insider_buys`, la ligne comptée dans `other_paper_excluded`,
le compteur au journal du passage `insiders`.

Rejouer : `python -m scripts.measure_papier_ordinaire --quarter 2025q1 --rule d47-1`,
puis `--zip mesures/form345-<jeu>.zip --rule d47-1` pour `2025q2`, `2025q4`,
`2026q1`.

## 7. Mesure (2026-11-27) — D47-1 est REFUSÉE (P1), et par la clause (a)

Critères poussés à 15:01 UTC (`526d883`), `2025q1` téléchargé à 15:02 UTC.
Gels : `papier-ordinaire-<jeu>-d47-1.json` pour les quatre jeux.

**`2025q1`** (dépôts de janvier à mars 2025) : 5 681 achats `P` ; **59 lignes
écartées** sous 25 libellés ; 4,52 Md$ → 4,31 Md$ servis (204 M$ de moins,
**4,5 %**, hors les 1 000 Md$ de `FAX` que D46-1 écartait déjà) ; 11 émetteurs
perdent tous leurs achats (`CADCX`, `TAKNX`, `MSTR`, `AMH`, `WTFC`…).

- **P1 tombe** : **`ISD`, « PGIM High Yield Bond Fund, Inc. »**, une ligne de
  9 000 titres à 13,70 $. Le libellé est le nom de l'émetteur lui-même
  (`ISSUERNAME` du dépôt), et le prix est de l'ordre de sa part cotée (relue au
  MCP `ticker_quote` le 2026-11-27 : 11,39 $, plus haut sur un an 14,79 $, sous
  son nom actuel « PGIM Short Duration High Yield ») : c'est **l'action du
  fonds**, écartée par le
  mot `bond` de son nom. Le faux écart vient de la **clause (a), la liste de
  D47-0 inchangée** : D47-0 serait tombée de la même façon sur ce jeu. Les 24
  autres libellés sont des actions de préférence (ou leurs certificats de
  dépôt), des obligations (`FAX`, 3,70 % Series D Senior Secured Notes) et un
  bon de souscription (`JFB`, « Warrants to purchase Class A Common Stock ») :
  aucun ne désigne l'action.
- **P2 tient** : 45 libellés gardés sans `common` ni `ordinary`, relus (parts
  de fonds de classe I ou Y, parts de société en commandite ou de LLC,
  « Subordinate Voting Shares », « American Depositary Shares » d'`IMCR`, le
  nom de l'émetteur pour `ASA`, `CSQ`, `JOF`…). Un seul reste incertain :
  `NRIS`, « Convertible Stock », 17,4 M de titres à 0,08 $, sans note ; même
  compté manqué, le rappel est de 58 sur 59 lignes (98,3 %).
- **P3 tient**, **P4 tient** (59 ≥ 3).
- **La clause (b) a fait ce pour quoi elle était écrite** : `XOMA`
  (« Depositary Shares - 8.375% B Cumulative Stock ») écartée. **La clause (c)
  n'a écarté aucune ligne**, ni ici ni sur les trois contrôles.

**Contrôles (P5') : ils tiennent tous.** `2025q2` : 70 lignes écartées, dont
les **dix** manquées par D47-0 (`XOMA` 4, `TFIN` 4, `CFR` 1, `BWB` 1) ; rappel
70 sur 70. `2025q4` : `XOMA` 2,5 M$ et `FCNCA` 0,3 M$ écartées, les deux
obligations de `KYN` aussi. `2026q1` : aucun ADS écarté (`QFIN`, `SBSW`,
`ZLAB`, `IPX`, `TOUR` gardés), `PRHI` et `GPUS` écartés. P1 et P3 tiennent sur
les trois.

**Rien n'entre dans `app/`.** Retirer `bond` de la liste serait l'ajuster au
jeu qui l'a refusée, et perdrait les obligations qu'une ligne nomme
« Bonds ». La règle réécrite (D47-2) : **un libellé dont tous les mots sont
des mots du nom de l'émetteur (`ISSUERNAME`) est l'action de l'émetteur**, et
aucune clause ne l'écarte — un fonds qui se nomme « … Bond Fund » ou
« … Preferred … » déclare ses parts sous son nom ; un libellé qui ajoute ne
serait-ce qu'un mot (« Series A Preferred Stock » de Preferred Bank) reste
jugé par (a) à (c). Elle se juge sur un jeu **non lu** (`2024q4`), critères
poussés avant.

## 8. D47-2 — la règle de D47-1 plus le nom de l'émetteur, écrite AVANT la lecture de `2024q4`

Les mots sont ceux de §2 (lettres et chiffres, sans casse), pour le libellé
(`SECURITY_TITLE`) comme pour le nom de l'émetteur (`ISSUERNAME` de
`SUBMISSION.tsv`, même numéro d'accession). Un achat `P` :

- **(n)** dont le libellé a **au moins un mot** et dont **chaque mot** est un
  mot du nom de l'émetteur reste **l'action** — aucune clause ne l'écarte.
  « PGIM High Yield Bond Fund, Inc. » chez « PGIM High Yield Bond Fund, Inc. »
  reste l'action ; « Series A Preferred Stock » chez « Preferred Bank » ne
  l'est pas par (n) (`series`, `a`, `stock` ne sont pas dans le nom) ;
- sinon, (a), (b) et (c) de §5, **inchangées**.

Rien d'autre ne change : ni la liste de (a), ni (b), ni (c), ni l'effet (ni
achat, ni acheteur, ni valeur, compté dans `other_paper_excluded`).

**Ce qu'on sait d'avance du prix de (n)** : un émetteur dont le nom contient
un mot de la liste et qui déclare un autre papier sous un libellé fait des
seuls mots de son nom (« Preferred » chez Preferred Bank) serait gardé à tort.
C'est P2 qui le jugera.

## 9. Critères de D47-2, poussés AVANT la lecture

**Jeu jugé : `2024q4`**, qu'aucune mesure du dépôt n'a lu (téléchargé après
ce commit). **P1 à P4 de §3, inchangés** (précision 100 % sur les libellés
écartés ; rappel 90 % en lignes ET en valeur sur les libellés gardés sans
`common` ni `ordinary` ; innocuité ; au moins 3 lignes écartées). **Les
lignes que (n) garde alors que (a) à (c) les écartaient** sont relues une à
une dans P2 : chacune doit être la part de l'émetteur, sinon elle est un
manqué.

**Puis en contrôle (P5''), sur les quatre jeux déjà lus :**

- `2025q1` : `ISD` **gardée** ; les 58 autres lignes écartées par D47-1 le
  restent ;
- `2025q2` : les 70 lignes de D47-1 écartées (dont les dix de `XOMA`, `TFIN`,
  `CFR`, `BWB`) ;
- `2025q4` : `XOMA`, `FCNCA` et les obligations de `KYN` écartées ;
- `2026q1` : aucun ADS écarté (`QFIN`, `SBSW`, `ZLAB`, `IPX`, `TOUR`), `PRHI` et
  `GPUS` écartés ;
- sur les quatre, chaque ligne que (n) rend à l'action est relue (P1 et P2),
  et P3 tient.

P1 à P5'' tiennent, ou rien n'entre dans `app/`. Si elles tiennent : le code
dans `aggregate_insider_buys`, la ligne comptée dans `other_paper_excluded`,
le compteur au journal du passage `insiders`.

Rejouer : `python -m scripts.measure_papier_ordinaire --quarter 2024q4 --rule d47-2`,
puis `--zip mesures/form345-<jeu>.zip --rule d47-2` pour `2025q1`, `2025q2`,
`2025q4`, `2026q1`.

## 10. Mesure (2026-11-27) — D47-2 est ACCEPTÉE

Critères poussés avant le téléchargement (`800c989`), `2024q4` lu ensuite.
Gels : `papier-ordinaire-<jeu>-d47-2.json` pour les cinq jeux.

**`2024q4`** (dépôts d'octobre à décembre 2024) : 6 137 achats `P` ; **66
lignes écartées** sous 18 libellés ; 19,80 Md$ → 19,69 Md$ servis (108 M$ de
moins, 0,5 %) ; 1 066 → 1 056 émetteurs, 10 perdent tous leurs achats
(`IVCRQ`, `BFS`, `TCBI`, `TYG`, `BWB`, `CFB`, `WHLRD`, `AMH`, `OCCI`, `EIIA`).

- **P1 tient** : les 18 libellés écartés sont des actions de préférence (« Series
  M Cumulative Preferred Shares » de `GDV`, 140 M$ ; « Series G Mandatory
  Redeemable Preferred Stock » de `TYG`, 15 M$…), une obligation (`TYG`,
  « 5.83% Senior Notes, Series RR », que D46-1 écartait déjà de la valeur) et
  deux certificats de dépôt écartés par (b) : `BWB` (« Depositary Shares », la
  note du dépôt : 1/100 d'une Series A Preferred) et `MBIN` (« Series E
  Depositary Shares », 40 000 à 25 $, sans note : le prix nominal d'un
  certificat de préférence). Aucun ne désigne l'action.
- **P2 tient** : 35 libellés gardés sans `common` ni `ordinary`, relus — parts
  de fonds (classes I, S, « Institutional »), parts de LLC ou de société en
  commandite (« Units » d'AllianceBernstein, dont la note dit « Units
  Representing Assignments of Beneficial Ownership of Limited Partnership
  Interests »), ADS de `BCYC` et `SOL`, « Subordinate Voting Shares »,
  « Registered Shares » de `LOGI`, « Capital Stock » de `CHE`, le nom de
  l'émetteur (`ASA`, `PFBX`, `SDHY`, `JOF`, `UTG`, `IGR`, `MEGI`, `UMH`…).
  **Aucun manqué** : rappel 66 sur 66, en lignes et en valeur.
- **P3 tient**, **P4 tient** (66 ≥ 3).
- **(n) n'a rendu aucune ligne à l'action sur ce jeu** : aucun fonds n'y
  déclare ses parts sous un nom portant un mot de la liste. La clause n'est
  donc jugée que par les contrôles ci-dessous — c'est dit, pas caché.

**Contrôles (P5'') : ils tiennent tous.** `2025q1` : 58 lignes écartées, la
seule différence avec D47-1 est `ISD` **rendue à l'action** ; `2025q2` : les
70 lignes de D47-1 (dont `XOMA`, `TFIN`, `CFR`, `BWB`) ; `2025q4` : 70 lignes,
`XOMA`, `FCNCA`, `KYN` ; `2026q1` : 66 lignes, `PRHI` et `GPUS` écartés, les
ADS de `QFIN`, `SBSW`, `ZLAB`, `IPX`, `TOUR` gardés. Sur les quatre, (n) ne
rend que `ISD`, et P3 tient.

**Le code** (`aggregate_insider_buys`, `is_other_paper`) : l'achat d'un autre
papier n'est ni un achat, ni un acheteur, ni une valeur ; compté dans
`other_paper_excluded` par émetteur et au journal du passage `insiders`
(`autre_papier_ecarte`, y compris les lignes des émetteurs qui sortent).
**Le code servi rend exactement la sonde** sur les cinq jeux (valeur,
acheteurs, achats de chaque émetteur ; `mesures/verif_d47_2.py`). La sonde
rejoue désormais « avant » avec `exclude_other_paper=False`.

**En production** : rien ne change avant
`python -m scripts.refresh_discovery_metrics --stage insiders` (instantané du
2026-09-18).
