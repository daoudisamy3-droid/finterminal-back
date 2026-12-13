# Les industries Fama-French à 48 dans le screener

`app/services/fama_french.py` : une table publiée qui range un code SIC dans une
industrie, et non un modèle (aucun rendement, aucune régression). Servie par le
screener : filtre `ff48`, étiquette par ligne, facettes (R62-1, `#387`). La
mesure est dans `docs/phase0/sic-fama-french.md` ; rien n'est recopié ici.

## Décidé

- **La reprise de la table est une décision de Daoudi** (arbitrage `#385`,
  « si gratuit ») : la source est gratuite mais ne publie aucune condition
  d'utilisation, seulement un copyright. La source et le copyright voyagent dans
  `/screener/options` (`ff48_source`).
- **48 industries et non 12** : le fourre-tout de la version à 12 est implicite
  et ses industries nommées restaient sous le seuil de couverture.
- **Un code non rangé, ou tombé dans « Other », rend `null`** : jamais
  l'industrie voisine, jamais « Other » comme une industrie, ni à l'affichage ni
  au filtre.
- **Aucune colonne** : le filtre se traduit en plages sur `discovery_metrics.sic`,
  déjà indexée, donc aucun `ALTER TABLE`.
- **Le libellé ne voyage pas par ligne** : la ligne porte le code court et le
  numéro, le libellé vit une fois dans les facettes.
- **Les tables sont générées depuis le gel** de la mesure, jamais retapées ; un
  test les compare.
