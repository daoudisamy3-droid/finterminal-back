# Parallèle — les lots, transcrits depuis l'artefact

Transcription du 2026-12-15 (ligne **R95**, ticket `#1096`) de l'onglet « Plan des lots »
de l'artefact [« Parallèle — projet futur FinTerminal »](https://claude.ai/artifact/JvMdW5PbKMEZmcdKnAy1GG).

**Pourquoi ce fichier existe.** Le moteur du pilote n'a pas accès aux artefacts : le ticket
`#1096` le dit, avec l'erreur obtenue (`Claude requested permissions to use
mcp__claude_ai_Claude_Docs__read, but you haven't granted it yet`). Tant que les lots ne
vivaient que dans la page, **ils n'avançaient que quand une session les portait**, et la
file s'épuisait. Ce fichier est la copie que le moteur peut lire seul.

Source de vérité : la page reste ce que Daoudi lit. **En cas de divergence, la page gagne**,
et cette copie est refaite.

## Le compte réel des lots : VINGT-SIX, pas vingt-et-un

L'en-tête de la page annonce « vingt-et-un lots, de P0 à P20 ». La table `LOTS` de son
propre code en porte **26** : P0 à P25. C'est la même famille d'erreur que celle déjà
corrigée le 11/12 (la page disait alors « treize lots »), et elle s'est reformée en quatre
jours, parce que P21 à P25 ont été ajoutés sans toucher la phrase d'en-tête.

| Phase | Lots | Nombre |
| --- | --- | ---: |
| Maintenant, en lecture seule | P0, P5, P6, P7, P8, P9, P10, P11, P13, P14, P15, P16, P17, P18, P19, P20, P21, P22, P23, P24, P25 | **21** |
| Dès la fin de l'Arborescence | P1, P2, P3, P4 | **4** |
| Bloqué (accord hors code) | P12 | **1** |
| | **total** | **26** |

## Les cinq points tranchés avant tout code

Repris tels quels de l'onglet « Plan des lots ». Les deux marqués **rouge** heurtent une
règle écrite du dépôt.

| # | Point | Le problème | Ce qui a été décidé |
| --- | --- | --- | --- |
| 1 | **ROUGE** — « meilleurs conseils » contre la règle « aucun verdict » | L'Équipe du fonds est bâtie sur une règle écrite : aucun poste ne conseille un achat ni ne passe un ordre. `TradingAgents` a été écarté pour cette raison. Un bot qui investit seul la renverse. | En fictif, l'équipe exécute seule ses propres décisions (c'est le but du test) ; en réel, la règle reste entière et Daoudi passe les ordres. À écrire dans la charte P11 avant tout code. |
| 2 | Le bilan de janvier ne prouvera rien seul | Six à huit semaines fin janvier. Le scorecard en production n'affiche rien sous **25 positions soldées** pour le taux de réussite, **17 horizons** pour l'IC, et il faut **378 séances** pour un bêta. Un +15 % sur deux mois mesure surtout le marché. | Juger sur la méthode : charte tenue, écart à ISDW, drawdown, discipline des frais. Compléter par un backtest point-in-time (S8), pas par le seul fictif. |
| 3 | **ROUGE** — Klustor et Chatty : données de l'employeur | Le CRM de l'ESN contient des AO de banques clientes, des CV et des comptes rendus d'entretien : informations confidentielles de clients et données personnelles de consultants. Les faire sortir vers un projet personnel peut constituer une faute (contrat, charte informatique, accords de confidentialité, RGPD). | **Aucun plan d'extraction n'est préparé.** Le lot P12 propose une variante bâtie sur des sources publiques, qui atteint le même but. |
| 4 | Dark pools : ce qui est gratuit ne nomme personne | Le gratuit (FINRA) donne des volumes agrégés, au mieux le jour même, et jamais qui achète. Les impressions bloc par bloc en temps réel sont payantes. | P7 sert un signal de sentiment daté et honnête, pas une liste d'acheteurs. Nommer un acheteur n'est possible que par Form 4, 13D/G et 13F. |
| 5 | C++ ou Java : pas pour un horizon de 3 à 10 ans | Ces langages gagnent des microsecondes, sans effet sur un portefeuille tenu des années, et ajouteraient un second écosystème à maintenir. | **Python reste le langage.** C# n'entre que si le moteur LEAN est retenu pour les backtests (P10, option C). |

## Ce qui est déjà en place : à ne pas refaire

Les huit lignes ont été vérifiées dans le code le 11/12/2026 par `list_tools()`, pas au grep :
**aucune n'est à corriger**.

| Idée | Ce qui existe | Où | Ce qui manque encore |
| --- | --- | --- | --- |
| Investissement fictif | Portefeuille fictif noté : chaque proposition entre au prix de la première clôture après elle, prix gelé, registre en ajout seul, scorecard | back `#177`, outils `fund_book`, `fund_proposals`, `fund_scorecard` | Un capital à gérer : trésorerie de 10 000 €, ventes, frais, change, dividendes (P10) |
| Équipe du fonds | 16 postes, organigramme, logigramme, Ishikawa, deux vetos, comité noté en production | artefact Équipe du fonds, outils `fund_committee*` | La matrice poste × outil × filtre et les fiches de caractère (P8) |
| Dark pools | Volumes hors bourse hebdomadaires FINRA (ATS) par titre, défauts de livraison, short interest | `ticker_off_exchange_volume`, `ticker_fails_to_deliver`, `ticker_short_interest` | Le volume short quotidien et un DIX recalculé (P7) |
| Initiés et gros porteurs | Form 4 avec plans 10b5-1, achats groupés d'initiés, 13F, Form 144 | back `#173`, outils `ticker_insiders`, `screener_insider_cluster_buys`, `ticker_holders` | Le bloc 13D/G est déjà une feuille : ne pas le dupliquer |
| Positionnement | Positions des spéculateurs sur futures (CFTC), primary dealers | `cftc_positioning`, `macro_primary_dealers` | Rien de neuf dans ce lot |
| Hors États-Unis | Brésil (CVM, screener), courbe des taux euro, Yahoo screener monde | `docs/cvm-bresil.md`, back `#174` | Les comptes officiels Europe, Japon, Corée et la liste charia malaisienne (P5) |
| Fraîcheur des données | Route de santé avec seuils, onze crons Railway, dette D8 ouverte | `/api/v1/health` | Un inventaire complet et des alertes (P4) |
| Front relié au back | Relevé des routes branchées au labo et des routes affichées nulle part | branche « Front » de l'Arborescence | La matrice complète et le code mort (P3) |

---

# Les lots, un par un

Chaque lot porte : pourquoi il existe, ce qui est déjà là, ses candidats avec leur statut,
son livrable et son signe de fin. Statuts de l'artefact : **vérifié** (existence et
conditions lues dans la documentation), **à vérifier**, **à mesurer**, **mesuré** (appelé
pour de vrai depuis le poste), **déjà fait**, **écarté**, **à analyser**, **bloqué**.

---

## P0 · Méthode d'évaluation des dépôts et des sources — *maintenant*

**Pourquoi** : la grille commune avant qu'un candidat entre dans l'Arborescence.

**Déjà là** : une doctrine d'analyse de dépôts existe. Gitingest installé en global a cassé
toute la suite de tests (`starlette 1.10` contre `fastapi 0.115`), d'où le `.venv` propre au
dépôt.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| GitDiagram | vérifié | Diagramme Mermaid de n'importe quel dépôt, version Markdown pour les agents, serveur MCP hébergé. |
| Gitingest | vérifié | Transforme un dépôt en texte prêt pour un LLM. À lancer par le site ou en environnement isolé, **jamais dans l'interpréteur du back**. |
| Grille sur 20 | **ÉCRITE le 13/12** | Utilité pour une case précise, maintenance, tests et CI, licence, poids des dépendances (`alphalens` refusé pour 24 paquets), provenance, doublon, coût réseau. → [`P0.md`](P0.md) |

**Livrable** : une fiche par candidat — diagramme, note, décision avec la mesure. Chaque lot
suit le cycle besoin, spécification, recette (S9).
**Fini quand** : le modèle de fiche est écrit et appliqué aux trois premiers candidats de P10.

---

## P5 · Couverture mondiale par les sources officielles — *maintenant*

**Pourquoi** : avoir hors des États-Unis le niveau de détail que la SEC donne aux États-Unis.

**Déjà là** : Brésil (CVM) en production. RIO renvoie 404 sur les comptes SEC, et le screener
ne peut filtrer que **2,07 %** des lignes hors US sur des données financières.

| Place et source | Statut | Ce qu'elle apporte |
| --- | --- | --- |
| Europe · `filings.xbrl.org` | vérifié | Rapports annuels ESEF balisés en XBRL, API JSON gratuite, aucune restriction d'usage annoncée. Couverture non exhaustive, de l'aveu du site. |
| Japon · EDINET API v2 | **en attente** (`#1093`) | Clé gratuite, usage commercial permis. XBRL, PDF et CSV ; grandes participations depuis mars 2021. **Mesuré sans clé le 14/12 : HTTP 200, 139 octets, `application/json`, et le corps dit 401 — encore un 200 qui ne prouve rien.** L'ancienne v1 répond 403 : elle est morte. L'inscription impose un CAPTCHA puis un mot de passe : elle revient à Daoudi. |
| Corée · OpenDART | vérifié | Clé gratuite, 20 000 requêtes par jour. États financiers complets, participations des dirigeants et des actionnaires. |
| Malaisie · liste charia de la Securities Commission | vérifié | Verdict officiel d'un régulateur, deux fois par an (mai et novembre). Un témoin indépendant pour l'onglet Halal, sans calcul de notre part. |
| Chine et Hong Kong · AKShare | vérifié | Bibliothèque libre sans clé qui agrège Sina et Eastmoney. **Scraping** : interfaces qui disparaissent, colonnes en chinois. En repli seulement. |
| France · AMF BDIF et `info-financiere.fr` | à vérifier | Communiqués réglementés et déclarations des dirigeants : l'équivalent du Form 4 pour les valeurs françaises. |
| Royaume-Uni · Companies House et FCA NSM | à vérifier | Comptes déposés et annonces réglementées. |
| Indonésie · liste charia de l'OJK | à vérifier | Même logique que la Malaisie. |
| Arabie saoudite · Saudi Exchange | à vérifier | Zéro ligne saoudienne filtrable aujourd'hui. |
| Inde, Taïwan, Canada, Australie | à vérifier | NSE et BSE (anti-robot fort), MOPS, SEDAR+ (pas d'API connue), annonces ASX. |

**Livrable** : pour chaque place retenue, client, cache, couverture mesurée sur nos lignes,
feuille ajoutée à l'Arborescence.
**Fini quand** : au moins l'Europe et le Japon mesurés sur les lignes détenues ou suivies.

---

## P6 · Sources de niche et veille — *maintenant*

**Pourquoi** : les informations peu connues qui arrivent tôt, avec une source primaire derrière.

**Déjà là** : recherche plein texte SEC, alertes de dépôts, 13D/G en feuille de l'Arborescence.
Les transactions des élus du Congrès sont **déjà écartées**.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Comptes X (Twitter) | à vérifier | La lecture automatisée passe par une API payante (à confirmer). Proposition : une liste suivie à la main, et rien n'entre dans le terminal sans le dépôt officiel qui le prouve. |
| Quiver Quantitative | à vérifier | Données alternatives ; ampleur de l'offre gratuite à mesurer. |
| OpenInsider | à vérifier | Probable doublon de nos routes d'initiés. |

**Livrable** : une liste de sources retenues, chacune reliée à une source primaire.
**Fini quand** : chaque source retenue a une mesure d'apport par rapport à l'existant.

---

## P7 · Dark pools et flux institutionnels récents — *maintenant*

**Pourquoi** : le maximum gratuit sur l'activité hors bourse, daté au jour près quand c'est possible.

**Déjà là** : volume ATS hebdomadaire par titre, défauts de livraison, short interest, Form 4
à deux jours ouvrés.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| FINRA Reg SHO, volume short quotidien | **MESURÉ le 11/12** | Volumes de ventes à découvert hors bourse par titre, publiés le jour même avant 18 h (New York). **12 326 lignes pour la séance du 09/12, 545 161 octets, aucune clé**, archive quotidienne jusqu'à juillet-août 2018 (403 au 02/07/2018, 200 au 01/08). **Les volumes sont servis fractionnaires** (`306513.965665`) : rien ne les arrondit faute d'en avoir mesuré la cause. Seul flux hors bourse du terminal qui ne soit pas en retard d'une semaine ou d'un mois. Devenu feuille, dans Smart Money. Attention : le « short » d'un teneur de marché n'est pas un pari baissier. |
| DIX recalculé | à mesurer | SqueezeMetrics vend son indice ~720 $/mois. Méthode publiée, recalculable depuis les fichiers FINRA. Le dépôt `jensolson/Dark-Pool-Buying` a été **écarté** (aucune licence, et ce n'est pas le même indice : 3,87 points d'écart, corrélation 0,59). |
| Un flux en temps réel | à mesurer | Demande explicite du 10/12. Piste : les transactions hors bourse apparaissent en direct dans le flux consolidé américain avec un code de place propre (TRF). Chercher une source gratuite ou peu chère, même différée de 15 minutes. Si rien de gratuit n'existe, **chiffrer l'abonnement le moins cher et le présenter comme décision, jamais l'installer seul**. |
| Impressions bloc par bloc en temps réel | écarté | Payantes uniquement (Unusual Whales, Cheddar Flow et équivalents). |
| Superinvestisseurs (13F, Dataroma) | à vérifier | 45 jours de retard après le trimestre ; Dataroma est du scraping. |

**Livrable** : un indicateur quotidien de sentiment hors bourse par titre et pour l'indice,
avec son retard affiché.
**Fini quand** : mesure sur 20 séances — retard réel, couverture de nos lignes, corrélation
éventuelle avec le cours, publiée telle quelle.

---

## P8 · Audit et caractère de l'équipe virtuelle — *maintenant*

**Pourquoi** : savoir qui lit quoi, avec quels filtres, et donner à chaque poste une vraie
personnalité de travail.

**Déjà là** : 16 postes, circuit du samedi, vetos, comité en production, plus d'une centaine
d'outils MCP.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Matrice poste × outil × filtre | à analyser | Pour chaque poste : outils lus, paramètres de filtre, cadence. Repère les outils que personne ne lit et les postes sans outil. |
| Fiches de caractère | à analyser | Biais assumé, question qu'il pose toujours, ce qu'il n'a pas le droit de dire, écrits comme consigne système versionnée. |
| `virattt/ai-hedge-fund` | vérifié | Agents modelés sur des investisseurs célèbres, en refonte vers un fonds persistant avec mandats et paper trading. **À reprendre pour la structure des personas, pas pour ses verdicts ni sa source de données payante.** |
| FinRobot (AI4Finance) | à vérifier | Cadre d'agents financiers à passer en P0. |
| Recueil métiers IT Quant et Quant Pricer | à analyser | **Retenu** : explication quotidienne du P&L, validation des modèles par un poste distinct, enquête sur les écarts entre sources, hypothèses du DCF calibrées et datées, backtesting de la charte. **Écarté** : pricing d'exotiques, Monte Carlo, grilles de calcul, C++ basse latence. Reste à recueillir : middle office, back office, risque, support. |

**Livrable** : la matrice, seize fiches (plus le validateur de modèles proposé), et les manques
transformés en feuilles. Matière : R1, R2, R4, R9 ; spécifications S5, S6 et **S13
(prioritaire avant le compte fictif)**.
**Fini quand** : aucun outil orphelin sans justification écrite.

---

## P9 · Espace de travail de l'équipe — *maintenant*

**Pourquoi** : une vraie zone de travail — documents, modèles, écrans d'analyse.

**Question ouverte à Daoudi** : entends-tu par « suite Office » des documents que les agents
écrivent (notes, modèles, présentations) ou des outils financiers complets à reprendre ?

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Fincept Terminal | à vérifier | Terminal open source façon Bloomberg, à passer en P0 pour y piocher des écrans. |
| Grist | à vérifier | Tableur open source à formules Python, auto-hébergeable, pour les modèles du quant. |
| marimo ou Jupyter | à vérifier | Carnets de recherche du quant. |
| Ghostfolio | à vérifier | Suivi de portefeuille open source, comme point de comparaison. |
| OpenBB | écarté | Déjà écarté en bloc par l'Arborescence ; on n'en reprend que des URL. |

**Livrable** : un choix argumenté et une maquette de l'espace.
**Fini quand** : la réponse de Daoudi à la question ci-dessus, puis la décision.

---

## P10 · Simulation continue à 10 000 € — *maintenant*

> **Capital tranché par Daoudi le 2026-12-15 (ticket `#1160`) : 10 000 €**, celui de la décision
> `#714` appliquée par `app/services/fund_limits.py`. Le « 100 000 € » de l'artefact d'origine est
> corrigé ici ; seul le solde par défaut d'Alpaca (100 000 $, option B) reste, parce que c'est le
> chiffre d'un tiers.

**Pourquoi** : faire tourner l'équipe sur un vrai compte fictif et la juger sur la durée.

**Déjà là** : le portefeuille fictif noté note des propositions, pas un capital. Les routes de
taille de position et de fiche d'ordre existent.

| Option | Statut | Ce qu'elle apporte |
| --- | --- | --- |
| **A. Registre maison étendu** (recommandé) | à analyser | Compte fictif à 10 000 €, trésorerie, positions, frais XTB observés, change EUR/USD, dividendes. Mêmes données que le terminal, toutes places couvertes. |
| B. Alpaca paper trading, second témoin | vérifié | Gratuit, ouvert à tous les pays, solde de 100 000 $ par défaut, même API que le réel. **Limites : données temps réel IEX seulement, dividendes non simulés, actions US uniquement — AIXA.DE et RIO.L hors champ.** |
| C. LEAN (QuantConnect) | vérifié | Moteur open source en C#, stratégies en Python ou C#, pour backtester la charte avant de la laisser tourner. C'est la seule porte d'entrée de C# dans le projet (arbitrage 5). |

**Livrable** : une courbe de valeur quotidienne du compte fictif, servie par une route et un
outil MCP, chaque mouvement relié à sa proposition. Chaîne complète en R3, contrôles en R7,
gestion d'actifs en R10, spécifications S1 à S4, S10, S11 et S15.
**Fini quand** : le compte tourne sans intervention pendant vingt séances et se réconcilie au
centime.

---

## P11 · Charte d'investissement — *maintenant*

**Pourquoi** : la stratégie écrite que l'équipe applique — sur quoi, quand, combien, dans quel secteur.

> **Un des sept cas qui demandent un « go » de Daoudi** : les règles de la charte sont à lui.

**Déjà là** : limites de risque chiffrées et veto conformité dans l'Équipe du fonds ; frais
≤ 1 % de l'ordre ; univers halal vérifié Musaffa ; exclusions éthiques.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Contenu à écrire | à analyser | Univers, horizon de 3 à 10 ans, nombre de lignes, poids maximal par ligne, secteur et pays, poche de liquidités, règles d'entrée, de renforcement et de sortie, rythme de rééquilibrage. |
| Partage des rôles | à analyser | Ce que l'équipe décide seule en fictif, ce qui revient à Daoudi en réel (**premier point à trancher**, arbitrage 1). |
| Backtest point-in-time | à mesurer | Tester la charte sur l'historique sans biais du survivant. Spécification **S8**. |

**Livrable** : une charte versionnée dont chaque règle est vérifiable par un test.
Spécifications **S7** et **S8**.
**Fini quand** : la charte est validée par Daoudi et chaque règle a son test.

---

## P13 · Veille : dépôts, vidéos et skills à évaluer — *maintenant*

**Pourquoi** : centraliser tout ce que Daoudi repère (reels, messages privés, skills) pour que
Claude Code le trie.

**Déjà là** : onglet Veille créé le 03/12/2026 — boîte de dépôt et catalogue des skills
financiers d'Anthropic. Liens et protocole : [`veille.md`](veille.md).

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Boîte de dépôt | à analyser | 116 liens (99 Instagram, 17 YouTube), chacun à passer à claude-watch puis à la grille P0. **Mesuré le 15/12 : 9 liens sur 116 sont dans la bibliothèque claude-watch, pas 36.** |
| Skills Anthropic Financial Services | **MESURÉ le 12/12, RETENU** | Apache-2.0, dernier envoi le 30/11/2026, 41 799 étoiles, 936 Ko, 361 fichiers. Le README annonce 41 skills ; le dépôt porte **112 fichiers `SKILL.md` pour 64 noms distincts** sur 18 plugins (les skills des agents sont des copies : `xlsx-author` en neuf exemplaires, `audit-xls` en sept). Connecteurs payants isolés : un seul plugin en déclare douze, deux les déclarent vides exprès, et **`equity-research` n'a aucun manifeste**. Note P0 : **16/20**. → [`veille/anthropic-financial-services.md`](veille/anthropic-financial-services.md) |
| Note du matin, faits seuls | **SERVIE le 12/12** | Route `/api/v1/morning-note`, six blocs de panneaux déjà servis, **colonne d'opinion retirée**. La Phase 0 a démonté la promesse de départ : prochaine publication de résultats de la watchlist **à 46 jours**, **zéro note de courtier sur MPWR en un mois pour 253 connues depuis 2012**, **zéro publication macro sur deux jours**. Ce n'est donc pas un fil d'actualités mais le **relevé de la dernière séance complète**. Apport propre : **un bloc vide dit sa cause** (`nothing_in_window` ≠ `source_unavailable`). PR `#1023`, écran `front#269`. |
| Skills communautaires | à vérifier | `tradermonty/claude-trading-skills`, `himself65/finance-skills`, `quant-sentiment-ai/claude-equity-research`, `fibtecltd/pyvar`. |

**Livrable** : chaque entrée de l'onglet Veille reçoit une décision — retenu, s'inspirer,
écarté — avec la mesure et la licence.
**Fini quand** : la boîte de dépôt est vide de toute entrée « à analyser ».

---

## P14 · Profondeur et interactivité des pages Marchés et Macro — *maintenant*

**Pourquoi** : chaque tuile et chaque badge (secteur, indice, devise, matière première, taux,
taux réel, écart de crédit, enquête SLOOS) s'ouvre en grand sur une vue détaillée, avec des
décennies d'historique.

**Déjà là** : pages Marchés en production (tuiles par secteur, indice, devise et matière
première, période semaine/mois/année, courbe approchée) ; cadre de panneau avec vue agrandie
au labo ; page Macro avec badges de taux, taux réels et crédit. Outils déjà servis :
`markets_sector_performance`, `markets_sector_fundamentals`, `markets_industry`,
`markets_valuation_history`, `markets_commodities`, `cftc_positioning`,
`energy_petroleum_status`, `macro_us_series`, `macro_us_curve`, `macro_eu_curve`,
`macro_regime_stress`.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Vue détaillée au clic | à analyser | Historique maximal, échelle logarithmique, comparaison, drawdowns, rendements glissants, saisonnalité, statistiques, contexte. Spécification **S18**. |
| Historiques longs gratuits | à mesurer | **Banque mondiale RETENUE le 11/12** : classeur de 778 415 octets lu, feuille « Monthly Prices », **798 périodes × 89 séries depuis 1960M01** (pétrole brut à 1,63 $/bbl), unités déclarées par colonne et jamais supposées, absences marquées et jamais nulles → feuille. Shiller répond (1 623 552 octets), déjà une feuille. Kenneth French répond (178 487 octets), tranché le 18/11 : **aucune condition d'utilisation publiée, seulement un copyright**. **Restent non mesurés : les ETF sectoriels SPDR et les portefeuilles sectoriels de French.** |
| Correctif du bandeau de la fiche action | **DÉJÀ LIVRÉ** | `front#257`, fusionnée le 09/12 à 02:18 UTC : la règle « collé en haut » retirée des trois en-têtes du composant, donc **toutes les fiches et tous les onglets d'un coup**, avec un test de non-régression. La ligne de suivi l'ignorait — réciproque exacte du défaut déjà payé dans l'autre sens. |
| Agenda visuel | à analyser | Tous les calendriers affichés comme un vrai agenda en couleurs. Spécification **S19**. |
| Stockage chez nous | à analyser | Historiques téléchargés une fois, stockés, mis à jour par cron, servis en mensuel ou hebdomadaire sur les longues périodes pour tenir sous le plafond de 200 Ko. |

**Livrable** : une vue détaillée par famille (secteur, matière première, indice, devise, taux,
taux réel, crédit, autres séries macro), servie par des routes et des outils MCP.
**Fini quand** : chaque tuile et chaque badge ouvre sa vue détaillée, et chaque série affiche
sa date de début, sa source et sa fréquence.

---

## P15 · Univers multi-actifs : comprendre tout le marché — *maintenant*

**Pourquoi** : obligations, ETF de tous types, fonds, monétaire, dérivés, devises, matières
premières — lire tout l'écosystème **sans y investir**.

**Déjà là** : le terminal est centré sur les actions. Existent déjà : courbes des taux US et
zone euro, écarts de crédit agrégés, composition partielle d'ISDW, frais des ETF halal,
présence dans les fonds islamiques (N-PORT), VIX, volatilité implicite par titre, CFTC,
matières premières en futures.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Sélecteur de classe d'actifs | à analyser | L'onglet Actions devient un menu : Actions, ETF et fonds, Obligations, Taux, Devises, Matières premières, Dérivés, Monétaire. Même recherche, même fiche, même screener par classe. |
| Règle « observer, pas investir » | à analyser | Tout produit non halal porte le badge « observation seulement » ; il n'entre jamais dans une proposition du comité ; le veto de conformité est inchangé. **Inventaire fait le 13/12 sur huit classes, mais la règle n'est PAS contrôlée par un test** (`#1091`). |
| Inventaire de ce qui manque | à analyser | Liste détaillée en **R12**, classe par classe, avec les sources gratuites candidates. |
| Refonte de la page Actions | à vérifier | **À préciser avec Daoudi : ce qui ne lui plaît pas dans la page actuelle.** |

**Livrable** : une architecture multi-actifs (référentiel commun, une fiche, un screener et des
outils MCP par classe), puis les classes livrées une à une.
**Fini quand** : chaque classe a sa fiche, sa vue de marché et son outil MCP, avec sa source et
sa profondeur mesurées.

---

## P16 · Revue d'architecture et infrastructure de déploiement — *maintenant*

**Pourquoi** : revoir l'architecture puis bâtir une infrastructure solide avant tout nouveau
déploiement.

> **Un des sept cas qui demandent un « go »** : changer d'hébergeur, toucher au déploiement ou
> aux sauvegardes de production.

**Déjà là** : back FastAPI et front React sur Railway (europe-west4), onze crons Railway, base
de données, serveur MCP, CI GitHub. Dettes connues : **D8** (un redéploiement fait manquer un
passage de cron), accès par clé partagée, aucune procédure de retour arrière écrite,
restauration de la base jamais testée.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Revue d'architecture | **FAITE** (R73, `#1036`) | À partir de l'inventaire P17 : **0 service sur 180 n'appelle une route, 0 cycle au chargement**, tenu par un test. Suites : `#1050` (sept entrées de routage sans lecteur retirées) et `#1055` (une route qui recopiait cinq familles sans contrôle de division, sans aucun appelant, supprimée). |
| Environnements | à analyser | Développement, préproduction et production séparés ; la préproduction reçoit chaque branche (base de test, **jamais la base réelle**). |
| Livraison continue et retour arrière | à analyser | GitHub Actions, procédure de retour arrière écrite **et testée**, déploiements hors des fenêtres des crons (D8). |
| Infrastructure décrite en code | à vérifier | OpenTofu ou Terraform si la plateforme le permet ; sinon un fichier de configuration versionné par service. |
| Sauvegardes et restauration | à vérifier | Sauvegarde quotidienne hors plateforme, restauration testée chaque mois sur la préproduction (pgBackRest, WAL-G). |
| Observabilité | à vérifier | Uptime Kuma (disponibilité), Healthchecks auto-hébergé (crons), GlitchTip (erreurs, alternative libre à Sentry), Grafana/Prometheus/Loki — **attention, Grafana et Loki sont sous AGPL**. |
| Secrets | à vérifier | Clés hors du code, rotation, inventaire par source (SOPS ou gestionnaire de la plateforme). |
| Plateformes libres si sortie de Railway | à vérifier | Coolify, Dokploy, CapRover, Kamal. **Le logiciel est gratuit, le serveur ne l'est pas** : comparer au coût actuel de Railway. |

**Livrable** : une architecture cible écrite, une infrastructure reproductible avec
préproduction, retour arrière, sauvegardes testées et surveillance.
**Fini quand** : un déploiement raté se défait en moins de 10 minutes, une restauration a
réussi sur la préproduction, et chaque cron est surveillé.

---

## P17 · Documenter tout ce qui a été fait — *maintenant*

**Pourquoi** : un état des lieux complet et à jour du terminal avant de toucher à l'infrastructure.

**Déjà là** : la matière existe mais elle est dispersée — Arborescence, Équipe du fonds, Pile
front, `docs/` et `docs/phase0/`, documentation automatique de FastAPI, journaux des PR.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Inventaire généré depuis le code | **FAIT** (R67, `#1026`) | **157 routes, 136 outils MCP, 178 modules, 20 travaux planifiés, 43 tables.** Généré par script, rejoué par un test à chaque PR : il ne peut plus se périmer en silence. |
| Décisions d'architecture | **FAIT** (R68, R74, R75) | `#1027` a mesuré que **103 modules sur 202 n'avaient pas de fiche** (93 avec un relevé de mesure, **10 sans rien d'écrit**). `#1038` a documenté les 10, `#1054` a écrit **quinze familles** de fiches : **0 module sans fiche**. |
| Schémas | à analyser | Vue d'ensemble en trois niveaux (contexte, conteneurs, composants) en Mermaid, plus le GitDiagram de chaque dépôt. |
| Site de documentation | à vérifier | MkDocs Material ou Docusaurus (libres), construit depuis `docs/`, consultable en privé ; l'API reste documentée par FastAPI. |

**Livrable** : un dossier `docs/` structuré et un site privé, régénérés à chaque fusion.
**Fini quand** : chaque route, outil, page, cron, table et source apparaît dans l'inventaire, et
un script échoue en CI si l'un d'eux manque.

---

## P18 · Données mondiales déjà analysées, sur des décennies — *maintenant*

**Pourquoi** : ne pas tout recalculer seuls — reprendre des bases gratuites où des chercheurs
ont déjà analysé les marchés du monde entier.

**Déjà là** : séries par titre, Brésil, courbe euro, portefeuilles de Kenneth French prévus
(S18). **Aucune base mondiale de facteurs ni d'anomalies n'est branchée.**

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Global Factor Data (Jensen, Kelly, Pedersen) | **MESURÉ le 11/12, RETENU SOUS CONDITION** | Facteurs pour des dizaines de pays, plus de 150 facteurs. **La licence EST la condition : CC BY-NC 4.0** — attribution obligatoire, **usage non commercial seulement** (le code est en MIT). Tenue tant que le terminal ne vend rien ; le jour où il devient rentable, **ces séries doivent en sortir** plutôt qu'être renégociées après coup. Devenue feuille, sa condition servie avec la donnée. Pays, profondeur et cadence restent à mesurer fichier par fichier. |
| Open Source Asset Pricing (Chen, Zimmermann) | **MESURÉ le 11/12, RETENU (données seules)** | Plus de 200 signaux étudiés. Données libres sur Hugging Face, **sans compte**, en parquet ; dépôt vivant (dernier envoi le 27/10/2026, 1 107 étoiles). **Le dépôt est sous GPL-2.0 : on prend les données, jamais le code** — en reprendre obligerait à publier le terminal sous la même licence. Ce n'est **pas** de l'AGPL : le servir en ligne ne déclenche rien tant qu'on n'incorpore pas leur code. Profondeur et pays restent à mesurer fichier par fichier : **la page les annonce, et une annonce n'est pas une mesure.** |
| Bibliothèque de Kenneth French | **TRANCHÉ, NE PAS ROUVRIR** | L'archive répond (178 487 octets au 11/12). Tranchée le 18/11 : **aucune condition d'utilisation publiée, seulement un copyright**. La table a été transcrite avec sa source et ce copyright cités, **jamais présentés comme une licence**. |
| Données d'Aswath Damodaran | **MESURÉ le 11/12, RETENU · arbitré le 14/12** | Quatre classeurs appelés, quatre fois 200 — coût du capital par secteur (77 312 o), primes par pays (379 527 o), prime implicite historique (113 152 o), marges par secteur (78 336 o). **Témoin indépendant** de la prime de risque, arbitré et daté. **Arbitrage du 14/12 : recopier.** Le site **ne publie ni conditions ni mention de copyright**, donc on n'en cite pas un qui n'existe pas : chaque série sert l'auteur, NYU Stern, le fichier, son URL et sa date, et n'est **jamais** présentée comme licenciée. Deux sorties écrites d'avance : des conditions publiées un jour s'appliquent, et un terminal devenu commercial fait sortir ces séries. **Ce que ça débloque** : la prime de risque, que le dépôt refuse aujourd'hui de poser parce qu'elle serait une hypothèse, devient une **mesure citée** (S7). Mise à jour annuelle : un cron annuel suffit. |
| Facteurs AQR | **ÉCARTÉS** (R70) | Leurs conditions **interdisent de copier et de publier sans accord écrit**. Rien n'est entré dans le code. |
| Historiques quotidiens mondiaux en masse (Stooq) | **ÉCARTÉE le 11/12 — le piège de méthode du chantier** | L'URL de CSV répond **HTTP 200**, mais sert une **page de vérification anti-robot** : 796 octets de HTML, une preuve de travail en JavaScript rejouée vers un point de vérification, un marqueur « ne pas indexer ». Deux raisons d'écarter, **dans cet ordre** : on ne contourne pas une détection de robot, et un HTML de 796 octets sur une URL qui promet un CSV n'est pas une donnée. D'où la règle du dossier : **chaque mesure porte ses octets et son type de contenu, jamais son seul code de retour.** |

**Livrable** : une couche « recherche académique » — facteurs et signaux par pays, servis à côté
des données par titre, chacun avec sa source et sa date.
**Fini quand** : pour chaque base retenue — pays couverts, date de début, fréquence, licence et
rythme de mise à jour mesurés.

---

## P19 · Événements et études : relier le passé au présent — *maintenant*

**Pourquoi** : savoir ce qui se passe dans le monde, en direct et sur des décennies, et mesurer
comment les marchés ont réagi à des événements comparables.

**Déjà là** : actualités par titre (Finnhub, US), dépôts SEC, documents du FOMC, agenda macro,
récessions NBER, valeurs d'époque ALFRED prévues.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| GDELT | **MESURÉ le 11/12, SCINDÉ EN DEUX** | **L'API documentaire est retenue** : elle répond 200 avec son **budget propre d'une requête toutes les 5 secondes**, limite annoncée par la réponse 429 elle-même, donc un limiteur à elle comme pour chaque fournisseur (**un 429 est un budget dépassé, pas une panne**). **Le jeu brut est écarté sur mesure** : 96 fichiers par jour, dont le seul graphe de connaissance pèse 5 612 909 octets par quart d'heure, soit **~538 Mo par jour** — le terminal a déjà refusé des volumes plus petits. **Attention, mesure contraire du 13/12 : 17 requêtes ratées sur 22 à 6 s d'écart**, ce qui a fait clore un lot sans code. Les deux mesures doivent être réconciliées avant toute reprise. |
| Incertitude de politique économique (Baker, Bloom, Davis) | **MESURÉ le 11/12, RETENU** | Se lit **sans clé FRED**, par l'export CSV public : 267 373 octets, **15 319 observations quotidiennes du 01/01/1985 au 09/12/2026**, soit près de 42 ans, la dernière datée de la veille. Indice sans dimension, aucune conversion. Devenu feuille, dans Stress financier. |
| Risque géopolitique (Caldara, Iacoviello) | **MESURÉ, RETENU** (R69, `#1028`) | Licence **Creative Commons BY**, et les six critères posés **avant** la lecture sont tenus. |
| Études d'événements | à analyser | Méthode publique : rendement anormal d'un titre, d'un secteur ou d'un indice autour d'une date d'événement, comparé aux événements passés du même type. **Calcul maison sur nos séries.** |
| Bibliothèque d'événements datés | à analyser | Table maison des événements marquants (crises, décisions de banques centrales, chocs pétroliers, guerres, pandémies) avec date, type et sources, pour retrouver « la dernière fois que c'est arrivé ». |
| Études et rapports | à vérifier | Documents gratuits des banques centrales, du FMI, de la BRI et de l'OCDE : recherche et résumé sourcé (piste de bibliothèque documentaire en R10). |

**Livrable** : pour tout événement du jour — sa catégorie, les événements passés comparables et
la réaction mesurée des marchés à l'époque, **sans prévision**.
**Fini quand** : une étude d'événement rejouable sur au moins cinq types d'événements, avec ses
sources.

---

## P20 · Faire vivre l'équipe du fonds — *maintenant*

**Pourquoi** : que les seize postes travaillent seuls selon leurs cadences, sans attendre qu'on
les lance à la main.

> **Un des sept cas qui demandent un « go »** : la mise en route automatique de l'équipe,
> **étapes 2 et 3**. L'étape 1 (lecture seule) ne demande rien.

**Déjà là** : l'équipe est conçue avec ses cadences (bilan des sources, note du matin du mardi
au vendredi à 8 h, comité du samedi, lettre mensuelle). Les outils MCP, le comité noté et le
portefeuille fictif sont en production. **Personne ne déclenche encore ces routines
automatiquement.**

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Préalables | à analyser | Charte **P11**, garde-fous et jeux d'évaluation **S13**, compte fictif **P10**, préproduction **P16**. **Sans eux, une équipe automatique produit vite et faux.** |
| Moteur d'exécution | à vérifier | Claude Code non interactif lancé par une tâche planifiée, ou un agent bâti avec le SDK d'agents lancé par un cron : comparer coût, limites d'usage et fiabilité. À vérifier : ce que couvre l'abonnement pour une exécution automatique sur serveur, contre une facturation à l'usage de l'API. |
| Mise en route par étapes | à analyser | **Étape 1** : routines en lecture seule (bilan des sources, note du matin) envoyées chaque jour. **Étape 2** : comité du samedi avec propositions inscrites au compte fictif. **Étape 3** : boucle complète avec contrôles, évaluation et lettre mensuelle. |
| Livraison des rapports | à vérifier | Canal à choisir : page privée, courriel ou notification ; chaque rapport porte ses sources et son statut de contrôle. |
| Coût | à analyser | Mesurer le coût en jetons de chaque routine **avant** d'en ajouter une ; plafond mensuel écrit dans la charte. |

**Livrable** : une équipe qui tourne seule selon ses cadences, dont chaque sortie est contrôlée,
évaluée et tracée.
**Fini quand** : vingt jours ouvrés de notes du matin sans intervention, chacune avec ses
contrôles passés et son coût mesuré.

---

## P21 · Carnet d'ordres, au plus près du temps réel — *maintenant*

**Pourquoi** : voir les ordres d'achat et de vente en attente sur un titre, en temps réel si
c'est gratuit, sinon au plus récent possible. **Demande du 13/12/2026.**

**Déjà là** : cours, intraday horaire, volume hors bourse hebdomadaire, volume short quotidien.
**Aucune profondeur de carnet.**

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Constat de départ | vérifié | Un carnet complet en temps réel sur les actions est **payant partout** (droits des bourses). Le gratuit est partiel : une seule bourse, ou le meilleur prix seulement, ou avec un jour de retard. Pour un horizon de 3 à 10 ans, c'est **un outil de compréhension du marché, pas d'aide à la décision**. |
| IEX, profondeur complète à J+1, gratuit | vérifié | La bourse IEX publie gratuitement chaque jour la profondeur complète de son carnet (flux DEEP) et le meilleur prix (TOPS), téléchargeables le lendemain, sur **douze mois glissants**. Limites : une seule bourse, une petite part du volume américain, fichiers de **plusieurs gigaoctets**. Lecteurs libres à passer en P0 : `iex_parser` (Python), `iex-cppparser`, `go-iex`, `iextrading4j-hist` (Apache 2.0). **Piste prioritaire.** |
| Meilleur prix en temps réel, gratuit | à vérifier | Compte gratuit Alpaca (données temps réel de la bourse IEX) : meilleure offre et meilleure demande en direct, **sans profondeur**. |
| Profondeur sur toutes les bourses | écarté | Payante : Databento (**125 $ de crédits gratuits mais carte bancaire exigée**), fournisseurs de flux consolidés. À arbitrer par Daoudi, **jamais installé seul**. |
| Prototype technique gratuit en direct | à vérifier | Les bourses de crypto diffusent gratuitement leur carnet complet en temps réel ; le dépôt `charlescol/real-time-market-data-system` (GH-1) montre comment le reconstruire. **Utile seulement pour construire et tester l'écran, pas comme donnée d'investissement** (statut charia à arbitrer, P15). |
| Écran | à analyser | Carnet en échelle (prix, quantités à l'achat et à la vente), écart entre meilleure offre et meilleure demande, déséquilibre achat/vente, rejeu d'une journée passée minute par minute ; **date et source toujours affichées** (« IEX seulement, J+1 »). |

**Livrable** : un écran de carnet dans la fiche titre, alimenté par la source gratuite la plus
récente, avec sa limite écrite.
**Fini quand** : le carnet d'une séance passée se rejoue pour un titre détenu, et l'écran dit
clairement quelle bourse et quel retard il montre.

---

## P22 · Matières premières : bibliothèque de données et de graphiques — *maintenant*

**Pourquoi** : blinder la partie ressources (riz, blé, or, pétrole…) avec les meilleures sources
historiques, techniques et scientifiques, pour comprendre ce qui se passe aujourd'hui.

**Déjà là** : prix mensuels de la Banque mondiale (`commodities_pink_sheet`), futures via
yfinance, positions CFTC, stocks de pétrole et de gaz (EIA), risque géopolitique. Prévu : vue
détaillée par matière première (S18). **Manquent : l'offre et la demande physiques (stocks,
récoltes, échanges), le très long terme et le climat.**

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Badges classés par famille | à analyser | Énergie, métaux précieux, métaux industriels, céréales, cultures tropicales, huiles végétales, élevage, engrais, indices globaux, climat et fret. Détail en **S20**. |
| Offre et demande agricoles | à mesurer | **USDA** : bilans mondiaux mensuels WASDE et base PSD (production, consommation, stocks et échanges par pays sur plusieurs décennies) ; **FAO** : indice des prix alimentaires et FAOSTAT ; **AMIS (G20)** : bulletin mensuel des marchés céréaliers. |
| Très long terme, sources scientifiques | à mesurer | Base de **David Jacks** (prix réels d'une quarantaine de matières premières depuis 1850), indice de **Grilli et Yang** (depuis 1900), données millénaires de la **Banque d'Angleterre**, séries de **MeasuringWorth** pour l'or. |
| Métaux et mines | à vérifier | **USGS** : production, réserves et usages par métal et par pays, chaque année ; réserves d'or des banques centrales (FMI). |
| Climat | à vérifier | **Indice El Niño de la NOAA** (mensuel depuis 1950), déterminant pour le riz, le blé, le café et le cacao ; sécheresse. |

**Livrable** : une bibliothèque de graphiques par matière première, accessible par badge, avec
la source, la date de début et la fréquence de chaque série.
**Fini quand** : chaque badge affiche sa liste complète de graphiques, et chaque graphique porte
sa source, sa profondeur mesurée et sa dernière mise à jour.

---

## P23 · Bibliothèque d'analyse fondamentale et des récurrences du marché — *maintenant*

**Pourquoi** : un recueil de méthodes éprouvées, **chacune mesurée sur nos données**, que
l'équipe applique selon l'état du marché pour argumenter ses propositions.

**Déjà là** : les calculs existent en partie — DCF, DCF inversé, Piotroski, Altman, Beneish,
onglet Qualité, valorisation relative, régimes macro, comité noté. Les sources de formation de
l'Arborescence et les lots P18 et P19 aussi. **Ce qui manque : un recueil qui dit, pour chaque
méthode, quand elle a marché, avec quelle preuve, et comment l'équipe s'en sert.**

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Fiches de méthode | à analyser | Une fiche par méthode ou récurrence, au format **S21** : idée, preuve publiée, mesure sur nos données, état du marché où elle a fonctionné, poste qui l'utilise, limites. |
| Bibliothèques libres à passer en P0 | à vérifier | `JerBouma/FinanceToolkit` (ratios et modèles fondamentaux transparents) ; signaux et données d'Open Source Asset Pricing et de Global Factor Data (déjà en P18) ; skills `equity-research` d'Anthropic (P13) pour la méthode. |
| Cours gratuits | à vérifier | Cours en ligne d'Aswath Damodaran (valorisation, NYU, gratuits) ; notes AnalystPrep déjà citées ; MIT OpenCourseWare. |
| Encyclopédies de stratégies | à vérifier | **Quantpedia : partie gratuite seulement** (résumés et liens vers les études) ; articles libres de SSRN. **S'inspirer, jamais recopier.** |
| Garde-fou scientifique | vérifié | Les récurrences publiées **s'affaiblissent nettement après leur publication** (McLean et Pontiff, 2016) : chaque méthode est rejouée **hors échantillon** sur nos données avant d'entrer dans la bibliothèque, et validée par le validateur de modèles (S5). |

**Livrable** : une bibliothèque consultable dans le terminal et par MCP ; chaque proposition du
comité cite les fiches de méthode sur lesquelles elle s'appuie.
**Fini quand** : au moins dix fiches validées, chacune avec sa mesure hors échantillon, et le
comité les cite dans ses propositions.

---

## P24 · Atlas des pays — *maintenant*

**Pourquoi** : recenser et stocker tous les faits sociaux, démographiques et économiques de
chaque pays du monde, depuis le plus loin possible, dans un nouvel onglet Pays. Les budgets,
dettes et patrimoines des États sont le lot **P25**.

**Déjà là** : la page Macro couvre surtout les États-Unis et la zone euro (FRED, BCE), plus
quelques séries de l'OCDE et le risque géopolitique. **Aucune fiche par pays, aucune donnée
sociale ou démographique.**

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Point d'entrée unique : **DBnomics** | à mesurer | Agrégateur libre et gratuit qui republie dans un format commun les séries de dizaines de producteurs (FMI, OCDE, Eurostat, BCE, Banque mondiale, instituts nationaux). **À mesurer en premier : il peut éviter d'écrire un client par source.** |
| Banque mondiale, indicateurs du développement | à mesurer | API gratuite **sans clé** : plus d'un millier d'indicateurs pour plus de 200 pays, la plupart depuis 1960. Bibliothèque Python `wbgapi`. |
| Our World in Data | à mesurer | Données triées et documentées (démographie, santé, éducation, énergie, inégalités), publiées en **CC BY** avec leurs sources. |
| Très long terme | à vérifier | Projet **Maddison** (PIB par habitant sur plusieurs siècles), **Penn World Table** (depuis 1950), **Perspectives de la population mondiale de l'ONU** (depuis 1950, avec projections), **V-Dem** (institutions et démocratie depuis le XIXe siècle). |
| Producteurs officiels | à vérifier | FMI, OCDE et Eurostat (API SDMX gratuites), OIT, OMS, UNESCO, instituts nationaux (INSEE, ISTAT, INE). Bibliothèques Python `sdmx1` et client DBnomics. |
| Fiabilité affichée | à analyser | Certaines statistiques nationales sont incomplètes, révisées ou contestées (publication restreinte de certaines séries russes depuis 2022) : **chaque valeur garde sa source, sa date de publication et une mention quand plusieurs sources divergent.** |

**Livrable** : un onglet Pays — une fiche par pays, un comparateur, une carte du monde par
indicateur, un outil MCP par fiche, toutes les séries stockées chez nous. Spécification **S22**.
**Fini quand** : fiche complète pour au moins les 40 plus grandes économies, chaque indicateur
avec sa source, sa date de début réelle et sa fréquence.

---

## P25 · Budgets, dettes et patrimoine des États — *maintenant*

**Pourquoi** : pour chaque pays — budget de l'État sur le plus long historique possible, dette
en détail, réserves (or, devises) et ressources (pétrole, gaz, minerais, eau, terres), mis à
jour automatiquement comme l'Atlas.

**Déjà là** : rien. P24 prévoit une section finances publiques sommaire ; **P25 en fait un écran
complet**, rangé en sous-onglet « État » de la fiche pays pour réutiliser ses identifiants et
son stockage.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Budgets et comptes publics | à mesurer | **FMI** : perspectives mondiales (recettes, dépenses, solde, dette brute et nette depuis 1980, deux fois par an) et statistiques de finances publiques ; **Eurostat et OCDE** : dépenses par fonction ; **Trésor américain** (Fiscal Data, quotidien et mensuel) ; données budgétaires nationales (`data.gouv.fr`). |
| Dette sur très long terme | à mesurer | Base historique de la dette publique du FMI et base « Public Finances in Modern History » (souvent depuis le XIXe siècle) ; base macro-historique de **Jordà, Schularick et Taylor** (17 pays depuis 1870). |
| Dette en détail | à vérifier | **Banque mondiale** : dette du secteur public trimestrielle et dette extérieure des émergents ; **BRI** : titres de dette et crédit total. Détenteurs, échéances, devises et charge d'intérêts quand la source les publie. |
| Réserves | à vérifier | **FMI** : réserves de change et or par pays (tonnes et valeur), composition des réserves mondiales par devise ; rapports annuels des fonds souverains qui publient. |
| Ressources naturelles et eau | à vérifier | **Banque mondiale** : richesse des nations et capital naturel, rentes des ressources ; **USGS** : réserves minières ; **Statistical Review of World Energy** ; **FAO AQUASTAT** ; **WRI Aqueduct** (stress hydrique). |
| Limites à afficher | vérifié | Tous les pays ne publient pas tout, ni au même rythme : **la couverture réelle sera mesurée et affichée pays par pays**. L'eau n'est pas un stock comme l'or : on mesure des ressources renouvelables par an et le stress hydrique. **Les notations des agences et les CDS souverains sont payants.** |

**Livrable** : un sous-onglet « État » dans chaque fiche pays — budget, dette, réserves et
ressources, chacun sur tout son historique, avec source et date de publication, et un outil MCP.
Spécification **S23**.
**Fini quand** : fiche État complète pour au moins les 40 plus grandes économies, et la
couverture de chaque indicateur mesurée et affichée.

---

# Dès la fin de l'Arborescence

Ces quatre lots touchent au code, au déploiement et à la sécurité.

## P1 · Connexion sécurisée au terminal — *après*

> **Un des sept cas qui demandent un « go »** : la connexion sécurisée, les accès et la rotation
> des clés.

**Pourquoi** : remplacer la clé partagée par une vraie identité, avec un second facteur.
**Déjà là** : les routes rendent 401 sans la clé partagée. Le front est servi publiquement (à
confirmer dans le dépôt).

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Cloudflare Access (Zero Trust) | vérifié | **Gratuit jusqu'à 50 utilisateurs**, placé devant le front et l'API, connexion par code e-mail, GitHub ou autre fournisseur ; jetons de service pour les crons et le MCP. **Demande un domaine propre géré par Cloudflare devant Railway.** |
| Passkeys (WebAuthn) | à vérifier | Connexion sans mot de passe, selon ce que la solution retenue accepte. |
| Authentik ou Keycloak | à vérifier | Auto-hébergés, plus complets, **mais un service de plus à maintenir**. |
| Côté back | à analyser | Valider le jeton signé à chaque requête ; garder un jeton de service distinct pour le MCP. |

**Fini quand** : sans identité, **100 % des routes refusent** ; MCP et crons passent avec leur
jeton de service.

## P2 · Audit cybersécurité — *après*

**Pourquoi** : trouver les failles avant quelqu'un d'autre.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Strix | vérifié | Agents de test d'intrusion open source. **Demande une clé LLM, donc un coût** ; à lancer sur une copie de préproduction, **jamais sur la production**. |
| Secrets dans l'historique git | à vérifier | `gitleaks` ou `trufflehog` sur tout l'historique (clés FRED, Finnhub, Railway). **Toute clé trouvée est révoquée, pas seulement effacée.** |
| Analyse statique et dépendances | à vérifier | Semgrep, Bandit, osv-scanner, pip-audit, npm audit, Trivy sur l'image. |
| Scan de l'API | à vérifier | OWASP ZAP en mode passif. |

**Fini quand** : zéro faille critique ouverte, zéro secret valide dans l'historique.

## P3 · Audit qualité du code et branches mortes — *après*

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Matrice routes | à analyser | Routes du back × appels du front × outils MCP : servie, affichée, ou orpheline. |
| Code mort | à vérifier | `vulture` (Python), `knip` (React), `deptry` (dépendances). |
| Complexité et doublons | à vérifier | `radon` ou `xenon`, `jscpd` ; SonarQube Community pour une vue d'ensemble. |
| Branches | à analyser | Branches fusionnées ou sans PR à supprimer, **SHA conservés**. |

**Fini quand** : chaque route a un consommateur ou une décision écrite.

## P4 · Audit des crons Railway et de la fraîcheur — *après*

**Déjà là** : onze crons, route de santé avec seuils, dette **D8** ouverte.

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Inventaire | à analyser | Pour chaque job : source, cadence, dernier succès, seuil de péremption, action en cas d'échec. |
| Alerte externe | à vérifier | Un service gratuit de surveillance des tâches planifiées qui prévient si un passage manque. |
| Accès donné à Claude Code | à analyser | **D'abord un jeton Railway en lecture** ; l'écriture seulement après l'inventaire, et **toute suppression avec l'accord de Daoudi**. |

**Fini quand** : chaque jeu servi a une cadence, un seuil, une alerte ; **D8 est tranchée**.
Ordonnancement de la chaîne du soir : R8 et S11.

---

# Bloqué

## P12 · Métiers de la BFI pour élargir l'équipe — *bloqué*

**Pourquoi** : modéliser les métiers des banques de financement (dev C++ et C#, quant, IT quant,
business analyst, front, middle et back office, support) pour enrichir l'équipe virtuelle.

> **Bloqué dans sa forme d'origine** : interroger l'outil interne de l'employeur sur son CRM pour
> ce projet personnel n'est pas faisable sans risque (arbitrage 3). **Seul un accord écrit de la
> direction et de la conformité changerait ce statut.**

| Candidat | Statut | Ce qu'il apporte |
| --- | --- | --- |
| Offres d'emploi publiques | à analyser | Pages carrières de banques de financement et sites d'emploi : missions, technologies, outils cités. |
| Référentiels métiers publics | à vérifier | Fiches APEC, référentiels de la banque et de la finance de marché. |
| Documentation publique des éditeurs | à vérifier | Murex, Calypso, SimCorp : modules et rôles décrits publiquement. |
| Ce que Daoudi sait | à analyser | Son expérience des métiers, **écrite de sa main, sans rien recopier d'un document client**. |

**Fini quand** : taxonomie relue par Daoudi, chaque source publique citée.
