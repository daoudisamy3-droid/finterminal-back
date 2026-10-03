# Phase 0 — les 180 orphelins brésiliens d'`universe`

Mesures du **2026-10-03**, en production, en lecture seule. Elles justifient
les arbitrages de `docs/b3-universe.md` ; celui-là porte la décision, celui-ci
porte les chiffres.

**Les deux jeux de données bruts sont versionnés à côté de ce fichier** — le
scratchpad d'une session ne survit pas à la session, et c'est une règle payée
plusieurs fois sur ce projet :

| fichier | contenu |
|---|---|
| `b3-universe-orphelins.json` | **les 180 orphelins**, un objet par ligne : symbole, code CVM, `roe`, devise, verdict, et la fiche `GetDetail` de leur déposant (nom, classification, statut, segment, dates, codes de négociation déclarés) |
| `b3-universe-simulation.json` | le **rapport chiffré de la simulation d'ingestion**, refus nommés compris |

Et les deux producteurs sont dans le dépôt, parce qu'un chiffre publié doit
pouvoir être refait :

```bash
python -m scripts.measure_b3_universe --latence --sortie mesure.json  # lecture seule
python -m scripts.refresh_b3_universe --dump mesures/                 # simulation
```

---

## 1. Le périmètre, par requête

```sql
SELECT c.symbol, c.cvm_code, c.roe, c.currency
FROM cvm_financial_metrics c
LEFT JOIN universe u ON u.symbol = c.symbol
WHERE u.symbol IS NULL
ORDER BY c.symbol;
```

| mesure | valeur |
|---|---|
| `cvm_financial_metrics` | **512** symboles |
| orphelins (aucune ligne dans `universe`) | **180** |
| dont porteurs d'un `roe` | **157** |
| codes CVM distincts des orphelins | **134** |
| `universe` total | **112 687** |
| `universe` `mic='BVMF'` | **1 453** |
| `universe` `mic='BVMF'` et `summary` rempli | **1 354** |
| `universe` par `snapshot_date_source` | `github_commit` **112 680**, `github_commit_never_updated` **7** |

Longueur des codes de négociation des 180 : **129 de 5 caractères, 51 de 6**,
aucun autre. La racine fait donc quatre caractères et le reste est le code de
classe — c'est ce qui fonde `B3_ROOT_LENGTH = 4` et le refus de lire `BBDC10`
comme « `BBDC1` classe `0` ».

**Convention de place déjà en base** (754 lignes) : `country='Brazil'`,
`exchange='SAO'`, `mic='BVMF'`. On ne réinvente pas un vocabulaire dont la
table porte déjà un exemplaire.

## 2. Le verdict, fiche par fiche

134 appels `GetDetail`, un par code CVM. **0 fiche vide, 0 échec réseau.**

| verdict | lignes |
|---|---|
| `corrobore` | **177** |
| `non_corrobore` (`trading_code_not_declared`) | **3** |
| `b3_fiche_vide` | **0** |

Les trois refus, nommés — c'est la classe de défaut `EMBR3`, prise en amont
cette fois. B3 répond **200**, la fiche est complète, le `codeCVM` est vrai :
rien dans la réponse ne signale quoi que ce soit.

| symbole | code CVM | société | codes que B3 déclare | `roe` |
|---|---|---|---|---|
| `AZEV11.SA` | 11975 | AZEVEDO E TRAVASSOS S.A. | `AZEV3`, `AZEV4` | −553,52 |
| `AZEV12.SA` | 11975 | AZEVEDO E TRAVASSOS S.A. | `AZEV3`, `AZEV4` | −553,52 |
| `MOVI9.SA` | 23825 | MOVIDA PARTICIPACOES SA | `MOVI3` | +10,73 |

Le troisième témoin `detail_confirms_trading_code` est donc **obligatoire et
suffisant** sur ce chemin : il a refusé exactement les lignes que B3 ne déclare
pas, et aucune autre. Les deux premiers témoins (`accepts_supplement`) portent
sur `GetListedSupplementCompany`, que ce chantier n'appelle pas : on part d'un
`codeCVM` déjà apparié à deux autorités (`docs/cvm-bresil.md` §6), pas d'une
racine devinée.

**Les trois refusés portent tous un ROE.** Le gain réel du chantier est donc de
**154** jeux de ratios rendus joignables, et non 157 — cf.
`docs/b3-universe.md` §6.

## 3. Ce que `GetDetail` sert, sur les 177 corroborés

| clé | mesuré | verdict |
|---|---|---|
| `companyName` | **0 vide** | **nom retenu** |
| `tradingName` | 0 vide | non retenu — nom de négociation (`AESOPERACOES`), pas la raison sociale |
| `code` + `otherCodes` | les codes de négociation | **le troisième témoin** |
| `cnpj` | 14 chiffres | second témoin d'appariement (non rejoué ici) |
| `industryClassification` | **toujours 3 niveaux, 0 vide, en portugais** | → `summary`, **jamais** `sector` |
| `industryClassificationEng` | **null 177/177** | inutilisable |
| `activity` | **168 servis, 9 absents** | → `summary` |
| `status` | `'A'` **177/177** | ne discrimine rien |
| `hasQuotation` | `'S'` **177/177** | ne discrimine rien |
| `describleCategoryBVMF` | **null 177/177** | inutilisable |
| `market` | `BOLSA` 77, `NOVO MERCADO` 66, `BOVESPA NIVEL 2` 16, `SOMA` 10, `BOVESPA NIVEL 1` 8 | segment de gouvernance — aucune colonne d'`universe` ne l'accueille, point laissé ouvert |
| `lastDate` | `02/10/2026 23:10:45` — **131 valeurs distinctes, toutes du jour** | horodatage de la FICHE |
| `dateQuotation` | `07/09/1971`, `11/10/2023`… | date de PREMIÈRE cotation |

**Conséquence directe : B3 ne date pas son annuaire.** Aucune date servie ne
peut jouer le rôle de `snapshot_date`.

## 4. `activity` — le trou de la mesure, comblé à l'ingestion

L'arbitrage A4 disait explicitement que `activity` avait été vu peuplé sur la
fiche témoin `AESO3` mais **jamais compté sur les 177** — « un trou de la
mesure, pas un fait sur la donnée », à compter à l'ingestion. Compté :
**168 servis, 9 absents**, sur **7 codes CVM**.

| symbole | code CVM | société |
|---|---|---|
| `BHIA3.SA` | 6505 | GRUPO CASAS BAHIA S.A. |
| `CALI3.SA`, `CALI11.SA` | 4723 | CONSTRUTORA ADOLPHO LINDENBERG S.A. |
| `GFSA12.SA`, `GFSA15.SA` | 16101 | GAFISA S.A. |
| `LLBI3.SA` | 25542 | CVLB BRASIL S.A. EM RECUPERAÇÃO JUDICIAL |
| `LTEL3B.SA` | 15091 | LITEL PARTICIPACOES S.A. |
| `MSPA4.SA` | 3654 | CIA MELHORAMENTOS DE SAO PAULO |
| `RSUL3.SA` | 13439 | METALURGICA RIOSULENSE S.A. |

Ces neuf lignes reçoivent la classification **seule** : pas de point orphelin,
pas de `None` sérialisé. `summary` est non nul sur **177/177**, parce que la
classification, elle, est servie partout.

## 5. Recensement complet des suffixes de classe

Sur les 177 corroborés, **20 suffixes distincts** :

| suffixe | n | | suffixe | n | | suffixe | n | | suffixe | n |
|---|---|---|---|---|---|---|---|---|---|---|
| `3` | 101 | | `6` | 7 | | `9` | 2 | | `19` | 1 |
| `11` | 14 | | `99` | 7 | | `13` | 2 | | `97` | 1 |
| `4` | 14 | | `12` | 7 | | `14` | 2 | | `15` | 1 |
| `3B` | 5 | | `5` | 3 | | `5B` | 2 | | `7` | 1 |
| | | | `98` | 2 | | `6B` | 2 | | `4B` | 1 |
| | | | `10` | 2 | | | | | |

- **Ensemble arbitré par A5** (`9, 10, 12, 13, 14, 98, 99`) : **24 lignes**.
- **Hors recensement de A5** (ni droit/reçu nommé, ni classe ordinaire
  connue) : **`15` ×1, `19` ×1, `97` ×1**.

`AZUL97` appartient à la même famille `9x` que `98` et `99`. L'arbitrage ne
l'avait pas vu. L'ensemble n'est **pas** élargi en silence — il porte un
chiffre publié — et le compteur sépare les deux, pour qu'on puisse décider plus
tard en connaissance de cause.

## 6. Latence B3

La passe complète de simulation du 2026-10-03 a mesuré **30 971,9 s** bout en
bout. **Ce chiffre est un artefact du poste**, pas une mesure de B3 : le
processus a été suspendu pendant la passe. Deux faits le montrent — 0 échec et
0 fiche vide sur les 134 appels, et le transport `b3_listed.call` borne chaque
appel à 30 s, donc 134 appels ne peuvent structurellement pas dépasser
~4 050 s.

Remesuré proprement sur **10 appels** (`python -m scripts.measure_b3_universe --latence`) :

| | s |
|---|---|
| médiane | **0,414** |
| moyenne | **0,473** (pause de politesse de 0,20 s comprise) |
| min / max | 0,398 / 0,816 |
| extrapolation 134 appels | **63,4** |

Un chiffre impossible est signalé, pas publié.

## 7. Encodage — la dissymétrie `ISO-8859-1` ne se reproduit toujours pas

`app/services/b3_listed.py` affirme que les réponses déclarent `utf-8` et que
le décodage ne produit aucun U+FFFD. **Revérifié le 2026-10-03** sur trois
fiches `GetDetail` (26174, 9512, 11975) : `Content-Type: application/json;
charset=utf-8`, décodage UTF-8 propre (`AUREN OPERAÇÕES S.A.`), **0 U+FFFD**,
et le décodage ISO-8859-1 produit au contraire du mojibake. Les 180 lignes du
JSON de mesure ne contiennent aucun caractère de remplacement.

La lecture du charset dans l'en-tête reste : elle ne coûte rien et c'est la
seule chose qui rendrait un basculement de la source indolore.

## 8. Ce que le front consomme, mesuré

`grep -rn "metrics_source\|metricsSource" finterminal-front/src` → **0
occurrence**. Le front ne lit pas même la provenance de métrique que le back
lui sert par ligne depuis la PR #136. C'est cette mesure qui a tranché la
question laissée ouverte : **le screener ne sert pas `provenance`**, faute d'un
endroit où l'afficher sans bruit.
