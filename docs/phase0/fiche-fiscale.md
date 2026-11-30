# Lot 27-0 — Phase 0 : la fiche fiscale du compte et ses échéances

Rejouable : `python -m scripts.measure_fiche_fiscale` (hors réseau, sur le gel
22-0 et les sources déposées) → `docs/phase0/fiche-fiscale.json`. Mesuré le
2026-11-30.

Le lot 27 doit servir ce que la loi demande au titulaire du compte XTB (3916,
IFU, 2778-DIV, PFU à 31,4 %), **chaque chiffre avec sa source publiée**, et
servir « à vérifier » ce qu'aucune source ne tranche. Rien ici n'est un conseil
fiscal : la fiche cite, elle ne choisit pas (ni l'option au barème, ni la
dispense).

## 1. Les sources, toutes joignables depuis le poste

`bofip.impots.gouv.fr`, `www.impots.gouv.fr` et `www.service-public.fr`
répondent en 200 à `curl` depuis le poste ; **`www.legifrance.gouv.fr` répond
403** : le CGI ne se cite donc qu'à travers le BOFiP et les brochures, qui le
citent eux-mêmes. Cinq fiches déposées dans `docs/sources/` (deux PDF avec leur
empreinte, trois pages web dont l'empreinte est citée) :

| chiffre | valeur | source |
|---|---|---|
| PFU sur un dividende encaissé depuis le 1.1.2026 | **31,4 %** = 12,8 % + 18,6 % | `service-public-prelevements-sociaux-2026-11-30.md` ; brochure RCM page 4 |
| CSG sur les produits de placement | 9,2 % → **10,6 %** au 1.1.2026 | `impots-brochure-ir-2026-nouveautes.md` page 1 (LFSS 2026, art. 12) |
| dispense du 12,8 % | RFR de l'avant-dernière année < **50 000 €** (seul) / **75 000 €** (couple) ; attestation au **30 novembre** de l'année précédente ; **ne couvre pas les prélèvements sociaux** | brochure RCM page 1 ; BOFiP RCM-30-20-50 § 260 |
| 2778-DIV | le **15 du mois qui suit** le paiement ; due par le contribuable si le payeur est hors de France et non mandaté | BOFiP RCM-30-20-50 § 10, 20, 290 |
| payeur « établi en France » | siège ou succursale en France, **et compte-titres géré par cette succursale** | BOFiP RCM-30-20-50 § 60 |
| IFU | justificatif **2561 ter**, délivré par un payeur établi en France ; sinon 2778-DIV et 2047 | brochure RCM page 1 |
| 3916 | une par compte ouvert hors de France, même inutilisé, jointe à la 2042 | BOFiP CF-CPF-30-20 § 120, 180, 200 |
| amende 3916 | **1 500 €** par compte et par an (10 000 € si État non coopératif) | BOFiP CF-INF-20-10-50 § 10 |

**Limite de date** : la brochure 2026 porte sur les revenus 2025. Celle qui
portera les revenus 2026 paraîtra au printemps 2027 ; les taux 2026 viennent de
la brochure des nouveautés et de Service-Public (vérifiée le 30/06/2026).

## 2. Ce que les données du compte tranchent : XTB n'a opéré aucun prélèvement français

Tout dépend d'une question : XTB est-il, pour ce compte, un payeur « établi en
France » ? Si oui, il retient lui-même 12,8 % et 18,6 % et délivre l'IFU ; si
non, c'est au titulaire de déclarer.

Critère, fixé avant de compter mais **après** la lecture des ratios de 22-0
(publiés dans `contrat-transactions.md` §4) : un payeur établi en France retient
au moins les prélèvements sociaux, que la dispense ne couvre pas. Un versement
reçu à plus de **1 − 0,186 = 0,814** de son brut attendu n'a donc supporté aucun
prélèvement français.

| titre | détachement | reçu / brut | prouve l'absence de prélèvement français |
|---|---|---|---|
| AIXA (DE) | 2026-05-14 | 0,732 | non (la retenue allemande suffit) |
| EOG (US) | 2026-07-17 | **0,828** | **oui** |
| RIO (ADR) | 2026-03-06 | **0,978** | **oui** |
| VOXR (CA) | 2026-06-30 | 0,724 | non (la retenue canadienne suffit) |

**Deux versements sur quatre le prouvent.** Avec 18,6 % de plus, RIO aurait
reçu au plus 0,814 de son brut, EOG au plus 0,85 × 0,814 = 0,69. Le barème XTB
déposé le confirme par ailleurs : les actions sont « enregistrées sur le compte
omnibus tenu par le Dépositaire » et seule la retenue étrangère y est décrite
(`xtb-table-frais-commissions-2026-05-29.pdf`, page 6, « Retenues à la
source »).

**Ce que ça ne tranche pas** : que le compte soit « ouvert hors de France » au
sens de la 3916. Un payeur établi en France qui omettrait le prélèvement est
improbable, pas impossible. La pièce qui tranche est le contrat d'ouverture ou
un relevé : l'entité qui tient le compte et son adresse.

## 3. L'échéancier 2026, conditionnel

Si le payeur est hors de France **et** si le RFR de 2024 du foyer atteint le
seuil, une 2778-DIV est due le 15 du mois qui suit chaque paiement :

| titre | payé le | 2778-DIV au plus tard |
|---|---|---|
| RIO | 2026-04-16 | 2026-05-15 |
| AIXA | 2026-05-19 | 2026-06-15 |
| VOXR | 2026-07-15 | 2026-08-15 |
| EOG | 2026-08-03 | 2026-09-15 |
| RIO (détaché le 14/08) | **non saisi** | `null` — `dividend_not_entered` |
| EOG (détaché le 16/10) | **non saisi** | `null` — `dividend_not_entered` |

Le report d'une échéance qui tombe un samedi ou un jour férié (le 15/08) n'est
pas traité : aucune source déposée ne le dit. Les montants (12,8 % et 18,6 % du
brut attendu) sont servis en devise native comme ordre de grandeur : le taux de
conversion en euros de l'assiette n'est tranché par aucune source déposée.

## 4. Les six points « à vérifier »

1. **Le payeur est-il établi en France ?** (BOFiP § 60) — contrat ou relevé XTB.
2. **Le compte est-il « ouvert hors de France » (3916) ?** — même pièce ; aucun
   paragraphe du BOFiP ne traite la succursale.
3. **XTB délivre-t-il un IFU (2561 ter) ?** — l'espace client XTB au printemps.
4. **Le RFR du foyer atteint-il 50 000 / 75 000 € ?** — FinTerminal ne l'a pas,
   et ne doit pas le stocker sans décision de Daoudi.
5. **Comment se paient les 18,6 % sous le seuil, payeur étranger ?** — le BOFiP
   RCM-30-20-50 ne décrit la 2778-DIV que pour le prélèvement de l'article
   117 quater.
6. **Date limite de la 2042 en 2027** — calendrier non publié.

## 5. Ce que la Phase 0 décide pour 27-1

- La fiche est **un payload de citations** : chaque ligne porte `value`,
  `status` (`established` / `to_verify`) et `source` (fichier et paragraphe).
  Un point ouvert vaut `null`, jamais une valeur supposée.
- Le constat du §2 est servi comme une **mesure** (ratios, seuil 0,814), pas
  comme une conclusion juridique.
- L'échéancier se recalcule à la requête sur `transactions` ; les dividendes
  détachés non saisis viennent de la règle de 26-3 (`portfolio_missing_dividends`).
- Aucun montant d'impôt « dû » n'est servi : sans le RFR et sans la conversion
  tranchée, ce serait un chiffre fabriqué.
