# `public-apis/public-apis` — grille P0, lot P13 (ligne R110)

Mesuré le 2026-12-15. Périmètre imposé : **ce qu'il apporte en sources
financières gratuites SANS CLÉ**, rien d'autre.
**Rendu : s'inspirer, 13/20** — et le vrai apport tient en une ligne.

## Les trois lectures

1. **Gitingest (ligne de commande)** — deux passes :
   - `-i "*.md"` → **0 fichier analysé, 13 tokens**. Le `README.md` fait
     **429 062 octets** (`gh api .../contents` le confirme) et **gitingest le
     saute** — plafond de taille par fichier. **C'est un piège de l'outil à
     connaître : un dépôt dont tout le contenu tient dans un seul gros fichier
     revient vide sans erreur.**
   - sans filtre → **17 fichiers, 128,8 k tokens** (`public-apis-full.txt`), le
     `README.md` toujours absent.
   - **Contournement** : `curl` sur
     `https://raw.githubusercontent.com/public-apis/public-apis/master/README.md`
     → HTTP **200**, **429 062 octets**, `text/plain; charset=utf-8`. C'est cette
     copie qui a été dépouillée.
2. **GitDiagram** — `https://gitdiagram.com/public-apis/public-apis` : HTTP
   **200**, **101 077 octets**, `text/html; charset=utf-8`,
   `grep -c flowchart` = **1**. Le diagramme est présent. Il n'a aucune valeur
   ici : le dépôt est un document, pas un logiciel ; son seul code est
   `scripts/validate` (le linter du tableau).
3. **Fiche d'identité `gh api`** :
   | champ | valeur |
   | --- | --- |
   | licence | **MIT** |
   | dernier commit de `master` | **2026-12-13T19:53:29Z** |
   | archivé | **non** |
   | étoiles / taille | 504 933 / 26 445 Ko |
   | issues ouvertes | 3 617 |
   | **`homepage`** | **`https://APILayer.com/?utm_source=Github&utm_medium=Referral&utm_campaign=Public-apis-repo`** |

## PRODUIT COMMERCIAL GLISSÉ DANS LE LIBRE — trouvé, et il est structurel

Ce n'est pas caché, mais ce n'est pas marginal non plus : **c'est la première
chose du document.**

- La `homepage` déclarée dans l'API GitHub **est un lien de parrainage** vers
  APILayer, avec `utm_medium=Referral` et une campagne nommée
  `Public-apis-repo`. Le champ que `gh api` sert comme « site du projet » est un
  lien d'affiliation.
- Le `README.md` s'ouvre, **avant tout index**, sur `<div align="center">
  Sponsored by</div>` et le logo APILayer, puis sur « **One free API key** for IP
  geolocation, email validation, flight data, **stock prices** and web search ».
- La **première section `###` du document est `### APILayer APIs`** (ligne 31),
  onze produits de l'éditeur-sponsor, avant les 50 sections thématiques.
  Marketstack (données boursières), Fixer et Exchangerate Host (change) y sont.
- Le texte dit lui-même qui écrit la liste : « manually curated by community
  members like you **and folks working at APILayer** ».
- **Tous** les liens du sponsor portent
  `utm_source=Github&utm_medium=Referral&utm_campaign=Public-apis-repo`, et les
  entrées vedettes du tableau portent la variante
  `…-Best-sellers`. Même dans la section Finance alphabétique, la **première
  ligne** est Marketstack, avec ce marquage.

Deux autres entrées financières renvoient à `apilayer.com/developers/suite`
(« Bank Data », « Tax Data »). **Le signal n'est pas « licence douteuse » —
la licence est MIT. Le signal est que la main qui classe vend.**

## Les trois portes

- **Porte A — ouverte.** Un fichier markdown servi en clair, MIT.
- **Porte B — ouverte, mais presque vide.** Voir la mesure ci-dessous.
- **Porte C — ouverte.** MIT.

## La mesure, section Finance

Dépouillé par script sur la copie `raw.githubusercontent.com` :

| | valeur |
| --- | ---: |
| lignes de tableau dans tout le document | **2 852** |
| lignes de la section `### Finance` | **133** |
| dont colonne `Auth` déclarée « No » | **51** |

Sur ces 51, ce qui reste après avoir écarté les hors-sujet (calculateurs
d'impôt, validateurs d'IBAN et de BIN, prix de l'or au gramme pour les pays du
Golfe, classements d'écoles de trading) et les opérateurs sans provenance
(domaines `*.vercel.app`, `*.netlify.app`, pages GitHub personnelles) :

| entrée | verdict | mesure |
| --- | --- | --- |
| **Fed Treasury** (`api.fiscaldata.treasury.gov`) | **le seul apport réel, et il était déjà sur notre liste** | HTTP **200**, **2 794 octets**, `application/json`. Première observation **lue dans le fichier** : `record_date 2026-12-11`, `account_type "Treasury General Account (TGA) Opening Balance"`, `open_today_bal 805541`. **Sans clé.** Mais `docs/parallele/P15.md` le nomme déjà deux fois comme candidat non mesuré : le dépôt ne nous l'apprend pas |
| **Econdb** | **l'étiquette du tableau est FAUSSE** | déclaré `Auth: No`. Mesuré : `https://www.econdb.com/api/series/CPIUS/?format=json` → HTTP **401**, **58 octets**, `application/json`, corps `{"detail":"Authentication credentials were not provided."}` |
| **EU ETF Check** (`api.ucitsfinder.com`) | **200 qui ne prouve rien** | HTTP **200**, **5 041 octets**, mais `text/html; charset=UTF-8` : une page de présentation (`<title>EU retail eligibility API (PRIIPs → UCITS)</title>`), pas une réponse d'API. Le tableau ne donne que la racine, aucun point d'entrée documenté |
| **QuiVad** (positions courtes de 23 régulateurs depuis 2010) | **doublon** | `app/services/short_positions_intl.py` et l'outil `short_positions_intl` servent déjà cette famille |
| **Futures Clock** (horaires de 65 contrats) | doublon partiel | `markets_sessions` existe |
| **TickerInside** (composition de tous les ETF US, recouvrement) | candidat, non mesuré | opérateur inconnu, aucune provenance déclarée |

**La leçon de ce dépôt est donc l'inverse de ce qu'il promet** : sa colonne
`Auth` n'est pas une mesure, c'est une déclaration de contributeur, et elle est
démontrée fausse au premier test. Rappel de méthode qui s'applique dans les deux
sens : **un 200 ne prouve rien** (ucitsfinder), et **un « No » dans un tableau
ne prouve pas l'absence de clé** (Econdb).

## La note sur 20

| critère | note | mesure |
| ---: | ---: | --- |
| Utilité | **1**/5 | 51 entrées sans clé dans Finance, **une seule** institutionnelle et neuve (FiscalData), **déjà nommée dans notre P15**. Une étiquette d'authentification démentie par la mesure |
| Licence | **3**/3 | MIT |
| Poids des dépendances | **3**/3 | aucune : c'est un fichier markdown |
| Maintenance | **2**/2 | non archivé, commit du 2026-12-13 |
| Tests et CI | **2**/2 | `.github/workflows/` : `test_of_push_and_pull.yml`, `test_of_validate_package.yml`, `validate_links.yml` ; `scripts/tests` et `scripts/validate` |
| Provenance | **0**/2 | « curated by… folks working at APILayer », produits du sponsor en première section, parrainage sur chaque lien, **et la source du classement de la colonne `Auth` n'est jamais dite** — colonne mesurée fausse |
| Doublon | **1**/2 | FiscalData déjà sur notre liste, QuiVad déjà servi, Futures Clock partiellement |
| Coût réseau | **1**/1 | lire un fichier markdown |
| **total** | **13**/20 | |

**13 → s'inspirer**, et l'utilité à 1 interdit de toute façon « retenu ».

## Ce qu'on reprend — une chose, et c'est une méthode

**La colonne `Auth` est un INDICE DE DÉPART, jamais une mesure.** C'est exactement
la règle que le dépôt nous a déjà coûtée ailleurs (Stooq : HTTP 200 sur
796 octets de vérification anti-robot). Repris comme consigne : **toute source
tirée d'un annuaire entre dans la file avec la mention « auth non mesurée », et
sa première ligne de travail est un appel réel dont on note le code, les octets
et le `content-type`.** Deux des trois entrées testées ici ont démenti leur
étiquette.

À titre de piste, et seulement de piste : **`api.fiscaldata.treasury.gov` sert le
TGA au JOUR**, là où notre liquidité nette lit `WDTGAL` chez FRED, **hebdomadaire
et calé sur le mercredi** (`CLAUDE.md`, « Liquidité nette : deux unités, un seul
mercredi »). C'est une profondeur de fréquence que nous n'avons pas. Mais la
Phase 0 reste à faire et elle appartient à **P15**, où la source était déjà
inscrite — pas à P13.

## Ce qu'on refuse

- **Les onze produits APILayer**, Marketstack en tête : clé requise, offre
  gratuite plafonnée, et c'est le sponsor qui se classe lui-même en premier.
- **Les 40 et quelques entrées « sans clé » d'opérateurs anonymes** (`*.vercel.app`,
  `*.netlify.app`, pages GitHub personnelles, agrégateurs de signaux « AI-ranked »
  comme `Top 5 Stocks` ou `HAI Composite`). Provenance nulle, et plusieurs
  servent des classements de titres — soit un verdict d'achat déguisé, que la
  porte B ferme seule.
- **`Portfolio Optimizer` (`portfoliooptimizer.io`)** : un service hébergé qui
  calcule ce que nous calculons déjà en interne. Rendre un appel sortant
  obligatoire pour de l'arithmétique est l'inverse de la règle maison.
- **L'annuaire comme source de veille récurrente.** 2 852 lignes dont 133
  financières, 3 617 issues ouvertes, et un contributeur sur deux qui est le
  sponsor : le rapport signal/bruit ne justifie pas un passage régulier.
