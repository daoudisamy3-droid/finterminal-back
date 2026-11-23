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

(à remplir après la lecture)
