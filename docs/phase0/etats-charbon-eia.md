# R149-5b / P25-5b — réserves de charbon des États (EIA, fichier complet `INTL`)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Lot P25, après R149 (`etats-budget-dette.md`, §5 et §6) et
R149-5a (`etats-ressources-bm.md`, la découpe de R149-5).

**Critères écrits AVANT la lecture**, dans la docstring de
`scripts/measure_r149_5b_charbon_eia.py`, premier commit de la branche
`lot/r149-5b-charbon-eia`. Rejouer :
`python -m scripts.measure_r149_5b_charbon_eia` (réseau, sans clé, une
dizaine de secondes). Gel : `etats-charbon-eia.json`.

## Ce qui était déjà tranché

- R149 : le fichier complet de l'EIA (16,7 Mo) ne porte qu'une famille de
  réserves, le charbon, et les valeurs y sont **reconduites** : les 40 pays
  du panel ont la même valeur au moins trois ans de suite.
- L'API v2 de l'EIA exige une clé (compte par e-mail, non créé) ; le fichier
  complet, non.
- `curl` avait reçu un 403 d'Akamai à R149, httpx un 200.

## Critères, fixés d'avance

- **C1 — licence** lue ce jour sur une page de l'EIA, phrase recopiée.
- **C2 — couverture** : au moins 30 pays sur 40 avec une valeur numérique.
- **C3 — forme** : une seule unité, un `last_updated` par série.
- **C4 — reproductibilité** : l'année « constante depuis » égale celle de R149
  pour au moins 38 pays sur 40.
- **C5 — zéro et absence** comptés à part ; un marqueur n'est jamais une valeur.
- **C6 — réseau** : 200 par httpx avec l'en-tête du dépôt, moins de 50 Mo ;
  sinon sortie 3, rien d'écrit.

## Résultat (2027-01-01 à 17:29 UTC)

| critère | mesure | verdict |
|---|---|---|
| C1 | « U.S. government publications are in the public domain and are not subject to copyright protection » (`eia.gov/about/copyrights_reuse.php`) ; champ `copyright` : `None` sur les 230 séries | rempli |
| C2 | 40/40 | rempli |
| C3 | une unité, `million short tons` (code `MST`) ; `last_updated` 2026-11-19 sur les 230 | rempli |
| C4 | 40/40 identiques à R149 | rempli |
| C5 | 7 pays du panel à 0 en dernière valeur (Arabie saoudite, Autriche, Danemark, Émirats, Israël, Singapour, Suisse) ; 132 entités sur 230 ; marqueurs : `--` 126, `NA` 23, `ie` 20 | — |
| C6 | 200, 16 709 498 octets en 4,4 s, serveur IIS | rempli |

- **Manifeste** (`opendata/bulk/manifest.txt`) : jeu `INTL` modifié le
  2026-12-15 ; `Last-Modified` du zip : 2026-12-18. L'EIA ne donne aucun
  calendrier : d'où un job hebdomadaire et un âge sur le jour de vérification.
- **Entités** : 225 codes ISO3 et cinq autres (`WORL` monde, `DEUW`
  Allemagne de l'Ouest, `NLDA` Antilles néerlandaises, `USIQ`, `HITZ`),
  servis marqués `is_country: false`.
- **Paliers** : la dernière valeur distincte date de 2008, 2009, 2010, 2014,
  2018 ou 2022 selon le pays — l'EIA révise par à-coups. Médiane 2014 sur le
  panel, **2018 hors les sept pays à 0**. États-Unis 273 244, Chine 173 108,
  Russie 178 757, Australie 164 765, Inde 140 795 millions de tonnes courtes.

## Trouvé en codant

- **Martinique** (`MTQ`) : 0 publié de 2008 à 2016, puis `ie` (2017-2021) et
  `NA` (2022-2023). Sa dernière année servie est donc **2016**, et la vue
  d'ensemble la range parmi les 0 avec SA dernière année : un 0 de 2016 n'est
  pas un 0 de 2025. C'est pourquoi chaque ligne de `/coal` porte
  `last_year`, pas seulement la valeur.

## Ce qui est livré

- `app/services/eia_coal.py` (lecteur pur + client compté `eia_coal`),
  tables neuves `eia_coal_series` / `eia_coal_values` (`create_all`, aucun
  DDL), `scripts/refresh_eia_coal.py`.
- **Seconde étape du job `worldbank_wdi`** (mercredi 04:30 UTC), et non un
  job neuf : **aucun service Railway à créer**, comme la part hors bourse
  vendue à découvert de R72-2a. Après la Banque mondiale : un refus de l'EIA
  ne la prive de rien. Jeu `eia_coal` dans `/health` et le surveillant, seuil
  10 jours sur `checked_on`.
- `GET /api/v1/macro/states/coal/{entity}` et `/coal`, outil MCP
  `macro_states_coal` (lecture) : 167 outils, 108 dans le module data.
  Chaque série sert `unchanged_since` et `repeated_years`.

## Ce que ce lot ne fait PAS

- Ni pétrole ni gaz : R149-5c (aucune source libre trouvée à R149).
- Aucune réserve « rafraîchie » par un calcul : la valeur est celle de l'EIA,
  avec l'année où elle a cessé de bouger.
- Pas d'écran : ligne F199 de la file.

## Rejouer

```bash
python -m scripts.measure_r149_5b_charbon_eia   # la mesure
python -m scripts.extract_eia_coal_fixture      # l'extrait réel des tests
python -m scripts.refresh_eia_coal --dry-run    # le job, sans écrire
```
