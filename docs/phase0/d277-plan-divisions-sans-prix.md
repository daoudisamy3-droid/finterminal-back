# D277 — le plan des divisions se charge SANS base de prix

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25.

## Le défaut, servi en production

`relative_value._load_market` court-circuitait **tout** le bloc de marché pour un
déposant **non domestique** : faute de ratio d'ADR, aucun multiple n'est
possible, donc rien n'était chargé. Le court-circuit emportait avec lui le
**plan des divisions**, et la dilution n'a besoin d'**aucun prix** — elle
rapporte deux nombres d'actions datés de leurs dépôts, le plan servant seulement
à les remettre dans la même base.

Relevé en production sur `RIO` (`/ticker/RIO/shareholder-returns`, 3 exercices) :

| exercice | `shares.value` | `shares.previous` | `change_pct` **servi** | `change_unavailable_reason` |
|---|---:|---:|---:|---|
| 2025 | 1 638 000 000 | 1 633 400 000 | **`null`** | `split_plan_unavailable` |
| 2024 | 1 633 400 000 | 1 631 500 000 | **`null`** | `split_plan_unavailable` |
| 2023 | 1 631 500 000 | 1 629 600 000 | **`null`** | `split_plan_unavailable` |

**Les deux nombres étaient dans le MÊME payload que le `null`.** Aucune donnée ne
manquait : seul un bloc de marché volontairement non chargé, pour une raison —
le ratio d'ADR — qui ne concerne pas un rapport de deux nombres d'actions.
`market_data.status` valait `not_requested`.

Portée : **20 des 50 émetteurs du panel de référence** déposent en 20-F/40-F
(chiffre repris de la description de l'outil, mesuré au chantier qui l'a écrite).

## Le correctif

`quality.load_splits_only` charge le plan **seul**, et le bloc porte le statut
**`splits_only`**.

Trois propriétés, chacune verrouillée par un test :

1. **Le statut n'est jamais `loaded`.** Tout ce qui lit un prix teste
   `status == "loaded"` ; un statut neuf ne peut donc pas être pris pour une base
   de prix, et **aucun des sites qui refusent aujourd'hui n'a eu à changer**. Un
   défi qui met `SPLITS_ONLY_STATUS = "loaded"` fait tomber 4 tests.
2. **Un seul appel sortant.** Le double de test n'expose que `get_history` : si
   le chemin se mettait à lire la cotation ou le plan des divisions, il lèverait
   `AttributeError`. `load_prices` en fait trois, celui-ci un seul — et c'est ce
   qui rend le correctif payable sur les 20 déposants étrangers. Le contre-test
   qui ajoute un `get_quote_snapshot` fait tomber 4 tests.
3. **La raison du refus ne change pas de nom.** `reason` reste
   `foreign_private_issuer_adr_ratio_unknown`, celle que les multiples servent
   déjà.

`normalise_market` parse le plan d'un bloc `splits_only` avec le **même**
`_parse_splits`, jamais une seconde écriture de la conversion, et **ne pose
aucune clôture** : `closes` reste absent, donc tout ce qui en lit une trouve
`None` et refuse comme avant.

`RELATIVE_VALUATION_CACHE_VERSION` **v17 → v18** : sans le bump, un 20-F déjà en
cache servirait `null` pendant tout le TTL.

### Ce que le court-circuit protégeait vraiment : rien

C'est le point qui autorise de le retirer. `price_basis` refuse **deux fois**,
indépendamment :

```python
if not market or market.get("status") != "loaded":
    usable, reason = False, ... or MARKET_NOT_LOADED
elif form not in DOMESTIC_ANNUAL_FORMS:
    usable, reason = False, ADR_BASIS_UNKNOWN
```

La seconde garde porte sur la **forme du dépôt** et ne dépend pas du bloc de
marché. Le court-circuit était donc une optimisation d'appel sortant qui
dupliquait une garde déjà posée — et qui coûtait le plan. Un test prend la
seconde garde **seule** : un bloc `loaded` sur un 20-F refuse quand même, et le
**contre-contrôle** est la ligne qui compte — le même bloc avec un 10-K passe.

### Pourquoi la règle de refus D144 n'est PAS appliquée au plan

Et c'est **mesurable, pas supposé**. Les deux règles de `split_series.refusal` ne
mordent que sur une division **postérieure** à la dernière clôture de la série
(règle « plan ») ou au dernier jour échangé (règle « cotation ») : dans les deux
cas la division est plus récente que n'importe quel rapport annuel déjà déposé.
Le facteur de dilution, lui, se calcule entre **deux dates de dépôt passées**.

Vérifié plutôt qu'affirmé : un plan portant une division datée de **demain**
laisse `_split_factor(plan, "2025-02-20", "2026-02-20")` à **1 exactement**,
tandis qu'une division datée du 2025-06-01 le porte à **2**. Refuser le plan sur
cette règle coûterait la dilution de tous les déposants étrangers pour un défaut
qui ne touche que la capitalisation du jour.

Un historique **tronqué**, lui, refuse (`split_plan_truncated`) : un plan amputé
est faux sur des **années passées**, pas seulement aujourd'hui.

## Mesures

### Après correctif, sur le vrai RIO (SEC + Yahoo en direct)

```
forme : 20-F | bloc de marche : splits_only | foreign_private_issuer_adr_ratio_unknown

 exercice          actions        precedent           ajuste  facteur  variation %     raison
     2025  1,638,000,000    1,633,400,000    1,633,400,000   1.0000       0.2816       None
     2024  1,633,400,000    1,631,500,000    1,631,500,000   1.0000       0.1165       None
     2023  1,631,500,000    1,629,600,000    1,629,600,000   1.0000       0.1166       None

exercices avec une variation servie : 3 sur 3   (production aujourd'hui : 0 sur 3)
```

Le plan réel de RIO compte **une** division, le 2010-04-30 (ratio 4), donc le
facteur vaut 1 sur les trois intervalles — et c'est bien le **plan**, pas son
contenu, qui manquait.

**Les trois rendements restent refusés**, sous la même raison qu'avant :

| | valeur | `status` | `reason` |
|---|---|---|---|
| `shareholder_yield` | `null` | `missing_inputs` | — |
| `dividend_yield` | `null` | `undefined` | `foreign_private_issuer_adr_ratio_unknown` |
| `buyback_yield` | `null` | `missing_inputs` | — |
| `market_value_of_equity` | `null` | — | — |

### Non-régression sur un déposant domestique

`EOG` (10-K), bloc de marché après correctif : `status: loaded`, **9 375
clôtures**, 3 divisions, cotation présente. Le chemin domestique n'est pas
touché.

## Défis — sept, tous tombés

| défi | tests tombés |
|---|---:|
| le court-circuit revient (le défaut reposé) | 2 |
| le statut devient `loaded` (les multiples s'ouvriraient) | **4** |
| `normalise_market` ne parse plus le plan | 2 |
| la raison du refus change de nom | 1 |
| un historique tronqué sert quand même un plan | 1 |
| la version de cache revient à `v17` | 1 |
| **contre-test** : le chemin lit aussi la cotation | **4** |

## Le piège du chantier : trois tests verts pour la MAUVAISE raison

`filer_form` ne lit **aucune** clé `annual_report_form`. Elle prend la forme la
plus fréquente sur l'exercice le plus récent, tous concepts confondus, dans
`concepts[*].series[*].form`. Mon double de fondamentaux posait la forme **à
plat** : `filer_form` rendait donc `None`, et **`None` non plus n'appartient pas
à `DOMESTIC_ANNUAL_FORMS`** — le double passait pour un déposant étranger quelle
que soit la forme écrite dedans.

Trois tests étaient verts sans rien vérifier, et **seul le quatrième, celui qui
attendait un 10-K DOMESTIQUE, l'a dit**. C'est la forme la plus discrète de la
leçon du dépôt : un test dont le cas ne rencontre pas la garde ne teste rien, et
le signe qui le révèle est un **contre-contrôle** — ici, exiger que le double
distingue vraiment les deux formes. `test_le_double_de_fondamentaux_porte_VRAIMENT_la_forme`
existe pour cela.

Et le piège documenté de `CLAUDE.md` a mordu une fois de plus au passage : un
motif multi-ligne assemblé en LF ne matche pas un fichier en CRLF, et
l'`AssertionError: ancre _fond` se cherche dans le texte alors qu'elle est dans
les octets.

## Un second site mesuré, et ce n'en est PAS un

`quality_scores.py` porte lui aussi un `split_plan_unavailable` sur le critère
« n'a pas émis d'actions » de Piotroski. Vérifié plutôt que supposé : le refus y
est posé **avant** le plan, sur la forme du dépôt —
`foreign_private_issuer_share_basis_unknown` — et `quality.load_market("RIO")`
rend `not_requested` / `no_domestic_share_count`. Charger le plan n'y
débloquerait donc rien.

Mais le rapprochement en révèle une **divergence réelle** : deux chemins
comparent les **mêmes** deux nombres d'actions, issus des mêmes dépôts, et
rendent deux décisions opposées pour un 20-F — `/shareholder-returns` sert
désormais +0,28 % sur RIO, `/quality` refuse. Le ratio d'ADR n'entre pas dans un
rapport de deux nombres d'actions ordinaires. Inscrit en **D282** plutôt que
corrigé ici : c'est un autre payload servi, et on ne corrige pas une seconde
métrique dans le lot qui la découvre.

## Fichiers

| fichier | rôle |
|---|---|
| `app/services/quality.py` | `SPLITS_ONLY_STATUS`, `load_splits_only` |
| `app/services/relative_value.py` | `_load_market` charge le plan, cache `v18` |
| `app/services/relative_valuation.py` | `SPLITS_ONLY`, `normalise_market` parse le plan |
| `tests/test_d277_plan_divisions_sans_prix.py` | 17 tests |

**857 tests verts** sur le périmètre valorisation relative, qualité, dilution,
divisions, prix et MCP.
