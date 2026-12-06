# D117 — un achat fait par un plan compté comme un achat décidé sur le marché

## 1. Le symptôme

Relevé le 2026-12-06 au MCP : `screener_insider_cluster_buys` (jeu `2026q3`) met
`TSM` en tête avec 29 acheteurs, 82 transactions et 1,38 M$. Dans
`ticker_insiders("TSM")`, 21 dirigeants achètent le 06/11 de 6 à 155 titres au
même prix de 70,50 $, et le verdict servi est `ACCUMULATION`. L'hypothèse, un plan
d'achat d'actions des salariés déclaré en code `P`, n'est pas mesurée ici : aucune
note de `TSM` n'a été lue à l'écriture de §2 et §3.

## 2. La règle candidate, écrite AVANT toute lecture des notes

Une ligne `P` est un **achat par un plan** si une note **que la ligne appelle sur
la transaction elle-même** le dit. Les renvois lus : titre, date, code, quantité,
prix, sens (`SECURITY_TITLE_FN`, `TRANS_DATE_FN`, `DEEMED_EXECUTION_DATE_FN`,
`EQUITY_SWAP_TRANS_CD_FN`, `TRANS_TIMELINESS_FN`, `TRANS_SHARES_FN`,
`TRANS_PRICEPERSHARE_FN`, `TRANS_ACQUIRED_DISP_CD_FN`). Les renvois de la détention
(titres détenus après, nature) ne sont **pas** lus : « comprend 500 titres acquis
par le plan » y décrit le stock, pas l'achat.

Texte en minuscules, tout ce qui n'est ni lettre ni chiffre devient une espace :

- **(a)** `espp`, ou `employee(s)` suivi d'au plus cinq mots puis `plan(s)`,
  `program(s)`, `programme(s)` ou `scheme(s)` ;
- **(b)** `drip`, ou `dividend(s)` / `distribution(s)` et un mot en `reinvest…`
  séparés d'au plus cinq mots, dans un sens ou dans l'autre.

Un plan 10b5-1 n'est pas visé : l'initié y décide lui-même d'acheter. Ni le prix
commun, ni la date commune, ni la petite taille ne prouvent un plan.

**Effet** : ni achat groupé ni acheteur ; la ligne est comptée à part.

## 3. Critères, poussés AVANT la lecture

Deux jeux qu'aucune mesure du dépôt n'a lus note à note : **`2026q3`** (le jeu
servi), puis **`2026q2`**. Les deux sont jugés ; si la règle est réécrite après
`2026q3`, seul `2026q2`, non lu, peut l'accepter.

- **P1 — précision, 100 %** : chaque note distincte (chiffres neutralisés) qui
  écarte une ligne est relue. Aucune ne doit décrire un achat décidé sur le marché.
- **P2 — rappel, 90 % des lignes** : parmi les lignes gardées, chaque texte (note
  de la transaction, autre note du dépôt, remarques) contenant `plan`, `program`,
  `programme`, `scheme`, `reinvest…`, `payroll`, `espp` ou `drip` est relu ; ceux
  qui disent que CET achat vient d'un plan de salariés ou d'un réinvestissement
  sont des manqués.
- **P3 — innocuité** : aucun émetteur sans ligne écartée ne change.
- **P4 — mise à l'épreuve** : au moins 10 lignes écartées par jeu.
- **P5 — le symptôme** : si les notes de `TSM` nomment un plan, ses lignes sont
  écartées ; si elles ne le nomment pas, `TSM` reste compté, et c'est écrit.

Servis sans seuil : les émetteurs qui passent sous deux acheteurs ; les groupes
d'au moins trois dépôts de même émetteur, même jour et même prix, avec et sans
note ; les doublons écartés sur `TSM`.

P1 à P5 tiennent, ou rien n'entre dans `app/`.

Rejouer : `python -m scripts.measure_achats_plan --quarter 2026q3` (télécharge,
`SEC_EDGAR_USER_AGENT` requise et jamais imprimée ; sortie 3, rien d'écrit, si le
jeu ne se lit pas), ou `--zip mesures/form345-2026q3.zip`.

## 4. Mesure sur `2026q3` (2026-12-06) : l'hypothèse est confirmée, la règle de §2 est REFUSÉE (P1)

5 184 achats `P`, 224 lignes écartées chez 38 émetteurs, 45 notes distinctes.

**`TSM`** : 94 lignes sur 114 appellent la note « Common Shares purchased by the
administrator of the issuer's Employee Stock Purchase Plan ("ESPP") on behalf of
the filer [ou d'un proche salarié] pursuant to terms predetermined by the issuer ».
Sans elles, **29 acheteurs deviennent 5**, 82 achats 20, et 1,38 M$ 1,14 M$ : des
achats décidés existent, par cinq personnes.

- **P1 tombe** sur la clause (b) : « Voluntary Cash for DRIP » (`OVBC`, 2 lignes) et
  « optional cash contribution pursuant to the … Dividend Reinvestment and Stock
  Purchase Plan » (`RGCO`, 6) sont des versements **décidés** ; `FDBC` (2) énumère
  des achats et des réinvestissements ; `CCAP` (1) « includes » des titres réinvestis
  dans une ligne de 2 000 achetés. Un plan « Dividend Reinvestment **and Stock
  Purchase** » (`UMH`, `GABC`) ne dit pas lequel des deux a eu lieu. Et la clause (a)
  a pris « Non-**Employee** Director Compensation **Plan** » (`QNBC`).
- **P2 tient** : 247 textes relus ; les manqués sont `DAVEY TREE` (13 lignes, la
  note du plan est appelée sur le solde ; titre non coté), `CIA` (2) et `TPL` (1) :
  au moins 213 sur 229, 93 %. Les autres notes de plan décrivent le solde
  (« Includes shares acquired… ») ou ne sont pas appelées par la ligne : ne pas lire
  les renvois de la détention était le bon choix.
- **P3, P4 et P5 tiennent.**

Groupes d'au moins trois dépôts de même jour et même prix : 87, dont 13 à plan
déclaré et **36 sans aucune note** (`BBD`, 21 dépôts à 17,98 $ ; `CLBK`, 16 à 10 $).
Même jour et même prix ne prouvent donc rien : ils restent
comptés.

## 5. D117-1 : la règle réécrite, AVANT la lecture de `2026q2`

Mêmes renvois et même normalisation que §2. Une note ne vaut **que si** aucun de
ses six premiers mots n'est en `includ…` (elle décrirait une partie de la ligne),
et :

- **(a)** elle contient `espp`, ou `employee(s)` **non précédé de `non`** suivi d'au
  plus cinq mots puis `plan`, `program`, `programme` ou `scheme` ; **ou**
- **(b)** elle contient `drip` ou un réinvestissement de dividendes ou de
  distributions (§2), **relié à l'achat** : dans ses quatre premiers mots, ou
  précédé d'au plus six mots par `through`, `to`, `under`, `via`, `from`, `by`, `of`,
  `with` ou `as` ; **et** elle ne contient ni `optional`, ni `voluntary`, ni `ocp`, ni
  `stock purchase`, ni `share purchase`.

Dans le doute la ligne reste comptée : `GABC`, `UMH`, `RGCO`, `OVBC` le restent.

## 6. Critères de D117-1, poussés AVANT la lecture

**Jeu jugé : `2026q2`**, téléchargé après ce commit. P1 à P4 de §3, inchangés.
**Contrôle sur `2026q3`** : `TSM` à 5 acheteurs ; `OVBC`, `RGCO`, `FDBC`, `CCAP`,
`QNBC` gardés ; P1 et P3 tiennent.

Rejouer : `python -m scripts.measure_achats_plan --quarter 2026q2 --rule d117-1`.
