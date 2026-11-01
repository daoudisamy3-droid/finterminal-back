# L'ISIN était dans la source depuis le début — 56,47 % par ticker contre 97,25 % par ISIN

> Mesures du 2026-11-01, rejouables par
> `python -m scripts.measure_universe_isin` (sous-mesures `couverture`, `afsc`).
> Résultats bruts : `docs/phase0/universe-isin-mesures.json`.

## 1. Ce que la Phase 0 commune avait conclu, et la moitié qu'elle n'a pas testée

`docs/phase0/equipe-fonds.md` §4 écrit :

> « Le rapprochement par ISIN est **nul par construction** : il n'existe aucune
> colonne où poser l'ISIN d'AFSC. […] Joindre par ISIN exigerait de l'ingérer
> dans `universe` par `refresh_universe`, **un appel `/profile` par titre, et
> FMP seul le sert**. »

La première phrase est vraie : `universe` porte 14 colonnes et aucune n'est un
identifiant d'instrument. **La seconde est fausse**, et c'est la mesure
ci-dessous qui le dit : l'ISIN n'a jamais demandé un appel par titre, il est
**dans les fichiers que `scripts/refresh_universe.py` télécharge déjà**.

Les 88 CSV de JerBouma/FinanceDatabase portent cet en-tête :

```
symbol,name,summary,currency,sector,industry_group,industry,exchange,mic,
market,country,state,city,zipcode,website,market_cap,isin,cusip,figi,
composite_figi,shareclass_figi,delisted
```

**Cinq identifiants d'instrument** — `isin`, `cusip`, `figi`, `composite_figi`,
`shareclass_figi` — que notre ingestion lit et jette. Le coût du rapprochement
par ISIN n'est donc pas un fournisseur payant ni un appel réseau : c'est **une
colonne**.

## 2. Couverture de l'ISIN en amont

| | mesure |
|---|---:|
| fichiers amont | **88** |
| octets lus | 109 571 625 |
| lignes amont | 121 559 |
| dont avec un `isin` | **95 192 (78,3 %)** |
| ISIN distincts | **52 555** |
| lignes de `universe` | 127 143 |
| dont un ISIN existe en amont | **94 772 — 74,54 %** |
| idem, lignes vivantes seulement | **82 899 sur 105 794 — 78,36 %** |

Les 25 % sans ISIN ne sont pas un trou aléatoire : l'amont ne le sert pas pour
les lignes qu'il ne résout pas lui-même, et notre univers garde des lignes que
l'amont a retirées depuis (cf. `withdrawn_slices` dans `/health`).

## 3. Ce que l'ISIN change sur le pivot du lot 2

AFSC Investigate, 255 sociétés, chacune avec son `Primary ISIN` et son
`Primary Symbol` :

| méthode | rapprochées | taux |
|---|---:|---:|
| ticker exact (Phase 0 commune) | 144 / 255 | **56,47 %** |
| **ISIN via l'amont** | **248 / 255** | **97,25 %** |
| sociétés que **seul l'ISIN** rapproche | **108** | — |
| lignes de `universe` atteintes par ces ISIN | **1 418** | — |

**Les 108 sociétés gagnées sont exactement celles que le ticker ne pouvait pas
atteindre** : des cotations hors US dont AFSC publie le symbole local sans
suffixe de place. Mesuré sur les exemples servis par le script —
`ASHO` → `ASHO.TA` (Ashot-Ashkelon), `ASHG` → `ASHG.TA` (Ashtrom),
`ATCO A` → `ATCO-A.ST`, `ATLPF`, `ACOFN.MX` (Atlas Copco, trois cotations pour
un seul ISIN).

Un ISIN atteint **plusieurs lignes** d'univers, et c'est correct : une société
cotée sur six places a six lignes, toutes exclues si elle l'est.

## 4. Ce que ça implique, et ce que ça n'implique pas

**Ce que ça implique** : une méthode `isin_exact` au-dessus de `ticker_exact`
dans `exclusion_match`, et un rapprochement qui ne dépend plus d'un nom nettoyé
pour la majorité des lignes d'AFSC. Les quatre sources dont `name_clean` est
refusé (OFAC, ONU, UE, Royaume-Uni) y gagnent aussi : OFAC NS-CMIC porte un
ISIN dans ses remarques sur **53 de ses 68 lignes**, déjà extrait et stocké par
le lot 2 — il ne lui manquait que l'autre côté de la jointure.

**Ce que ça n'implique pas** : une refonte. `exclusion_entry.isin` existe déjà
(le lot 2 le stocke « même si `universe` n'a aucune colonne où le joindre, pour
le jour où `refresh_universe` l'ingérera » — c'est ce jour).

**Le prix à payer, et il est nommé** : `universe` est peuplée, et le dépôt n'a
pas Alembic. Ajouter la colonne est un **`ALTER TABLE` à la main**, comme
`provenance` et `upstream_confirmed_at` avant elle :

```sql
ALTER TABLE universe ADD COLUMN isin varchar;
CREATE INDEX ix_universe_isin ON universe (isin);
```

Et il faut le faire **avant** que l'ingestion ne l'écrive, sinon le job sort en
code 2 tous les trimestres avec le DDL dans ses logs — le précédent exact de
`b3_universe`.

## 5. Ce que cette mesure n'a PAS mesuré

- **la stabilité de l'ISIN amont** : un seul relevé, aucune comparaison entre
  deux versions du dépôt. Un ISIN qui change de valeur entre deux ingestions
  déplacerait des rapprochements sans que rien ne crie ;
- **`cusip` et les trois FIGI**, servis dans le même fichier et non mesurés ici ;
- **la qualité** des ISIN : aucun n'a été vérifié par sa clé de contrôle (le
  dépôt sait le faire, `app/utils/isin.py` porte le Luhn des ISIN de
  transaction) ;
- **l'effet sur les six autres sources** du lot 2 : seul AFSC publie un ISIN par
  ligne, et OFAC le porte dans un champ de remarques déjà extrait.
