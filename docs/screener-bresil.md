# Le screener lit la CVM, et chaque ligne dit d'où vient son ratio — décision

> `CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
> la décision.** Les mesures qui la fondent vivent dans
> `docs/phase0/screener-bresil.md` ; la règle exécutable dans
> `app/routes/screener.py`.

**Date** : 2026-09-19. **Branche** : `feat/screener-bresil`.
**Périmètre** : `app/routes/screener.py`, `app/models/universe.py`, la
description de l'outil MCP `screener` et de `screener_options`, et les tests.
**Aucune écriture en base, aucun DDL, aucune ingestion touchée.**

---

## 1. La question, et la réponse

La PR #134 a peuplé `cvm_financial_metrics` — 512 lignes, 344 émetteurs
brésiliens, profondeur médiane de 17 exercices depuis 2009, **425 lignes portant
un `revenue_cagr_5y`**, c'est-à-dire la borne que `screener-hors-us.md` déclare
impossible par le chemin Yahoo. Elle était peuplée, surveillée par un cron
(`cron-cvm`, `0 3 1 6,12 *`) et suivie dans `/health`. **Aucune route ne la
lisait.** Son propre document de décision le nommait comme point ouvert n° 1.

**Réponse : `country=Brazil` plus une borne financière cesse de rendre zéro.**

| requête | avant | après |
|---|---:|---:|
| `country=Brazil&mic=all&min_roe=15` | 10 | **121** |
| `country=all&mic=BVMF&min_roe=15` | **0** | **112** |
| défaut US + `min_roe=15` | 767 | **767** (inchangé) |
| `country=Japan&mic=all&min_roe=15` | 9 | **9** (inchangé) |
| `country=all&mic=all&min_roe=15` | 1 064 | **1 176** |

Les 10 lignes que `country=Brazil` rendait déjà sont des sociétés de siège
brésilien **cotées à New York** : c'est ce qui rendait le zéro de `mic=BVMF` si
facile à mal lire.

---

## 2. Ce qui change, en une page

| | avant | après |
|---|---|---|
| tables jointes | `universe` + `financial_metrics` + `discovery_metrics` | **+ `cvm_financial_metrics`**, LEFT, `select_from` explicite |
| les 11 bornes de ratio | colonne SEC | **les deux tables**, priorité de LIGNE |
| provenance du ratio | rien | **`metrics_source`** par ligne (`sec_xbrl` / `cvm_dfp` / `null`) |
| `rows_without_metrics_in_scope` | absence dans 2 tables | **dans les 3** — `country=Brazil` : 1 202 → **880** |
| `financial_filters.universe` | `sec_xbrl_filers_us` | **`sec_xbrl_filers_us_and_cvm_dfp_filers_br`** (valeur changée) |
| `financial_filters.universes` | — | **nouveau**, la liste des deux codes |
| `financial_filters.note` | ~6 900 émetteurs US | réécrite : deux sources, et **ce que le Brésil ne peut pas promettre** |
| dates d'instantané | 2 pour les métriques | **4**, dans la MÊME requête |
| `/options` → `metrics` | bornes SEC | **union des deux tables** + `count_by_source` |
| version de clé de cache | — | **aucune à bumper**, et c'est vérifié (§7) |
| code HTTP | 200 | **200**, dans tous les cas |

---

## 3. LA DÉCISION STRUCTURANTE — une ligne sert UNE source, et elle le dit

C'est l'arbitrage qui commande tous les autres.

Un `roe` SEC et un `roe` CVM portent le même nom et ne reposent pas sur les mêmes
conventions. `docs/cvm-bresil.md` §5.1 le mesure : la CVM ne publie **aucune**
ligne « total du passif », son `sga` est **scindé** en commercial et
administratif, son `goodwill` manque chez les banques (63,5 % de couverture
seulement). Les fondre serait servir un chiffre faux sous un nom juste — et un
chiffre faux plausible ne se remarque pas.

### 3.1 La règle : priorité de LIGNE, jamais de valeur

```python
def served(sec_column, cvm_column):
    return case((FinancialMetrics.symbol.is_not(None), sec_column), else_=cvm_column)
```

Le discriminant est la **présence de l'enregistrement SEC**, pas la valeur du
ratio. Conséquence assumée : **une ligne SEC dont le `roe` est `null` sert
`null`**, et non le `roe` brésilien qu'elle pourrait avoir.

**Pourquoi pas un `coalesce` par colonne**, qui serait plus court et donnerait une
meilleure couverture : il servirait, sur une ligne présente des deux côtés, un
`roe` brésilien à côté d'un `current_ratio` américain — deux référentiels dans
une seule ligne, sous une seule étiquette de provenance. C'est la fusion muette
que le dépôt refuse. Les deux dates d'exercice suivent la même règle : dater un
ratio brésilien avec la clôture d'un exercice SEC serait la moitié la plus
discrète du mélange.

### 3.2 La provenance est SERVIE, jamais déduite

`metrics_source` vaut `sec_xbrl`, `cvm_dfp`, ou `null` quand la ligne n'a aucun
ratio. Sans ce champ, **rien** dans la réponse ne dirait quel référentiel a
produit un `roe` de 21,3 % : un suffixe `.SA` est une place de **cotation**, pas
une source comptable, et `VALE` (New York) et `VALE3.SA` (São Paulo) sont le même
émetteur servi par deux référentiels.

Mesuré, par périmètre :

| périmètre | `sec_xbrl` | `cvm_dfp` | `null` |
|---|---:|---:|---:|
| `country=Brazil&mic=all` | 31 | **322** | 880 |
| `country=all&mic=BVMF` | 0 | **324** | 1 070 |
| défaut US | 5 277 | 0 | 2 040 |

`/peers` ne sert ni ratio ni `metrics_source` : la provenance y est absente **avec
ce qu'elle qualifie**, pas à sa place.

### 3.3 LE RECOUVREMENT EST NUL, ET C'EST PROUVÉ

Quatre requêtes indépendantes, en production le 2026-09-19 : **zéro** ligne porte
à la fois un enregistrement `financial_metrics` et un `cvm_financial_metrics`.
Zéro aussi entre `discovery_metrics` et `cvm_financial_metrics`.

La cause est structurelle : `financial_metrics.cik` est `NOT NULL`, donc ses
lignes sont des déposants SEC portant un ticker américain ; la CVM est indexée par
symbole B3, toujours suffixé `.SA`. Les deux espaces ne se croiseront qu'au jour
où une société brésilienne déposera un 20-F **sous son symbole `.SA`**.

**Ce zéro ne dispense pas de la règle, il en change le coût** : elle n'arbitre
rien aujourd'hui, donc elle est gratuite, donc il n'y a aucune raison de ne pas
l'écrire. Un test la verrouille sur une ligne qui n'existe pas en production —
`DUAL3.SA`, présente des deux côtés — parce que c'est le seul moment où on peut
encore l'écrire sans devoir arbitrer une vraie donnée.

---

## 4. LA JOINTURE — trois LEFT JOIN, un `select_from`, et le coût mesuré

`LEFT JOIN` et jamais `INNER` : sans borne financière, la présence de la troisième
table ne retire aucune ligne de l'univers. `select_from(Universe)` explicite :
avec trois tables jointes, laisser SQLAlchemy inférer le FROM depuis les colonnes
ne produit plus un produit cartésien mais **trois**, signalés en simple
`SAWarning`, sans qu'aucune requête n'échoue. C'est arrivé dans ce dépôt.

### 4.1 Le coût, mesuré et non supposé

Travail serveur d'une réponse complète (comptage + items, `EXPLAIN ANALYZE`) :

| périmètre | avant | après | écart |
|---|---:|---:|---:|
| défaut US | 16,12 ms | 22,84 ms | +6,72 ms (×1,42) |
| `country=Japan` | 10,65 ms | 12,69 ms | +2,04 ms (×1,19) |
| `country=all&mic=all` | 51,69 ms | 80,79 ms | +29,10 ms (**×1,56**) |
| `q=bank` | 122,43 ms | 165,68 ms | +43,25 ms (×1,35) |
| `country=Brazil` | 3,87 ms | 5,30 ms | +1,43 ms (×1,37) |
| `mic=BVMF` | 3,55 ms | 5,23 ms | +1,68 ms (×1,47) |

Par la route, en HTTP complet, écart des couples **appariés** (avant et après pris
dans la même seconde) :

| requête | avant | après | écart apparié |
|---|---:|---:|---:|
| défaut US + `min_roe=15` | 276,6 ms | 283,8 ms | **+4,5 ms** |
| `country=all&mic=all` + `min_roe=15` | 297,0 ms | 323,0 ms | +24,3 ms |
| `q=bank` + `min_roe=15` | 376,2 ms | 424,8 ms | **+56,3 ms** (×1,15) |
| `country=Brazil` + `min_roe=15` | 247,8 ms | 259,3 ms | +12,0 ms |
| **témoin sans borne** | 273,9 ms | 281,6 ms | **−3,7 ms** |

Le témoin donne le plancher de bruit. **Pire cas +15 %**, du même ordre que les
+3 à +51 ms que la PR #132 a mesurés pour son propre comptage. Loin du doublement.

### 4.2 Deux leçons de méthode, chacune payée une fois

**L'entrelacement n'est pas une précaution de style.** Première version de la
mesure, en séries séparées, le témoin **sans borne** bougeait de **+29,5 ms** —
plus que la moitié des périmètres mesurés. La dérive de la liaison vers Railway
est du même ordre que l'effet cherché ; une mesure incapable de distinguer son
signal de son bruit n'est pas une mesure.

**Et c'est l'entrelacement qui a révélé un aller-retour de trop.** La première
version lisait les deux dates d'instantané de la CVM dans une **seconde**
requête. Un aller-retour vers Railway EU West vaut ~21 ms depuis ce poste, soit
**plus que le travail serveur de la troisième jointure sur la plupart des
périmètres**, et il était payé sur chaque réponse, borne active ou non. Les
quatre dates tiennent en une requête par sous-requêtes scalaires ; le témoin est
passé de +29,5 à **−3,7 ms**. C'est la leçon de la PR #132 appliquée au même
endroit : une requête, un aller-retour.

### 4.3 La borne s'écrit en `OR`, et la mesure l'a décidé

La forme évidente compare l'expression **servie**, donc un `CASE`. Elle a pour
elle une seule définition pour filtrer, trier et servir — ce que le dépôt exige
déjà de `DEBT_TO_MARKET_CAP`. Elle est aussi **non indexable**, et la forme `OR`
gardée est de 13 à 39 % moins chère (défaut US 10,74 contre 14,60 ms ; Japon 5,65
contre 9,26), **sauf** sur la recherche libre où les deux se valent, le parcours
séquentiel de `universe.name` dominant tout.

**Aucune des deux ne rend son index à la requête d'items** : dès qu'une borne peut
être satisfaite par l'une **ou** l'autre table, le planificateur cesse de partir
de `financial_metrics.roe` et parcourt le périmètre. Le levier restant est celui
que `docs/screener-couverture-et-places.md` §5 nomme déjà — un index trigram sur
`universe.name`, créé à la main — et il n'est pas tiré ici.

Le prix de la forme `OR` est d'écrire la règle de priorité **une seconde fois**,
à côté du `CASE` de `served()`. Il est payé par un test qui compare les deux
formes sur leur **table de vérité**, parce que deux écritures de la même règle
divergeraient sur le cas limite sans qu'aucun autre test ne casse.

---

## 5. `rows_without_metrics_in_scope` RESTE JUSTE — et sa limite est nommée

Le compteur de la PR #132 compte les lignes du périmètre catégoriel qui n'ont de
ligne dans **aucune** table de métriques. La troisième table en retire donc
exactement autant que la CVM en apparie :

| périmètre | avant | après | écart |
|---|---:|---:|---:|
| défaut US | 2 040 | **2 040** | 0 |
| `country=Japan&mic=all` | 5 586 | **5 586** | 0 |
| `country=all&mic=all` | 95 296 | **94 972** | −324 |
| `q=bank` | 1 566 | **1 563** | −3 |
| **`country=Brazil&mic=all`** | **1 202** | **880** | **−322** |
| **`country=all&mic=BVMF`** | **1 394** | **1 070** | **−324** |

L'écart vaut **exactement** le nombre de lignes appariées du périmètre. C'est la
propriété qui prouve que le compteur mesure toujours la même chose, et elle est
vérifiée et non relue.

**Le nombre japonais de `docs/screener-couverture-et-places.md` §2.1 survit
intact** (5 586 sur 5 617) : le Japon n'a ni ligne SEC ni ligne CVM. Le test qui
l'épingle n'a donc pas bougé ; ce qui bouge est le périmètre brésilien, qui
n'était épinglé nulle part et l'est maintenant.

### 5.1 CE QU'IL NE DIT TOUJOURS PAS

`country=all&mic=BVMF&min_piotroski=1` rend **0**, et le compteur affiche
**1 070**, pas 1 394. Les 324 lignes appariées portent leurs neuf ratios, donc
elles ne sont pas « sans aucune métrique » — mais `min_piotroski` les écarte quand
même, `discovery_metrics` étant entièrement SEC.

**La définition n'est pas changée**, et c'est délibéré : la redéfinir en « lignes
que les bornes DEMANDÉES n'ont pu mesurer » en ferait un second total, qui
bougerait avec le seuil, et la PR #132 a explicitement verrouillé par test qu'il
ne bouge pas avec le seuil. La limite est donc portée par la **note servie** et par
la description de l'outil MCP, pas corrigée en silence.

---

## 6. CE QU'UN SCREENER BRÉSIL NE PEUT PAS PROMETTRE

C'est la moitié de la livraison. `docs/cvm-bresil.md` §8 point 2 l'annonce :
« une promesse à nommer avec précision, sinon le zéro japonais reviendra sous une
autre forme ».

**Ce qui répond** : les neuf colonnes de ratio, donc les onze bornes `min_roe`,
`max_roe`, `min_roa`, `min_net_margin`, `min_operating_margin`,
`max_lt_debt_to_equity`, `min_current_ratio`, `max_current_ratio`,
`min_revenue_cagr_3y`, `min_revenue_cagr_5y` et `min_net_income_cagr_3y`.

**Ce qui ne répondra pas, et pourquoi :**

| borne | raison mesurée |
|---|---|
| `min_market_cap`, `max_market_cap` | **aucune capitalisation brésilienne n'est calculée.** Le nombre d'actions publié par la CVM est le seul des dix-neuf CSV sans colonne d'échelle, et **183 émetteurs sur 611 le déclarent en milliers**, sans rien qui les distingue (`docs/phase0/cvm-bresil.md` §5). Vale y figure à 4 268 720 pour 4,27 milliards d'actions |
| `min_dividend_yield`, `max_dividend_yield` | `discovery_metrics`, SEC et cours yfinance |
| `max_debt_to_market_cap` | dépend de la capitalisation ci-dessus |
| `min_piotroski`, `min_altman_z2`, `min_roic`, `max_roic` | scores pré-calculés depuis les companyfacts SEC |
| `min_insider_buyers`, `min_insider_buy_value` | jeux Form 4 de la SEC |
| **M-score de Beneish** | la CVM **sépare** `3.04.01` (commercial) et `3.04.02` (administratif) : `sga` n'est pas publié, et l'additionner reconstruirait un poste us-gaap. Ce n'est pas un chantier à venir, c'est une impossibilité de source |

Ces onze bornes écartent une ligne brésilienne exactement comme elles écartaient
déjà une ligne japonaise, et la note servie les nomme **une par une** plutôt que
de laisser l'appelant les découvrir sur un total nul. Un test le vérifie sur la
note et sur la réponse.

**`discovery_metrics.market_cap` n'est pas touché** : c'est un `Float` sans devise
dont la clé de tri s'appelle `market_cap_usd`, et y écrire des réaux serait un
chiffre faux sous un nom qui promet des dollars. `docs/cvm-bresil.md` §5.3 le
nomme comme point ouvert ; **il le reste**.

---

## 7. AUCUNE VERSION DE CLÉ DE CACHE N'EST BUMPÉE, et c'est vérifié

`/screener` est servi à 100 % depuis Postgres : aucun de ses payloads n'est caché,
le module ne porte aucune `*_SHAPE_VERSION`, et `grep -rn "CACHE\|SHAPE_VERSION"`
sur `app/routes/screener.py` et `app/models/universe.py` ne rend rien. La règle du
dépôt est de bumper les payloads dont le contenu change **et seulement ceux-là** ;
inventer une constante ici prétendrait protéger un cache qui n'existe pas.

C'est le même constat que la PR #132, revérifié plutôt que recopié.

---

## 8. LE FRONT — additif, sauf un code dont la valeur change

`C:\Users\daoud\dev\finterminal-front`, **lecture seule**. Fichiers concernés :

| fichier | ce qu'il lit | effet |
|---|---|---|
| `src/utils/nonUsCoverage.js` (`financialFiltersView`) | `financial_filters.applied`, `.universe`, `.note` | **additif** : `universes` est ignoré, `note` est rendue verbatim donc l'utilisateur voit la vérité tout de suite |
| `src/components/coverage/labels.js` (`SCREENER_UNIVERSES`) | la valeur de `.universe` | **à mettre à jour** : le nouveau code n'y a pas de libellé, donc le front affichera `sec_xbrl_filers_us_and_cvm_dfp_filers_br` tel quel |
| `src/components/screener/FinancialUniverseNotice.jsx` | affiche le libellé, et une phrase **en dur** | **à mettre à jour** : sur un total nul, il dit « l'univers de cette borne ne contient que des déposants SEC », ce qui devient faux |
| `src/components/screener/metricLabels.js`, `discoveryLabels.js` | `financial_filters.applied` | inchangé |
| `src/pages/ScreenerPage.jsx`, `src/components/screener/ScreenerFooter.jsx` | `metrics_snapshot_date` | **additif** : `cvm_snapshot_date` et `cvm_source_snapshot` sont ignorés jusqu'à ce qu'il les affiche |
| la liste de résultats | les neuf ratios | **additif** : `metrics_source` est ignoré jusqu'à ce qu'il l'affiche |

### 8.1 Pourquoi `universe` CHANGE de valeur

C'était le choix le moins mauvais, et il se lit comme un arbitrage entre deux
défauts, pas comme une amélioration.

- **Garder `sec_xbrl_filers_us`** aurait laissé le front afficher, sous « univers
  réellement couvert », le libellé « déposants XBRL à la SEC (émetteurs
  américains) » sur un screener qui couvre aussi le Brésil : **une affirmation
  fausse servie à l'utilisateur**, sans qu'il ait rien à faire pour la voir.
- **Changer la valeur** fait sortir un code machine dans l'interface tant que le
  front ne l'a pas appris : moins lisible, **jamais faux**.

C'est la règle d'`ECB_MAIN_RATE` : on corrige la donnée sous une clé stable
plutôt que d'ajouter une clé juste à côté d'une fausse. Le code composite
**contient** les deux codes élémentaires, donc un consommateur qui testait
`startswith("sec_xbrl_filers_us")` devient incomplet et pas faux ; et `universes`
porte la liste, pour qu'un front n'ait pas à découper une chaîne.

**Non vérifié sur le bundle réellement servi**, et la leçon de la clé partagée
s'applique : vérifier une bascule front, c'est lire l'artefact déployé, pas l'état
d'un dépôt.

---

## 9. `/options` — les bornes de deux tables, et le détail gardé

`/options` promet « les bornes RÉELLEMENT observées par ratio ». S'arrêter aux
bornes SEC en aurait fait une promesse fausse, et pas d'un cheveu : mesuré, le
`roa` minimal vaut **−27 816** côté SEC et **−2 114 023** côté CVM. Un curseur de
front calibré sur la première valeur ne pourrait pas atteindre des lignes que le
screener, lui, rend.

`min` et `max` sont donc l'**union** des deux tables et `count` leur somme. Mais
une somme seule effacerait ce que ce chantier passe son temps à rendre visible :
`count_by_source` garde le compte **par univers** (`roe` : 5 201 lignes SEC et 447
brésiliennes). Les sept métriques de découverte n'ont qu'une clé, et c'est
l'information — elles ne couvrent que la SEC.

**Trois requêtes d'agrégats et non une**, pour la raison que ce module documente
déjà : des colonnes de deux tables dans un même `select` sans `select_from` font
inférer un FROM sur les deux, donc un produit cartésien qui fausse chaque `min`,
`max` et `count` sous un simple `SAWarning`. Un `min()` sur un produit cartésien
reste juste par chance ; le `count()`, jamais.

---

## 10. COMPTEURS MCP — inchangés, et c'est dit

**Aucun outil n'est ajouté.** `grep -c "@server.tool()"` rend **1 + 35 + 37 =
73**, avant comme après, et les quatre fichiers de test qui épinglent le total
(`test_mcp_socle.py`, `test_mcp_ticker_tools.py`, `test_mcp_data_tools.py`,
`test_portfolio_dca.py`) n'ont pas bougé.

Ce qui a bougé, parce qu'une description est une **garantie** : celles de
`screener` et de `screener_options`. La première annonçait « ~6 900 émetteurs US »
et « les bornes FINANCIÈRES ne couvrent que les déposants SEC » — faux depuis ce
chantier. Elle nomme maintenant les deux sources, `metrics_source`, les deux
mesures qui prouvent que le zéro est levé, et les onze bornes qui restent
américaines. La seconde nomme la troisième date d'instantané et l'union des
bornes.

---

## 11. CE QUI RESTE OUVERT

1. **`universe` est le facteur limitant, pas la CVM** — mais le remède annoncé
   n'en est pas un. 180 des 512 lignes CVM n'ont **aucune** ligne d'univers.
   `docs/phase0/cvm-bresil.md` §6.4 en déduisait qu'un `refresh_universe` à jour
   porterait la couverture de 251 à ~347 émetteurs « sans une ligne de code de
   plus ». **Ce refresh a été exécuté le 2026-09-19 et ne l'a pas fait** : 17
   lignes insérées sur tout l'univers, **zéro au Brésil** (1 233 avant, 1 233
   après ; BVMF 1 394 dans les deux cas). Le `snapshot_date` au 2026-09-13 lu à
   la prise finale est la valeur POSTÉRIEURE au refresh, pas une écriture en
   retard.

   La mesure a séparé deux défauts que cette déduction confondait
   (`docs/backlog.md` entrée 3) : **60 lignes BVMF sont présentes mais cachées
   par un `delisted` faux** — `AZUL4.SA` est en base, marquée radiée, et Azul
   cote (`include_delisted=true` rend 1 454 lignes contre 1 394) — tandis que
   `AMER3`, `ALOS3`, `BHIA3` et `AURE3` sont **vraiment absentes de l'amont**
   (0 occurrence dans `SAO.csv` de FinanceDatabase, 1 455 lignes vérifiées).
   Aucun refresh ne touche ni l'un ni l'autre : le drapeau vient de la source,
   où il est faux, et les absentes n'y sont pas.

   **Le levier réel est l'API B3**, déjà mesurée par le chantier CVM (557
   émetteurs concordants, codes de négociation + CNPJ + `codeCVM` en une seule
   réponse) : elle répond aux deux moitiés. Sa fragilité est nommée en
   `docs/cvm-bresil.md` §5.3.
2. **La requête d'items ne retrouve pas son index**, et le levier est un index
   trigram sur `universe.name`, créé à la main — même réserve que
   `docs/screener-couverture-et-places.md` §5 point 3. Pire cas mesuré : `q=bank`
   à 46,64 ms de travail serveur contre 4,35 avant.
3. **Trois fichiers front à mettre à jour** (§8), dont une phrase en dur qui
   devient fausse sur un total nul.
4. **Aucune capitalisation brésilienne**, donc pas de tri par taille ni de
   fourchette de capitalisation sur B3. Se rouvrira si l'unité du nombre d'actions
   devient décidable autrement que par une heuristique d'ordre de grandeur.
5. **Les ratios brésiliens ne sont servis que par `/screener`.** `/peers` ne les
   lit pas : un pair brésilien sortirait avec ses ratios nuls. Ce n'est pas un
   oubli — `/peers` classe par capitalisation, et il n'y en a pas — mais c'est une
   asymétrie à connaître.
6. **L'ITR trimestriel de la CVM** (`.../ITR/DADOS/`), non sondé, qui donnerait
   une fraîcheur trimestrielle là où le DFP est annuel. Point ouvert n° 5 de
   `docs/cvm-bresil.md`, inchangé.
7. **La stabilité de l'API B3**, qui porte l'appariement et n'a pas de repli.
   Point ouvert n° 6 de `docs/cvm-bresil.md`, inchangé : si elle disparaît, les
   comptes resteraient lisibles mais plus attribuables à un symbole.
