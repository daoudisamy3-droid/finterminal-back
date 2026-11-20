# F11-0 — Séances des places : Phase 0

Feuille : « État des séances par région » (Marchés › Indices · Forex ·
Matières), préalable des horloges du front (F13). Rejouable :
`python -m scripts.measure_seances_places` (relit les transcriptions déposées
dans `docs/sources/` et les compare au calendrier installé).

**Ce document est écrit et poussé AVANT toute lecture de valeur.** Les critères
ci-dessous ne bougent plus après ce commit ; un écart se dit au §5, jamais en
réécrivant le §3.

## 1. La question

La route voulue dit, pour chaque place : ouverte ou fermée maintenant, et la
prochaine ouverture ou fermeture. L'Arborescence proposait `yf.Market` (Yahoo),
qui ne rend qu'un état instantané « sans table de jours fériés » : il ne peut
pas dire la prochaine ouverture. Le dépôt sert déjà la séance d'une place pour
la fiche d'ordre (lot 8b-2, `app/services/market_session.py`) à partir de
`exchange_calendars`, sur **cinq places seulement** — celles recoupées en
Phase 0 (`docs/phase0/fiche-ordre.md` §4), parce que servir un calendrier jamais
relu serait affirmer des jours fériés qu'on n'a pas lus.

**La bibliothèque** (crible du 2026-11-18) : `gerrymanoim/exchange_calendars`,
licence **Apache-2.0**, non archivé, dernier commit sur `master` le
2026-11-14, déjà épinglée en 4.13.2 (`requirements.txt`). Le README la dit
fermée hors séance régulière (pré-ouverture, enchères et pause de midi
comprises). GitDiagram ne connaît pas le dépôt (404) ; Gitingest du README et
de `exchange_calendar.py` lu (30,6 k jetons). Aucun service payant, aucune clé.

Avant d'écrire la route, il faut savoir **quelles places** ont un calendrier
conforme à ce que leur opérateur publie.

## 2. Ce qui est figé avant la lecture

**Les dix places candidates** : celles des indices que sert `markets_indices`
et celles du portefeuille.

| place | MIC | opérateur |
|---|---|---|
| New York (NYSE) | XNYS | NYSE |
| New York (Nasdaq) | XNAS | Nasdaq |
| Toronto | XTSE | TMX |
| Londres | XLON | London Stock Exchange |
| Paris | XPAR | Euronext |
| Francfort (Xetra) | XETR | Deutsche Börse |
| Tokyo | XTKS | JPX |
| Hong Kong | XHKG | HKEX |
| Séoul | XKRX | KRX |
| Sydney | XASX | ASX |

**Le témoin** : pour chaque place, la page de l'opérateur qui publie ses jours
de fermeture et ses horaires, téléchargée le jour de la lecture et déposée dans
`docs/sources/` (URL, SHA-256, date de lecture, date que la page se donne,
transcription des seuls passages utilisés). Jamais un résumé de moteur de
recherche, jamais de mémoire.

**La période** : du 2026-01-01 à la fin de la dernière année que l'opérateur
publie, bornée par `last_session` du calendrier installé.

**Ce qui se compare** (jours ouvrés du lundi au vendredi seulement) :

- **fermetures** : l'ensemble des jours de semaine sans séance selon le
  calendrier contre l'ensemble des jours de fermeture complète publiés ;
- **séances spéciales** : clôtures anticipées et ouvertures retardées publiées
  contre celles du calendrier, avec leur heure locale ;
- **horaires réguliers** : ouverture et clôture de la séance continue (et la
  pause de midi pour Tokyo et Hong Kong), heure locale, sur une séance ordinaire
  de la période.

## 3. Les critères

- **C1 — fermetures** : zéro écart sur la période, dans les deux sens (un jour
  fermé que le calendrier ignore, ou un jour ouvert qu'il ferme).
- **C2 — séances spéciales** : zéro écart sur la période, date et heure.
- **C3 — horaires** : ouverture, clôture et pause identiques à la minute.
- **C4 — témoin lisible** : la page rend 200 et porte la liste de la période ;
  sinon la place n'est pas jugée (ni servie, ni dite fausse).

**Décision fixée d'avance** :

- une place sert **si et seulement si** C1 à C4 tiennent ; une place qui tombe
  est nommée avec l'écart, jamais corrigée à la main dans le code (un correctif
  se propose en amont, à la bibliothèque) ;
- si au moins une place par région (Amériques, Europe, Asie-Pacifique) tient,
  **F11-1** code la route à la requête (calcul local, aucune lecture réseau,
  aucune table, donc ni cron ni `/health`) et un outil MCP en lecture ; sinon
  F11 se bloque avec la mesure ;
- les fermetures imprévisibles (typhon à Hong Kong, deuil national) ne sont
  dans aucun calendrier publié d'avance : la route le dira dans sa réponse.

Descriptif, sans critère : nombre de jours de fermeture par place, places à
pause, bornes du calendrier.

## 4. Découpage

F11-0 (cette mesure), F11-1 (la route et l'outil MCP), puis F13 (les horloges
du front) derrière F11-1.

## 5. Résultats

Lu le 2026-11-18 entre 12:47 et 12:51 UTC depuis le poste de Daoudi (pilote
local), après le commit du protocole (`4537cd7`). Pages et empreintes :
`docs/sources/places-calendriers-2026-11-18.md` ; transcription :
`docs/phase0/seances-places-temoins.json` ; sortie :
`docs/phase0/seances-places.json` (`exchange_calendars` 4.13.2, fenêtre bornée au
2027-11-18, `last_session` du jour de la lecture). Rejoué par
`tests/test_measure_seances_places.py`.

| place | fenêtre jugée | C1 fermetures (opérateur / calendrier) | C2 séances spéciales | C3 horaires | sert |
|---|---|---|---|---|---|
| XNYS | 2026-01-01 → 2027-11-18 | **18 / 18**, zéro écart | 2 / 2, 13:00 | 09:30–16:00 | **oui** |
| XNAS | 2026 seulement (la page ne porte que 2026) | **10 / 10** | 2 / 2, 13:00 | 09:30–16:00 | **oui** |
| XTSE | 2026-01-01 → 2027-11-18 | **18 / 18** | 1 / 1, 13:00 | 09:30–16:00 | **oui** |
| XLON | **2026-08-31** → 2027-11-18 (la page a retiré les jours passés) | **9 / 9** | 2 / 2, 12:30 | 08:00–16:30 | **oui** |
| XPAR | 2026-01-01 → 2027-11-18 | **8 / 8** | dates 2 / 2, **heure non publiée** (non jugé) | **non publiés** hors connexion client (non jugé) | non |
| XETR | 2026-01-01 → 2027-11-18 | **10 / 10** | **tombe** : clôture à 14:00 le 2026-12-30 au calendrier, la page dit seulement « deviating trading hours may apply » et renvoie à une circulaire | 09:00–17:30 | non |
| XTKS | 2026-01-01 → 2027-11-18 | **34 / 34** (dont le 22 septembre 2026, férié par la règle du jour encadré) | aucune | 09:00–15:30, pause 11:30–12:30 | **oui** |
| XHKG | — | liste illisible (C4) | — | — | non |
| XKRX | — | liste chargée en JavaScript (C4) | — | — | non |
| XASX | 2026-01-01 → 2027-11-18 | **12 / 12** (ANZAC Day 2027 ouvert, des deux côtés) | 2 / 2, 14:10 | **tombe à la lettre** : ouverture « 09:59:45, randomised 15 seconds » contre 10:00 | non |

**Aucun écart de jour, nulle part** : sur les huit places dont la liste est
lisible, 119 fermetures publiées, 119 au calendrier, les mêmes. Les trois places
écartées le sont sur une **heure**, jamais sur un jour.

**Écarts au protocole, dits ici et non corrigés au §3** : la fenêtre de Londres
part du 2026-08-31 (premier jour que la page porte encore) ; celle du Nasdaq
s'arrête au 2026-12-31 ; les horaires de Toronto, Londres, Tokyo et Sydney sont
lus sur une seconde page du même opérateur (pages `tsxh`, `lse-params.xlsx`,
`jpxh`, `asxh`), parce que la page du calendrier ne les porte pas.

**Décision** (`decision` : `F11-1_route_a_la_requete`) : une place au moins par
région tient (Amériques : XNYS, XNAS, XTSE ; Europe : XLON ; Asie-Pacifique :
XTKS). **F11-1** code une route à la requête sur ces **cinq places et elles
seules**, calcul local par `exchange_calendars`, sans lecture réseau ni table
(donc ni cron ni `/health`), et un outil MCP en lecture. La pause de midi de
Tokyo se sert comme un état fermé nommé. Une fermeture imprévisible n'est dans
aucun calendrier : la réponse le dit.

**Ce que la mesure ne dit pas, et comment le lever** :

- **Paris** : il manque les horaires et l'heure des demi-journées, publiés
  seulement sur `connect2.euronext.com` (connexion client) ou dans l'annexe de
  fin d'année des Instructions 4-01/4-03. Le calendrier dit 09:00–17:30 et
  14:05 les 24 et 31 décembre 2026 ; ces chiffres ne sont pas recoupés.
- **Francfort** : la circulaire « Final trading session 2026 » (049/2026 ou
  050/2026, publiée le 30 octobre) fixe l'heure du 30 décembre ; la lire
  tranche l'écart dans un sens ou dans l'autre.
- **Sydney** : l'écart est de quinze secondes au plus, aléatoire par
  construction ; c'est une règle à fixer (heure nominale ou fenêtre), pas une
  erreur de jour.
- **Hong Kong et Séoul** : trouver la page de jours fériés lisible sans
  JavaScript (ou la pièce PDF de l'opérateur).

Ces quatre lectures font une étape à part, **F11-0b**, qui n'empêche pas F11-1 :
une place recoupée plus tard s'ajoute à la liste servie sans changer la forme.

## 6. F11-0b-1 — Francfort (XETR), relu le 2026-11-20

Lu le 2026-11-20 vers 09:35 UTC depuis le poste de Daoudi (pilote local) ; les
critères du §3 n'ont pas bougé. Pièces et empreintes :
`docs/sources/deutsche-boerse-final-trading-session-2026.md` (PDF déposé à côté).

Les circulaires **049/2026 et 050/2026** (« Oct 30, 2026 ») ne portent aucune
heure : elles annoncent que la dernière séance, le mercredi 30 décembre 2026,
« will close earlier than usual », et renvoient à une annonce officielle
publiée sur la page du calendrier. Cette annonce (PDF d'une page) donne pour
Xetra « from 2.00 p.m. Closing auction call » (CET), au lieu de 17:30 un jour
ordinaire : **la séance continue s'arrête à 14:00, l'heure du calendrier**
(`exchange_calendars` 4.13.2, clôture du 2026-12-30 à 13:00 UTC).

| place | fenêtre jugée | C1 | C2 | C3 | sert |
|---|---|---|---|---|---|
| XETR | 2026-01-01 → 2027-11-18 | **10 / 10** (inchangé) | **1 / 1, 14:00** (tombait le 2026-11-18, témoin absent) | 09:00–17:30 (inchangé) | **oui** |

Le témoin gelé (`seances-places-temoins.json`) garde la transcription du
2026-11-18 et porte, pour XETR seulement, la séance spéciale et un champ
`complement` qui date la lecture ; la sonde n'a pas changé. Rejoué :
`python -m scripts.measure_seances_places`, sortie 0, XETR `sert=True`.

**Conséquences.** XETR entre dans `/markets/sessions` (six places) et sort de
`not_served`. **La fiche d'ordre (lot 8b-2) n'a rien à corriger** : elle sert
XETR par le même calendrier, et sa clôture de 14:00 du 30/12, jamais recoupée
jusqu'ici, est celle de l'opérateur.

**Ce que la mesure ne dit pas.** L'annonce ne donne pas l'heure de début de la
séance continue ce jour-là (l'appel d'ouverture part à 8:55 au lieu de 8:50) :
9:00 reste l'heure de la page, recoupée au C3. L'enchère de midi (13:00) a lieu
chaque jour et le calendrier ne la sert jamais, conformément au périmètre
(« enchères exclues »). **Le 30/12/2027** (dernière séance de 2027, la page
fermant le 24 et le 31) porte aussi une clôture à 14:00 dans la bibliothèque,
par règle ; il tombe hors de la fenêtre jugée, mais la borne du calendrier
(un an après son chargement, `last_session` 2027-11-19 aujourd'hui) l'atteindra
fin décembre 2026. Ce jour-là sera servi sur la règle de la bibliothèque,
recoupée une fois (2026) et non pour 2027 : la circulaire de 2027 paraîtra
vers la fin octobre 2027, et sa lecture se fait alors comme celle-ci.

## 7. F11-0b-2 — Sydney (XASX) : la règle de l'ouverture tirée au sort

**Règle écrite et poussée AVANT la relecture des pages de l'ASX du
2026-11-20.** Le §3 ne bouge pas ; cette règle dit seulement comment C3 lit une
heure d'ouverture que l'opérateur publie comme une **fenêtre tirée au sort**
(« 09:59:45* … * randomised 15 seconds », transcrit le 2026-11-18) au lieu d'une
minute.

- **R1 — l'instant servi est la FIN de la fenêtre publiée.** Avant le début de
  la fenêtre, la place est fermée ; après sa fin, elle est ouverte ; entre les
  deux, l'opérateur lui-même ne le sait pas d'avance. Servir le début ferait dire
  « ouverte » jusqu'à quinze secondes trop tôt ; servir la fin fait dire
  « fermée » au plus quinze secondes de trop. On sert donc l'instant **à partir
  duquel l'ouverture est certaine**. C3 tient pour l'ouverture si et seulement
  si le calendrier ouvre à cette fin de fenêtre, à la seconde.
- **R2 — la tolérance ne dépasse jamais la fenêtre publiée.** Un écart entre le
  calendrier et une heure publiée hors de toute fenêtre de tirage reste un écart
  (C3 tombe), quelle qu'en soit la taille.
- **R3 — une ouverture par groupes de valeurs n'est pas une ouverture de la
  place.** Si la page publie une ouverture échelonnée par groupes (par lettre du
  code), la place est dite ouverte à la fin de la fenêtre du **premier** groupe :
  c'est l'instant où la séance continue commence sur la place ; l'échelonnement
  des groupes suivants est une affaire de valeur, et la réponse le **nomme** en
  texte, jamais comme un état.
- **R4 — la réponse dit la fenêtre.** Une place servie sous R1 porte, dans sa
  réponse, le texte de la fenêtre publiée (début, durée du tirage) : l'heure
  servie n'est pas présentée comme une minute exacte de l'opérateur.
- **C1 et C2** se rejugent sur les pages relues le jour même, mêmes critères ;
  un jour publié différent du 2026-11-18 se dit, et la transcription gelée
  garde l'ancienne lecture avec un champ `complement` daté.

### Résultat — relu le 2026-11-20 vers 10:15 UTC, après `a577f51`

Pièces et empreintes : `docs/sources/asx-ouverture-2026-11-20.md`. La page des
horaires dit : « The transition from OSPA to continuous trading (Open) occurs
at 09:59:45* (randomised 15 seconds) », et en note « The earliest transition
[…] will occur at 09:59:45 ». La fenêtre est donc **[09:59:45 ; 10:00:00]** ;
sa fin, **10:00:00**, est l'heure d'ouverture du calendrier (`exchange_calendars`
4.13.2) à la seconde. **R3 ne s'applique pas** : la page ne publie aucune
ouverture par groupes de valeurs. Les jours relus sont identiques au
2026-11-18 (ANZAC Day 2027 « OPEN », 14:10 les 24 et 31 décembre).

| place | fenêtre jugée | C1 | C2 | C3 | sert |
|---|---|---|---|---|---|
| XASX | 2026-01-01 → 2027-11-18 | **12 / 12** (inchangé) | **2 / 2, 14:10** (inchangé) | ouverture jugée **10:00** (fin de fenêtre, R1) – 16:00 | **oui** |

Le témoin gelé porte pour XASX un `open_window` (début, fin, durée du tirage,
texte) et un `complement` daté ; la sonde juge l'ouverture à la fin de la
fenêtre quand le témoin en porte une, à la lettre sinon (rejoué :
`python -m scripts.measure_seances_places`, sortie 0, XASX `sert=True`).

**Conséquences.** XASX entre dans `/markets/sessions` (sept places), sort de
`not_served`, et sa réponse porte `opening_note` (R4), `null` pour les autres
places. **La fiche d'ordre ne sert pas Sydney** (cinq places du lot 8b-2) :
rien à y changer.

**Ce que la mesure ne dit pas.** Entre 09:59:45 et 10:00:00, la place peut être
ouverte alors que la réponse la dit fermée : quinze secondes au plus, chaque
jour, dites dans `opening_note`. L'enchère de clôture (16:10, tirage de 30
secondes) reste hors périmètre (`scope`).

## 8. F11-0b-3 — Hong Kong (XHKG) et Séoul (XKRX), lus le 2026-11-20

Lu le 2026-11-20 entre 10:16 et 10:26 UTC depuis le poste de Daoudi (pilote
local) ; les critères du §3 n'ont pas bougé. Pièces et empreintes :
`docs/sources/hkex-krx-2026-11-20.md`.

**C4 se lève pour les deux places, sans exécuter de JavaScript.** HKEX : la
page « HKEX Calendar » porte ses 1 473 entrées dans le HTML même ; une
fermeture de la place est une entrée « Hong Kong Market is closed ». KRX : le
tableau « Market Closing(Holiday) » se remplit par une requête que la page
envoie elle-même, rejouée telle quelle (2026 seulement, la dernière année que
le formulaire propose).

| place | fenêtre jugée | C1 | C2 | C3 | sert |
|---|---|---|---|---|---|
| XHKG | 2026-01-01 → **2027-10-08** (dernière entrée de la page) | **26 / 26**, zéro écart | **4 / 4, 12:00** (veilles du Nouvel An lunaire 2026 et 2027, de Noël et du Nouvel An 2026) | 09:30–16:00, **pause 12:00–13:00** (règle 501) | **oui** |
| XKRX | 2026 seulement | **tombe : 17 / 15** — KRX ferme le **2026-06-03** (« Temporary Holiday ») et le **2026-07-17** (libellé vide), le calendrier les ouvre | 0 / 0 (le tableau des séances modifiées est vide) | non lu (la place tombe déjà) | non |

**La pause de Hong Kong ne se lit pas sur la page des horaires seule.** Elle
porte, entre la séance du matin et celle de l'après-midi, une « Extended
Morning Session 12:00 noon - 1:00 p.m. » ; lue à la lettre, la place serait
ouverte de 9:30 à 16:00 sans pause, et C3 tomberait contre la pause 12:00–13:00
du calendrier. Le règlement de la bourse en vigueur (Rules of the Exchange,
modifié le 2026-10-29, règle 501) fixe la séance du matin à 9:30–12:00 et
celle de l'après-midi à 13:00–16:00, et la règle 501A réserve la séance de
12:00 à 13:00 aux seules « Extended Trading Securities ». **Le témoin d'horaires
de Hong Kong est donc le règlement, pas la page** ; c'est un écart au §2 (une
seconde pièce du même opérateur, comme pour Toronto, Londres, Tokyo et Sydney),
dit ici et non corrigé au §3. Le contrefactuel est épinglé par un test : sans
pause au témoin, C3 tombe.

**Séoul tombe, et ne se corrige pas à la main** (§3, décision fixée d'avance).
`exchange_calendars` 4.13.3, publiée le 2026-11-14, annonce l'ajout des jours
d'élection locale en Corée (#574), ce qui couvrirait le 3 juin ; le 17 juillet
fait l'objet d'un ticket ouvert en amont (#611, « 2026 Constitution Day is
missing from XKRX »). Ni l'un ni l'autre n'est mesuré ici. Monter la
bibliothèque est une étape à part : elle touche les huit places servies, et un
ticket amont « XASX: open at 09:59 » (#609, fermé le 2026-09-27) est à relire
contre la règle R1 du §7 avant toute montée.

Rejoué : `python -m scripts.measure_seances_places`, sortie 0, XHKG
`sert=True`, XKRX `C1=False`.

**Conséquences.** XHKG entre dans `/markets/sessions` (huit places), avec sa
pause de midi servie comme état `break`, comme Tokyo ; elle sort de
`not_served`. XKRX y reste, sa cause devient `holiday_list_differs` avec les
deux jours. **La fiche d'ordre ne sert ni Hong Kong ni Séoul** : rien à y
changer.

**Ce que la mesure ne dit pas.** Les fermetures pour typhon ou pluie noire
(règle 571 de HKEX) ne sont dans aucun calendrier : `unscheduled_closures` le
dit déjà. Les quelques titres admis à la séance de 12:00 à 13:00 sont dits
« en pause » par la réponse pendant cette heure. La bibliothèque émet, à la
construction du calendrier de Hong Kong, un avertissement NumPy (unité
`generic` dépréciée, tickets amont #623 et #629) : sans effet aujourd'hui, il
deviendra une erreur dans une version future de NumPy. Hong Kong est jugée
jusqu'au 2027-10-08 seulement : la page n'a pas d'entrée au-delà.

## 9. F11-0b-5 — `exchange_calendars` 4.13.2 → 4.13.3, Séoul relue le 2026-11-20

**Montée** : `requirements.txt`, `exchange_calendars==4.13.3` (publiée le
2026-11-14), les trois autres épingles inchangées (`pip check` : aucune
exigence rompue ; numpy, pandas, tzdata non déplacés).

**Les huit places servies, rejouées** (`python -m scripts.measure_seances_places`,
sortie 0) : XNYS, XNAS, XTSE, XLON, XETR, XTKS, XHKG, XASX, **C1 à C4 tous
tenus, aucune ne tombe**. Seul changement du gel : `version_calendrier` et
Séoul.

**Séoul progresse d'un jour sur deux, et ne se sert toujours pas.** La 4.13.3
ferme le **3 juin** (élections locales, #574) : 16 jours fermés au calendrier
contre 17 publiés par KRX. Reste le **17 juillet**, que le calendrier ouvre ;
le ticket amont #611 (« 2026 Constitution Day is missing from XKRX ») est
toujours ouvert. C1 reste faux, **aucune correction à la main** (décision du §3) :
XKRX reste dans `not_served`, cause `holiday_list_differs`, texte réduit au
17 juillet. La ligne F11-0b-5 passe `LIVRÉ` pour la montée ; Séoul attend #611.

**Le ticket amont #609 (« XASX: open at 09:59 ») est une PR fermée SANS fusion**
(2026-10-22) : elle voulait ouvrir XASX à 09:59 au vu de la page de l'ASX
(09:59:45 au plus tôt). Rien n'en est dans la 4.13.3, et C3 de Sydney tient à
10:00 — la **fin** de la fenêtre, règle R1 du §7. Si une version future la
fusionnait, C3 le dirait de lui-même (10:00 contre 09:59) et R1 serait à
rejouer ; rien à faire d'ici là.

## 10. F11-0b-4 — Paris (XPAR) servie avec mention, sur arbitrage de Daoudi

**Décision** : ticket `#435`, réponse de Daoudi le 2026-11-20 (« sert Paris sans
attendre Euronext »), soit l'option B. Ce n'est pas une mesure nouvelle : la
lecture du 2026-11-20 (§5, §8) tient. Jours fermés de Paris recoupés **8 sur 8**
avec la page publique d'Euronext ; les heures de fin d'année (24 et 31 décembre
2026, « Half Trading Day ») seront publiées dans une annexe aux Instructions
4-01 et 4-03, **pas parue à ce jour** ; les horaires ordinaires (09:00-17:30) ne
sont lisibles que derrière la connexion client.

**Règle** : Paris entre dans `exchanges` avec l'heure du calendrier (clôture
14:05 les 24 et 31 décembre) **et** `closing_note`, qui dit ce qui n'est pas
recoupé. L'heure n'est jamais servie sans sa mention ; les autres places ont
`closing_note: null`. `not_served` ne garde que Séoul.

**À rouvrir** quand l'annexe paraît (habituellement décembre) : comparer sa
clôture au 14:05 du calendrier, puis retirer la mention ou corriger l'heure.
`python -m scripts.measure_seances_places` garde son verdict de Phase 0 pour
Paris (C2 et C3 « non jugés ») : il ne décide pas ce que le décret de Daoudi a
tranché.
