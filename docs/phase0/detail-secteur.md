# R79 — la vue détaillée d'un secteur (Phase 0)

Sonde : `python -m scripts.measure_detail_secteur` (`--fetch` relit Yahoo ; sans
option, rejoue le gel `detail-secteur-gel.json`).

## Critères, posés le 2026-12-13 AVANT toute lecture

R78 a déjà établi la profondeur (SPDR depuis le 1998-12-22, XLRE 2015-10-08, XLC
2018-06-19), l'absence de trou et le poids du mensuel servi par `/ohlcv`. Reste à
trancher, sur les onze ETF, clôture quotidienne ajustée, `period=max` :

- **C1 — d'où vient le mois.** Rendement d'un mois = dernière séance du mois sur
  dernière séance du mois précédent, tiré des séances. Comparé aux bougies `1mo`
  de Yahoo, sur les mois entiers. Les séances suffisent si 99 % des mois sont à
  0,01 point près ; sinon les séances sont gardées quand même (elles seules
  portent des prix datés) et l'écart est écrit.
- **C2 — mois entiers.** Le premier rendement mensuel attendu est 1999-01 pour
  les neuf ETF d'origine, 2015-11 pour XLRE, 2018-07 pour XLC ; aucun mois
  manquant ensuite. Un mois n'est entier que si la série porte une séance d'un
  mois POSTÉRIEUR.
- **C3 — asymétrie et aplatissement.** Servis seulement si l'erreur-type par
  bootstrap (2 000 tirages, graine 79, rendements mensuels) est au plus de 0,5
  pour l'asymétrie et de 1,0 pour l'aplatissement en excès, sur le PIRE des onze.
  Sinon, ils ne sont pas servis du tout.
- **C4 — la saisonnalité dépasse-t-elle le hasard ?** Par ETF : variance des douze
  moyennes par mois du calendrier, comparée à 2 000 mélanges des mêmes
  rendements (graine 79). Sous 5 % pour au plus deux ETF sur onze, la réponse
  servira une phrase disant que ces écarts ne se distinguent pas du hasard ; au-
  dessus, elle servira le nombre d'ETF concernés. Dans les deux cas la
  saisonnalité est servie, avec l'effectif de chaque mois.
- **C5 — le coût.** Lecture à froid de la série quotidienne complète : au plus
  5 s pour chacun des onze. Réponse complète, en JSON compact : au plus la moitié
  du plafond MCP (102 400 octets) pour le plus lourd. Au-dessus, la courbe des
  baisses passe de la semaine au mois.

## Mesures du 2026-12-13 (17:30 UTC, depuis le poste, sans clé)

- **C1 tenu** : 100 % des mois à 0,01 point près, pire écart **0,0002 point**. Une
  lecture quotidienne suffit, les bougies `1mo` ne sont pas lues.
- **C2 tenu** : premiers rendements 1999-01 (335 mois), 2015-11 pour XLRE (133),
  2018-07 pour XLC (101). Aucun mois manquant.
- **C3 refusé** : l'asymétrie tient (pire erreur-type 0,38), **l'aplatissement non**
  (1,03 sur XLE, pour 1,0). La règle les liait : ni l'un ni l'autre n'est servi.
- **C4** : **un ETF sur onze** sous 5 % (XLB, 0,9 %) ; les dix autres de 7,4 % à
  78 %. Sur onze essais, le hasard seul en donne un dans quatre cas sur dix. La
  saisonnalité part avec sa note.
- **C5 tenu** : lecture à froid 0,65 s au plus. Réponse de la vraie route sur les
  onze ETF, sans cache : **23 558 octets (XLC) à 76 041 (XLK)**, 0,95 s au plus.
  La courbe des baisses reste hebdomadaire.

Recoupement avec des faits connus, sur la réponse de la route : XLK perd 82,0 %
du 2000-03-27 au 2002-10-09 et ne revient qu'en 2017 ; XLF 82,7 % du 2007-06-01
au 2009-03-06.

## R88 — relu sur la route DÉPLOYÉE, le 2026-12-18 vers 03:05 UTC

Lecture attendue, écrite par R79 avant la mise en production :
`markets_sector_detail("XLK")` sert `first_session` **1998-12-22** et un
`max_drawdown_pct` proche de **-82,05**. Lu par le MCP FinTerminal, sur ce qui
est servi :

- **Statut** : `http_status` 200, réponse rangée sous `body` — le serveur MCP ne
  range sous `body` qu'un corps que `response.json()` a lu (`app/mcp_server.py`,
  sinon `detail` porte le texte brut). Le type servi est donc bien du JSON, pas
  une page d'erreur rendue en 200.
- **Octets** : la réponse n'a pas été refusée par `too_large`, qui compte les
  octets SERVIS avant toute lecture : elle tient sous le plafond de 102 400
  octets. Côté client, 74,3 Ko de texte — chiffre du connecteur, qui réécrit le
  JSON (doctrine, 24-1), donc pas une taille serveur ; il recoupe les
  **76 041 octets** mesurés sur la vraie route en Phase 0 (C5).
- **`first_session`** : **1998-12-22** — égal à l'attendu. `as_of` 2026-12-16,
  7 039 séances, `excluded_partial` 2026-12-17, `dropped_rows` 0.
- **`max_drawdown_pct`** : **-82,0465** — égal à l'attendu à l'arrondi près ; pic
  2000-03-27, creux 2002-10-09, retour le 2017-03-01 (3 622 séances), les mêmes
  dates que le recoupement de R79.

Aucun écart : pas de dette ouverte. La famille « secteurs » est vérifiée sur sa
première instance, R89 (les sept familles restantes) peut porter le gabarit.
