# R140 (P3-1) — le code mort : `vulture`, `deptry`, `knip`

## Critères, écrits avant la première détection (2026-12-31)

Lecture seule. **Rien ne se supprime dans ce lot** : une suppression est une
décision de Daoudi.

**Périmètre.** Back : `app/` et `scripts/` (le code qui tourne), `tests/` lu
seulement pour savoir qui appelle quoi. Front : `../depot-front`, lu sans y
écrire. Dépendances : `requirements.txt` (l'image) contre les imports de `app/`
et `scripts/`.

**Chaque détection est rangée dans une seule des trois cases**, par une règle
appliquée par le script, jamais à la main :

1. **fausse** — quelque chose l'appelle que l'outil ne voit pas :
   - *route* : la fonction porte un décorateur FastAPI (`@router.…`, `@app.…`) ;
   - *outil MCP* : décorateur ou enregistrement de l'outil MCP ;
   - *réflexion* : le nom apparaît **entre guillemets** ailleurs dans le code
     (`getattr`, `__all__`, une table de répartition, un nom de colonne) ;
   - *cadre* : un champ de modèle (Pydantic, SQLAlchemy, dataclass) lu par le
     cadre, une méthode spéciale (`__x__`), un argument imposé par une signature ;
   - *test* : le nom n'est utilisé que dans `tests/` (compté à part : un code
     appelé **seulement** par un test est une question, pas un mort) ;
   - *dépendance* (deptry) : le paquet est lancé en ligne de commande, chargé
     par un autre paquet ou par le serveur (`uvicorn`, un pilote de base).
2. **vraie** — le nom n'apparaît **nulle part ailleurs** que sur sa propre
   définition, dans tout le code du dépôt (`app/`, `scripts/`, `tests/`), ni en
   clair ni entre guillemets.
3. **non tranchée** — le nom apparaît ailleurs, mais rien ne prouve que c'est
   le même objet (un nom courant comme `get` ou `data`).

**Ce qui se compte** : par outil, le nombre de détections de chaque case et de
chaque raison. **Critère de lecture** : chaque détection a une case ; une
détection sans case est un défaut du script, pas un résultat.

**Seuil de confiance de `vulture`** : son défaut (60 %), dit tel quel. Les
détections à 100 % (code après un `return`, import inutilisé) se comptent à
part : ce sont les seules que l'outil affirme.

*Précision après lecture* : le défaut de `vulture` ne filtre rien
(`--min-confidence 0`) ; 60 % est la plus basse confiance qu'il attribue. Les
détections sont donc toutes rendues, ce qui revient au même.

## La mesure (2026-12-31, back `c852e5d6`, front `96285b9`)

Rejouable :

```
.venv/Scripts/python -m pip install --target mesures/code_mort_pkg vulture deptry
npx --yes knip@5 --directory <chemin absolu de ../depot-front> --reporter json \
    --no-progress --no-exit-code > mesures/knip_brut.json
.venv/Scripts/python -m scripts.measure_code_mort --paquet mesures/code_mort_pkg \
    --front ../depot-front --knip mesures/knip_brut.json --sortie docs/phase0/code-mort.json
```

**Chaque détection a une case : 0 sans case**, sur 912. Le détail ligne par
ligne est dans `docs/phase0/code-mort.json`.

### Back, `vulture` 2.17 sur `app/` et `scripts/` : 514 détections

| case | raison | nombre |
|---|---|---:|
| fausse | outil MCP (`@server.tool()`) | 150 |
| fausse | cadre (champ de modèle, signature imposée, surcharge d'une classe d'un paquet) | 147 |
| fausse | route FastAPI | 124 |
| fausse | appelée **seulement par un test** | 42 |
| fausse | réflexion (le nom entre guillemets ailleurs) | 10 |
| **vraie** | nulle part ailleurs | **25** |
| non tranchée | même nom ailleurs, objet différent possible | 16 |

**92 % de faux positifs** (473 sur 514) : `vulture` ne voit ni les décorateurs
qui enregistrent une route ou un outil, ni les champs lus par Pydantic ou
SQLAlchemy. Les trois détections qu'il affirme à 100 % sont des paramètres
imposés par une signature (`client_info` du SDK MCP, `nextitem` d'un crochet
pytest, `orient`) : aucune n'est du code mort.

**Les 25 vraies**, 17 dans `app/` et 8 dans `scripts/` :

- *quatre fonctions jamais appelées* : `quality_scores.positive_base` (fonction
  imbriquée, ligne 750 ; le calcul voisin `roa` fait son propre test) ;
  `cvm_facts.concept_names` ; `exclusions._source_label` ;
  `measure_cvm_bresil.fetch_b3_registry`.
- *deux modèles de réponse jamais utilisés* : `SourceInfo` et `TickerResponse`
  (`app/models/responses.py`).
- *des constantes jamais lues* (18) : `ESEF_ABOUT_URL`, `FMP_RATE_LIMIT_PER_SEC`
  (`config.py`), `DISCOVERY_SHAPE_VERSION`, `DOCUMENTS`, `REASON_NO_COE`,
  `CoverageState`, `PERIOD_QUARTER`, `FX_WINDOW_PAD_DAYS`,
  `ZMIJEWSKI_DISPUTED_TERM`, `FILING_DATED_SHARE_BASIS`, `RATES_SOURCE`,
  `REASON_NO_SECTOR` ; et dans des scripts de mesure `D2_SHARE`,
  `SHARE_SUFFIX_RE`, `PLAFOND_TRANSPORT_OCTETS`, `T4_TOL`, `PORT_NUM`,
  `OVERLAP_CRITERION_PCT` ; et une variable locale `orphelines`
  (`measure_matrice_routes.py:249`).

Aucune n'est servie, aucune ne change un chiffre : leur retrait est un
ménage, pas une correction.

**Les 42 « seulement par un test »** ne sont pas mortes mais posent une
question : du code de production que seul un test appelle. 8 sont dans
`oauth_provider.py`, 5 dans `cvm_facts.py`, 3 dans `sector_detail.py`
(des noms réimportés pour les tests).

### Back, `deptry` 0.25.1 contre `requirements.txt` : 32 signalements

| case | raison | nombre |
|---|---|---:|
| fausse | paquet épinglé exprès, tiré par un autre (`patsy` par `arch`, `korean_lunar_calendar`, `pyluach`, `toolz` par `exchange-calendars`) | 4 |
| fausse | lancé en ligne de commande (`uvicorn`, `Procfile`) | 1 |
| fausse | chargé par FastAPI à l'appel (`python-multipart` : formulaire OAuth, import de fichier) | 1 |
| hors image | script de mesure, paquet installé à part (`bt`, `xlrd`, `detect_secrets`, `vulture`…) | 15 |
| **à déclarer** | importé par le code servi, n'arrive que par un autre paquet | **10** |
| **à déclarer** | importé par un script, déclaré seulement en développement | **1** |

**Aucune dépendance déclarée n'est morte** : les six paquets « jamais
importés » sont tous commentés dans `requirements.txt` avec leur raison.

**Les 11 à déclarer** : `starlette`, importé directement par `mcp_server.py`,
`middleware.py`, `oauth_wiring.py` et `owner_access.py` (9 imports), n'arrive
que par FastAPI ; `bs4`, importé par `meeting_votes.py:678`, n'arrive que par
edgartools ; `rapidfuzz`, importé par `scripts/propose_exclusion_matches.py`,
n'est que dans `requirements-dev.txt`. C'est la règle que `requirements.txt`
écrit lui-même pour `numpy` : « une dépendance dont on dépend se déclare ».
Rien n'est cassé aujourd'hui ; une montée de FastAPI ou d'edgartools qui
lâcherait l'un d'eux casserait l'import sans qu'aucune ligne du dépôt ne change.

### Front, `knip` 5.88.1 (lecture seule) : 366 détections

| case | raison | nombre |
|---|---|---:|
| hors dépôt | fichier non suivi par git (`mesures-*.mjs` du poste) | 100 |
| fausse | appelée dans son propre fichier : seul le mot `export` est en trop | 236 |
| fausse | appelée seulement par un test | 6 |
| **vraie** | nulle part ailleurs | **21** |
| non tranchée | même nom ailleurs | 3 |

**Les 21 vraies** : `src/pages/LandingPage.jsx` (fichier entier, importé par
personne — **et que la doctrine interdit de toucher**, donc rien à en faire
sans Daoudi) ; les cinq calculs de `utils/technicalIndicators.js`
(`calculateSMA`, `calculateBollingerBands`, `calculateRSI`, `calculateMACD`,
`calculateATR`), ce que le `CLAUDE.md` du front confirme (« ne sert plus qu'à
`PerformanceTable` », pour `closedRows`) ; et 15 libellés ou petites fonctions
jamais importés (`EU_INDICATORS`, `US_INDICATORS`, `ERA_LABELS`,
`SERIES_BREAK_REASON_LABELS`, `multipleLabel`, `edgarAlertUrl`,
`windowIsComplete`, `computeInsiderStats`, `extractRevenueGrowthYoY`,
`isInternationalTicker`, `GLOBAL_SCREENER_DASH`, `INTRADAY_SYMBOL_UNKNOWN`,
`NO_DROPPED`, `SHELF_UNREACHABLE`, `truncationKindLabel`).

`knip` n'a signalé **aucune dépendance npm inutilisée**.

## Ce que la vérification a trouvé (sans erreur levée)

La première passe rangeait **29** détections du back en « vraies ». En les
relisant une à une :

- trois méthodes `handle_starttag`, `handle_endtag`, `handle_data`
  (`short_positions_intl.py`) **surchargent `HTMLParser`** : c'est la
  bibliothèque standard qui les appelle. Règle ajoutée : une méthode qui
  surcharge une classe de base venue d'un paquet est « cadre ».
- `HTTP_MGR` (`measure_mdna_relecture.py:152`) est **écrit dans un module
  d'edgartools**, qui le lit. Règle ajoutée : `module.nom = …` sur un paquet
  importé est « cadre ».
- la règle « paramètre imposé » couvrait tout le corps de la fonction : une
  variable du corps qui porte le nom d'un paramètre passait pour imposée.
  Bornée à la signature.

`tests/test_code_mort.py` épingle les trois.

## La grille P0 des trois outils

Gitingest est refusé au pilote (doctrine) et GitDiagram n'a pas été lu : les
trois outils sont lancés, pas repris, et la fiche d'identité `gh api` suffit à
la décision. Lu le 2026-12-31.

| outil | licence | dernier commit | archivé | tests et CI |
|---|---|---|---|---|
| `jendrikseipp/vulture` | MIT | 2026-12-31 | non | `tests/`, `main.yml` |
| `osprey-oss/deptry` | MIT | 2026-11-09 | non | `tests/`, `main.yml` |
| `webpro-nl/knip` | ISC | 2026-12-27 | non | `test/`, `ci.yml` |

Portes A, B, C ouvertes pour les trois. Note sur 20, identique : utilité 5
(sert la case « code mort » telle quelle), licence 3, poids 3 (rien dans
l'image : `mesures/code_mort_pkg` et le cache `npx`), maintenance 2, tests et CI
2, provenance 2, doublon 2 (la matrice R136 ne lit que les routes), réseau 1
(aucun appel sortant à l'usage). **20/20, retenus.**

## Ce que cette mesure ne fait pas

- **Rien n'est supprimé.** Les 25 + 21 vraies et les 11 dépendances à déclarer
  sont une liste pour Daoudi, pas une PR de ménage.
- « vraie » veut dire : le nom n'apparaît nulle part ailleurs dans le code du
  dépôt. Un appel construit dynamiquement (`getattr(x, "get_" + nom)`) lui
  échappe ; les 16 + 3 non tranchées n'ont pas été relues une à une.
- Le front n'a été lu que par `knip` : un composant monté par une route mais
  dont tous les exports sont utilisés n'est pas jugé ici (la matrice R136 dit
  quelles routes du back n'ont pas d'écran).
- `deptry` ne lit que les imports : il ne dit pas si une version épinglée est
  vulnérable (c'est R141).
