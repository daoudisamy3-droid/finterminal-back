# Projet Maddison (GGDC, université de Groningue) — RETENU SOUS CONDITION

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://dataverse.nl/api/access/datafile/421302` | 200 | **4 903 804** | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` | `curl -sSL -m 180 -o maddison.xlsx -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |

Contrôle du contenu : `file maddison.xlsx` → `Microsoft Excel 2007+`. Le `content-type` annoncé correspond au fichier réellement reçu. Aucune clé, aucune page de vérification.

## Ce que le fichier contient vraiment

Onglets lus dans `xl/workbook.xml` : `GDPpc`, `Notes`, `Sources`, `Population`, `Full data`, `Regional data`, `Maddison original sources`.

**Onglet `Full data`** (feuille `sheet5.xml`) :
- En-tête lu dans le fichier : `countrycode, country, region, year, gdppc, pop`.
- **131 144 lignes de données.**
- **Année minimale : 1. Année maximale : 2022.**
- **169 codes pays distincts.**
- France (`FRA`), colonne `gdppc` non nulle : **748 observations, première `year = 1` → 956 ; dernière `year = 2022` → 39 065,709582467629.**
- Première ligne de données du fichier : `AFG, Afghanistan, South and South East Asia, 1, <vide>, <vide>` — **l'année 1 existe comme ligne pour tous les pays, le plus souvent sans valeur**.
- Dernière ligne : `ZWE, Zimbabwe, Sub Saharan Africa, 2022, 1703,5293725691904, 15204,66`.
- Unités : `gdppc` en dollars internationaux de 2011 (indiqué dans l'onglet `Notes`, non relu ici), `pop` en milliers.

C'est la version **Maddison 2023**, la plus récente publiée. Le colonnage inclut `region`, directement utile à un atlas.

## Conditions d'usage

**AUCUNE CONDITION LUE.** Le fichier a été téléchargé par son identifiant Dataverse direct (`dataverse.nl/api/access/datafile/421302`) : cet appel ne sert aucune page de licence, et le classeur lui-même n'a pas été inspecté pour une feuille de licence au-delà des noms d'onglets.

Le champ `terms_of_use` de DBnomics pour le fournisseur `GGDC` pointe vers `https://www.rug.nl/ggdc/productivity/pwt/` — **page non appelée dans cette campagne**.

**Je n'écris aucune licence pour Maddison.** À lire avant tout service de la donnée : la page de dépôt Dataverse du jeu et l'onglet `Notes` du classeur.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot ; 4,9 Mo d'un vrai XLSX.
- **Porte B — Utilité : OUVERTE.** PIB par habitant et population, 169 pays, 2022 ans de profondeur mesurés, colonne `region` incluse : c'est la seule source du panel qui remonte avant 1800 sur des pays nommés.
- **Porte C — NON MESURÉE.** Aucune condition lue.

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 4 | Année 1 → 2022, 169 pays, 131 144 lignes, mais **deux variables seulement** (`gdppc`, `pop`) |
| Licence /3 | **non mesuré** | aucune page de conditions appelée |
| Poids des dépendances /3 | 2 | XLSX : il faut un lecteur de classeur (ici `zipfile` + `ElementTree` de la bibliothèque standard, donc zéro dépendance externe possible) |
| Maintenance /2 | 1 | Version Maddison 2023, dernière année de données 2022 — publication à rythme pluriannuel, pas de mise à jour continue |
| Tests et CI /2 | 1 | Pas de client officiel ; le fournisseur `GGDC` de DBnomics est indexé le 2026-12-15 (0 jour), donc un accès indirect existe et vit |
| Provenance /2 | 2 | Groningen Growth and Development Centre, source académique de référence |
| Doublon /2 | 2 | Aucun : le terminal n'a aucune série longue par pays |
| Coût réseau /1 | 1 | 4,9 Mo une fois, puis cache — un fichier, pas une API |
| **Total** | **la note ne se totalise pas** | le critère Licence est **non mesuré** ; sous-total des critères mesurés : **13 sur 17** |

## Décision

**RETENU SOUS CONDITION** : la donnée est excellente et unique en profondeur, mais **la condition d'usage n'a pas été lue**. À faire avant de servir un chiffre : ouvrir la page de dépôt du jeu sur Dataverse et l'onglet `Notes` du classeur, et écrire la licence trouvée. Tant que ce n'est pas fait, la note ne se totalise pas et la source ne peut pas être déclarée retenue sèche.

## Ce que cette fiche ne prouve pas

- **Elle ne prouve rien sur la licence.**
- L'identifiant `421302` de Dataverse a été utilisé tel quel : je n'ai pas vérifié qu'il correspond bien à la publication officielle « Maddison Project Database 2023 » plutôt qu'à un fichier annexe. Le contenu (169 pays, jusqu'en 2022, colonnes conformes) est cohérent avec cette version, mais la correspondance n'est pas prouvée par une page de dépôt lue.
- Les onglets `Notes`, `Sources` et `Regional data` n'ont pas été lus : les unités citées (dollars internationaux 2011, population en milliers) viennent de la convention connue du jeu, **pas d'une lecture du fichier**.
