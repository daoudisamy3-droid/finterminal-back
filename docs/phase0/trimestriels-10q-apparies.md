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

## 6. Résultats

_À écrire après lecture, sans toucher aux §1 à §5._
