# D245 (F61) — ce que le SDK OAuth borne, et ce qu'il ne borne pas

Mesures du 2026-12-25.

## 1. Le SDK ne borne AUCUN de ces champs

Relu dans `mcp.server.auth.handlers.authorize.AuthorizationRequest` :

| champ | `max_length` | motif |
|---|---|---|
| `client_id` | **aucun** | aucun |
| `code_challenge` | **aucun** | aucun |
| `state` | **aucun** | aucun |
| `scope` | **aucun** | aucun |
| `resource` | **aucun** | aucun |

Et nos colonnes sont des **`VARCHAR` nus** (`oauth_authorization_codes`) : un
`state` de n'importe quelle taille est **stocké en entier**, puis **recopié dans
l'URL de redirection**.

**Un test relit ce modèle**, de sorte que le jour où le SDK posera ses propres
bornes, c'est le test qui dira que notre garde n'a plus de raison d'être — et non
une relecture de ce document.

## 2. Le défi PKCE : une longueur DÉRIVÉE, pas un budget

Le SDK fige `code_challenge_method` à `S256`. Le défi vaut donc
`BASE64URL(SHA256(verifier))`.

**Vérifié par le calcul, pas affirmé** : sur les **86 longueurs de vérificateur
légales** (RFC 7636 § 4.1 : 43 à 128) et 40 tirages chacune, soit **3 440
échantillons**, la longueur du défi vaut **43, toujours**, et son alphabet est
inclus dans base64url. Un test du dépôt **recalcule** cette propriété sur les 86
longueurs plutôt que de la citer.

Tout autre défi est donc **malformé par construction**, et c'est la seule des
quatre bornes qui ne soit pas un arbitrage.

**Le bourrage `=` porterait la longueur à 44.** La RFC l'interdit (« without
padding »), mais le refuser ne protégerait de **rien** : on l'accepte en le
retirant. Un refus qui ne gagne aucune sûreté et peut couper un client
conforme-à-une-virgule-près n'est pas un durcissement.

## 3. Les trois budgets, désignés comme tels

| champ | plafond | ce qui le justifie |
|---|---:|---|
| `state` | 2 048 | recopié dans une **query string** ; 2 048 octets est la longueur d'URL que l'infrastructure porte sans discuter. Un jeton anti-CSRF fait 32 à 64 octets : **deux ordres de grandeur de marge** |
| `scope` | 512 | stocké, jamais rendu dans une URL |
| `resource` | 512 | idem, et borné **avant** toute comparaison |

**`state` n'est PAS une mesure, et le dire importe** : on n'a **jamais relevé ce
que claude.ai envoie réellement**. Présenter 2 048 comme un constat serait
exactement la conclusion-avant-la-mesure que le dépôt traque. C'est un budget,
assez large pour ne pouvoir refuser aucun client sensé.

## 4. L'audience : le SDK ne compare RIEN

Mesuré dans sa source : le gestionnaire écrit `resource=auth_request.resource`
et **ne compare cette valeur à rien**. Notre provider la recopie ensuite du code
vers le jeton.

**N'importe quelle chaîne devenait donc l'audience d'un jeton émis** — exactement
la confusion d'audience que l'indicateur de ressource (RFC 8707) existe pour
empêcher. Le middleware valide déjà l'audience **à l'usage** ; ce qui manquait
est le refus **à l'émission**, parce qu'un jeton d'audience étrangère est un
identifiant qui n'aurait jamais dû exister.

### Le code d'erreur exact n'est pas servable, et on le dit

`invalid_target` (RFC 8707 § 2.2) **ne figure pas** dans les sept valeurs que
`AuthorizeError` accepte, relu dans le SDK :

    invalid_request · unauthorized_client · access_denied ·
    unsupported_response_type · invalid_scope · server_error ·
    temporarily_unavailable

D'où `invalid_request`, avec une description qui nomme la cause. Inventer le code
sortirait du contrat du SDK et finirait en **500**. Un test épingle cette absence :
le jour où le SDK le servira, il dira d'utiliser le code exact.

### La comparaison est tolérante de ce qui ne change pas l'audience

| graphie servie | verdict |
|---|---|
| `https://back.example.com/mcp` | accepté |
| `https://back.example.com/mcp/` | accepté (barre finale) |
| `HTTPS://Back.Example.COM/mcp` | accepté (casse du schéma et de l'hôte, RFC 3986 § 3.1 et § 3.2.2) |
| `https://attaquant.test/mcp` | **refusé** |
| `https://back.example.com.attaquant.test/mcp` | **refusé** |
| `https://back.example.com/mcp/autre` | **refusé** |
| `https://back.example.com` | **refusé** |
| `http://back.example.com/mcp` | **refusé** |

**Les deux moitiés comptent.** Rien n'a jamais relevé la forme exacte qu'envoie
claude.ai : un refus trop strict couperait **le connecteur réel** pour une barre
oblique. Le chemin, lui, n'est jamais normalisé — `/mcp` et `/mcp/autre` sont
deux ressources.

**Émetteur non configuré ⇒ on ne refuse pas** : il n'y a rien à comparer, et
refuser ici serait refuser pour une absence de configuration.

## 5. Un défaut de structure rencontré en écrivant ce lot

Les deux gardes, insérées au ras de la marge **dans le corps de la classe**, en
ont **sorti les quinze méthodes suivantes** — et **l'import a continué de
réussir**, sans la moindre erreur. `self` n'est qu'un nom de paramètre.

Aucun test ne l'aurait dit. Un test de structure est donc ajouté : il vérifie que
la classe porte toujours ses méthodes.

## 6. Ce que ce lot ne fait pas

**Le plafond de corps sur les routes OAuth n'est pas livré.** Mesuré : il
n'existe **aucun plafond de corps nulle part** dans l'application
(`app/middleware.py` ne porte que `SharedKeyMiddleware`). Ce n'est donc pas une
retouche des routes OAuth mais un intergiciel transverse, avec des exemptions à
mesurer — `POST /import` avale légitimement un classeur de **345 Ko à 1,7 Mo**
(mesuré en D253 lot 4). Inscrit, pas bâclé.

## La CI a attrapé ce que ce poste ne peut pas voir

**`tests/test_oauth_consent.py` exige Postgres et ne tourne pas ici** : sur le
poste, `-k "authorize or oauth or consent or auth"` rend **90 passés et 65
ignorés**, tous sous « Aucune base de test : poser `TEST_DATABASE_URL` ». Les
tests qui appellent `authorize()` de bout en bout sont dans les 65.

Conséquence mesurée : la suite locale a rendu 387 passés sur ce lot, et la CI a
quand même échoué. **Pour cette famille, la suite locale n'est pas un garde-fou.**

Deux faits en sont sortis :

1. **Le défi du test était un placeholder de 14 caractères** — « challenge-pkce ».
   Avec `code_challenge_method=S256` un défi vaut BASE64URL(SHA256(verifier))
   sans remplissage, soit **43 caractères** (RFC 7636 §4.2), et
   `AuthorizationParams` **ne porte aucun champ de méthode** (champs servis :
   `state`, `scopes`, `code_challenge`, `redirect_uri`,
   `redirect_uri_provided_explicitly`, `resource`) : le SDK est S256 seul. La
   garde avait donc raison, et le test tort. Remplacé par un vrai couple,
   recalculable, et `test_d245_bornes_oauth.py` **recalcule le défi depuis le
   vérifieur** pour que les deux constantes ne dérivent pas — ce test-là ne
   demande aucune base, donc il protège sans la CI.

2. **`AuthorizeError` est un dataclass GELÉ, et ça casse son transport.**
   `frozen=True`, vérifié dans `__dataclass_params__`. Levée et attrapée
   directement, elle marche. Mais `contextlib._GeneratorContextManager.__exit__`
   fait `gen.throw(value)`, qui assigne `value.__traceback__` **en Python**, et
   le `__setattr__` d'un dataclass gelé le refuse :

   ```
   FrozenInstanceError: cannot assign to field '__traceback__'
   contextlib.py:195
   ```

   Le refus **juste** sortait donc sous une erreur sans rapport, en traversant le
   `with TestClient(app)` de `tests/test_oauth_consent.py:125`. Inscrit en
   **D279** ; les gardes ne sont pas retirées, le refus est bon, c'est son
   transport qui est fragile. Reste à mesurer si un `@contextmanager` est
   réellement dans la pile d'appel en production.
