# Plus aucun DDL de régime nominal au démarrage

**Décision** : `oauth_authorization_codes` sort de `_RECREATED_WHEN_EMPTY`.
**Mesure qui la justifie** : `docs/phase0/lifespan-ddl-guard.md` §2.4
(2026-09-13). Ce document porte la décision ; la mesure vit là-bas.

---

## 1. Le fait

`_migrate_empty` (`app/db/database.py`) supprime et laisse recréer toute table
de `_RECREATED_WHEN_EMPTY` qui **existe et est vide**. `oauth_authorization_codes`
était dans cette liste et est **vide en permanence** : chaque démarrage de
l'application émettait donc, sur la base de production,

```
SELECT COUNT(*) FROM oauth_authorization_codes      -> 0
DROP TABLE oauth_authorization_codes
CREATE TABLE oauth_authorization_codes (…)
CREATE INDEX ix_oauth_authorization_codes_client_id ON oauth_authorization_codes (client_id)
CREATE INDEX ix_oauth_authorization_codes_expires_at ON oauth_authorization_codes (expires_at)
```

Reproduit verbatim le 2026-09-13 sur un Postgres jetable, moteur en
`echo=True`, sur un état de même forme que la production (`transactions`
peuplée, `oauth_tokens` peuplée, `oauth_authorization_codes` vide).

**C'était le seul DDL de régime nominal du dépôt.** Tous les autres ordres
émis par `init_db` sont conditionnels à une table manquante.

## 2. La règle qui manquait

La liste existe pour **absorber une évolution de schéma** : `create_all` ne
touche jamais une table qui existe, donc une colonne ajoutée après coup n'est
jamais émise, et le défaut n'apparaît qu'à la première écriture en production.
Supprimer une table vide et la laisser recréer rattrape ce cas.

Le commentaire d'origine ne posait qu'**une** condition — « n'avoir rien à
conserver quand elle est vide » — et `oauth_authorization_codes` la remplissait
parfaitement. La seconde, jamais écrite, est celle qui décide :

> **Être vide ne doit pas être l'état de RÉGIME de la table.**

Un mécanisme de rattrapage doit se déclencher exceptionnellement. Une table dont
l'état normal est le vide le déclenche à tous les coups, et le rattrapage
devient un DDL permanent.

`oauth_authorization_codes` viole cette condition par construction : un code
d'autorisation vit **cinq minutes** (`AUTHORIZATION_CODE_TTL`,
`app/services/oauth_provider.py:79`), et `_purge_expired`
(`app/services/oauth_provider.py:396`) efface les périmés à chaque émission. La
table n'est peuplée que pendant les quelques secondes d'un flux de connexion.

## 3. Le flux OAuth ne dépend pas de cette recréation

Vérifié par lecture, et voici exactement ce qui a été lu.

| ce qui a été lu | fichier:ligne | ce que ça établit |
|---|---|---|
| `AUTHORIZATION_CODE_TTL = timedelta(minutes=5)` | `oauth_provider.py:79` | la durée de vie d'un code, d'où le vide permanent |
| `_expired(value) -> _aware(value) <= _now()` | `oauth_provider.py:103` | la péremption est une comparaison de dates, **par ligne** |
| `load_authorization_code` : `if _expired(row.expires_at): return None` | `oauth_provider.py:218`, garde ligne 230 | **un code périmé est refusé à la lecture**, que la table ait été recréée ou non |
| `exchange_authorization_code` : `delete(...).where(code == ...)` | `oauth_provider.py:243`, suppression lignes 257-259 | le code est consommé par un `DELETE` ciblé, jamais par un `DROP` |
| `load_pending` : `if row is None or _expired(...)` | `oauth_provider.py:421`, garde ligne 429 | même garde sur le chemin de l'écran de consentement |
| `_purge_expired` : `delete(...).where(expires_at <= now)` | `oauth_provider.py:396` | le nettoyage est un `DELETE`, ciblé sur la péremption |
| `load_access_token` : `if row is None or row.kind != kind or _expired(...)` | `oauth_provider.py:366` | idem sur les jetons |

**Trois conclusions.**

1. **La péremption est vérifiée ligne par ligne, à chaque lecture.** Un code
   périmé survivant en base est inoffensif : il est refusé comme un code
   inventé, et le refus est délibérément indiscernable pour qu'un attaquant
   n'apprenne pas qu'il a existé.
2. **Le vidage de la table est un `DELETE`, pas un `DROP`.** `_purge_expired`
   est la seule chose qui la nettoie, et elle est appelée à l'**émission**
   (`oauth_provider.py:201` et `:326`) — les deux seuls points où la table
   grandit.
3. **Rien au démarrage ne touche cette table.** `attach_oauth`
   (`app/oauth_wiring.py:97-100`) construit le provider et monte les routes ;
   il n'appelle pas `_purge_expired`, et `grep -rn "_purge_expired" app/` ne
   rend que les deux points d'émission. La docstring de `_purge_expired` dit
   « appelée au démarrage et à chaque émission » — **la première moitié est
   inexacte**, constaté au grep, et laissée telle quelle ici : la corriger
   dépasse le périmètre de cette PR.

Le `DROP`/`CREATE` supprimé ne rendait donc **aucun** service au flux OAuth. Il
recréait, à chaque boot, une table déjà vide et déjà conforme.

## 4. Ce que la PR verrouille

`tests/test_no_nominal_ddl.py` monte un schéma **déjà conforme** dans l'état de
la production, lance le vrai `init_db` contre un vrai Postgres, et capte le SQL
réellement envoyé via `before_cursor_execute`.

| test | ce qu'il prouve |
|---|---|
| `test_a_conformant_schema_gets_no_destructive_ddl` | aucun `DROP`, `TRUNCATE` ni `ALTER` |
| `test_no_create_table_either_on_a_conformant_schema` | aucun `CREATE` non plus : il n'y a rien à créer |
| `test_the_empty_oauth_codes_table_is_left_alone` | la table est bien vide — donc elle *aurait* déclenché la recréation — et elle existe toujours après |
| `test_the_table_is_not_even_counted_anymore` | `_migrate_empty` ne compte plus que `transactions` et `oauth_tokens` |
| `test_putting_the_table_back_makes_the_drop_reappear` | **contrôle négatif** : réintégrée, le `DROP` revient. Sans lui, les quatre précédents pourraient passer sans rien mesurer |
| `test_the_list_no_longer_holds_the_oauth_codes_table` | garde bon marché, qui tourne **sans base** |
| `test_a_table_whose_steady_state_is_empty_must_stay_out` | la condition 2, appliquée aussi à `watchlist` et `halal_status` |

**Vérifié en cassant le code, pas seulement en lisant les tests** : remettre
`oauth_authorization_codes` dans `_RECREATED_WHEN_EMPTY` fait tomber **5 tests
sur 7**. Le module ne peut donc pas passer au vert sur une régression.

Détail d'implémentation qui a son importance : le schéma de test est posé par
`search_path` sur la connexion, et **non** par `schema_translate_map` comme
ailleurs dans le dépôt. `_migrate_empty` exécute `text(f"SELECT COUNT(*) FROM
{name}")`, du SQL **brut** que la traduction de schéma ne touche pas — sous une
traduction, ce comptage irait lire `public` et le test passerait en ne mesurant
rien.

## 5. Ce que cette PR ne fait pas

- **Elle ne touche aucune autre entrée de la liste.** `transactions` et
  `oauth_tokens` restent.
- **Elle ne corrige pas la cause du DDL côté tests.** Un `pytest` lancé depuis
  un poste branché sur la production émet toujours du DDL en production — c'est
  la PR 1 du plan de `docs/phase0/lifespan-ddl-guard.md` §7, et elle est
  indépendante de celle-ci.
- **Elle ne met pas en place un rôle Postgres sans droit DDL.** Elle en lève le
  blocage mesuré, rien de plus : `_migrate_empty` n'émettait plus de `DROP` en
  régime nominal, donc un tel rôle ne ferait plus échouer le démarrage. Mais
  `create_all` demanderait toujours le droit de créer une table le jour où une
  PR en ajoute une.

## 6. Le cas frontière laissé ouvert : `oauth_tokens`

`oauth_tokens` reste dans la liste, et la question mérite d'être posée plutôt
qu'enterrée.

| | `oauth_authorization_codes` | `oauth_tokens` |
|---|---|---|
| durée de vie d'une ligne | **5 minutes** | 1 h (accès) / 30 j (rafraîchissement) |
| état mesuré le 2026-09-13 | **0 ligne** | **4 lignes** |
| état de régime | **vide** | peuplé tant qu'un client est connecté |

Elle satisfait donc la condition 2 **aujourd'hui**. Elle la violerait pendant
toute période sans client claude.ai connecté — les jetons de rafraîchissement
expirent au bout de 30 jours, et une déconnexion prolongée viderait la table,
qui recommencerait alors à émettre un `DROP`/`CREATE` à chaque boot.

**Non tranché ici, à dessein** : le périmètre de cette PR est fermé sur une
seule entrée, et sortir `oauth_tokens` sur la foi d'un scénario non observé
serait décider sans mesure. À rouvrir si la table est un jour constatée vide en
production sur plusieurs démarrages consécutifs — le symptôme se lit dans les
logs Railway, ligne `Table oauth_tokens vide : recréation pour MAJ schéma`
(`app/db/database.py`, dans `_migrate_empty`).
