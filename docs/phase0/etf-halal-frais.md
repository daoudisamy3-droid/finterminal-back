# Phase 0 de R52 — frais et performances des fonds halal US

Protocole écrit et commité **avant** toute lecture de `www.sec.gov` et avant le
script. Feuille de l'Arborescence : « Frais et performances des ETF halal US »,
Portefeuille › Benchmark, source SEC N-CSR et 497K, note « comparaison entre
véhicules charia ».

Découpé le 2026-11-24 : R52-0 (cette mesure), R52-1 (route et outil MCP),
R52-2 (l'affichage dans Portefeuille › Benchmark).

**Le MCP ne la mesure pas** : aucun outil ne sert les frais ni la performance
publiée d'un fonds, et `ticker_filings_search` ne résout pas les fonds
(R14-0, 2026-11-16). La lecture se lance depuis le pilote, où
`SEC_EDGAR_USER_AGENT` est posé (`#339`) ; la sonde sort en **3** sans rien
écrire si le contact manque, si une réponse n'est pas un 200, ou si un fichier
n'a pas la forme attendue.

## 0. Pourquoi le rapport annuel et pas d'abord le prospectus

Depuis la règle des rapports aux actionnaires simplifiés (« tailored
shareholder reports », en vigueur le 2024-07-24), chaque N-CSR / N-CSRS
contient, **par classe de parts**, un rapport court balisé en XBRL (taxonomie
`oef`) : frais payés sur un placement de 10 000 $ (`ExpensesPaidAmt`), le
même en part de l'actif (`ExpenseRatioPct`), les rendements annuels moyens
(`AvgAnnlRtrPct`) du fonds ET d'un indice large que la règle impose à côté,
l'actif net. C'est un chiffre **publié et constaté**, à la date du rapport.
Le prospectus (497K) porte, lui, le ratio **contractuel** de l'année à venir :
une autre grandeur. R52-0 mesure le premier, et relève seulement si le
second est balisé (C7) : on ne mélange pas les deux.

## 1. Ce qu'on lit, fixé avant lecture

**Les séries sont celles de R14-0** (`docs/phase0/fonds-islamiques.md` §4) et
les symboles sont des ENTRÉES : un symbole que `company_tickers_mf.json` ne
résout pas sort `unresolved`, jamais remplacé de mémoire.

| famille | symboles cherchés |
|---|---|
| SP Funds | `SPUS` |
| Wahed — HLAL | `HLAL` |
| Wahed — UMMA | `UMMA` |
| Amana (Saturna) | `AMAGX`, `AMIGX`, `AMANX`, `AMINX`, `AMDWX`, `AMIDX`, `AMAPX`, `AMIPX` |

1. **Symbole → série et classe** : `company_tickers_mf.json`, champs `cik`,
   `seriesId`, `classId`, `symbol`. Ici on garde la **classe** : Amana a deux
   classes par série, à frais différents.
2. **Série → dernier rapport** : la liste atom des dépôts de la série
   (`browse-edgar?action=getcompany&CIK=<seriesId>&type=N-CSR…`). On retient le
   plus récent `N-CSR` ou `N-CSR/A` (annuel : rendements obligatoires) et, à
   part, le plus récent `N-CSRS` ou `N-CSRS/A` (semestriel : frais seulement).
3. **Dépôt → faits** : l'index du dépôt (`…/<accession sans tirets>/index.json`),
   puis l'instance XBRL extraite par la SEC (le fichier `*_htm.xml`). Figés
   pour chaque fait `oef:*` : concept, valeur, unité, période (début, fin), et
   les membres des axes (`dei:LegalEntityAxis`, `oef:ClassAxis`,
   `oef:BroadBasedIndexAxis`, `oef:AdditionalIndexAxis`). Plus la taille du
   fichier et la durée de la lecture.
4. **Les faits sont dédoublonnés** sur (concept, période, membres, valeur)
   avant tout compte (piège de `xbrl.facts` noté à R35-0).
5. **L'horizon d'un rendement** se lit sur la longueur de sa période :
   1 an = 355 à 375 jours, 5 ans = 1 818 à 1 834, 10 ans = 3 645 à 3 660 ;
   toute autre longueur est `other` (« depuis le lancement » le plus souvent),
   servie avec ses deux dates, jamais rangée de force dans un horizon.

## 2. Les critères, fixés avant lecture

- **C1 — les familles se résolvent** : passe si les **quatre** familles ont au
  moins une classe résolue ET un N-CSR public lu avec son instance XBRL. Trois
  sur quatre : `partiel`, la famille manquante nommée. Moins : `refuse`.
- **C2 — le fait est celui de la classe** : pour chaque classe résolue, le
  rapport annuel porte **exactement une** valeur d'`ExpenseRatioPct` dont le
  membre de `oef:ClassAxis` est la classe demandée (`<classId>Member`). Zéro ou
  deux valeurs distinctes : la classe sort `ambiguous` ou `missing`. Passe si
  aucune classe ne l'est ; une seule : `refuse` pour cette classe, nommée (un
  trust dépose pour plusieurs séries, et le frais d'une voisine serait faux).
- **C3 — les rendements se servent avec leur indice** : pour chaque classe, un
  `AvgAnnlRtrPct` à 1 an de la classe ET au moins un `AvgAnnlRtrPct` sur la
  **même période** portant un membre de `oef:BroadBasedIndexAxis`. Passe si
  toutes les classes l'ont ; sinon les classes manquantes sont nommées et
  servies `null`. Les horizons 5 et 10 ans et `other` sont comptés, pas exigés
  (un fonds lancé il y a trois ans n'en a pas).
- **C4 — l'âge est borné** : âge = jour de la mesure − fin de la période du
  rapport annuel. Passe si **≤ 495 jours** dans chaque série (un exercice plus
  les 130 jours de rédaction et de dépôt) ; au-delà, la série est `stale`.
  L'âge est servi dans tous les cas. Le semestriel plus récent, s'il existe, est
  relevé avec son `ExpenseRatioPct` par classe, sans remplacer l'annuel.
- **C5 — lecture à la requête ou jeu reconstruit** : somme des tailles des
  instances XBRL lues et somme des durées. **≤ 5 Mo et ≤ 15 s** : lecture à la
  requête, cache d'un jour. Au-delà de l'un des deux : jeu reconstruit (table,
  cron, seuil `/health`, `cron-watchdog`), à chiffrer en R52-1.
- **C6 — le juge indépendant** : pour chaque classe cotée que le MCP sert
  (`ticker_ohlcv`, `1day`, clôture ajustée des dividendes), rendement total de
  marché sur la **même période** que le 1 an publié, figé dans
  `docs/phase0/etf-halal-frais-marche.json`. Écart au rendement publié (valeur
  liquidative) **≤ 1,0 point** : la classe passe. Passe si toutes les classes
  jugeables passent ; une seule au-delà : `refuse`, R52-1 ne se code pas avant
  d'avoir compris l'écart. Une classe sans cours au MCP est `not_judged`,
  nommée, jamais comptée comme un succès.
- **C7 — le prospectus, relevé seulement** : pour chaque série, le plus récent
  497K, et si son index porte une instance XBRL, les `ExpensesOverAssets` /
  `NetExpensesOverAssets` (taxonomie `rr`) par classe. Aucun seuil : C7 dit si
  R52-1 peut servir le ratio contractuel à côté du constaté, ou s'il le nomme
  absent.

## 3. Ce que la mesure rend, et ce qu'elle ne dit pas

Par classe : frais constatés (en % et en $ pour 10 000 $), rendements par
horizon avec l'indice large de la même période, actif net, date du rapport et
âge. **Ce n'est ni un classement ni une recommandation** : deux fonds à frais
différents n'ont ni le même univers ni le même filtre charia, et la mesure ne
dit pas lequel est « meilleur ». Les rendements passés sont des rendements
passés, à la date du rapport.

## 4. Résultats

À remplir après la lecture.
