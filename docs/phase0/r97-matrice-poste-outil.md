# R97 — la matrice poste × outil × filtre, et les outils que personne ne lit

Lot **P8-1**. **Mesure seule, aucun code.**

Pour chacun des 16 postes de l'équipe du fonds : les outils MCP qu'il lit, les
paramètres de filtre qu'il emploie, sa cadence. En sortie, les deux listes qui
comptent : **les outils que personne ne lit** et **les postes sans outil**.

**Condition de fin, écrite dans la ligne de la file** : aucun outil orphelin sans
justification écrite. Et la nuance qui l'accompagne, déjà payée : **un outil
orphelin n'est pas forcément à supprimer** — R76 et R77 ont montré les deux cas.

## Critères, posés le 2026-12-27 AVANT toute lecture

### C1 — la matrice n'est NULLE PART lisible par une machine

**Prédiction réfutable : aucun fichier du dépôt ne relie un poste à un outil sous
une forme structurée.** Les postes sont décrits en prose, les outils sont
enregistrés en Python, et rien ne joint les deux — c'est ce que la fiche P8
affirmait déjà (« la matrice poste × outil est vide »). Si une table existe, ce
lot se réduit à la relire et à la vérifier.

### C2 — la MAJORITÉ des outils ne sont lus par aucun poste

**Prédiction réfutable : plus de la moitié des outils MCP ne sont nommés par
aucun poste.** Il y en a plus de 140 pour 16 postes ; même en supposant dix
outils par poste et aucun recouvrement, le compte ne monterait pas à la moitié.
Réfutable dans les deux sens : un recouvrement faible rendrait la prédiction
juste, un petit nombre de postes très gourmands la renverserait.

### C3 — il y a bien SEIZE postes, et R105 en a traité deux

**Prédiction réfutable : le dépôt nomme exactement seize postes**, et les deux
consignes déposées par R105 (`fo-analyste-actions`, `mo-risque`) portent sur deux
d'entre eux. Si le compte réel diffère, c'est le titre de la ligne qui est
périmé, et il faudra le dire plutôt que d'ajuster la mesure au titre.

## La règle de méthode, écrite avant de mesurer

**UN OUTIL « LU PAR UN POSTE » EST UN OUTIL QUE LE CODE DU POSTE APPELLE, PAS UN
OUTIL QUE SA PROSE MENTIONNE.**

C'est la distinction que ce dépôt a payée quatre fois en un mois sous une autre
forme : *une ressemblance de surface tenue pour une mesure*. Un balayage des
descriptions a compté 81 outils servant du texte de tiers là où il y en a six
(R109) ; un balayage de vocabulaire a compté 89 fichiers de test là où il y en a
dix-sept (R105). Donc ici : si la liaison poste → outil n'existe que dans un
paragraphe, **la matrice est vide et on l'écrit**, au lieu de la reconstituer en
devinant ce que chaque poste « devrait » lire.

Et la limite posée d'avance : **ce lot ne décide la suppression d'aucun outil.**
Il produit deux listes et exige une justification écrite pour chaque orphelin.

---

# Résultats, mesurés le 2026-12-27 — la matrice EXISTE, et l'arithmétique tombe juste au tout

## C1 — RÉFUTÉE : la matrice existe, complète, hors du dépôt

La fiche de R105 disait vrai sur un point et m'a induit en erreur sur l'autre :
« la liste des seize postes vit dans un artefact que ce dépôt ne lit pas ». C'est
exact — **mais l'artefact ne porte pas seulement la liste des postes : il porte la
matrice entière**, un tableau de cadence par poste avec une colonne « Outils MCP »,
plus une table de couverture finale.

Source : artefact **« Équipe du fonds FinTerminal »**, version `1794760160-befa`,
datée du 1er novembre 2026, recrutements du 15 novembre. **Le pilote ne lit pas les
artefacts (`#1096`)** : c'est la raison d'être de la transcription déposée ici en
`docs/postes/matrice-poste-outil.json`.

## C3 — tenue, exactement : seize postes, et la répartition est celle annoncée

| office | postes |
|---|---:|
| gestion | 1 |
| front | 7 |
| middle | 3 |
| back | 5 |
| **total** | **16** |

L'artefact l'annonce lui-même : « le gérant, 7 au front office, 3 au middle, 5 au
back ». Et les deux consignes déposées par R105 portent bien sur deux d'entre eux,
`fo-analyste-actions` et `mo-risque`.

## C2 — RÉFUTÉE : 44,5 %, pas « plus de la moitié »

| mesure | valeur |
|---|---:|
| outils enregistrés (`list_tools()`) | **146** |
| outils nommés dans au moins une cadence | **81** |
| **orphelins de cadence** | **65, soit 44,5 %** |
| outils nommés qui n'existent plus | **0** |

La prédiction disait « plus de la moitié ». Elle est **fausse de cinq points et
demi**, et je l'écris plutôt que de l'arrondir dans le bon sens.

**Et zéro outil fantôme** : les 81 outils que l'artefact nomme existent tous
aujourd'hui, deux mois après sa dernière version.

## Mais le chiffre de 65 est trompeur, et c'est là que le lot trouve sa réponse

**Douze de ces orphelins sont attribués à un poste — dans un ENCART, pas dans une
cadence.** L'artefact écrit, poste par poste, des lignes « en prod » qui nomment un
outil sans jamais le faire entrer dans le tableau des horaires :

| outil | poste, et l'encart qui l'attribue |
|---|---|
| `fund_book`, `fund_proposals`, `fund_scorecard` | quant — « en prod · portefeuille fictif noté (lot 1, `#177`) » |
| `fund_committee`, `fund_committee_scores` | quant — « en prod · comité noté (lot 11, `#214` à `#227`) » |
| `portfolio_sizing` | quant — « en prod · taille selon la volatilité (lot 9) » |
| `portfolio_order_ticket` | trader — « en prod · fiche d'ordre … (lot 8) » |
| `exclusions_check`, `exclusions_list`, `exclusions_sources` | screening — « en prod · liste d'exclusion éthique (lot 2) » |
| `tickers_batch` | gérant — « en prod · outil multi-tickers (lot 4, `#186`) » |
| `macro_regime_stress` | risque — « partiel · axe stress du régime macro (lot 10a) » |

### Et l'arithmétique tombe juste au tout

```
81 nommés en cadence  +  12 nommés en encart  =  93
```

**93 est exactement le compte d'outils que l'artefact affiche** (« recompté par
`list_tools()` le 15/11/2026 : 93 outils »). Et :

```
146 outils aujourd'hui  −  93 à la date de l'artefact  =  53
65 orphelins  −  12 attribués par encart               =  53
```

**Les deux coïncident.** Donc :

> **À sa date, l'artefact couvrait la TOTALITÉ de ses 93 outils. Aucun n'était
> orphelin. Les 53 orphelins d'aujourd'hui sont exactement les 53 outils entrés
> depuis.**

**L'artefact n'est pas faux : il est PÉRIMÉ**, et c'est un défaut différent. C'est
le même que celui que D298 vient d'inscrire pour la barre d'avancement, sur un
autre document : *un inventaire global cesse d'être vrai sans que personne
n'écrive quoi que ce soit de faux*.

## Les deux listes que la ligne demandait

### Les outils que personne ne lit — 53, et leur justification est UNE SEULE

**« Ils sont postérieurs au 15 novembre 2026, date du dernier recomptage de la
feuille d'équipe. »** La condition de fin de la ligne — aucun orphelin sans
justification écrite — est donc remplie par une raison unique et vérifiable, et
non par 53 raisons bricolées une par une.

| famille | orphelins | lesquels |
|---|---:|---|
| `ticker_` | 17 | `also_viewed`, `comment_letters`, `earnings_documents`, `equity_valuation`, `esef_filings`, `event_study`, `fails_to_deliver`, `industry_reference`, `intraday_volatility`, `islamic_funds`, `off_exchange_volume`, `presented_statements`, `revenue_segments`, `short_volume`, `tear_sheet`, `technicals`, `tenk_sections` |
| `macro_` | 11 | `chokepoints`, `fed_holdings`, `fomc_documents`, `fomc_meetings`, `geopolitical_risk`, `port_traffic`, `primary_dealers`, `regime_inflation_liquidity`, `us_gdpnow`, `us_revisions`, `us_search` |
| `markets_` | 9 | `esef_coverage`, `esef_filings`, `french_industries`, `industry_recessions`, `sector_detail`, `sector_performance`, `sessions`, `splits_calendar`, `volatility` |
| `portfolio_` | 6 | `capital_gains`, `dca_projection`, `dividends_by_country`, `halal_etf_costs`, `missing_dividends`, `tax_sheet` |
| `commodities_` | 3 | `pink_sheet`, `pink_sheet_definitions`, `pink_sheet_series` |
| autres | 7 | `agenda`, `fund_committee_ranking`, `goal_simulator`, `research_signal`, `research_signals`, `short_positions_intl`, `watchlist_filings` |

**Aucun n'est proposé à la suppression**, et la ligne l'interdit explicitement.
Plusieurs ont même un destinataire évident que personne n'a écrit : les six
`portfolio_` (`capital_gains`, `tax_sheet`, `dividends_by_country`) sont la matière
du **préparateur fiscal**, poste créé le 15 novembre et dont la cadence ne nomme
que trois outils ; `ticker_islamic_funds` est la matière de la **conformité** ;
`agenda` et `markets_sessions` celle du **reporting**. **Le dire est une mesure ;
les y rattacher serait une décision, et elle n'est pas dans ce lot.**

### Les postes sans outil — un seul, et par construction

`bo-controleur-rapports`. Sa colonne « Outils MCP » ne nomme rien : elle dit
**« Les outils cités, rappelés »**. Sa liste est donc l'union de celles des autres
postes, et elle n'existe en propre nulle part. **Ce n'est pas un trou, c'est une
définition par référence** — mais elle rend son périmètre indérivable, et c'est à
noter avant qu'un dispositif ne prétende le vérifier.

## Les paramètres de filtre : la colonne demandée est presque VIDE

La ligne demandait « les paramètres de filtre qu'il emploie ». Mesuré : **un seul
paramètre est écrit dans toute la matrice** — `health` avec `deep=true`, chez le
data officer. Les autres cadences nomment des outils nus.

Deux outils l'exigent pourtant par contrat : `macro_us_extended` **refuse** un
appel sans 1 à 3 groupes, et le stratégiste l'appelle le samedi sans que la
matrice dise lesquels. **Une cadence qui nomme un outil sans ses paramètres
obligatoires n'est pas exécutable**, et c'est le trou le plus net de la mesure.

## Limites

- **Le relevé des douze encarts est fait À L'ŒIL**, sur un document que j'ai lu
  en entier (1 005 lignes, quatre parties). C'est donc un **plancher** : s'il
  existe un treizième encart que j'ai manqué, le compte de 53 baisse d'autant. Ce
  qui tient indépendamment de mon œil, c'est l'arithmétique — elle retombe sur 93
  et sur 53 **à l'unité**, ce qui serait très improbable avec un oubli.
- **Aucune cadence n'est exécutée aujourd'hui.** L'artefact le dit sans détour :
  « aucun rapport n'est produit aujourd'hui, et aucun appel MCP n'est enregistré ».
  La matrice décrit donc un fonctionnement **prévu**, pas observé — et ce lot
  mesure le document, pas un comportement.
- **Ce lot ne rattache aucun outil à aucun poste et n'en supprime aucun.**

## Les défis — 17, dont DEUX qui ne doivent pas tomber

| # | défi | résultat |
|---:|---|---|
| 1 | retirer un poste (15 au lieu de 16) | tombe |
| 2 | déplacer un poste d'office | tombe |
| 3 | nommer un outil qui n'existe pas | tombe |
| 4 | faire entrer un outil d'encart dans une cadence | tombe |
| 5 | ajouter un orphelin à une cadence (81 → 82) | tombe |
| 6 | retirer un outil d'une cadence (81 → 80) | tombe |
| 7 | effacer la raison du poste sans outil | tombe |
| 8 | ajouter un filtre à un second poste | tombe |
| 9 | changer le filtre du data officer | tombe |
| 10 | effacer la raison d'être de la transcription (`#1096`) | tombe |
| 11 | effacer la version de l'artefact citée | tombe |
| 12 | maquiller C2 en prédiction juste | tombe |
| 13 | confondre « périmé » et « faux » | tombe |
| 14 | franchir la limite du lot (rattacher les outils) | tombe |
| **16** | **un outil AJOUTÉ au serveur sans entrer dans la matrice** | **tombe** |
| 15 | renommer un outil **orphelin** dans le code | **ne tombe pas — et c'est juste** |
| 17 | retirer un outil **orphelin** du serveur | **passe — et c'est juste** |

**Les deux non-chutes sont la frontière correcte du contrôle, pas un trou.**
Renommer ou retirer un outil que la matrice ne nomme pas ne rend **rien** de faux :
la matrice n'en parlait pas, et l'arithmétique suit toute seule — `145 − 93 = 52`
orphelins après un retrait, et le test retombe juste. Un contrôle qui tomberait là
accuserait un changement légitime.

**Et le défi 16 est celui qui compte** : il rejoue exactement le défaut que le lot a
mesuré — un outil de plus, et personne ne met à jour la feuille d'équipe. Il tombe.
C'est ce qui transforme cette Phase 0 en garde : **la prochaine fois, le dépôt le
dira**.
