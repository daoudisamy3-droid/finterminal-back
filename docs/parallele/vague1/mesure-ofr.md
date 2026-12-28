# Mesure — Office of Financial Research (OFR)

Mesuré le 2026-12-28 (lundi), entre 12:20 et 13:30 UTC environ, depuis le poste local.
User-Agent : `FinTerminal-measure`. Aucune clé, aucun e-mail. Aucun contrôle anti-robot
rencontré (toutes les pages et API ont répondu 200, sans page de défi).

Écran proposé : **Macro › Liquidité et stress**.

---

## 1. Ce que le dépôt sert déjà

Recherche dans `app/`, `scripts/`, `docs/` du clone `finterminal-audit/file` :

- **OFR : rien.** Aucune occurrence de `financialresearch`, `OFR`, `FSI` (au sens OFR),
  `data.financialresearch.gov`.
- **Stress financier : déjà servi, via FRED.**
  - `app/services/macro_extended.py:264-266` : `NFCI`, `ANFCI` (Chicago Fed) et `STLFSI`
    (`STLFSI4`, Saint-Louis), hebdomadaires, famille `stress`.
  - `app/services/macro_extended.py:392` : la famille `stress` = `NFCI`, `ANFCI`, `STLFSI`, `VIX`.
  - `app/routes/macro.py:1174` : `REGIME_STRESS_SERIES_ID = "NFCI"` ; route
    `macro_regime_stress` à `app/routes/macro.py:1219` (régime Markov sur NFCI,
    `app/services/macro_regime.py`).
  - `docs/arborescence-sources.md:665` : « Conditions financières et stress — FRED NFCI, ANFCI, STLFSI4 ».
- **Repo / taux courts : en partie.**
  - `app/services/macro_extended.py:219` : `SOFR` (via FRED) ; `:247` : `RRP_ON` (`RRPONTSYD`,
    ON RRP de la Fed) ; liquidité nette `WALCL − WDTGAL − RRPONTSYD` (`:509-527`).
  - `app/config.py:201` : `NYFED_BASE_URL = "https://markets.newyorkfed.org/api"` ;
    `app/services/nyfed.py` sert les primary dealers (`/pd/`) et le SOMA (`/soma/`), **pas**
    les taux de référence ni les volumes de repo.
  - **Pas servi** : volumes et taux par segment du repo (tri-party, DVP, GCF), percentiles
    de SOFR/BGCR, placements des fonds monétaires, levier des hedge funds (Form PF),
    sponsored repo FICC.
- **Façon d'écrire un client** (`app/services/nyfed.py`) : `httpx.AsyncClient`
  (timeout 20 s, connect 10 s), `RateLimiter` propre au client, cache par série avec version
  dans la clé et TTL dans `CACHE_TTL`, le client **ne lève jamais** (série en panne → `None`
  + `logger.warning`), un 200 vide n'est pas mis en cache. Un client OFR se calque dessus.

---

## 2. Mesure réelle

### Points d'accès

| Accès | URL | Format |
| --- | --- | --- |
| Indice de stress (FSI) | `https://www.financialresearch.gov/financial-stress-index/data/fsi.csv` | CSV, fichier unique, tout l'historique |
| API Short-term Funding Monitor | `https://data.financialresearch.gov/v1/...` | JSON |
| API Hedge Fund Monitor | `https://data.financialresearch.gov/hf/v1/...` | JSON |

Routes API (identiques pour `v1` et `hf/v1`, doc : https://www.financialresearch.gov/short-term-funding-monitor/api/
et https://www.financialresearch.gov/hedge-fund-monitor/api/) : `/metadata/mnemonics`,
`/metadata/query?mnemonic=`, `/metadata/search?query=`, `/series/timeseries?mnemonic=`,
`/series/full`, `/series/multifull`, `/series/dataset?dataset=`, `/calc/spread`.

Le FSI **n'est pas** dans l'API (aucun mnémonique FSI parmi les 442 + 497) : CSV seulement.

### Piège mesuré : gzip non demandé

`/series/dataset` répond **compressé en gzip (`Content-Encoding: gzip`) même sans
`Accept-Encoding`** : un `urllib` nu lit des octets binaires et `json.loads` échoue
(« Expecting value »). httpx décompresse seul, mais à garder en tête dans un script.

### Jeux mesurés (appels réels)

| Jeu | URL exacte | HTTP | Content-type | Taille | Première date | Dernière date | Fréquence | Mise à jour vue | Délai observé |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| OFR FSI (indice + 5 catégories + 3 régions) | `.../financial-stress-index/data/fsi.csv` | 200 | text/csv | 520 059 o, 6 830 lignes, 10 colonnes | 2000-01-03 | 2026-12-23 | quotidienne (jours ouvrés US) | `Last-Modified: Fri, 25 Dec 2026 15:00:14 GMT` | 5 jours calendaires au 28/12 (Noël au milieu) ; la page dit « current from two business days prior » |
| Taux de référence NY Fed (`fnyr`, 30 séries : SOFR, BGCR, TGCR, EFFR, OBFR + percentiles et volumes) | `https://data.financialresearch.gov/v1/series/dataset?dataset=fnyr` | 200 | application/json (gzip) | 255 129 o compressés / 1 715 143 o | 2016-03-01 | 2026-12-23 | quotidienne | `last_update` 2026-12-24 13:05 | 1 jour ouvré |
| Repo US (`repo`, 164 séries : tri-party, DVP, GCF ; taux, volumes, par échéance et collatéral) | `.../v1/series/dataset?dataset=repo` | 200 | application/json (gzip) | 2 256 609 o / 9 676 861 o | 2014-08-22 | 2026-12-23 | quotidienne (préliminaire) | `last_update` 2026-12-24 14:54 | 1 jour ouvré |
| Fonds monétaires (`mmf`, 42 séries) | `.../v1/series/dataset?dataset=mmf` | 200 | application/json (gzip) | 56 528 o / 250 150 o | 2010-11-30 | 2026-11-30 | mensuelle | `last_update` 2026-12-15 | ~15 jours après fin de mois |
| Primary dealers (`nypd`, 194 séries) | `.../v1/series/dataset?dataset=nypd` | 200 | application/json (gzip) | 468 770 o / 3 697 925 o | 2015-01-07 | 2026-12-09 | hebdomadaire | non relevé | **doublon** de `nyfed.py` (`/pd/`) |
| Taux constants du Trésor (`tyld`, 12 séries) | `.../v1/series/dataset?dataset=tyld` | 200 | application/json (gzip) | 390 688 o / 2 211 846 o | 1990-01-02 | 2026-12-23 | quotidienne | non relevé | **doublon** de FRED |
| Form PF hedge funds (`fpf`, 329 séries : actifs, levier, stress tests, liquidité) | `https://data.financialresearch.gov/hf/v1/series/dataset?dataset=fpf` | 200 | application/json (gzip) | 93 694 o / 953 505 o | 2013-03-31 | 2026-09-30 | trimestrielle | `last_update` 2026-12-09 | ~70 jours après fin de trimestre |
| CFTC TFF (`tff`, 153 séries) | `.../hf/v1/series/dataset?dataset=tff` | 200 | application/json (gzip) | 966 784 o / 3 620 319 o | 2013-03-05 | 2026-12-08 | hebdomadaire | non relevé | recoupe `cftc_positioning` déjà servi (non vérifié série par série) |
| Enquête SCOOS (`scoos`, 13 séries) | `.../hf/v1/series/dataset?dataset=scoos` | 200 | application/json (gzip) | 3 933 o / 43 139 o | 2011-09-30 | 2026-09-30 | trimestrielle | non relevé | non mesuré |
| Sponsored repo FICC (`ficc`, 2 séries) | `.../hf/v1/series/dataset?dataset=ficc` | 200 | application/json (gzip) | 41 719 o / 114 264 o | 2020-04-30 | 2026-10-05 | dite « Monthly » (release), observations quotidiennes irrégulières | `last_update` 2026-12-11 | ~2 mois |

Latences : de 0,2 s (CSV FSI) à 7,5 s (`dataset=repo`, le plus gros) ; série seule ~0,3-0,4 s.

### Valeurs réelles recopiées

| Série | Date | Valeur | Unité |
| --- | --- | --- | --- |
| OFR FSI (colonne `OFR FSI`) | 2026-12-23 | −2,255 | indice, 0 = stress moyen (positif = au-dessus de la moyenne) |
| OFR FSI | 2026-12-22 | −2,145 | idem |
| OFR FSI — repères | 2008-11-20 / 2020-03-19 | 26,053 / 10,266 | idem |
| Contributions 2026-12-23 | Crédit −0,781 ; Valorisation actions −0,363 ; Actifs sûrs −0,303 ; Financement −0,149 ; Volatilité −0,659 ; États-Unis −1,087 ; Autres avancés −0,733 ; Émergents −0,435 | points d'indice |
| `FNYR-SOFR-A` (SOFR) | 2026-12-23 | 4,19 | % |
| `REPO-DVP_AR_OO-P` (taux moyen DVP, jour le jour/ouvert, préliminaire) | 2026-12-23 | 4,21 | % |
| `REPO-TRI_TV_TOT-P` (volume tri-party total) | 2026-12-22 | 2 409 394 599 229,89 | USD (≈ 2 409 Md$) |
| `FPF-ALLQHF_GAVN10_LEVERAGERATIO_AVERAGE` (levier, 10 plus gros hedge funds) | 2026-09-30 | 15,329 (19,249 au 30/06, 23,722 au 31/03) | ratio actif brut / actif net, moyenne équipondérée |
| `FPF-ALLQHF_GAV_SUM` (actifs bruts des hedge funds qualifiés) | 2026-09-30 | 13 869 000 000 000 | USD |
| `MMF-MMF_RP_TOT-M` (repo détenu par les fonds monétaires) | 2026-11-30 | 2 861 853 437 348,11 | USD |
| `FICC-SPONSORED_REPO_VOL` | 2026-10-05 | 1 052 807 015 142,95 | USD |

Les séries portent des trous voulus : `REPO-DVP_AR_OO-P` commence par `["2018-05-07", null]`
(« pas d'échange ou masquage de confidentialité », dit la métadonnée). Les `null` doivent
rester des absences, jamais des zéros.

### Quota

**Aucun quota documenté.** La page API dit : « This API does not require tokens or
registration ». Aucun en-tête de limite (`X-RateLimit-*`) dans les réponses ; l'API passe par
AWS API Gateway + CloudFront, qui peut brider sans prévenir — seuil **non mesuré**. Une
vingtaine d'appels ce jour, aucun refus.

### Licence et conditions d'usage

- **Œuvre du gouvernement fédéral, sans copyright** — page « Legal Notices »,
  https://www.financialresearch.gov/legal-notices/ : « No copyright may be claimed for any work
  on this website that was created by a federal employee in the course of his or her duties.
  However, credit is requested if you reproduce or copy any such work. » → **citer l'OFR**.
- Avertissement de la page FSI : informatif, « not intended to provide any investment or
  financial advice », aucune garantie d'exactitude.
- **Exception à signaler : les taux de référence (`fnyr`)** restent sous les conditions de la
  NY Fed (métadonnée `rights` de `FNYR-SOFR-A` → https://www.newyorkfed.org/markets/reference-rates-terms-of-use),
  et l'OFR recommande de les prendre **à la source NY Fed** pour tout usage contractuel.
- Les taux repo (`repo`) sont « preliminary », non conformes IOSCO, « not intended to be
  referenced in contracts ».
- Interdiction d'utiliser le sceau ou le nom du Trésor d'une manière qui suggère un aval.

Aucune clé, aucun service payant, aucune donnée imposée par défaut.

---

## 3. Volume pour Postgres (historique complet)

Comptage réel des observations, par jeu (`/series/dataset`) :

| Jeu | Séries | Observations |
| --- | --- | --- |
| fnyr | 30 | 71 844 |
| repo | 164 | 323 143 |
| mmf | 42 | 6 890 |
| nypd | 194 | 98 158 |
| tyld | 12 | 99 980 |
| fpf | 329 | 16 473 |
| tff | 153 | 106 501 |
| scoos | 13 | 793 |
| ficc | 2 | 3 352 |
| **API, total** | **939** | **727 134** |
| FSI (CSV, 9 colonnes de valeurs × 6 830 jours) | 9 | 61 470 |
| **Tout** | **948** | **≈ 788 600** |

Estimation, table longue `(series_id, date, value)` à ~45-50 o par ligne + index
`(series_id, date)` : **≈ 60 à 90 Mo** pour tout (estimation, non mesurée sur une base).
Sans les doublons (`nypd`, `tyld`, `tff`) : ≈ 484 000 lignes, **≈ 40-55 Mo**. Le noyau utile
proposé ci-dessous (FSI 9 séries + ~25 séries repo/fnyr + ~15 fpf + mmf + ficc) tient en
**≈ 100 000 lignes, moins de 10 Mo**. Croissance : ~200 lignes par jour ouvré pour le noyau.

---

## 4. Verdict : **à brancher** (noyau ciblé, pas tout)

**Ce que ça ajoute par rapport au stress déjà servi (NFCI, ANFCI, STLFSI4, VIX) :**

1. **Un stress quotidien**, pas hebdomadaire : le FSI est publié chaque jour ouvré avec
   ~2 jours ouvrés de retard, là où `NFCI` arrive le jeudi pour la semaine d'avant
   (`app/routes/macro.py:1182`). Gain de 4-6 jours de fraîcheur en période de crise.
2. **La décomposition** : le FSI se lit en 5 catégories (crédit, actions, actifs sûrs,
   financement, volatilité) **et** 3 régions (États-Unis, autres avancés, émergents). NFCI et
   STLFSI ne donnent qu'un chiffre, centré sur les États-Unis. C'est la seule mesure servie qui
   dirait « le stress vient des émergents » ou « du financement ».
3. **La plomberie du repo** : volumes et taux par segment (tri-party, DVP, GCF), percentiles de
   SOFR — de quoi voir une tension de fin de trimestre ou de fin d'année que le seul niveau de
   SOFR (déjà servi) ne montre pas.
4. **Le levier des hedge funds** (Form PF) : rien d'équivalent dans le dépôt ; trimestriel,
   ~70 jours de retard, à afficher comme toile de fond, pas comme signal.
5. **Le repo détenu par les fonds monétaires** (mensuel) : complète `RRP_ON` dans le tableau de
   la liquidité.

Corrélation FSI ↔ NFCI : **non mesurée** (l'appel `fredgraph.csv` à FRED n'a pas répondu en
2 minutes ; arrêté). À mesurer avant de présenter le FSI comme « différent » de NFCI.

**À écarter dans l'OFR :** `nypd` (doublon de `nyfed.py`), `tyld` (doublon FRED), `tff`
(recoupe `cftc_positioning`, à vérifier), et `fnyr` comme source **principale** de SOFR/EFFR
(conditions NY Fed, l'OFR renvoie à la source). Ne pas remplacer `NFCI` dans
`macro_regime_stress` : le régime est calibré dessus.

**Rattachement :** **P14** (« Profondeur et interactivité des pages Marchés et Macro »,
`docs/parallele/lots.md:271`) pour l'écran Macro › Liquidité et stress — il cite déjà
`macro_regime_stress` et le « Stockage chez nous ». **Pas P25** : P25 porte sur les budgets,
dettes et patrimoines des États (`docs/parallele/lots.md:551`), sans lien. Stockage : dans
l'entrepôt **P30** voulu par le coordinateur — **P30 n'existe pas encore** dans
`docs/parallele/lots.md` sur main (le dernier « maintenant » est P29, `:701`).

**Forme proposée :** un client `app/services/ofr.py` calqué sur `nyfed.py` ; un job quotidien
qui lit `fsi.csv` (un appel) + `series/multifull` pour le noyau repo/fnyr ; un job trimestriel
pour `fpf`, mensuel pour `mmf` et `ficc` ; seuil d'âge `/health` ≥ 4 jours ouvrés pour le FSI
(Noël a donné 5 jours calendaires), ~80 jours pour `fpf`.
