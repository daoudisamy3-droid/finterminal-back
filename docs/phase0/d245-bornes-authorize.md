# D245 (F61) — ce que `/authorize` rangeait sans borne, mesuré avant d'y toucher

Rejouable, sans réseau ni base :
`python -m scripts.measure_d245_bornes_authorize` (mcp 1.12.4, Starlette 0.46.2,
mesuré le 2026-12-25).

## Le constat de l'audit, et ce que la mesure y ajoute

F61 (LOW) : « des appels anonymes à `/authorize` rangent en base des lignes sans
nombre ni taille ». Une précision d'abord : **anonyme, mais pas sans rien
savoir**. Le SDK vérifie `client_id` et `redirect_uri` avant d'appeler
`authorize()` ; or le `client_id` circule dans l'URL d'autorisation, ce n'est
pas un secret. Ce que l'appelant contrôle ensuite, ce sont trois champs libres.

### 1. Ce que le SDK laisse passer

| champ envoyé à `/authorize` | `AuthorizationRequest` |
|---|---|
| `state` de 1 Mo | ACCEPTÉ |
| `code_challenge` de 1 Mo | ACCEPTÉ |
| `code_challenge` d'un caractère | ACCEPTÉ |
| `resource` étrangère | ACCEPTÉ |
| `resource` de 1 Mo | ACCEPTÉ |

Chacun est rangé tel quel par `_store_pending`, et la ligne vit cinq minutes.

### 2. Le corps d'un POST n'a pas de plafond

Le plafond de 1 Mo de Starlette (`max_part_size`) ne vise que le multipart. Un
corps `x-www-form-urlencoded` est lu en entier : **1 024 Ko puis 4 096 Ko lus,
HTTP 200** sur une route minimale. `/authorize` (en POST), `/token` et
`/authorize/consent` lisent tous les trois un formulaire urlencodé, sans clé.

### 3. Deux bornes sur trois ne retirent rien à un flux qui marche

- **Le défi.** `/token` compare `base64url(sha256(vérificateur))` sans
  remplissage au défi rangé (`mcp/server/auth/handlers/token.py:173`).
  Sur **10 000 vérificateurs tirés** (graine 20261225, 43 à 128 caractères,
  RFC 7636 §4.1) : **10 000 défis de 43 caractères base64url**, aucune autre
  longueur. Un défi d'une autre forme ne peut donc jamais aboutir.
- **La ressource.** Le middleware refuse tout jeton dont l'audience n'est pas
  **exactement** l'URL MCP (`str(token.resource) != mcp_resource_url()`), et
  l'audience du jeton est recopiée de la demande. Une demande d'une autre
  ressource, ou sans ressource, produit donc un jeton refusé à chaque requête.

Seule la borne du `state` est une décision : la RFC ne lui donne pas de
longueur.

### 4. La taille des corps légitimes

| corps (urlencodé) | octets |
|---|---|
| POST `/authorize`, `state` à 1 Ko | **1 351** |
| POST `/token`, code + vérificateur de 128 | 470 |
| POST `/token`, rafraîchissement | 291 |
| POST `/authorize/consent` | 99 |

## Ce qui est tranché

- `state` : **1 024 octets** au plus (en octets UTF-8, pas en caractères) — trente
  fois les 43 caractères d'un client ordinaire.
- `code_challenge` : **exactement 43 caractères `[A-Za-z0-9_-]`**, la forme
  que `/token` sait vérifier.
- `resource` : **égale à l'URL MCP**, par la même fonction que le middleware
  (`is_mcp_audience`), pour que l'entrée ne puisse plus accepter ce que la
  sortie refuse.
- Refus en `invalid_request` par `AuthorizeError` : le SDK le renvoie au client
  par son rappel (RFC 6749 §4.1.2.1). `invalid_target` (RFC 8707) n'existe pas
  dans `AuthorizationErrorCode` de mcp 1.12.4.
- Corps des trois routes OAuth : **16 384 octets** au plus, refus en 413 avant
  lecture par la route, compté au fil de `receive` (un envoi par morceaux sans
  `Content-Length` est compté aussi). Marge : douze fois le plus lourd corps
  légitime.

## Ce que ça ne fait pas

- **Le NOMBRE de demandes** reste libre : un appelant qui connaît le
  `client_id` peut toujours ranger des lignes, désormais d'au plus ~1,3 Ko
  chacune, purgées après cinq minutes. Borner le débit demande un limiteur par
  adresse, que ce lot n'ajoute pas.
- L'échappement de la ressource sur l'écran de consentement (D247) reste en
  place : c'est la seconde barrière pour une ligne rangée avant ce déploiement.
