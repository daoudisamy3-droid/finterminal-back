# R167 (P22-17) — Stocks de gaz européens : quelle source gratuite répond

Mesuré le 2027-01-02 depuis le pilote. Rejouable : `python -m scripts.measure_p22_gaz_europe --fetch`
(réseau, écrit `mesures/gaz_europe/`), puis sans option (mesure), puis `--freeze`
(`docs/phase0/p22-gaz-europe.json`). Critères fixés dans l'en-tête du script avant la
première mesure. **Phase 0 seulement : rien dans `app/`.**

## Verdict

| source | accès | verdict |
|---|---|---|
| **AGSI+ (GIE)**, le remplissage journalier en % | l'hôte répond 200 mais rend `"Invalid or missing API key"` | **clé exigée** : aucune clé créée, **ticket `arbitrage`** |
| **Eurostat `nrg_stk_gasm`**, stocks mensuels en millions de m³ | 200, sans clé ni compte | **servable** (stock absolu, mensuel, **pas de pourcentage de remplissage**) |
| **ENTSOG**, flux physiques aux points de stockage | 200, sans clé | **pas un stock** : des flux (kWh/jour), utile seulement en recoupement |

## Eurostat `nrg_stk_gasm` (DOI 10.2908/NRG_STK_GASM)

- Date que le jeu se donne : `updated` **2026-12-21**. Dernière période **2026-11** pour la
  plupart des pays, soit environ trois semaines de retard ; rythme mensuel.
- Mesure servie : `STKCL_NAT` (stock de clôture, territoire national), `MIO_M3`. Les autres
  lignes du cube (gaz coussin, stocks détenus à l'étranger, ouverture) existent et ne sont
  pas mesurées ici.
- **Couverture UE27 : 23 pays avec stockage, 4 sans** (CY, EE, LU, SI : un 0 publié, pas une
  case absente ; SI s'arrête en 2022-12). **23 séries de dix ans ou plus** (155 mois, depuis
  2014-01 ; FI depuis 2014-02). Agrégats `EU27_2020` (depuis 2014, jusqu'à 2026-10) et `EA21`.
- **Retards par pays** : DE, LT, NL, SE s'arrêtent à 2026-10.
- Taille : toutes les séries des 23 pays, JSON compact : **59 976 octets**, sous les 200 Ko.
- Exemples (dernier mois) : FR 7 368 Mm³ (2026-11), IT 15 949 Mm³, DE 13 636 Mm³ (2026-10).
- **Ce que le jeu ne donne pas** : aucune capacité, donc **aucun taux de remplissage** ; le
  pourcentage d'AGSI+ ne se reconstruit pas ici.
- Licence : la page Eurostat « copyright notice » ne se lit pas sans JavaScript (aucune phrase
  extraite). La page de la Commission (`commission.europa.eu/legal-notice_en`) dit : « content
  owned by the EU on this website is licensed under the Creative Commons Attribution 4.0
  International (CC BY 4.0) licence. This means that reuse is allowed, provided appropriate
  credit is given and changes are indicated. » (« unless otherwise indicated ») : **CC BY 4.0
  par défaut, à confirmer sur la page Eurostat elle-même** avant de servir.

## Recoupement avec ENTSOG (variation mensuelle Eurostat octobre→novembre 2026 contre flux net aux points de stockage, à 11,0 kWh/m³)

| pays | Eurostat (Mm³) | ENTSOG (Mm³) | rapport | |
|---|---|---|---|---|
| FR | −2 294 | −2 418 | 1,05 | concorde |
| IT | −1 761 | −1 692 | 0,96 | concorde |
| HU | −411 | −407 | 0,99 | concorde |
| PL | −347 | −291 | 0,84 | concorde |
| CZ | −494 | −548 | 1,11 | concorde |
| RO | −290 | −278 | 0,96 | concorde |
| BG | −108 | −108 | 1,00 | concorde |
| ES | +227 | −88 | −0,39 | **ne concorde pas** |
| SK | −330 | −121 | 0,37 | **ne concorde pas** |
| AT, DE, NL | — | — | — | non mesurable (AT : aucun point de stockage avec données ; DE, NL : novembre absent d'Eurostat) |

**7 concordent sur 9 mesurables.** Les deux écarts (ES, SK) sont dits tels quels : un flux de
réseau n'est pas le stock (différences statistiques, stocks détenus à l'étranger).

## Ne rien mélanger avec `energy_gas_storage`

L'outil existant sert les **États-Unis** (EIA), hebdomadaire, en **milliards de pieds cubes**,
avec un écart à la moyenne 5 ans. Eurostat sert l'**Europe**, mensuel, en **millions de m³**,
sans moyenne ni capacité. Aucune géographie commune : un outil à part (ou un bloc à part), jamais
une colonne de plus dans `energy_gas_storage`.

## Découverte

- Le format `pointDirection` d'ENTSOG colle les trois clés sans séparateur
  (`HU-TSO-0001UGS-00020entry`) ; avec des virgules la route répond 404 « No result found ».
- ENTSOG répond parfois 503 « Too many exports are running » : relancer, ne pas conclure.

## Suite

- **Ticket `arbitrage`** : faut-il demander une clé AGSI+ (gratuite, sur inscription) pour le
  remplissage journalier en % ? Option par défaut : **non**, servir Eurostat seul.
- **R170** : le code (outil, route, planification, seuil d'âge dans `/health`, surveillant),
  Eurostat seul, mensuel, avec `updated` et la dernière période par pays.
