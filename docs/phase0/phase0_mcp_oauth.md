# Phase 0 — MCP dans l'app Claude (connecteur web)

Étude de faisabilité, **lecture seule, aucun code écrit**. Mesures du
**2026-08-21**, contre la production Railway, contre le SDK `mcp==1.12.4`
déjà installé, et contre la documentation Anthropic et la spécification MCP.

Le serveur MCP v1 est en production : 39 outils sur `/mcp`, protégé par
`SharedKeyMiddleware`. La décision 6 de `phase0_mcp.md` actait « CLI
seulement ». Ce rapport la réévalue.

---

## 0. Verdict

**FAISABLE.** Le chiffre qui le porte :

> Sous nos épingles, le SDK déjà installé génère **4 des 5 routes OAuth
> nécessaires** — découverte de ressource, découverte de serveur
> d'autorisation, `/authorize`, `/token` — vérifie **PKCE** lui-même, et émet
> le `WWW-Authenticate` avec `resource_metadata` que la spec exige. Ce qui
> reste à écrire, ce sont les **9 méthodes** d'un `OAuthAuthorizationServerProvider`
> — du stockage et un écran de consentement — pour **zéro dépendance nouvelle**.

Ce n'est pas gratuit pour autant, et le coût n'est pas là où on l'attend : il
est dans la **question du consentement**, pas dans la plomberie OAuth.

---

## 1. Ce qui n'a PAS pu être mesuré

| Non mesuré | Raison | Conséquence |
|---|---|---|
| Le comportement réel du client claude.ai pendant le flux | Il faudrait un serveur OAuth debout pour l'observer | §4 s'appuie sur la **spec** et sur ce que le SDK émet, pas sur une trace du client |
| Le contenu exact de « Paramètres avancés » à l'écran | Pas d'accès au formulaire | §2 cite la documentation, qui est explicite |
| La latence du flux complet | idem | Non chiffrée |

Tout le reste est mesuré.

---

## 2. Point 1 bis — ce que le formulaire accepte

**Réponse : OAuth Client ID et OAuth Client Secret, et rien d'autre.**

La documentation Anthropic est explicite sur le contenu de la section :

> « Optionally, click *Advanced settings* to specify an OAuth Client ID and
> OAuth Client Secret for your server. »
> — *Get started with custom connectors using remote MCP*, support.claude.com

Aucun champ d'en-tête personnalisé, aucun jeton statique, aucun « API key ».
La même page décrit le reste du formulaire comme le **nom** et l'**URL** du
serveur. La page confirme aussi une contrainte d'infrastructure :

> « Claude connects to your remote MCP server from Anthropic's cloud
> infrastructure, and your MCP server must be reachable over the public
> internet from Anthropic's IP ranges. »

**Il n'existe donc pas de mode par jeton statique.** Le verdict de la décision
6 ne change pas sur ce point : `claude mcp add --header` reste une capacité du
**CLI**, pas du connecteur web.

**Mais ce champ change autre chose, et c'est le résultat utile de cette
section.** Pouvoir saisir un `client_id` et un `client_secret` signifie que
**l'enregistrement dynamique de client (DCR) n'est pas nécessaire** : c'est
exactement l'alternative que la spec prévoit pour les serveurs qui ne
l'implémentent pas (§4). Un `/register` public — l'endpoint le plus risqué de
tout le flux — devient inutile.

---

## 3. Pourquoi ça échoue aujourd'hui — mesuré

Le client claude.ai tente un OAuth et reçoit un 401. Voici ce qu'il rencontre
exactement, sondé sans clé :

```
  /mcp                                             401
  /.well-known/oauth-protected-resource            401
  /.well-known/oauth-protected-resource/mcp        401
  /.well-known/oauth-authorization-server          401
  /register                                        401
  /authorize                                       401
  /token                                           401
```

```
En-tête WWW-Authenticate sur notre 401 :  (aucun)
```

**Deux causes, pas une.**

1. **`SharedKeyMiddleware` rejette AUSSI les chemins de découverte.** Il ne
   connaît que deux exemptions, `/health` et `/api/v1/health`. Les
   `.well-known` tombent donc sous le contrôle, et le client ne peut même pas
   commencer à découvrir. C'est le blocage le plus élémentaire, et il n'a rien
   d'OAuth : c'est notre propre garde qui ferme la porte d'entrée du protocole.
2. **Notre 401 ne porte pas de `WWW-Authenticate`.** La spec l'exige (§4), et
   c'est par lui que le client apprend où trouver les métadonnées.

Ces deux points sont à connaître avant tout arbitrage : **le connecteur web ne
peut pas fonctionner aujourd'hui, et il ne pourrait pas davantage si nous
avions un serveur OAuth complet**, tant que le middleware couvre les chemins de
découverte.

---

## 4. Ce que la spec exige VRAIMENT

Spécification MCP `2025-06-18`, section *Authorization*. Les mots normatifs
comptent, et ils ne disent pas tous la même chose.

### 4.1 Ce qui est OPTIONNEL

> « Authorization is **OPTIONAL** for MCP implementations. »

> « Implementations using an HTTP-based transport **SHOULD** conform to this
> specification. »

Autrement dit : rien n'oblige un serveur MCP à faire de l'OAuth. Ce qui oblige,
c'est le **client** claude.ai, qui n'offre pas d'autre mécanisme (§2).

### 4.2 Ce qui est OBLIGATOIRE dès qu'on s'y met

| Exigence | Niveau | Sur qui |
|---|---|---|
| Métadonnées de ressource protégée (RFC 9728) | **MUST** | serveur MCP |
| `WWW-Authenticate` sur le 401, pointant vers ces métadonnées | **MUST** | serveur MCP |
| Métadonnées de serveur d'autorisation (RFC 8414) | **MUST** | serveur d'autorisation |
| OAuth 2.1 sur le serveur d'autorisation | **MUST** | serveur d'autorisation |
| Valider que le jeton a bien été émis **pour nous** (audience) | **MUST** | serveur MCP |
| PKCE | **MUST** | client (donc le serveur doit le vérifier) |
| Paramètre `resource` (RFC 8707) dans les requêtes | **MUST** | client |
| HTTPS sur tous les endpoints d'autorisation | **MUST** | — |

### 4.3 Ce qui est seulement RECOMMANDÉ — et évitable

> « MCP clients and authorization servers **SHOULD** support the OAuth 2.0
> Dynamic Client Registration Protocol. »

Et surtout, la spec prévoit explicitement le cas où on ne l'implémente pas :

> « Any authorization servers that *do not* support Dynamic Client Registration
> need to provide alternative ways to obtain a client ID […] MCP clients will
> have to either: 1. Hardcode a client ID […] or 2. **Present a UI to users
> that allows them to enter these details** […] »

**Le champ « Paramètres avancés » de claude.ai EST cette UI.** DCR est donc
évitable, et l'évitement est prévu par la spec, pas contourné.

Le **rafraîchissement** n'apparaît nulle part comme un MUST côté serveur : la
spec recommande des jetons courts et impose la rotation des refresh tokens
*si* on en émet. Un serveur mono-utilisateur peut émettre un jeton d'accès long
et ne pas émettre de refresh token du tout — au prix d'une reconnexion
manuelle à l'expiration.

---

## 5. Ce que le SDK `mcp==1.12.4` fournit déjà

Mesuré en construisant réellement les routes, sous nos épingles, **sans rien
installer** :

```python
create_auth_routes(provider=…, issuer_url=…,
                   client_registration_options=ClientRegistrationOptions(enabled=False))
```

```
routes OAuth générées par le SDK :
    /.well-known/oauth-authorization-server  ['GET', 'HEAD', 'OPTIONS']
    /authorize                               ['GET', 'HEAD', 'POST']
    /token                                   ['OPTIONS', 'POST']

routes de métadonnées de ressource :
    /.well-known/oauth-protected-resource    ['GET', 'HEAD', 'OPTIONS']

pydantic : 2.9.2 — aucune dépendance nouvelle nécessaire
```

**Quatre routes sur les cinq, gratuitement.** Et `/register` et `/revoke`
**disparaissent** quand l'enregistrement dynamique est désactivé : le SDK ne les
monte tout simplement pas.

Le reste de ce que le SDK apporte, vérifié dans son code :

| Élément | Fourni ? | Où |
|---|---|---|
| Vérification **PKCE** (`code_verifier`, `code_challenge`, SHA-256) | ✅ | `mcp/server/auth/handlers/token.py` |
| `code_challenge` **exigé** à l'autorisation | ✅ | `handlers/authorize.py` |
| Validation de `redirect_uri` | ✅ | `handlers/authorize.py` |
| Propagation de `state` sur le chemin d'**erreur** | ✅ | `handlers/authorize.py` |
| Propagation de `state` sur le chemin de **succès** | ❌ | **à écrire** — cf. l'errata ci-dessous |
| `WWW-Authenticate` avec `resource_metadata` sur le 401 | ✅ | `middleware/bearer_auth.py` |
| Middleware qui exige le jeton sur `/mcp` (`RequireAuthMiddleware`) | ✅ | câblé par `FastMCP.streamable_http_app()` |
| Métadonnées RFC 9728 générées depuis `AuthSettings` | ✅ | `handlers/metadata.py` |
| Modèles `AccessToken`, `AuthorizationCode`, `resource` (RFC 8707) | ✅ | `server/auth/provider.py` |
| **Stockage** des clients, codes et jetons | ❌ | à écrire |
| **Consentement de l'utilisateur** | ❌ | à écrire |

#### Errata (2026-08-21, PR 3) — le `state` du succès n'est pas propagé

Ce tableau affirmait initialement, sur une seule ligne, que le SDK validait
`redirect_uri` **et** propageait `state`. La première moitié est exacte, la
seconde ne l'est qu'à moitié, et la nuance est structurante.

Relu dans `mcp/server/auth/handlers/authorize.py` : `state` n'est réinjecté que
par le helper `error_response()`. Sur le chemin de **succès**, le handler fait

```python
return RedirectResponse(
    url=await self.provider.authorize(client, auth_params),
    status_code=302,
)
```

— il redirige vers l'URL que **notre** provider rend, sans rien y ajouter.
Propager `state` est donc entièrement notre travail, et comme il doit survivre
à un aller-retour par le navigateur (l'écran de consentement), il doit être
**stocké** avec la demande, pas seulement transporté.

Ce que l'erreur aurait coûté si elle n'avait pas été vue : rien de visible en
test, et un connecteur qui ne se connecte pas. `state` est la protection du
client contre le CSRF, et claude.ai rejette un rappel dont le `state` ne
revient pas — l'oubli n'aurait pas dégradé le flux, il l'aurait cassé, à la
toute dernière étape et sans message utile.

**Ce qu'on en retient au-delà de ce champ** : « le SDK s'en charge » se vérifie
sur le chemin qu'on va réellement emprunter. Ici la fonction faisait bien ce
qu'on lui prêtait, mais dans la branche qu'on n'allait jamais prendre.

### Ce qu'il reste exactement à écrire

Les **9 méthodes** du protocole `OAuthAuthorizationServerProvider` :

```
get_client(client_id)                                  -> client ou None
register_client(client_info)                           -> None       (inutile si DCR off)
authorize(client, params)                              -> URL de redirection
load_authorization_code(client, code)                  -> code ou None
exchange_authorization_code(client, code)              -> OAuthToken
load_refresh_token(client, token)                      -> token ou None
exchange_refresh_token(client, token, scopes)          -> OAuthToken
load_access_token(token)                               -> AccessToken ou None
revoke_token(token)                                    -> None       (inutile si révocation off)
```

Sept sont du stockage pur — écrire, lire, expirer. **Une seule porte une vraie
décision : `authorize()`**, qui doit rendre l'URL vers laquelle rediriger
l'utilisateur, c'est-à-dire décider *comment un humain prouve qu'il a le droit*.

---

## 6. Coût

| Poste | Chiffre | Commentaire |
|---|---|---|
| Dépendances nouvelles | **0** | Mesuré : les routes se construisent sous `pydantic==2.9.2` |
| Impact au boot | **~0** | Même paquet, déjà importé. Aucun import lourd nouveau |
| Code de production | **~250 à 350 lignes** | Provider (9 méthodes) + écran de consentement + câblage. Estimation, pas une mesure |
| Tests | **~250 lignes** | Flux nominal, PKCE invalide, code expiré, jeton d'une autre audience, `redirect_uri` non enregistrée |
| Stockage | 3 espaces de clés | codes d'autorisation (TTL court), jetons d'accès, jeton de rafraîchissement |
| Endpoints publics ajoutés | **4** | dont 2 en simple lecture de métadonnées |
| Railway | compatible | Rien de nouveau : HTTPS déjà là, un seul process, `stateless_http` inchangé |

### Le stockage — Redis ou Postgres

| | Redis (`Cache`) | Postgres |
|---|---|---|
| Expiration native | ✅ TTL | ❌ à balayer soi-même |
| Durabilité au redéploiement | ⚠️ dépend de la persistance | ✅ |
| Absence de la variable | `Cache` devient **no-op SILENCIEUX** — jeton émis puis introuvable, reconnexion en boucle **sans message** | `engine` à `None`, échec **net** |
| Création du stockage | aucune | **gratuite** : `create_all` au boot (mesuré) |
| Survit à un redémarrage de SON service | ❌ | ✅ |

**Avis, et il INVERSE celui que ce rapport portait avant la mesure :
Postgres.**

La mesure qui l'a renversé : **`init_db` appelle `Base.metadata.create_all`**
(`app/db/database.py:92`). Une table NOUVELLE est donc créée au démarrage, sans
migration et sans Alembic. Ce que le dépôt ne sait pas faire, c'est **altérer
une table peuplée** — ce n'est pas le cas ici. L'objection « Postgres coûte une
table » tombe : elle coûte un modèle SQLAlchemy et rien d'autre.

Deux arguments, dans l'ordre de force.

1. **Le mode de défaillance.** `load_access_token` est appelé à CHAQUE requête
   MCP. Avec Redis absent — et `REDIS_URL` peut manquer, la dégradation
   gracieuse du dépôt l'autorise explicitement — `Cache` devient un **no-op
   silencieux** : `set` n'écrit rien, `get` rend `None`. Le flux s'exécute sans
   la moindre erreur, émet un jeton, et le perd aussitôt. L'utilisateur voit
   une reconnexion en boucle et rien pour l'expliquer. C'est exactement le
   « faux vert » que le dépôt proscrit partout ailleurs. Postgres absent, lui,
   échoue franchement : `engine` à `None`.
2. **La persistance de Redis ici est un accident de topologie, pas une
   propriété.** Elle tient parce que Redis est un service Railway distinct du
   back, donc un redéploiement du back ne le redémarre pas. C'est vrai
   aujourd'hui et ça ne découle d'aucune décision qu'on ait prise.

Le prix payé : une colonne `expires_at` et ~10 lignes de purge, plus un
`SELECT` local par appel — de l'ordre de la milliseconde, face à des endpoints
qui vont de 70 ms à 10 s. Il ne se mesure pas.

---

## 7. Risques

### 7.1 Les nouveaux endpoints publics, et ce qu'ils peuvent faire

Quatre s'ajoutent, et ils **doivent** être exemptés de `SharedKeyMiddleware`,
sans quoi rien ne fonctionne (§3).

| Endpoint | Public | Ce qu'un inconnu peut en faire |
|---|---|---|
| `/.well-known/oauth-protected-resource` | oui | Lire l'URL de notre serveur d'autorisation et les scopes. **Aucun secret** |
| `/.well-known/oauth-authorization-server` | oui | Lire nos endpoints et algorithmes supportés. **Aucun secret** |
| `/authorize` | oui | **Le point sensible.** Atteindre l'écran de consentement, et obtenir un code s'il l'accorde |
| `/token` | oui | Échanger un code contre un jeton — protégé par PKCE, `client_secret` et la durée de vie du code |

**`/register` n'existe pas** si DCR est désactivé : le SDK ne le monte pas
(mesuré §5). C'est le risque le plus gros du flux — un inconnu enregistrant son
propre client — et il est **supprimé par construction**, pas atténué.

### 7.2 Le risque réel : `authorize()` et le consentement

C'est là que tout se joue, et ce n'est pas un problème OAuth.

Sur un service mono-utilisateur, la tentation est d'auto-approuver : `/authorize`
rend un code sans rien demander. **Ce serait ouvrir l'API à quiconque connaît
le `client_id`** — et un `client_id` n'est pas un secret. Le flux entier ne
vaudrait alors rien : on aurait remplacé une clé partagée par un identifiant
public.

Il faut donc un vrai contrôle humain sur `/authorize` — un mot de passe, ou la
clé partagée existante saisie dans un formulaire. **Ce formulaire est le
nouveau point d'entrée de tout le système**, et sa qualité détermine celle de
l'ensemble. C'est la décision qui revient à Daoudi (§9).

### 7.3 Deux mécanismes d'authentification sur un seul chemin

Le CLI utilise `X-FinTerminal-Key`, le web utiliserait `Authorization: Bearer`.
`/mcp` devrait accepter **les deux**. C'est faisable — chaîner les deux
contrôles — mais deux portes valent toujours moins qu'une : celle qu'on teste
le moins est celle qui cède.

Alternative : migrer aussi le CLI sur OAuth. Coût : la simplicité du
`--header` disparaît, et le CLI sait aussi faire OAuth (`--client-id`,
`--client-secret` sont dans `claude mcp add --help`).

### 7.4 Le risque de portée

Le connecteur web expose les 39 outils à une surface plus large que le CLI :
l'app Claude, sur tous les appareils connectés au compte. Le périmètre est en
lecture seule, donc rien ne peut être détruit — mais `portfolio_transactions`
sert le portefeuille nominatif.

---

## 8. Alternatives à l'OAuth complet

| # | Option | Ce qu'elle vaut | Sa limite RÉELLE |
|---|---|---|---|
| **A** | Statu quo, CLI seulement | Coût nul, déjà en production | Pas de connecteur web. C'est la décision 6 telle qu'elle est |
| **B** | OAuth minimal, DCR désactivé, client pré-provisionné | 4 endpoints, ~300 lignes, 0 dépendance | Le consentement reste à concevoir (§7.2) |
| **C** | OAuth délégué à un fournisseur externe (Auth0, Clerk…) | On n'écrit ni stockage ni consentement | Une dépendance externe et un compte de plus pour un outil personnel. Et le fournisseur doit accepter `resource` (RFC 8707) et le `client_id` fixe |
| **D** | Reverse-proxy qui injecte l'en-tête | Aucun code applicatif | **Ne marche pas** : c'est le *client* qui refuse d'envoyer un en-tête, pas le serveur qui refuse de le lire. Un proxy ne peut pas ajouter ce que le client n'envoie jamais |
| **E** | Auto-approbation sur `/authorize` | Trivial | **À écarter.** Ouvre l'API à qui connaît le `client_id`, qui n'est pas un secret. Pire que l'existant, avec l'apparence du contraire |

**L'option D mérite d'être écartée explicitement** parce qu'elle est la
première idée qui vient. Le blocage n'est pas côté serveur.

---

## 9. Découpage et décisions

### Découpage proposé — 4 PRs

| PR | Contenu | Vérifiable par |
|---|---|---|
| **1 — la porte de découverte** | Exempter les `.well-known` de `SharedKeyMiddleware` et émettre `WWW-Authenticate` sur le 401 de `/mcp`. **Aucun OAuth encore.** | `curl` : les deux `.well-known` répondent 200 ou 404 *franc*, plus 401 ; le 401 de `/mcp` porte l'en-tête |
| **2 — le provider, hors ligne** | Les 9 méthodes, stockage Redis, aucune route montée. Tests seuls | Tests : PKCE invalide rejeté, code expiré rejeté, jeton d'une autre audience rejeté |
| **3 — le consentement** | L'écran de `/authorize` et son contrôle humain | `curl` : `/authorize` sans preuve ne rend jamais de code |
| **4 — le câblage** | `AuthSettings`, montage des routes, double contrôle sur `/mcp`, doc | Bout en bout depuis claude.ai, connecteur réellement ajouté |

L'ordre suit la même règle qu'au chantier B : **ce qui ouvre une porte arrive
en dernier**, et chaque étape est vérifiable seule.

### Livré (2026-08-21) — les quatre PR, et ce que chacune a réellement coûté

| PR | | Ce qu'elle a livré, et l'imprévu |
|---|---|---|
| 1 — porte de découverte | #52 | Conforme au plan. Un correctif immédiat (#54) : derrière le proxy Railway, le défi annonçait `http` — `--forwarded-allow-ips` dans le `Procfile` |
| 2 — provider | #53 | Conforme. Postgres, accès 1 h, rafraîchissement 30 j rotatif |
| 3 — consentement | #56 | **Deux défauts trouvés dans les PR précédentes**, cf. l'errata `state` ci-dessus et la note sur `create_all` ci-dessous |
| 4 — câblage | #57 | Conforme. La validation d'audience, que le SDK ne fait pas, est ajoutée dans le middleware |

#### `create_all` ne modifie jamais une table existante

Piège certain pour une session future, découvert en ajoutant la colonne
`state` à la PR 3. Les deux tables OAuth avaient été créées au déploiement de
la PR 2 ; `create_all` crée les tables **manquantes** et ne touche pas à
celles qui existent, donc la colonne n'aurait jamais atteint la production.
Le défaut ne se serait vu qu'à la première écriture réelle, sous la forme
d'une colonne inconnue — c'est-à-dire au premier consentement d'un
utilisateur.

`_RECREATED_WHEN_EMPTY` (`app/db/database.py`) recrée au boot les tables
vides dont le schéma a bougé. Elle ne contient que `transactions` et les deux
tables OAuth, et **le comptage reste la garde** : une table peuplée n'est
jamais supprimée. `universe`, `thirteenf_breadth` et `financial_metrics` en
sont exclues à dessein — une recréation au boot masquerait une ingestion
oubliée derrière une table vide mais neuve.

**La règle générale** : toute PR qui ajoute une colonne à une table déjà
déployée doit se demander comment cette colonne atteint la production. Le
dépôt n'a pas de migrations ; il n'a que ce mécanisme-là et la migration à la
main.

#### Ce que le SDK ne valide pas, et que nous validons

Relu dans `mcp/server/auth/middleware/bearer_auth.py` : `BearerAuthBackend`
vérifie que le jeton existe et qu'il n'a pas expiré, **et rien d'autre**. Ni
l'audience (RFC 8707), ni la portée. Un jeton émis pour une autre ressource y
passerait.

Les deux contrôles sont donc dans `app/middleware.py`, avec `verify_bearer` :
audience absente ou différente ⇒ 401 ; portée insuffisante ⇒ **403**, parce
qu'un client conforme retente après un 401 (le jeton a pu expirer) et
abandonne sur un 403. Les confondre le ferait boucler sur un refus définitif.

#### Ce qui n'a toujours pas pu être mesuré

Le `issuer` servi porte une **barre finale** (`https://…app/`) : `AnyHttpUrl`
de pydantic la pose, et le SDK construit ses métadonnées à partir de ce type.
Rien ne permet de savoir depuis ce dépôt si le client claude.ai compare
l'issuer octet à octet. C'est le dernier point que seule une tentative de
connexion réelle tranchera — au même titre que le §1.

### Ce qui revient à Daoudi

1. **Comment un humain prouve son droit sur `/authorize`.** C'est LA décision.
   Options : la clé partagée existante saisie dans un formulaire ; un mot de
   passe dédié ; un lien à usage unique envoyé hors bande. L'auto-approbation
   est à écarter (§7.2, option E).
2. **Redis ou Postgres pour les jetons** — l'avis du §6 a été renversé par la
   mesure sur `create_all` et penche désormais vers **Postgres**.
3. **Un mécanisme ou deux sur `/mcp`** : garder `X-FinTerminal-Key` pour le CLI
   à côté du Bearer, ou migrer le CLI sur OAuth lui aussi.
4. **Durée de vie des jetons, et refresh ou non.** Sans refresh, une
   reconnexion manuelle à l'expiration ; avec, une rotation à implémenter.
5. **Le périmètre du connecteur web.** Les 39 outils, ou un sous-ensemble ?
   `portfolio_transactions` sert le portefeuille nominatif.
6. **Est-ce que ça vaut le coup ?** Le CLI fonctionne déjà. La question n'est
   pas technique — c'est la valeur d'avoir les 39 outils dans l'app Claude
   contre ~600 lignes et une porte publique de plus.

---

## 10. Arbitrages rendus (2026-08-21)

| # | Décision |
|---|---|
| 1 | **Consentement** : `/authorize` sert un écran qui exige `FINTERMINAL_API_KEY`, comparée par `compare_digest`. Pas d'auto-approbation, pas de nouveau secret, pas de base d'utilisateurs. Un utilisateur, une clé |
| 2 | **DCR désactivé** : `client_id` et `client_secret` en variables d'environnement, saisis dans « Paramètres avancés ». `/register` n'existe pas |
| 3 | **`SharedKeyMiddleware`** : `.well-known/*`, `/authorize` et `/token` **exemptés**. `/mcp` reste protégé et accepte **deux** modes — en-tête partagé (CLI) **ou** jeton OAuth. Le CLI ne doit pas casser |
| 4 | **`WWW-Authenticate`** ajouté sur le 401 de `/mcp` |
| 5 | **Stockage** : cf. §6 — recommandation **Postgres** |
| 6 | **Le CLI reste la voie de secours** si le connecteur web casse |

### Ce que ces arbitrages ne couvrent PAS

Trois des six décisions du §9 restent ouvertes, et deux d'entre elles pèsent
sur le découpage :

- **Durée de vie des jetons, et refresh ou non.** Sans refresh, une reconnexion
  manuelle à l'expiration ; avec, une rotation à implémenter. Le choix change
  ce que la PR 2 doit écrire.
- **Le périmètre du connecteur web.** Les 39 outils, ou un sous-ensemble ?
  `portfolio_transactions` sert le portefeuille nominatif, et l'app Claude est
  une surface plus large que le CLI.
- **Est-ce que ça vaut le coup**, sachant que le CLI fonctionne déjà.
  L'arbitrage 6 tranche la *voie de secours*, pas la valeur du chantier.

Une conséquence de l'arbitrage 3 mérite d'être notée : `/mcp` portera **deux
mécanismes d'authentification**. C'est assumé, mais deux portes valent toujours
moins qu'une — celle qu'on teste le moins est celle qui cède. Les tests doivent
couvrir les deux, et l'échec de l'une ne doit jamais ouvrir l'autre.

---

## Annexe — reproduire les mesures

```bash
API=https://finterminal-back-production.up.railway.app

# Ce que le client claude.ai sonde, et ce qu'il reçoit aujourd'hui
for p in /mcp /.well-known/oauth-protected-resource \
         /.well-known/oauth-authorization-server /register /authorize /token; do
  printf "%-46s " "$p"; curl -s -o /dev/null -w "%{http_code}\n" "$API$p"
done

# L'en-tête que la spec exige sur le 401
curl -s -o /dev/null -D - -X POST "$API/mcp" -H "Content-Type: application/json" \
  -d '{}' | grep -i www-authenticate
```

```python
# Ce que le SDK génère sous nos épingles, sans rien installer
from mcp.server.auth.routes import create_auth_routes, create_protected_resource_routes
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.server.auth.provider import OAuthAuthorizationServerProvider
from pydantic import AnyHttpUrl

class Stub(OAuthAuthorizationServerProvider): pass

for r in create_auth_routes(
        provider=Stub(), issuer_url=AnyHttpUrl("https://exemple"),
        client_registration_options=ClientRegistrationOptions(enabled=False)):
    print(r.path, sorted(r.methods))
```

Sources documentaires : la page *Get started with custom connectors using
remote MCP* de support.claude.com pour le contenu du formulaire, et la section
*Authorization* de la spécification MCP `2025-06-18` pour les niveaux
normatifs.
