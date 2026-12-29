# R89-2b — la devise en détail : le taux de référence BCE contre Yahoo (Phase 0)

Sonde : `python -m scripts.measure_detail_devise_bce` (`--fetch` relit la BCE
et Yahoo ; sans option, rejoue le gel `detail-devise-bce-gel.json`).

R89-2 (`#1490`, `docs/phase0/detail-devise.md`) a validé le gabarit et refusé
la source : depuis 2011 la « clôture » Yahoo d'une paire est son cours
d'ouverture, et douze séances de 2008-2009 sont des allers-retours (août 2008
rangé jour et mois inversés). Cette Phase 0 mesure l'autre source déjà lue par
le dépôt : le **taux de référence de la Banque centrale européenne**, publié
chaque jour ouvré TARGET vers 14 h 15 (heure de Francfort),
`EXR.D.{devise}.EUR.SP00.A` (`app/services/ecb.py`), la devise cotée pour
1 EUR.

Panel : les dix paires de `YAHOO_FOREX`, aucune écartée d'avance. Sept séries
BCE (USD, JPY, GBP, CHF, CAD, AUD, NZD). Quatre paires se lisent directement
(EUR/USD, EUR/GBP, EUR/JPY, EUR/CHF) ; les six autres par croisement le même
jour : X/Y = (Y pour 1 EUR) / (X pour 1 EUR), par exemple
GBP/USD = USD/EUR ÷ GBP/EUR. Un croisement n'existe qu'aux dates où les deux
séries ont une valeur ; il n'est jamais comblé.

## Critères, posés le 2026-12-29 AVANT toute lecture

- **B0 — couverture.** Les sept séries répondent, et la première observation
  de chacune est au plus tard le **1999-01-04**.
- **B1 — trous.** Un jour ouvré (lundi à vendredi) sans valeur est un trou,
  sauf s'il est une fermeture TARGET (1er janvier, Vendredi saint, lundi de
  Pâques, 1er mai, 25 et 26 décembre). **Au plus 0,5 % des jours ouvrés** par
  série, chaque trou nommé. Par paire croisée : nombre de dates où une seule
  des deux séries a une valeur (le croisement y manque).
- **B2 — chocs datés au bon jour.** Pour chaque événement, le plus grand
  mouvement absolu d'une séance dans la fenêtre de cinq séances avant et après
  doit tomber **le jour même** :
  - 2011-09-06 (BNS, plancher à 1,20, annoncé vers 10 h) : EUR/CHF et USD/CHF ;
  - 2015-01-15 (BNS, fin du plancher, 10 h 30) : EUR/CHF et USD/CHF ;
  - 2016-06-24 (résultat du vote britannique, connu avant l'ouverture) :
    EUR/GBP et GBP/USD.
  Six cas sur six. Yahoo en mettait deux événements sur trois le lendemain
  (R89-2, diagnostic).
- **B3 — points aberrants BCE.** Mêmes règles que R89-2 (C3) : saut d'une
  séance au-delà de **5 %**, aller-retour si la séance suivante efface au moins
  **80 %** du saut. **Zéro aller-retour** sur les dix paires ; chaque saut
  listé et rapproché d'un événement daté.
- **B4 — accord de niveau avec Yahoo depuis 2011-01-01** (information, ne
  décide pas). Pour chaque date BCE J : écart relatif à la « clôture » Yahoo
  datée J, puis à celle de la séance Yahoo suivante. Médiane de l'écart absolu
  par alignement et par paire : **au plus 0,3 %** sur les dix (sinon un défaut
  d'unité ou de sens). Prédiction écrite d'avance : l'alignement « séance
  suivante » a la plus petite médiane sur au moins huit paires sur dix
  (14 h 15 à Francfort est plus près de la fin de journée J que de celle de
  J-1). Écarts de plus de 3 % listés, avec le côté qui porte l'aller-retour.
- **B5 — les douze allers-retours Yahoo de R89-2 vus par la BCE.** Mouvement
  BCE de la paire à ces dates. Prédiction : aucun au-delà de 5 %.
- **B6 — la règle des séances figées.** Suites d'au moins **5** fixings
  identiques, par paire. Règle tranchée d'avance selon le résultat :
  - toutes dans un régime daté (plancher EUR/CHF du 2011-09-06 au 2015-01-15)
    ou aucune : **on nomme la suite dans la réponse, on ne coupe jamais
    l'historique** ; la coupure de R89-1 reste une règle d'action et d'indice ;
  - une suite hors d'un régime daté : défaut de source, l'historique servi de
    la paire commence après elle (règle de R89-1), coupure écrite.
- **B7 — le point aberrant.** Si B3 donne zéro aller-retour : **servi tel
  quel**, et la route nommera tout saut de plus de 5 % avec sa date (on ne
  retire jamais un point d'une source officielle). Sinon : points nommés, la
  route reste fermée, comme pour Yahoo.
- **B8 — le coût.** Lecture à froid de chaque série complète : **au plus 5 s**.
  Réponse du moteur commun (`market_detail.compute`, découpage de R89-1b,
  baisses dans les deux sens comme l'exige C4 de R89-2) en JSON compact :
  **au plus 102 400 octets** pour la paire la plus lourde.
- **B9 — saisonnalité** (rejouée, note seulement) : même test que R89-2 (C5),
  2 000 mélanges, graine 89, sur les mois tirés des fixings BCE.

**Décision, fixée d'avance.** La BCE sert la vue détaillée d'une devise si B0,
B1, B2, B3 tiennent sur les dix paires et que B8 tient en taille. Base servie
alors : « taux de référence BCE (14 h 15, Francfort), sans portage de taux »,
mention obligatoire — un fixing indicatif n'est pas un cours négociable. Si
l'un manque, la route reste fermée et la cause est écrite.
