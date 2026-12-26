# D241-2 — le rendement du livre fictif net de frais : la première cohorte

## La question

`#1317` (Daoudi) : « les rendements se calculent nets de frais » — 1 % à
l'achat et 1 % à la vente, chacun sur le montant de son ordre. Le taux de
réussite et le rendement moyen réalisé le sont depuis `#1329`. Le TWR, le
drawdown et l'alpha du livre sont restés bruts, pour une raison écrite dans
`fund_scorecard.NET_OF_FEES` : `chain_linked_returns` fait payer le frais
d'entrée à une ligne qui ENTRE (elle pèse à son coût au dénominateur), mais
les lignes déjà en place à la PREMIÈRE séance chaînée n'ont pas de séance
d'entrée dans la chaîne — elles n'y paieraient jamais leur frais.

La règle proposée : si le job écrit une valorisation **à la séance d'entrée**,
et qu'elle vaut le coût, alors la première cohorte peut entrer au dénominateur
du premier rendement à `coût × (1 + f)` — exactement comme une ligne qui entre
plus tard. La production ne peut pas trancher : mesuré au MCP le 2026-12-26
vers 21:45 UTC, `fund_book` sert **0 ligne** et `fund_scorecard` **0 séance**.
La mesure se fait donc sur le JOB lui-même, sur un vrai moteur SQLite en
mémoire, avec des doubles de source.

## Critères, fixés AVANT de lancer la mesure

Cinq scénarios, chacun rejoué par `FundBookService.run_evening` :

| | scénario |
|---|---|
| A | proposition du matin, job le soir même (ligne en dollars) |
| B | proposition du soir, après la clôture : entrée à la séance suivante |
| C | séance d'entrée sans fixing BCE : entrée reportée (D243) |
| D | job absent deux soirs : l'entrée est posée en retard, sur une séance passée |
| E | ligne en euros (taux 1) |

Le change varie d'un jour à l'autre, pour que l'égalité coût = valeur ne soit
pas une coïncidence d'un taux unique.

- **C1** — une valorisation existe à `entry_date` : **5 sur 5** exigés.
- **C2** — à cette séance, `|value_eur − cost_eur| ≤ 1e-9 × cost_eur` :
  **5 sur 5** exigés.

Si C1 et C2 passent : la première cohorte paie son frais d'entrée au premier
rendement chaîné, sur `coût × (1 + f)`. Si l'un échoue : la règle ne
s'applique qu'aux lignes dont la séance d'entrée est valorisée, et les autres
sont COMPTÉES comme frais non prélevés dans le payload, jamais devinés.

Rejouer : `python -m scripts.measure_d241_2_premiere_cohorte`.

## Résultat — mesuré le 2026-12-26 vers 22:10 UTC, sur le pilote local

| | entrée | séances valorisées | valeur à l'entrée | coût | écart | C1 | C2 |
|---|---|---|---|---|---|---|---|
| A | 20/10 | 20, 21 | 1 000,0000000000001 | 1 000,0000000000001 | 0 | ok | ok |
| B | 21/10 | 21, 22 | 999,9999999999999 | 999,9999999999999 | 0 | ok | ok |
| C | 21/10 (reportée du 20, sans fixing) | 21, 22 | 999,9999999999999 | 999,9999999999999 | 0 | ok | ok |
| D | 19/10 | 19, 21, 22 | 1 000,0000000000001 | 1 000,0000000000001 | 0 | ok | ok |
| E | 20/10 (euros) | 20, 21 | 1 000,0000000000001 | 1 000,0000000000001 | 0 | ok | ok |

**C1 : 5 sur 5. C2 : 5 sur 5.** L'égalité n'est pas un arrondi : l'écart est
`0,0` exactement, parce que les deux nombres sont le même produit — quantité ×
clôture d'entrée × fixing d'entrée — calculé deux fois (`_resolve_entry` puis
l'étape 3 de `run_evening`, qui valorise la séance d'entrée quand ce n'est pas
celle du jour). Le scénario D le montre : le job absent deux soirs pose
l'entrée du 19 en retard ET valorise le 19.

**Ce qui en sort** (`fund_scorecard.chain_linked_returns_net`) :

- l'achat pèse `coût × (1 + f)` au dénominateur de la séance d'entrée ; la
  première cohorte le paie au premier rendement chaîné, sur la valeur de sa
  séance d'entrée — qui EST le coût (C2). À frais nul, cette branche rend la
  valeur de la veille : le brut ne change pas ;
- la vente pèse `valeur × (1 − f)` au numérateur de la séance de sortie.
  Conséquence vérifiée en test : un livre d'une seule ligne soldée rend au TWR
  son rendement réalisé net, au centime ;
- une ligne dont la séance d'entrée ou de sortie n'est dans aucune paire
  chaînée (séance écartée, valorisation absente faute de fixing ou de plan de
  divisions) ne paie pas ce frais-là — on ne sait pas sur quoi le prélever —
  et elle est COMPTÉE sous `book.fees_not_charged`.

**Ce que la mesure ne couvre pas** : les cas où l'étape 3 n'écrit pas la
séance d'entrée (`no_split_plan`, fixing absent le jour même de la
valorisation). La règle ne les devine pas, elle les compte.
