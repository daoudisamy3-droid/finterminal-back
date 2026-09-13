# La watchlist — schéma, arbitrages tranchés, et ce qui est renvoyé

**Chantier** : PR 1 de quatre. Périmètre fermé.
**Mesures qui justifient tout ce qui suit** : `docs/phase0/watchlist.md`
(2026-09-13). Ce document porte les **décisions** ; les **mesures** vivent
là-bas. Ne pas réécrire l'un pour rattraper l'autre.

---

## 1. Ce que la PR 1 livre

| | |
|---|---|
| **Une table** | `watchlist`, neuve, créée au boot par `init_db` / `create_all` |
| **Trois endpoints** | lister enrichi, ajouter, retirer |
| **Six colonnes** | issues d'**un seul** appel réseau par titre |
| **Zéro lien** | avec `transactions`, et aucune colonne halal servie |

Ce qu'elle ne livre pas, et pourquoi, est au §5.

---

## 2. Le schéma

```sql
CREATE TABLE watchlist (
    symbol        VARCHAR NOT NULL PRIMARY KEY,
    added_at      TIMESTAMP WITH TIME ZONE NOT NULL,
    notes         TEXT,
    halal_symbol  VARCHAR
);
```

Quatre colonnes, et chacune a une raison.

| colonne | rôle | pourquoi cette forme |
|---|---|---|
| `symbol` | le titre suivi, **forme `universe`** | La recherche est servie par `/api/v1/screener`, qui rend des symboles d'univers. `AIXA.DE`, jamais `AIXA` — cette dernière n'est pas une ligne de l'univers |
| `added_at` | ordre d'affichage par défaut | Ce n'est **pas** une date d'entrée en position. La watchlist ne sait rien des positions |
| `notes` | texte libre, facultatif | La soupape imposée par l'absence d'Alembic. Une note vide est stockée `NULL`, jamais `''` |
| `halal_symbol` | le pont vers `halal_status` | **Posé maintenant, non servi.** Cf. §3.3 |

**La contrainte d'unicité EST la clé primaire.** Un symbole ne peut être suivi
qu'une fois, et le doublon se refuse sur la contrainte plutôt que sur un
contrôle applicatif qu'une seconde route oublierait un jour. Un porteur, un jeu
de favoris : il n'y a pas d'authentification, donc pas de second utilisateur à
distinguer — même raisonnement que `PortfolioSettings`. Le jour où il y en
aurait un, c'est une colonne de plus dans une clé composite, pas une refonte.

### 2.1 Pourquoi le schéma devait être complet du premier coup

`init_db` appelle `Base.metadata.create_all`, dont le `checkfirst` par défaut
**ne crée que les tables manquantes**. Une table neuve naît donc au démarrage —
c'est le troisième passage par ce chemin après `portfolio_settings` et
`halal_status`, toutes deux présentes en production, donc un mécanisme vérifié
et non supposé.

Le corollaire est le piège : `create_all` **ne touche jamais une table qui
existe**. Une colonne ajoutée après coup n'est **jamais émise**, et le défaut ne
se voit qu'à la première écriture, en production, sous la forme d'une colonne
inconnue. Le dépôt n'a pas d'Alembic — retiré par décision — donc la correction
serait un `ALTER TABLE` à la main sur une table peuplée.

D'où `notes` **et** `halal_symbol` dès la v1, alors que le second ne sert
encore à rien.

### 2.2 `watchlist` n'entre PAS dans `_RECREATED_WHEN_EMPTY`

Ce tuple d'`app/db/database.py` liste les tables supprimées et recréées au boot
quand elles sont vides. Une table qui n'y figure pas n'est **jamais** inspectée
ni supprimée — et c'est exactement le comportement voulu.

**Une watchlist vide est un état NORMAL** : celui du premier jour, et celui de
tout utilisateur qui vient de retirer son dernier titre. L'y mettre ferait
perdre les favoris au premier boot suivant ce retrait. Un test le verrouille.

### 2.3 Le détecteur de déploiement — et pourquoi ce n'est PAS la table

Le détecteur naturel aurait été l'existence de la table. **Il a été dépensé
avant le déploiement, pendant le développement de cette PR, et il faut le dire
plutôt que de laisser un contrôle inopérant dans un document.**

**Ce qui s'est passé, le 2026-09-13 à 15:38 UTC+2.** Lancer
`pytest tests/test_universe_endpoints.py` sur un poste où `DATABASE_URL` pointe
la production a créé la table `watchlist` en production. La chaîne est courte et
elle préexiste à cette PR :

1. ce module monte l'application avec `with TestClient(main_module.app)` ;
2. le gestionnaire de contexte démarre le **lifespan**, donc `init_db()` ;
3. `init_db()` utilise l'engine de `app.db.database`, construit depuis
   **`DATABASE_URL`** — jamais depuis `TEST_DATABASE_URL`, qui ne pilote que le
   moteur du module de test ;
4. `create_all` a donc émis la table neuve sur la base `railway`.

**Constat vérifié après coup, en lecture seule** : la table existe avec ses
quatre colonnes et sa clé primaire, **0 ligne**, aucune dépendance, aucune clé
étrangère. Et surtout, rien d'autre n'a bougé — `transactions` 46 lignes,
`oauth_tokens` 4, `portfolio_settings` 1, `universe` 112 671,
`financial_metrics` 6 985, `thirteenf_breadth` 14 812, `/api/v1/health` à 200.
`_migrate_empty` n'a rien supprimé : il ne regarde que les trois tables de
`_RECREATED_WHEN_EMPTY`, et `oauth_tokens` n'était pas vide.

**Le détecteur utilisable est donc l'ENDPOINT, pas le schéma** — et il est
meilleur, parce qu'il prouve que le CODE est en ligne, pas seulement qu'une
table existe :

```bash
curl -s -o /dev/null -w "%{http_code}\n" \
  -H "X-FinTerminal-Key: $FINTERMINAL_API_KEY" \
  "$API/api/v1/portfolio/watchlist"
```

Avant le déploiement : **404**, la route n'existe pas. Après : **200**, avec
`items: []` et `total: 0`.

**Ce que ça dit du dépôt, au-delà de cette PR.** Sur un poste dont
`DATABASE_URL` désigne la production, `pytest` émettait du DDL sur la
production — `create_all` toujours, et `_migrate_empty` supprimerait
`transactions` si elle était vide. Le garde-fou de `tests/db_guard.py` protège
le schéma de test ; il ne protégeait pas le lifespan, que **cinq modules
démarrent, en six points d'appel** (recomptage de la Phase 0 :
`docs/phase0/lifespan-ddl-guard.md` §1.1 — ce document écrivait « six modules »,
qui comptait les points d'appel).

**Ce défaut est corrigé depuis la PR #91**, hors du périmètre fermé de
celle-ci : `tests/conftest.py` réécrit désormais `DATABASE_URL` avant tout
import applicatif, et `init_db` est neutralisé pour toute la session. Vérifié
de bout en bout — la suite tourne sur un poste branché sur la production sans
que celle-ci reçoive le moindre ordre, instantané avant/après identique.
Décision et limites : **`docs/test-db-guard.md`**.

Lancer la suite ne demande donc plus aucune précaution particulière :

```bash
python -m pytest                      # la production est injoignable
```

Et pour la couverture complète, avec un Postgres jetable :

```bash
export TEST_DATABASE_URL="postgresql://postgres:test@localhost:5433/postgres"
python -m pytest
```

---

## 3. Les trois arbitrages tranchés

### 3.1 La colonne prix est une **CLÔTURE DATÉE**, pas un prix

**Décision** : `last_close` sort de l'appel `history(1y)` déjà nécessaire aux
cinq autres colonnes. **Aucun appel de prix par titre.** La date de la clôture
est servie à côté de la valeur (`last_close_date`), et il en va de même de
chaque base de variation (`previous_close_date`, `change_1mo_base_date`,
`change_1y_base_date`).

**Le motif mesuré.** La série est cachée sous le TTL `ohlcv_daily`, soit **24
heures**. `app/config.py` est explicite : 60 s est « le TTL que doit prendre
TOUT prix servi, d'où qu'il vienne », et la règle vient d'un incident réel — un
prix servi sous la clé `profile` (7 jours) a rendu les clôtures du 14/08
jusqu'au 20/08, **AIXA à 41,27 contre 37,30, soit +10,6 % sur la ligne**.

Appeler « prix » le dernier point d'une série cachée 24 h reproduirait cet
incident à l'échelle de toute la watchlist. L'appeler « clôture », avec sa date,
est exact — et gratuit. Servir un vrai prix coûterait un appel `quote` par
titre : c'est le panier de la PR 2.

**Conséquence à connaître.** Aucune devise n'est servie. Elle demanderait un
appel `.info` par titre, soit exactement le panier de la PR 2. Le payload rend
`mic` et `exchange` — la place, pas la monnaie. Une clôture de `37,54` sur
`XETR` et une de `206,74` sur `XNAS` ne sont donc pas comparables, et rien dans
la PR 1 ne prétend le contraire.

### 3.2 Le graphe comparatif ne porte PAS la courbe du portefeuille

**Décision** : hors périmètre de cette PR. Il arrive en PR 3, **sans** la courbe
du portefeuille.

**Le motif mesuré.** `/portfolio/history` sert 137 séances, du 2026-03-03 au
2026-09-11, en valeur EUR absolue — de 71,29 € à 295,01 €. Ce n'est **pas** une
performance : son propre payload le dit, « elle monte quand on verse et descend
quand on retire ». Rebasée base 100 à côté de titres et d'un indice, elle
afficherait **+314 %**, et serait lue comme une performance de 314 %.

La comparaison portefeuille existe déjà, ailleurs, et correctement :
`/portfolio/benchmark`, flux pour flux, avec ses `caveats` — pas de frais,
distributions brutes, flux supposés identiques. Il n'y a pas à la refaire moins
bien.

Deuxième obstacle, indépendant : la courbe ne couvre pas un an. 137 séances
contre 251 pour `^GSPC`.

### 3.3 Le champ halal existe, la colonne halal n'existe pas

**Décision** : `halal_symbol` est dans la table dès maintenant. **Aucune donnée
halal n'est servie ni affichée en PR 1**, et `to_dict()` ne rend pas le champ.

**Deux motifs mesurés, qui vont dans le même sens.**

1. **`halal_status` contient 0 ligne en production** (mesuré le 2026-09-13).
   Une colonne afficherait « jamais vérifié » sur **100 % des lignes**. Le
   bruit finit par être lu comme un verdict.
2. **La clé ne correspond pas.** `halal_status` est clé par la forme
   **portefeuille** du symbole — `AIXA`, jamais `AIXA.DE`, c'est écrit dans sa
   docstring. La watchlist stocke la forme **univers**. Aucune jointure directe
   n'est possible, et en inventer une par heuristique de ticker est exactement
   ce que la doctrine interdit : AIXTRON occupe 19 lignes de l'univers.

`halal_symbol` est la seule chose qui rendrait la jointure possible un jour : la
forme sous laquelle le verdict a été, ou sera, saisi. Le champ attend d'être
remplissable ; la colonne attend qu'il le soit.

`NULL` dans ce champ ne veut dire **ni** « non halal » **ni** « inconnu » : il
veut dire qu'aucune correspondance n'a été posée. Il n'y a pas de troisième
état, et c'est la même discipline que les trois états de `halal_status`.

### 3.4 (Contrainte de chantier) `transactions` n'est ni touchée ni approchée

Aucun import, aucune jointure, aucune clé étrangère, aucune lecture — un test
le verrouille sur les deux modules.

**Le motif mesuré.** `AIXA` — une position réellement détenue — **n'existe pas
dans `universe`**, et `AIXA.DE` n'existe pas dans `transactions`. Les deux
espaces de tickers ne se rencontrent pas. Un badge « déjà détenu » serait faux
sur une des neuf lignes du portefeuille, **en silence**, et un retrait
automatique détruirait une saisie de l'utilisateur sur la foi de cette même
équivalence.

Rien n'interdit de suivre un titre qu'on détient déjà : ce sont deux listes à
deux usages. La question se rouvrira après le chantier d'identité des symboles
(`docs/phase0/identite_symbole.md`), pas avant.

---

## 4. Les six colonnes, et les règles qui décident de leur `null`

Un seul appel `history(period="1y", auto_adjust=False)` par titre les rend
toutes, plus la série dont la PR 3 aura besoin.

| colonne | servie si | `null` sinon |
|---|---|---|
| `last_close` **+ `last_close_date`** | il existe au moins une séance | aucune séance |
| `change_1d_pct` | il existe **deux** séances | une seule séance |
| `change_1mo_pct` **+ sa base** | il existe une séance à `dernière − 30 j` **ou avant** | la fenêtre ne remonte pas si loin |
| `change_1y_pct` **+ sa base** | l'amplitude de la fenêtre ≥ **350 jours** | fenêtre plus courte |
| `high_52w` / `low_52w` | même règle que l'année | fenêtre plus courte |
| `position_in_52w_pct` | même règle, **et** `haut > bas` | fenêtre courte, ou une seule séance |

### 4.1 Pourquoi deux règles et pas une

Elles ne sont pas deux façons d'écrire la même chose :

- **la base du mois est à l'intérieur de la fenêtre.** On la cherche par date,
  **vers l'arrière uniquement** — l'invariant de la PR #40, repris par
  `portfolio_history` et `portfolio_benchmark`. Si aucune séance n'existe à
  cette date ou avant, la colonne n'existe pas.
- **la base de l'année est au bord de la fenêtre**, puisque la fenêtre EST
  l'année. Aucune recherche vers l'arrière ne peut aboutir ; seule l'amplitude
  peut dire si la fenêtre est réellement longue d'un an.

Les deux comptent en **jours calendaires**, jamais en séances. Mesuré sur la
même fenêtre d'un an : 251 séances sur XNYS/XNAS, **253 sur XETR**, 255 sur
XAMS. Un « mois » de 22 séances ne recouvre pas la même durée selon la place.

### 4.2 Le seuil de 350 jours, et d'où il sort

Mesuré le 2026-09-13, `period="1y"` rend des amplitudes de :

```
fenêtres pleines      EOG, RIO, TTAN, AAPL…  364 j     STUB  359 j
                      AIXA.DE                365 j
--------------------------------------------------------------- 350
fenêtres incomplètes  AIIA 291 j   KBON 227 j   BHAV 148 j
                      FTRK  56 j   BCTXL  0 j
```

Toute valeur entre 292 et 358 sépare les deux groupes. 350 laisse deux semaines
sous le nominal — de quoi absorber une ligne cotée quelques séances après le
bord de fenêtre — tout en restant très au-dessus des 291 jours de la plus
longue fenêtre incomplète mesurée.

`coverage` est **servi dans le payload** : `span_days`, `sessions`,
`covers_one_year`, et les deux seuils appliqués. Un `null` se relit donc depuis
la réponse — 148 jours contre 350 requis — au lieu de se deviner.

### 4.3 `null` ≠ 0, dans les deux sens, et c'est testé sur du réel

| cas mesuré | valeur | ce qu'elle dit |
|---|---|---|
| **TTAN** clôture sur son plus bas de 52 semaines | `position_in_52w_pct = 0.0` | le titre est au plancher — un fait |
| **FTRK** clôture deux séances au même cours | `change_1d_pct = 0.0` | séance plate — un fait |
| **BCTXL** n'a qu'une séance | `change_1d_pct = null` | on ne sait pas |
| **SBBP** ne rend aucune séance | tout à `null` + `unavailable_reason` | la source est muette |

C'est aussi la raison pour laquelle ce chantier n'a **pas** réutilisé
`markets_enrichment`. Ce module sert des indices, dont l'historique se compte
en décennies, et il prend deux raccourcis sans conséquence là-bas :
`compute_perf_n_back` « prend le plus ancien comme base » quand l'historique
manque, et `build_enriched_quote` fait `prev = closes[-2] if len >= 2 else
last`, donc une variation de **0,0** sur une séance unique. Sur une watchlist
alimentée par une recherche libre — mesuré : **12 symboles sur 60** tirés de
l'univers ne rendent aucune séance — ces deux raccourcis produiraient des
chiffres faux sous des en-têtes justes.

### 4.4 La série : ajustée des splits, pas des dividendes

`auto_adjust=False`, la même constante que `portfolio_history` et pour la même
raison mesurée : la série ajustée des dividendes passe **sous** les prix
réellement cotés (RIO à 88,88 contre 93,37 le 2026-03-05, quand la transaction
saisie ce jour-là vaut 93,44). Une clôture est un niveau que le porteur compare
à ce que son courtier affiche ; un niveau faux se voit tout de suite.

Le prix de ce choix est **nommé** dans le payload plutôt que masqué : les
variations sont des **rendements de prix**, hors dividendes (`returns:
"price_return_excluding_dividends"`). Ce n'est pas le rendement total, et
l'écart n'est pas cosmétique — c'est celui qui vaut 1,50 point annualisé sur le
benchmark du portefeuille.

Le cache ne collisionne pas : `auto_adjust=False` place la série sous
`yfinance:history_1y_1d_raw:{SYMBOLE}`, distinct de la série ajustée.

---

## 4.5 Ce que l'endpoint coûte réellement — mesuré, pas estimé

Mesuré le 2026-09-13 sur la vraie route, un Postgres jetable, le vrai
`YFinanceService`, lignes `universe` réelles, et les 25 titres du chiffrage de
Phase 0 :

| titres | cache | temps | poids du payload |
|---:|---|---:|---:|
| 10 | **froid** (aucun) | **0,59 s** | 8,2 Ko |
| 10 | chaud | **0,04 s** | 8,2 Ko |
| 25 | **froid** (aucun) | **0,60 s** | 19,8 Ko |
| 25 | chaud | **0,05 s** | 19,8 Ko |

Les 25 lignes sont toutes cotées et toutes couvrent l'année — aucune n'est
dégradée dans cette mesure. Le temps ne monte pas entre 10 et 25 parce que la
fan-out est bornée à 8 en vol : la seconde vague recouvre la première.

**À chaud, c'est 12 fois plus rapide.** En production Redis tient ce rôle avec
le TTL `ohlcv_daily`, donc 24 h : un rechargement de page dans la journée ne
paie aucun appel réseau. C'est aussi la raison pour laquelle `last_close` est
une clôture et non un prix — cf. §3.1.

---

## 5. Ce qui est renvoyé aux PR suivantes

### Livré depuis — le secteur

`sector` est servi **par ligne** depuis `feat/sector-exposure`, tiré de la
ligne d'univers déjà chargée, pour **zéro requête et zéro appel de plus**.
La watchlist n'en sert AUCUN agrégat : elle porte une **composition** — des
comptes de titres — quand `/portfolio/summary` porte une **exposition**
pondérée par la valeur. Les décisions, la part « inconnu » et ce que le front
doit implémenter sont dans `docs/sector-exposure.md`.

### PR 2 — les colonnes payantes

| colonne | coût mesuré à 25 titres | TTL |
|---|---|---|
| PER (`trailingPE`) | **1,30 s**, un appel `.info` par titre | `quote`, 60 s |
| Rendement du dividende | **0 de plus** — même blob que le PER | `quote`, 60 s |
| Volatilité GARCH | **~2,1 s à froid** pour 10 titres, fit de ~25 ms | `risk`, 7 j, clé portant `as_of` |

Trois précisions qui appartiennent à cette PR-là :

- le même appel `.info` rend la **devise**, ce qui lèvera la limite du §3.1 ;
- la volatilité rend `null` quand l'historique est trop court — mesuré, `TTAN`
  a 437 séances sur 5 ans contre 1 000 requises. `null`, jamais 0 ;
- ces colonnes doivent être chargées **après** le tableau, pas avec lui. La
  PR 1 reste rapide, celles-ci arrivent en différé.

### PR 3 — la courbe comparative, redéfinie

`GET /api/v1/portfolio/watchlist/series` : séries **base 100**, calendrier
**UNION** avec report borné et signalé, payload **dense** — `dates` une fois,
puis un tableau aligné par série, mesuré **52,1 Ko contre 144,2 Ko** pour la
forme naïve à 25 séries.

Quatre choses déjà tranchées par la Phase 0 :

- **plafond de 10 séries** + l'indice. Le payload tient à 25, la lecture non ;
- **`^GSPC` existe** dans `YAHOO_INDICES` (251 séances, 115 ms) mais **aucun
  endpoint ne sert une série longue d'indice** — c'est cela qu'il faut écrire ;
- **UNION, pas INTERSECTION** : mesuré sur 26 séries d'un an, l'intersection
  perd **4,7 %** des séances, à comparer aux 4,9 % déjà mesurés par
  `portfolio_history` sur son propre portefeuille. Même phénomène, même règle ;
- **le rebasage est LOCAL**, en devise de cotation, et doit être **nommé dans
  le payload**. Convertir ajouterait la performance de l'EUR/USD à celle du
  titre — exactement le raisonnement qui a fait retirer la conversion de
  `/ticker/{s}/volatility`. La règle de change vers l'arrière ne s'applique
  donc pas ici ; elle redeviendra nécessaire le jour où une conversion sera
  voulue.

### PR 4 — le calendrier des publications — **ABANDONNÉE le 2026-09-14**

La décision, son motif et **ses conditions de réouverture** :
`docs/watchlist-bilan.md`. Ce qui suit est ce que la PR 1 en disait, conservé
parce que c'est le raisonnement qui a mené à l'abandon.

**3,75 s pour 25 titres, pour une seule colonne** — 8,5× le panier des six
colonnes de la PR 1. En production le chemin n'est pas celui mesuré : Finnhub
est **explicitement sauté pour un ticker non US**, et la couverture retombe sur
FMP. TTL 1 h pour une date qui bouge quelques fois par an.

Recommandation inchangée : **un panneau séparé, pas une colonne**, et seulement
si l'usage réel de la watchlist le réclame.

### Non planifié, et à rouvrir seulement après un autre chantier

- **Le lien watchlist ↔ positions** (retrait automatique ou marquage). Bloqué
  par l'identité des symboles, cf. §3.4.
- **Un outil MCP de lecture.** Il viendra avec la PR qui aura une colonne de
  plus à montrer. Aucun outil MCP d'écriture, jamais : un agent ne décide pas
  de ce que l'utilisateur suit — même règle que `PUT /portfolio/dca/target`.
- **Le front.** `PortfolioPage.jsx` n'a **pas** de système d'onglets : c'est une
  page de sections empilées. « Onglet » se lira donc « section », ou il faut
  poser le système d'onglets — un chantier front à part, qui ne doit pas se
  glisser ici.

---

## 6. Où sont les tests

| fichier | ce qu'il couvre | base requise |
|---|---|---|
| `tests/test_watchlist.py` | les six colonnes, les deux règles de couverture, `null` ≠ 0 dans les deux sens, le contrat de chargement, TTL et clé de cache | aucune |
| `tests/test_watchlist_endpoints.py` | ajout, doublon refusé, retrait, retrait d'un absent, liste vide, les six colonnes servies par la route, la ligne muette | **`TEST_DATABASE_URL`** (Postgres jetable) |
| `tests/test_sector_exposure.py` | le champ `sector`, la composition à 12,5 % d'inconnu, et la preuve par comptage que le champ ne coûte ni requête ni appel | aucune |

Les fixtures sont **réelles** et extraites par
`python -m scripts.extract_watchlist_fixtures`. Aucune série n'a été tronquée à
la main : les cas de bord sont des titres qui existent, trouvés en balayant
60 tirages au hasard de `universe`.

| symbole | séances | amplitude | ce qu'il exerce |
|---|---:|---:|---|
| `EOG` | 251 | 364 j | la fenêtre pleine |
| `AIXA.DE` | 253 | 365 j | une place non US |
| `TTAN` | 251 | 364 j | `position_in_52w_pct == 0.0` mesuré |
| `BHAV` | 103 | 148 j | fenêtre courte |
| `FTRK` | 40 | 56 j | `change_1d_pct == 0.0` mesuré |
| `BCTXL` | 1 | 0 j | une séance, variation du jour à `null` |
