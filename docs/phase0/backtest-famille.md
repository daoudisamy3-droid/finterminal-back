# Phase 0 — lot 6b : la famille du backtest, écrite avant tout résultat

Mesuré le 2026-11-15 par le pilote local. Rejouable :
`python -m scripts.measure_backtest_famille` (sous-mesures `famille`,
`univers`, `puissance`). Profondeur figée :
`docs/phase0/backtest-famille-univers.json` ; puissance figée :
`docs/phase0/backtest-famille-puissance.json`.

Arbitrage `#189` (Daoudi, 2026-11-15) : « crée une famille et mesure si c'est la
meilleure option ». Le SPA d'`arch` (lot 6a) répond à « le MEILLEUR de N
candidats bat-il la référence, une fois payé le fait d'en avoir essayé N ? » ;
il n'a de sens que si les N sont fixés AVANT de regarder. **Ce document les fixe,
et aucun rendement d'actif n'a été lu pour l'écrire** : le commit `dcd7258`
porte la famille et l'univers seuls, la puissance est mesurée ensuite sur des
séries SIMULÉES.

## 1. La famille : huit membres, cinq candidats distincts, une référence

Trois axes, chacun réduit à « la règle déjà livrée » ou « rien ». **Aucune
variante de paramètre** : relever le plafond à 25 % ou déplacer le seuil de 0,5
serait une recherche de paramètre, exactement ce que le SPA devrait payer en
plus, et ce serait un arbitrage de fond que les lots 9a et 10a ont refusé.

| axe | « rien » | « la règle livrée » | d'où |
|---|---|---|---|
| taille | égale, 1/N | **1/σ**, σ propre à chaque ligne | lot 9a, `volatility_sizing.allocate` |
| plafond | aucun | **20 % par sous-jacent** (`LINE_CAP`) | lot 9a |
| régime | toujours investi | **trésorerie** quand la probabilité filtrée de stress dépasse 0,5 | lot 10a, `macro_regime.REGIME_THRESHOLD` |

**Référence = taille égale, sans plafond, sans filtre.** La question posée est
donc « les règles des lots 9 et 10 ajoutent-elles quelque chose à la
diversification naïve SUR LE MÊME UNIVERS ? » — pas « cet univers bat-il le
marché », qui mesurerait le choix de l'univers et non les règles.

**Deux doublons par construction**, mesurés et non supposés (`famille`) : en
taille égale sur neuf lignes, chaque poids vaut 11,11 %, sous le plafond de
20 % ; le plafond ne mord donc jamais, et `equal/line_20/*` EST `equal/none/*`.
Restent **cinq candidats distincts** contre la référence :

1. `equal/none/stress_cash`
2. `inverse_vol/none/none`
3. `inverse_vol/none/stress_cash`
4. `inverse_vol/line_20/none`
5. `inverse_vol/line_20/stress_cash`

Le plafond peut aussi ne jamais mordre en 1/σ : il faut qu'une ligne pèse plus
de 20 % sur neuf, et ce n'est pas mesuré ici (ce serait lire les σ). Si le moteur le constate, les candidats 4 et 5 se confondent avec 2 et
3 et K tombe à 3 ; la puissance est mesurée pour K = 5 ET pour la borne K = 7,
donc ce cas est couvert du côté prudent.

## 2. L'univers : les neuf Select Sector SPDR de décembre 1998

`XLB XLE XLF XLI XLK XLP XLU XLV XLY` — les neuf fonds présents au lancement
commun de la gamme. **Fixé par une règle, pas par un résultat** : XLRE (2015)
et XLC (2018) en sont exclus parce qu'ils n'existaient pas au départ, et aucun
des neuf n'a fermé, donc il n'y a **aucun biais de survie** à l'échelle de
l'univers — c'est exactement ce qui manquait à l'option B du ticket. **Jamais
les lignes du portefeuille réel** : elles ont été choisies après coup
(`debrief_roadmap.md`, cat. 13).

Mesuré sur le MCP `ticker_ohlcv` (`1month`, `max`, source yfinance) :

| grandeur | mesure |
|---|---|
| ETF | 9 |
| premier mois commun | 1998-12 |
| dernier mois commun | 2026-11 |
| clôtures nulles | 0 sur 3 024 bougies |
| profondeur | 27,92 ans ≈ **7 035 séances** |
| après la chauffe du σ (252 séances) | ≈ **6 783 séances** |

Trois réserves nommées, aucune n'est un biais de survie :

- **La composition des fonds a bougé** : l'immobilier est sorti de XLF en 2016,
  la communication a quitté XLK et XLY en 2018. Le backtest mesure les fonds
  tels qu'ils étaient, ce qui est ce qu'un investisseur aurait tenu.
- **Cet univers est un instrument de mesure, pas une proposition de
  placement.** Il contient XLF ; aucun verdict de conformité n'est rendu ici,
  ni sur lui ni sur un autre (doctrine, règle 7). La question mesurée porte sur
  les règles, pas sur les titres.
- **`ticker_ohlcv` ne sert le quotidien que sur 3 ans par appel** (plafond
  MCP) : le moteur du lot 6b-1 lira les séries côté serveur, par le même
  routeur, pas par le MCP. La profondeur ci-dessus est celle du mensuel ; la
  description de l'outil mesure un quotidien de Yahoo qui commence AVANT le
  mensuel sur 8 titres sur 18. La première séance quotidienne de
  chaque fonds se recoupe dans 6b-1.

## 3. Les règles d'exécution, fixées maintenant

Chacune ferme une porte par où le futur entrerait dans le backtest.

- **σ GLISSANT sur 252 séances**, et non le σ « toute l'histoire » du lot 9a :
  dans un backtest, l'histoire entière d'une ligne contient son futur. 252 est
  la fenêtre retenue au lot 8b-3 pour la même raison de stabilité.
- **Rééquilibrage mensuel**, à la clôture de la dernière séance du mois, poids
  calculés sur les séances jusqu'à celle-là incluse.
- **Le filtre rejoue le cron, pas l'estimateur sur toute la série.** La
  probabilité filtrée de 10a voit le passé seul, mais les PARAMÈTRES du modèle
  sont estimés sur tout l'échantillon : appliquée telle quelle, elle saurait
  que 2008 et 2020 ont existé. Règle : à chaque vendredi, ajuster
  `stress_regime` sur les seules observations publiées à cette date et lire
  sa DERNIÈRE probabilité — exactement ce que `cron-regime` aurait servi ce
  jour-là. Bascule à la clôture du vendredi, effet dès la séance suivante.
- **Réserve non fermée : les révisions de `NFCI`.** FRED sert le millésime
  courant ; ce qui était publié en 2008 différait. ALFRED porte les millésimes,
  aucune mesure du dépôt ne dit de combien ils s'écartent. Nommé dans le
  résultat, pas corrigé.
- **La trésorerie rapporte `TREASURY_3M`** (`DGS3MO`, registre
  `EXTENDED_SERIES`, quotidien), au taux de la veille / 252. Un rendement nul
  pénaliserait le filtre de plusieurs points par an quand les taux étaient à
  5 %, et ferait gagner la référence par construction.
- **Rendements BRUTS, rotation servie à côté.** Aucun coût de transaction
  inventé : le barème du lot 8c porte sur des actions XTB en euros, pas sur
  ces fonds. La rotation annuelle de chaque candidat est servie pour que le
  coût se lise, pas se suppose.
- **Le SPA lit les rendements QUOTIDIENS** (pertes = −rendement), bootstrap
  stationnaire d'`arch`, graine fixe, p-valeur `consistent`, seuil 5 %.

## 4. La puissance du SPA sur cette famille

Simulation (`puissance`) : écarts quotidiens candidat − référence gaussiens, UN
candidat de rapport d'information annuel `IR` (rendement en excès / écart de
suivi), les autres d'espérance nulle, corrélation des écarts entre candidats
ρ ; SPA d'`arch` 8.0.0, 500 tirages de bootstrap, 200 simulations par case,
graine fixe, rejet quand la p-valeur `consistent` < 5 %. L'échelle se simplifie :
seul l'`IR` compte. Erreur de Monte-Carlo : ±3 points autour de 80 %.

**Le test tient sa taille** : à `IR` = 0, il rejette à tort **4,5 %** (moitié
de l'histoire) et **4,0 %** (histoire entière), sous les 5 % nominaux.

Puissance, K = 7 (la borne prudente), ρ = 0,5 :

| IR annuel | 3 391 séances (moitié) | 6 783 séances (tout) |
|---|---|---|
| 0,2 | 10,5 % | 13,5 % |
| 0,3 | 16,0 % | 23,5 % |
| 0,4 | 20,5 % | 43,5 % |
| 0,5 | 34,5 % | 63,0 % |
| 0,6 | 43,0 % | **81,5 %** |
| 0,8 | 74,5 % | 98,5 % |

Sur l'histoire entière, ce que le nombre de candidats et leur corrélation
coûtent :

| IR | K = 1 | K = 5, ρ 0,5 | K = 7, ρ 0,5 | K = 7, ρ 0,9 |
|---|---|---|---|---|
| 0,3 | 49,0 % | 29,5 % | 23,5 % | 36,5 % |
| 0,5 | 77,5 % | 69,0 % | 63,0 % | 71,5 % |
| 0,6 | 89,5 % | 82,5 % | 81,5 % | 80,0 % |

Recoupement analytique : un test t à UN candidat exige, pour 80 % de puissance,
**6 233 séances à `IR` 0,5, 17 312 à 0,3, 38 951 à 0,2** — la simulation à
K = 1 (77,5 % à 0,5 sur 6 783) est dans la marge de Monte-Carlo de cette borne.

**Ce que ça tranche.** Sur les 28 ans disponibles, le SPA ne détecte à 80 % qu'un
apport d'`IR` **≥ 0,6** contre la référence équipondérée. À 0,3, il le voit une
fois sur quatre. Avec la moitié de l'histoire, il faut 0,8. Payer cinq ou sept
candidats coûte environ 0,1 d'`IR` détectable par rapport à un seul — moins que
ce qu'on craignait au lot 6a — et une forte corrélation entre variantes en coûte
moins encore.

## 5. Décision : l'option A tient, mais sans route ni outil

L'option C (fermer) se déclenchait si la puissance était **inatteignable** sur
l'histoire disponible. Elle ne l'est pas : 28 ans suffisent pour un apport
d'`IR` 0,6. Mais c'est un apport LARGE, et un résultat « non démontré » sera
probable si l'apport réel est modeste. Ce résultat-là est la réponse utile —
« les règles de taille et de régime n'ont pas démontré d'apport sur 28 ans,
avec une puissance de X % au seuil d'`IR` Y » — à condition de servir la
puissance à côté.

D'où le périmètre du lot :

- **6b-1 — le moteur, pur et testé** : poids des cinq candidats et de la
  référence selon §3, rendements quotidiens bruts, rotation, SPA. Aucune route.
- **6b-2 — le passage unique** : un script qui lit les neuf séries et `NFCI`
  côté serveur, rejoue la famille, et écrit le résultat dans `docs/phase0/`
  avec les p-valeurs, les `observations` ET l'`IR` minimal détectable à 80 %.
  Sous le seuil : « non démontré », jamais « ne bat pas ».
- **Une route ou un outil MCP seulement si le SPA rejette** : servir chaque
  soir un test sur 28 ans qui ne change pas d'un jour à l'autre n'apporte rien
  qu'un document ne porte. Un cron de plus serait trois pièces à surveiller
  (règle 3) pour un nombre figé.

**Option non mesurée, nommée** : allonger l'histoire, par exemple les
portefeuilles sectoriels de Kenneth French (quotidiens depuis 1926), ferait
tomber l'`IR` détectable vers 0,3. Source hors du routeur du dépôt, univers de
portefeuilles théoriques et non de fonds achetables : c'est un autre lot, pas
une variante de celui-ci.
