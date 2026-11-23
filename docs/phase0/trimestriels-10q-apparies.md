# R2-0b — Les trimestres 10-Q contre Yahoo, postes appariés d'avance : Phase 0

Suite de R2-0 (`docs/phase0/trimestriels-10q.md`, `#489`). R2-0 a fait tomber
C5 (86,82 % d'accord avec Yahoo, seuil 90 %) et a montré, **après coup**, que
les 29 écarts tenaient à des postes différents, jamais à une échelle. Une règle
lue après coup ne se valide pas sur les titres qui l'ont dictée : cette mesure
fixe l'appariement **d'avance** et se joue sur un **panel disjoint**.

**Ce protocole (§1 à §5) est commité et poussé AVANT toute lecture.** Les
résultats s'écrivent au §6, sans toucher aux seuils.

## 1. Ce qu'on lit

- **Les faits officiels** : la même archive `companyfacts.zip` que R2-0
  (1,43 Go, téléchargée sur le poste le 2026-11-23), lue hors réseau ; seuls
  les membres `CIK<n>.json` du panel sont ouverts. Archive absente, illisible,
  ou membre du panel manquant → sortie 3, rien d'écrit.
- **Yahoo** : `quarterly_financials` et `quarterly_cashflow` de `yfinance`, lus
  depuis le poste pour le panel du §2, figés avec les faits dans
  `docs/phase0/trimestriels-10q-apparies-brut.json`. Une lecture vide → sortie
  3, rien d'écrit.

## 2. Panel, fixé avant lecture

Disjoint de R2-0 (EOG, CRWD, TMDX, TTAN, KEX, RS, MPWR, ARDX). **NAVN**, seul
titre américain de la liste de suivi de Daoudi absent de R2-0, puis **une
grande capitalisation par secteur GICS**, sans tri sur la qualité supposée des
données — la banque comprise, quoi qu'elle coûte au résultat :

| secteur | titre |
|---|---|
| Technologie | MSFT |
| Santé | JNJ |
| Énergie | XOM |
| Consommation de base | PG |
| Consommation discrétionnaire | HD |
| Industrie | CAT |
| Matériaux | NUE |
| Services publics | NEE |
| Immobilier | PLD |
| Communication | VZ |
| Finance | JPM |

Douze titres. Aucun n'est remplacé après lecture ; un titre sans membre dans
l'archive fait sortir en 3.

## 3. Appariement des postes, fixé avant lecture

Les définitions de R2-0 §2 (filtre 10-Q strict, durées, chaîne de tags,
dédoublonnage, contiguïté, concordance à 1 % ou 1 unité, échelle) sont reprises
**sans changement**, par import du script de R2-0.

| concept 10-Q | ligne Yahoo | changement contre R2-0 |
|---|---|---|
| `revenues` | `Total Revenue` | aucun |
| `net_income` | `Net Income` | aucun |
| `operating_income` | `Total Operating Income As Reported` | **la ligne « as reported »**, jamais `Operating Income` (retraité par Yahoo, R2-0 §6.3) ; ligne absente chez Yahoo → pas de paire, comptée « absente », **aucun repli** |
| `pretax_income` | `Pretax Income` | aucun |
| `operating_cash_flow` | `Operating Cash Flow` | aucun |
| `capex` | — | **hors comparaison** : le tag 10-Q et la ligne Yahoo ne couvrent pas le même périmètre (logiciel capitalisé, puits seuls ; R2-0 §6.3) |

Valeur 10-Q d'un trimestre, dans cet ordre :

- **déclarée** (`reported`) : un trimestre strict direct ;
- **calculée par cumuls** (`derived_ytd`) : six mois − trois mois, neuf mois −
  six mois, de même début ;
- **jamais de quatrième trimestre calculé** (R2-0, C3 tombé) : un trimestre que
  seuls l'année et le neuf-mois donneraient n'est pas apparié, il est compté
  « Q4 exclu ».

**Refus d'échelle** (R2-0 §6.1) : un trimestre déclaré qui appartient à un
triplet classé « échelle » par M2 de R2-0 est refusé, jamais corrigé ; il n'est
pas apparié et il est compté. Appariement sur la date de fin, 0 à 7 jours
d'écart, comme R2-0.

## 4. Les critères

| | critère | seuil |
|---|---|---|
| A1 | paires **déclarées** concordantes | ≥ 90 %, sur 100 paires au moins (sinon « non tranché ») |
| A2 | paires **calculées par cumuls** concordantes | ≥ 90 %, sur 40 paires au moins (sinon « non tranché ») |
| A3 | paires à une échelle de mille de Yahoo, tous modes | 0 |

Comptés en information, sans seuil : les paires par titre et par concept, les
lignes Yahoo absentes, les trimestres refusés pour échelle, les Q4 exclus.

## 5. Ce que chaque issue décide

- **A1 et A3 passent** → R2-1 `PRÊT` : module pur, trimestres 10-Q déclarés
  servis **à côté** de Yahoo, recoupés par leur neuf-mois, refusés s'ils sont
  à l'échelle, Q4 `null` avec sa raison. Les trimestres **calculés par cumuls**
  n'y entrent que si **A2** passe ; sinon `null` avec leur raison.
- **A3 tombe** → une échelle passe le refus de R2-0 §6.1 : R2-1 reste
  `BLOQUÉ`, la paire s'examine avant tout code.
- **A1 tombe** → deux mesures disent que le témoin 10-Q ne recoupe pas Yahoo,
  même postes appariés : R2-1 ne se code pas ; R2 revient à l'option A de
  `#408` (Yahoo seul), et Daoudi en est informé sur le ticket.
- **A1 non tranché** (moins de 100 paires) → R2-1 reste `BLOQUÉ`, le panel
  s'élargit dans un protocole neuf.

Rejouer :

```
python -m scripts.measure_trimestriels_10q_apparies --archive mesures/companyfacts.zip --yahoo   # lit, fige
python -m scripts.measure_trimestriels_10q_apparies                                              # relit le figé
```

## 6. Résultats — lus le 2026-11-23 vers 05:36 UTC, depuis le poste

Protocole poussé avant lecture (`e0eb53f`). Les douze membres du panel lus dans
l'archive, Yahoo lu pour les douze. Gel :
`docs/phase0/trimestriels-10q-apparies-brut.json` ; synthèse :
`docs/phase0/trimestriels-10q-apparies.json`. La lecture a été jouée **deux
fois** (la seconde pour ajouter le §6.2) : mêmes paires, mêmes verdicts, et le
rejeu hors réseau rend les mêmes nombres.

| | mesuré | seuil | verdict |
|---|---|---|---|
| A1 | paires déclarées : **139 concordantes sur 142, 97,89 %** | ≥ 90 % sur 100 | **tient** |
| A2 | paires calculées par cumuls : **25 sur 25** | ≥ 90 % sur 40 | **non tranché** (25 paires) |
| A3 | paires à une échelle de mille | 0 | **tient** (0) |

En information : 44 trimestres Yahoo tombent sur un Q4 exclu, 4 lignes Yahoo
manquent (`Total Operating Income As Reported` absente pour JNJ, XOM, NUE,
JPM — **aucun repli**, comme fixé), 0 trimestre refusé pour échelle, et
**69 trimestres Yahoo sans valeur 10-Q** (§6.2).

**Verdict du §5 : A1 et A3 tiennent → R2-1 `PRÊT`**, trimestres déclarés
seulement ; A2 non tranché → les trimestres calculés par cumuls restent `null`
avec leur raison.

### 6.1 Les trois paires divergentes

Toutes sur **XOM, chiffre d'affaires** (2025-09-30, 2026-06-30, 2026-09-30) :
le 10-Q dépasse Yahoo de 1,49 à 2,66 Md$ (1,3 % à 2,4 %). Le tag `Revenues`
d'Exxon est son « total revenues and other income » (quote-part des sociétés
mises en équivalence comprise) ; Yahoo sert les ventes seules. Le même poste
qu'EOG dans R2-0 (§6.3) : **deux pétrolières sur deux**, jamais une échelle.

### 6.2 Lu après coup, hors critères : la règle « un seul tag » rate les grands comptes

Les 69 trimestres sans valeur 10-Q ne sont pas des trous de la SEC. La règle
de R2-0 §2, reprise ici sans changement — **un seul tag par concept, le
premier de la chaîne qui porte un trimestre** — retient `Revenues` pour MSFT,
JNJ, HD, NUE, NEE et JPM, alors que ce tag **s'est tu en 2010-2014** (MSFT :
dernier trimestre au 2010-12-31) ; ces émetteurs déclarent depuis sous le tag
ASC 606. Idem pour CAT (`NetIncomeLoss` muet depuis 2011). Le chiffre
d'affaires, le poste le plus lu, n'a donc été mesuré que sur 6 titres sur 12.

`xbrl_facts.concept_series` ne fait pas cette erreur pour l'annuel : il
**coalesce par période** (le premier tag qui couvre une année la garde). Lu de
la même façon, par trimestre (`coalesced`, dans le gel) : **162 paires
déclarées concordantes sur 168 (96,4 %)**, 27 calculées sur 27, 0 échelle, 34
trimestres sans valeur (NEE et PLD : l'archive s'arrête au 2026-03-31 pour les
cinq postes). Les 6 écarts sont tous le **chiffre d'affaires** : XOM (§6.1),
JPM au 2026-06-30 (`RevenuesNetOfInterestExpense` 57,3 contre 52,9 Md$), NEE
deux fois (`RevenueFromContractWithCustomerIncludingAssessedTax`, 7,4 contre
8,0 Md$ : le tag ASC 606 ne couvre pas tout le chiffre d'affaires d'un
service public régulé).

Ce n'est **pas** un critère : il a été lu après les verdicts. Il dit ce que
R2-1 doit faire et rejouer :

- **coalescer par trimestre**, comme l'annuel, et nommer le tag de chaque
  valeur ;
- rejouer ce gel comme jeu de test (168 paires, 162 concordantes) ;
- le chiffre d'affaires 10-Q n'est pas « le » chiffre d'affaires de Yahoo pour
  les pétrolières, les banques et les services publics : servi à côté, avec son
  tag, jamais présenté comme le même nombre.

### 6.3 Ce que la mesure décide

- **R2-1 `PRÊT`** (§5) : trimestres 10-Q **déclarés**, coalescés par trimestre
  (§6.2), recoupés par leur neuf-mois et refusés s'ils sont à l'échelle (R2-0
  §6.1), servis **à côté** de Yahoo avec leur tag ; calculés par cumuls `null`
  (A2 non tranché) ; Q4 `null` (R2-0, C3).
- Pour Daoudi : EOG au 2026-06-30, trimestre que Yahoo n'a pas, est dans le
  10-Q (résultat net 2 724 M$, R2-0 §6, C4).
