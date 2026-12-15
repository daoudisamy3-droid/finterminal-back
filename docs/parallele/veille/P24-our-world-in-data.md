# Our World in Data — RETENU

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://ourworldindata.org/grapher/life-expectancy.csv?v=1&csvType=full&useColumnShortNames=true` | 200 | **605 252** | `text/csv` | `curl -sS -m 90 -o owid_life.csv -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |
| `.../grapher/life-expectancy.metadata.json?v=1&csvType=full&useColumnShortNames=true` | 200 | 4 370 | `application/json` | idem |
| `https://ourworldindata.org/faqs` | 200 | 189 403 | `text/html; charset=utf-8` | `curl -sSL -o owid_faq.html -w '...'` |

Aucune clé, aucun en-tête d'authentification, aucune page de vérification : la première ligne du CSV est `entity,code,year,life_expectancy_0`, la deuxième `Afghanistan,AFG,1950,28.1563`.

## Ce que le fichier contient vraiment

**Série mesurée — espérance de vie à la naissance (`life-expectancy`)** :
- **21 565 lignes, 265 entités** (pays + régions + agrégats).
- **Année minimale du fichier : 1543. Année maximale : 2023.**
- France (`code = FRA`) : **208 observations, première 1816 = 40,1 ; dernière 2023 = 83,3253.** Unité : années.
- Métadonnée `dateDownloaded: 2026-12-15`.
- Citation servie par le fichier de métadonnées : « Riley (2005); Zijdeman et al. (2015); HMD (2025); UN WPP (2024) — with major processing by Our World in Data ».

**Point important mesuré** : le jeu cite UN WPP 2024 mais **s'arrête en 2023**, alors que WPP 2024 projette jusqu'en 2101 (voir la fiche `P24-onu-wpp.md`). OWID ne sert pas les projections sur cette série.

L'API est régulière et prévisible : `/<slug>.csv` et `/<slug>.metadata.json` pour chaque graphique du site. Les métadonnées donnent `titleShort`, `titleLong`, `descriptionShort`, `descriptionKey` (plusieurs paragraphes d'explication méthodologique, y compris les ruptures de série connues), `citationShort`, `citationLong`, `owidVariableId`.

## Conditions d'usage

Lues sur `https://ourworldindata.org/faqs` :

> « Originally published by [author names] at Our World in Data. Republished here under a **Creative Commons license** » — le lien pointe sur `https://creativecommons.org/licenses/by/4.0/`, donc **CC BY 4.0**.

> « Link back to the original material on our site, for example, on the words "Originally published". »

Réserve explicite, citée :

> « Note that **some of the charts on our site were produced by third parties and are subject to their license terms**. »

**Conditions à servir avec la donnée** : (1) attribution à Our World in Data **et** aux producteurs d'origine, en reprenant le champ `citationShort` ou `citationLong` servi par le fichier de métadonnées ; (2) lien vers la page OWID d'origine ; (3) vérifier, graphique par graphique, qu'il ne s'agit pas d'un contenu tiers sous une autre licence.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot.
- **Porte B — Utilité : OUVERTE.** 265 entités, profondeur 1543→2023 mesurée, et la métadonnée porte sa propre citation : c'est exactement la case « donnée sociale et démographique longue » que le terminal n'a pas du tout.
- **Porte C — OUVERTE sous condition.** CC BY 4.0, avec attribution aux producteurs amont et réserve sur les contenus tiers.

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 5 | 1543→2023 sur 265 entités pour une seule série ; des centaines de graphiques au même format `/<slug>.csv` |
| Licence /3 | 3 | CC BY 4.0, lien vers la licence lu sur la page de FAQ |
| Poids des dépendances /3 | 3 | CSV plat sur HTTP nu, sans clé, aucune bibliothèque |
| Maintenance /2 | 2 | `dateDownloaded: 2026-12-15`, sources amont datées de 2024-2025 dans la citation |
| Tests et CI /2 | 1 | Pas de client officiel ; l'API `/<slug>.csv` + `/<slug>.metadata.json` est documentée et régulière |
| Provenance /2 | 1 | **Retraitement** (« with major processing by Our World in Data »), pas une source primaire : OWID recompose Riley, Zijdeman, HMD et WPP en une série continue |
| Doublon /2 | 2 | Aucun : le terminal n'a aucune donnée sociale ou démographique |
| Coût réseau /1 | 1 | 605 Ko pour 21 565 lignes sur 265 entités ; téléchargeable une fois et mis en cache |
| **Total** | **18/20** | |

## Décision

**RETENU** (18/20, utilité 5/5). Source de choix pour le volet social et démographique de P24, et la métadonnée qui accompagne chaque série porte déjà sa citation — ce qui règle l'obligation d'attribution sans travail supplémentaire. **Condition : servir le champ `citationShort` du fichier de métadonnées à côté de la donnée**, puisque OWID n'est pas la source primaire.

## Ce que cette fiche ne prouve pas

- Une série sur plusieurs centaines. Rien ne garantit que les autres graphiques aient la même profondeur, les mêmes entités, ni la même licence — la FAQ avertit elle-même que certains sont des contenus tiers.
- La licence a été lue sur la page de FAQ, pas dans un fichier `LICENSE` par jeu de données : il n'existe pas de champ `license` dans le `metadata.json` mesuré.
- Aucun quota sondé.
- Le paramètre `v=1` de l'URL n'a pas été étudié : son effet sur le versionnage des données est inconnu.
