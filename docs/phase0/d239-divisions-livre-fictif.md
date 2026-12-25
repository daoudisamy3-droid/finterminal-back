# D239 — les divisions d'actions dans le livre fictif

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25, rejouables par les scripts cités.

## Le défaut, tel que la dette le décrivait

`grep -i split` sur `app/services/fund_book.py` ne rendait **qu'une docstring**,
quand le portefeuille réel porte `parse_splits`, `SplitMap`, `split_scale_known`
et un `split_adjusted` par ligne. Or le livre croise deux nombres pris dans deux
bases différentes :

```
value_eur = quantity × close × fx        # quantity GELÉE, close RÉTRO-AJUSTÉE
cost_eur  = quantity × entry_price × fx  # les trois gelés, donc JUSTE
```

`_series` lit `auto_adjust=False`, qui retire les dividendes et **non** les
divisions — vérifié sur le 10:1 de `NVDA` du 2024-06-10, aucune marche dans la
série. La première ligne détenue qui se divise voit donc son P&L faux **du
rapport**, et `pnl_eur` reste parfaitement plausible.

## Étape 1 — combien de lignes auraient été touchées

Critère posé **avant toute lecture** : une ligne est TOUCHÉE si une division de
rapport ≠ 1 tombe **strictement après** sa date d'entrée et au plus tard à sa
date de sortie (ou aujourd'hui si elle est ouverte). C'est exactement
l'intervalle où `quantity` est figée et `close` est réécrit.

### (a) L'historique des propositions — population VIDE

| | compte |
|---|---:|
| propositions enregistrées | **0** |
| refus enregistrés | **0** |
| lignes du livre (`fund_book.totals.lines`) | **0** |

Zéro ligne aurait été touchée, faute de ligne. **C'est aussi ce qui rend
l'étape 3 sans objet** : il n'existe aucune `fund_valuation` déjà écrite à
recalculer ou à marquer. Et c'est ce qui faisait de ce jour le bon moment — rien
de déjà servi n'est à reprendre, et le correctif ne réécrit l'histoire de
personne.

### (b) Le portefeuille réel, population témoin — 0 sur 9

Relevé par `portfolio_transactions`, `CASH` exclu : ce n'est pas un titre.

| ticker | cotation | entrée | sortie | jours | touchée |
|---|---|---|---|---:|---|
| CRWD | CRWD | 2026-03-03 | 2026-03-05 | 2 | non |
| NVO | NVO | 2026-03-03 | 2026-03-16 | 13 | non |
| RIO | RIO | 2026-03-05 | ouverte | 295 | non |
| AIXA | AIXA.DE | 2026-03-10 | ouverte | 290 | non |
| EOG | EOG | 2026-04-20 | ouverte | 249 | non |
| VOXR | VOXR | 2026-05-06 | 2026-08-06 | 92 | non |
| TMDX | TMDX | 2026-08-05 | ouverte | 142 | non |
| AIXA.DE | AIXA.DE | 2026-09-01 | ouverte | 115 | non |
| TTAN | TTAN | 2026-09-09 | ouverte | 107 | non |

**0 sur 9**, sur **1 305 jours de détention cumulés = 3,57 année-ligne.**

### (c) Le taux de base, sans lequel « 0 sur 9 » ne dit rien

| symbole | divisions connues | depuis 2017 |
|---|---:|---|
| CRWD | 1 | **2026-07-02 ×4** |
| NVO | 5 | 2023-09-20 ×2 |
| EOG | 3 | — |
| RIO | 1 | — |
| AIXA.DE | 1 | — |
| TMDX, TTAN, VOXR | 0 | — |

2 divisions sur dix ans et huit symboles = **0,025 par symbole et par an**.
Espérance sur 3,57 année-ligne : **0,09 division**. Observé : **0**. Cohérent.

### Le chiffre qui tranche : la quasi-collision

**CRWD s'est divisée par quatre le 2026-07-02, soit 119 jours APRÈS que la
position a été soldée** (2026-03-05). Le portefeuille réel a donc détenu, cette
année, un titre qui s'est divisé — simplement en dehors de la fenêtre. Le défaut
est dormant, son déclencheur ne l'est pas.

C'est ce qui a tranché entre « nommer la limite » (ce qu'a fait D278, pour un
effet de 0,42 point) et « corriger » : ici l'effet n'est pas d'un demi-point,
c'est un **facteur**, et le prochain tirage est à 2,5 % par ligne et par an.

> Première mesure FAUSSE, et elle est consignée parce que la méthode compte
> autant que le chiffre : le premier script portait des dates d'entrée
> **inventées de mémoire** et concluait « 1 ligne sur 6 touchée ». Les vraies
> dates, lues dans `portfolio_transactions`, donnent 0 sur 9. Une mesure dont
> l'entrée n'est pas lue à sa source n'est pas une mesure.

## Étape 2 — réutiliser l'ajustement, ne pas en écrire un second

La dette disait « réutiliser `split_scale_known` plutôt que d'en écrire une
seconde ». La lecture du code a nuancé la consigne sans la trahir :
`split_scale_known` est la **garde d'échelle du cours LIVE** (le cours
a-t-il déjà encaissé la division ?), pas le facteur. Le rescaleur partagé du
dépôt est **`split_factor`** (`portfolio_engine`), déjà utilisé par le
portefeuille réel et par `/portfolio/history`. C'est lui qui est réemployé, tel
quel, sans changement de signature — un test vérifie l'identité de l'objet
importé, pas seulement son nom.

### Le plan se lit dans la série DÉJÀ chargée — zéro appel de plus

`_series` charge déjà l'historique avec `auto_adjust=False` : la colonne
`Stock Splits` y est. `_plan_de_divisions` la lit, puis `parse_splits` la
normalise. Deux bénéfices :

1. **aucun appel sortant supplémentaire** ;
2. c'est la source que le dépôt préfère — `get_splits` rend un plan vide pendant
   une panne et partiel le jour d'une division (D136), gardé 24 h.

Vérifié sur la vraie réponse le 2026-12-25 : colonne présente **4 sur 4** (CRWD,
AIXA.DE, TTAN, RIO), et le 4:1 de CRWD du 2026-07-02 s'y lit correctement.
`load_split_map` continue de lire `get_splits` ; ce n'est pas une seconde
implémentation de l'**ajustement** — celui-là reste partagé — seulement une
autre lecture du **plan**, la seule gratuite ici.

### Colonne absente ⇒ `None`, jamais « aucune division »

D137 a mesuré ce que coûte le contraire sur le portefeuille réel : un facteur
inconnu pris pour 1,0 a servi **1 294 $ là où la ligne en valait 12 942**. Un
plan non lu empêche donc la valorisation. D'où une **cinquième issue** à
`_append_valuation` : `no_split_plan`, comptée à part. La replier sur `no_close`
aurait dit « pas de prix » là où le prix est servi et c'est son **échelle** qu'on
ignore.

## Le facteur ne dépend PAS de la séance valorisée

C'est la propriété qui rend le correctif court, et poser une borne haute aurait
été le réflexe — et le défaut.

Pour une division de rapport `r` à la séance `S`, dans une série relue
aujourd'hui :

| | clôture servie | vraie quantité | produit |
|---|---|---|---|
| séance `< S` | `prix / r` | `q` | `q × r × clôture` |
| séance `≥ S` | `prix` | `q × r` | `q × r × clôture` |

Les deux ajustements se composent en **un seul facteur**, le même pour toutes
les séances. Borner `split_factor` à la séance valorisée aurait sous-valorisé du
rapport entier toute séance antérieure à la division.

## `entry_resolved_at`, et surtout PAS `entry_date`

**La distinction a coûté un test faux de ×4 avant d'être vue, et c'est la
moitié du lot.** Le premier jet ancrait le facteur sur `entry_date`. Un test de
bout en bout a servi **4 000 €** pour une ligne de 1 000 €.

La cause : `entry_price` est la clôture lue par le job du soir **au moment où il
l'a lue**. Si une division tombe entre la séance d'entrée et cette lecture, la
série était déjà rétro-ajustée, donc `entry_price` **et** la `quantity` qui en
est tirée sont déjà dans la base d'aujourd'hui. Compter la division depuis
`entry_date` l'applique une seconde fois.

La base de `quantity` est donc `entry_resolved_at`. Les deux colonnes sont
écrites dans le **même `UPDATE`**, sous un `WHERE entry_price IS NULL` : elles ne
peuvent pas diverger. Une entrée posée sans son horodatage a une base
**inconnue** — jamais supposée, jamais repliée sur `entry_date`, ce qui serait
supposer que le job a tourné le soir même, c'est-à-dire précisément le cas qu'on
vient de corriger.

### Effet de bord corrigé au passage : deux horloges dans un même enregistrement

`entry_resolved_at` était pris sur `datetime.now(tz=utc)` pendant que
`session_date` venait du `now` injecté. Le même enregistrement portait deux
horloges, et le facteur de division devenait **intestable** — un test qui
passe `now=2026-10-21` voyait une résolution datée du jour réel. `_resolve_entry`
reçoit désormais l'instant du job. En production les deux coïncident (`now` vaut
`None`), donc aucun changement de comportement servi.

## Ce qui n'est PAS corrigé, et pourquoi

- **`cost_eur` ne bouge pas.** Ses trois termes sont gelés à l'entrée, donc dans
  la même base. Le remettre à l'échelle le quadruplerait et rendrait le P&L faux
  dans l'autre sens. Un défi le repose, deux tests tombent.
- **Aucune ligne déjà écrite n'est reprise** : il n'y en a aucune (mesuré).
- **Le facteur n'est pas persisté** dans `fund_valuation`. Ce serait une colonne
  de plus, donc un `ALTER TABLE` — le dépôt n'a plus Alembic et la table est
  petite mais en production. Le facteur est **nommé dans le compte-rendu du
  job**, par symbole, ce qui suffit à ce qu'un facteur appliqué ne le soit pas en
  silence. Le persister reste possible le jour où une migration est de toute
  façon au programme.

## Vérification

| contrôle | résultat |
|---|---:|
| `tests/test_d239_divisions_livre_fictif.py` | **29 tests** |
| `tests/test_fund_book.py` (doublure complétée) | 25 tests |
| neuf défis | 3, 1, 1, 2, 2, 2, **0 → 1**, 1, 14 |
| périmètre large (`-m "not network"`) | **1 879 passés, 16 ignorés, 0 échec** |

### Le défi 7 est d'abord tombé à ZÉRO, et la raison est instructive

Supprimer le plan au site de la **séance d'entrée** ne faisait tomber aucun
test. Ce n'était pas un test faible mais un **scénario manquant** : les deux
sites tournent dans le même passage, avec le même plan et la même base, et le
facteur ne dépend pas de la séance — donc ils trouvent toujours le même nombre.

Le seul chemin où le site de la séance d'entrée écrit **seul** est celui-ci : un
soir où la colonne des divisions manque, l'entrée se pose quand même (elle n'en a
pas besoin) mais rien n'est valorisé ; une division tombe le lendemain ; le
surlendemain le plan se relit et c'est le site de la séance d'entrée qui
rattrape. Sans le plan, cette séance serait rattrapée à **250 €** pour une ligne
de 1 000 €, et la courbe du livre démarrerait par une chute de 75 % qui n'a pas
eu lieu. Test ajouté, le défi fait tomber 1 test.

La leçon, sous une forme nouvelle : **un défi qui ne fait rien tomber dit soit
que le test est faible, soit qu'il manque un scénario — et il faut regarder
lequel des deux avant de re-viser le test.**

## Scripts de mesure

- `d239_mesure2.py` — les trois populations et le taux de base
- `d239_colonne.py` — la présence de `Stock Splits` dans la vraie réponse
- `d239_defis.py` — les neuf défis, rejouables
