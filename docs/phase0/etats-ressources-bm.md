# R149-5a / P25-5a — terres arables, rentes des ressources et eau (Banque mondiale, WDI)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Lot P25, après R149 (`etats-budget-dette.md`, couverture).

**Critères écrits AVANT la lecture**, dans la docstring de
`scripts/measure_r149_5a_ressources_bm.py`, premier commit de la branche
`lot/r149-5-ressources-etats`. Rejouer :
`python -m scripts.measure_r149_5a_ressources_bm` (réseau, sans clé, environ
une minute). Gel : `etats-ressources-bm.json`.

## La découpe de R149-5

R149-5 mêlait trois sources que rien ne relie : la Banque mondiale (un code
de plus dans un job existant), le fichier complet de l'EIA (16,7 Mo, un
lecteur et un job neufs) et une source de réserves prouvées de pétrole et de
gaz qui n'est pas encore trouvée. Découpée le 2027-01-01 :

- **R149-5a** (ce lot) — terres arables, rentes des ressources, rentes
  pétrolières, eau renouvelable par habitant, stress hydrique ;
- **R149-5b** — réserves de charbon de l'EIA, avec l'année où la valeur a
  cessé de bouger ;
- **R149-5c** — réserves prouvées de pétrole et de gaz : chercher une
  publication libre avant de demander la clé EIA.

## Ce qui était déjà tranché

- R149 : les cinq séries couvrent 40 pays sur 40, mais les rentes s'arrêtent
  en 2021 et l'eau en 2022 **pour tous les pays à la fois** (0/40 récents).
- Le job `worldbank_wdi` (R131) et la table `world_bank_indicator_values`
  sont génériques : ajouter cinq codes à `wdi.INDICATORS` suffit, aucune
  table, aucune colonne, aucun service Railway neuf (R149-2b l'a mesuré).

## Critères, fixés d'avance

- **C1 — licence** `CC BY-4.0` lue dans les métadonnées de chaque série.
- **C2 — couverture** : au moins 30 pays sur 40 avec au moins une valeur.
  La récence n'est pas une condition d'entrée : elle est **servie**.
- **C3 — sens** : rentes pétrolières ≤ rentes totales ; terres arables entre
  0 et 100 % ; eau par habitant et stress hydrique positifs (le stress peut
  dépasser 100 %).
- **C4 — la règle d'âge** : retard = année de publication de la base moins
  dernière année remplie ; **figée à 3 ans ou plus**. Elle tient si aucune
  des cinq séries déjà servies ne dépasse le seuil sur plus de 2 pays du
  panel, et si les rentes et l'eau le dépassent sur au moins 30.

## Résultat (2027-01-01, base WDI du 2026-12-16)

| série | licence | unité (source) | producteur | panel | années | retard médian |
|---|---|---|---|---|---|---|
| `AG.LND.ARBL.ZS` terres arables | CC BY-4.0 | % of land area | FAO | 40/40 | 1961 → 2024 | 2 ans |
| `NY.GDP.TOTL.RT.ZS` rentes des ressources | CC BY-4.0 | % of GDP | Banque mondiale, *Changing Wealth of Nations* | 40/40 | 1970 → **2021** | **5 ans** |
| `NY.GDP.PETR.RT.ZS` rentes pétrolières | CC BY-4.0 | % of GDP | idem | 40/40 | 1970 → **2021** | **5 ans** |
| `ER.H2O.INTR.PC` eau renouvelable par habitant | CC BY-4.0 | m³ | FAO, AQUASTAT | 40/40 | 1961 → **2022** | **4 ans** |
| `ER.H2O.FWST.ZS` stress hydrique | CC BY-4.0 | % | FAO, AQUASTAT | 40/40 | 1962 → **2022** | **4 ans** |

- **C1, C2, C3 remplis.** 10 828 paires pays-année de rentes : aucune rente
  pétrolière au-dessus du total ; aucune valeur hors bornes.
- **C4 rempli.** Calibrage sur les séries déjà servies, 40 pays : croissance
  et population à 1 an pour les 40 ; inflation 1 an (38) ou 2 ans (2) ;
  réserves hors or et mois d'importations 1 an (38), 2 ans (1) et **44 ans
  pour l'Iran** (dernière valeur 1982) — le seul pays au-delà du seuil, et
  la règle le nomme à juste titre. Rentes et eau : au-delà du seuil pour les
  40 pays.
- **Servi** : chaque série porte `latest_lag_years` et `frozen_at_source`
  (toutes les séries de la route, pas seulement les cinq neuves) ; `null`
  quand il n'y a ni dernière valeur ni date de publication, jamais « à
  jour » par défaut.
- **Trouvé en vérifiant** : le stress hydrique dépasse 100 % sans erreur
  (prélèvements au-delà de la ressource renouvelable : Émirats 1 867 % en
  2005, Arabie saoudite 974 % en 2022), et il n'a **aucun agrégat** à la
  source (monde, UE, revenu élevé : `null`). Servi tel que publié.
- Exemple, Arabie saoudite : terres arables 2,0 % (2024), rentes des
  ressources 25,6 % du PIB dont pétrole 23,7 % (2021, figées), eau
  renouvelable 74,6 m³ par habitant, stress hydrique 974 % (2022, figés).

## Ce que ce lot ne fait PAS

- Pas de réserves prouvées (charbon, pétrole, gaz) : R149-5b et R149-5c.
- Pas de rentes plus récentes reconstruites par un calcul : la Banque mondiale
  ne les publie plus depuis 2021, on le dit.
- Aucun écran : la route pays et l'outil `macro_world_bank_country` servent
  les cinq séries dès le prochain passage du job (mercredi 2027-01-06,
  04:30 UTC), **seulement quand on les nomme**. Le défaut reste les trois de
  R131 (le front écrit le code brut d'un indicateur qu'il ne connaît pas).
  L'écran est la ligne front F198.
