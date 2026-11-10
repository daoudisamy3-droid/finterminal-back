# Lot 11b — le registre des affirmations du comité noté

Phase 0 : `docs/phase0/comite-note.md` (lot 11a, `#214`). Code :
`app/services/committee_claims.py` (la garde, pure), la table
`committee_claim` (`app/db/models.py`), `scripts/record_claim.py` (le seul
chemin d'écriture). Tests : `tests/test_committee_claims.py`.

## Ce qui est décidé

1. **Une affirmation est une ligne en ajout seul**, horodatée par la base
   (`server_default`), sans colonne de modification ni de verdict. La
   résolution du lot 11c écrira dans SA table : un verdict réécrit sur la ligne
   de l'affirmation ne serait plus opposable à qui l'a écrite.
2. **Le seul chemin d'écriture est un script local**, pour la raison du lot 1
   (`scripts/record_proposal.py`) : aucune route d'écriture, aucun outil MCP
   d'écriture. Coût assumé : on n'inscrit que depuis le poste, avec
   `DATABASE_URL`.
3. **Le catalogue porte les huit familles de la Phase 0 §3, et n'en ouvre
   qu'une : `total_return`**, relu sur `ticker_ohlcv` `1day`. C'est la seule
   dont le verdict ne dépend pas du jour de la relecture (le facteur
   d'ajustement des dividendes se simplifie). Les sept autres sont refusées
   AVEC leur raison mesurée, que l'agent reçoit telle quelle :
   - `price_level` — dérive jusqu'à 10,47 % (RIO, décembre 2024) ; ne s'ouvrira
     jamais, l'agent reformule en rendement depuis le cours du jour ;
   - `price_return` — 23 fenêtres sur 192 changent de côté d'un seuil contre le
     total ; ne s'ouvrira jamais ;
   - `price_target`, `macro_us_series` — ne se relisent pas : attendent le job
     de résolution à l'échéance du lot 11c ;
   - `eps_consensus` (périmètre du job de capture), `earnings_surprise` (deux
     formes sans clé commune), `short_interest` (US, 11 à 25 j de retard) —
     relisibles, mais leur règle de lecture n'est pas écrite.
4. **`return_basis` est obligatoire et ne vaut que `total`** : une affirmation
   qui ne dit pas quel rendement elle vise se tranche au hasard de la lecture.
5. **Le seuil est en points de pourcentage** (`-15` = −15 %), borné au-dessus de
   −100 % : en dessous, l'affirmation est décidée d'avance.
6. **L'outil qui tranche (`resolution_tool`) vient du catalogue**, écrit dans la
   ligne et refusé en entrée : un agent qui choisirait l'outil qui le juge
   choisirait son verdict.
7. **L'horizon reprend les bornes du lot 1** (1 à 1 826 jours) — même
   dispositif, même durée de vie.

## Le prix

- une table neuve : `create_all` la crée au démarrage, **aucun `ALTER TABLE`**
  (ce n'est pas une colonne ajoutée à une table peuplée) ;
- aucun outil MCP ajouté, aucune route : 91 outils au compteur de la pile ;
- ouvrir une variable casse `test_le_catalogue_couvre_les_huit_familles…` :
  c'est voulu, ouvrir est une décision qui s'écrit ici.

## Ce que ce lot ne fait pas

- **aucune lecture** : ni route, ni outil, ni résolution — lot 11c ;
- aucun lien vers une proposition du lot 1 : la notation est par agent et par
  côté, le rattachement à un dossier se décidera avec la liste figée des
  risques (11d) ;
- aucune notation, aucun Elo, aucune inversion des rôles — 11c.
