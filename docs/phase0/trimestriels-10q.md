# R2-0 — Les trimestres américains lus dans les 10-Q : Phase 0

Ligne R2 de la file, tranchée par Daoudi sur `#408` le 2026-11-20 : **option B**,
les 10-Q officiels **en témoin** de Yahoo, avec un filtre 10-Q strict. Aucune
ligne dans `app/` avant que cette mesure ait tranché.

**Ce protocole (§1 à §5) est commité et poussé AVANT toute lecture.** Les
résultats s'écrivent au §6, sans toucher aux seuils.

## 0. Pourquoi une mesure, et pas un filtre de plus

Le dépôt ne lit, dans les faits XBRL, que les rapports annuels
(`ANNUAL_REPORT_FORMS`, `app/services/xbrl_facts.py`) : un DEF 14A portait le
résultat de Black Diamond Therapeutics **mille fois trop grand**. Ouvrir les
trimestres rouvre cette porte. Trois questions, et une seule est de principe :

1. **L'échelle.** Un 10-Q strict porte-t-il, lui aussi, des chiffres à une autre
   échelle ? (C1, C2)
2. **Le quatrième trimestre.** Aucun 10-Q ne le porte : il ne s'obtient que par
   « année (10-K) moins neuf mois (10-Q) ». Ce calcul tient-il ? (C3)
3. **Le témoin.** Les trimestres des 10-Q recoupent-ils Yahoo là où Yahoo en a,
   et comblent-ils ses trous (EOG, avril-juin 2026) ? (C4, C5)

## 1. Ce qu'on lit

- **Les faits officiels** : l'archive `companyfacts.zip` publiée par la SEC
  (1,43 Go, téléchargée sur le poste le 2026-11-23 pour D14-b), lue hors
  réseau. Archive absente, illisible ou sans membre `CIK*.json` → sortie 3,
  rien d'écrit.
- **Yahoo** : `quarterly_financials` et `quarterly_cashflow` de `yfinance`,
  lus depuis le poste pour le panel du §3, figés ; recoupés sur EOG au MCP
  (`ticker_fundamentals(EOG, period="quarter")`, 2026-11-23 vers 05:00 UTC :
  colonne 2026-06-30 vide au compte de résultat, absente du tableau de flux ;
  2026-09-30 : chiffre d'affaires 8 181 M$, résultat net 2 781 M$, flux
  d'exploitation 3 813 M$).

## 2. Définitions, fixées avant lecture

- **Filtre 10-Q strict** : `form` ∈ {`10-Q`, `10-Q/A`}.
- **Durées** (jours entre `start` et `end`) : trimestre 80–100 ; six mois
  170–195 ; neuf mois 260–285 ; année 350–400 (celle de `xbrl_facts`), cette
  dernière seulement dans `ANNUAL_REPORT_FORMS`.
- **Concepts** : les 16 concepts de flux **monétaires** de `xbrl_facts.CONCEPTS`
  (`period_type` `duration`, `kind` `monetary`), unité `USD`, chaîne us-gaap.
  Par émetteur et concept, le tag retenu est le **premier de la chaîne** qui
  porte au moins un trimestre strict. Les actions et le BPA ne se somment pas
  (`docs/phase0/ttm-non-us.md`) : hors mesure.
- **Dédoublonnage** : par `(start, end)`, on garde le fait du dépôt strict le
  plus récent (`filed`, puis `accn`) — filtre d'abord, dédoublonnage ensuite,
  comme pour l'annuel.
- **Univers** : émetteurs dont `xbrl_facts.profile` rend us-gaap et `USD`, et
  qui ont au moins un trimestre strict déposé depuis le 2025-01-01.
- **Contigu** : le `start` d'une période suit le `end` de la précédente de 0 à
  3 jours ; **même début** : deux `start` à 3 jours au plus.
- **Concordant** : `|a − b| ≤ 1 %` de `max(|a|, |b|)`, ou `|a − b| ≤ 1` (deux
  zéros, arrondis à l'unité).
- **Échelle** : `|a / b|` dans [900 ; 1 100] ou dans [1/1 100 ; 1/900].

## 3. Les mesures

**M1 — couverture (information).** Part de l'univers dont `revenues` et
`net_income` ont un trimestre strict direct pour chacun des quatre derniers
trimestres contigus.

**M2 — cohérence interne des 10-Q (C1, C2).** Triplets `(Q1, Q2, Q3)` de
trimestres stricts contigus, avec un neuf-mois strict de même début que Q1 et
de même fin que Q3. Comparés : `Q1+Q2+Q3` contre le neuf-mois. Et pour chaque
`Qi`, `Qi` contre `neuf-mois − les deux autres` : une **échelle** sur l'un des
trois classe le triplet « échelle ».

**M3 — ce que le filtre écarte (information).** Les faits trimestriels
(80–100 jours) déposés hors 10-Q, par formulaire ; parmi eux, ceux qui
recouvrent une période déjà portée par un 10-Q strict, et combien sont à une
**échelle** de lui.

**M4 — le quatrième trimestre (C3).** `Q4 = année (10-K) − neuf mois (10-Q)`
quand l'année et le neuf-mois ont même début et que le reste fait 80–100
jours. Témoin : un fait trimestriel de mêmes bornes, déposé dans un **10-K**
(les notes « données trimestrielles » d'avant 2021). Compté aussi : la part
des années où le calcul est impossible faute de neuf-mois.

**M5 — Yahoo (C4, C5).** Panel des titres américains suivis dans les lots 13 :
**EOG, CRWD, TMDX, TTAN, KEX, RS, MPWR, ARDX**. Six concepts mis en regard :
`revenues` ↔ `Total Revenue`, `net_income` ↔ `Net Income`, `operating_income` ↔
`Operating Income`, `pretax_income` ↔ `Pretax Income`, `operating_cash_flow` ↔
`Operating Cash Flow`, `capex` ↔ `− Capital Expenditure`. Valeur 10-Q d'un
trimestre, dans cet ordre : **directe** (trimestre strict) ; sinon **calculée**
par différence de cumuls stricts de même début (six mois − trois mois, neuf
mois − six mois) — les flux de trésorerie d'un 10-Q sont des cumuls ; sinon
**calculée** par M4 pour un quatrième trimestre. Appariement sur la date de fin
(Yahoo date la colonne à la fin du trimestre ; écart de 0 à 7 jours admis).

## 4. Les critères

| | critère | seuil |
|---|---|---|
| C1 | émetteurs ayant au moins un triplet « échelle » | ≤ 1 % des émetteurs qui ont un triplet |
| C2 | triplets concordants (`Q1+Q2+Q3` = neuf mois) | ≥ 95 % |
| C3 | Q4 calculés concordants avec leur témoin 10-K | ≥ 95 %, sur 200 témoins au moins (sinon « non tranché ») |
| C4 | EOG, trimestre au 2026-06-30 : `revenues`, `net_income`, `operating_cash_flow` servis par les 10-Q | les trois |
| C5 | paires 10-Q ↔ Yahoo concordantes sur le panel | ≥ 90 %, sur 100 paires au moins ; directes et calculées comptées à part |

## 5. Ce que chaque issue décide

- **C1, C2 et C5 passent** → R2-1 `PRÊT` : un module pur qui rend la série
  trimestrielle 10-Q stricte, chaque valeur marquée `reported` ou `derived`
  (avec l'opération), servie **à côté** de Yahoo, jamais à sa place. Le
  quatrième trimestre n'y entre que si **C3** passe ; sinon il reste `null`
  avec sa raison.
- **C1 tombe** → le filtre strict ne suffit pas : R2 se clôt sur l'option A
  (Yahoo seul), mesure à l'appui, sans code.
- **C2 ou C5 tombe sans C1** → R2-1 reste `BLOQUÉ` : les divergences
  s'examinent une à une (§6) avant tout code.
- **C4** ne bloque rien : il dit si le témoin apporte quelque chose à
  Daoudi aujourd'hui.

Rejouer :

```
python -m scripts.measure_trimestriels_10q --archive mesures/companyfacts.zip --yahoo   # lit, fige
python -m scripts.measure_trimestriels_10q                                              # relit le figé
```

## 6. Résultats

*(écrits après la lecture)*
