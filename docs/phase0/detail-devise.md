# R89-2 — la vue détaillée d'une devise (Phase 0)

Sonde : `python -m scripts.measure_detail_devise` (`--fetch` relit Yahoo ; sans
option, rejoue le gel `detail-devise-gel.json`).

R89-1c sert la vue détaillée d'un indice avec le moteur commun
`app/services/market_detail.py`. Sa ligne de la file nomme le reste : « R89-2/3/4
ne doivent PAS réutiliser ce moteur sans mesure ». Une paire de devises n'est
pas un indice sur trois points, que cette Phase 0 tranche :

- **la base** : une paire n'a pas de dividende, mais son rendement « tenu »
  inclut le différentiel de taux (le portage), que le cours ne contient pas ;
- **le sens** : une paire est le prix d'une devise dans une autre. Le « plus
  haut » et la « baisse depuis le plus haut » d'EUR/USD décrivent l'euro ; ceux
  de la paire inverse décrivent le dollar, et ce ne sont pas les mêmes chiffres.
  Un seul bloc `drawdown` servi sans dire le sens serait une moitié de réponse ;
- **la source** : un cours de change Yahoo n'est pas une clôture de bourse. Il
  n'y a pas de séance au sens d'un marché fermé, et les historiques Yahoo de
  change portent des points aberrants connus. Les seuils de R89-1 (10 séances
  figées, saut de 25 %) sont faits pour des actions : 25 % en une séance n'est
  jamais arrivé à une paire du G10, ils ne verraient rien.

## Critères, posés le 2026-12-29 AVANT toute lecture

Panel : les dix paires de `YAHOO_FOREX` (`app/services/yfinance_service.py`),
toutes lues, aucune écartée d'avance.

- **C0 — la base.** `auto_adjust=True` et `auto_adjust=False` doivent coïncider
  sur toutes les séances (une paire n'a ni dividende ni division). S'ils
  coïncident, la base servie sera « cours de la paire, sans portage de taux » —
  et cette mention est **obligatoire** quel que soit le résultat : un rendement
  de change sans différentiel de taux n'est pas ce que rapporte une position
  tenue. Un seul écart, et la paire est examinée.
- **C1 — d'où vient le mois.** Comme R79 et R89-1 : rendement d'un mois tiré des
  séances, comparé aux bougies `1mo` de Yahoo, sur les mois entiers. 99 % des
  mois à 0,01 point près, sinon l'écart est écrit et les séances restent la
  source.
- **C2 — mois entiers, trous, week-ends.** Pour chaque paire : premier mois
  entier, aucun mois manquant ensuite (un trou est nommé, jamais comblé). En
  plus : le nombre de séances datées d'un samedi ou d'un dimanche. Plus de 1 %
  des séances d'une paire en week-end, et la définition du mois
  (`MONTH_DEFINITION`, « dernière séance du mois ») est à revoir avant la route.
- **C3 — séances figées et sauts, seuils de change.**
  - **série figée** : au moins **5** clôtures identiques consécutives (un cours
    de change coté à quatre décimales et plus ne reste pas identique cinq
    séances de suite sur un marché ouvert). L'historique servi d'une paire qui
    en porte une commence APRÈS la dernière, et la coupure est écrite ;
  - **saut** : une variation d'une séance de plus de **5 %** en valeur absolue.
    Chacun est listé avec sa date et rapproché d'un événement daté (fin du
    plancher EUR/CHF de la BNS le 2015-01-15, par exemple) ;
  - **aller-retour** : un saut suivi, la séance d'après, d'un mouvement de sens
    contraire qui en efface au moins 80 %. C'est la signature d'un point
    aberrant, pas d'un marché. **Toute paire qui en porte un** a ses points
    nommés, et la route ne s'ouvre pas avant qu'une règle de traitement soit
    décidée (écarter le point en le disant, ou servir tel quel en le disant) ;
    cette Phase 0 ne la décide pas.
- **C4 — le sens.** Pour chaque paire, la baisse maximale depuis le plus haut
  est calculée dans les deux sens (le cours, et son inverse 1/cours). Si l'écart
  entre les deux dépasse **5 points** pour au moins une paire, un bloc unique
  `drawdown` est refusé : la vue servira la baisse **de chaque devise contre
  l'autre**, nommée par son code (`EUR` contre `USD`, puis `USD` contre `EUR`),
  et sa taille est comptée en C6. Sous 5 points partout, un bloc unique suffit,
  avec le sens écrit.
- **C5 — la saisonnalité dépasse-t-elle le hasard ?** Même test que R79 et
  R89-1 : variance des douze moyennes par mois du calendrier, contre 2 000
  mélanges (graine 89). Au plus une paire sur dix sous 5 % : la note dira que
  ces écarts ne se distinguent pas du hasard ; au-delà, elle donnera le nombre
  de paires. Les dix essais ne sont pas indépendants (sept paires sur dix ont
  l'USD, quatre l'EUR) : ce sera écrit à côté du nombre.
- **C6 — le coût.** Lecture à froid de la série quotidienne complète : au plus
  5 s par paire. Réponse du moteur commun (`market_detail.compute`, découpage
  de R89-1b compris) en JSON compact, **avec le second bloc de baisses si C4
  l'exige** : au plus **102 400 octets** pour la paire la plus lourde.
  Au-dessus, la courbe des baisses passe de la semaine au mois et la taille
  est remesurée ; si elle dépasse encore, la route ne s'ouvre pas.

## Ce que cette Phase 0 ne fait pas

Elle ne touche pas `app/`, ne décide pas du traitement d'un point aberrant
(C3), et ne mesure pas le portage : servir un rendement « tenu » demanderait
les taux courts des deux devises, que ni Yahoo ni le moteur ne portent.
