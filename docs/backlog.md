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

---

## 3. `universe.delisted` affirme « vivant » sur des lignes qui ne cotent plus

**Où** : `universe.delisted`, alimentée par `scripts/refresh_universe.py`.
**Constaté le** : 2026-09-19, en mesurant le taux de réussite du chemin
fondamentaux hors US (`docs/phase0/screener-hors-us.md` §2.4).

Sur un tirage aléatoire de 135 symboles hors US **filtré sur `not delisted`**,
plusieurs lignes sortent en 404 chez Yahoo parce que le titre n'existe plus :

| symbole | ce qu'il est devenu |
|---|---|
| `RPS.L` | RPS Group, racheté par Tetra Tech en 2023 |
| `ENGI.MI` | ligne milanaise disparue |
| `3390.T` | ligne tokyoïte disparue |
| `005390.KS` | ligne séoulienne disparue |

**Le compteur de 10 403 lignes radiées est donc un plancher**, et le filtre
`not delisted` ne protège pas de ce qu'il promet. Conséquence directe : toute
mesure de couverture faite sur `not delisted` sous-estime le taux de réussite
d'une source externe, puisqu'elle lui demande des titres morts.

**Ce qui manque pour décider** : le volume. Un échantillon de 135 symboles montre
que le défaut existe ; il ne dit pas combien de lignes sont concernées. Le
mesurer demande de confronter l'univers entier à une source de cotation, donc
exactement l'appel en masse que cette Phase 0 a renoncé à émettre.

**Non tranché.** Le correctif est dans `refresh_universe.py`, pas dans un
consommateur : une ligne radiée doit être marquée à l'ingestion, sinon chaque
appelant réinvente sa propre garde.

### Le défaut joue aussi DANS L'AUTRE SENS, et là il est chiffré

Mesuré le 2026-09-19 en appariant les déposants de la CVM brésilienne à
`universe` (`docs/phase0/cvm-bresil.md` §6.4) : **96 sociétés cotées à B3 et
déposantes à la CVM sont totalement ABSENTES de `universe`** — Azul, Americanas,
Grupo Casas Bahia, Allos, Auren, Azzas 2154, Brava Energia, Brisanet… et **1 de
plus y est marquée radiée à tort**.

Ce n'est plus seulement « des lignes mortes déclarées vivantes », c'est aussi
« des lignes vivantes absentes ». Et cette moitié-là **est** chiffrée, parce que
l'appariement s'est fait contre un registre officiel complet (B3 + CVM) et non
contre une source de cotation à interroger titre par titre.

**Conséquence immédiate et gratuite** : un `refresh_universe` à jour ferait
passer la couverture de `cvm_financial_metrics` de **251 à ~347 émetteurs**,
sans une seule requête de plus vers la CVM. C'est le levier le moins cher
identifié sur ce périmètre.

**Où sont les mesures** : `docs/phase0/screener-hors-us.md` §2.4 (le sens
« mortes déclarées vivantes ») et `docs/phase0/cvm-bresil.md` §6.4 (le sens
« vivantes absentes », chiffré).

---

## 4. `exchange=LSE` seul rend zéro au screener

**Où** : `app/routes/screener.py`, interaction entre le défaut `mic` et le
paramètre `exchange`.
**Constaté le** : 2026-09-18 (`docs/non-us-coverage.md`, point ouvert n° 6),
**toujours ouvert** au 2026-09-19.

Sans `mic` explicite, le screener borne à la liste blanche des places
américaines (`WHITELIST_MIC_US`). `exchange` **ne lève pas** ce défaut :
`exchange=LSE&country=all` rend donc **0**, alors que 4 177 lignes de l'univers
portent `exchange = 'LSE'`.

**Pourquoi ça compte plus qu'il n'y paraît** : c'est le premier geste d'un
utilisateur qui cherche Londres, et le zéro se lit « il n'y a rien », pas
« votre filtre a été écrasé par un défaut ». C'est le même défaut de lecture que
le zéro des bornes financières, que la PR #117 a corrigé en le NOMMANT — sauf
qu'ici il n'est pas nommé du tout.

**Ce qui manque pour décider** : l'arbitrage. Trois sorties possibles, aucune
mesurée — faire lever le défaut `mic` par `exchange` comme `q` le fait déjà,
refuser la combinaison en 422, ou la servir en nommant le défaut appliqué. La
première est la plus proche de ce que `q` fait déjà, donc la moins surprenante.

**Où sont les mesures** : `docs/phase0/non-us-coverage.md` §7.2 (`exchange=LSE`
rend 0) et `docs/phase0/screener-hors-us.md` §1.5 (les 4 177 lignes de XLON).
