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

## Mesures du 2026-12-29 (11:02 UTC, depuis le poste, sans clé)

Protocole poussé au commit `ef27c752` avant la lecture. Deux lectures : celle
de 11:02 UTC, puis celle de 11:05 UTC qui ajoute le diagnostic plus bas et
**qui est le gel commité**. Les chiffres du tableau sont identiques dans les
deux ; seules la lecture à froid (C6) et l'unique écart C0 d'USD/JPY
diffèrent, dits à leur place.

| paire | première séance | séances | C1 (mois à 0,01 pt) | C3 sauts > 5 % (dont allers-retours) | C4 baisse max cours / inverse (écart) | C5 p | C6 un sens / deux sens / deux sens au mois (octets) |
|---|---|---|---|---|---|---|---|
| EUR/USD | 2003-12-01 | 5 987 | **53,45 %** | 10 (5) | -39,98 / -26,97 (**13,0**) | 0,630 | 46 925 / 75 716 / 32 040 |
| GBP/USD | 2003-12-01 | 5 999 | **55,27 %** | 1 (0) | -49,12 / -22,41 (**26,7**) | 0,282 | 46 842 / 75 735 / 31 953 |
| USD/JPY | 1996-10-30 | 7 821 | **56,23 %** | 9 (3) | -48,55 / -53,78 (**5,2**) | 0,561 | 59 842 / **97 530** / 40 296 |
| USD/CHF | 2003-09-17 | 6 053 | **53,79 %** | 4 (1) | -47,84 / -29,84 (**18,0**) | 0,430 | 47 355 / 76 617 / 32 246 |
| USD/CAD | 2003-09-17 | 6 055 | **53,79 %** | 0 | -34,18 / -37,58 (3,4) | 0,602 | 46 975 / 76 244 / 32 159 |
| AUD/USD | 2006-05-16 | 5 363 | **67,35 %** | 8 (1) | -47,96 / -45,14 (2,8) | 0,382 | 42 314 / 68 518 / 29 235 |
| NZD/USD | 2003-12-01 | 5 988 | **57,45 %** | 2 (0) | -39,76 / -44,15 (4,4) | 0,821 | 46 861 / 76 127 / 32 144 |
| EUR/GBP | 1999-01-04 | 7 287 | **55,99 %** | 3 (1) | -28,97 / -41,47 (**12,5**) | **0,047** | 55 618 / 90 933 / 37 741 |
| EUR/JPY | 2003-01-23 | 6 212 | **52,45 %** | 5 (0) | -44,44 / -49,77 (**5,3**) | 0,228 | 48 187 / 78 264 / 33 034 |
| EUR/CHF | 2003-01-23 | 6 210 | **59,09 %** | 5 (1) | -46,41 / -18,52 (**27,9**) | 0,609 | 48 249 / 77 817 / 32 878 |

- **C0 tenu** : 0 écart entre cours ajusté et brut sur neuf paires ; USD/JPY en
  porte **un** sur 7 821 à la lecture de 11:02, **zéro** à celle de 11:05 :
  un écart qui ne se reproduit pas à trois minutes d'intervalle est une
  réponse instable de la source, pas une propriété de la paire. Base servie : « cours de la paire, sans
  portage de taux », mention obligatoire de toute façon.
- **C1 manqué sur les dix**, et de loin : 52 % à 67 % des mois seulement à
  0,01 point des bougies `1mo` (pire écart 2,87 points, EUR/JPY 2023-04). Les
  séances restent la source, comme le prévoit le protocole — mais le
  diagnostic ci-dessous montre que **ces séances ne sont pas des clôtures**.
- **C2 tenu au mois** (aucun mois manquant, **aucune séance de week-end** sur
  les dix), **mais le critère était trop grossier** : août 2008 n'a que
  **5 séances** sur EUR/USD et USD/JPY (le 8 et du 26 au 29), **4** sur
  EUR/JPY et EUR/CHF, contre 21 sur les six autres. Voir le diagnostic.
- **C3** : une série figée, **EUR/CHF du 2012-05-17 au 2012-05-23, 5 clôtures
  à 1,2010** — pendant le plancher de 1,20 de la Banque nationale suisse
  (2011-09-06 au 2015-01-15). La règle écrite couperait l'historique d'EUR/CHF
  après le 2012-05-23 et ferait perdre neuf ans : elle supposait qu'une série
  figée est un défaut de source, et celle-ci est un régime de marché daté.
  **Contradiction nommée, non tranchée ici.** **Douze allers-retours**, donc la
  route ne s'ouvre pas avant une règle de traitement (protocole).
- **C4 : sept paires sur dix au-delà de 5 points.** Un bloc `drawdown` unique
  est refusé : la vue servira la baisse de chaque devise contre l'autre.
  L'écart va jusqu'à 27,9 points (EUR/CHF : l'euro a perdu 46,4 % face au
  franc, le franc au plus 18,5 % face à l'euro).
- **C5 : une paire sur dix sous 5 %** (EUR/GBP, p = 0,047). La note dira que
  ces écarts ne se distinguent pas du hasard, avec la réserve des essais non
  indépendants.
- **C6 : taille tenue ; lecture manquée de 0,01 s à froid.** La paire la plus
  lourde, USD/JPY, pèse **97 530 octets** avec les deux blocs de baisses à la
  semaine, sous les 102 400 (marge 4,8 %), et 40 296 avec les baisses au mois.
  La lecture la plus longue est **5,01 s** au tout premier appel de la session
  de 11:02 (EUR/USD, donc à froid au sens strict) ; les neuf suivantes entre
  0,19 et 0,23 s, et 0,77 s au plus à la lecture de 11:05. R89-1 avait vu le
  même effet (3,97 s au premier appel, 0,68 s ensuite). Le critère est manqué
  tel qu'il est écrit ; la marge (0,2 %) ne justifie pas de le réécrire après
  coup, et la route devra relire ce temps en production.

## Diagnostic, hors critères : ce que Yahoo appelle « clôture » d'une paire

Les critères ne le demandaient pas ; C1 et les allers-retours l'imposaient.
Rejoué par la sonde (fonction `diagnostic`, clé `diagnostic` du gel : part
des clôtures collées à l'ouverture par année, barres OHLC des trois chocs
datés, séances d'août 2008).

1. **La « clôture » est un cours d'ouverture.** Sur les trois chocs datés lus
   un par un (introduction du plancher suisse le 2011-09-06, sa fin le
   2015-01-15, le vote du Brexit annoncé le 2016-06-24), la barre du jour de
   l'événement porte le choc dans son plus bas ou son plus haut, **mais sa
   clôture est égale à son ouverture** : EUR/CHF le 2015-01-15, ouverture
   1,2008, plus bas 0,8643, « clôture » 1,2008 ; le choc n'apparaît dans les
   clôtures que le 2015-01-16 (-17,21 %). Même chose pour GBP/USD le
   2016-06-24 (plus bas 1,3239, « clôture » 1,4558 = ouverture) et USD/CHF le
   2011-09-06. Sur tout l'historique : **la clôture est à moins de 0,05 % de
   l'ouverture sur 57 % (USD/JPY) à 77 % (AUD/USD) des séances**, et sur
   EUR/USD, de **4 % à 19 % des séances par an jusqu'en 2009, puis 95 % à
   100 % chaque année depuis 2011** (42,5 % en 2010). La série change donc de
   convention autour de 2010 : avant, une vraie clôture ; après, un cours de
   début de journée, soit en pratique **la clôture de la veille, datée du
   lendemain**. Tout rendement mensuel « dernière séance du mois » est décalé
   d'une séance depuis 2011, et un rendement qui enjambe 2010 mêle les deux
   conventions. C'est très probablement la cause de C1 (les bougies `1mo`
   suivent une troisième convention : la règle « première séance du mois
   suivant » ne les retrouve que sur 0,7 % à 2,6 % des mois).
2. **Des séances rangées jour et mois inversés.** Les huit allers-retours
   d'EUR/USD (5) et d'USD/JPY (3) tombent tous un 8 du mois de 2008 (01-08,
   02-08, 04-08, 09-08, 10-08, 12-08), et **la date inversée manque à chaque
   fois** : août 2008 ne porte que le 8 et les 26 à 29. Les séances du 1er au
   12 août 2008 sont rangées au 8 des mois 1 à 12 (EUR/USD au 2008-12-08 :
   1,4918, le cours de la mi-août 2008, contre 1,27 la veille), et celles du
   13 au 25 août manquent tout court. EUR/JPY et EUR/CHF n'ont que 4 séances
   en août 2008 (du 26 au 29) et aucun saut de plus de 5 % ces mois-là : si
   leurs séances d'août sont aussi rangées ailleurs, l'écart reste sous le
   seuil et C3 ne le voit pas. Le défaut est au moins aussi large que les
   trous d'août, plus large que les allers-retours. Le
   contrôle au mois de C2 ne pouvait pas le voir : chaque mois a au moins une
   séance.
3. **Les quatre autres allers-retours ne s'expliquent pas pareil** :
   EUR/GBP le 2022-10-10 à 0,9790 (la paire n'a pas dépassé 0,93 en 2022,
   point isolé) ; USD/CHF et EUR/CHF le même jour, 2009-02-06, dont la date
   inversée existe mais ne coïncide pas (écarts 2,0 et 7,8 %) ; AUD/USD le
   2008-10-10, compatible avec la volatilité d'octobre 2008 — rien ne permet
   ici de dire si c'est un défaut.

## Ce que ça tranche

**La route ne s'ouvre pas sur Yahoo telle quelle.** Le gabarit, lui, passe :
deux blocs de baisses (C4) tiennent sous le plafond (C6), la base est claire
(C0), la saisonnalité aura sa note (C5). Ce qui manque, c'est un cours de
change daté juste. La Banque centrale européenne publie chaque jour ouvré un
**taux de référence à 14 h 15 (heure de Francfort)**, déjà lu par le dépôt
(`app/services/ecb.py`, `EXR.D.{devise}.EUR.SP00.A`), pour les sept devises du
panel face à l'euro : les quatre paires en euro s'y lisent directement, les
six autres par croisement. L'étape suivante, **R89-2b**, mesure cette source
contre Yahoo avec ses critères posés d'avance (profondeur, trous, chocs datés
au bon jour, écart des croisements à la paire Yahoo depuis 2011), et décide
laquelle sert la vue — ou le découpage de l'historique si Yahoo reste seul.

## Ce que cette Phase 0 ne fait pas

Elle ne touche pas `app/`, ne décide pas du traitement d'un point aberrant
(C3), et ne mesure pas le portage : servir un rendement « tenu » demanderait
les taux courts des deux devises, que ni Yahoo ni le moteur ne portent.
