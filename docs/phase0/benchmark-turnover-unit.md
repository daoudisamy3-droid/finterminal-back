# L'unité de `holdings_turnover` — la mesure

**Date : 2026-10-04.** `yfinance` 0.2.66, Python 3.13.15, réseau réel, aucun
mock, aucune valeur recopiée d'une documentation tierce.

**La question.** `/api/v1/portfolio/benchmark/composition` servait
`holdings_turnover: 0.32950002` en **nombre nu**, sans `unit`, alors que le
bloc `fees` juste à côté en porte un. Rien ne disait si `0.3295` valait
**32,95 %** ou **0,33 %** — un facteur 100, la classe de défaut déjà payée sur
les cotations en pence (`docs/pence-total-return.md`) et déjà traitée sur les
frais (`docs/benchmark-isdw-composition.md` §3).

**Le verdict, d'abord : `unit = "fraction"`.** `0.32950002` vaut **32,95 %**.
Ce n'est pas une déduction de vraisemblance : c'est la ligne amont qui sert
ailleurs des valeurs **supérieures à 1** (§3), ce qui exclut les deux lectures
concurrentes d'un coup.

---

## 1. D'OÙ VIENT LA VALEUR, exactement

| quoi | où |
|---|---|
| l'appel | `yf.Ticker(symbol).funds_data.fund_operations` |
| l'extraction | `app/services/yfinance_service.py:722` → `_fund_operation(data.fund_operations, symbol, "Annual Holdings Turnover")` |
| le lecteur de ligne | `app/services/yfinance_service.py:75` (`_fund_operation`) |
| la mise en forme | `app/services/benchmark_composition.py:547` (`build_composition`), unité déclarée ligne 253 |

Le libellé de ligne lu est **exactement** `Annual Holdings Turnover`, et la
colonne lue est celle **nommée d'après le symbole** — jamais `Category
Average`, jamais une position. Le `source` servi dans le payload le nomme :
`yfinance.funds_data.fund_operations:Annual Holdings Turnover`.

`fund_operations` d'`ISDW.L`, relevé **entier** :

| ligne | `ISDW.L` | `Category Average` |
|---|---:|---:|
| Annual Report Expense Ratio | 0.006 | `<NA>` |
| **Annual Holdings Turnover** | **0.32950002** | **`<NA>`** |
| Total Net Assets | 220805.7 | 220805.7 |

(`0.32950002` et non `0.3295` : même signature de `float32` élargi que
`healthcare = 0.122600004`.)

---

## 2. Y A-T-IL DEUX LECTURES DU MÊME FAIT, EN DEUX UNITÉS ? — NON

C'est le point où ce champ **diffère** des frais, et il fallait le mesurer
avant de copier le raisonnement des frais.

### 2.1 Sur le benchmark : aucun second témoin

```
ISDW.L .info["annualHoldingsTurnover"]  -> <ABSENT>   (la clé n'existe pas)
ISDW.L .info["netExpenseRatio"]         -> 0.6        (le témoin de FRAIS, lui, est là)
ISDW.L .info  — toutes les clés contenant "turnover" -> {}
```

Le piège des frais — **le même fait en deux unités sur le même symbole** — ne
se reproduit donc **pas** sur la rotation. Il n'y a rien à confronter.

### 2.2 Et le partage est SYSTÉMATIQUE : ETF ↔ fonds commun

24 fonds relevés. Les deux lectures ne sont jamais présentes ensemble :

| `quoteType` | `fund_operations:Annual Holdings Turnover` | `.info["annualHoldingsTurnover"]` | n |
|---|---|---|---:|
| `ETF` | **servi** | **ABSENT** | 15 / 15 |
| `MUTUALFUND` | `<NA>` | **servi** | 9 / 9 |

Aucun des 24 symboles ne porte les deux. **Aucune confrontation à facteur 100
n'est possible sur un même fonds** — ni dans un sens, ni dans l'autre.

### 2.3 Mais les deux lectures sont sur la MÊME échelle

C'est ce qui permet de les croiser quand même, d'un fonds à l'autre :

```
.info  VFINX (Vanguard 500 Index)        0.02     <-- indiciel large
fund_operations  VOO (Vanguard S&P 500)  0.02     <-- indiciel large, MÊME indice
.info  PTTRX (PIMCO Total Return)        4.97     <-- obligataire actif
fund_operations  BOND (PIMCO Active Bond) 4.35    <-- obligataire actif, MÊME gérant
```

Deux paires, deux gérants, deux chemins de lecture, et les valeurs se
superposent. Si l'une des deux lectures était en pourcentage, l'écart serait de
100 entre les paires. Il est de ~1.

**Note pour qui rouvrira ce dossier :** un seul `.info` porte DEUX unités, et
c'est celui des **frais** — `annualReportExpenseRatio` (fraction) et
`netExpenseRatio` (pourcentage), mesurés ensemble sur 9 fonds communs :

```
PTTRX  annualReportExpenseRatio=0.0052  netExpenseRatio=0.52
FCNTX  annualReportExpenseRatio=0.0074  netExpenseRatio=0.74
VFINX  annualReportExpenseRatio=0.0014  netExpenseRatio=0.14
```

Le facteur 100 est exact à chaque fois. Le piège des frais est donc confirmé
sur 9 fonds de plus — et il reste propre aux frais.

---

## 3. CE QUI TRANCHE : la même ligne sert des valeurs > 1

`fund_operations`, ligne `Annual Holdings Turnover`, **15 ETF**, colonne du
fonds puis colonne `Category Average` :

| symbole | catégorie Yahoo | fonds | `Category Average` |
|---|---|---:|---:|
| VOO | Large Blend | 0.02 | 0.9461 |
| VTI | Large Blend | 0.03 | 0.9461 |
| SPY | Large Blend | 0.03 | 0.9461 |
| QQQ | Large Growth | 0.0 | 0.6156 |
| UVXY | Trading--Miscellaneous | 0.0 | `<NA>` |
| DBMF | Systematic Trend | 0.0 | 1.0842 |
| HYG | High Yield Bond | 0.22 | 0.7432 |
| TQQQ | Trading--Leveraged Equity | 0.25 | `<NA>` |
| **ISDW.L** | *(aucune)* | **0.32950002** | **`<NA>`** |
| ARKK | Mid-Cap Growth | 0.43 | 0.9136 |
| AGG | Intermediate Core Bond | 0.62 | 1.2448 |
| JNK | High Yield Bond | 0.78 | 0.7432 |
| **KMLM** | Systematic Trend | **2.51** | 1.0842 |
| **BOND** | Intermediate Core-Plus Bond | **4.35** | **1.6444** |
| **BIL** | Ultrashort Bond | **6.35** | 0.6276 |

### 3.1 Trois fonds dépassent 1 → ce n'est PAS une part de 1

`BIL = 6.35`, `BOND = 4.35`, `KMLM = 2.51`. Une grandeur qui atteint 6,35 n'est
pas bornée par 1. **La lecture « une part de 1 » est éliminée par la mesure**,
et avec elle tout invariant `<= 1` qu'un test aurait pu écrire.

Et il n'y a même pas besoin de descendre au fonds : la colonne `Category
Average` de **Intermediate Core-Plus Bond** vaut **1.6444**. Une *moyenne* de
catégorie à 1,64 interdit une échelle plafonnée à 1.

### 3.2 La lecture « pourcentage » est éliminée par les deux bouts

Si `0.3295` signifiait 0,33 %, alors sur la même ligne :

- **`BIL = 6,35 %`.** BIL est le SPDR Bloomberg 1-3 Month T-Bill ETF : ses
  titres ont 1 à 3 mois de maturité, donc le portefeuille se renouvelle
  intégralement **au moins 4 fois par an** par simple échéance. 6,35 % est
  mécaniquement impossible ; 635 % se tient.
- **`Ultrashort Bond` en moyenne de catégorie = 0,63 %.** Même objection, sur
  une catégorie entière.
- **`VOO = 0,02 %`.** Un fonds qui renouvelle 0,02 % par an garde ses titres
  **5 000 ans**. En fraction, 0,02 = **2 % par an**, ce que Vanguard publie
  pour ce fonds.

Les deux lectures ne survivent pas ensemble, et c'est la lecture en fraction
qui survit aux deux bouts de l'échelle.

### 3.3 Le témoin interne : la MÊME DataFrame est en fractions

La ligne voisine, `Annual Report Expense Ratio`, est mesurable contre des
valeurs publiques indiscutables :

| symbole | `fund_operations` | frais réellement publiés |
|---|---:|---|
| SPY | 0.000945 | 0,0945 % |
| VOO | 0.00029999999 | 0,03 % |
| ARKK | 0.0075 | 0,75 % |
| BIL | 0.0013529999 | 0,1353 % |

Chaque fois, `valeur × 100 = pourcentage publié`. **La DataFrame entière est en
fractions**, une seule convention, et la ligne de rotation n'en sort pas.

### 3.4 Repère externe par fonds, pour rejouer

Rotations servies, converties en pourcentage, contre ce que les émetteurs
publient :

| fonds | servi | = | ordre de grandeur publié |
|---|---:|---|---|
| VOO / VTI / SPY / FXAIX | 0.02–0.03 | 2–3 % | quelques % (indiciels larges) |
| FCNTX (Fidelity Contrafund) | 0.29 | 29 % | ~30 % |
| AGTHX (Growth Fund of America) | 0.32 | 32 % | ~30 % |
| PTTRX (PIMCO Total Return) | 4.97 | 497 % | plusieurs centaines de % |
| BIL (T-Bill 1-3 mois) | 6.35 | 635 % | plusieurs centaines de % |

L'étalement va de 2 % à 635 %, soit un facteur **~300**. Cet étalement n'existe
que dans la lecture en fraction ; en pourcentage il décrirait un univers de
fonds qui ne négocient quasiment jamais.

---

## 4. LA CONTRADICTION avec le dossier existant — la colonne `Category Average`

Le brief et `docs/benchmark-isdw-composition.md` posaient que `Category
Average` « vaut `null` sur le turnover », en demandant de le vérifier. **Vérifié
— et ce n'est vrai que d'ISDW.L.**

```
ISDW.L   Annual Holdings Turnover / Category Average -> <NA>
SPY      Annual Holdings Turnover / Category Average -> 0.9461
BOND     Annual Holdings Turnover / Category Average -> 1.6444
```

Elle est **renseignée sur 12 des 15 ETF relevés**. Les 3 vides sont `ISDW.L`,
`TQQQ` et `UVXY`.

**La cause n'est pas la ligne, c'est le fonds.** ISDW.L n'a **aucune catégorie**
chez Yahoo — déjà mesuré : `fund_overview.categoryName` est `null` et
`.info.category` est absent (§1.3 du dossier de décision). Sans catégorie, pas
de moyenne de catégorie. `SPY`, `VOO` et `VTI` sont tous trois en `Large Blend`
et partagent exactement `0.9461`, ce qui confirme que la colonne est bien un
agrégat par catégorie — pas un artefact.

**Conséquence sur la décision : aucune.** La colonne reste **non lue**
(`_fund_operation` la refuse par son nom) — mais pour la **bonne raison** : sur
ISDW.L il n'y a rien à y lire, et la seule valeur qu'elle y rend est l'artefact
de `Total Net Assets`. Le motif servi dans `refused_fields["category_average"]`
a été corrigé pour dire cela, au lieu d'imputer à la colonne un vide qui vient
du fonds.

**Ce que cette correction ne fait pas :** elle ne rouvre pas `net_assets`. La
preuve d'artefact sur `Total Net Assets` est inchangée et même renforcée — la
colonne se révèle capable de servir de vraies moyennes, ce qui rend d'autant
plus anormal qu'elle recopie le fonds à l'identique sur cette ligne précise.

---

## 5. CE QUE LE PAYLOAD SERT MAINTENANT

Sur le modèle exact de `fees`, même forme, même vocabulaire d'unité, même
nommage de la ligne source :

```json
"holdings_turnover": {
  "turnover": 0.32950002,
  "turnover_pct": 32.950002,
  "unit": "fraction",
  "source": "yfinance.funds_data.fund_operations:Annual Holdings Turnover",
  "note": "FRACTION : 0,3295 = 32,95 % … elle y sert des valeurs SUPÉRIEURES à 1 …"
}
```

`shape_version` passe de **`v1` à `v2`** : un scalaire et un objet ne se lisent
pas de la même façon.

Trois choses sont servies **exprès** :

1. **`unit` et `source` restent remplis quand `turnover` est `null`** — ils
   décrivent le CHAMP, pas la valeur. Même règle que `fees`, y compris dans le
   squelette d'`unavailable()`.
2. **`note` dit que la fraction n'est PAS bornée par 1**, avec le 6,35 mesuré.
   Sans cela, le prochain lecteur écrit un `<= 1` et le fait sauter sur le
   premier fonds obligataire.
3. **`note` dit qu'il n'y a pas de jumeau en pourcentage**, pour que personne
   n'aille chercher dans `.info` un second témoin qui n'existe pas — et pour
   que l'apparition éventuelle de `annualHoldingsTurnover` sur ISDW.L soit
   traitée comme un fait nouveau. Un test `network` la surveille.

**Aucun appel réseau supplémentaire.** La valeur était déjà extraite ; seule sa
mise en forme change. `.info` n'est pas appelé — pour la raison déjà
documentée sur les frais (mode de panne dégradé) et parce qu'il n'y a, ici,
rien à y prendre.

---

## 6. CE QUE CES MESURES CONTREDISENT DANS LE BRIEF

1. **Il n'y a PAS « plusieurs lectures du même fait dans des unités
   différentes »** pour la rotation (§2). Le brief l'envisageait comme la
   preuve la plus directe ; elle n'existe pas, et aucun symbole des 24 ne
   permet la confrontation. C'est l'inter-fonds qui a tranché, seul.
2. **« `Category Average` vaut `null` sur le turnover » est faux en général**
   (§4) : vrai sur ISDW.L, faux sur 12 des 15 ETF. Le brief demandait de le
   vérifier plutôt que de le supposer — bien vu, et la généralisation du
   dossier existant était à corriger.
3. **« une part de 1 (32,95 %) ou un multiple (0,33×) » pose une fausse
   alternative** : 32,95 % et 0,3295× sont le MÊME nombre. L'ambiguïté réelle
   était fraction (32,95 %) contre pourcentage (0,33 %), et c'est elle qui a
   été levée. Le critère que le brief proposait — « si un fonds sert > 1,
   l'unité ne peut pas être une part de 1 » — reste le bon critère, et il
   discrimine bien : il élimine l'échelle bornée.
4. **Le cas `unit: null` + `unit_unavailable_reason` n'a pas été utilisé.** La
   mesure tranche ; servir un refus ici aurait été se couvrir, pas être
   prudent.

---

## 7. REJOUER

```bash
python -m pytest tests/test_benchmark_composition_network.py -m network \
    -k "turnover or witness"
```

Relevé complet, tel qu'il a été produit :

```python
import yfinance as yf, pandas as pd
ROW = "Annual Holdings Turnover"
for s in ["ISDW.L","VOO","VTI","SPY","QQQ","TQQQ","UVXY","ARKK","HYG","JNK",
          "AGG","DBMF","KMLM","BOND","BIL"]:
    df = yf.Ticker(s).funds_data.fund_operations
    f = df.loc[ROW, s]; c = df.loc[ROW, "Category Average"]
    print(s, None if pd.isna(f) else float(f), None if pd.isna(c) else float(c))
for s in ["VFINX","VTSAX","FXAIX","SWPPX","TRBCX","DODGX","FCNTX","AGTHX","PTTRX"]:
    print(s, yf.Ticker(s).info.get("annualHoldingsTurnover", "<ABSENT>"))
```

Les 24 valeurs sont recopiées dans `tests/test_benchmark_composition.py`
(`TURNOVER_BY_FUND`, `INFO_TURNOVER_BY_FUND`), où elles servent de PREUVE de
l'unité et non de fixture de calcul : un test les relit et refait le
raisonnement de §3.
