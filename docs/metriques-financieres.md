# Ratios annuels du screener (XBRL)

`app/services/financial_metrics.py` (pur) calcule la ligne d'un émetteur depuis
ses séries annuelles. La même fonction sert `financial_metrics` (bulk SEC,
`scripts/refresh_bulk_facts.py`) et `cvm_financial_metrics` (Brésil,
`docs/cvm-bresil.md`) ; `/screener` lit les deux. La mesure des ratios v1 est
dans `docs/phase0/phase0_bulk_screener.md` ; rien n'est recopié ici.

## Décidé

- **L'extraction des concepts n'est pas redéfinie ici** : elle vit dans
  `xbrl_facts`, partagée avec `/fundamentals/long`.
- **Exercice de référence : le plus récent qui porte un résultat net**, pour ne
  pas dater la ligne d'un bilan dont les ratios ne viennent pas.
  `fiscal_period_end` est stocké avec l'année : les clôtures s'étalent sur
  plusieurs mois.
- **Toujours une ligne**, même toute à `null` (dépôts `ffd`, `cef`) : un
  émetteur n'est jamais exclu en silence.
- **Fonds propres ≤ 0 : `roe` et `lt_debt_to_equity` à `null`.** Le quotient
  aurait le signe inversé.
- **Croissance annuelle composée seulement si les deux bornes sont > 0** : une
  borne négative donnerait en Python un nombre complexe, sans exception.
- **Montants bruts en dollars seulement.** Les colonnes n'ont pas de devise ;
  pour un émetteur en euros ou en yens elles restent `null`, les ratios, sans
  unité, sont calculés.
- **Aucun ratio qui demande le cours** (P/E, P/B) dans cette table.
- **Rafraîchissement manuel**, à la saison des 10-K et 10-Q
  (`docs/scheduled-refreshes.md`).
