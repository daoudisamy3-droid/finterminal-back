# R116 / S10-1 — vérifier les clôtures du fonds par une SECONDE source

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la mesure. **Les critères ci-dessous sont écrits et poussés AVANT la première
requête à un second fournisseur.**

## Ce qui est à vérifier, et ce qui ne l'est pas

Le fonds fictif valorise ses lignes avec les clôtures de **yfinance seul**
(`FundBookService.series_for` → `self.yfinance.get_history`). Le test qui porte
le nom de S10 — `tests/test_fund_valuation_check.py` — recalcule hors base
l'arithmétique de `_append_valuation`
(`value_eur = quantity × close_native × fx_rate_to_eur`). Il contrôle donc le
**calcul**, pas la **source**. Recalculer sa propre arithmétique ne révèle
aucune erreur de fournisseur : c'est le faux vert que le dépôt proscrit
partout. S10 demande l'IPV d'un fonds, c'est-à-dire **deux fournisseurs
confrontés sur la même clôture**.

## Deux faits établis AVANT de commencer, et ils bornent le lot

**1. Le livre du fonds est VIDE.** Relu au MCP le 2026-12-21 : `fund_book` sert
`lines: []`, `fund_proposals` sert `proposals: []`, et `/health` donne
`fund_valuation.unavailable_reason: "no_rows"` avec
`rows_expected.count: 0`. Il n'y a donc **aucune clôture du fonds à vérifier
aujourd'hui**. Ce n'est pas une raison de reporter le lot, c'est la raison de
le faire maintenant : **un contrôle qui n'existe qu'une fois les positions
prises est un contrôle que personne n'a jamais vu fonctionner.** La
conséquence sur la méthode est en revanche stricte — le panel de mesure ne
peut pas être le livre, il sera fait de symboles que le fonds POURRAIT tenir.

**2. FMP ne sert pas les clôtures quotidiennes sur le plan souscrit.** Mesuré
en production le 2026-09-18 sur sept symboles à cache froid par construction
(`app/routing.py`, la table de l'ordre des chaînes) : **`ohlcv` (1day) servi
0 fois sur 7**, pendant que `analyst_estimates` en servait 2 — donc la clé est
valide et le quota n'est pas épuisé, c'est le plan qui n'ouvre pas ce couple.
Ce chiffre n'est pas re-mesuré ici, il est **repris**. La chaîne `ohlcv` étant
`yfinance → fmp → twelvedata` (US) et `yfinance → twelvedata` (international),
**il ne reste qu'un seul second fournisseur réel : TwelveData.** Le lot est
donc une confrontation à deux, pas à trois, et sa faisabilité tient
entièrement à ce fournisseur — d'où C1.

## Le panel

Les symboles que le fonds pourrait tenir, c'est-à-dire ceux dont le terminal
sert déjà une série : le **portefeuille** (`app/config_portfolio.py`) et la
**liste de suivi**. Treize lignes, trois places et deux devises au moins, ce
qui est le point : une IPV qui ne marche que sur les titres américains ne
couvre pas un livre qui porte `AIXA.DE` et `ISDW.L`.

Fenêtre : les **30 dernières séances closes**, bornées comme `series_for` les
borne (jamais la bougie en cours).

## Les critères, écrits avant

- **C1 — faisabilité, et elle se mesure par symbole.** TwelveData sert une
  clôture quotidienne exploitable pour **au moins 8 des 13 symboles** du
  panel. En dessous, l'IPV ne peut pas exister pour la majorité d'un livre
  réaliste, et le lot se clôt sur ce compte sans servir de contrôle. **Et
  quelle que soit l'issue, un symbole sans second fournisseur doit être
  NOMMÉ** : `ipv` sort alors un `unavailable_reason`, jamais un silence qui se
  lirait comme un accord.
- **C2 — la séparation existe.** Sur les symboles servis par les deux, la
  distribution des écarts en points de base doit permettre de poser un seuil
  qui sépare l'arrondi et l'effet de place de l'erreur de source. Le seuil
  n'est pas fixé ici — le fixer avant de voir la distribution serait inventer
  un chiffre — mais **le critère est qu'une séparation soit visible** :
  médiane et p95 sont rapportées, et si la distribution est continue sans
  palier, **aucun seuil n'est posé** et le contrôle sert l'écart mesuré au
  lieu d'un verdict.
- **C3 — le contrôle attrape ce pour quoi il existe.** Trois erreurs plantées
  dans la clôture de référence doivent être signalées : un **facteur 10**, un
  **facteur 100** (le piège de la sous-unité, déjà rencontré sur `Adj Close`),
  et un **prix figé** — la même clôture reportée d'une séance à l'autre. Un
  contrôle qui ne les attrape pas n'est pas un contrôle.
- **C4 — le budget tient.** Le panel est lu sous **300 s**, et le nombre
  d'appels à TwelveData est compté et rapporté, pour que le coût d'un passage
  quotidien soit connu avant d'être inscrit dans un job.

## Ce que ce lot NE fait pas

- **Aucun verdict, et aucune correction.** Un désaccord est une **mesure**, pas
  un arbitrage : on ne remplace jamais la clôture du fonds par celle du second
  fournisseur, et on ne « choisit » pas la bonne. Le fonds garde sa source,
  l'écart est servi à côté.
- **`null` n'est pas `0`.** Une séance qu'un seul fournisseur sert n'a pas un
  écart nul : elle n'a **pas d'écart**.
- **Aucun report.** Un prix figé se signale, il ne se lisse pas.
- **Pas de troisième fournisseur ajouté dans ce lot.** Si C1 échoue, le
  constat est servi tel quel ; aller chercher une source hors dépôt est un
  autre lot, et il devrait d'abord démontrer qu'elle est gratuite et sans clé.

Aucun critère ne se réécrit après lecture sans le dire.

## Résultat

*À écrire après la lecture. Les critères ci-dessus sont figés par le premier
commit de la branche `lot/r116-ipv-cloture`.*
