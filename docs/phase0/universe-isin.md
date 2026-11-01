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
```

**PAS D'INDEX, et cette ligne corrige la première version de ce document**, qui
en annonçait un par symétrie avec `upstream_confirmed_at`. L'unique lecteur de
la colonne (`ExclusionIngestService._universe_index`) balaie la table entière
pour bâtir son index en mémoire, et **aucune route ne filtre par ISIN** : un
index coûterait 94 772 entrées à chaque upsert trimestriel pour zéro requête.
Le jour où une route filtrera par ISIN, il se créera à la main — exactement le
sort de l'index trigram que le `name` du screener attend depuis la PR #99.

Et il faut le faire **avant** que l'ingestion ne l'écrive, sinon le job sort en
code 2 tous les trimestres avec le DDL dans ses logs — le précédent exact de
`b3_universe`. Marge réelle : le cron `universe` est `0 1 1 1,4,7,10 *`, donc
**la prochaine exécution est le 2027-01-01 01:00 UTC**.

## 4 bis. Ce que le lot 2 bis a mesuré EN L'ÉCRIVANT

Trois mesures qui n'existaient pas quand les sections ci-dessus ont été
écrites, toutes faites sur le vrai univers de 127 143 lignes et les sept listes
réellement ingérées (base SQLite locale, `rematch` réel).

**L'hygiène des ISIN des DEUX côtés de la jointure**, parce qu'une valeur bidon
partagée (« N/A », un code tronqué) deviendrait une clé de jointure et
rapprocherait tout d'un coup :

| | amont FinanceDatabase | entrées de liste |
|---|---:|---:|
| ISIN non vides | 95 192 | 307 |
| forme ISO 6166 valide | **95 192** | **307** |
| clé de contrôle (Luhn) valide | **95 192** | **307** |

La garde ne retire donc **rien** aujourd'hui, et c'est précisément ce qui
autorise à l'exiger : `app/utils/isin.py` est réutilisé tel quel, et une source
qui servira un jour un trou déguisé en valeur sera écartée sans discussion.

**L'effet réel sur les rapprochements**, avant et après, par méthode :

| | avant | après |
|---|---:|---:|
| `isin_exact` | — | **1 459** |
| `ticker_exact` | 144 | 35 |
| `name_exact` | 1 063 | 792 |
| `name_clean` | 2 720 | 1 869 |
| **total des couples** | **3 927** | **4 155** |

Donc **+228 couples neufs** (90 sociétés : 70 chez AFSC, **20 chez OFAC**) et
**1 231 couples surclassés** — 1 122 reposaient sur un nom, 109 sur un ticker,
soit un tiers de la table qui cesse de dépendre d'un nom nettoyé. Les 20 d'OFAC sont le résultat le plus parlant : `name_clean` y est
REFUSÉ et la source ne publie aucun ticker, donc l'ISIN est la **seule** méthode
forte qui existe sur une liste de sanctions.

**Un défaut trouvé en se vérifiant.** `_write_matches` n'insérait que les
couples absents : les 228 neufs entraient, mais 1 231 déjà écrits gardaient une
méthode plus faible. `match_method` étant servi comme une hiérarchie, Ashot-Ashkelon se
présentait en « nom nettoyé » quand son ISIN désigne l'instrument — une
certitude sous-évaluée se fait écarter aussi sûrement qu'un faux rapprochement.
Le surclassement ne va que dans un sens, ne touche jamais un `validated_at`, et
un second recalcul rend **0 écrit, 0 surclassé**.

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

## 6. Rejouer cette mesure — et le piège de son propre script

```bash
python -m scripts.measure_universe_isin            # les deux sous-mesures
python -m scripts.measure_universe_isin couverture # une seule
```

`PHASE0_DL_DIR` déplace le dossier de téléchargement ; par défaut
`~/.cache/finterminal-phase0/fdb`. **La première version de `_cache()` écrivait
dans le répertoire courant** et a déversé les 88 CSV et le classeur AFSC —
109 Mo, 89 fichiers non suivis — à la racine du dépôt : `Path("")` vaut
`Path(".")`, qui est **vrai**, donc `Path(os.environ.get(..., "")) or defaut` ne
rend jamais le défaut. Corrigé en testant la chaîne avant de construire le
`Path`. `scripts/measure_exclusion_sources.py` ne portait pas le défaut.
