# D311-2 — monter FastAPI et Starlette ensemble, et plafonner l'import

Décision de Daoudi, ticket `#1551` (point 2), 2026-12-31 : « Monte FastAPI et
Starlette ensemble vers des versions corrigées, dans une PR séparée, avec toute
la suite de tests et une vérification du MCP, de la connexion et de l'import.
Ajoute une taille maximale au fichier importé. »

## 1. Le couple retenu — lu, pas de mémoire

Rejouable : `.venv/Scripts/python -m scripts.measure_d311_2_fastapi_starlette`
(PyPI + API publique des avis GitHub, sortie 3 si l'une ne répond pas), gel dans
`d311-2-fastapi-starlette.json`. Règle fixée avant la lecture : la Starlette la
plus basse qu'aucun avis ne vise, puis le dernier correctif de la première
mineure FastAPI qui l'admet sous l'épingle `pydantic==2.9.2`.

| avis Starlette | versions visées | corrigé en |
|---|---|---|
| GHSA-2c2j-9gv5-cj73 (gros fichier multipart) | < 0.47.2 | 0.47.2 |
| GHSA-7f5h-v6xp-fcq8 (en-tête `Range`) | 0.39.0 – 0.49.0 | 0.49.1 |
| GHSA-86qp-5c8j-p5mr (`Host` piégé, D311-1) | ≤ 1.0.0 | 1.0.1 |
| GHSA-x746-7m8f-x49c, GHSA-wqp7-x3pw-xc5r | < 1.1.0 | 1.1.0 |
| GHSA-jp82-jpqv-5vv3 (chemin dans l'autorité) | < 1.3.0 | 1.3.0 |
| GHSA-82w8-qh3p-5jfq (limites du formulaire urlencodé ignorées) | < 1.3.1 | 1.3.1 |

La ligne de la file demandait « le couple le plus bas qui corrige les deux
avis » (86qp et 2c2j) : ce serait Starlette 1.0.1, **qui porte encore quatre
avis publiés le 2026-06-15**. Retenu : **Starlette 1.3.1**, la première sans
avis connu (R141 l'avait déjà nommée). FastAPI : toute version ≤ 0.132.1
déclare `starlette<1.0.0` ; **0.133.0** est la première sans plafond, dernier
correctif de la mineure **0.133.1** (`starlette>=0.40.0`, `pydantic>=2.7.0`).
Elle tire un paquet neuf, `annotated-doc` (ses autres dépendances sont déjà là).
Toute FastAPI ≥ 0.164.0 exige `starlette>=1.6.0` : un saut plus grand, non
nécessaire ici.

Starlette, jusque-là transitive, est **épinglée au patch** : `fastapi==0.133.1`
seul laisserait une installation neuve prendre la dernière Starlette (1.11.2 ce
jour), que ni la CI ni ce banc n'auraient jouée.

Autres paquets qui dépendent de Starlette, métadonnées lues : `mcp==1.12.4`
(`starlette>=0.27`, `sse-starlette>=1.6.1`), `sse-starlette 3.0.3` (aucune),
`marimo==0.26.0` du venv de recherche (`starlette>=0.37.2`). Aucun ne bouge.

## 2. Ce que la montée changeait sans le dire : les octets servis

Trouvé par la CI de la première version de la PR (`test_measure_dossier_rapports`,
`mismatch`), reproduit sur le poste. Depuis FastAPI 0.130, une route au type de
retour déclaré (`-> dict[str, Any]`, presque toutes les nôtres) avec la classe
de réponse **par défaut** est écrite par `TypeAdapter.dump_json` (Pydantic),
plus par `JSONResponse.render` (`json.dumps`). Rejouable par
`python -m scripts.measure_d311_2_octets_servis` : **21 gels de `docs/phase0/`
sur 770** changent d'octets (`1e-07` → `1e-7`, `1e+16` → `1e16`). Les valeurs
sont égales, mais l'empreinte du journal MCP, que le lecteur recalcule depuis le
texte reçu (lot 24), ne se retrouve plus.

Corrigé : `FastAPI(default_response_class=JSONResponse)` dans `app/main.py` —
une classe DÉCLARÉE n'est plus le défaut, FastAPI garde l'ancien chemin. Les deux
bancs du lot 24 (`measure_dossier_rapports`, `measure_dossier_transport`) la
déclarent aussi. `tests/test_d311_2_octets_servis.py` : aucune route de
l'application ne garde la classe par défaut, octets `1e-07` tenus, et un témoin
qui montre l'écart sans la déclaration. Un NaN sur une route typée sortait déjà
`null` sous 0.115.14 : mesuré des deux côtés, inchangé.

## 3. Vérifié sous le nouveau couple

Banc : le couple installé à part (`pip install --no-deps --target`), placé en
tête de `sys.path` par un lanceur ; le `.venv` du back intact.

- suite entière `pytest tests -m "not network"` (avant le correctif du §2) :
  14 302 verts, 238 sautés faute de Postgres, **1 échec**, l'empreinte du §2 ;
- MCP : `list_tools()` = **163** sous 0.46.2 comme sous 1.3.1 ;
- connexion (`/auth/login`, cookie, D244), relais MCP, OAuth, garde `Host`
  (D311-1), clé partagée, import : 294 verts, 64 sautés faute de Postgres
  (joués en CI).

## 4. Le plafond de l'import

Rejouable : `.venv/Scripts/python -m scripts.measure_d311_2_poids_import`, gel
dans `d311-2-poids-import.json`. Classeur construit avec les quinze colonnes que
lit l'import, sans case vide :

| cas | lignes | octets |
|---|---|---|
| le portefeuille réel (compté au MCP le 2026-12-31) | 46 | 9 966 |
| `MAX_IMPORT_ROWS`, valeurs répétées | 10 000 | 1 005 977 |
| `MAX_IMPORT_ROWS`, valeurs toutes distinctes | 10 000 | 1 034 246 |

Au-delà de 10 000 lignes l'import refuse déjà (D253). Plafond : **5 Mo**, cinq
fois le plus lourd classeur accepté, pour un classeur qui porterait d'autres
feuilles que `Transactions`. Refus **413 `payload_too_large`**, corps plat
(`error`, `detail`, `max_bytes`), sur le modèle d'`OAuthBodyLimitMiddleware`
(D245) : compté au fil de `receive`, `Content-Length` absent compris, avant
que la route ne lise le fichier. La table `transactions` n'est jamais touchée :
les tests n'ont pas de base, et le refus tombe avant `get_db`.
