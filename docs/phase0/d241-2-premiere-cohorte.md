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

## Résultat

(à remplir après la mesure)
