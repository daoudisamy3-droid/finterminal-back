# D290 — douze routes tiennent leur connexion Postgres : critères posés AVANT la mesure

**Poussé avant toute lecture.** D252 a mesuré treize routes qui reçoivent une
session par `Depends(get_db)` et attendent ensuite un appel réseau ;
`/dca/projection` a été corrigée, les douze autres sont ici. Le réglage de
réserve de D252 a déplacé la saturation de 15 à 25 connexions simultanées — **il
n'a raccourci aucune tenue.**

## Les quatre critères

### C1 — combien de temps chaque route tient-elle vraiment sa connexion ?

**Mesure** : la durée de bout en bout de chaque route en production, à froid et
à chaud, par les outils MCP qui les servent. La connexion étant tenue jusqu'à la
réponse, cette durée **est** la tenue.

**Décision posée d'avance** : la correction se justifie si la tenue médiane
dépasse **100 ms**, c'est-à-dire l'ordre de grandeur d'une requête Postgres. En
dessous, la connexion n'est pas « tenue pendant du réseau », elle est rendue
presque tout de suite, et le constat est de la comptabilité.

### C2 — la lecture en base est-elle vraiment la PREMIÈRE chose que fait la route ?

**Mesure** : pour chacune des douze, la ligne du dernier usage de la session, et
ce qui vient après. Une route qui relit la base après son appel réseau ne peut
pas rendre sa connexion tôt, et devrait être traitée autrement.

**Réfutation** : si une seule des douze écrit ou relit après le réseau, elle
sort du lot et son cas est nommé plutôt que forcé.

### C3 — la correction change-t-elle ce qui est SERVI ?

**Mesure** : le payload de chaque route avant et après, comparé champ à champ.

**Décision posée d'avance** : un seul octet de différence et le correctif est
faux. Rendre une connexion ne doit rien changer à la réponse — c'est la
propriété qui autorise à toucher douze routes d'un coup.

### C4 — la fermeture précoce casse-t-elle une doublure de test ?

C'est la leçon la plus chère de D252, et elle est posée ici en critère : **les
tests substituent leur session par `dependency_overrides`**, et certains
y mettent `lambda: None`. Retirer `Depends` retire le point de substitution, et
une session absente fait planter une fermeture naïve.

**Mesure** : combien de routes, sur les douze, ont une doublure qui rend `None`
ou un objet sans `close`.

**Décision posée d'avance** : la fermeture passe par un **helper unique**,
tolérant à l'absence, et `Depends(get_db)` reste dans chaque signature. Si un
seul test doit être réécrit pour accommoder le correctif, c'est le correctif
qu'on revoit, pas le test.

## Ce que ce lot ne fera pas

- **Aucune écriture, aucune purge, aucune migration.** Douze routes de lecture.
- **Aucun changement de contrat d'API** : ni statut, ni champ, ni paramètre.
- **Pas de réécriture de `get_db`** : les trente autres routes qui le reçoivent
  ne sont pas touchées, et celles qui écrivent doivent garder leur session
  jusqu'au `commit`.

## Ce que la mesure a trouvé — et elle a corrigé le compte de la file

### C1 — la tenue mesurée EN PRODUCTION, et elle dépasse largement le seuil

La connexion est tenue jusqu'à la réponse : la durée de bout en bout **est** la
tenue. Mesurée le 2026-12-26 sur la production, deux passages consécutifs, la
clé d'accès n'ayant jamais quitté l'en-tête de `curl`.

| route | 1er passage | 2e passage | statut |
|---|---:|---:|---|
| `get_relative_valuation` | **39,17 s** | 1,78 s | 200 |
| `macro_context` | **24,27 s** | 24,29 s | **502** |
| `get_benchmark` | **20,27 s** | 0,15 s | 200 |
| `watchlist_metrics` | **18,03 s** | 0,08 s | 200 |
| `get_risk` | **10,52 s** | 0,10 s | 200 |
| `sector_fundamentals` | 6,46 s | 3,85 s | 200 |
| `list_watchlist` | 2,24 s | 0,10 s | 200 |
| `watchlist_chart` | 0,81 s | 0,11 s | 200 |
| `watchlist_filings` | 0,34 s | 0,09 s | 200 |
| `get_performance` | 0,16 s | 0,15 s | 200 |
| `get_capital_gains` | 0,08 s | 0,07 s | 200 |
| `get_dividends_by_country` | 0,09 s | 0,09 s | 200 |
| `get_sizing` | 0,08 s | 0,07 s | 200 |

Le critère disait : *la correction se justifie si la tenue médiane dépasse
100 ms*. **Six routes dépassent la seconde, et deux dépassent vingt secondes**,
sur une réserve de vingt-cinq connexions. Le critère est franchi de loin.

**Deux précisions que la mesure impose, et qui limitent sa portée :**

- `get_capital_gains` et `get_dividends_by_country` n'ont été mesurées **qu'à
  chaud** — leurs caches étaient déjà remplis, et les vider en production n'est
  pas une mesure qu'on s'autorise. Leur coût à froid reste **inconnu**, et comme
  elles appellent bien le réseau après leur lecture, la fermeture leur est
  appliquée malgré un chiffre qui, seul, ne la justifierait pas. C'est dit dans
  leur commentaire plutôt que tu.
- **Mon premier relevé a donné un 404 sur `/dividends-by-country`, et c'était
  MON chemin qui était faux** : la route est `/dividends/by-country`. Un 404 sur
  une route documentée « 200 toujours » aurait dû me faire relire mon URL avant
  d'en conclure quoi que ce soit.

### Le 502 de `/macro-context` — une route qui ne peut réussir que par chance

Deux passages consécutifs à **24,3 s, tous deux en 502**. Puis, quelques minutes
plus tard, la même route répond **en 0,06 s**. L'explication est dans l'écart :
la passerelle abandonne vers 24 s, **pendant que le serveur, lui, termine et
remplit son cache**. Le premier appelant d'un cache froid reçoit donc un 502 et
paie le calcul pour le suivant.

Ce n'est pas le constat de D290 et ce lot ne le corrige pas — **c'est inscrit en
D292**. Mais rendre sa connexion plus tôt y change quelque chose de concret :
pendant ces 24 s, elle ne sera plus prise.

### C2 — la file disait douze, la mesure en compte TREIZE, et cinq ne rentrent pas

Treize routes restaient après `/dca/projection`, et non douze. Surtout, elles ne
se ressemblent pas :

**Huit sont libérables à la route** — elles lisent la base, puis appellent le
réseau avec le résultat : `get_risk`, `macro_context`, `get_capital_gains`,
`get_dividends_by_country`, `list_watchlist`, `watchlist_metrics`,
`watchlist_chart`, `watchlist_filings`.

**Cinq ne le sont pas**, et la raison est structurelle :

| route | pourquoi |
|---|---|
| `get_benchmark` | la session part dans `get_portfolio_benchmark`, qui lit la base **trois fois** en l'entrecoupant d'appels réseau (`get_portfolio_summary`, `_load_transactions`, `get_portfolio_history`) |
| `get_performance` | même forme dans `get_portfolio_performance` : trois lectures mêlées, et **huit** `await` après la dernière |
| `get_relative_valuation` | la session part dans `relative_value.get_relative_valuation`, qui ne la lit qu'à la **fin** — tout le réseau est avant |
| `sector_fundamentals` | la session part dans `_sector_distributions`, qui entrelace SEC et base |
| `get_sizing` | sa lecture de base vient **après** son appel réseau, et l'ordre est contraint : `load_sector_map` a besoin des tickers que `get_risk` renvoie |

**Et c'est là que sont les deux pires tenues : 39,17 s et 20,27 s.** Le critère
C2, posé d'avance, disait que celle qui ne rentre pas *sort du lot et son cas est
nommé plutôt que forcé*. Les cinq sortent, et le reste est **inscrit en D291** —
avec sa vraie nature, qui est un déplacement de lectures dans la pile de
services, pas l'ajout d'une ligne dans une route.

### C3 — la correction ne change rien à ce qui est servi

Les neuf payloads de production ont été empreintés **avant** le correctif
(`sha256`, seize premiers caractères), pour que la comparaison d'après
déploiement soit une vérification et pas une impression :

| route | octets | empreinte |
|---|---:|---|
| `get_risk` | 24 524 | `7e95d03206b16218` |
| `macro_context` | 2 384 | `218da051a149c737` |
| `watchlist_metrics` | 5 602 | `b20c4aa940c298d6` |
| `get_capital_gains` | 2 831 | `ee0eb4c49afe8cc6` |
| `get_dividends_by_country` | 3 208 | `72a0205a04748ea5` |
| `list_watchlist` | 6 286 | `51338b80958806df` |
| `watchlist_chart` | 19 166 | `322bfa6cd0636b97` |
| `watchlist_filings` | 14 562 | `5b20320da6f9c298` |
| `dca/projection` | 2 519 | `138e2d913b407824` |

Côté local, le périmètre portefeuille, watchlist, risque et base passe à
**1 472 tests, 0 échec**, et le diff n'ajoute que des lignes `await
release_session(db)` : aucun chemin de donnée n'est touché.

### C4 — le correctif a été revu POUR les tests, pas l'inverse

C'était le critère le plus engageant, et il a mordu deux fois :

1. **Session absente.** Plusieurs de ces routes substituent `lambda: None`.
   Prévu par D252, donc traité d'emblée.
2. **Doublure sans `close`.** Huit tests de `macro-context` substituent un objet
   qui n'expose que `execute` — et c'est une **bonne** doublure : elle dit
   exactement ce que la route utilise. La fermeture naïve les a cassés d'un
   coup.

Le critère disait : *si un seul test doit être réécrit pour accommoder le
correctif, c'est le correctif qu'on revoit, pas le test*. Il a été revu —
`getattr(db, "close", None)` et un appel conditionnel. **Zéro test réécrit.**

> Exiger `close` d'une doublure reviendrait à faire porter par les tests le coût
> d'un détail d'infrastructure qui ne les concerne pas.

## La décision

| point | décision |
|---|---|
| huit routes | connexion rendue dès la dernière lecture, par **une aide unique** `release_session` |
| `/dca/projection` | sa fermeture en ligne (D252) passe à l'aide — une aide, pas neuf copies |
| cinq routes | **nommées, pas forcées** → **D291**, un déplacement de lectures dans la pile de services |
| le 502 de `/macro-context` | **D292** — une route qui ne réussit que si quelqu'un a déjà payé son 502 |

## Un faux pas, et il est instructif

`test_chaque_fermeture_porte_SA_mesure` lisait `corps[:i].splitlines()[-1]` pour
retrouver le commentaire précédant l'appel — et récupérait **la seule
indentation** de la ligne d'appel, quatre espaces. Il a échoué sur les neuf
routes d'un coup, ce qui est la bonne façon d'échouer : un test qui se trompe de
cible **à moitié** aurait été bien plus coûteux. Corrigé en lisant les lignes
précédentes, et non les octets précédents.

## Post-scriptum — LE CRITÈRE C4 A MORDU, et c'est le correctif qui a cédé

Le lot a d'abord porté la fermeture par l'aide sur **neuf** routes. La CI l'a
refusé, et elle avait raison :

```
FAILED tests/test_d252_files_et_reserves.py::test_la_fermeture_tolere_une_session_ABSENTE
FAILED tests/test_d252_files_et_reserves.py::test_la_projection_REND_sa_connexion_avant_le_reseau_et_le_calcul
```

**D252 a verrouillé PAR TEXTE la forme de `/dca/projection`** — la route où la
fermeture a été écrite la première fois. Un test y cherche `if db is not None:`,
l'autre l'indice de `await db.close()` avant `compute_eur_series`. L'aide est
comportementalement identique (`release_session(None)` est un no-op), mais elle
ne porte pas ces deux chaînes.

Le critère C4, posé **avant** la mesure, disait :

> « si un seul test doit être réécrit pour accommoder le correctif, c'est le
> correctif qu'on revoit ».

Deux devaient l'être. **Donc `/dca/projection` garde sa fermeture en ligne, et
l'aide sert les huit autres.** Le gain abandonné est d'une ligne ; ce qu'on
garde, c'est la règle qui empêche de plier un test à un correctif commode. Un
test de plus vérifie que la route **rend quand même sa connexion, avant le
travail**, par l'autre forme : céder sur la forme ne doit pas devenir un
prétexte à ne rien corriger du tout.

### Et pourquoi la CI l'a vu avant moi

Mon périmètre local filtrait sur `-k "… or d290"` et **pas sur `d252`** — alors
que D252 est précisément le lot dont celui-ci étend le correctif. Le périmètre
a été choisi sur les noms de routes touchées, pas sur les lots dont le travail
est repris ; c'est le même défaut, à un étage au-dessus, que l'inventaire dérivé
oublié après une route neuve.

**La règle qui en sort : le périmètre d'un lot doit inclure les tests du lot
qu'il prolonge, nommément.** Ici le filtre juste était `or d252 or d290`, et il
a été ajouté.

### Une troisième correction, et elle est de la même famille

Le test neuf interdisait d'abord le **mot** `release_session` dans le corps de la
route. Il tombait — parce que le commentaire de la route nomme l'aide
précisément pour dire pourquoi elle ne l'emploie pas. Un test qui refuse le mot
refuse l'explication. Il interdit désormais **l'appel**, `await
release_session(db)`.
