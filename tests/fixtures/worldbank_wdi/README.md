# Fixtures Banque mondiale — API Indicators v2 (WDI)

Capturées le **2026-12-28** par de vrais appels, sans clé, User-Agent générique
`FinTerminal-research/1.0` :

| fichier | appel |
|---|---|
| `country.json` | `https://api.worldbank.org/v2/country?format=json&per_page=400` |
| `indicator_<code>.json` | `https://api.worldbank.org/v2/country/all/indicator/<code>?format=json&per_page=20000` |
| `invalid_indicator.json` | `https://api.worldbank.org/v2/country/all/indicator/XX.FAKE?format=json&per_page=20000` (HTTP 200 !) |

**Réduction** (le brut pèse 3,5 à 4 Mo par indicateur) : seules les lignes de
neuf entités sont gardées — FRA, USA, DEU, JPN, SAU, MYS (pays), HIC, WLD, EUU
(agrégats) — et, pour les indicateurs, les années 2015 à 2025. **Le bloc méta
(`page`, `pages`, `total`, `lastupdated`) est celui de la réponse complète,
non retouché** : `total` y vaut 17 556 alors que 99 lignes sont gardées.

`indicator_FI.RES.XGLD.CD.json` et `indicator_FI.RES.TOTL.MO.json` (R149-2b)
sont capturées le **2027-01-01** par le même appel et la même réduction
(`lastupdated` 2026-12-16). Les réserves hors or n'ont **aucun agrégat** à la
source : `EUU`, `HIC` et `WLD` y sont `null` sur les onze années.

**R149-5a — terres, rentes et eau** (capturées le **2027-01-01**, même appel,
même réduction, `lastupdated` 2026-12-16) : `indicator_AG.LND.ARBL.ZS.json`,
`…NY.GDP.TOTL.RT.ZS…`, `…NY.GDP.PETR.RT.ZS…`, `…ER.H2O.INTR.PC…`,
`…ER.H2O.FWST.ZS…`. Les rentes s'arrêtent en 2021 et l'eau en 2022 : les
années suivantes sont des `null` de la source. Le stress hydrique n'a aucun
agrégat et dépasse 100 % (Arabie saoudite 974 % en 2022).

`HIC` (« High income ») est l'un des cinq agrégats dont `countryiso3code` est
VIDE dans les données : il ne se rattache que par `country.id` (`XD`) →
`iso2Code` de `/v2/country`. `FP.CPI.TOTL.ZG` porte une valeur `null` réelle :
États-Unis, 2025.

**R149-4b — la dette détaillée, trimestrielle** (capturées le **2027-01-01**) :
`indicator_DP.DOD.DECT.CR.GG.Z1.json`, `…DECX…`, `…DECF…`, `…DSTC…` (QPSD, appel
ci-dessus **plus `&source=20`**, `lastupdated` 2026-11-13) et
`indicator_DT.DOD.DECT.CD.GG.AR.US.json` (QEDS, **`&source=22`**, 2026-10-30).
Même réduction (neuf entités, méta intacte), trimestres **2023Q1 à 2026Q2**.
Au QEDS, `country.id` porte le code à **trois lettres** (`FRA`) et
`countryiso3code` est vide ; `EMU` (zone euro) est gardée exprès : absente de
`country.json`, elle doit sortir nommée dans `unknown_entities`. La France n'a
ni la part des non-résidents ni celle en devises : `null` à la source.
