# MIRR à côté du XIRR — la décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Les mesures qui la justifient sont dans
`docs/phase0/portfolio-mirr.md`, rejouables par
`python -m scripts.measure_mirr all --out <f>`. Le calcul est dans
`app/services/mirr.py`.

## 1. La case, et ce qu'il manquait réellement

La ligne du document de suivi — « Rendement pondéré par le temps (TWR) et
MIRR, à côté du XIRR », motif « Isole la performance de gestion de l'effet des
versements » — annonce trois mesures. **Deux étaient déjà servies.** Mesuré en
production avant d'écrire une ligne (`docs/phase0/portfolio-mirr.md` §1) : le
TWR et le XIRR sont dans `/portfolio/performance` depuis la PR #102, avec leur
fenêtre, leur convention de jours et leur avertissement d'horizon ; et `grep
-rni mirr` sur `app/`, `scripts/` et `tests/` ne rendait aucune occurrence
fonctionnelle.

La case est donc **cochable au seul prix du MIRR**. Le TWR servi répond
exactement au motif de la case : il exclut les versements, et le payload le
dit dans ses hypothèses. Aucune des deux lignes du document ne demande un TWR
par ligne ni une série temporelle de TWR — c'est le portefeuille qui est
mesuré, et l'ajouter serait une case que personne n'a écrite.

## 2. Pourquoi le MIRR vit dans `/performance` et pas dans `/summary`

Le MIRR est pondéré par l'ARGENT, comme le XIRR. La doctrine de
`get_portfolio_performance` dit « l'argent pondéré reste servi par un seul
endroit », et le XIRR y est **relu** de `/summary`, jamais recalculé. Le
réflexe serait donc de poser le MIRR dans `/summary` à côté de lui.

**On ne l'a pas fait, et la raison est une mesure.** Le MIRR exige un taux ;
le seul taux sourçable sans ouvrir une nouvelle autorité est l'€STR, et
l'€STR n'existe que dans `/performance`, où la BCE est déjà appelée pour le
taux sans risque. Le poser dans `/summary` aurait demandé d'y faire entrer la
BCE, donc de calculer une **seconde moyenne d'€STR** dans le dépôt — sur une
autre fenêtre que celle de `risk_free`, puisque `/summary` n'a pas de fenêtre
de séances. Deux moyennes d'€STR servies sous un seul nom d'hypothèse est
précisément le défaut que la règle « une seule source de vérité » existe pour
empêcher.

« Un seul endroit » est donc respecté dans les deux sens : le XIRR est servi
par `/summary` et recopié, le MIRR est servi par `/performance` et nulle part
ailleurs. `SUMMARY_SHAPE_VERSION` n'est pas touché.

## 3. Les flux ne sont pas redérivés — et la mesure qui l'imposait

`money_weighted_with_mirr` lit trois choses qu'elle ne calcule pas :

- les **flux**, par `typed_portfolio_cash_flows`, le même appel qui alimente
  déjà le TWR dans la même fonction et le XIRR dans `/summary` ;
- la **valeur terminale**, relue dans `money_weighted.terminal_value_eur`, que
  `/summary` remplit depuis `totals.current_value_eur` ;
- la **date de valorisation**, relue dans `xirr_valuation_date`, que
  `priced_valuation_date` décide seule.

La valeur terminale est le point où une seconde lecture aurait été invisible.
Mesuré : `/summary` sert **312,8709884526533 €** (prix de marché) et le
dernier point de la courbe de `/history` **312,87099623420823 €** (clôtures),
soit **7,8e-6 € d'écart**. Deux nombres que personne ne distingue en
relecture, et un MIRR bâti sur le second reposerait sur une valeur terminale
que le XIRR n'a jamais escomptée — sans qu'un test casse. D'où la lecture par
le même chemin, et `terminal_value_eur` servi pour que le terme soit visible.

Contrôle qui le prouve plutôt que l'affirme : les flux reconstruits hors ligne
redonnent le XIRR servi **bit à bit** (0.32262597648648506), donc le MIRR
porte sur le même argent.

## 4. Les deux hypothèses : même valeur, deux justifications mesurées

Le MIRR exige un taux de **financement** (flux négatifs) et un taux de
**réinvestissement** (flux positifs). Ce sont deux hypothèses, et chacune est
arbitrée séparément. Les deux prennent la valeur de l'**€STR moyen de la
fenêtre** — celui que `risk_free.mean_annual_pct` sert déjà dans la même
réponse, jamais une seconde moyenne — pour deux raisons différentes :

- **financement.** Les achats sont payés par de la trésorerie en euros. Le
  modèle de transactions n'a aucun type d'emprunt — `BUY`, `SELL`,
  `DIVIDEND`, `DEPOSIT`, `WITHDRAWAL` — et les versements mesurés valent
  684,97 € sur 15 lignes. Sans levier, le coût d'une sortie de poche est le
  rendement auquel ces euros ont renoncé : le taux de la trésorerie en euros.
- **réinvestissement.** Les produits de vente et les dividendes ne sont pas
  replacés automatiquement : ils dorment sur le compte. Mesuré,
  `totals.cash_eur` vaut 130,01 € pour un portefeuille de 312,87 €, soit
  **41,55 % de liquidités inemployées**. Poser le taux du portefeuille
  lui-même supposerait une décision de replacement que personne n'a prise.

**Pourquoi l'€STR et pas une constante datée.** C'est l'inverse de l'arbitrage
de la prime de risque Damodaran (`dcf.py`, back #110), et pour une raison
mesurable et non par préférence : la prime est un classeur mensuel qu'il faut
aller chercher, d'où la constante figée avec son `age_days` et son seuil de 45
jours. L'€STR, lui, est **déjà dans ce payload**, lu à la BCE à chaque appel —
zéro appel réseau de plus, zéro autorité nouvelle, et un âge qui se mesure
tout seul (`as_of` moins `risk_free.last_date` : **1 jour** au 2026-10-09). Le
figer aurait en prime servi la moyenne d'une autre fenêtre que celle du
calcul, puisque le taux posé est une moyenne sur la fenêtre du portefeuille.

L'hypothèse est servie avec sa série, son nom, son auteur, sa source, sa
méthode, sa base de jours, ses deux bornes de date, sa valeur et son âge
(`mirr_rate_assumption`), et **elle est surchargeable** par
`mirr_finance_rate` et `mirr_reinvestment_rate`, bornés à [-0.99 ; 1.0]. Une
surcharge laisse le taux par défaut et sa provenance dans la réponse, comme
`premium_block` le fait pour la prime : une réponse doit rester relisible par
quelqu'un qui ne connaît pas l'appel qui l'a produite.

## 5. L'écart au XIRR : ce qu'il est, ce qu'il n'est pas

Mesuré au 2026-10-09 : MIRR **13,05 %** contre XIRR **32,26 %**, soit
−19,22 points. **C'est la conséquence arithmétique de l'hypothèse déclarée, et
ce n'est le verdict de rien.**

Ce qui le démontre n'est pas une phrase mais une identité : **quand les deux
taux posés valent le XIRR, le MIRR vaut le XIRR** — mesuré à 1,1e-16, sur la
fixture comme sur les flux de production. L'écart est donc une fonction
continue des deux taux, nulle exactement au taux interne : il mesure la
distance entre les taux DÉCLARÉS et le taux interne du portefeuille, et rien
d'autre. C'est aussi le test du module, et il n'a aucune valeur de référence à
maintenir.

Le payload le dit en une phrase factuelle (`mirr_vs_xirr_note`) et sert
l'écart en points (`mirr_vs_xirr_pp`) pour qu'il ne se refasse pas à la main.
**Aucun classement des trois mesures, aucun mot de jugement** : le TWR pondère
le temps, le XIRR et le MIRR l'argent, le MIRR seul déclare ce que deviennent
les flux. Un test grèpe 21 mots de jugement par frontière de mot dans tous les
textes servis par ce lot, sur le modèle de `check:benchmark` côté front.

**Une lecture fausse a été écartée sur mesure** : « 19 points d'écart pour 30
points de taux, donc c'est proportionnel ». Non — passer de 0 % à l'€STR
(+2,09 pt) déplace le MIRR de 1,40 point, et passer de l'€STR au XIRR
(+30,17 pt) le déplace de 19,22 points. La réponse est fortement non linéaire,
parce que l'exposant `1/n` vaut 1,659 sur une fenêtre de 220 jours. C'est la
même amplification qui justifie l'avertissement d'horizon du XIRR, et elle
justifie celui du MIRR pour la même raison.

## 6. L'avertissement d'horizon est IMPORTÉ, jamais recopié

`mirr_horizon_warning` vaut `true` dans les mêmes conditions que
`xirr_horizon_warning`, parce que les deux lisent la **même constante**
`HORIZON_WARNING_BELOW_DAYS` de `app/services/xirr.py` (365 jours) et la même
fenêtre (220 jours, de `xirr_first_cash_flow` à `xirr_valuation_date`). Deux
seuils nommés pareil et écrits deux fois finissent par diverger le jour où
l'un change de règle, et rien dans le payload ne signalerait que deux mesures
de la même fenêtre n'avertissent plus ensemble.

## 7. Les refus — huit raisons disjointes, jamais `0.0`

Le MIRR exige au moins un flux négatif ET un flux positif, une durée non
nulle, une valeur terminale et un taux. Chaque manque a sa raison nommée
(§7 des mesures), et « aucun achat » et « aucune rentrée » en font **deux**
parce qu'elles se corrigent différemment — confondre deux absences de nature
différente envoie chercher la panne au mauvais endroit, la leçon du `reason`
de FINRA. Dans tous les cas `mirr` vaut `null` : un `0.0` affirmerait
« rendement modifié nul », ce qui est une mesure et non une absence de mesure.
C'est la règle `null n'est jamais 0` du module risque, et celle des seuils
d'observations de cette route même.

**La structure est servie même dans les refus.** Un refus qui perdrait les
champs obligerait l'appelant à tester leur présence avant leur valeur, et
`/portfolio/performance` répond toujours 200.

## 8. Ce qui reste ouvert

- **Aucun outil MCP nouveau.** `portfolio_performance` existe déjà et sert le
  payload complet ; sa description a été étendue. Le compteur global d'outils
  n'est donc pas touché, et aucun test de ce lot ne l'épingle — un compteur
  global mesurerait le travail des autres chantiers.
- **Le MIRR ne descend pas à la ligne.** Un MIRR par position demanderait une
  valeur terminale par ligne et une affectation des dividendes par ligne : les
  deux existent dans `/summary`, mais la case ne le demande pas et un second
  jeu de flux par ligne est un chantier à part.
- **La sonde `prod` n'a pas été jouée depuis ce poste** : aucune
  `FINTERMINAL_API_KEY` n'y est configurée. Les chiffres de production du
  document de mesure ont été relevés via le relais MCP du dépôt, qui porte la
  clé ; `scripts/measure_mirr prod` les rejoue à l'identique dès que la clé
  est dans l'environnement.
