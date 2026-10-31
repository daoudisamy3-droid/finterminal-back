# Mesures — portefeuille fictif noté (lot 1)

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** de ce lot. Il ne décide rien ; la décision est dans
`docs/portefeuille-fictif-note.md`.

Ce que le lot 0 avait déjà tranché n'est **pas remesuré ici** : le point
d'écriture (aucun relais en écriture sur 86 `relay_get`), le gabarit de
fraîcheur de `/health` et les pièges de schéma sont dans
`docs/phase0/equipe-fonds.md` §6. Ce fichier porte les trois choses que le lot 0
avait explicitement laissées hors de sa passe — la forme des tables, le
branchement de la notation — plus une mesure que le plan supposait acquise et
qui ne l'était pas : **les deux bibliothèques de notation.**

Mesuré le **2026-10-25**, sous les épingles de `requirements.txt` du jour
(`pandas==3.0.5`, `numpy==2.5.2`, `scipy==1.18.0`, `pydantic==2.9.2`,
`mcp==1.12.4`), Python 3.13.15.

---

## 1. Les deux bibliothèques nommées par le plan : une refusée deux fois, l'autre sans objet

Méthode : `pip install --dry-run -c <épingles>`, exactement celle qui a tranché
`fastmcp` contre `mcp` dans `requirements.txt`. Le fichier de contraintes est
construit depuis les lignes `==` de `requirements.txt` (13 épingles) — un
`-c requirements.txt` nu échoue, un fichier de contraintes n'acceptant pas
d'extra (`sqlalchemy[asyncio]`).

### `alphalens-reloaded==0.5.0` — 24 paquets, dont la pile graphique

```
Would install Bottleneck-1.6.0 alphalens-reloaded-0.5.0 asttokens-3.0.2
  contourpy-1.4.0 cycler-0.12.1 empyrical-reloaded-0.7.0 executing-2.3.0
  fonttools-4.67.0 ipython-9.17.1 ipython_pygments_lexers-1.1.1 jedi-0.20.1
  kiwisolver-1.5.1 matplotlib-3.11.2 matplotlib-inline-0.2.2 parso-0.8.7
  peewee-3.17.3 prompt_toolkit-3.0.53 psutil-7.2.2 pure_eval-0.2.4
  pyparsing-3.3.3 seaborn-0.13.2 stack-data-0.6.3 traitlets-5.16.1
  wcwidth-0.9.4
```

**24 paquets**, aucune épingle existante déplacée. Parmi eux : matplotlib,
seaborn, IPython, jedi, prompt_toolkit, psutil — une pile de **tracé et de
notebook** dans l'image qui sert les requêtes HTTP.

**Et la seconde raison suffirait seule** : `alphalens` calcule des IC et des
rendements **par quantile de facteur**, ce qui suppose une coupe transversale
par date — des dizaines de titres notés le même jour, redécoupés en quintiles.
Le comité en propose quelques-uns par semaine. Sur une coupe d'un à trois
titres, le quantile n'a pas de contenu : l'outil rendrait des colonnes vides ou
des quantiles d'un seul élément.

**Refusé.** Ce n'est pas un refus de compatibilité.

### `empyrical-reloaded==0.7.0` — il marche, et c'est ce qui rend son refus net

```
Would install Bottleneck-1.6.0 empyrical-reloaded-0.7.0 peewee-3.17.3
```

**3 paquets**, aucune épingle déplacée, `pandas>=2.2.2` satisfait par notre
3.0.5. `peewee-3.17.3` arrive en **archive source** (`peewee-3.17.3.tar.gz`,
3,0 Mo, étape de construction) sous une contrainte `peewee<3.17.4` — un ORM,
pour les chargeurs de données de la bibliothèque, dont nous n'utiliserions rien.

**La compatibilité a été VÉRIFIÉE, pas supposée.** Installation isolée
(`--target`, `--no-deps`), puis import et appel réel sur une série de 60
rendements :

| appel | résultat |
|---|---|
| `import empyrical` | **OK** (ni `bottleneck` ni `peewee` installés) |
| `alpha_beta(r, b)` | `[-0.34263082, 0.08187682]` |
| `sharpe_ratio(r)` | `-3.023189274216292` |
| `max_drawdown(r)` | `-0.14526247362960898` |
| `sortino_ratio(r)` | `-3.688660605540269` |
| `annual_volatility(r)` | `0.14116033269280762` |

La série est un tirage pseudo-aléatoire de graine 7 : **ces nombres ne mesurent
rien de financier**, ils mesurent que la bibliothèque tourne sous nos épingles.
C'est le seul fait utile — et il retire l'argument facile (« ça ne passe pas
avec pandas 3 ») de la décision.

**Le refus porte donc sur le doublon.** Les cinq fonctions appelées ci-dessus
ont toutes leur équivalent dans `app/services/risk_metrics.py` : `ols` (alpha,
bêta, erreurs-types, R²), `drawdown_block` (drawdown maximal, pic, creux,
récupération), `metric` (le contrat de seuil), et les quatre seuils
`MIN_SESSIONS_*` mesurés par bootstrap par blocs
(`docs/phase0/risk-performance.md`). Ces implémentations portent **les
conventions du dépôt** : taux sans risque €STR en ACT/360, annualisation à 252,
rendement total reconstruit depuis `Close` + `Dividends` et jamais lu dans
`Adj Close`.

Deux alphas dans un même payload, calculés par deux chemins aux conventions
différentes, finiraient par ne pas tomber d'accord — et le lecteur n'aurait
aucun moyen de savoir lequel croire. **Le livre fictif est noté par le même
moteur que le portefeuille réel, ce qui est aussi la seule façon de les
comparer.**

---

## 2. Les deux seuils que ce lot pose, et leur arithmétique

Le lot 0 avait laissé « le branchement de la notation par poste » hors de sa
passe, faute de donnée à mesurer. Il n'y a toujours aucune proposition en base :
les seuils sont donc **dérivés d'un critère d'erreur**, comme ceux du bêta, et
non calibrés sur un historique qui n'existe pas.

| grandeur | critère | arithmétique | seuil |
|---|---|---|---|
| taux de réussite | erreur-type ≤ **10 points** | `0,5/√n ≤ 0,10` (pire cas `p = 0,5`) | **25** soldes |
| coefficient d'information | erreur-type ≤ **0,25** | `1/√(n−1) ≤ 0,25` | **17** horizons |

Le second critère n'est pas choisi ici : **c'est celui du bêta**, retenu par la
Phase 0 de `risk-performance` (`MIN_SESSIONS_REGRESSION = 378` pour un
écart-type de bêta ≤ 0,25). Prendre une exigence plus douce pour l'IC aurait
rendu les deux blocs du même payload incomparables.

Les deux autres seuils (**378** séances pour le bêta, **756** pour l'alpha) sont
importés tels quels de `risk_metrics`. Un test les relit depuis le module plutôt
que de les recopier.

**Ce que ça donne à la livraison, et il faut le dire** : avec 0 proposition et 0
séance, le scorecard sert `proposals: 0`, `by_role: []`, et **toutes** ses
mesures en `null` avec leur seuil à côté. Le premier taux de réussite lisible
demande 25 propositions soldées ; le premier alpha, **trois ans de séances**.
C'est la même échéance que celle annoncée pour le portefeuille réel (volatilité
fin 2026, bêta fin 2027, ratios début 2029), et elle n'est pas raccourcie parce
que le livre est fictif.

---

## 3. Deux pièges trouvés en écrivant les tests, pas en relisant le code

### 3.1 L'indice chaîné sans point de départ efface le premier recul

Un livre d'une ligne qui perd 10 % à sa deuxième séance, puis une seconde ligne
qui entre : l'indice chaîné construit **à partir du premier rendement** commence
à 0,9, qui devient son propre pic — `max_drawdown_pct` sortait à **0,00 %** pour
un livre réellement à −10 %. `drawdown_block` n'y est pour rien : il reçoit la
série qu'on lui donne, et `len(days) < 2` était la seule garde qui aurait pu le
signaler.

Correctif : l'indice porte **1,0 à la séance qui précède le premier rendement**.
Le test qui l'épingle compare les trois chiffres du même livre — valeur brute
1 900 €, TWR −10 %, drawdown −10 % — parce que c'est précisément leur désaccord
qui révélait le défaut.

### 3.2 La séance d'ENTRÉE n'était valorisée que si la proposition tombait le bon jour

Le job valorise la séance du jour. Une proposition faite le lundi et valorisée
le mardi soir posait donc son entrée au lundi **sans écrire la valorisation du
lundi** : la ligne commençait à exister une séance trop tard, et la série du
livre perdait son point de départ. Le défaut ne se voyait pas sur le cas le plus
simple — proposition et valorisation le même soir — qui est exactement celui
qu'on écrit en premier.

Correctif : la séance d'entrée est rattrapée dans la même passe, et **elle
seule**. Son prix vient de la même lecture de série que le prix d'entrée gelé
juste avant, donc les deux sont cohérents par construction. Rattraper un autre
trou utiliserait la lecture de ce soir pour une clôture ancienne — qui a pu être
révisée — et réécrirait l'histoire du livre.

### 3.3 Et un piège de moteur, qui aurait fait passer la règle en test et lever en production

`server_default=func.now()` rend un `timestamptz` **conscient** de son fuseau
sous Postgres, et `CURRENT_TIMESTAMP` **naïf** sous SQLite — le moteur des
tests — bien que ce soit de l'UTC. Or `entry_session` **refuse** un instant
naïf, délibérément : un instant sans fuseau se lirait en heure locale de la
machine qui valorise, donc la règle de non-connaissance du futur dépendrait du
poste qui la calcule. Sans normalisation (`fund_book.as_utc`), la même règle
aurait levé d'un côté et pas de l'autre.

---

## 4. L'obstacle qui a coûté le plus, et il n'est pas dans le code

**La suite de tests locale était entièrement cassée avant la première ligne de
ce lot**, et pour une raison extérieure au dépôt :

```
$ python -m pip check
fastapi 0.115.0 has requirement starlette<0.39.0,>=0.37.2,
    but you have starlette 1.10.0.

$ python -m pip show starlette
Version: 1.10.0
Required-by: fastapi, gitingest, mcp
```

`gitingest` — installé globalement pour l'analyse de dépôts GitHub — a tiré
**starlette 1.10.0** dans le même interpréteur que FinTerminal, dont le
`fastapi==0.115.0` épinglé exige `starlette < 0.39`. Symptôme : `TypeError:
Router.__init__() got an unexpected keyword argument 'on_startup'` à la
collecte, sur **tous** les fichiers de test, y compris ceux qui n'ouvrent pas
l'application — une fixture de session de `conftest.py` importe `app.main`.

Deux faits qui valent d'être notés ensemble :

1. **le diagnostic a failli partir dans la mauvaise direction**, parce que
   l'erreur est apparue sur le premier fichier de test du lot. Ce qui l'a
   tranché en une commande est d'avoir lancé un fichier de test **ancien**,
   qui a échoué pareil. La leçon de `CLAUDE.md` — « un échec de masse dans une
   suite verte en CI se diagnostique d'abord par `env`, pas par le code » —
   s'applique aussi aux versions installées, pas seulement aux variables ;
2. **le dépôt n'épingle pas starlette**, et n'a pas à le faire : sur une image
   propre, `pip` résout correctement depuis la contrainte de fastapi. Le défaut
   n'existe que dans un interpréteur partagé entre plusieurs projets.

Correctif retenu : un **venv propre au dépôt** (`.venv/`, déjà dans
`.gitignore`), construit depuis `requirements-dev.txt`, `pip check` vert. L'env
global n'a pas été touché — y rétrograder starlette aurait cassé `gitingest`,
qui est un outil de travail imposé par la doctrine locale. `CLAUDE.md` annonce
« il n'y a pas de venv dans le repo » : **ce n'est plus vrai sur ce poste**, et
la commande de test devient

```
env -u FINTERMINAL_API_KEY -u FINTERMINAL_API_BASE -u DATABASE_URL \
    ./.venv/Scripts/python.exe -m pytest -q
```

---

## 5. Compteurs touchés par le lot

| compteur | avant | après |
|---|---:|---:|
| outils MCP (`list_tools()`) | 81 | **84** |
| dont module `mcp_tools_data` | 42 | **45** |
| noms en doublon | 0 | **0** |

### Ils sont HUIT, dans SEPT fichiers — et le grep documenté n'en trouve que sept

Le chantier de la courbe euro avait découvert que les compteurs épinglés
étaient **sept** et non quatre, et avait inscrit dans `CLAUDE.md` un grep **par
forme** pour les retrouver :

```
grep -rn "len(names) ==\|len(noms) ==\|len(noms_data) ==\|len(noms_ticker) ==\|len(tools) ==" tests/
```

**Il en manque un, et il a coûté une suite complète de 11 min 52.**
`tests/test_euro_curve_route.py:248` porte `assert len(_tools()) == 81` : le
compteur est appliqué à un **appel de fonction**, pas à une variable, donc
aucun des cinq motifs ne le matche. Les sept autres étaient verts, la suite
était rouge.

C'est la **deuxième fois de suite** qu'un compteur ne se voit qu'en lançant la
suite entière. La leçon n'est donc plus « tenir la liste à jour » ni « chercher
par forme » : c'est que **la forme du nom de variable n'est pas le bon
discriminant**. Celui qui les trouve tous est le FICHIER, et il ne se périme
pas :

```
grep -rln "list_tools()" tests/        # 25 fichiers au 2026-10-25
```

Les huit assertions, dans sept fichiers : `test_mcp_socle.py`,
`test_mcp_ticker_tools.py`, `test_mcp_data_tools.py` (**deux** : total global et
compte par module), `test_portfolio_dca.py`, `test_history_cache_session.py`,
`test_portfolio_stress.py` et `test_euro_curve_route.py`.

Et un constat à trancher ailleurs qu'ici : `test_euro_curve_route.py` épingle un
compteur **global** dans un fichier de chantier, ce que la doctrine du dépôt
déconseille explicitement (« épingler l'intention, pas le littéral ; ne jamais
épingler le compteur global d'outils MCP »). Ce lot s'est contenté d'en corriger
la valeur : supprimer un test d'un autre chantier n'est pas un arbitrage à
rendre en passant.

Au passage, la docstring de `register()` dans `app/mcp_tools_data.py` annonçait
**30** outils pour 42 réellement enregistrés. Elle ne porte plus de compteur du
tout : un nombre écrit là se périme à la branche suivante, et le compte se lit
depuis `list_tools()`.
