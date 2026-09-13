# Backlog — constats ouverts, non tranchés

Ce fichier porte les défauts **constatés et non corrigés**, avec ce qui manque
pour décider. Il n'est ni une liste de souhaits ni une feuille de route : une
entrée n'y figure que si quelqu'un l'a vue, et elle en sort quand elle est
tranchée — corrigée, ou refusée avec sa raison.

Les **mesures** vivent dans `docs/phase0/` et ne se réécrivent pas ; les
**décisions** dans les documents de chantier. Ici, seulement ce qui attend.

---

## 1. La docstring de `_purge_expired` affirme un appel qui n'existe pas

**Où** : `app/services/oauth_provider.py:396`.
**Constaté le** : 2026-09-13, en instruisant la sortie
d'`oauth_authorization_codes` de `_RECREATED_WHEN_EMPTY` (PR #90).

La docstring dit :

> « Supprime codes et jetons périmés. **Appelée au démarrage** et à chaque
> émission. »

`grep -rn "_purge_expired" app/` ne rend que **deux** points d'appel, et tous
deux sont des émissions :

| ligne | contexte |
|---|---|
| `oauth_provider.py:201` | `issue_authorization_code` |
| `oauth_provider.py:326` | échange / rafraîchissement de jeton |

Rien dans `app/main.py` ni dans `app/oauth_wiring.py` n'appelle cette méthode.
**La première moitié de la phrase est fausse.**

**Ce que ça coûte aujourd'hui** : rien de fonctionnel. La péremption est
vérifiée **ligne par ligne à chaque lecture** (`oauth_provider.py:230`, `:429`,
`:366`), donc une ligne périmée qui survit en base est refusée comme un code
inventé. Le seul effet est que la table ne se purge pas tant que personne ne se
connecte — et elle ne grandit pas non plus dans ce cas.

**Deux issues, et il faut choisir** :

1. **corriger la docstring** — deux mots à retirer, et la phrase redevient
   vraie ;
2. **ajouter l'appel au démarrage** que la docstring décrit — un balayage au
   boot, qui a sa logique après un arrêt prolongé.

Les deux sont défendables, et c'est pour ça que ce n'est pas tranché : la
seconde change un comportement, la première avoue qu'on n'en voulait pas.

**Non fait dans la PR #90** : hors de son périmètre fermé.

---

## 2. `oauth_tokens` a le même mode de défaillance que la table sortie en #90

**Où** : `app/db/database.py`, tuple `_RECREATED_WHEN_EMPTY`.
**Constaté le** : 2026-09-13, PR #90.

La PR #90 a sorti `oauth_authorization_codes` de la liste parce que **son état
de régime est le vide**, ce qui transformait un rattrapage de schéma en
`DROP TABLE` + `CREATE TABLE` à chaque démarrage. `oauth_tokens` reste dans la
liste et coche la même case, moins souvent.

| | `oauth_authorization_codes` (sortie) | `oauth_tokens` (restée) |
|---|---|---|
| durée de vie d'une ligne | 5 minutes | 1 h (accès) / 30 j (rafraîchissement) |
| état mesuré le 2026-09-13 | **0 ligne** | **4 lignes** |
| état de régime | **vide** | peuplé **tant qu'un client est connecté** |

Elle satisfait donc la condition aujourd'hui. Elle la violerait pendant toute
période sans client claude.ai connecté : les jetons de rafraîchissement expirent
au bout de 30 jours, une déconnexion prolongée viderait la table, et le
`DROP`/`CREATE` par boot repartirait.

**Le symptôme à guetter**, dans les journaux Railway :

```
Table oauth_tokens vide : recréation pour MAJ schéma
```

à **répétition**, d'un démarrage à l'autre. Une occurrence isolée est normale —
c'est le rattrapage faisant son travail sur une table réellement vide.

**Le contrôle complémentaire**, en lecture seule : l'OID de la table change à
chaque recréation.

```sql
SELECT 'public.oauth_tokens'::regclass::oid;   -- 44042 au 2026-09-13
```

S'il bouge sans qu'une PR ait touché le schéma, c'est ce scénario.

**Non tranché faute de scénario observé.** Sortir la table sur la foi d'un cas
jamais constaté serait décider sans mesure — exactement ce que le dépôt refuse
ailleurs. À rouvrir au premier symptôme.

**Où sont les mesures** : `docs/phase0/lifespan-ddl-guard.md` §2.4.
**Où est la décision qui l'a laissée ouverte** : `docs/no-nominal-ddl.md` §6.
