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

Lu le **2026-11-24 vers 11:05 UTC** depuis le pilote local
(`.venv/Scripts/python -m scripts.measure_etf_halal_frais --fetch`, code 0) ;
gel `etf-halal-frais-brut.json` (85 Ko : les seuls concepts lus, un rapport de
trust stocké une fois), juge de marché `etf-halal-frais-marche.json` (relevé au
MCP le même jour), résultat `etf-halal-frais.json`, rejouable hors réseau par
la même commande sans `--fetch`.

**C1 passe · C2 passe · C3 passe · C4 passe · C5 lecture à la requête · C6
passe · C7 : aucun prospectus balisé.**

| classe | fonds / part | rapport annuel | au | frais constatés | pour 10 000 $ | 1 an publié | 1 an marché (MCP) | écart |
|---|---|---|---|---|---|---|---|---|
| SPUS | SP Funds S&P 500 Sharia | N-CSR 2026-02-09 | 2025-11-30 | 0,45 % | 50 $ | 20,37 % | 20,29 % | −0,08 pt |
| HLAL | Wahed FTSE USA Shariah | N-CSR 2026-08-05 | 2026-05-31 | 0,50 % | 61 $ | 43,84 % | 43,95 % | +0,11 pt |
| UMMA | Wahed Dow Jones Islamic World | N-CSR 2026-08-05 | 2026-05-31 | 0,65 % | 82 $ | 51,40 % | 52,02 % | +0,62 pt |
| AMAGX | Amana Growth, investisseur | N-CSR 2026-08-10 | 2026-05-31 | 0,85 % | 100 $ | 36,38 % | 36,38 % | 0,00 pt |
| AMIGX | Amana Growth, institutionnelle | idem | idem | 0,60 % | 71 $ | 36,70 % | 36,70 % | +0,00 pt |
| AMANX | Amana Income, investisseur | idem | idem | 0,98 % | 109 $ | 22,99 % | 23,04 % | +0,05 pt |
| AMINX | Amana Income, institutionnelle | idem | idem | 0,74 % | 83 $ | 23,28 % | 23,34 % | +0,06 pt |
| AMDWX | Amana Developing World, investisseur | idem | idem | 1,12 % | 142 $ | 52,89 % | 52,93 % | +0,04 pt |
| AMIDX | Amana Developing World, institutionnelle | idem | idem | 0,90 % | 114 $ | 53,27 % | 53,31 % | +0,04 pt |
| AMAPX | Amana Participation (sukuk), investisseur | idem | idem | 0,79 % | 81 $ | 4,12 % | 4,16 % | +0,04 pt |
| AMIPX | Amana Participation (sukuk), institutionnelle | idem | idem | 0,55 % | 56 $ | 4,37 % | 4,40 % | +0,03 pt |

- **C1** : les quatre familles se résolvent, onze classes sur onze, chacune
  avec un N-CSR public et son instance XBRL.
- **C2** : une seule valeur d'`ExpenseRatioPct` par classe, sous son propre
  membre de `oef:ClassAxis`. Le semestriel (N-CSRS) est lu pour les sept
  séries : même ratio à 0,01 point près (AMIGX 0,61 %, AMANX 0,99 %, AMINX
  0,75 %, AMDWX 1,14 %, AMIDX 0,91 % ; les autres identiques).
- **C3** : chaque classe a son 1 an ET un indice large sur la même période.
  Horizons : 5 ans partout sauf UMMA (lancé le 2022-01-06), 10 ans chez Amana
  seul, « depuis le lancement » chez SPUS, HLAL et UMMA.
- **C4** : 359 jours pour SPUS (exercice clos fin novembre), 177 jours pour les
  autres (fin mai) ; tous sous 495.
- **C5** : **2 520 688 octets** pour trois instances distinctes (SP Funds
  799 Ko, Wahed 191 Ko, Saturna 1 531 Ko — un seul rapport pour les quatre
  séries Amana) : sous 5 Mo, durée de transfert sous la seconde. Lecture à la
  requête, cache d'un jour.
- **C6** : les onze classes sont jugeables et passent ; pire écart **+0,62
  point (UMMA)**, un ETF mondial dont le cours de clôture et la valeur
  liquidative se décalent aux heures de cotation des places étrangères ; les
  fonds Amana (cotés à leur valeur liquidative) tiennent sous 0,06 point. Le
  juge confirme qu'on lit bien le chiffre de la bonne classe : l'écart entre
  deux classes d'un même fonds (0,32 point chez Amana Growth) est cinq fois
  plus grand que l'écart au juge.
- **C7** : les sept derniers 497K n'ont **aucune** instance XBRL. Le ratio
  contractuel du prospectus n'est donc pas lisible en données : R52-1 ne sert
  que le constaté, et le dit.

### Ce que la lecture a appris, que le protocole ne prévoyait pas

1. **Le rendement d'un indice ne porte pas la classe.** Dans les trois
   trusts, un `AvgAnnlRtrPct` d'indice n'a que son axe d'indice
   (`BroadBasedIndexAxis` ou `AdditionalIndexAxis`), sans `ClassAxis` ni axe
   d'entité. Le C3 écrit (« un indice large sur la même période ») passe, mais
   ne dit pas QUEL indice va avec quelle classe — et chez SP Funds le même
   membre « S&P 500 Total Return » sert à deux séries. Règle mesurée **hors
   protocole** : l'indice est rattaché à la dernière classe nommée avant lui
   dans l'ordre du document, et ce rattachement n'est retenu que si chaque
   indice couvre **exactement** les périodes publiées par la classe. Elle
   tient sur les **11 classes**. Elle n'est **discriminante** que là où les
   dates de lancement diffèrent (SP Funds, Wahed) ; chez Amana, toutes les
   classes ont les mêmes périodes, et ce sont les membres numérotés par classe
   (`…34…` à `…41…`) qui rendent l'ordre plausible, sans le prouver.
2. **Le nom de l'indice n'est pas toujours lisible dans l'instance** : Wahed
   nomme ses membres `bench20260715115487_7915Member`. Le libellé est dans la
   base d'étiquettes du dépôt (`*_lab.xml`), que R52-1 devra lire ou, à défaut,
   servir l'indice comme « indice large déclaré par le fonds », sans nom.
3. **Un `0` d'indice peut être une absence** : l'indice additionnel
   « Bloomberg Custom Sukuk » d'Amana Participation vaut exactement `0` sur 5
   et 10 ans, alors que son 1 an vaut 5,14 %. Un indice composé récemment n'a
   pas d'historique long ; le dépôt écrit `0` là où le tableau imprimé porte
   vraisemblablement un tiret. R52-1 ne sert pas un `0` exact d'indice
   additionnel comme une mesure (règle 1 : `null ≠ 0`), et ne sert que l'indice
   **large** imposé par la règle.
4. **Pas d'actif net balisé** : `oef:NetAssets` est absent des trois trusts (il
   est dans le texte des statistiques du fonds). Non servi.

### Obstacles de lecture, corrigés avant tout fait lu

La liste par série de `browse-edgar` rend des **503 par intermittence** (la
même requête en 503 puis en 200 à quelques secondes) : quatre essais espacés
de 5 s, puis repli sur la liste des dépôts du trust (`data.sec.gov`), chaque
candidat vérifié par la présence de la série dans son en-tête. Au passage
précédent du même jour, UMMA et Amana Participation étaient passées par ce
repli et avaient trouvé les mêmes rapports annuels ; **mais le repli avait
manqué le semestriel d'UMMA**, que la liste par série trouve : R52-1 ne le
retient qu'en secours, et nomme la source de la liste (`listed_by`). Le gel
commité est celui du passage où les sept listes par série ont répondu.
L'`index.json` des dossiers rend 404 et
l'index HTML `-index.htm` aussi sur un N-CSRS de SP Funds, alors que
`-index-headers.html` rend 200 avec la même liste de fichiers. Aucun seuil n'a
bougé.

### Ce que R52-1 en hérite

Lecture à la requête des trois instances XBRL (2,5 Mo, cache d'un jour, le
document ne change qu'au semestre), via la liste par série avec repli sur le
trust ; frais constatés et rendements par classe ; indice LARGE rattaché par
l'ordre du document seulement si ses périodes égalent celles de la classe,
sinon `null` + `index_not_attributable` ; libellé de l'indice par la base
d'étiquettes ; date du rapport et âge servis ; aucun classement ni « meilleur
fonds ».

## 5. R52-1 — le service livré, rejoué contre la SEC

`.venv/Scripts/python -m scripts.measure_etf_halal_frais_service --fetch`
(pilote local, 2026-11-24 vers 11:30 UTC, code 0) lance le vrai
`read_snapshot` avec le vrai client EDGAR, sans cache, et recoupe chaque classe
au tableau du §4 : **0 écart sur 11 classes** (frais, frais pour 10 000 $,
1 an publié, 1 an de l'indice large). Gel : `etf-halal-frais-service.json`.

- **La liste par série n'est pas lue** : `browse-edgar` a encore mis 23,3 s
  une fois sur 21 lectures ce jour-là (HLAL), au-dessus des 15 s du client — la
  panne de D26 en production. Le service part de l'index du trust
  (`data.sec.gov/submissions`), puis lit les **en-têtes** de ses N-CSR du plus
  récent au plus ancien (~10 Ko chacun) : l'en-tête dit les séries du dépôt et
  nomme l'instance et la base d'étiquettes. SPUS est au **rang 19** chez Tidal
  Trust I (24 N-CSR par an pour d'autres séries) : plafond à 40 en-têtes.
- **Un par un et non par vagues** : le limiteur SEC du client sert ~6 requêtes
  par seconde quoi qu'on lance ; des vagues de huit lisaient 40 en-têtes pour
  24 utiles (7,3 s), un par un 24 (**4,6 s à froid**, 34 requêtes). Le résultat
  réduit pèse **13,8 Ko** et se cache un jour.
- **Libellés** : le libellé court (`terseLabel`) passe avant le standard, qui
  chez Wahed porte « Broad Based Index:23C000213140-S&P 500 TR_ » ; servi
  « S&P 500 TR ». Amana ne dépose **aucune** base d'étiquettes : `label: null`
  avec `no_label_in_filing`, le membre XBRL servi tel quel. SPUS déclare
  **deux** indices larges (S&P 500 Shariah Industry Exclusions et S&P 500 Total
  Return) : les deux sont servis, aucun n'est choisi.
