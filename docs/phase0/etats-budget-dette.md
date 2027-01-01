# R149 / P25-0 — budgets, dette, réserves et ressources des États : quelles sources gratuites répondent, et sur combien de pays

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Spécification : S23 (`docs/parallele/specs.md`), lot P25.

**Critères écrits AVANT toute lecture réseau.** Le premier commit de la branche
`lot/r149-etats-budget-dette` les fige ; ce qui suit « Résultat » est écrit
après, et tout écart entre l'annonce et le fait est déclaré là plutôt que
corrigé ici.

## Ce qui est déjà tranché, et ce que ce lot n'a pas à refaire

- **L'accès et le contrat de champ des producteurs** sont mesurés :
  `docs/parallele/sources-pays.md` (douze sources notées) et
  `docs/phase0/contrat-sources-pays.md` (R113 : FMI en XML SDMX 2.1 seulement,
  JSON en 500 ; Banque mondiale en JSON trivial ; un `200` vide au FMI). Ce lot
  réutilise ces contrats, il ne les remesure pas.
- **Ce que le MCP sert déjà** ne couvre AUCUNE famille de P25 : relu le
  2027-01-01, `macro_world_bank_country` refuse `GC.DOD.TOTL.GD.ZS` en 422
  (« 109 pays sur 217, 13 seulement pour 2025, ni FRA ni JPN ni SAU ; relève
  du FMI WEO (lot P25) ») ; `macro_bis_credit` ne sert que le crédit au
  secteur **privé** ; `macro_us_treasury_fiscal` ne sert que les États-Unis.
  Ces trois outils restent le témoin, pas la source du lot.

## Le panel, fixé par une règle

**Les 40 premières économies** : les 40 pays (agrégats exclus, par le champ
`region.id` de la liste des pays de la Banque mondiale) au PIB en dollars
courants (`NY.GDP.MKTP.CD`) le plus élevé sur la dernière année où au moins
150 pays sont remplis. Le panel est écrit dans le gel ; il n'est pas choisi à
la main.

## Les familles, et la grandeur lue pour chacune

| famille | grandeurs lues | source candidate |
|---|---|---|
| F1 budget et dette (FMI) | recettes, dépenses, solde total, solde primaire, dette brute, dette nette, en % du PIB | FMI WEO (`api.imf.org`) |
| F2 dépenses par fonction | dépenses des administrations par fonction (COFOG) | FMI GFS, sinon non mesuré |
| F3 dette historique | dette brute en % du PIB, plus ancien point | FMI, base historique de la dette publique |
| F4 dette détaillée | dette de l'administration centrale, dette extérieure, charge d'intérêts | Banque mondiale (WDI, IDS) ; BRI si un flux de dette publique est servi en fichier complet |
| F5 réserves et or | réserves totales, réserves hors or (donc l'or en valeur par différence), mois d'importations couverts, or en volume | Banque mondiale ; FMI (réserves internationales) pour le volume d'or |
| F6 ressources et eau | rentes des ressources en % du PIB, eau douce renouvelable par habitant, stress hydrique, terres arables ; réserves prouvées de pétrole, gaz, charbon | Banque mondiale ; pour les réserves prouvées, une source publiée en fichier libre si elle existe, sinon nommée |

## Critères, et ce qui compte comme échec

- **C1 — joignable gratuitement, sans compte ni carte.** Une source qui exige
  une clé, un jeton ou un compte est **nommée** avec ce qu'elle exige, et
  comptée « non joignable sans compte » ; aucun compte n'est créé.
- **C2 — jugé sur des VALEURS, jamais sur un `200`** (leçon R113 : un `200` à
  3 273 octets sans observation). On compte les observations non nulles ; une
  ligne `value: null` de la Banque mondiale ne compte pas.
- **C3 — couverture récente** : par grandeur, le nombre de pays du panel qui
  ont une valeur observée pour une année **de 2023 à 2026**. Les années au-delà
  de 2026 (prévisions du WEO) ne comptent pas. Si la source ne distingue pas
  l'estimation de l'observation sur ces années, c'est écrit.
- **C4 — profondeur** : par grandeur, la plus ancienne année servie sur le
  panel, et l'année de début médiane.
- **C5 — format** : le type servi et la forme (XML SDMX, JSON, fichier).
- **Classement par grandeur, fixé d'avance** : **utilisable** à 30 pays sur 40
  ou plus ; **partielle** de 15 à 29 ; **insuffisante** sous 15 ;
  **non joignable** si C1 ou C2 échoue.
- **C6 — une grandeur publiée par deux producteurs** (dette brute FMI contre
  dette de l'administration centrale Banque mondiale) : l'écart est relevé sur
  les pays communs, pas tranché (S23 : « jamais deux conventions mélangées »).

## Ce que ce lot ne fait PAS, et les règles qui s'imposent à lui

- **Rien dans `app/`**, aucune donnée servie, aucun cron.
- **Aucune aspiration en masse** : le FMI l'interdit. **Une requête par
  grandeur**, le panel entier dans la clé (`USA+CHN+…`), jamais une requête
  par pays. Un fichier complet se télécharge avec un **plafond de 50 Mo** écrit
  d'avance ; au-delà, la lecture s'arrête et c'est dit.
- **Aucune clé, aucun service payant, aucun contournement** d'un refus.
- **Aucune note de pays, aucun verdict** de solvabilité : des couvertures et
  des dates.
- La découpe en R149-1, R149-2… s'écrit à partir du résultat, pas avant.

## Résultat

À écrire après la mesure.
