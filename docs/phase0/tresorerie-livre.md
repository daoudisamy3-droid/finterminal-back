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

**Lu le 2026-12-21. LA PRÉMISSE DU LOT ÉTAIT FAUSSE, et c'est le résultat
principal.** Le livre a une trésorerie, elle est juste, et le refus que S1
réclame existait déjà.

### Ce qui existait, mesuré

| contrôle | résultat |
|---|---|
| trésorerie d'un livre vide | **10 000 € = le capital** |
| un achat retire notionnel **et** frais | 10 000 → **8 990 €** sur une ligne de 1 000 € |
| achat que le cash ne couvre pas | **BLOCK `insufficient_cash`** |
| colonne de solde dans les quatre tables | **aucune** |

La trésorerie vit dans **`app/services/fund_limits.py`** (`fund_snapshot`), et
non dans les deux fichiers sur lesquels `p10-specs.md` a fait son `grep`
(`fund_book.py`, `fund_journal.py`). Le `grep` était juste ; **son périmètre ne
l'était pas**, et c'est de là que vient la phrase « le livre n'a pas de
trésorerie ».

**Les quatre critères sont donc jugés sur une matière différente de celle qui
était annoncée, et c'est déclaré ici plutôt que réécrit plus haut :**

- **C1 — satisfait, et il l'était déjà.** Le solde n'est **jamais stocké** : il
  est recalculé depuis le capital et les opérations, exactement le modèle de
  `transactions` pour le portefeuille réel. Ce lot ajoute que les **trois
  termes sont servis** (`capital_eur`, `cash_flows_total_eur`, `cash_eur`) et
  que leur identité est vérifiée (`cash_reconciles`), à 1e-9 € près.
- **C2 — satisfait, et il l'était déjà** : `insufficient_cash` → `BLOCK`, avec
  son code propre, distinct des limites de ligne et de secteur.
- **C3 — satisfait pour les deux sens qui existent.** Le livre ne connaît que
  l'entrée et la sortie : ni dividende, ni frais isolé, ni apport de capital en
  cours de route. Les cinq sens annoncés dans les critères n'existent donc pas,
  et **on ne fabrique pas les trois autres** pour satisfaire un critère écrit
  trop large.
- **C4 — SANS OBJET, et c'est la meilleure nouvelle.** Aucune table n'est
  ajoutée, donc la question du DDL ne se pose plus. Le raisonnement reste vrai
  et vaut d'être gardé : `init_db` (`app/main.py:197`) appelle `create_all`,
  donc une table neuve n'aurait demandé aucune main — `_RECREATED_WHEN_EMPTY`
  ne portant que `transactions` et `oauth_tokens`, une **colonne** neuve, si.

### Ce qui manquait vraiment, et qui est livré

**`cash_impact_eur` signé par opération.** `fund_snapshot` tenait une somme
courante sans jamais dire d'où elle venait. Chaque opération porte désormais
son impact **signé** — négatif à l'achat, positif à la sortie — avec son
notionnel et son frais à côté.

Les flux sont **construits là où la trésorerie se calcule**, et la trésorerie en
découle. Un second calcul ailleurs aurait divergé sur le cas limite — une
sortie dont le produit est inconnu — sans qu'aucun test ne casse. C'est la règle
de `total_return.py` et du parseur TwelveData, sur un troisième chemin.

**S2 est satisfait par construction, et on le dit au lieu de le mimer.** La
spécification demande « solde stocké contre capital plus somme des flux ».
Aucun solde n'étant stocké, il n'y a rien à rapprocher : l'identité est vraie
par construction, et c'est **elle** qui est servie (`cash_reconciles`), pas un
rapprochement qui comparerait un nombre à lui-même.

### LA TROUVAILLE : l'aller-retour ne coûte QU'UN frais

Mesuré sur une sortie au prix d'entrée, donc sans gain ni perte :

| | |
|---|---:|
| coût prélevé | **10,00 €** |
| un frais | 10,00 € |
| deux frais | 20,00 € |
| **frais réellement comptés** | **1,0** |

`#714` retire l'hypothèse de 1 % « **à chaque achat** » — l'asymétrie est donc
*voulue à l'achat*. Mais sa conséquence à la vente n'était écrite nulle part :
**un vrai courtier prélève sur les deux jambes**, donc l'hypothèse est prudente
à l'achat et **optimiste à la vente**.

Le manque, par taille de ligne :

| poids de la ligne | notionnel | frais de vente non prélevé | part du fonds |
|---|---:|---:|---:|
| 5 % | 500 € | 5,00 € | **0,05 %** |
| 10 % | 1 000 € | 10,00 € | **0,10 %** |
| 20 % (la limite) | 2 000 € | 20,00 € | **0,20 %** |

Par aller-retour, et cela se cumule sur la vie du fonds. Comme ce chiffre
remonte dans la valeur du fonds, il **flatte aussi la notation** — alpha et
rendements compris.

**Rien n'est corrigé ici, et c'est délibéré** : changer la convention de frais
touche `#714`, une décision de Daoudi. On ne retouche pas une hypothèse
d'arbitrage par un correctif. La convention est donc **servie**
(`fee_convention.charged_on: "buy_only"`, `round_trip_fees_charged: 1`,
`round_trip_fees_real: 2`) pour que le chiffre cesse d'être muet, et la
décision est ouverte en dette **D241**.

**Suite (2026-12-25)** : Daoudi a tranché au ticket `#1317` — 1 % à la vente
aussi, sur le montant de l'ordre de vente, déduit du cash récupéré. Depuis D241,
`charged_on: "buy_and_sell"` et `round_trip_fees_charged: 2` : le tableau
ci-dessus décrit l'état d'avant. Le script de mesure rejoue donc aujourd'hui
**2,0** frais par aller-retour, et son gel du 21/12 reste la preuve de l'écart.

### Un garde-fou mort, trouvé par un test qui avait tort

Premier essai du test de trou : mettre `exit_price` à `None`. Il a échoué, et
**c'est le test qui se trompait**. `position_status` ne rend `STATUS_CLOSED`
que si `exit_price` existe, donc le `price is None` de la branche des soldées
est **inatteignable par construction** — la porte d'état l'a déjà écarté. Sans
prix de sortie, la ligne est simplement OUVERTE.

Le trou réel passe par `exit_fx_rate_to_eur`, c'est-à-dire **une BCE muette au
moment de la sortie** — le cas de la dette D240, ouverte le même jour sur un
autre chemin. La trésorerie sort alors en `null`, pas en partielle.

### Rejouer

```bash
python -m scripts.measure_tresorerie_livre   # aucun reseau, aucune base
```

Gel : `tresorerie-livre.json`.
