# R121-0 — Les chiffres « tels que connus à la date X » : ce que companyfacts permet

Phase 0 du lot P29 (`docs/parallele/lots.md`, « Phase 0 (0-1 mois) »). Rien
dans `app/` avant ce document. Rejouable :
`python -m scripts.measure_r121_pit_companyfacts` (lit `mesures/companyfacts.zip`,
le bulk SEC déjà sur le poste, et l'index des dépôts de la SEC pour la
vérification indépendante).

## Protocole, fixé AVANT toute lecture

**Panel, choisi par une règle** : les lignes ouvertes du portefeuille et la
watchlist au 2026-12-30 (MCP `portfolio_summary`, `watchlist`), restreintes aux
émetteurs qui déposent à la SEC. AIXA.DE en sort (aucun dépôt SEC). Dix titres :
EOG, TMDX, TTAN, RIO, BSX, ADBE, PODD, NAVN, RS, MPWR.

**Trois dates passées** : 2022-03-15, 2024-03-15, 2026-03-15. Mi-mars exprès :
les 10-K d'exercice clos au 31 décembre tombent entre fin janvier et début mars,
donc ces dates mettent la frontière « déposé / pas encore » au travail sur
plusieurs titres au lieu de la contourner.

**La règle point-in-time** : un fait est connu à la date X si et seulement si
sa date de dépôt (`filed`) est ≤ X. Pour une (notion, unité, période), la valeur
connue à X est celle du dépôt le plus récent parmi ceux déposés ≤ X.

**Notions mesurées** (annuelles, 10-K / 20-F) : chiffre d'affaires (premier
présent de `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`,
`SalesRevenueNet`, `ifrs-full:Revenue`), résultat net (`NetIncomeLoss`,
`ifrs-full:ProfitLoss`), total de l'actif (`Assets`, `ifrs-full:Assets`).

### Critères

- **C1 — l'historique des dépôts est gardé.** Pour que la règle ait un sens, le
  bulk doit porter un même fait autant de fois qu'il a été déposé (chaque 10-K
  republie l'exercice précédent), avec la valeur DE CE DÉPÔT. Passe si, sur le
  panel, au moins une (notion, période) apparaît sous ≥ 2 dépôts distincts sur
  chaque titre qui a déposé ≥ 2 rapports annuels. Échoue sinon : companyfacts
  ne garderait que la dernière valeur, et il faudrait une autre source.
- **C2 — le point-in-time change le chiffre servi.** Compter, sur les dix titres
  et les trois dates, les cas où « le dernier exercice connu à X » diffère de ce
  que donnerait une lecture naïve (la valeur d'aujourd'hui pour le même
  exercice, ou un exercice plus récent que X). Pas de seuil de passage : c'est
  le prix de l'ignorance, il se nomme.
- **C3 — la date de dépôt est la bonne.** Pour chaque rapport annuel retenu à
  C2, la date `filed` du bulk doit égaler la `filingDate` de l'index des dépôts
  de la SEC (`data.sec.gov/submissions`) pour le même numéro d'accession.
  Passe à 100 % ; un seul écart est nommé et fait échouer.
- **C4 — vérifié à la main sur 3 rapports annuels.** Pour trois couples (titre,
  date) tirés de C2, la valeur servie se retrouve dans le document du rapport
  sur EDGAR (texte du 10-K ou 20-F). Passe à 3 sur 3.
- **C5 — complétude.** Part des rapports annuels (10-K, 20-F, et amendements)
  de l'index des dépôts depuis 2010 dont le numéro d'accession est présent dans
  le bulk. Pas de seuil : un rapport absent est un trou du point-in-time, il se
  nomme titre par titre.
- **C6 — taille.** Lignes de faits (toutes notions, toutes unités, tous dépôts)
  par titre, puis sur tout le bulk, pour décider où la table vit (base, entrepôt
  Parquet, ou pas de table du tout pour une question « un titre à une date »).

## Résultats

*(rempli après la mesure)*
