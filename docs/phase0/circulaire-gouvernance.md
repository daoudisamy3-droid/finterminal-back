# Phase 0 de R42 — ce que la circulaire dit encore : politique de trading, attributions, pairs, courses aux procurations

Feuille : *Politique de trading des initiés, attributions proches d'une info
privilégiée, TSR des pairs, courses aux procurations* (P3 · Fiche ticker ›
Gouvernance · source « edgartools DEF 14A » · note : « Champs non lus du même
document. audit_fees et beneficial_ownership restent exclus (doctrine) »).

Protocole écrit et poussé **avant** la sonde et avant toute lecture
(2026-11-23, pilote local, réveil de 23:25 UTC).

## 0. Ce qui est déjà servi, relevé dans le code et au MCP avant la mesure

- `/ticker/{s}/governance` et `ticker_governance` lisent déjà le dernier DEF 14A
  (`app/services/governance.py`) : pay ratio, pay-vs-performance, rémunérations,
  résolutions. **Le TSR des pairs y est déjà** : colonne `peer_group_tsr` de
  `pay_vs_performance`, lue au MCP le 2026-11-23 sur EOG (2025 : TSR 268,
  pairs 282,89 ; cinq exercices). Cette part de la feuille est donc livrée ;
  la mesure ne porte que sur ce qui manque autour : la **composition** du
  groupe de pairs, si l'émetteur la balise.
- edgartools 5.49 (venv) sait lire sans code neuf, dans l'instance XBRL du
  dépôt : `insider_trading_policy_adopted` (`ecd:InsiderTrdPoliciesProcAdoptedFlag`),
  `award_timing_mnpi_considered`, `award_dates_predetermined`,
  `mnpi_disclosure_timed_for_comp_value` (`ecd:AwardTmg*`, `ecd:MnpiDisc*`),
  et `awards_close_to_mnpi` (tableau de la règle 402(x) : attributions dans
  les quatre jours ouvrés d'une publication d'information privilégiée). Et
  `ProxySeason` / `ProxyContest` pour les courses aux procurations, à partir
  des formulaires de contestation (`DEFC14A`, `PREC14A`, `DFAN14A`…).
- Ces drapeaux ne vivent pas forcément dans la circulaire : la règle 408(b)
  les demande au **10-K** (partie III), souvent incorporés par renvoi à la
  circulaire. Où l'émetteur les balise réellement n'est pas connu : c'est C1.

La question : **sur les titres suivis, ces champs sont-ils balisés, dans quel
document, et une course aux procurations se repère-t-elle dans l'index des
dépôts de l'émetteur sans lire de texte ?**

## 1. Panel (15 titres)

- Titres suivis cotés aux US, 10-K attendus (même panel que R35-0) : `EOG`,
  `CRWD`, `TMDX`, `RS`, `MPWR`, `KEX`, `ARDX`.
- Titres suivis étrangers (20-F, 40-F) : `TTAM`, `RIO`, `NVO`, `VOXR`. Pas de
  DEF 14A attendu : ils sont lus pour **confirmer l'absence**, que la route
  devra dire comme un fait, pas comme une panne. Ils ne comptent dans aucun
  dénominateur.
- Témoins : `AAPL` (grand émetteur, balisage soigné) ; `JNJ` (l'exemple
  d'edgartools pour le tableau 402(x)) ; `PSX` (course aux procurations
  d'Elliott, saison 2025) et `DIS` (course de Trian, saison 2024), qui
  servent de **contrôle** à C4.

Dénominateur US : **11** titres (7 suivis + 4 témoins).

## 2. Ce qui est figé (`docs/phase0/circulaire-gouvernance-brut.json`)

Par titre :

- le dernier `DEF 14A` (sans amendement) et le dernier dépôt annuel (`10-K`,
  sinon `20-F` / `40-F`) : formulaire, date, numéro d'accès, XBRL présent ou
  non, durée de lecture en secondes ;
- dans chacune des deux instances, **tous** les faits `ecd:` dont le concept
  contient `InsiderTrd`, `AwardTmg`, `Mnpi`, `AwardsCloseTo`, `AwardExrcPrice`,
  `AwardGrantDateFairValue`, `AwardUndrlyg`, `UndrlygSecurityMktPriceChng`,
  `PeerGroup` : concept, période, valeur (texte tronqué à 2 000 caractères,
  longueur d'origine gardée), dimensions ;
- l'index des dépôts de l'émetteur : chaque formulaire de contestation
  (`DEFC14A`, `DEFC14C`, `PREC14A`, `PREC14C`, `DFAN14A`, `DEFN14A`, `PREN14A`,
  `DFRN14A`, `PRRN14A`, amendements compris) déposé depuis le 2023-11-23, avec
  sa date, son numéro d'accès et le CIK de chaque déposant tel que l'en-tête
  le donne.

Aucun champ n'est filtré au-delà : le tri se fait à l'analyse.

## 3. Critères, fixés avant la lecture

- **C1 — politique de trading des initiés.** Un titre est couvert si
  `InsiderTrdPoliciesProcAdoptedFlag` est balisé dans le DEF 14A **ou** le
  10-K. **Passe à 9/11.** On note aussi où : si 10-K seul chez 4 titres ou
  plus, la route doit lire le 10-K en plus de la circulaire (et C6 le chiffre).
  Échec : la politique n'est pas servie ; la feuille se ferme sur ce point.
- **C2 — calendrier des attributions (402(x)).** Couvert si au moins un des
  drapeaux `AwardTmgMnpiCnsdrdFlag`, `AwardTmgPredtrmndFlag`,
  `MnpiDiscTimedForCompValFlag` est balisé dans l'une des deux instances.
  **Passe à 9/11.** Même relevé du document.
- **C3 — tableau des attributions proches d'une info privilégiée.** Rare par
  construction (un émetteur l'évite). Aucun seuil de couverture. Mesuré :
  nombre de titres qui en portent une ligne, et part des lignes dont les
  quatre montants (prix d'exercice, juste valeur, titres, variation du cours)
  sont lus. **Sous 90 %**, la route sert chaque montant absent en `null`
  nommé. **Règle d'absence, fixée ici** : un tableau absent n'est servi comme
  « aucune attribution déclarée » que dans une instance couverte par C2 ;
  sinon c'est `null` (rien de balisé, rien à citer).
- **C4 — courses aux procurations.** **Contrôle** : PSX et DIS doivent
  montrer au moins un formulaire de contestation dans la fenêtre, dont au
  moins un déposé par un autre CIK que l'émetteur. Si l'un des deux témoins
  sort à zéro, **la détection par l'index est déclarée cassée** et les
  courses ne sont pas servies (un zéro n'y vaudrait rien). Contrôle tenu : la
  route sert la liste des dépôts de contestation (date, formulaire,
  déposant), sans issue ni jugement. Mesuré aussi : le nombre de titres
  suivis touchés.
- **C5 — composition des pairs.** Nombre de titres US dont une instance balise
  `PeerGroupIssuersFnNt`. **Passe à 9/11** : la composition est servie en
  texte, tronquée et dite telle. Sinon elle reste hors v1, comptée.
- **C6 — coût.** Durée médiane de lecture de l'instance 10-K, quand C1 ou C2
  l'exige. **Au-dessus de 10 s**, ces champs ne se lisent pas dans la route
  synchrone (déjà au plafond de 18 s sur un gros proxy, cf. la description de
  `ticker_governance`) mais dans un jeu reconstruit.
- **C7 — taille.** JSON compact (`separators=(",", ":")`) du bloc ajouté au
  pire titre (drapeaux, lignes 402(x), dépôts de contestation, composition
  tronquée). **Sous 20 000 octets** : ajouté au payload de gouvernance ;
  au-dessus, route à part.

## 4. Commandes

```
.venv/Scripts/python -m scripts.measure_circulaire_gouvernance --fetch   # lit la SEC, fige le brut
.venv/Scripts/python -m scripts.measure_circulaire_gouvernance           # relit le gel, rend C1-C7
```

Sortie 3 sans rien écrire si aucun contact SEC n'est posé ou si aucun titre
n'a répondu ; sortie 3 si le gel manque.

## 5. Résultats

Lu le **2026-11-23 à 23:43 UTC** depuis le pilote local (contact SEC posé sur
le poste, `#339`), code 0, 15 titres sur 15 ont répondu. Gel :
`docs/phase0/circulaire-gouvernance-brut.json` (≈ 150 Ko), analyse :
`docs/phase0/circulaire-gouvernance.json`. Aucun « @ » dans le gel ni dans
l'analyse. Le gel a été relu trois fois dans la même heure, chaque fois pour
un défaut de LECTURE trouvé en relisant le résultat (§5.1) ; les critères
n'ont pas bougé, sauf le nom d'un concept (C5), dit tel quel.

| titre | DEF 14A | politique | calendrier 402(x) | tableau 402(x) | pairs balisés | contestations |
|---|---|---|---|---|---|---|
| EOG | 2026-03-27 | oui (vrai) | oui | — | oui | 0 |
| CRWD | 2026-05-05 | oui (vrai) | oui | — | oui | 0 |
| TMDX | 2026-04-10 | oui (vrai) | oui | 5 lignes | oui | 0 |
| RS | 2026-04-02 | oui (vrai) | oui | — | oui | 0 |
| MPWR | 2026-04-30 | oui (vrai) | oui | — | oui | 0 |
| KEX | 2026-03-06 | oui (vrai, circulaire seule) | oui | — | oui | 0 |
| ARDX | 2026-04-29 | oui (vrai) | oui | — | oui | 0 |
| AAPL | 2026-01-08 | oui (vrai) | oui | — | oui | 0 |
| JNJ | 2026-03-11 | oui (vrai) | oui | 5 lignes | oui | 0 (9 sur d'autres sociétés) |
| PSX | 2026-04-02 | oui (vrai) | oui | — | oui | 51, dont 50 d'un autre déposant |
| DIS | 2026-01-22 | oui (vrai) | oui | — | oui | 122, dont 120 d'autres déposants |

Étrangers : `TTAM`, `RIO`, `NVO` (20-F), `VOXR` (40-F) n'ont **aucun DEF 14A**.
Le drapeau de politique est pourtant balisé dans le 20-F de TTAM et NVO
(vrai) et de RIO (**faux**) ; VOXR n'en balise aucun. Hors v1 : la route de
gouvernance est US seulement, et lire un 20-F coûte 24 s (RIO) à 40 s (NVO).

### 5.1 Trois défauts de lecture trouvés et corrigés avant de conclure

1. **Le CIK comparé en chaîne.** L'en-tête écrit `0001534701`, edgartools
   `1534701` : chaque dépôt de PSX lui-même passait pour celui d'un autre.
   Comparé en entier.
2. **Un dépôt de contestation peut viser une autre société.** JNJ porte
   9 `DFAN14A` déposés **par lui-même**, sur trois autres sociétés : l'index
   d'un émetteur liste ce qu'il dépose, pas seulement ce qui le vise. Le gel
   porte désormais la société visée (en-tête), et seuls les dépôts qui visent
   l'émetteur comptent. JNJ tombe à 0.
3. **edgartools appelle « date d'attribution » un champ qui n'en est pas
   une.** Dans `awards_close_to_mnpi`, sa colonne `grant_date` est la valeur
   de `AwardsCloseToMnpiDiscIndName`. **TMDX y écrit le nom du dirigeant**
   (« Waleed H. Hassanein, M.D. ») et date le fait au jour de l'attribution
   (2025-02-24 et 25) ; **JNJ y écrit la date en texte** (« 2/15/2025 ») et
   date le fait à la fin d'exercice (2025-12-28). Aucune des deux lectures
   n'est la date d'attribution chez les deux émetteurs.

Chacun est épinglé par un test (`tests/test_measure_circulaire_gouvernance.py`).

### 5.2 Les critères

- **C1 — 11/11 : PASSE.** Politique de trading balisée dans **la circulaire**
  chez les onze (KEX : circulaire seule, rien au 10-K). Aucun titre « 10-K
  seulement » : la route n'a pas à lire le 10-K. Toutes les valeurs sont
  « vrai » sur le panel US ; un « faux » existe (RIO, 20-F) : la route sert la
  valeur publiée, pas une présence.
- **C2 — 11/11 : PASSE.** Au moins un drapeau du calendrier balisé dans la
  circulaire chez les onze. Les drapeaux ne sont pas tous présents chez tous
  (MPWR balise « l'info privilégiée est prise en compte » au 10-K seulement) :
  chaque drapeau sort à `null` quand il n'est pas balisé, jamais à « faux ».
- **C3 — 2 titres sur 11 publient le tableau** (TMDX, suivi, et JNJ),
  **9/10 lignes complètes** (TMDX : une variation de cours absente chez
  Nicholas Corcoran). 90 % n'est pas sous le seuil : le montant absent sort
  en `null`, sans règle de plus. Mais §5.1-3 : **la route ne sert jamais de
  « date d'attribution »** ; elle sert, par ligne, le dirigeant (membre de
  l'axe), le texte publié et la date du fait, chacun nommé tel qu'il est.
- **C4 — contrôle TENU** : PSX (saison 2025 : 2025-03-04 → 2025-05-20, un
  seul autre déposant, CIK 1791786) et DIS (saison 2024 : 2023-11-30 →
  2024-04-02, deux autres déposants, CIK 1345471 et 1720183 ; les noms ne
  sont pas dans le gel et ne sont pas écrits ici). Aucun
  titre suivi touché depuis le 2023-11-23. **Mais coût mesuré après coup,
  hors protocole** (`mesures/`, non commité) : savoir qui vise qui exige
  l'en-tête de chaque dépôt, **84 s pour DIS (122 dépôts), 73 s pour PSX
  (51)**, 0,9 s pour EOG (0). Hors de portée d'une route synchrone : les
  courses aux procurations vont dans un jeu reconstruit (R42-1b), pas dans
  la route.
- **C5 — tel qu'écrit, 0/11 ; sur le bon concept, 11/11 : PASSE.** Le
  protocole nommait `PeerGroupIssuersFnNt`, qui n'existe dans aucune des
  22 instances ; le concept balisé est `PeerGroupIssuersFnTextBlock`. Écart
  de nom, pas de critère : l'intention écrite était « l'émetteur balise-t-il
  la composition ». Plus long : 8 755 caractères (JNJ, balisage HTML compris)
  — servi en texte nettoyé et tronqué, dit tronqué.
- **C6 — PASSE** : le 10-K n'est pas requis (C1, C2). Pour mémoire, sa
  lecture médiane est de 1,23 s.
- **C7 — 19 556 octets au pire (DIS), sous 20 000 : PASSE de justesse**, et
  seulement parce que DIS liste ses 122 dépôts de contestation. Sans eux
  (R42-1b à part), le bloc ajouté à la gouvernance pèse moins de 4 Ko.

### 5.3 Ce qui en sort

- **R42-1a** : dans `/governance` et `ticker_governance`, depuis le DEF 14A
  déjà lu (aucune lecture en plus) : les trois drapeaux du calendrier et
  celui de la politique (valeur publiée ou `null`), les lignes 402(x) telles
  que balisées (§5.1-3), la composition des pairs en texte. L'absence du
  tableau n'est servie comme « aucune attribution déclarée » que si un
  drapeau du calendrier est balisé (règle de C3).
- **R42-1b** : les courses aux procurations dans un jeu reconstruit (titres
  suivis, en-têtes lus hors route), avec planification, seuil `/health` et
  surveillant — les trois, ou rien.
- **R42-2** : l'affichage dans Gouvernance.
- **TSR des pairs** : déjà servi, rien à faire.
