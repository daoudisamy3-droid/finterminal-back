# Vérification prod — plus de DDL de régime nominal (PR #90)

**Date de la sonde** : 2026-09-13, 15:06 → 15:20 UTC.
**Commit vérifié** : `94a8306` — *fix(db): stop emitting DDL on every boot (#90)*.
**Sonde** : `SELECT` sur `pg_class` et `pg_namespace` de la base `railway`, plus
`GET /api/v1/health`. Lecture seule, aucune écriture, aucun DDL.

**Verdict : la trace du défaut est encore lisible en production, et l'invariant
qui prouvera la correction est posé.**

---

## 1. La preuve par l'OID

Postgres attribue les OID de façon **croissante**. Une table supprimée puis
recréée reçoit donc un OID **plus récent** que les objets créés avant elle —
et cet écart survit au redémarrage qui l'a produit.

| table | OID relevé |
|---|---:|
| `transactions` | 16 406 |
| `universe` | 16 440 |
| `thirteenf_breadth` | 16 822 |
| `financial_metrics` | 17 306 |
| `oauth_tokens` | 44 042 |
| `analyst_estimates_snapshot` | 154 308 |
| `analyst_estimates_capture` | 154 323 |
| `portfolio_settings` | 159 302 |
| `halal_status` | 164 173 |
| **`watchlist`** | **191 786** |
| **`oauth_authorization_codes`** | **191 829** |

**Les deux dernières lignes portent toute la démonstration.**

`watchlist` a été créée **le 2026-09-13**, au déploiement de la PR #88 — c'est
la table la plus jeune du dépôt, et son OID vaut 191 786.

`oauth_authorization_codes` existe depuis le chantier OAuth, des **semaines**
avant. Son OID devrait donc se situer près de celui d'`oauth_tokens` (44 042),
sa jumelle du même chantier. Il vaut **191 829**, soit **43 de plus que
`watchlist`** : l'objet a été créé à un démarrage **postérieur** à celui qui a
posé la watchlist.

Une table ancienne ne peut pas porter un OID plus récent qu'une table créée le
jour même, sauf à avoir été **recréée entre-temps**. C'est exactement le
`DROP TABLE` + `CREATE TABLE` que `_migrate_empty` émettait à chaque boot, et
que la PR #90 supprime.

Les deux autres membres de la liste confirment par contraste :

- `transactions` est à **16 406**, le plus bas de toute la base — jamais
  recréée, parce qu'elle n'a jamais été vide (46 lignes) ;
- `oauth_tokens` est à **44 042** — recréée une fois, il y a longtemps, puis
  plus jamais depuis qu'un client est connecté (4 lignes).

## 2. Ce que ce détecteur prouve, et ce qu'il ne prouve PAS

**Il prouve la recréation. Il ne dit rien de son auteur.**

Un OID qui a changé établit qu'un `DROP` + `CREATE` a eu lieu, pas **qui** l'a
émis. Deux chemins produisent exactement la même trace :

1. un **démarrage normal** de l'application sur Railway, avant la PR #90 ;
2. un **`pytest` lancé depuis un poste** dont `DATABASE_URL` désigne la
   production — le lifespan appelle le même `init_db`
   (`docs/phase0/lifespan-ddl-guard.md`).

Rien dans l'OID ne les distingue, et il ne faut donc pas lire ce document comme
une accusation portée sur l'un des deux. La PR #90 ferme le premier chemin ; le
second reste ouvert tant que la PR 1 du plan de
`docs/phase0/lifespan-ddl-guard.md` §7 n'est pas passée.

## 3. L'invariant de contrôle permanent

> **`oauth_authorization_codes` doit garder l'OID `191829`. À jamais.**

Il ne peut changer que si la table a été supprimée et recréée. Après la PR #90,
aucun démarrage ne le fait plus : **tout changement de cette valeur est donc un
signal**, et il ne demande aucune interprétation.

| lecture | ce que ça dit |
|---|---|
| `191829` après un déploiement | aucune recréation — comportement attendu |
| une autre valeur | une recréation a eu lieu ; reste à établir par quel chemin (§2) |

Le contrôle, en une requête, exécutable partout :

```sql
SELECT 'public.oauth_authorization_codes'::regclass::oid;
```

Et la version qui relève les trois tables de la question d'un coup :

```sql
SELECT c.relname, c.oid
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public'
   AND c.relname IN ('transactions', 'oauth_tokens', 'oauth_authorization_codes')
 ORDER BY c.oid;
```

Valeurs attendues, et elles ne doivent plus bouger : `transactions` 16 406,
`oauth_tokens` 44 042, `oauth_authorization_codes` 191 829.

## 4. Surveillance sur la fenêtre du déploiement

La PR a été mergée à **15:06:11 UTC**. Le déploiement Railway suit le push sur
`main` ; le précédent, mesuré, avait mis **52 secondes** à être servi.

Six relevés de l'OID espacés de 45 secondes ont couvert cette fenêtre, via un
script de sonde en lecture seule
(`scratchpad/oid_probe.py` de la session — éphémère, la requête du §3 le
remplace) :

```
codes_oid=191829
codes_oid=191829
codes_oid=191829
codes_oid=191829
codes_oid=191829
codes_oid=191829
```

**Aucune variation.** Et `GET /api/v1/health` rend **200** tout du long, avec
`postgres_connected: true`.

**Ce que cette surveillance établit, exactement** : sur les quatre minutes et
demie qui ont suivi le merge, aucune recréation n'a eu lieu. Elle **ne prouve
pas** à elle seule que le déploiement de `94a8306` a redémarré l'application
pendant la fenêtre — rien dans les sondes disponibles de l'extérieur ne date un
redémarrage, `/api/v1/health` ne servant aucun temps de fonctionnement. Le
résultat est donc **cohérent avec** la correction, pas sa démonstration.

La démonstration, elle, est ailleurs et elle est complète :
`tests/test_no_nominal_ddl.py` lance le vrai `init_db` contre un vrai Postgres
et capte le SQL réellement envoyé — aucun `DROP`, `TRUNCATE`, `ALTER` ni
`CREATE` sur un schéma déjà conforme — avec un contrôle négatif qui réintègre la
table et vérifie que le `DROP` revient. Remettre l'entrée dans
`_RECREATED_WHEN_EMPTY` fait tomber 5 des 7 tests.

## 5. Ce que cette vérification ne dit pas

- **Elle ne date pas la dernière recréation.** L'OID dit qu'elle a eu lieu après
  celle de `watchlist`, pas quel jour ni à quel démarrage.
- **Elle ne couvre pas `oauth_tokens`.** Cette table reste dans
  `_RECREATED_WHEN_EMPTY` et a le même mode de défaillance, en moins fréquent :
  elle se viderait après une déconnexion prolongée du client claude.ai, et
  recommencerait alors à être recréée à chaque boot. Cas frontière laissé
  ouvert à dessein, argumenté dans `docs/no-nominal-ddl.md` §6. Son OID de
  44 042 fait partie de l'invariant du §3 : s'il bouge, c'est ce scénario qui
  s'est réalisé.
- **Elle ne referme pas le chemin des tests.** Voir §2, second chemin.
