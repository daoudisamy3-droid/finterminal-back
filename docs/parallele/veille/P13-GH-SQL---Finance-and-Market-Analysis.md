# P13 · `jainil20/SQL---Finance-and-Market-Analysis` — ÉCARTÉ (portes B et C)

Analysé le 2026-12-15, ligne R103, lot P13. **Nom de la Veille TROMPEUR : ce dépôt ne parle
ni de finance de marché, ni de marchés financiers.**

## Fiche d'identité (`gh api`, 2026-12-15)

| | |
| --- | --- |
| Licence | **AUCUNE** — `.license` est `null`, donc `spdx_id` absent = **tous droits réservés** |
| Dernier commit de `main` | **2023-10-04T14:04:58Z** (« Update README.md ») — **2 ans et 2 mois** |
| Archivé | non — `fork` : non |
| Taille, étoiles | 26 Ko, 4 étoiles |
| Créé | 2023-10-04T07:34:50Z — **dépôt écrit en une seule journée** |
| Description GitHub | `null` |

## Les trois lectures

1. **Gitingest** (CLI) : 14 fichiers, **5,8 k tokens**, intégralement lu.
2. **GitDiagram** : la première requête rend **HTTP 308** (redirection vers la casse
   minuscule). Suivie (`curl -sL`), l'URL effective
   `https://gitdiagram.com/jainil20/sql---finance-and-market-analysis` rend **200,
   52 596 octets, `text/html`**, et `grep -c flowchart` = **0**. Coquille de l'application.
   **Le diagramme n'est PAS obtenu.**
3. **`gh api`** : ci-dessus.

Aucun `.sql` n'a été exécuté.

## Ce que le dépôt contient, mesuré

Trois dossiers : `Queries for Analysis/` (3 fichiers), `Stored Procedures/` (5),
`Views and Functions/` (5). Dialecte **MySQL**.

Les tables interrogées sont `fact_sales_monthly`, `fact_forecast_monthly`, `fact_gross_price`,
`dim_product`, `dim_customer`, `fact_act_est`. Les objets livrés :
`get_fiscal_year`, `get_fiscal_quarter`, `net_sales`, `sales_preinvoice_discount`,
`sales_postinvoice_discount`, `get_top_n_customers_by_net_sales`,
`get_top_n_products_by_net_sales`, `get_top_n_markets_by_net_sales`, `get_market_badge`,
`get_forecast_accuracy`.

**C'est un exercice de reporting commercial, pas d'analyse de marché.** Les requêtes calculent
les ventes brutes du client « Croma » (`customer_code=90002002`) pour l'exercice 2021, le
classement des produits et des clients, et l'écart entre quantités prévues et vendues. Le mot
« market » y désigne un **marché commercial** (« India »), et `get_market_badge` attribue
« GOLD » ou « SILVER » à une zone de vente. Le mot « finance » y désigne la **comptabilité de
vente** (remises avant et après facture, chiffre d'affaires net).

**Zéro ligne du dépôt touche un prix de titre, un rendement, un émetteur coté ou un indice.**

## Les trois portes

| porte | état | mesure |
| --- | --- | --- |
| **A. Accès** | ouverte | aucune clé, aucun service |
| **B. Utilité** | **FERMÉE** | aucune case du terminal n'appelle un classement de clients ni une justesse de prévision de ventes. Ce que le dépôt calcule n'est pas ce que la case demande — c'est même un autre domaine. |
| **C. Licence** | **FERMÉE** | aucune licence (= tous droits réservés), **et les données ne lui appartiennent pas** |

**Porte C, le détail qui aggrave.** Le README écrit lui-même :
« We extend our gratitude to Codebasics team for providing the data used in this project.
**The rights to the data remain with Codebasics** ». Donc non seulement le code n'a aucune
licence, mais les données sont nommément détenues par un tiers (Codebasics, éditeur de cours
payants). Les deux moitiés du dépôt sont fermées, chacune pour une raison différente.

Deux portes fermées : **aucune note n'est faite.**

## Le nom de la Veille est faux, et voici en quoi

La ligne de la Veille l'annonçait comme un candidat de schéma de marché, par son seul titre
(`SQL---Finance-and-Market-Analysis`). Le titre est celui de l'auteur, pas une erreur de la
Veille — mais il décrit un contenu qui n'existe pas : **il n'y a ni finance de marché, ni
analyse de marché**, seulement l'exercice « AtliQ Hardware » du cours Codebasics. C'est le
troisième nom de la Veille à ne pas tenir ce qu'il annonce, après `iex-cppparser` (inexistant)
et un dépôt mal décrit. **Ici le dépôt existe : c'est sa description qui ment.**

## Décision

**ÉCARTÉ**, deux portes fermées. Rien à reprendre : ni le code (sans licence), ni les données
(détenues par Codebasics), ni la méthode (un autre métier).

Une seule remarque utile, et elle ne vaut pas reprise : `get_fiscal_year` /
`get_fiscal_quarter` traitent un exercice décalé (septembre). Nous avons déjà ce problème,
mesuré et traité autrement — `fiscal_period_end` est **stocké par ligne** dans
`financial_metrics` parce que **85,4 % des émetteurs clôturent en décembre et les 14,6 %
restants s'étalent sur dix autres mois** (`CLAUDE.md`). Une fonction qui suppose un exercice
unique ferait exactement l'erreur que ce stockage évite.

## Ce que cette fiche ne prouve pas

- Le diagramme GitDiagram n'a pas été obtenu.
- Aucun `.sql` n'a été joué ; la base « database » que le README annonce **n'est pas dans le
  dépôt** (le dossier n'existe pas dans l'arbre), donc les requêtes n'ont même pas de schéma
  à interroger — constaté dans l'arbre, non vérifié par exécution.
