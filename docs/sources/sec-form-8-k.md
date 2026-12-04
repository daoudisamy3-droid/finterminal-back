# SEC — Form 8-K, « Current Report » : la liste fermée d'événements (lot 12-1)

- **Fichier** : `sec-form-8-k.pdf` (40 pages, 1 075 450 octets), déposé tel quel.
- **URL** : `https://www.sec.gov/files/form8-k.pdf`
- **Téléchargé le** : 2026-11-24 à 23:34 UTC depuis le pilote local, réponse 200
  (contact déclaré dans l'en-tête, posé sur le poste : `#339`). L'arbitrage
  `#249` (option A : ce formulaire) demandait à Daoudi de l'enregistrer depuis
  son navigateur parce que `www.sec.gov` refusait alors le poste en 403 ; le
  contact déclaré a levé ce refus le 2026-11-22.
- **SHA-256** : `730ab1de5550870134639fff1ccad3385186c3a08eafd8bd387db44b8bac5d70`
- **Date que le document se donne** : « SEC 873 (02-25) », OMB 3235-0060,
  « Expires: November 30, 2027 » (page 1). Le serveur date son fichier du
  2026-08-25, ce qui n'est pas la même chose.
- **Conditions** : document du gouvernement fédéral américain.
- **Relu par** `tests/test_source_form8k.py`, qui rouvre chaque ligne ci-dessous
  dans le PDF, à la page citée. Les numéros sont ceux du PDF, qui sont aussi
  ceux imprimés (« 2 of 40 »).

## La règle de la liste, tirée du formulaire

Une rubrique est un **événement** sauf si le formulaire lui-même dit qu'elle
n'en désigne pas un, ou qu'elle ne concerne pas une société cotée en actions.
Aucune rubrique n'est écartée parce qu'elle nous paraît peu intéressante.

**Sections 7 et 8** (7.01, 8.01) : l'instruction générale B.1 ne les compte pas
parmi les événements (page 3) :

> upon the occurrence of any one or more of the events specified in the items in Sections 1–6 and 9 of this Form.

7.01 est une communication que le déposant choisit de faire, 8.01 tout ce que le
formulaire ne demande pas ailleurs (page 37).

**Section 6** (6.01 à 6.06), page 34 :

> The Items in this Section 6 apply only to asset-backed securities.

**9.01**, page 37 : B.1 la cite, mais elle ne nomme aucun fait, seulement des
pièces à joindre :

> List below the financial statements, pro forma financial information and exhibits, if any, filed as a part of this report.

Restent **24 rubriques**, les sections 1 à 5.

## Les 33 rubriques, titres recopiés

| rubrique | titre publié | page | statut |
|---|---|---:|---|
| 1.01 | Entry into a Material Definitive Agreement | 7 | événement |
| 1.02 | Termination of a Material Definitive Agreement | 8 | événement |
| 1.03 | Bankruptcy or Receivership | 9 | événement |
| 1.04 | Mine Safety – Reporting of Shutdowns and Patterns of Violations | 10 | événement |
| 1.05 | Material Cybersecurity Incidents | 11 | événement |
| 2.01 | Completion of Acquisition or Disposition of Assets | 12 | événement |
| 2.02 | Results of Operations and Financial Condition | 14 | événement |
| 2.03 | Creation of a Direct Financial Obligation or an Obligation under an Off-Balance Sheet Arrangement of a Registrant | 15 | événement |
| 2.04 | Triggering Events That Accelerate or Increase a Direct Financial Obligation or an Obligation under an Off-Balance Sheet Arrangement | 18 | événement |
| 2.05 | Costs Associated with Exit or Disposal Activities | 20 | événement |
| 2.06 | Material Impairments | 20 | événement |
| 3.01 | Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing | 21 | événement |
| 3.02 | Unregistered Sales of Equity Securities | 23 | événement |
| 3.03 | Material Modification to Rights of Security Holders | 24 | événement |
| 4.01 | Changes in Registrant’s Certifying Accountant | 24 | événement |
| 4.02 | Non-Reliance on Previously Issued Financial Statements or a Related Audit Report or Completed Interim Review | 25 | événement |
| 5.01 | Changes in Control of Registrant | 26 | événement |
| 5.02 | Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers | 27 | événement |
| 5.03 | Amendments to Articles of Incorporation or Bylaws; Change in Fiscal Year | 30 | événement |
| 5.04 | Temporary Suspension of Trading Under Registrant’s Employee Benefit Plans | 30 | événement |
| 5.05 | Amendments to the Registrant’s Code of Ethics, or Waiver of a Provision of the Code of Ethics | 31 | événement |
| 5.06 | Change in Shell Company Status | 32 | événement |
| 5.07 | Submission of Matters to a Vote of Security Holders | 32 | événement |
| 5.08 | Shareholder Director Nominations | 33 | événement |
| 6.01 | ABS Informational and Computational Material | 34 | écartée : section 6 |
| 6.02 | Change of Servicer or Trustee | 34 | écartée : section 6 |
| 6.03 | Change in Credit Enhancement or Other External Support | 34 | écartée : section 6 |
| 6.04 | Failure to Make a Required Distribution | 36 | écartée : section 6 |
| 6.05 | Securities Act Updating Disclosure | 36 | écartée : section 6 |
| 6.06 | Static Pool | 36 | écartée : section 6 |
| 7.01 | Regulation FD Disclosure | 37 | écartée : hors B.1 |
| 8.01 | Other Events | 37 | écartée : hors B.1 |
| 9.01 | Financial Statements and Exhibits | 37 | écartée : pièces jointes |

## Ce que cette liste ne dit pas

- **Elle ne classe aucun article.** Le formulaire nomme des événements qu'une
  société déclare à la SEC ; il ne donne aucun mot qui les reconnaisse dans un
  titre de presse. Cette règle-là reste à écrire et à mesurer (12-2).
- **Elle n'est pas le périmètre des alertes de dépôts.** `filing_alerts` écarte
  en plus 2.02 et 5.07 parce qu'ils sont attendus : ici ils restent, un article
  sur des résultats est un événement. Depuis D89 elles servent 22 des 24
  (`docs/phase0/rubriques-8k.md`).
- **Elle est américaine** : le fil rattaché de 12-0 l'est aussi (aucun article
  hors US).
