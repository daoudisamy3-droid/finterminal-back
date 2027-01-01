# Badges matières premières — horizons par catégorie et historique CFTC

Décision du 2027-01-01. Deux routes en lecture seule pour les badges
agrandissables de Marchés › Matières premières (front). Code :
`app/services/commodity_performance.py`, `app/services/cot_positioning.py`
(`build_contract_history`), `app/services/cftc.py` (`get_history`).

## 1. `GET /markets/commodities-performance`

Les neuf contrats de `YAHOO_COMMODITIES`, regroupés en quatre catégories
(métaux précieux, énergie, métaux industriels, agriculture), chacun sur quatre
horizons : séance, semaine, mois, un an.

- **Calcul** : celui des secteurs (`sector_performance.performance`) —
  horizons calendaires, `R` = dernière séance au plus tard à la borne, `null`
  nommé sans séance de référence, bougie en cours écartée et dite.
- **Série lue en `2y`** : le `1y` de Yahoo s'arrête avant la borne d'un an
  (mesuré en F12-0 sur les secteurs).
- **Base** : la série du détail `/markets/commodities/{symbol}` — contrat le
  plus proche de Yahoo (`GC=F`…), changements d'échéance sans raccord. Chaque
  ligne porte la base de `commodity_detail.SERVED`. Ce n'est PAS le contrat
  coté des cartes de `/markets/commodities` (`listed_contract`). Mesuré le
  2027-01-01 : le gaz fait −21,9 % sur la semaine calendaire en série
  continue, la carte −15,2 % sur cinq séances du contrat coté ; ni le contrat
  ni la définition de la semaine ne sont les mêmes.
- **Aucun chiffre de catégorie** : aucune pondération publiée ne fait
  d'« or + argent + platine » un indice. Une moyenne serait un indice inventé.
- Réponse mesurée : 7 906 octets.

### Pourquoi pas un `perf_1y_pct` sur `/markets/commodities`

Le contrat coté y est lu en `1y` (`yfinance_service`) : le `1y` de Yahoo
s'arrête avant la borne d'un an (F12-0), donc un horizon d'un an y serait
`null` ou raccourci sans le dire. Mesuré au MCP le 2027-01-01 : `perf_ytd_pct`
y est servi `null` pour les neuf. Passer cette lecture en `2y` toucherait la
fiche partagée par les indices, les devises et les matières : hors périmètre.

## 2. `GET /macro/cftc/positioning/{contract}/history`

Les ~166 rapports COT d'un des neuf contrats de `cot_positioning.CONTRACTS`,
du plus récent au plus ancien, mêmes champs que le positionnement rapport par
rapport (`long`, `short`, `net`, `net_change_1w` avec la même règle d'écart de
5 à 9 jours, `open_interest`, `net_pct_open_interest`). Aucun percentile par
ligne : un rang n'a de sens que sur une fenêtre pleine.

- **Même requête Socrata, même clé de cache** que `/cftc/positioning` : tous
  les codes du même rapport sont demandés, donc aucun appel de plus quand la
  section Positionnement a été lue dans les 6 h.
- Contrat hors liste : 422 avant tout appel.
- Réponse mesurée : ~31 Ko (GC, 166 rapports).

Pas de Brent (ICE Futures Europe : la CFTC ne le publie pas), ni platine, blé,
maïs (publiés par la CFTC mais absents de la liste mesurée) : les ajouter
demande de mesurer leurs codes, comme les neuf l'ont été.

## 3. Fraîcheur

Aucun jeu n'est reconstruit : les deux routes lisent en direct (cache Yahoo,
cache CFTC de 6 h). Rien à ajouter au bloc `freshness` de `/health` ; la date
de chaque séance (`d`, `ref_date`) et du rapport (`last_report_date`,
`data_age_days`, `dataset_last_modified`) est dans la réponse.
