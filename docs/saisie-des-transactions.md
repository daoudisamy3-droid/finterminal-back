# La seule table non reconstructible — import et règles de la base

Fichiers : `app/services/portfolio_import.py`,
`app/services/transactions_contract.py`.

**Import Excel** (`docs/phase0/phase0_portefeuille.md` §11.1) : `replace=true`
est le seul chemin qui peut vider la table.

- la purge n'est validée que si l'import a produit quelque chose, dans la même
  session ;
- ce qui est écrasé est **rendu** à l'appelant ;
- une ligne sans change, ou dans une devise autre que l'euro et le dollar, est
  comptée illisible et annule le remplacement ;
- la liste des erreurs est plafonnée, leur nombre jamais.

**Règles tenues par la base** (`docs/phase0/contrat-transactions.md`) : les
règles qui ont tenu sur les opérations réelles sont des contraintes, pour que
ni l'import, ni une restauration, ni une commande directe ne les contournent.

- deux candidates écartées : l'une refusait une vente réelle, et l'ISIN reste
  facultatif à la saisie ;
- une énumération qui grandit exige un DDL passé à la main
  (`scripts/transactions_contract_ddl.py`).
