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
**PRÉCISÉ le 2026-09-19** par `docs/phase0/screener-couverture-places.md` §4 :
origine tranchée, ampleur chiffrée, et une règle de correction **écartée sur
mesure**. Reste ouvert.

`RPS.L` (RPS Group, racheté par Tetra Tech en 2023) est `delisted = false`, et
`XLNX` (Xilinx, racheté par AMD, radié en février 2022) aussi — **une ligne du
NASDAQ, donc le défaut n'est pas hors US.**

**Ce qui est désormais tranché, et qui ne l'était pas :**

1. **L'origine est l'AMONT.** Trois fichiers de `JerBouma/FinanceDatabase`
   comparés ligne à ligne à la base : **zéro désaccord sur 11 623 symboles
   communs**. `_as_bool` est fidèle, l'ingestion ne perd rien, `RPS.L` est
   `False` chez FinanceDatabase.
2. **L'ampleur** (deux graines `setseed`, 30 lignes par strate et par graine,
   578 appels Yahoo) : **18,3 %** des lignes vivantes de XNYS+XNAS
   (IC 95 % [10,6 % ; 29,9 %], soit ~1 580 lignes) et **25,0 %** de XLON hors
   lignes internationales (IC [15,8 % ; 37,2 %], ~402 lignes) n'ont **aucune**
   série de prix. Dans l'autre sens, 3,3 % et 5,0 % des lignes radiées cotent
   encore sous leur symbole.
3. **La carte de la confiance** : la part de lignes radiées va de **32,4 % sur
   `XNAS`** à **0,1 % sur `XSHE` et `XSHG`**. La source suit les places
   anglo-saxonnes et ne suit quasiment pas la Chine continentale.

**Ce qui manque pour décider n'est plus le volume : c'est une source de
radiation qui ne soit pas un prix.** Les deux signaux disponibles sont
confondus, et c'est ça le vrai obstacle :

- **« cote encore » n'est pas une preuve** — c'est une réattribution de symbole.
  `LB` porte « L Brands, Inc. » et ce qui cote sous `LB` est **LandBridge** ;
  `VG` porte « Vonage » et ce qui cote est **Venture Global**. Même défaut que
  `GORO` chez FINRA. La règle « cote encore ⇒ le drapeau est faux » produirait
  des **titres vivants marqués radiés**, c'est-à-dire le pire des deux sens ;
- **« aucune clôture » est binaire** — zéro ligne, sur 120, rend une dernière
  clôture de plus de deux ans. Le signal confond de vraies radiations (Meggitt,
  Sanne, Leaf Group, Raven Property) et des instruments qui ne sont pas des
  actions ordinaires (obligations, bons, préférentielles, units de SPAC) ;
- **aucune contradiction interne n'est disponible** : **zéro** des 10 403 lignes
  radiées a une ligne dans `discovery_metrics`, la seule table à porter un prix
  daté.

**Non tranché, et le champ est laissé tel quel à dessein.** Le correctif est
dans `refresh_universe.py`, pas dans un consommateur.

**Où sont les mesures** : `docs/phase0/screener-couverture-places.md` §4 et
`docs/phase0/screener-hors-us.md` §2.4.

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

### ~~Conséquence immédiate et gratuite~~ — MESURÉE FAUSSE le 2026-09-19

Cette entrée annonçait qu'un `refresh_universe` à jour porterait la couverture
de `cvm_financial_metrics` de **251 à ~347 émetteurs** « sans une seule requête
de plus ». **Le refresh a été exécuté, et il ne l'a pas fait.**

Mesuré avant / après (`--job universe --force`, 91 s, snapshot 2026-09-06 →
2026-09-13) :

| | avant | après |
|---|---:|---:|
| univers servi | 102 268 | **102 285** (+17) |
| Brésil, toutes places | 1 233 | **1 233** |
| place BVMF | 1 394 | **1 394** |

**Dix-sept lignes insérées sur tout l'univers**, aucune au Brésil. La
prédiction reposait sur une inférence — « ces sociétés sont absentes, donc notre
instantané est en retard » — qui n'a jamais été testée.

**Ce que la mesure a trouvé à la place : deux défauts distincts, que cette
entrée avait fondus en un seul.**

1. **Des lignes PRÉSENTES et cachées par un `delisted` faux.** `AZUL4.SA` est en
   base et marquée radiée ; Azul cote. Sur la place BVMF, `include_delisted=true`
   rend **1 454 lignes contre 1 394** : **60 lignes** sont écartées du service
   par ce drapeau. Un refresh ne pouvait rien y faire — le drapeau vient de
   l'amont, où il est faux, et l'entrée 3 a déjà mesuré **zéro désaccord** entre
   notre base et la source. Le défaut `delisted` n'est donc pas américain ni
   britannique : il est **aussi brésilien**.
2. **Des lignes VRAIMENT absentes de l'amont.** `AMER3` (Americanas), `ALOS3`
   (Allos), `BHIA3` (Casas Bahia), `AURE3` (Auren) : **0 occurrence** dans
   `database/equities/SAO.csv` de FinanceDatabase, vérifié dans le fichier source
   lui-même (1 455 lignes). Aucun refresh ne les fera apparaître.

**Le vrai levier, et il est ailleurs** : l'API B3 que le chantier CVM a déjà
mesurée publie les codes de négociation, le CNPJ et le `codeCVM` **dans une
seule réponse**. C'est une source d'univers pour B3, indépendante de
FinanceDatabase, et elle est déjà prouvée sur 557 émetteurs concordants. Elle
répondrait aux DEUX moitiés du défaut — les absentes et les mal radiées — pour
une requête. Sa fragilité est nommée dans `docs/cvm-bresil.md` §5.3 : API non
documentée, sans quota annoncé, sans repli.

**Leçon de méthode, et c'est pour ça que cette correction reste ici au lieu
d'être effacée** : « ces lignes sont absentes » et « notre instantané est
périmé » sont deux affirmations différentes. La première était mesurée, la
seconde était déduite, et c'est la seconde qui a été annoncée comme un gain
gratuit.

**Où sont les mesures** : `docs/phase0/screener-hors-us.md` §2.4 (le sens
« mortes déclarées vivantes ») et `docs/phase0/cvm-bresil.md` §6.4 (le sens
« vivantes absentes », chiffré).

---

## 4. `universe` ne se purge jamais : elle cumule au lieu de refléter

**Où** : `scripts/refresh_universe.py`, `upsert_rows` / `build_upsert`.
**Constaté le** : 2026-09-19, en instruisant l'entrée 3
(`docs/phase0/screener-couverture-places.md` §4.2).

`TWTR` est **absent** de `NMS.csv` amont et **présent** en base avec
`delisted = true`. L'upsert est `ON CONFLICT (symbol) DO UPDATE` et ne supprime
rien : une ligne retirée du dataset reste en base **indéfiniment, figée sur sa
dernière valeur connue**.

`universe` n'est donc pas un miroir du dataset amont, c'est son **cumul**. Une
ligne peut y être fausse sans que l'amont soit fautif, simplement parce que
l'amont ne la porte plus — et c'est un mode de défaillance de plus pour
l'entrée 3, indépendant de la qualité de la source.

Constat voisin, mesuré au passage : `NMS.csv` compte 7 058 lignes et la base
7 043 sous `exchange = 'NMS'`. Les 15 manquants ont été réclamés par un fichier
alphabétiquement antérieur — `build_rows` garde la première occurrence et
journalise le rejet — donc leur `exchange` est celui de l'autre place.

**Ce qui manque pour décider** : l'arbitrage, et il n'est pas évident.
Supprimer les lignes absentes de l'amont perdrait les symboles qui ont
simplement changé de fichier (les 15 ci-dessus en sont la preuve vivante). Les
marquer radiées serait **inventer un verdict** à partir d'une absence, ce que la
doctrine interdit. Une troisième voie — une colonne « vu au dernier run » —
demanderait un `ALTER TABLE` manuel, `create_all` n'émettant que du `CREATE`
conditionnel.

**Non tranché.**

**Où sont les mesures** : `docs/phase0/screener-couverture-places.md` §4.2.

---

## ~~5. `exchange=LSE` seul rend zéro au screener~~ — TRANCHÉ le 2026-09-19

**Corrigé** par `fix/screener-couverture-et-places`. Décision :
`docs/screener-couverture-et-places.md` §3, mesures :
`docs/phase0/screener-couverture-places.md` §1. Ferme aussi le point ouvert
n° 6 de `docs/non-us-coverage.md`.

La cause n'était aucune des trois hypothèses avancées : **un défaut de PLACE
survivait à une désignation de PLACE.** Un `exchange` explicite lève désormais
le défaut de liste blanche US, exactement comme un `mic` explicite lève le sien —
la relation `exchange → mic` étant fonctionnelle (aucun des 84 codes ne porte
deux MIC), la levée ne peut qu'ajouter des lignes aux codes non US et ne peut
rien changer aux codes US.

`exchange=LSE` passe de 0 à **533**, `&country=all` à **2 697**. Ce n'était pas
le cas de Londres : **77 des 84 codes** rendaient zéro, soit **92 236 lignes
vivantes** inatteignables.

Deux chiffres à ne plus confondre, et l'entrée précédente les confondait :
`exchange = 'LSE'` fait **3 391** lignes, `mic = 'XLON'` en fait **4 177** — les
786 de différence sont `IOB`.

**Reste ouvert, volontairement** : le défaut `country=United States` n'est pas
levé par `exchange`, donc `exchange=LSE` rend les 533 lignes de siège américain
et pas les 2 697 de la place. C'est exactement ce que rend déjà `mic=XLON` ; le
changer demanderait de changer aussi `mic`, donc un contrat déjà servi.

---

## 6. Le front affiche un code machine sous « univers réellement couvert »

**Constaté le 2026-09-19**, en branchant la CVM au screener
(`docs/screener-bresil.md` §8). Ce n'est pas un défaut de sortie : c'est le prix
assumé d'un arbitrage, et il attend une ligne côté front.

`financial_filters.universe` est passé de `sec_xbrl_filers_us` à
`sec_xbrl_filers_us_and_cvm_dfp_filers_br`. Le front traduit cette valeur par une
table de libellés (`src/components/coverage/labels.js`, `SCREENER_UNIVERSES`) qui
rend `null` sur un code inconnu, puis affiche la valeur brute en repli
(`FinancialUniverseNotice.jsx` : `{view.universeText ?? view.universe ?? '—'}`).
**Le code composite sort donc tel quel dans l'interface.**

**Pourquoi la valeur a changé plutôt que d'être laissée** : garder l'ancien code
aurait laissé le front afficher « déposants XBRL à la SEC (émetteurs
américains) » sous « univers réellement couvert » sur un screener qui couvre
aussi le Brésil — une affirmation FAUSSE servie à l'utilisateur, sans qu'il ait
rien à faire pour la voir. Un code machine est moins lisible ; il n'est pas faux.
C'est la règle d'`ECB_MAIN_RATE` : on corrige la donnée sous une clé stable
plutôt que d'ajouter une clé juste à côté d'une fausse.

**Ce qui manque** : deux modifications front, aucune mesure.

1. `SCREENER_UNIVERSES` doit apprendre le nouveau code — ou, mieux, lire la liste
   `financial_filters.universes` (additive, servie depuis le 2026-09-19) et
   composer les libellés des deux codes élémentaires. La seconde option ne se
   périme pas au troisième pays.
2. `FinancialUniverseNotice.jsx` porte une phrase **en dur**, affichée sur un
   total nul : « il dit que l'univers de cette borne ne contient que des
   déposants SEC ». Elle est devenue fausse. La `note` du serveur, elle, est
   rendue verbatim et dit déjà la vérité — c'est ce qui rend ce défaut supportable
   en attendant.

**Où sont les mesures** : `docs/phase0/screener-bresil.md` ; la décision et la
liste complète des fichiers front concernés : `docs/screener-bresil.md` §8.
