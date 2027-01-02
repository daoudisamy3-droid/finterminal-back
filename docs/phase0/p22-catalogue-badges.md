# R157 (P22-7) — S20, le catalogue des badges de Matières premières : ce qui est servi et ce qui ne l'est pas

Rejouable, sans réseau : `python -m scripts.measure_p22_catalogue` (puis `--freeze` →
`docs/phase0/p22-catalogue-badges.json`). Le script relit la liste des outils par
`list_tools()` (**173 outils** le 2027-01-02, tous ceux qu'il nomme y sont) et les
observations faites au MCP FinTerminal le 2027-01-02 entre 03:00 et 03:10 UTC, figées dans
`docs/phase0/p22-catalogue-mcp.json`. Les critères C1 à C7 sont dans le docstring, poussés
dans un commit **avant** la première lecture au MCP (`git log` de la branche). Rien dans `app/`.

## Le compte (C1, C2)

- **39 badges, pas 28.** Le tableau « Badges, par famille » de S20 en nomme 39 (le gaz
  naturel en fait deux, États-Unis et Europe). La file annonçait 28 : l'écart est dit, la
  table suit la spécification.
- 39 × 12 = **468 cases**, dont **58 « sans objet »** fixées d'avance par famille (un indice
  n'a ni échéances, ni stocks, ni CFTC ; S20 ne nomme de lien que pour l'or, l'argent, le
  pétrole, les engrais, les cultures et El Niño).

| statut | cases | ce que ça veut dire |
|---|---:|---|
| servi | **113** | un outil présent sert ce badge, première date lue dans le payload |
| partiel | **46** | servi, mais en mensuel là où S20 veut du quotidien, ou un stock sans consommation |
| branché, vide | **27** | l'outil existe, la table est encore vide (El Niño, FAO, FAOSTAT : job `bis` de 07:20 UTC) |
| mesuré, pas branché | **9** | une Phase 0 a montré la source servable (USGS R156, Banque d'Angleterre R155) |
| écartée | **38** | la source a été mesurée et écartée, raison citée (USDA : clé ; AMIS : injoignable ; Jacks : 403 ; Grilli-Yang : site disparu) |
| non mesuré | **177** | personne n'a cherché de source : **jamais « aucune source gratuite »** |
| sans objet | 58 | — |

**177 cases sur 410 applicables n'ont jamais été cherchées** (199 avant R158). Le spec
demande « grisé avec sa raison » : pour ces cases la seule raison honnête est « pas encore
cherché », pas « aucune source gratuite ».

## La table

`S` servi · `p` partiel · `v` branché, vide · `m` mesuré, pas branché · `x` écartée · `.` non
mesuré · `-` sans objet. Colonnes : 1 très long terme, 2 prix récent, 3 échéances, 4 stocks,
5 production par pays, 6 échanges, 7 CFTC, 8 saisonnalité, 9 liens, 10 volatilité,
11 publications, 12 entreprises.

```
badge                    1  2  3  4  5  6  7  8  9 10 11 12
petrole_wti              m  S  .  p  .  .  S  S  S  S  .  S
brent                    S  S  .  p  .  .  .  S  S  S  .  S
gaz_us                   S  S  .  p  .  .  S  S  -  S  .  S
gaz_europe               S  p  .  .  .  .  .  S  -  p  .  S
charbon                  S  p  .  .  .  .  .  S  -  p  .  S
or                       S  S  .  .  m  .  S  S  S  S  .  S
argent                   S  S  .  .  m  .  S  S  S  S  .  S
platine                  S  S  .  .  .  .  .  S  -  S  .  .
palladium                x  .  .  .  .  .  .  .  -  .  .  .
cuivre                   S  S  .  .  m  .  S  S  -  S  .  .
aluminium                S  p  .  .  m  .  .  S  -  p  .  .
nickel                   S  p  .  .  m  .  .  S  -  p  .  .
zinc                     S  p  .  .  m  .  .  S  -  p  .  .
minerai_de_fer           S  p  .  .  m  .  .  S  -  p  .  .
lithium                  x  .  .  .  m  .  .  .  -  .  .  .
ble                      S  S  .  x  v  x  .  S  v  S  .  S
mais                     S  S  .  x  v  x  .  S  v  S  .  S
riz                      S  p  .  x  v  x  .  S  v  p  .  S
soja                     S  p  .  x  v  x  .  S  v  p  .  S
orge                     S  p  .  x  .  x  .  S  v  p  .  S
cafe                     S  p  .  x  v  x  .  S  v  p  .  S
cacao                    S  p  .  x  v  x  .  S  v  p  .  S
sucre                    S  p  .  x  v  x  .  S  v  p  .  S
coton                    S  p  .  x  .  x  .  S  v  p  .  S
huile_de_palme           S  p  .  x  v  x  .  S  v  p  .  S
huile_de_soja            S  p  .  x  .  x  .  S  v  p  .  S
huile_de_colza           x  p  .  x  .  x  .  S  v  p  .  S
boeuf                    S  p  .  x  .  x  .  S  -  p  .  S
porc                     x  .  .  x  .  x  .  .  -  .  .  S
volaille                 S  p  .  x  .  x  .  S  -  p  .  S
uree                     S  p  .  .  .  .  .  S  S  p  .  S
phosphates               S  p  .  .  .  .  .  S  S  p  .  S
potasse                  S  p  .  .  .  .  .  S  S  p  .  S
indice_fao               .  v  -  -  -  -  -  v  -  v  .  -
indices_banque_mondiale  .  .  -  -  -  -  -  .  -  .  .  -
grilli_yang              x  x  -  -  -  -  -  x  -  x  .  -
el_nino                  v  v  -  -  -  -  -  v  v  -  .  -
secheresse               .  .  -  -  -  -  -  .  -  -  .  -
trafic_maritime          .  p  -  -  -  -  -  .  -  -  .  -
```

Dates de début réelles (première date lue) : Pink Sheet **1960-01** pour 27 badges (WTI 1982-01,
charbon 1970-01, colza 2002-02) ; quotidien des neuf contrats **1997-10-29** (platine) à
**2007-07-30** (Brent), 2000-07/08 pour les sept autres ; CFTC depuis **2023-12-29** (trois ans
servis) ; trafic des détroits depuis **2026-01-04** (52 semaines). Le détail, case par case
avec l'outil qui la sert, est dans le gel des résultats.

## Ce que la table montre, et que rien ne criait

- **Deux graphiques sur douze ne sont servis pour aucun badge** : la courbe des échéances (3)
  et les prochaines publications (11). `markets_commodities` ne sert qu'**un** contrat coté par
  matière, et l'agenda ne porte **aucune** publication de matière première — alors que
  `energy_gas_storage` sert déjà la date du rapport suivant (`next_release_date` 2027-01-07).
- **Les échanges (6) ne sont servis nulle part** : pour les 15 badges agricoles la seule source
  mesurée (USDA) exige une clé ; pour les 18 autres, rien n'a été cherché.
- **Trois badges sont entièrement vides** : palladium, lithium, porc — aucun des 71 prix de la
  Banque mondiale ni des neuf contrats.
- **Les badges « indices » et « climat » n'ont encore rien de servi** : El Niño et l'indice FAO
  attendent le job du matin (outil présent, table vide) ; les indices de la Banque mondiale
  sont dans le même classeur que les prix, sur une feuille que nous ne lisons pas.
- **Défauts de la règle, dits plutôt que corrigés après coup** :
  - l'**orge** compte comme servie (1960-01, plus de 50 ans) alors que sa série de la Banque
    mondiale **s'arrête en 2020-08** : la règle C3 ne regarde pas la fin ; à l'écran, la
    dernière date doit se voir ;
  - le **Brent** reçoit le stock de brut **américain** (l'outil le relie au Brent pour EOG) :
    ce n'est pas le stock de la mer du Nord ;
  - les mots-clés du graphique 12 étaient écrits dans le vocabulaire de Yahoo (« Oil & Gas
    E&P », « Farm Products ») ; le screener parle GICS et Fama-French. Seuls or (FF48
    `Gold`), charbon (FF48 `Coal`) et minerai de fer (FF48 `Steel`) passent. Une table de
    correspondance écrite est un lot à part, pas un ajustement de la mesure. **Fait par R158**
    (`docs/phase0/r158-matieres-industries.md`) : le graphique 12 lit désormais la table citée
    de `app/services/matieres_industries.py`, 25 badges servis au lieu de 3, et le minerai de
    fer **perd** sa case (« Steel Works Etc » ne nomme pas le minerai) ;
  - les liens de l'or passent par or / argent ; or / taux réel et or / dollar ne sont pas
    comptés, faute d'avoir lu leur date ce jour-là.

## L'ordre des lots suivants (C7)

Classés par nombre de cases qu'ils feraient passer à « servi » ou « partiel ». Aucun n'exige de
clé ; trois sont de simples extensions d'un jeu déjà lu.

| rang | lot | cases | prix |
|---:|---|---:|---|
| 1 | ~~**Table matière → industrie du screener**~~ — **livré par R158** : 23 cases neuves sur les 30 annoncées, une perdue (fer) ; reste le lot `entreprises_metaux` (8 cases, classement à chercher) | 30 | une décision écrite, aucune source neuve |
| 2 | **Prix quotidien des contrats Yahoo absents des neuf** (TTF, palladium, aluminium, soja, riz, sucre, café, cacao, coton, huile de soja, bœuf, porc — symboles à mesurer) | 26 | Phase 0 : que Yahoo les serve, sur quelle profondeur |
| 3 | **Courbe des échéances** : plusieurs contrats cotés par matière | 21 | Phase 0 ; dépend du lot 2 pour 12 de ses cases |
| 4 | **CFTC élargi** : contrats agricoles, platine, palladium | 13 | même jeu `72hh-3qpy` déjà lu, codes à relever |
| 5 | **USGS** : production et réserves par pays (instantané) | 11 | mesuré servable sous CC0 (R156), 8 métaux ; engrais du même fichier non mesurés |
| 6 | **FAOSTAT élargi** : orge, coton, huiles de soja et de colza, élevage | 7 | même archive que R154 |
| 7 | **Pink Sheet, feuille des indices** | 4 | même classeur, autre feuille |
| 8 | **Agenda : rapports hebdomadaires de l'EIA** | 3 | la date est déjà servie par l'outil gaz |
| 9 | Banque d'Angleterre : pétrole 1861-2016 | 1 | mesuré (R155), usage interne seulement |
| 10 | Stocks de gaz européens | 1 | source à chercher |

Les trois tables vides (El Niño, FAO, FAOSTAT) ne sont pas des lots : elles se remplissent au
passage du job `bis` et font passer **27 cases** de « branché, vide » à « servi » sans une
ligne de code. Elles se relisent au MCP après 07:20 UTC (lignes F201 à F203 de la file).

## Ce que cette Phase 0 ne fait pas

- Elle ne cherche aucune source neuve : « non mesuré » reste non mesuré.
- Elle ne juge pas le prix réel (corrigé de l'inflation) du graphique 1 : seul le nominal est
  compté.
- Elle ne décide pas du premier lot : le rang 1 est une correspondance à écrire, le rang 2 la
  première Phase 0 réseau. À prendre dans cet ordre sauf avis contraire de Daoudi.
