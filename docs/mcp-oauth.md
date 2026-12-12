# Connecteur claude.ai — OAuth, et la clé partagée comme seule preuve

Fichier : `app/routes/oauth_consent.py` (`GET` et `POST /authorize/consent`).
Mesures et arbitrages : `docs/phase0/phase0_mcp_oauth.md` (PR #52, #53, #56,
#57).

**Décision** : le formulaire de claude.ai n'accepte qu'un `client_id` et un
`client_secret` OAuth, donc un flux OAuth existe ; l'humain prouve son droit en
saisissant `FINTERMINAL_API_KEY` sur notre écran. Pas de nouveau secret, pas de
base d'utilisateurs.

- Les routes du SDK (`/authorize`, `/token`, métadonnées) sont montées à part,
  et **tout ou rien** : une variable d'environnement manquante, aucune route. Ni
  enregistrement dynamique de client, ni révocation. (L'en-tête de
  `oauth_consent.py` les dit encore « à venir » : il date de #56, #57 les a
  branchées.)
- **La clé** : jamais dans l'URL (formulaire en POST, une clé en paramètre est
  ignorée), jamais dans un journal (on écrit son état, pas sa valeur), comparée
  à temps constant, champ jamais pré-rempli.
- **La dégradation va vers le refus**, à rebours du reste du dépôt : sans base,
  503 ; sans clé, la soumission rend 503. Jamais un code émis.
- Réponses en `no-store` et `no-referrer` ; redirection en 302 (un 307
  rejouerait le POST, donc la clé, vers claude.ai).
- Portée unique : `finterminal:read`.
