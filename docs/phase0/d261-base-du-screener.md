# D261 — le screener servait un cours et un nombre d'actions sans dire leur base

Mesuré le 2026-12-25, **sur la production**, par lecture de la route (aucune
donnée touchée).

## La mesure qui ouvre la dette

`screener(mic="BVMF", country="Brazil", min_roe=15, sort="roe")`, première
ligne, `EQPA3.SA` :

| champ servi | valeur | unité RÉELLE |
|---|---:|---|
| `price` | 4,519999980926514 | **réaux** — et rien ne le disait |
| `shares_outstanding` | 2 204 620 569 | actions, base du dépôt |
| `market_cap_usd` | 1 763 073 987,2866995 | **dollars** |

`price × shares_outstanding` = **9 964 884 972**, soit **5,65 fois** la
capitalisation servie — exactement le taux BRL/USD du jour. Un lecteur qui
multiplie les deux colonnes servies obtient un nombre faux du taux de change,
et **aucun champ de la réponse ne le prévient**.

Le champ `shares_basis` était bien là (`b3_common_shares_undated`). La base du
nombre d'actions était donc nommée ; celle du **cours** ne l'était pas.

## Deux causes distinctes, et il fallait les deux

1. **La devise.** `price` vient de yfinance en devise de cotation, sans
   conversion (`scripts/refresh_discovery_metrics.py:401`,
   `dm.market_capitalization` ne convertit rien). Les lignes B3 sont alimentées
   par un AUTRE script, `scripts/refresh_b3_market_cap.py`, qui convertit et
   écrit `market_cap_fx_rate`, `market_cap_fx_rate_date` et
   `market_cap_fx_source`.
2. **Le facteur de splits.** `shares_outstanding` est dans la base de son
   dépôt, `price` est rétro-ajusté jusqu'à aujourd'hui.
   `market_capitalization(close, shares, factor)` applique le facteur, et
   l'ingestion l'écrivait déjà en base (`refresh_discovery_metrics.py:484`).
   40 émetteurs sur 600 portent un facteur ≠ 1, jusqu'à ×50 après un
   regroupement — **sur les 560 autres il vaut 1, et c'est exactement pourquoi
   son absence ne se voyait pas.**

## Ce qui a surpris : la table le DEMANDAIT déjà

Le commentaire de `market_cap_fx_rate` (`app/db/models.py:1240-1243`) dit mot
pour mot que le taux est

> « celui qui multiplie, donc celui qui se vérifie à la main depuis `price`,
> `shares_outstanding` et `market_cap` »

Il n'était servi **nulle part**. La colonne a été écrite pour rendre le calcul
vérifiable, et le `select` de la route ne la prenait pas. La dette n'était donc
pas une décision à prendre mais une intention déjà écrite et non branchée.

## Le correctif

**CINQ champs ajoutés au `select` et au modèle de réponse, aucun renommé** —
la consigne de la file était explicite sur ce point, faute de ligne front :

| champ | ce qu'il dit |
|---|---|
| `price_currency` | la devise de cotation du cours |
| `split_factor_since_shares` | la base du nombre d'actions contre celle du cours |
| `market_cap_fx_rate` | dollars pour UNE unité de `price_currency` |
| `market_cap_fx_rate_date` | sa date |
| `market_cap_fx_source` | sa provenance |

Rien n'est converti ni recalculé : les unités sont **nommées**, jamais
appliquées. Les trois champs de change restent `null` sur les lignes
américaines, qui cotent en dollars — un `1.0` y affirmerait une conversion qui
n'a pas eu lieu.

## Vérifications

- `tests/test_d261_base_du_screener.py` — **15 tests**. Ils figent la mesure
  (le produit des deux colonnes vaut 5,65 fois la capitalisation), referment
  l'identité avec le taux servi, et vérifient que le facteur est bien un
  multiplicateur et qu'un facteur absent vaut 1 et jamais 0.
- Cassés exprès : retirer `market_cap_fx_rate` du `select` fait tomber le test
  de ce champ ; remis, les 15 passent.
- `-k "screener or universe"` → **266 passed, 83 skipped**.
