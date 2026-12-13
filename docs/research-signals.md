# Catalogue des signaux de la littérature — décision (Parallèle P18)

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.** Mesures : `docs/phase0/parallele-signaux-litterature.md`.

## Ce qui est servi

`app/services/research_signals.py`, derrière deux routes
(`app/routes/research.py`), sous un préfixe propre `/api/v1/research` :

| Route | Contenu |
| --- | --- |
| `GET /research/signals` | les 331 signaux, filtrables, forme compacte |
| `GET /research/signals/{acronym}` | la fiche d'un signal, textes longs compris |

Deux outils MCP : `research_signals` et `research_signal`.

**Chaque entrée est un ARTICLE** — auteurs, année, revue, période d'échantillon
— et le rendement long-short et le t-stat **que cet article annonce**.

## Les cinq décisions, et ce que chacune empêche

### 1. La preuve est datée de sa PUBLICATION, et c'est dit dans le payload

Articles **1973-2016**, échantillons clos en **2014** au plus tard. Le champ
`meaning` vaut `published_in_sample_evidence_at_publication_date_not_a_forecast`
dans chaque réponse.

**Sans ce champ**, une colonne `T-Stat` à côté d'une colonne `Return` se lit
exactement comme un tableau de performance courante. Rien dans le fichier source
ne distingue les deux.

### 2. Aucun verdict — le vocabulaire des auteurs est relayé, jamais traduit

Les codes du catalogue sont servis tels quels. **Jamais « ça marche », jamais
« signal confirmé ».** Même arbitrage que les scores de `/quality`, où Altman et
Beneish sont servis avec leurs seuils publiés et sans le mot qui jugerait. Un
test vérifie l'absence de ce vocabulaire dans les descriptions MCP.

**Deux champs, deux questions** (D152) :

| champ servi | colonne du jeu | question | codes |
| --- | --- | --- | --- |
| `replication_in_op` | `Predictability in OP` | quelle preuve dans l'article **d'origine** ? | `1_clear`, `2_likely`, `4_not`, `indirect`, `9_drop` |
| `replication_quality` | `Signal Rep Quality` | la **reproduction** par les auteurs du catalogue est-elle fidèle ? | `1_good`, `2_fair`, `3_distant`, `4_lack_data`, `9_drop` |

Le sens de `4_not` est celui que le générateur de documentation des auteurs
écrit lui-même (`OpenSourceAP/CrossSection`,
`Shipping/Code/generate_signaldoc_browser.py`, lu le 2026-12-12) : « Not
Significant (Placebo) ». Mesuré le même jour sur les 331 lignes : les **14**
`4_not` sont des placebos, et **12** ont une reproduction `1_good`, 2 `2_fair`.
Les lire « non répliqués » disait l'inverse. Le nom `replication_in_op` est
trompeur mais reste : le front le lit et le filtre porte dessus.

### 3. Les placebos et les écartés sont SERVIS

**212 prédicteurs, 114 placebos, 5 écartés** — dont 14 placebos en `4_not`.

Ne garder que les signaux « qui marchent » reproduirait le biais de publication
que ce jeu existe pour documenter. C'est l'usage principal du catalogue : voir
qu'un « facteur » vendu quelque part était un placebo dans la littérature.

### 4. Le seuil de 3 est une coordonnée CITÉE

**133 des 208 t-stats publiés dépassent 3,00**, contre 183 qui dépassent 1,96 :
**75 résultats publiés sous la barre** que Harvey, Liu et Zhu (2016) proposaient
contre les tests multiples. `t_stat_at_least_3` est de l'arithmétique sur ce
seuil, et l'article est nommé dans `multiple_testing_note` — sans quoi le
booléen passerait pour un jugement maison.

### 5. `null` n'est jamais `0`, et les deux absences sont indépendantes

**139 entrées portent les deux chiffres, 69 un t-stat sans rendement, 20 un
rendement sans t-stat.** `t_stat_at_least_3` vaut `null` et jamais `false` quand
il n'y a pas de t-stat ; `min_t_stat` **exclut** ces entrées, comme un filtre
financier du screener.

## La licence : CC BY-4.0, et l'attribution est servie

**Mesuré : `license: cc-by-4.0` sur la fiche du jeu.** La Phase 0 de P18 avait
lu le **GPL-2.0 du dépôt de code** et en avait déduit une contrainte sur les
données — le code et les données ne portent pas la même licence.

CC BY-4.0 exige l'attribution. Elle part donc dans **chaque réponse**
(`license`, `attribution`, `source_page`), jamais reléguée dans un fichier de
documentation que personne ne sert.

**La leçon généralise** : la licence se lit là où vit ce qu'on prend. Mesuré
le même jour sur TimescaleDB, dont la licence dépend du **répertoire**.

## À la demande + cache, pas d'ingestion

Un appel, **183 100 octets**, jeu republié une fois l'an. Même arbitrage que
`short_interest` : une table coûterait une migration, un script et un cron pour
supprimer une requête de 183 Ko. TTL **7 jours**, et
`dataset_last_modified` est servi pour que l'âge reste visible.

Budget de débit **propre** (`HUGGINGFACE_LIMITER`, 2 req/s, rafale 4) : aucune
limite n'est documentée par l'hôte, même prudence que `BUNDESBANK_LIMITER`, et
jamais le limiteur d'un régulateur.

## Pas de gate de couverture US

Le catalogue est de la littérature : **il n'a aucun symbole**, donc rien à
vérifier. C'est la première famille du dépôt dans ce cas, et c'est pourquoi elle
vit sous son propre préfixe plutôt que sous `/ticker`.

## Ce qui reste ouvert

Le jeu porte **61 autres fichiers** : les signaux par titre et les portefeuilles
long-short, en parquet, de plusieurs centaines de méga-octets. Les servir
demanderait `pyarrow`, une ingestion et une table — chantier séparé, et il
faudrait d'abord mesurer ce qu'on en ferait sans tomber dans le backtesting que
l'Arborescence écarte.

Les deux autres sources de P18 ne sont pas livrées ici :

- **Global Factor Data** — **CC BY-NC 4.0** : attribution *et* usage non
  commercial. La condition se servirait avec la donnée, comme ici.
- **Damodaran (NYU Stern)** — **aucune condition d'utilisation publiée**, ni
  licence ni copyright trouvable sur le site (mesuré le 11/12/2026). C'est le
  précédent de la bibliothèque Bodleian (feuille R62, back #384, arbitrage
  #385) : citable avec sa source, **jamais présentable comme licencié**. À
  arbitrer avant de livrer, pas pendant.
