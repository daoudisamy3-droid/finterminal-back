# D110 — une capitalisation calculée sur un cours ou des actions périmés

## 1. Relevé

En D109-0 (2026-12-06 vers 05:10 UTC, MCP `screener`, `sic=6159`) :
`SWKHL` (SWK Holdings, « 9.00% Senior Notes due 2027 ») sort à **305 M$
`computed`**, cours du **2026-11-02**, actions de la page de garde au
**2026-03-16**, pour un passage `market` du **2026-12-04**. SWK n'a déposé ni
8-K, ni 10-Q, ni 10-K d'août à novembre (jeux SEC de D109-0).

Vu aussi AVANT d'écrire ce protocole (une ligne, en vérifiant la forme du
payload : `screener` `min_market_cap=1`, tri croissant) : `CTNT` à
**1 700 $** `computed`, cours du 2026-12-04, actions au **2026-03-19** —
alors que CTNT a déposé un 10-Q le 2026-11-13 (gel de D109-0). Le payload
porte `price_date`, `shares_as_of` et `shares_basis` par ligne, pas le CIK.

Lu dans le code (`scripts/refresh_discovery_metrics.py`) : le cours est le
dernier de `yf.download(period="1y")`, donc un cours vieux de onze mois passe ;
les actions de la page de garde viennent des cadres SEC
`dei/EntityCommonStockSharesOutstanding` des trimestres civils **clos**
(`quarters_before`) ; `qualify_market_cap` ne lit aucune date.

## 2. Protocole (écrit et poussé AVANT toute lecture)

`scripts/measure_capitalisation_perimee.py`.

**Population P.** Toutes les lignes que `screener` sert `computed`
(`min_market_cap=1`, défauts de l'outil, pages de 200), relevées au MCP le
2026-12-06 et figées dans `docs/phase0/capitalisation-perimee-gel.json`
(symbole, nom servi, cours et sa date, actions, leur date et leur base,
montant). Date de référence `R` : `market_snapshot_date` servie.

**Grandeurs, par ligne.**

- `a_p` = `R` − `price_date`, en jours civils ;
- `a_s` = `R` − `shares_as_of`, en jours civils ;
- **déposant** : le CIK a déposé un `10-K` ou un `10-Q` (formes commençant
  ainsi) dans les jeux SEC « Financial Statement and Notes » 2026_08 à
  2026_11 déjà téléchargés en D109-0 (`sub.tsv`, colonnes `cik` et
  `aciks`) ; CIK pris dans `company_tickers.json` du jour ; un symbole sans
  CIK est compté à part, jamais deviné ;
- **autre papier** : le nom servi rangé par `classify` de D109-0, inchangé.

**Règles candidates.**

- **Rp** : `a_p` > **7** jours → montant `null`, raison `price_stale`. Sept
  jours civils couvrent un week-end, un jour férié et un passage manqué ;
  une action cotée sur une place américaine traite à chaque séance.
- **Rs** : `a_s` > **200** jours → montant `null`, raison
  `share_count_stale`. Deux cents jours : un déposant à jour sort au plus
  environ 105 jours entre deux pages de garde (10-K à 90 jours de la
  clôture, puis 10-Q à 45 jours du trimestre), et les cadres clos ajoutent
  au plus un trimestre (92 jours) de retard.

**Critères.**

- **C0** : `SWKHL` est dans P et Rp OU Rs le touche. Sinon la sonde ne voit
  pas le cas relevé : rien de concluant.
- **C1** (Rp) : Rp touche au plus **5 %** de P. Retenue si C1 passe ; au-delà,
  le défaut est notre lecture des cours, pas l'émetteur, et la ligne se
  découpe au lieu de nullifier en masse.
- **C2** (Rs) : parmi les lignes de P dont l'émetteur est **déposant**, Rs
  en touche au plus **2 %**. Retenue si C2 passe. Sinon l'âge vient de NOTRE
  lecture des actions (un émetteur qui dépose a des actions fraîches que nous
  ne lisons pas) : on ne nullifie pas des milliers de lignes justes à un
  facteur près, la règle n'est pas retenue et la source des actions devient
  la dette suivante, mesure à l'appui.
- **C3** : toute règle retenue sert `null` avec sa raison, jamais un montant
  sur une date périmée ; les lignes du portefeuille et de la liste suivie
  qu'elle touche sont listées.

Mesuré aussi, sans critère : la distribution de `a_p` et `a_s`, combien des
lignes touchées sont des émetteurs non déposants, et combien portent un nom
d'autre papier.

## 3. Lecture (2026-12-06, 06:01 UTC)

Dix-sept pages `screener` (`min_market_cap=1`, tri croissant, 180 puis 150
lignes : 200 dépassaient le plafond de 204 800 octets), passage `market` du
**2026-12-04**. `capitalisation-perimee.json`, rejouable depuis le gel sans
réseau. Rien n'a été corrigé entre le protocole et la lecture.

| | valeur | seuil | |
|---|---|---|---|
| P (lignes `computed` servies) | 3 039 | | |
| sans CIK dans `company_tickers.json` du jour | 15 | | |
| déposants (10-K / 10-Q d'août à novembre) | 3 022 | | |
| `SWKHL` dans P, touché | oui (Rp et Rs) | | **C0 passe** |
| Rp (cours > 7 j) | 14 / 3 039 (0,46 %) | 5 % | **C1 passe** |
| Rs (actions > 200 j) chez les déposants | 39 / 3 022 (1,29 %) | 2 % | **C2 passe** |
| lignes du portefeuille ou de la liste suivie touchées | 0 | | C3 |

**Retenues : Rp et Rs.** Base d'actions : `dei_cover_page` sur les 3 039.

**Âge du cours** (jours) : 0 → 2 998 ; 1 → 22 ; 2-3 → 1 ; 4-7 → 4 ; 8-30 → 10 ;
31-90 → 3 ; 91-365 → 1. Les 14 lignes de Rp, lues une à une : **13 symboles
absents de `company_tickers.json` du jour** — la SEC ne les liste plus, ils
ne cotent plus (`BKH` et `NWE`, cours du 23 et du 16/11 ; `ARI`, `ITGR`,
`PCRX`, `SSTI`, `BWMN`, `RLYB`, `IBO` ; trois bons de souscription,
`BBLGW`, `NTRBW`, `ABPWW` — ce dernier à 288 jours) et `SWKHL`. La
quatorzième, `PASG`, dépose encore (10-Q du 10/11), cours du 24/11.

**Âge des actions** (jours) : ≤ 60 → 2 471 ; 61-100 → 294 ; 101-150 → 215 ;
151-200 → 18 ; 201-300 → 41 ; > 300 → 0. Les 41 lignes de Rs :

- **deux non déposants** : `SWKHL` (263 j) et `NCPLW` (un bon de
  souscription de Netcapital, 260 j) ;
- **39 déposants, dont 38 ont une page de garde plus récente dans les jeux
  SEC** que nous ne lisons pas : `AEP`, `CNP`, `D`, `DUK`, `ETR`, `EVRG`,
  `EXC`, `FE`, `LNT`, `NEE`, `OGE`, `PPL`, `SO`, `SRE`, `TXNM` (services
  collectifs), `CUBE`, `DLR`, `FRT`, `HIW`, `HPP`, `KRC`, `MAA`, `MPT`,
  `PLD`, `REG`, `UE`, `AIV` (foncières), `JEF`, `OMF`, `HUN`, `RYN`,
  `CTNT`… Montant servi cumulé des 41 : **1 080 Md$**. Ce sont, pour la
  plupart, des déposants à plusieurs entités (la mère et sa filiale ou son
  partenariat d'exploitation sur un même dépôt) : hypothèse NON mesurée, le
  cadre `frames` de la SEC n'accepte que les faits sans dimension, et ces
  pages de garde datent leurs actions par entité. **Mesuré en D111-0
  (`capitalisation-actions-entites.md` §3) : l'hypothèse n'explique pas
  tout** — 15 de ces dépôts n'ont que des faits sans dimension ; la SEC n'a
  versé ni dans ses cadres ni dans `companyfacts` leurs 10-Q de juillet et
  d'octobre, et tous ont un co-déclarant. `CTNT` est le cas où le
  périmé est faux d'un facteur : 1 700 $ servis (cours 1,41 $ × 36 M
  d'actions de mars × un facteur de regroupement postérieur).

**Ce que Rs coûte, et c'est écrit avant d'être livré** : `NEE`, `SO`, `DUK`,
`PLD`, `DLR` sortent sans montant jusqu'à ce que leurs actions soient lues à
jour. Le protocole l'a retenu sur C2 (1,29 % ≤ 2 %) ; la lecture de ces
pages de garde devient la dette **D111**, qui rendra leur montant.

Autres papiers par le nom servi parmi les touchées : 5 (`SWKHL`, `ABPWW`,
`BBLGW`, `NTRBW`, `NCPLW`).

## 4. Code (D110-1)

`stale_market_cap_reason` (`app/services/discovery_metrics.py`) : une ligne
qui sortait `computed` sort `price_stale` si son cours a plus de 7 jours au
passage `market`, sinon `share_count_stale` si ses actions ont plus de
200 jours ; montant `null`, cours et actions toujours servis avec leur date.
Appliquée dans `build_market_rows`, après `qualify_market_cap`. Effet
attendu au prochain passage `market` : 14 + 40 = **54** lignes de moins en
`computed` (`SWKHL` compte une fois), à vérifier au MCP `screener`.
