# D279 — la CI a vu ce que ce poste ne peut pas voir

Mesuré le 2026-12-25.

## Le défaut

`#1347` a posé une borne sur `/authorize` : `_S256_CHALLENGE.fullmatch` refuse
tout `code_challenge` qui n'est pas un vrai défi S256 — 43 caractères
base64url, RFC 7636 §4.2. Trois fichiers de test passaient encore
« challenge-pkce », **14 caractères**. La CI de la PR a rendu **99 échecs**.

## Pourquoi la suite locale disait le contraire

| mesure | valeur |
|---|---|
| `-k "authorize or oauth or consent or pending or auth"` sur ce poste | **90 passed, 65 skipped** |
| raison du saut | « Aucune base de test : poser `TEST_DATABASE_URL` (Postgres jetable) ou `DATABASE_URL` sur un Postgres local » |
| fichier entièrement ignoré | `tests/test_oauth_consent.py` |
| ce que la CI rendait au même moment | **99 échecs** |

**Pour cette famille, la suite locale n'est pas un garde-fou.** Elle rend « tout
passe » sur 90 tests pendant que 65 ne s'exécutent pas, dont ceux qui
traversent la borne. C'est le pendant exact de **D280**, trouvée le même jour
dans l'autre sens : là, c'est la CI Linux qui ne voit pas ce que le poste
Windows voit.

## Le second défaut, qui ne se voit que dans la trace

Le refus juste ne ressortait pas sous son nom :

```
AuthorizeError: ('invalid_request', 'code_challenge invalide …')
→ FrozenInstanceError: cannot assign to field '__traceback__'
   at contextlib.py:195
```

`mcp.server.auth.provider.AuthorizeError` est un **dataclass GELÉ** — vérifié
dans `__dataclass_params__` : `frozen=True`. Levée et attrapée directement,
elle fonctionne. Mais `contextlib.__exit__` fait `gen.throw(value)`, et Python
assigne `value.__traceback__` en propageant — ce que le `__setattr__` d'un
dataclass gelé refuse. Le gestionnaire de contexte en cause est
`with TestClient(app, follow_redirects=False)`.

Conséquence : **le refus est bon, c'est son transport qui casse**, et le
symptôme ne nomme plus sa cause. Les bornes elles-mêmes n'ont pas été touchées.

Reste à mesurer : un `@contextmanager` est-il dans la pile d'appel en
production, ou seulement sous `TestClient` ? Tant que ce n'est pas établi, on
ne change rien dans `app/` — le refus produit la bonne réponse.

## Le garde-fou, et l'exception qu'il a fallu mesurer

`tests/test_d279_defi_pkce_des_tests.py` **ne demande aucune base** : il relit
les trois fichiers et passe chaque défi littéral par `_S256_CHALLENGE`, la
garde elle-même. Il recalcule aussi le défi depuis son vérifieur, plutôt que de
recopier la constante — un défi recopié de travers passerait la forme et
resterait invérifiable par `/token`.

**Une occurrence est légitimement exemptée, et la mesure l'établit.**
`tests/test_oauth_consent.py:628` passe « challenge-pkce » à un
`AuthorizationParams` construit **directement**, qui ne traverse jamais
`/authorize` : ce test vérifie que pydantic ne normalise pas une URL hostile,
et la valeur du défi n'y joue aucun rôle. Exiger un défi valide là serait un
faux positif — la faute même que ce lot corrige ailleurs. L'entrée est inscrite
dans `EXCEPTIONS` avec sa raison, et un test refuse qu'elle survive à la
disparition de l'occurrence qu'elle couvre.

Vérifié en le cassant : un `code_challenge=CHALLENGE` remis en placeholder dans
`tests/test_oauth_wiring.py` fait tomber le garde-fou ; restauré, les six
passent.
