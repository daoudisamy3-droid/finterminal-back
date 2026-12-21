# R114 / P10-2 — la trésorerie du livre fictif

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

**Critères écrits AVANT d'écrire une ligne de code.** Le premier commit de la
branche `lot/r114-tresorerie-livre` les fige ; ce qui suit la section
« Résultat » est écrit après, et tout écart entre ce qui était annoncé et ce qui
a été fait est déclaré là plutôt que corrigé ici.

## Ce que le lot demande, et ce qui était déjà tranché

Le livre fictif tient **trois tables** — `fund_proposal`, `fund_position`,
`fund_valuation` — et **aucune trésorerie** : `grep -i "cash|trésorerie|liquidit"`
sur `fund_book.py` et `fund_journal.py` ne rend rien. Or :

- **S1** exige un `cash_impact_eur` **signé** et le **rejet d'un achat que le
  cash ne couvre pas** ;
- **S2** exige chaque soir « solde stocké contre capital de départ plus somme
  des flux ».

**Le capital n'est plus en débat** : tranché par Daoudi le 2026-12-15 (ticket
`#1160`) à **10 000 €**, et `fund_limits.py` le porte déjà. Ce lot ne rouvre
donc aucun des sept cas qui demandent un « go ». La solvabilité est une règle
**mécanique** — on ne dépense pas ce qu'on n'a pas — et non une règle de la
charte P11, qui porte sur les limites d'allocation et reste, elle, en attente.

## LA PRÉMISSE DE LA SPÉCIFICATION EST FAUSSE, ET C'EST MESURÉ

`docs/parallele/p10-specs.md` écrit que la trésorerie « se décide avant d'être
écrite » parce qu'« ajouter une colonne à une table peuplée demande une
migration manuelle, Alembic ayant été retiré ». C'est vrai d'une **colonne**.
Ce ne l'est pas d'une **table**.

Mesuré dans le code, sans aucune lecture réseau :

- `app/main.py:197` appelle `init_db()` **au démarrage** ;
- `init_db` fait `Base.metadata.create_all` (`app/db/database.py:177`), qui
  **crée les tables manquantes** ;
- `_RECREATED_WHEN_EMPTY` ne contient que `transactions` et `oauth_tokens`
  (`database.py:136`), donc une table du fonds **vide** ne serait PAS recréée :
  une colonne neuve sur `fund_position` exigerait bien un DDL à la main.

**Conclusion, et c'est la décision de structure du lot : la trésorerie est une
TABLE à elle, pas une colonne.** Elle est créée au prochain déploiement, sans
aucun DDL manuel, et le lot n'a donc pas à s'arrêter en attendant une main.

Ce n'est pas qu'un contournement : c'est **le modèle du dépôt**. Le
portefeuille réel tient sa vérité dans `transactions` — un flux par événement —
et **recalcule toujours** positions, PRU et P&L. Un solde stocké est une valeur
qui peut dériver ; une somme de flux, non.

## Critères, et ce qui compte comme échec

- **C1 — le solde est RECALCULÉ, jamais stocké, et l'identité referme.**
  `solde = capital + Σ flux`, à **1e-9 €** près sur tout jeu de flux. Les trois
  termes sont **servis à côté du résultat**, comme les trois composantes de la
  liquidité nette : la soustraction doit se vérifier sans refaire les appels.
- **C2 — un achat que le cash ne couvre pas est REFUSÉ, avec sa raison**, et le
  refus est lisible dans le payload. Un achat refusé pour insolvabilité ne doit
  **pas** se confondre avec un refus de la charte ni avec une attente de
  séance : étiquette distincte, comme les trois `PENDING_REASON_*` existants —
  qui, eux, ne sont **pas** disjoints (cf. D240, ouverte le même jour).
- **C3 — le signe est éprouvé sur les cinq sens d'opération.** Apport de
  capital, achat, vente, dividende, frais : chacun doit porter le bon signe, et
  un test doit **échouer** si l'un d'eux est inversé. Un signe faux referme
  l'identité tout aussi bien — c'est la leçon de R115.
- **C4 — aucun DDL manuel, et c'est vérifié par un test.** La table neuve doit
  apparaître par `create_all` seul ; `tests/test_no_nominal_ddl.py` doit rester
  vert, c'est-à-dire qu'un schéma **déjà conforme** n'émet toujours aucun DDL.

## Ce que ce lot ne fait PAS

- **Il ne touche pas au capital** (10 000 €, tranché, ticket `#1160`).
- **Il n'applique aucune règle de la charte P11**, qui attend son « go ».
- **Il ne stocke aucun solde.** Si un solde devait un jour être stocké pour des
  raisons de performance, il le serait **à côté** du calcul et confronté à lui,
  jamais à sa place.
- **`null` n'est pas `0`.** Un flux dont le montant en euros n'est pas
  calculable — change muet — est `null` et nomme sa raison ; il n'est pas
  compté pour zéro dans le solde, et le solde devient alors **indéterminé**
  plutôt que faussement exact.
- **Aucun verdict.** La trésorerie dit ce qui est disponible, jamais s'il faut
  acheter.

## Trois faits établis AVANT de coder

1. **Le livre est VIDE** — 0 proposition, 0 ligne, 0 valorisation, relevé en
   production le 2026-12-21. Aucune donnée existante n'est donc en jeu, et
   c'est le bon moment pour poser une table.
2. **Le capital vaut 10 000 €**, et il est déjà lu par `fund_limits.py`.
3. **`create_all` tourne au démarrage** (ci-dessus), donc une table neuve ne
   demande aucune main.

## Résultat

À écrire après la construction. Les critères ci-dessus sont figés par le
premier commit de la branche `lot/r114-tresorerie-livre`.
