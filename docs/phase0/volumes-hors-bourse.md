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

*(à remplir après la lecture)*
