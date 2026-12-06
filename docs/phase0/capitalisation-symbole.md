# D108 — quel symbole d'un émetteur porte sa capitalisation

## 1. Relevé

Le 2026-12-06 vers 03:00 UTC au MCP `screener` (`sic=6311`, cours du
2026-12-04) : `PRU` à `null` (`secondary_ticker_of_the_same_cik`) quand `PRH`,
une obligation cotée à 20,42 $, sort à 7,00 Md$ `computed` ; `CRBG` à `null`
quand `CRBD` sort à 8,60 Md$. `primary_tickers` donne la capitalisation au
symbole le plus court, puis au premier dans l'alphabet. D107-0 a vu le même
choix tomber sur `HCXY`, `KMPB`, `DCBG`, `AOMD` (dettes et préférences).

La règle de D107 (la forme, puis les déclarations des initiés) ne couvre que
les émetteurs qui ont des achats d'initiés : la capitalisation, elle, se
calcule pour tout le périmètre.

## 2. Protocole (écrit et poussé AVANT toute lecture)

`scripts/measure_capitalisation_symbole.py`, réseau SEC seulement (contact du
poste lu dans l'environnement, jamais imprimé) ; sortie 3, rien d'écrit, si
une source ne répond pas.

**Population.** `company_tickers_exchange.json` du jour : les symboles cotés
`Nasdaq`, `NYSE` ou `CBOE` qui passent `is_us_ticker` (les autres sont déjà
refusés en `non_common_share_ticker`), regroupés par CIK ; on garde les CIK à
au moins deux symboles — les seuls où `primary_tickers` choisit quelque chose.
C'est l'approximation du périmètre de production (`financial_metrics`, non
lisible du poste) déjà retenue par D107-0.

**Vérité.** Pour chaque CIK, le dépôt le plus récent parmi `8-K`, `10-Q`,
`10-K` (liste `filings.recent` de `submissions`) dont le document principal
porte des balises `dei:TradingSymbol` : chaque symbole y est apparié à son
`dei:Security12bTitle` par le `contextRef`. C'est l'émetteur qui écrit, sur la
page de garde, l'intitulé de chaque titre coté.

Un intitulé est **une action** s'il contient `common`, `ordinary`,
`beneficial interest` ou `limited partner` (interests / units) et aucun de :
`preferred`, `preference`, `note(s)`, `debenture(s)`, `bond(s)`,
`warrant(s)`, `right(s)`, `subordinated`, `senior`, `due <année>`,
`each consisting`, un pourcentage. Ensemble `A` du CIK : ses symboles du
périmètre dont l'intitulé est une action. Vérité **établie** si `A` n'est pas
vide.

**Règles comparées** (choix d'un symbole par CIK, parmi ses symboles du
périmètre) :

- **R1** (code servi) : `primary_tickers`, le plus court puis l'alphabet.
- **R4** : le premier dans l'ordre de `company_tickers.json` du jour.
- **R6** : le premier dans l'ordre du tableau `tickers` de `submissions`.
- **R7** : la forme de D107 (`_other_paper_symbol`) écarte les autres
  papiers, puis R1 entre ce qui reste.
- **R8** : la forme de D107, puis R4 entre ce qui reste.

**Critères.**

- **C0** (la vérité suffit-elle) : établie sur au moins 85 % des CIK de la
  population. Sinon : rien de concluant, la ligne passe `BLOQUÉ`.
- **C1** (règle sûre) : sur les CIK à vérité établie, le choix est dans `A`
  pour au moins 99 % d'entre eux, ET la règle rend chacun des témoins
  présents : `PRU`, `CRBG`, `HTGC`, `KMPR`, `DCOM`, `AOMR`.
- **C2** : les choix hors de `A` de chaque règle sont listés et lus un à un.
- **C3** (entre deux règles sûres) : celle qui ne demande aucune requête de
  plus l'emporte (R7, puis R4 / R8 — un fichier par passage —, puis R6 — une
  requête par CIK).
- **C4** : aucune règle sûre — la capitalisation de ces émetteurs est servie
  `null` avec sa raison, ou la vérité elle-même devient la source (une requête
  par CIK à plusieurs symboles, coût mesuré ici) ; jamais un choix deviné.

Mesuré aussi, sans critère : combien d'émetteurs ont aujourd'hui leur
capitalisation sur un autre papier (R1 hors de `A`), et, sur les CIK sans
vérité établie, combien de fois la règle retenue s'écarte de R1.
