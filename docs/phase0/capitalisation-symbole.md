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

## 3. Première lecture : C0 échoue

Lue le 2026-12-06 à 03:32 UTC (`capitalisation-symbole.json`) : 621 CIK à
plusieurs symboles, vérité établie sur **520 (83,7 %)**, sous les 85 % de C0.
Telle qu'elle est écrite, la mesure n'est pas concluante.

Les 101 sans vérité, lus un à un : **84 n'ont aucun 8-K, 10-Q ni 10-K** dans
leurs dépôts récents (émetteurs étrangers à 20-F / 40-F / 6-K : `BMO`, `DB`,
`AEG`, `BBD`, `BN`… ; billets indiciels et fonds : `VXX`, `DJP`…) ; 2 ont des
documents sans balise ; 5 ont une page de garde qui ne nomme pas leurs
symboles du périmètre (changement de nom : `SAIH` → `SAI`, SPAC `FDGX` →
`KOYN`) ; 10 ont des intitulés que la règle ne range pas (fonds indiciels,
`LILA` « Class A Shares », `DTE` sans intitulé apparié, et des émetteurs dont
**aucun titre coté n'est une action** : `CHSCL`…`CHSCP`, cinq préférences de
CHS ; `ENJ`, `ENO`, deux obligations d'Entergy).

## 4. Amendement, écrit APRÈS la première lecture et AVANT la seconde

Ce qui change, et pourquoi ce n'est pas ajuster le seuil au résultat : la
capitalisation d'un émetteur qui ne dépose pas de 10-K est déjà refusée par
`qualify_market_cap` (`foreign_private_issuer_adr_ratio_unknown` ou
`share_basis_unverified`), quel que soit son symbole. La population où le
choix du symbole change un chiffre servi est celle des émetteurs qui déposent
des 8-K, 10-Q ou 10-K. Mais cet amendement est écrit après avoir vu 83,7 % :
il ne vaut que confirmé par une source que la première lecture n'a pas lue.

- **C0'** : sur les CIK qui ont au moins un 8-K, 10-Q ou 10-K parmi leurs
  dépôts récents (`documents_read` > 0), vérité établie sur au moins 85 %.
- **C5** (source indépendante, jamais comparée avant ce paragraphe) : les
  symboles que les initiés déclarent eux-mêmes, règle R3 de D107
  (`docs/phase0/symbole-inities.md`), sur les jeux `2025q4` et `2026q1` déjà
  téléchargés. Sur les CIK à plusieurs symboles que R3 résout ET que la règle
  candidate (R4) couvre, R4 rend le choix de R3 pour au moins 97 % d'entre
  eux ; chaque désaccord est lu. R1 est mesurée de la même façon, comme
  repère.
- Si C0' ou C5 échoue : aucune règle n'est retenue, la ligne passe `BLOQUÉ`.
### Seconde lecture (03:45 UTC) : C0' passe, C5 échoue

- **C0'** : 520 / 537 (96,8 %), passe.
- **C5** : R4 = R3 sur **78 / 82** (95,1 %, `2025q4`) et **76 / 82**
  (92,7 %, `2026q1`), sous 97 % : **échoue**. R1, repère : 72 / 82 et 74 / 82.
- Les désaccords R4 / R3, lus : `UA`/`UAA`, `FOX`/`FOXA`, `BATRK`/`BATRA`,
  `GLIBK`/`GLIBA`, `DGICA`/`DGICB` (les deux symboles sont des actions
  ordinaires de la même société : la capitalisation compte toutes les
  actions, l'une vaut l'autre), et `ELRY` contre `IPXG` (ancien symbole d'un
  SPAC renommé, seule vraie erreur, que R1 fait aussi). Ceux de R1 :
  `HCXY`, `CCID`, `PFLA`, `SPMA`, `PFH`, `AOMD`, `KMPB`, `DCBG`, `CHAD`
  (dettes, préférences, ancien symbole), plus les mêmes doubles catégories.

C5 comptait comme une erreur un choix qui est une action ordinaire, mais pas
celle que nomment les initiés. C'est un défaut du critère, vu APRÈS lecture :
la doctrine (R10-1b) ne permet alors qu'une règle réécrite, mesurée sur un
panel NEUF.

## 5. C6 — critère réécrit, panel neuf (écrit avant sa lecture)

Panel : les jeux Form 345 `2024q4`, `2025q1`, `2025q2`, `2025q3`, déjà
téléchargés, jamais comparés à R4. Même population que C5.

- **C6** : sur chaque jeu, R4 est **en accord** pour au moins 97 % des CIK
  comparés. Accord : R4 = R3, OU les deux symboles sont dans `A` (intitulés
  d'action sur la page de garde du gel). Seuil inchangé.
- Chaque désaccord restant est lu.
- C6 échoue : aucune règle retenue, la ligne passe `BLOQUÉ`, sans nouvel
  amendement sur ces données.

### Lecture de C6 (03:55 UTC) : passe

| jeu | CIK comparés | accord R4 | accord R1 (repère) |
|---|---|---|---|
| `2024q4` | 64 | 64 | 59 |
| `2025q1` | 53 | 53 | 50 |
| `2025q2` | 66 | 66 | 59 |
| `2025q3` | 51 | 51 | 45 |

Aucun désaccord R4 à lire. Ceux de R1 : `AOMD`, `CCID`, `SPMA`, `CICB`,
`DCBG`, `PFH`, `KMPB`, `HCXY`, `PFLA`, `MITN`, `BMNP` — des dettes et des
préférences à la place de l'action.

## 6. Décision (D108-1)

R4 est retenue : **la capitalisation d'un émetteur va au premier de ses
symboles dans `company_tickers.json`** (C1 : 517 / 520 = 99,4 %, les six
témoins ; C6 : 234 / 234). R6 (ordre de `submissions`, 518 / 520) coûterait
une requête par CIK pour deux émetteurs de plus : écartée par C3. R7 et R1
(la forme seule, le plus court) : 499 / 520, aucun témoin.

Aujourd'hui, avec R1, **21 des 520** émetteurs lisibles ont leur
capitalisation sur un autre papier que l'action.

Les trois choix de R4 hors de `A`, lus : `OBMT` (EBMT), `SUPA` (SLE), `ELRY`
(IPXG) — un symbole ancien ou neuf d'un émetteur renommé, absent de la page
de garde ; la capitalisation est alors celle de la société au cours d'un
symbole qui n'est plus le sien.

Code : `listed_first_tickers` (`app/services/discovery_metrics.py`), une
requête de plus par passage de l'étape `market`. Le fichier SEC ne se lit
pas : chaque émetteur à plusieurs symboles sort `primary_ticker_undetermined`,
montant `null` — jamais un retour au plus court.

## 7. Limites

- Population approchée par le fichier SEC, comme en D107-0.
- La vérité ne range pas « Class A Shares » (`LILA`) ni les intitulés de
  fonds ; elle n'a été ni corrigée ni relue après la première lecture.
- Le rendement du dividende reste servi sur chaque ligne avec SON cours et
  SES coupons : sur une obligation (`PRH`), c'est le rendement de
  l'obligation. Inchangé ici.
- Les émetteurs dont aucun titre coté n'est une action (ci-dessous) ne sont
  pas traités.
- La production change au prochain passage de l'étape `market` ; à vérifier
  alors au MCP `screener` (`sic=6311`) : `PRU` et `CRBG` `computed`, `PRH` et
  `CRBD` en `secondary_ticker_of_the_same_cik`.

- Hors de cette ligne quel que soit le résultat : les émetteurs dont aucun
  titre coté n'est une action (CHS, filiales d'Entergy) reçoivent une
  capitalisation sur une préférence ou une obligation, et un seul symbole ne
  passe même pas par `primary_tickers`. Ligne à part.
