# Retrait prod — le schéma `universe_test` supprimé de la base `railway`

**Date de l'opération** : 2026-09-13.
**Base** : `railway`, hôte `switchyard.proxy.rlwy.net`, PostgreSQL 18.6.
**Ordre émis** : `DROP SCHEMA "universe_test" CASCADE;`
**Lancé par** : Daoudi, à la main, depuis un script à garde-fou.

**Verdict : schéma supprimé, `public` inchangé, application saine.**

---

## 1. Ce qui a été supprimé

| | |
|---|---|
| tables | **2** — `universe`, `financial_metrics` |
| index | **21** |
| lignes | **58** — `universe` 54, `financial_metrics` 4 |
| nature | des **fixtures de test**, jamais de la donnée applicative |

C'était le schéma de `tests/test_universe_endpoints.py`, laissé par un run
interrompu à une époque où le module n'avait pas encore son garde-fou. Il n'a
jamais contenu autre chose que ces deux tables.

## 2. La vérification d'isolement, faite AVANT et en lecture seule

| contrôle | résultat |
|---|---|
| clés étrangères traversant la frontière du schéma | **aucune** |
| vues / règles d'ailleurs en dépendant | **aucune** |
| toute dépendance sortante, toutes catégories | **aucune hors dépendances internes** |
| fonctions, types, extensions dans le schéma | **aucun** |
| présence dans un `search_path` (session, rôle, base) | **absent de tous** |
| nommé par `app/` ou `scripts/` | **aucune occurrence** |

Rien dans `public` ne pouvait donc être atteint par la suppression. C'est ce que
le résultat du §3 confirme après coup plutôt que de le supposer.

## 3. `public` avant et après — identique

| | avant | après |
|---|---:|---:|
| tables dans `public` | 11 | **11** |
| `transactions` | 46 | **46** |
| `universe` | 112 671 | **112 671** |
| `oauth_tokens` | 4 | **4** |

Schémas restants : **`public`**, et lui seul.

## 4. Contrôles applicatifs après coup

| sonde | résultat |
|---|---|
| `GET /api/v1/health` | **200** |
| `OPTIONS /api/v1/portfolio/watchlist` | **405** — la route existe toujours |

Le `405` est le détecteur posé par `docs/watchlist.md` §2.3 : sur un chemin
inexistant il vaudrait 404. L'application n'a pas été perturbée.

## 5. Le garde-fou du script

L'ordre n'a pas été passé à la main dans un client SQL. Le script exigeait
trois conditions, et il aurait refusé si l'une manquait :

1. `--confirm` explicitement fourni — sans lui, il affiche l'état et s'arrête ;
2. le schéma contenant **exactement** `universe` et `financial_metrics` — toute
   autre composition faisait refuser sans rien émettre ;
3. `public` recompté avant et après, avec comparaison des quatre compteurs.

La première tentative a d'ailleurs **échoué avant d'émettre quoi que ce soit** :
un `print` portant une flèche `→` a levé sur une console en cp1252, à la ligne
précédant immédiatement l'exécution. Contrôlé en lecture seule dans la foulée —
le schéma était toujours là, rien n'avait été émis. La sortie du script a été
forcée en UTF-8 avant la seconde tentative.

## 6. Les trois documents qui le décrivaient présent RESTENT INCHANGÉS

| document | ce qu'il dit |
|---|---|
| `docs/phase0/lifespan-ddl-guard.md` §3.2 | « il en reste une trace en production, maintenant » — le schéma et ses 2 tables |
| `docs/prod/verif_82_halal_status.md` | « Schémas présents : `public`, `universe_test` » |
| `docs/phase0/bloc_c_corrections.md` §2.1 | « `universe_test` est **laissé tel quel** sur la prod, comme demandé » |

**Aucun des trois n'est corrigé, et c'est délibéré.** `CLAUDE.md` pose que les
mesures de `docs/phase0/` ne se réécrivent pas après coup — **une mesure se
date**. Ces trois relevés étaient vrais le jour où ils ont été faits ; les
retoucher effacerait la trace de l'incident qu'ils servent précisément à
documenter, et ferait disparaître le fait qu'un résidu de test a vécu des
semaines dans la base de production.

Le présent document est donc la **suite** de ces trois-là, pas leur correction :
ils disent ce qui était, il dit ce qui a changé et quand.

## 7. Ce que ce retrait ne règle pas

Il supprime un résidu, pas sa cause. Les modules
`test_oauth_consent`, `test_oauth_provider` et `test_oauth_wiring` construisent
toujours leur moteur depuis `DATABASE_URL` sans garde-fou, et le lifespan émet
toujours du DDL sur la base que cette variable désigne. Tant que la PR 1 du plan
de `docs/phase0/lifespan-ddl-guard.md` §7 n'est pas passée, un schéma de test
peut réapparaître ici au prochain `pytest` lancé depuis un poste branché sur la
production.
