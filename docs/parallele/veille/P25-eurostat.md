# Eurostat — API de diffusion JSON-stat — RETENU

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/gov_10dd_edpt1?format=JSON&geo=FR&na_item=GD&sector=S13&unit=PC_GDP` | 200 | 3 772 | `application/json` | `curl -sS -m 90 -o eurostat_gov10dd.json -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |
| `.../1.0/data/gov_10a_exp?format=JSON&geo=FR&sector=S13&unit=PC_GDP&na_item=TE&cofog99=GF10` | 200 | 4 133 | `application/json` | idem |
| `https://ec.europa.eu/eurostat/about-us/policies/copyright` | **404** | 162 108 | `text/html;charset=UTF-8` | **Piège : 404 avec 162 Ko de page.** L'adresse donnée par le champ `terms_of_use` de DBnomics est morte. |
| `https://ec.europa.eu/eurostat/web/main/help/copyright-notice` | 200 | 178 788 | `text/html;charset=UTF-8` | `curl -sSL -o estat_cr2.html -w '...'` |

Aucune clé, aucun en-tête d'authentification, aucune page de vérification.

## Ce que le fichier contient vraiment

**Série 1 — France, dette publique consolidée, % du PIB (`gov_10dd_edpt1`, `sector=S13`, `na_item=GD`, `unit=PC_GDP`)** :
- `label` : *Government deficit/surplus, debt and associated data*
- `updated` : **2026-10-21T11:00:00+0200** (55 jours avant la mesure)
- `extension.datastructure.version` : 55.0
- **31 périodes, 31 valeurs.**
- **Première observation : 1995 = 57,8.**
- **Dernière observation : 2025 = 115,7.**
- Unité lue dans le fichier : `PC_GDP` → *Percentage of gross domestic product (GDP)*.

**Série 2 — France, dépenses publiques par fonction (`gov_10a_exp`, `cofog99=GF10` protection sociale, `na_item=TE`, `unit=PC_GDP`)** :
- `label` : *General government expenditure by function (COFOG)*
- `updated` : **2026-10-21T23:00:00+0200**
- L'enveloppe de périodes servie va de **1990 à 2025**, soit 36 périodes, **mais les deux bornes sont nulles**. En ne retenant que les cases qui portent une valeur : **30 observations, 1995 = 22,0 → 2024 = 23,7** (% du PIB).
- Libellé de fonction lu dans le fichier : `GF10 = Social protection`.
- Deuxième illustration de la règle : l'enveloppe annoncée par le fichier (1990-2025) est plus large de 5 ans que la profondeur réellement portée par des valeurs.

Format : JSON-stat 2.0 — dimensions nommées, index de temps, dictionnaire `value` indexé par position. Les cases vides sont **absentes** du dictionnaire `value`, pas à `null` : un client naïf qui lit `value["0"]` croit que la série commence à 1990.

## Conditions d'usage

Lues sur `https://ec.europa.eu/eurostat/web/main/help/copyright-notice` :

> « **Reuse of statistical data, metadata, publications, and other dissemination tools published on this website for commercial or non-commercial purposes is authorised provided the source is acknowledged.** »

> « … means that you can re-use the content provided you acknowledge the source and indicate any changes you have made. »

> « The reuse policy of the European Commission is implemented by the Decision of 12 December 2011 [Décision 2011/833/UE]. »

> « These general principles can be subject to conditions which may be specified in individual copyright notices. Therefore, users are advised to refer to the copyright information on the individual documents. »

> « The permission granted above does not extend to any material whose copyright is identified as belonging to a third party… Logos and trademarks are excluded. »

**Conditions à servir avec la donnée** : mention « Source : Eurostat » + signalement de toute transformation. Usage commercial **explicitement autorisé**. Réserve : les jeux portant un avis de copyright particulier et les contenus tiers sortent de cette autorisation.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot.
- **Porte B — Utilité : OUVERTE.** `gov_10dd_edpt1` couvre la dette et le solde ; `gov_10a_exp` couvre exactement la case « dépenses publiques par fonction » de P25, à 10 fonctions COFOG, pour l'UE.
- **Porte C — Licence : OUVERTE sous condition légère.** Réutilisation commerciale autorisée par écrit, contre attribution.

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 4 | Dette 1995→2025 et COFOG 1995→2024 mesurés, mais périmètre **UE seulement** : inutile pour les 200+ pays de l'atlas P24 |
| Licence /3 | 3 | Réutilisation commerciale autorisée noir sur blanc, contre attribution (Décision 2011/833/UE) |
| Poids des dépendances /3 | 3 | JSON-stat sur HTTP nu, sans clé ; aucune bibliothèque nécessaire |
| Maintenance /2 | 2 | `updated: 2026-10-21`, soit 55 jours |
| Tests et CI /2 | 1 | Pas de client officiel Python Eurostat ; l'API est documentée et stable (`/statistics/1.0/`), les clients tiers (`eurostat`, `pandasdmx`) n'ont pas été mesurés ici |
| Provenance /2 | 2 | Source primaire, office statistique de l'UE |
| Doublon /2 | 2 | Le terminal n'a de la zone euro que des séries BCE ; aucune donnée budgétaire Eurostat |
| Coût réseau /1 | 1 | 3,8 Ko pour 31 points — le plus léger de tout le panel |
| **Total** | **18/20** | |

## Décision

**RETENU** (18/20, utilité 4/5). Source de référence de P25 pour l'Union européenne, et la plus économe en octets du panel. Deux pièges à coder : l'adresse de copyright que DBnomics répercute est un 404, et les cases vides sont **absentes** du dictionnaire `value` (il faut croiser avec l'index de temps avant d'annoncer une première observation).

## Ce que cette fiche ne prouve pas

- Deux jeux mesurés. Rien ne garantit que les autres jeux `gov_*` aient la même profondeur ni la même date de mise à jour.
- Le périmètre géographique n'a pas été énuméré : je n'ai mesuré que `geo=FR`. Le nombre de pays réellement servis par `gov_10dd_edpt1` reste non mesuré.
- Aucun quota sondé : pas de rafale, donc pas de borne de débit.
- La Décision 2011/833/UE elle-même n'a pas été lue : seule la paraphrase d'Eurostat l'a été.
