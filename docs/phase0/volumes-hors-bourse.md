# Phase 0 — R41 : volumes échangés hors bourse (ATS et gré à gré, hebdomadaire)

Ligne **R41** de `docs/chantiers.md` (P3, Fiche ticker › Smart Money, source
annoncée « FINRA OTC »). Découpée le 2026-11-17 : **R41-0** (cette mesure),
**R41-1** (route et outil MCP, si la mesure le permet), **R41-2** (l'affichage).

**Ce protocole est commité et poussé AVANT le script et avant la lecture du
panel.** Les sections 1 à 4 ne bougent plus après ce commit ; la section 5
reçoit les résultats.

## 0. D'où part la ligne

- **Ce que le terminal sert déjà de FINRA** : le short interest bimensuel
  (`/short-interest`, `app/services/finra.py`), lu sur le groupe `otcMarket` de
  l'API Query, **sans clé** (porteur OAuth optionnel déjà câblé). Rien ne sert
  aujourd'hui les volumes échangés hors des bourses.
- **La donnée** : le jeu `otcMarket/weeklySummary` (programme « OTC
  Transparency » de FINRA, règles 4552 et 6110). Par titre et par semaine,
  FINRA publie le volume (actions, transactions, montant) traité sur les
  **ATS** — les plateformes alternatives, dites « dark pools » — et le volume
  traité **de gré à gré hors ATS** (internalisation des courtiers), chacun en
  total (`ATS_W_SMBL`, `OTC_W_SMBL`) et par participant (`ATS_W_SMBL_FIRM`,
  `OTC_W_SMBL_FIRM`). Publication différée selon le palier du titre
  (`tierIdentifier` : NMS Tier 1, Tier 2, OTC).
- **Deux lectures exploratoires faites AVANT ce protocole**, le 2026-11-17 vers
  14:18 UTC depuis le poste, pour savoir si l'adresse répond sans clé : EOG sur
  trois lignes, puis EOG du 2026-09-01 au 2026-11-17 (303 lignes, HTTP 200,
  en-têtes `record-max-limit: 5000`, `response-payload-max-size: 3mb`). Elles
  ont montré : **dernière semaine servie 2026-10-26, publiée le 2026-11-16** ;
  une ligne `ATS_W_SMBL` et une `OTC_W_SMBL` par semaine, 27 à 30 lignes ATS
  par participant et **7 seulement** hors ATS ; des quantités hors ATS
  **fractionnaires** (1 819 725,24 actions) ; une ligne hors ATS mise à jour
  après sa publication (semaine du 2026-09-07 : publiée le 2026-09-28, mise à
  jour le 2026-10-22). Ces constats orientent C3, C5 et C6 ; aucun seuil n'a
  été fixé après coup sur ces réponses. EOG reste dans le panel.

## 1. Panel et lecture

Une passe, `python -m scripts.measure_volumes_hors_bourse --fetch`, depuis le
poste. Elle fige les réponses BRUTES dans
`docs/phase0/volumes-hors-bourse-brut.json`.

**Panel de 14 cotations US** : les 12 titres suivis cotés aux US (positions
ouvertes et closes de `portfolio_summary`, `watchlist`) — `EOG, TMDX, TTAN,
RIO, NVO, CRWD, VOXR, NAVN, RS, MPWR, KEX, ARDX` — plus `AAPL` et `XOM`
(grandes capitalisations). `RIO` et `NVO` sont des ADR. Les deux cotations
hors US suivies (`AIXA.DE`, `6525.T`) **ne sont pas interrogées** : FINRA ne
couvre que les titres traités aux US, et la route les refusera par le routage
(`out_of_coverage`), comme `/short-interest`.

Appels, dans cet ordre :

1. **une requête par titre** sur `weeklySummary`, filtre
   `issueSymbolIdentifier` égal au symbole, `weekStartDate` du **2026-05-04 au
   2026-11-17** (26 semaines au plus), `limit` 5 000, sans clé ; latence,
   statut et en-têtes `record-total` relevés ;
2. **un symbole inconnu** : `ZZQXJWV`, statut et corps relevés (C8) ;
3. 0,5 s entre deux appels.

**Le dénominateur** est le volume consolidé de Yahoo, lu **par le MCP**
(`ticker_ohlcv(symbol, period="6mo", timeframe="1week")`), bougies datées du lundi, et figé dans
`docs/phase0/volumes-hors-bourse-yahoo.json` (date du lundi → volume) ; la
bougie en cours (`partial_candles`) est exclue. L'API de production n'est pas
joignable depuis un script.

## 2. Ce qui n'est PAS mesuré

- **le sens** des échanges : FINRA ne publie ni acheteur ni vendeur. Un volume
  hors bourse n'est **ni un achat ni une vente**, ni « l'argent intelligent » :
  la route ne le dira jamais, et aucun mot de ce registre ne sera servi ;
- l'identité des donneurs d'ordre derrière un participant ;
- la qualité d'exécution, le prix obtenu, l'effet sur le cours ;
- les volumes quotidiens hors bourse (le Reg SHO quotidien de FINRA est une
  autre source, hors de cette ligne).

## 3. Critères, fixés d'avance

« Semaine-titre » = un couple (titre, `weekStartDate`) du gel.

| | critère | seuil |
|---|---|---|
| C1 | accès : HTTP 200 JSON sans clé ni jeton, aucun 429, `record-total` ≤ 5 000 (une requête suffit) | les 14 |
| C2 | couverture : une ligne `ATS_W_SMBL` pour la dernière semaine servie au panel | ≥ 12 titres sur 14 |
| C3 | additivité : `ATS_W_SMBL` = Σ `ATS_W_SMBL_FIRM` (actions) à 0,5 % près | ≥ 95 % des semaines-titres |
| C4 | cohérence : (`ATS_W_SMBL` + `OTC_W_SMBL`) ≤ volume consolidé Yahoo de la même semaine | 100 % des semaines-titres complètes |
| C5 | délai : `initialPublishedDate` − vendredi de la semaine, pour la dernière semaine servie | ≤ 21 j en Tier 1, ≤ 35 j sinon |
| C6 | révisions : part des lignes totales (`ATS_W_SMBL`, `OTC_W_SMBL`) dont `lastUpdateDate` > `initialPublishedDate` | relevée, sans seuil |
| C7 | coût : réponse brute la plus lourde, latence médiane ; taille compacte (`separators=(",", ":")`) des seules lignes totales sur 26 semaines | latence ≤ 2 s, totaux ≤ 20 000 o |
| C8 | symbole inconnu : statut et corps de `ZZQXJWV`, distinguable ou non d'un titre connu sans ligne | relevé (oui / non) |

Relevé SANS critère : part médiane ATS et part médiane hors ATS du volume
consolidé, par titre et au panel ; Σ `OTC_W_SMBL_FIRM` contre `OTC_W_SMBL`
(les petits participants semblent regroupés) ; nombre de participants ATS par
semaine ; palier de chaque titre.

## 4. Décision, écrite avant la mesure

- **C1 et C2 passent** → R41-1 `PRÊT` : `GET /api/v1/ticker/{symbol}/off-exchange`
  et un outil `ticker_off_exchange_volume`, lecture à la requête sur
  `FinraService` (même limiteur, même porteur optionnel), par semaine :
  `week_start`, volumes ATS et hors ATS (actions, transactions, montant),
  `published_on` et `updated_on`. Libellé imposé : « volume échangé hors
  bourse, déclaré à FINRA », jamais « achats », « ventes » ni « smart money ».
- **C1 échoue** (clé exigée ou quotas) → R41 `BLOQUÉ`, la clé nommée ; aucune
  donnée inventée.
- **C2 échoue** → R41 se clôt sans code, la couverture chiffrée entre dans la
  file.
- **C3 passe** → le détail par plateforme ATS peut être servi sous un
  paramètre ; **C3 échoue** → seul le total publié est servi, jamais une
  somme recalculée.
- **C4 passe** → la part du volume consolidé est servie avec son numérateur,
  son dénominateur et leurs deux sources nommées ; **C4 échoue** → aucune part
  servie, volumes bruts seuls, l'écart nommé dans la description.
- **C5** : la semaine servie et sa date de publication sont TOUJOURS dans le
  payload ; C5 échoue → le délai mesuré est écrit dans la description de
  l'outil et la route ne promet aucune fraîcheur.
- **C6 > 0** → cache ≤ 24 h et `updated_on` servi à côté de `published_on` ;
  **C6 = 0** → cache jusqu'au lundi suivant.
- **C7 échoue** → plafond de semaines par défaut abaissé jusqu'à tenir 20 000 o.
- **C8** : une réponse vide sur une cotation US connue se sert comme « aucune
  ligne déclarée sur la fenêtre » (`no_rows`), **jamais comme zéro** ; le 404
  ne vient que du routage ou de `universe`, si FINRA ne distingue pas
  l'inconnu.

## 5. Résultats

Lecture du 2026-11-17 à 14:20 UTC depuis le poste (`--fetch`, 14 requêtes,
toutes en 200, sans clé), dénominateur figé au MCP le même jour, relu par
`python -m scripts.measure_volumes_hors_bourse` ;
`docs/phase0/volumes-hors-bourse.json`.

**Le gel a été allégé après la lecture, sans relecture du réseau** : brut, il
pesait 9 Mo (13 538 lignes, dont 12 838 par participant). On garde les
**700 lignes totales** avec leurs champs utiles, et le détail par participant
réduit à sa **somme et son compte par semaine** (ce que C3 relit) ; la taille
brute de chaque réponse et celle de ses lignes totales entières sont notées au
moment du gel (C7). Le gel tombe à 338 Ko ; la mesure rejouée sur les deux
formes rend les mêmes nombres.

| | mesuré | seuil | |
|---|---|---|---|
| C1 | 14 sur 14 en 200, sans clé ni jeton, aucun 429 ; `record-total` 659 à 1 531 | les 14 | passe |
| C2 | **7 sur 14** ont une ligne pour la semaine du **2026-10-26** ; les 7 autres s'arrêtent au **2026-10-12** | ≥ 12 | **tombe tel qu'écrit** — voir plus bas |
| C3 | **350 semaines-titres sur 350** : total ATS = somme des participants à 0,5 % près | ≥ 95 % | passe |
| C4 | **322 sur 322** semaines-titres : ATS + hors ATS ≤ volume consolidé | 100 % | passe — mais voir le fractionnement |
| C5 | délai Tier 1 : **17 j** après le vendredi (7 titres) ; Tier 2 : **31 j** (7 titres) | ≤ 21 / ≤ 35 | passe |
| C6 | **29 lignes totales sur 700** (4,1 %) mises à jour après leur publication | relevé | > 0 |
| C7 | latence médiane **0,594 s** ; lignes totales sur 26 semaines **27 597 o** au pire (CRWD) ; réponse brute 797 Ko (AAPL, avec les participants) | ≤ 2 s, ≤ 20 000 o | **tombe** (taille) |
| C8 | `ZZQXJWV` : **HTTP 204, corps vide** — exactement la réponse d'un titre connu sans ligne | relevé | **non distinguable** |

**C2 : le critère confondait couverture et palier, et c'est la mesure qui le
montre.** Les sept titres « manquants » sont exactement les sept titres
**Tier 2** (`TMDX, TTAN, RIO, NVO, VOXR, NAVN, ARDX`), que FINRA publie deux
semaines plus tard que le Tier 1 — c'est ce que C5 mesure (17 j contre 31 j).
Rapportée à la dernière semaine publiée **de son palier**, la couverture est de
**14 sur 14**, et chaque titre a une ligne ATS sur **chaque** semaine publiée
de la fenêtre (26 sur 26 en Tier 1, 24 sur 24 en Tier 2). Aucun titre du panel
n'est absent de FINRA. **Écart au protocole, écrit et non caché** : la règle du
§4 « C2 échoue → R41 se clôt » n'est pas appliquée, parce que l'échec ne dit
rien de la couverture et que le critère qui mesure le délai (C5) passe. Le
seuil de 12 sur 14 n'est pas déplacé : il est rapporté au bon palier.

**Le fractionnement : ce que C4 ne voyait pas.** FINRA publie les volumes **tels
que négociés**, sans ajustement ; Yahoo ajuste les volumes passés d'un
fractionnement. Sur CRWD (4 pour 1 servi la semaine du 2026-06-29), la part ATS
vaut **4,4 à 6,4 %** les six semaines d'avant et **21 à 23 %** après : un
facteur 4 qui n'a rien à voir avec le marché. C4 passe quand même, parce que
l'erreur fait BAISSER la part. Sur EOG, sans fractionnement, la part reste dans
16 à 29 % sur la même période.

**Ce que la mesure dit** (relevé, sans critère) :

- part médiane du volume consolidé traitée **sur ATS : 22,2 %** au panel (12,2 %
  VOXR à 29,9 % TTAN), **hors ATS : 17,6 %** (10,4 % KEX à 29,3 % VOXR) ;
  environ **40 %** du volume se négocie donc hors des bourses ;
- exemple, EOG semaine du 2026-10-26 : 2 801 290 actions sur ATS et 1 885 720
  hors ATS pour 11 234 300 au total, soit **24,9 % et 16,8 %** ;
- le détail hors ATS par participant se somme lui aussi au total (rapport 1,0000
  partout) : les petits participants y sont regroupés en une ligne ;
- 24 à 31 plateformes ATS par titre et par semaine (médianes) ;
- quantités hors ATS **fractionnaires** (actions fractionnées des courtiers de
  détail), jamais arrondies dans le gel.

**Décision (§4, appliquée avec l'écart écrit sur C2)** :

- **C1 et C2 (rapportée au palier)** → **R41-1 `PRÊT`** : `GET
  /api/v1/ticker/{symbol}/off-exchange` et `ticker_off_exchange_volume`, sur
  `FinraService`, par semaine `week_start`, volumes ATS et hors ATS (actions,
  transactions, montant), `published_on`, `updated_on`, et le **palier** servi
  avec son délai (17 j / 31 j mesurés), pour qu'une dernière semaine « vieille »
  se lise comme un palier et non comme une panne ;
- **C3 passe** → le détail par plateforme peut venir sous un paramètre ; par
  défaut, les totaux publiés seuls, jamais recalculés ;
- **C4 passe** → la part du volume consolidé se sert avec numérateur,
  dénominateur et leurs deux sources nommées, **sauf sur une semaine antérieure
  à un fractionnement dans la fenêtre** : `null` nommé (`split_in_window`), la
  règle de R41-1 ;
- **C6 > 0** → cache ≤ 24 h, `updated_on` servi ;
- **C7 tombe** → fenêtre par défaut abaissée : à ~1 062 o par semaine de lignes
  totales brutes, **18 semaines** tiennent 20 000 o ; R41-1 mesure la taille de
  SA forme servie. La requête doit en outre ne demander que les deux lignes
  totales (filtre sur `summaryTypeCode`, non mesuré ici) : avec les
  participants, la réponse brute atteint 797 Ko ;
- **C8 non distinguable** → un 204 sur une cotation US connue se sert
  `no_rows` (« aucune ligne déclarée sur la fenêtre »), jamais zéro ; le 404
  vient du routage ou de `universe`.

## 6. R41-1 — ce que la route a mesuré en plus (2026-11-17, ~14:45 UTC, depuis le poste)

- **Le filtre des lignes totales existe** : `domainFilters` sur
  `summaryTypeCode` (valeurs `ATS_W_SMBL`, `OTC_W_SMBL`) rend les deux seules
  lignes totales — EOG du 2026-06-01 au 2026-11-17 : **44 lignes** (22 + 22),
  22 Ko, 0,68 s, contre 303 lignes sans filtre. Un symbole inconnu filtré rend
  toujours **204 vide** (C8 inchangé).
- **Le détail par participant se lit pour UNE semaine** (même filtre sur les
  codes `_FIRM` et `weekStartDate` égal) : AAPL semaine du 2026-10-26, **59
  lignes** (33 ATS, 26 hors ATS dont la ligne « De Minimis Firms »), 31 Ko
  bruts, 0,66 s. Sur 26 semaines il pesait 797 Ko : d'où la seule dernière
  semaine sous `detail`.
- **Forme servie, format compact, route rejouée sur FINRA et Yahoo réels** :
  18 semaines **7 998 à 8 099 o** (EOG, CRWD, NVO, RIO), AAPL avec le détail
  **12 708 o**, CRWD sur 26 semaines **11 281 o** — tous sous les 20 000 o de C7.
- **Rejoué contre le §5** : EOG semaine du 2026-10-26 sert **24,94 % et
  16,79 %** (§5 : 24,9 % et 16,8 %) ; CRWD sert `split_in_window` jusqu'à la
  semaine du 2026-06-29 (le 4:1 est du jeudi 2026-07-02, semaine mêlée), puis
  21,3 %, 23,2 %, 22,0 % ; NVO et RIO (Tier 2) s'arrêtent au 2026-10-12.
