# D262 — une capitalisation de CLASSE comparée à des capitalisations d'ÉMETTEUR

Mesuré le 2026-12-25 **sur la production** (`screener`, `mic="BVMF"`,
`country="Brazil"`, `sort="market_cap_usd"`, 50 lignes).

## La mesure

**8 racines sur 41 portent DEUX classes cotées, chacune avec sa propre
capitalisation `computed`** :

| racine | classe servie | l'autre classe | **émetteur** | part de la plus grosse |
|---|---:|---:|---:|---:|
| PETR | 61,03 Md $ | 39,55 Md $ | **100,58 Md $** | 61 % |
| ITUB | 43,92 | 37,54 | **81,46** | 54 % |
| BPAC | 24,82 | 13,91 | **38,73** | 64 % |
| ITSA | 16,69 | 8,97 | **25,66** | 65 % |
| BBDC | 14,06 | 12,97 | **27,03** | 52 % |
| SANB | 9,18 | 8,63 | **17,80** | 52 % |
| GGBR | 5,52 | 2,67 | **8,19** | 67 % |
| CMIG | 3,66 | 2,89 | **6,56** | 56 % |

**Petrobras est servie à 61,0 Md $ quand l'émetteur pèse 100,6 Md $** : amputée
de **39 %**. Itaú de 46 %. Aucune ligne ne descend sous 52 % ni ne dépasse 67 %
— l'erreur est donc systématique, du tiers à la moitié.

## Pourquoi les deux voies divergent, et pourquoi chacune a raison chez elle

- **La voie B3** (`scripts/refresh_b3_market_cap.py:459,549`) écrit la
  capitalisation d'**une classe**, parce que `b3_market_cap.shares_for_class`
  refuse délibérément `totalNumberShares` : l'appliquer à une ligne PN
  doublerait son chiffre (PETR4, 12,89 Md contre 5,45 Md d'actions, ×2,37).
- **La voie US** (`app/services/discovery_metrics.py`) écrit celle de
  l'**émetteur**, et son propre commentaire le dit : `GOOG` et `GOOGL`
  « reçoivent tous deux le nombre TOTAL d'actions », d'où le refus
  `secondary_ticker_of_the_same_cik` qui n'en laisse servir qu'un.

Une colonne unique portait donc deux grandeurs, et **rien ne disait laquelle**.
Le screener trie et filtre dessus (`screener.py:236,570`) et
`peer_selection.select_peers` en fait une distance, un ratio et une bande
(`:219-231`, facteur 10) : un émetteur à deux classes entre dans la mauvaise
bande sans qu'un seul champ ne le signale.

## Ce que ce lot LIVRE

`app/services/market_cap_basis.py` — un module pur qui **nomme la grandeur** :
`market_cap_basis` est servi sur chaque ligne du screener, `issuer` ou
`share_class`, **dérivé de `shares_basis`**. Donc :

- **aucune colonne de plus**, aucun aller-retour de plus, aucune migration ;
- une base d'actions inconnue sort `unknown_share_basis` et **jamais `issuer`
  par défaut** — le défaut par défaut serait exactement la lecture fausse ;
- sans capitalisation servie, `no_capitalisation` : nommer la grandeur d'un
  chiffre absent promettrait un chiffre ;
- `comparable_entre_elles` dit d'une liste si son classement a un sens — **une
  seule ligne de classe suffit à répondre non**, parce que le tri est global.

La table des grandeurs est **relue dans les deux modules d'ingestion**, jamais
recopiée : une sixième base ajoutée là-bas fait tomber le test ici.

## Ce que ce lot NE FAIT PAS, et pourquoi

**Le tri, le filtre et la bande de pairs continuent de lire `market_cap`.**
Servir la capitalisation de l'émetteur demande une colonne de plus sur
`discovery_metrics`, donc un `ALTER TABLE` sur une table **peuplée**. Ce n'est
pas un oubli : `scripts/refresh_b3_market_cap.py` porte la règle mot pour mot,

> « un `ALTER TABLE` sur une table peuplée est une décision du product owner et
> pas un effet de bord d'un script » (`docs/no-nominal-ddl.md`)

et le script s'y tient déjà — il **refuse d'écrire** et rend le DDL exact quand
ses trois colonnes manquent. La moitié lisible est livrée ; la moitié qui
corrige le classement **attend le go de Daoudi**, et un test fige ce fait pour
que personne ne le croie fait.

### Et une difficulté réelle, mesurée, à ne pas sous-estimer le jour du go

La somme des classes **n'est pas toujours calculable**. Mesuré sur
`EQPA3/EQPA5/EQPA6` : seule `EQPA3` porte une capitalisation, les deux
préférentielles sortant en `preferred_share_count_shared_between_classes` —
`numberPreferredShares` est le total des deux et n'est attribuable à aucune. Une
capitalisation d'émetteur devra donc sortir **`null` avec sa raison** dès qu'une
classe cotée de la racine n'a pas de chiffre, jamais une somme partielle
présentée comme un total. C'est le même refus que celui qui a produit le défaut :
un refus qui laisse derrière lui le chiffre qu'il refuse n'est pas un refus.

## D262-a (2026-12-29, go de Daoudi du 2026-12-27) : la somme, calculée et comptée

Découpée comme D285 : une colonne mappée sur `DiscoveryMetrics` avant
l'`ALTER` de production ferait sortir chaque lecture du screener et des pairs
en « column does not exist ». D262-a livre donc ce qui ne touche pas la table :

- **`b3_market_cap.issuer_market_caps`** — la somme des classes cotées d'une
  racine, le **même** montant sur chaque ligne (la taille de l'émetteur, qui ne
  se somme pas d'une ligne à l'autre). Sur le relevé du 2026-12-25,
  PETR3 + PETR4 = **100,58 Md $**. Trois refus nommés, jamais une somme
  partielle : une classe sans chiffre (`share_class_without_market_cap` — EQPA),
  une catégorie que B3 déclare sans ligne vivante
  (`declared_share_category_not_listed` — aucun cours emprunté à l'autre
  classe), deux clôtures de séances différentes
  (`share_classes_priced_on_different_sessions` — même règle que les deux
  jambes d'un taux croisé).
- **`refresh_b3_market_cap`** compte à chaque passe ce qu'il écrirait
  (`capitalisation_emetteur` dans la ligne `COMPTEURS`), sans l'écrire : l'upsert
  nomme chaque clé des lignes, et une clé non mappée l'y ferait échouer.
- **`scripts/discovery_metrics_issuer_ddl.py`** — `issuer_market_cap DOUBLE
  PRECISION` (le type de `market_cap`, auquel la somme se compare) et
  `issuer_market_cap_status VARCHAR`, `IF NOT EXISTS`, sortie 0 / 2 / 3.

**Pas mesuré, et ce que le DDL permettra de mesurer** : combien des 41 racines
du relevé (et des autres) sortiront `computed`. La règle « même séance » peut
retirer des racines peu liquides ; la passe `--dry-run` le dit avant toute
écriture, et D262-b le relira dans ses compteurs.

## Vérifications

- `tests/test_d262_capitalisation_b3.py` — **18 tests**, dont le relevé des
  8 racines figé au dollar près et le fait que le tri n'est PAS corrigé.
- Cassé exprès : ranger une base inconnue en `issuer` par défaut → le test de ce
  point tombe ; remis, les 18 passent.
- `tests/test_screener_discovery.py` → **67 passed** (un test qui épinglait la
  sortie exacte de `_with_ff48` a été mis à jour avec la clé neuve).
- Fins de ligne vérifiées en octets sur chaque fichier touché.
