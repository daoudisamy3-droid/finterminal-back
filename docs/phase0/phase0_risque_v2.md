# Phase 0 — Module Risque v2 (mesure)

**Chantier 8.** Étude de faisabilité, lecture seule. Aucun code applicatif, aucune
branche, `requirements.txt` inchangé.

Mesures du **2026-08-19**, sur le venv du projet et contre la source de prix
existante du back (`YFinanceService.get_history`). Tout ce qui suit est mesuré ;
les points non mesurables sont nommés comme tels.

---

## Verdict

# FAISABLE — sous trois conditions non négociables

`arch==8.0.0` s'installe en wheel pur, ne touche à aucune version en place, et le
GARCH(1,1) est **exactement reproductible** : trois processus distincts sur la même
série rendent des paramètres identiques au bit près, et le forecast H+1 recoupe
`ω + α·ε² + β·σ²` à **0.000e+00** — pas « sous 1e-8 », égal.

Mais trois mesures interdisent de livrer naïvement :

1. **La série n'est pas déterministe pendant la séance.** Trois appels successifs à
   `get_history("EOG", period="5y")` rendent trois volumes différents sur la barre
   du jour (715 245 → 715 319 → 715 370) et un close qui bouge. Deux fits lancés à
   quelques minutes d'écart donnent une log-vraisemblance différente
   (`-2616.6130` puis `-2616.6162`). **Le non-déterminisme vient de la donnée, pas
   de l'optimiseur.**

2. **`convergence_flag == 0` ment.** Sur 250 rendements EOG, l'optimiseur annonce le
   succès et rend `α = 7.674253987032144e-10`, `β = 1.0`, soit
   `α+β = 1.0000000007674255` — modèle explosif, variance inconditionnelle
   **négative**. Un flag vert sur un fit vide.

3. **`arch` est strictement univarié.** `arch.multivariate` n'existe pas
   (`ModuleNotFoundError`, vérifié). Il ne produira jamais une volatilité *de
   portefeuille* — seulement six volatilités de lignes. Agréger en supposant ρ=1
   surestime de **81,7 %** sur le portefeuille réel (45,37 % contre 24,97 %
   annualisés).

Rien de tout cela ne condamne le chantier. Tout doit être dans le schéma dès la v1.

---

## 1. État réel des versions

Pas de `pyproject.toml`. `requirements.txt` (14 lignes) est la seule source, sans
lockfile — six lignes en `>=` flottent d'un build à l'autre.

| Paquet | Épinglé dans `requirements.txt` | **Résolu dans le venv** |
|---|---|---|
| numpy | *absent* (transitif via pandas) | **2.5.2** |
| pandas | `>=2.0` | **3.0.5** |
| scipy | *absent* | **absent** |
| statsmodels | *absent* | **absent** |
| pyarrow | *absent* (transitif, pandas 3.0) | **25.0.1** |

**Python 3.13.14** en local. **La version de prod n'est pas déterminée par le
dépôt** : ni `Dockerfile`, ni `runtime.txt`, ni `.python-version`, ni
`nixpacks.toml`. Le `Procfile` ne contient que la commande web. Railway choisit donc
la version par défaut de Nixpacks, qui peut basculer sans commit. **Point d'entretien
à traiter dans ce chantier même si le risque n'y touche pas** : un module qui dépend
de wheels compilés (`cp313`) ne peut pas reposer sur une version d'interpréteur
implicite.

`numpy 2.5.2` et `pandas 3.0.5` sont largement au-dessus des planchers d'`arch`
(`numpy>=1.22.3`, `pandas>=1.4.0`) : aucune tension.

---

## 2. Taille de l'image — mesuré en partie, honnêtement

**Le build log Railway n'est pas atteignable depuis ce poste** : pas de CLI `railway`
installée, pas de `RAILWAY_TOKEN` dans l'environnement (`.env` ne contient que
`DATABASE_URL`). La taille d'image absolue du dernier deploy **n'est pas mesurée** —
elle demande une ligne du build log, à coller pour compléter cette section.

Ce qui **est** mesuré : la couche qui change, résolue pour la cible réelle
(`cp313`, `manylinux_2_28_x86_64`) et sommée depuis les métadonnées des wheels.

| | wheels | compressé | décompressé |
|---|---|---|---|
| `requirements.txt` actuel | 78 | 111,0 Mo | **359,2 Mo** |
| + `arch` et sa fermeture transitive | 4 | 44,6 Mo | **+142,1 Mo** |
| **après** | 82 | 155,6 Mo | **501,3 Mo** |

Détail du delta décompressé : **scipy 106,5 Mo**, **statsmodels 32,4 Mo**,
**arch 2,5 Mo**, **patsy 0,7 Mo**.

**+40 % de site-packages, dont 98 % ne sont pas `arch`.** La consigne « zéro nouvelle
dépendance autre qu'arch » n'est pas tenable telle quelle : `arch` déclare
`scipy>=1.8` et `statsmodels>=0.13.0` en `install_requires`, statsmodels tire
`patsy`. Ce ne sont pas des dépendances *déclarées* par nous, mais elles sont dans
l'image. L'essentiel du poids est le BLAS embarqué de scipy.

**Coût de boot mesuré** (min de 3, processus complet) : `from arch import arch_model`
= **2 148 ms**, contre `import pandas` = 895 ms et `import numpy` = 210 ms. Soit
**~1,25 s ajoutées au démarrage** si l'import est fait au boot. À importer
paresseusement dans le service, pas en tête de module.

---

## 3. Résolution du wheel — aucune compilation

```
pip install --only-binary :all: arch==8.0.0
→ Successfully installed arch-8.0.0 patsy-1.0.2 scipy-1.18.0 statsmodels-0.14.6
```

Aucun `Building wheel for…`, aucun appel compilateur. Vérification de non-régression
après installation : `numpy==2.5.2` et `pandas==3.0.5` **inchangés**.

Wheel Linux cible, téléchargé et vérifié :
`arch-8.0.0-cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl`
(982 ko) — les trois tags sont portés par le même fichier, donc la glibc de l'image
n'est pas un facteur pour `arch`.

**Elle l'est pour scipy.** Résolution mesurée en ciblant deux plateformes :

| cible | scipy retenu | numpy | pandas |
|---|---|---|---|
| `manylinux_2_28_x86_64` | **1.18.0** | 2.5.2 | 3.0.5 |
| `manylinux2014_x86_64` (glibc 2.17) | **1.16.3** | 2.2.6 | 2.3.2 |

Sur une base glibc trop ancienne, pip ne se plaint pas : il **rétrograde
silencieusement numpy et pandas** sous les versions actuellement en prod. Le build
passerait, le comportement de pandas 3.0 → 2.3 changerait. Une raison de plus
d'épingler l'image de base explicitement.

*(Note de côté, hors chantier : `curl_cffi==0.7.4` n'a plus de wheel publié sous le
tag `cp313` — il ne se résout que via son wheel `cp38-abi3`. Rien à faire aujourd'hui,
mais la ligne est fragile.)*

---

## 4. Test déterministe — GARCH(1,1) sur EOG

**Source** : `YFinanceService.get_history("EOG", period="5y", interval="1d")`, cache
désactivé (`Cache()` sans `connect()`). Aucune donnée synthétique.

**Série** : 1 255 séances, 2021-08-19 → 2026-08-19, 0 NaN, 0 inf.
Rendements log × 100 : n = 1 254, moyenne 0,0869, écart-type 2,0676.

Modèle : `arch_model(ret, mean="Constant", vol="GARCH", p=1, q=1, dist="normal")`.

### 4.1 Deux fits successifs — identiques

| paramètre | fit #1 | fit #2 | \|Δ\| |
|---|---|---|---|
| `mu` | 0.05672361489975012 | 0.05672361489975012 | 0.000e+00 |
| `omega` | 0.04007683150208802 | 0.04007683150208802 | 0.000e+00 |
| `alpha[1]` | 0.042541469201250806 | 0.042541469201250806 | 0.000e+00 |
| `beta[1]` | 0.947965812967748 | 0.947965812967748 | 0.000e+00 |

Log-vraisemblance identique (`-2616.6130393511585`), `convergence_flag = 0`.
Durée : 41 ms puis 18 ms.

### 4.2 Forecast H+1 recoupé à la main

```
arch.forecast(horizon=1).variance          = 5.236235135003658
ω + α·ε_T² + β·σ_T²                        = 5.236235135003658

  ω        = 0.04007683150208802
  α        = 0.042541469201250806    ε_T² = 2.012309013765796
  β        = 0.947965812967748       σ_T² = 5.391071757714248

écart absolu = 0.000e+00      seuil demandé 1e-8    OK
```

Égalité exacte, pas approchée. La récursion est bien celle-là, sans terme caché.
Vol quotidienne 2,288 %, annualisée √252 : **36,33 %**.

### 4.3 Le déterminisme inter-processus tient — mais seulement à série figée

Sur la **série écrite sur disque**, trois processus Python distincts :

```
{"mu":"0.05671523075117688","omega":"0.04007594169344737",
 "alpha[1]":"0.042538589190363775","beta[1]":"0.9479682422514248",
 "loglik":"-2616.6076231325524","var_h1":"5.233753963649717","cvg":0}   × 3, à l'identique
```

Sur la série **refetchée**, les mêmes paramètres dérivent au 6ᵉ chiffre. Cause isolée
par trois appels consécutifs :

```
2026-08-19  close=150.80999755859375  vol=715245
2026-08-19  close=150.80999755859375  vol=715319
2026-08-19  close=150.80999755859375  vol=715370
```

**La dernière barre est la séance en cours.** yfinance sert une bougie partielle qui
grossit à chaque requête (le close mesuré plus tôt dans la session, 150.8800048828125,
avait déjà changé). `period="5y"` inclut donc un point non figé, et deux appels à
`/risk` à cinq minutes d'écart rendraient des paramètres différents pour une raison
qui n'a rien de statistique.

**Conséquence pour la v1** : la dernière séance est exclue tant qu'elle n'est pas
close, et la date effectivement utilisée est dans le payload (`as_of`). Un chiffre de
risque qui bouge sans que la donnée du jour soit close est un chiffre faux.

### 4.4 Le portefeuille entier converge

Six positions de `PORTFOLIO_INDEX_MAPPING`, `resolve_quote_ticker` appliqué :

| ticker | quote | séances | fetch | fit | cvg | ω | α | β | α+β | vol ann. | trous |
|---|---|---|---|---|---|---|---|---|---|---|---|
| RIO | RIO | 1252 | 786 ms | 19 ms | 0 | 0.14804 | 0.0662 | 0.8902 | 0.95638 | 31,35 % | 53 |
| EOG | EOG | 1255 | 244 ms | 15 ms | 0 | 0.04008 | 0.0425 | 0.9480 | 0.99051 | 36,33 % | 50 |
| AIXA | AIXA.DE | 1273 | 456 ms | 16 ms | 0 | 0.10273 | 0.0115 | 0.9796 | 0.99105 | 65,49 % | 32 |
| VOXR | VOXR | 1255 | 386 ms | 25 ms | 0 | 0.76550 | 0.1317 | 0.7927 | 0.92440 | 55,31 % | 50 |
| NVDA | NVDA | 1255 | 233 ms | 17 ms | 0 | 0.34456 | 0.0529 | 0.9161 | 0.96892 | 41,96 % | 50 |
| SAP.DE | SAP.DE | 1273 | 474 ms | 15 ms | 0 | 0.20184 | 0.0970 | 0.8470 | 0.94397 | 35,30 % | 32 |

**Le fit est gratuit, le réseau est le coût** : 15–25 ms de calcul contre 233–786 ms
de fetch. Six lignes ≈ **2,6 s séquentiel**, ~800 ms en `asyncio.gather`. Le cache
Redis existant (`ohlcv_daily`) porte déjà l'essentiel.

### 4.5 Ce qui casse en dessous de ~1 000 observations

Même série EOG, tronquée par la fin :

| n | cvg | ω | α | β | α+β | vol ann. |
|---|---|---|---|---|---|---|
| 60 | 0 | 0.02843 | **0.0000** | **1.0000** | **1.00000** | 38,07 % |
| 100 | 0 | 2.33751 | **0.0000** | 0.4646 | 0.46465 | 33,17 % |
| 150 | 0 | 0.00755 | **0.0000** | **1.0000** | **1.00000** | 34,33 % |
| 250 | 0 | 0.00752 | **0.0000** | **1.0000** | **1.00000** | 32,99 % |
| 375 | 0 | 0.91010 | 0.1147 | 0.6255 | 0.74020 | 29,05 % |
| 500 | 0 | 0.81878 | 0.1036 | 0.6406 | 0.74421 | 28,28 % |
| 750 | 0 | 0.49997 | 0.0908 | 0.7333 | 0.82416 | 28,28 % |
| 1000 | 0 | 0.07837 | 0.0479 | 0.9285 | 0.97634 | 35,07 % |
| 1254 | 0 | 0.04008 | 0.0425 | 0.9480 | 0.99051 | 36,32 % |

`convergence_flag = 0` sur **toutes** les lignes, y compris celles où `α = 0` —
c'est-à-dire « aucun effet ARCH », le modèle réduit à une variance qui ne réagit plus
aux chocs. Valeur exacte à n=250 : `α = 7.674253987032144e-10`, `β = 1.0`,
`α+β = 1.0000000007674255`, donc `1-α-β = -7.674253454936775e-10` et **variance
inconditionnelle négative**.

**Le flag de convergence ne peut pas servir de garde-fou.** Il faut tester les
paramètres eux-mêmes.

Cas dégénérés, pour compléter :

| série | cvg | `var_h1` |
|---|---|---|
| rendements constants à 0 | **4** | **0.0** ← un zéro qui n'est pas une mesure |
| quasi-constants (1e-12) | **4** | 3.67e-55 |
| un seul choc | 0 | 0.168 |

Le `0.0` du premier cas est exactement le piège que la doctrine `null ≠ 0` interdit :
il ne dit pas « volatilité nulle », il dit « le fit a échoué ». `cvg != 0` ⇒ `null`.

### 4.6 Les calendriers ne s'alignent pas, et l'alignement coûte 4,5 %

| | séances | absentes de l'intersection |
|---|---|---|
| RIO | 1252 | 18 |
| EOG | 1255 | 21 |
| AIXA.DE | 1273 | 39 |
| VOXR | 1255 | 21 |
| NVDA | 1255 | 21 |
| SAP.DE | 1273 | 39 |

Union 1 292 séances, **intersection 1 234** : **58 dates perdues (4,5 %)** — fériés
US contre fériés XETRA. Une vol *par ligne* n'a pas besoin d'alignement et ne doit
pas le subir. Une matrice de corrélation, si.

Corrélation empirique mesurée sur l'intersection :

|  | RIO | EOG | AIXA | VOXR | NVDA | SAP.DE |
|---|---|---|---|---|---|---|
| **RIO** | 1.000 | 0.326 | 0.193 | 0.247 | 0.275 | 0.047 |
| **EOG** | 0.326 | 1.000 | 0.003 | 0.084 | 0.116 | −0.034 |
| **AIXA** | 0.193 | 0.003 | 1.000 | 0.099 | 0.284 | 0.230 |
| **VOXR** | 0.247 | 0.084 | 0.099 | 1.000 | 0.121 | 0.096 |
| **NVDA** | 0.275 | 0.116 | 0.284 | 0.121 | 1.000 | 0.214 |
| **SAP.DE** | 0.047 | −0.034 | 0.230 | 0.096 | 0.214 | 1.000 |

Portefeuille équipondéré, vol H+1 annualisée :

- somme pondérée (ρ = 1) : **45,37 %**
- corrélation empirique (CCC) : **24,97 %**
- **surestimation de ρ=1 : +81,7 %**

Un agrégat naïf annoncerait presque le double du risque réel. `arch` n'aide pas ici :
il n'a pas de module multivarié.

---

## 5. Hypothèses d'API — `GET /api/v1/portfolio/risk`

### 5.1 Enveloppe

Le module portfolio **n'utilise pas** l'invariant `{source, data, symbol, family}`
des routes ticker : `/summary`, `/macro-context` et `/fx/eurusd` rendent un dict
plat. `/risk` suit le module, pas le ticker.

Dégradation **en 200**, jamais de 500 — une ligne sans historique suffisant ne casse
pas la réponse des cinq autres. Aucune source externe nouvelle : la seule dépendance
donnée est `YFinanceService.get_history`, déjà en place et déjà cachée.

### 5.2 Schéma proposé

```json
{
  "as_of": "2026-08-18",
  "computed_at": "2026-08-19T14:32:11Z",
  "model": {
    "family": "GARCH", "p": 1, "q": 1,
    "mean": "Constant", "dist": "normal",
    "engine": "arch==8.0.0"
  },
  "params": {
    "lookback_period": "5y",
    "return_type": "log",
    "scale": 100,
    "min_sessions": 1000,
    "annualization_factor": 252,
    "horizon": "H+1"
  },
  "positions": [
    {
      "ticker": "EOG",
      "quote_ticker": "EOG",
      "sessions_used": 1254,
      "volatility": {
        "daily_pct": 2.2879,
        "annualized_pct": 36.32
      },
      "garch": {
        "omega": 0.04007594169344737,
        "alpha": 0.042538589190363775,
        "beta": 0.9479682422514248,
        "persistence": 0.9905068314417886,
        "unconditional_annualized_pct": 32.62
      },
      "coverage": {
        "first_session": "2021-08-19",
        "last_session": "2026-08-18",
        "sessions": 1254,
        "gap_count": 50,
        "gaps": ["2021-09-06", "2021-11-25", "..."]
      },
      "degraded_reason": null
    },
    {
      "ticker": "XYZ",
      "quote_ticker": "XYZ",
      "sessions_used": 212,
      "volatility": { "daily_pct": null, "annualized_pct": null },
      "garch": null,
      "coverage": {
        "first_session": "2025-10-12",
        "last_session": "2026-08-18",
        "sessions": 212,
        "gap_count": 9,
        "gaps": ["..."]
      },
      "degraded_reason": "insufficient_history"
    }
  ],
  "portfolio": {
    "volatility": { "daily_pct": null, "annualized_pct": null },
    "degraded_reason": "no_multivariate_model",
    "aligned_sessions": 1234,
    "sessions_dropped_to_align": 58
  }
}
```

### 5.3 Sémantique `null` — six règles, toutes adossées à une mesure du §4

1. **`degraded_reason` nomme la cause, toujours.** Un `null` par historique court
   n'est pas un `null` par fit dégénéré. Vocabulaire fermé, mesuré :

   | valeur | déclencheur | mesure d'origine |
   |---|---|---|
   | `insufficient_history` | `sessions_used < min_sessions` | §4.5 |
   | `fit_not_converged` | `convergence_flag != 0` | §4.5, cas dégénérés |
   | `degenerate_fit` | `α < 1e-6` **ou** `α+β >= 1` | §4.5, n=250 |
   | `source_unavailable` | `get_history` lève | routing existant |
   | `no_multivariate_model` | agrégat portefeuille | §4.6 |

2. **`null` n'est jamais `0`.** Le fit sur série constante rend `var_h1 = 0.0` avec
   `cvg = 4` : ce zéro est un échec, il sort en `null`. Une volatilité de 0 % n'est
   pas un état observable sur une action cotée.

3. **`convergence_flag == 0` n'autorise rien à lui seul.** Les gardes portent sur les
   paramètres (`α`, `α+β`), pas sur le flag. Mesuré : quatre tailles d'échantillon
   annoncent le succès sur un modèle vide.

4. **`unconditional_annualized_pct` est `null` dès que `α+β >= 1`.** La division par
   `1-α-β` est définie jusqu'à 1 exclu et fausse au-delà — à n=250, elle rendrait une
   variance négative. Ne pas écrêter à 1 : un `α+β` mesuré à 0,99051 sur EOG est réel
   et intéressant, c'est `>= 1` qui est le trou. Même logique que `max_roe`.

5. **`coverage.gaps` liste les dates, le front interrompt la courbe.** Même contrat
   que le short interest FINRA. **Aucune interpolation, aucun report de la valeur
   précédente** — un trou de série est une interruption de cotation, pas une séance à
   valeur inconnue qu'on devine. 50 trous sur EOG, 32 sur les allemandes.

6. **`as_of` est la dernière séance *close*, jamais aujourd'hui en cours.** §4.3 : la
   barre du jour bouge entre deux requêtes. `as_of` rend le résultat auditable et
   reproductible ; sans lui, deux appels dans la même minute divergent sans raison
   affichable.

### 5.4 Trois arbitrages à trancher avant d'écrire une ligne

**(a) L'agrégat portefeuille — `null` en v1, ou pas de champ du tout ?**
`arch` ne le produira pas (univarié, vérifié). Trois options : le champ à `null` avec
`no_multivariate_model` (schéma ci-dessus, honnête et stable) ; une CCC en numpy pur
(~20 lignes, la matrice du §4.6 est déjà calculable — mais c'est un modèle de plus à
tester et à défendre) ; ou pas de bloc `portfolio` du tout. **Ce qui est exclu : la
somme pondérée à ρ=1**, mesurée à +81,7 % d'erreur. Recommandation : `null` + raison
en v1, CCC en chantier séparé avec ses propres tests.

**(b) `min_sessions` — la mesure dit 1 000, pas 500.** La consigne demandait ≥ 500 ;
le §4.5 montre qu'à 500 observations `α+β` vaut 0,744 contre 0,991 sur la série
complète. La vol H+1 reste dans un couloir plausible (28–38 %) mais la persistance —
qui pilote tout horizon au-delà de H+1 — n'est pas mesurée, elle est bruitée.
1 000 séances ≈ 4 ans : les six positions actuelles passent toutes. Une valeur plus
basse doit être un choix assumé, pas un défaut.

**(c) 142 Mo pour une récursion à trois paramètres.** `scipy` + `statsmodels`
représentent 98 % du delta d'image et **aucune autre partie du back ne les utilise**.
Le GARCH(1,1) lui-même est une log-vraisemblance et un optimiseur sous contrainte, et
`portfolio_engine.py` est déjà « volontairement SANS dépendance externe, le cœur
testable du module ». Recommandation : ne pas le réécrire — `arch` est la référence
du domaine, testé bien au-delà de ce qu'on écrirait, et le §4.2 montre que sa
récursion est exactement celle qu'on vérifierait à la main. Mais l'arbitrage
« +40 % d'image, +1,25 s de boot » appartient à l'architecte, et il n'est pas
réversible sans casser le payload.

---

## 6. Ce qui n'est pas mesuré

- **Taille absolue de l'image Railway.** Pas de CLI, pas de token sur ce poste. Le
  delta de la couche qui change est mesuré (§2) ; le total demande une ligne du
  build log.
- **Version Python de prod.** Aucun fichier du dépôt ne la fixe (§1). Supposée 3.13
  par cohérence avec le venv, pas constatée.
- **Comportement sous `manylinux2014`.** La rétrogradation numpy/pandas est mesurée
  côté résolveur (§3), pas côté exécution : personne n'a fait tourner le back sur
  pandas 2.3.

## 7. État du poste

`arch==8.0.0`, `scipy==1.18.0`, `statsmodels==0.14.6`, `patsy==1.0.2` sont installés
dans `.venv` pour permettre les mesures. **`requirements.txt` n'a pas été touché**,
aucun fichier applicatif non plus. Retour en arrière :
`pip uninstall -y arch statsmodels patsy scipy`.

**STOP.** Rien d'autre avant validation architecte.
