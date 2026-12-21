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

*À écrire après la lecture. Les critères ci-dessus sont figés par le premier
commit de la branche `lot/r117-renvoi-paie`.*
