# Lot 28-0 — Phase 0 : les dividendes par pays pour la 2047

Rejouable : `python -m scripts.measure_dividendes_pays` (hors réseau, sur le gel
22-0, le gel des profils et les sources déposées) →
`docs/phase0/dividendes-pays.json`. Mesuré le 2026-11-30.

Le résumé du lot 28 tient en trois phrases : « pays tiré de l'ISIN, crédit =
min(retenue, taux conventionnel × brut), excédent affiché ». **Les deux premières
sont démenties** par les documents publiés et par les titres du compte. Rien ici
n'est un conseil fiscal : la fiche reproduira le calcul du formulaire, elle ne
choisit pas à la place du déclarant.

## 1. Les sources, toutes joignables depuis le poste

Trois PDF officiels déposés dans `docs/sources/` avec leur empreinte (la sonde
la recalcule, sortie 2 si un fichier change) :

| ce qu'il établit | source |
|---|---|
| taux « div. » de **17,6 %** pour l'Allemagne, le Canada, le Danemark, les États-Unis (page 5) et le Royaume-Uni (page 6) | notice 2047-NOT « Revenus 2025 », `impots-notice-2047-2026.md` |
| ces taux sont exprimés sur le **revenu NET** perçu, ceux des conventions sur le **BRUT** | même notice, page 1, NOTA |
| É.-U. : crédit égal à l'impôt américain « dans la limite de **15 % du montant brut** » | même notice, page 5 |
| crédit retenu = min(ligne 205 = net × taux, ligne 206 = impôt supporté) | formulaire 2047 « Revenus 2025 », page 2, lignes 203 à 207, `impots-formulaire-2047-2026.md` |
| report : crédits en **8VL**, revenus nets en **8PL** (2042 C) ; excédent non restituable | brochure IR 2026, folio 366, `impots-brochure-ir-2026-etranger.md` |
| conversion en euros au **cours du jour de l'encaissement** | même brochure, folio 367 |
| des titres étrangers encaissés en France passent directement sur la 2042, sans 2047 | même brochure, folio 368 |

**Limite de date** : notice et formulaire décrivent les revenus 2025. Les
dividendes du compte sont de 2026 ; leur notice paraîtra au printemps 2027. La
notice se dit elle-même « indicative ».

## 2. Le pays : l'ISIN se trompe sur 2 titres sur 5, le profil sur 1

Les deux lettres de l'ISIN désignent le pays de l'émetteur **du titre**. Pour un
certificat américain (ADR), c'est la banque dépositaire, pas la société qui
verse le dividende. Témoins figés au MCP (`ticker_profile`, 2026-11-30) :
pays du profil et État d'immatriculation déclaré à la SEC (codes EDGAR, `X0` =
Royaume-Uni, `A6` = Ontario).

| titre | ISIN | profil | SEC | ADR | origine retenue | l'ISIN a raison ? |
|---|---|---|---|---|---|---|
| AIXA.DE | DE | Germany | — | — | DE (profil) | oui |
| EOG | US | US | `DE` (Delaware) | non | US | oui |
| **RIO** | US | GB | **`X0`** | **oui** | **GB** | **non** |
| **NVO** | US | DK | — | **oui** | **DK** (profil) | **non** |
| VOXR | CA | **US** | **`A6`** | non | CA | oui — **le profil a tort** |

- **« Pays tiré de l'ISIN » donne les États-Unis à RIO et NVO** : un dividende
  britannique et un dividende danois. Pour NVO l'erreur coûte : le Danemark
  retient à la source, et c'est la ligne « DANEMARK » de la notice qui borne le
  crédit.
- **Le pays du profil ne le remplace pas** : FMP place VOXR (immatriculée en
  Ontario, ISIN `CA`) aux États-Unis, d'après l'adresse de son siège.
- **Règle proposée pour 28-1** : l'ISIN, sauf quand le profil marque le titre
  comme ADR (`isAdr`), auquel cas le pays du profil, nommé comme tel
  (`country_basis`). Elle redonne la colonne « origine retenue » sur les cinq
  titres. NVO n'a pas de témoin SEC : son pays reste servi « d'après le
  profil », à vérifier sur le relevé.

## 3. Le crédit : le formulaire calcule sur le NET, le résumé sur le BRUT

Sur les quatre dividendes reçus du gel 22-0 (devise native ; brut
reconstitué = quantité × montant par action ; « retenue déduite » = brut − net) :

| titre | brut | net | retenue déduite | ligne 205 (net × 17,6 %) | crédit du formulaire | ÷ (15 % du brut) |
|---|---|---|---|---|---|---|
| AIXA (DE) | 0,1502 € | 0,11 € | 0,0402 (26,8 %) | 0,0194 | 0,0194 | **0,861** |
| EOG (US) | 0,3866 $ | 0,32 $ | 0,0666 (17,2 %) | 0,0563 | 0,0563 | 0,971 |
| RIO (GB) | 0,6747 $ | 0,66 $ | 0,0147 (2,2 %) | 0,1162 | **0,0147** | — |
| VOXR (CA) | 0,1381 $ | 0,10 $ | 0,0381 (27,6 %) | 0,0176 | 0,0176 | **0,850** |

- **Quand la retenue dépasse 15 %, le calcul sur le net laisse 14 à 15 % du
  crédit** que donnerait « 15 % du brut » (AIXA 0,861, VOXR 0,850). Les deux ne
  coïncident que si la retenue vaut exactement 15 % : 17,6 % = 15 / 85 arrondi.
  EOG, dont le net attendu à 15 % (0,3286 $) est reçu tronqué au centime
  (0,32 $), sort à 0,971.
- **Le taux brut n'est cité que pour les États-Unis.** Pour l'Allemagne, le
  Canada, le Danemark et le Royaume-Uni, aucun document déposé n'écrit le taux
  brut de la convention ; la sonde ne le déduit pas de 17,6 % (`null`). Le
  résumé « taux conventionnel × brut » n'est donc pas calculable sur sources
  pour trois titres sur quatre.
- **Laquelle retenir quand la retenue dépasse le taux** n'est pas tranché par
  les documents déposés : la notice donne 17,6 % sur le net comme « limite »,
  et dit aussi que les conventions s'appliquent au brut. C'est un point
  « à vérifier », pas un choix de FinTerminal.

## 4. La retenue ne se déduit pas : elle se saisit

**RIO montre le piège.** Brut − net y vaut 0,0147 $ (2,2 %), et le formulaire en
ferait un crédit de 0,0147 $. Or rien ne dit que ces 2,2 % soient un impôt :
22-0 les lisait comme des frais de dépositaire de l'ADR, et EOG porte de même un
centime tronqué dans sa « retenue » (17,2 % pour 15 %). **Une retenue déduite
fabrique un crédit** — exactement ce que la règle « zéro valeur fabriquée »
interdit, et sans qu'aucun test ne rougisse.

Le relevé XTB porte le brut et la retenue, et 22-3a a préparé leurs colonnes
(`dividend_gross_amount`, `dividend_withholding_tax`), qui attendent le DDL de
Daoudi puis 22-3b.

## 5. Ce que la Phase 0 décide pour 28-1

- **Par dividende reçu** : pays d'origine (règle du §2, avec `country_basis`),
  taux de la notice et sa ligne, **net encaissé** et **ligne 205** (net × taux) —
  calculables dès aujourd'hui.
- **Ligne 206, ligne 207 et l'excédent** (retenue − crédit) : seulement sur la
  retenue SAISIE. Tant que 22-3b n'est pas en ligne, `null` avec
  `withholding_not_entered`, jamais brut − net.
- **Les montants en euros** au cours du jour d'encaissement (brochure folio 367) ;
  le jeu de cours retenu se nomme dans la réponse.
- **Servi « à vérifier »** : calcul sur le net contre taux brut quand la retenue
  dépasse 15 % (§3) ; pays d'un ADR sans témoin SEC (NVO) ; et, hérité de 27,
  que les dividendes soient bien encaissés hors de France (folio 368).
- Aucun impôt dû n'est servi : le crédit s'impute « dans la limite de l'impôt
  français », qui dépend de l'option barème ou PFU et du foyer.
