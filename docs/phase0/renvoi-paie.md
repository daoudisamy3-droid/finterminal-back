# R117 — dire POURQUOI un tableau de paie est vide

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la mesure.

## La question

`/governance` sert aujourd'hui `executive_compensation.rows: []` avec
`rows_not_read` renseigné et **`degraded_reason` à `null`** : le compte est dit,
la raison non. Un lecteur voit un tableau vide sans savoir si l'émetteur n'a
rien publié, si le dépôt a renoncé à lire, ou si la circulaire **renvoie à un
autre dépôt**.

Trois causes sont déjà mesurées et citées du document (dette `D203-29`,
`docs/phase0/administrateurs-restants.md`) :

- **(a) le renvoi.** `PGY` et `LOGC` renvoient leurs tableaux à leur 10-K/A. La
  circulaire de Pagaya écrit, mot pour mot : « the following executive
  compensation tables and information is incorporated by reference to Part III,
  Item 11 … of the Company's Annual Report on Form 10-K/A filed … on April 30,
  2026 », et **aucune de ses 32 tables ne porte d'en-tête `Salary` ni
  `Fees Earned`**.
- **(b) le tiret imprimé.** `ABVC` imprime lui-même « - » pour total.
- **(c) rien de publié.** L'émetteur ne publie aucun tableau.

Sorti de `D203-29` le 2026-12-21 par la règle d'arrêt (bras B) : les cas par
société ne valaient plus une dette, celui-ci est une **capacité générale**.

## Ce que ce lot ne fait PAS, et c'est écrit avant

- **On ne lit pas le 10-K/A.** Le renvoi se SERT, il ne se suit pas : suivre le
  renvoi serait un autre lot, avec son propre budget SEC et sa propre mesure.
- **On ne devine rien.** Un renvoi se CITE. Une circulaire dont les tables sont
  vides sans phrase de renvoi n'est pas classée « renvoi » parce que ça
  arrangerait le compte — elle tombe en (c), qui est un refus honnête.
- **Aucun verdict**, aucun classement de qualité de gouvernance : on sert la
  cause du vide, pas un jugement sur l'émetteur.

## Protocole — écrit et commité AVANT la lecture

**Panel, choisi par une règle et non par une liste.** Les sociétés des panneaux
déjà gelés de `D203-29` dont le tableau de rémunération des dirigeants sort
VIDE avec `rows_not_read > 0`. Le panel est donc ce que le dépôt a déjà payé en
lectures, et son effectif est ce qu'il est — il est compté, pas choisi.

**Lecture.** Le DOCUMENT de la circulaire retenue, par le chemin du dépôt
(`EDGARService`, donc `SEC_LIMITER`), et rien d'autre. Les panneaux gelés ne
portent que les tables PARSÉES ; la phrase de renvoi vit dans le corps du
texte, donc elle ne peut pas se compter sur le gel — c'est la raison d'une
lecture neuve, et elle est écrite ici avant de la faire.

**La règle jugée.** Une circulaire porte un RENVOI quand son texte contient
`incorporated by reference` **et**, dans la même phrase, une mention d'un
rapport annuel (`10-K`, `10-K/A`, `Annual Report on Form 10-K`) **ou** de
`Part III`. La phrase retenue est CITÉE dans la mesure, jamais résumée. Tout
autre vide reste sans cause nommée tant qu'une cause n'est pas mesurée.

**Critères.**

- **C1 — la règle retrouve les cas connus.** `PGY` et `LOGC` sont classés
  `incorporated_by_reference`, et la phrase citée contient bien `10-K/A`.
  `ABVC` n'est PAS classé renvoi.
- **C2 — aucun faux positif.** Aucune société dont le tableau des dirigeants
  est SERVI (au moins une ligne) n'est classée renvoi. Un témoin d'au moins
  10 sociétés servies est lu pour cela. Un seul faux positif fait échouer C2.
- **C3 — la couverture vaut le code.** Au moins **20 %** des circulaires du
  panel portent un renvoi. Sous ce seuil, la capacité ne vaut pas une forme de
  payload neuve : la raison serait servie pour trois sociétés sur cent, et
  `rows_not_read` dit déjà le reste. Le seuil est écrit ici pour ne pas être
  ajusté après coup.
- **C4 — le coût.** La lecture du panel tient en moins de **600 s** sous
  `SEC_LIMITER`.

**Décision, écrite avant.**

- C1, C2, C3 et C4 passent : `executive_compensation.degraded_reason` et
  `director_compensation.degraded_reason` servent la cause, et le dépôt qui
  porte la donnée **quand le document le nomme** (jamais déduit). La forme du
  payload change, donc `_GOVERNANCE_CACHE_VERSION` est bumpée dans la même PR.
- **C3 échoue** : on ne sert pas la cause générale. On sert le RENVOI seul,
  pour les sociétés qui le portent, et le document le dit — ou, si même le
  renvoi est rare, le lot est clos sans code avec son compte, comme `R86`.
- **C2 échoue** : la règle ne s'écrit pas ; le faux positif est nommé.
- **C1 échoue** : la règle est fausse sur les cas qui l'ont motivée, et rien
  n'est servi.

Aucun critère ne se réécrit après lecture sans le dire.

## Résultat

**Lu le 2026-12-21. Les quatre critères sont jugés, et TROIS échouent.**
Décision appliquée telle qu'écrite : **la cause n'est pas servie, le lot est
clos sans code avec son compte**, comme `R86`.

### Ce qui a été lu

| | |
|---|---:|
| circulaires du panel lues (tableau de paie sorti VIDE) | **234** |
| témoins SERVIS lus (garde du faux positif) | **12** |
| cas nommés par la dette, lus à part | **3** (`PGY`, `LOGC`, `ABVC`) |
| erreurs de lecture | 5 (`ERIE`, `FNMA`, `GROW`, `HSTI`, `KRFG`) |
| durée totale | **137,8 s** |

**Le panel n'est pas exactement celui que les critères décrivaient, et c'est dit
plutôt qu'arrangé.** Les critères demandaient « vide AVEC `rows_not_read > 0` » ;
le gel de `D203-29` (`tableaux-de-paie-vides-brut.json`) ne porte que des
COMPTES, pas `rows_not_read`. Le panel retenu est donc « tableau sorti VIDE »,
un ensemble **plus large** : il ne peut pas cacher un renvoi, seulement ajouter
des sociétés qui n'ont rien publié — c'est-à-dire la cause (c).

### Les verdicts

| critère | verdict | ce que la lecture a montré |
|---|---|---|
| **C1** — `PGY` et `LOGC` portent le renvoi, `ABVC` non | **ÉCHOUE** | voir ci-dessous : il échoue sur les DEUX titres, et pour deux raisons différentes |
| **C2** — zéro faux positif sur les sociétés servies | **ÉCHOUE** | `PBH`, qui SERT ses tableaux, est classé « renvoi » |
| **C3** — au moins 20 % du panel porte un renvoi | **ÉCHOUE** | **3 sur 234, soit 1,3 %** — et aucun des trois n'est un vrai renvoi |
| **C4** — panel lu sous 600 s | passe | 137,8 s |

### C1 : la règle est fausse sur les deux cas qui l'ont motivée

**`LOGC` ne porte AUCUN renvoi mentionnant la rémunération** dans sa circulaire
de 2026 (accession `0001140361-26-017467`). La prémisse de `D203-29` est donc
périmée ou fausse sur ce titre — le renvoi était dans un dépôt antérieur, ou il
n'a jamais existé. Ce n'est pas écarté en silence : la mesure enregistre pour
chaque société si elle sert ses en-têtes `Salary` / `Fees Earned`.

**`PGY` porte bien le renvoi, mais le critère échoue quand même sur lui.** La
phrase existe, citée mot pour mot :

> 12 EXECUTIVE COMPENSATION The Compensation Discussion and Analysis , the
> Compensation Committee Report , and the following executive compensation
> tables and information is incorporated by reference to Part III, Item 11

Elle fait **218 caractères**, donc elle n'est pas tronquée par la fenêtre de
citation (420) : **la mention du 10-K/A est dans une AUTRE phrase.** Or C1
exigeait `10-K/A` dans la phrase citée. La règle « la cible dans la MÊME
phrase » échoue donc jusque sur le seul cas authentique du dépôt — et c'est la
découverte la plus utile de ce lot : **le renvoi et son dépôt cible ne vivent
pas dans la même phrase**, donc nommer le dépôt qui porte la donnée demanderait
de lire au-delà de la phrase, c'est-à-dire de déduire. Ce que la ligne de file
interdit explicitement.

### C2 et C3 : le phénomène n'existe pas à l'échelle du panel

Un premier passage, avec la règle **telle qu'écrite avant lecture**
(`incorporated by reference` + une cible, sans mot de rémunération), a trouvé
**15 candidats**. Jugés un par un : **ZÉRO ne cite les tableaux de
rémunération.** Ils citaient un rapport annuel de 2014 (`ACRG`), un 10-KSB de
2001 (`CPKF`), un exhibit de règlement intérieur (`MGTE`) — des références
incidentes. Une circulaire renvoie toujours QUELQUE CHOSE : la règle lâche ne
mesurait rien, elle ramassait la première occurrence.

Resserrée sur un mot de rémunération, elle ramène **5 renvois sur ces 15**, dont
**un seul** cite les tableaux : `PGY`. Les quatre autres — `GPN`, `KO`, `LINE`,
`PBH` — sont tous la même formule type, **le Rapport du comité de
rémunération** :

> Based on such review and discussions, the Talent and Compensation Committee
> recommended to the Board of Directors that the Compensation Discussion and
> Analysis be included in this Proxy Statement and incorporated by reference
> into [the Annual Report on Form 10-K]

**C'est l'inverse d'un renvoi.** Elle dit que le CD&A est DANS la circulaire et
qu'il remonte VERS le 10-K. Et les quatre **servent leurs en-têtes de paie**
(`serves_pay_headers: true`) : ce ne sont pas des tableaux absents.

Le resserrage est **postérieur à la lecture**, donc il affaiblit C1, et c'est
inscrit dans le code (`_PAIE`, `scripts/measure_renvoi_paie.py`). Il ne change
pas C3, et l'argument est logique plutôt que mesuré : la règle resserrée exige
les mêmes conditions que la lâche **plus** un mot de rémunération, donc ses
phrases sont un sous-ensemble strict des siennes — une société sans renvoi lâche
ne peut pas en porter un resserré. Le plafond du panel est donc **15 sur 234,
soit 6,4 %**, contre un seuil de 20 %, et le compte réel est **3 sur 234**.
C'est aussi pourquoi les 234 n'ont pas été relus une seconde fois : 250 lectures
SEC pour un ensemble dont on sait qu'il ne peut pas grandir.

### Ce que le lot livre, et ce qu'il ne livre pas

**Rien n'est servi.** Ni `degraded_reason` général, ni le renvoi seul : un
payload neuf pour **un** émetteur du dépôt, qui n'est ni détenu ni suivi, et dont
le dépôt cible ne se lit pas sans déduire, ne justifie pas une forme de payload
de plus ni un bump de `_GOVERNANCE_CACHE_VERSION`.

**Ce qui est déjà juste et reste tel quel** : les tableaux vides sortent
`rows: []` avec `rows_not_read`, donc **le compte est dit** — c'est un silence
compté, pas un chiffre faux. C'est ce que `D203-29` avait mesuré avant de se
clore.

**La cause « tiret imprimé » n'est pas livrée non plus, et c'est un refus
mesuré.** Sur le texte d'`ABVC`, le cas qui l'a motivée, aucun détecteur de
tiret ne mord : le tiret vit **dans une cellule de tableau**, et la mise à plat
du document le colle à ses voisins. Livrer un détecteur qui ne détecte pas
serait pire qu'un trou — il dirait « ce n'est pas ça » avec l'autorité d'une
mesure. La cellule se lit dans les tables parsées, pas dans le texte.

### Rejouer

```bash
python -m scripts.measure_renvoi_paie --fetch   # lit la SEC, ~140 s
python -m scripts.measure_renvoi_paie           # relit le gel
```

Gels : `renvoi-paie-brut.json` (passage lâche, 249 sociétés),
`renvoi-paie-resserre.json` (relecture resserrée des 15 candidats),
`renvoi-paie.json` (le jugement).
