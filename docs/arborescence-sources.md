# Arborescence FinTerminal — sources gratuites à ajouter

Arborescence arrêtée le 2026-09-16 (base de comparaison : `finterminal-back@5264e39`, `finterminal-front@701f826`, `AUDIT_DATA.md` du 14/09).
**Avancement relu le 2026-10-24** sur `finterminal-back@580ac52` et `finterminal-front@c331e78`.
**Recalé le 2026-11-09 (dette D5), et ce que ce recalage NE fait pas est dit :** l’agent MCP porte **90 outils** et non 81 — relus par `list_tools()`, jamais recopiés — et la suite hors réseau collecte **4 182 tests**. Les trois listes de ce fichier n’ont PAS été régénérées : elles datent du 2026-10-24, donc elles ignorent les vingt PR du 8 et du 9 novembre. **Le bloc « équipe du fonds » (lots 0 à 14) n’a jamais vécu ici** : sa file d’exécution est `docs/chantiers.md`, son état machine `docs/etat-chantiers.json`, et sa vue l’artefact. Le re-dériver depuis la page est un chantier à part, et il est nommé plutôt que fait à moitié — une liste reconstruite de mémoire serait pire que celle qui porte sa date.
**Ce fichier est la copie COMMITÉE d’une page vivante** : la vue à jour est l’artefact « Arborescence FinTerminal », et ses compteurs sont DÉRIVÉS de ses données — le statut d’un élément s’y lit en cherchant son libellé exact dans `DONE`, `PARTIEL` puis `REFUSE`. Les trois listes ci-dessous ont été reconstruites depuis cette source le 2026-10-17, après avoir dérivé d’un mois : elles annonçaient 63 livrés quand la page en comptait 77.
Règles : rien de payant (clé gratuite sans carte acceptée), aucun doublon avec l’existant, remplacement seulement si meilleur, scraping gardé mais signalé.

**148 éléments** — 118 ajout, 12 remplace, 6 à afficher, 4 correctif, 8 à arbitrer, dont 54 en priorité 1.

Légende : **P1** fort intérêt et coût faible, à faire d’abord ; **P2** ensuite ; **P3** plus tard. Fiabilité : officiel, non officiel (API interne), scraping, calcul interne.

## Livré en production

Mergé en squash et vérifié sur la production du 16 au 19 septembre 2026 (37 livraisons) (routes interrogées, bundle front réellement servi). L’agent MCP était passé de 46 à **73** outils à cette date ; il en porte **81** au 2026-10-25, relus par `list_tools()` et non recopiés.

| PR | Livraison | Ce que ça couvre |
|---|---|---|
| back #99 | Historique macro long et libellés honnêtes | Socle : historique FRED et BCE, libellé du dollar, taux directeur BCE sur la facilité de dépôt |
| back #100 | Données analystes yfinance | Fiche › Analystes : estimations hors US, relèvements datés, croissance attendue, historique des révisions, objectif médian |
| back #101 | Comptes IFRS et postes du DCF | Fiche › Fondamentaux : ifrs-full (RIO servi), devise de présentation, 16 postes DCF |
| front #54 | Routes déjà codées, enfin affichées | Fiche › Halal, Watchlist › Calendrier, News & Filings, Marchés › IPO |
| front #55 | Onglet Analystes complet | Historique des notes, courbes de révision, croissance, devise des prévisions |
| back #102 | Risque et performance | Fiche › Risque (drawdown, VaR, bêta) et Portefeuille (TWR, ratios, €STR) |
| back #103 | Scores de qualité | Fiche › Qualité : DuPont, ROIC, Piotroski, Altman, Beneish, Sloan |
| back #104 | Correctif des cotations en sous-unité | Socle : Adj Close faux ×100 sur GBp, ZAc, ILA — corrigé à un seul endroit |
| front #56 | Onglets Risque et Qualité, carte Performance | Affichage de #102 et #103, barre à 12 onglets |
| back #105 | Macro étendue | Macro : courbe, taux réels, crédit, liquidité nette, cycle, stress, matières, calendrier, CFTC ; inflation zone euro réparée |
| back #106 | Test qui épinglait une version périmée | Trouvé en mettant la doctrine à jour, caché par la commande de test recommandée |
| back #107 | Énergie EIA | Macro : stocks de pétrole et de gaz, production, raffinage ; l’essentiel sans aucune clé |
| front #57 | Page Macro à 12 sections | Courbe, taux réels, crédit, liquidité, cycle, stress, matières, calendrier, positionnement ; libellés BCE et Fed corrigés |
| front #58 | Sections énergie et correctifs de devise | Pétrole et gaz (14 sections) ; débordement de l’en-tête et devise inconnue affichée en dollars |
| back #108 | Alertes de dépôt SEC | Fiche : retard de publication, comptes déclarés inutilisables, changement d’auditeur, départ de dirigeant ; zéro appel réseau de plus |
| back #109 | Rendement actionnaire et multiples historiques | Fiche : dividendes + rachats, dilution, bandes de P/E et P/FCF, pairs et percentiles sectoriels |
| back #110 | DCF inversé et coût du capital | Fiche : prime sourcée et datée, sensibilité à ±1 point, croissance implicite avant toute valeur |
| front #59 | Valorisation et alertes à l’écran | Fiche : DCF inversé, coût du capital, grille de sensibilité, bandes de multiples, pairs, rendement actionnaire, alertes de dépôt |
| back #112 | Un périmètre qui annonçait mal sa taille | Les alertes disaient « sept types » pour neuf servis ; le nombre est désormais compté dans le code |
| back #111 | Fiabilité des sources | Socle : cache négatif des refus FMP, chaînes réordonnées sur mesure, repli TwelveData, préchauffage macro, âge des données |
| back #113 | Screener : chercher par la taille et par la qualité | La capitalisation devient un MONTANT et non une catégorie de texte ; huit filtres de découverte, division SIC, achats groupés d’initiés sur tout le marché |
| back #114 | Du secteur vers le titre, et non du titre vers le secteur | Marchés : secteurs et industries, valorisation du marché depuis 1871, profits des entreprises, recherche par nom avec choix de la place |
| back #115 | Deux postes comptables qui manquaient (XBRL v7) | Chaîne capex complète (le flux libre d’EOG sortait 2,7 fois trop haut), dettes fournisseurs, et l’entité SEC vide est NOMMÉE au lieu de rendre un trou muet |
| back #116 | Un point d’entrée qui lit l’âge avant de travailler | Planificateur : cinq cadences, verrou Postgres, trace en base, et un code de sortie qui distingue « rien à faire » de « raté » |
| back #117 | Fondamentaux et scores de qualité HORS US, sans la SEC | 31 cotations locales sur 31 servies, 8 familles de scores sur 9 ; les cinq familles qui restent fermées disent désormais pourquoi |
| back #118 | Un champ promis par le modèle et jamais servi | Screener : le statut de capitalisation manquait dans la vue des achats groupés ; un test compare maintenant le modèle aux colonnes servies |
| front #60 | Découverte : secteurs, valorisation du marché, recherche par nom | Screener à huit filtres, achats groupés d’initiés, deux onglets Marchés, et une barre de recherche qui trouve enfin AIXA |
| back #119 | Les trois manières de rater la configuration Railway | Champ build au lieu de start, espaces perdus au collage, variables non héritées — les trois lus dans les journaux, pas déduits |
| back #120 | Un passage de cron manqué se voit enfin | `/health` rapproche l’heure attendue et l’exécution constatée, au lieu de laisser deux champs à comparer à l’œil |
| back #122 | Un passage manqué RÉVEILLE, au lieu d’attendre qu’on regarde | Cinquième service cron : il lit ce que sert `/health` et sort en code non nul, donc le service passe au rouge — le canal dont on a la preuve qu’il est lu |
| front #61 | Fondamentaux et qualité hors US, à l’écran | 31 cotations locales sur 31, 8 familles de scores sur 9, et les cinq familles fermées disent une raison qui n’invoque plus la SEC |
| back #123 | Les pairs choisis par la TAILLE, plus par l’alphabet | KO comparé à Pepsi, Monster et Keurig au lieu d’Allied Motion ; l’ordre alphabétique servait un pair 1 000 fois plus petit pour 7,5 % des émetteurs |
| front #62 | La sélection des pairs s’explique | Quatre régimes : bande vide (AAPL n’a aucun comparable, le plus proche pèse 5,3 %), bande étroite, liste plafonnée, ordre historique nommé |
| back #124 | Servir le CIK qui publie les comptes, et le PROUVER par les chiffres | XOM sert 31 concepts sur 2006-2025 ; 531 tickers sur 534 restent en refus nommé, parce qu’un mauvais CIK rend les comptes d’une AUTRE société |
| back #126 | Les dépôts et le proxy du CIK qui DÉPOSE vraiment | XOM passe de 29 dépôts sans aucun 10-K à 1 027 dont 7 10-K et 6 proxies ; « aucun proxy déposé » était une affirmation FAUSSE, elle disparaît |
| back #127 | La suite de tests quitte le poste de travail | Cinq exécutions tuées par la mémoire (7,7 Go, 2 pris par les navigateurs). Vérifiée sur GitHub en 4 min — et son premier passage a trouvé `aiosqlite` installé en local et déclaré nulle part |
| front #63 | Un compteur de doc qui avait dérivé | 286 assertions annoncées contre 287 comptées, et la raison pour laquelle une fixture reste datée d'avant #123 est désormais écrite |

**État au 2026-10-24 : 78 livrés, 7 livrés en partie, 51 à faire, 6 décisions à prendre, 5 écartés sur mesure.**
Soit **55 % de l’arborescence livrée** (78 sur 142, les écartés étant hors total : une décision prise n’est pas un retard). 54,93 % exactement.
**Et la barre a bougé de DEUX points pour UNE seule case cochée** — c’est arithmétique, pas une faveur : le lot 10b5-1 livre une feuille et en écarte **deux sur mesure**, et un élément écarté quitte le dénominateur. 77/144 = 53,47 % devient 78/142 = 54,93 %. Une décision prise n’est pas un retard, mais elle n’est pas non plus une livraison : ce qui a été ajouté au terminal, c’est **une** feuille.
Tests du back 1 501 → **3 779 collectés** (mesurés par la CI et non plus sur le poste, qui n’y arrive plus), outils MCP 46 → **80** (relus par `list_tools()`, qui compte des outils enregistrés et non des décorateurs), onglets de la fiche 9 → 12, sections Macro 5 → 14, contrôles du front 9 → 18 scripts et 2 216 vérifications, refresh automatiques 1 non confirmé → 5 prouvés en exécution dont un surveillant.

**La barre bouge peu alors que six livraisons sont tombées le 19/09, et c’est normal** : elles ont surtout corrigé des chiffres FAUX, pas ajouté des fonctions. Une prime de +3 816 % remplacée par un vide qui s’explique, un cron mort rendu audible, XOM qui repasse de « aucune donnée » à 31 concepts sur vingt ans — rien de tout cela n’est une case de l’arborescence. L’avancement compte des ajouts ; il ne compte pas la justesse. Neuf livraisons plus tard la barre n’a bougé que d’un point, et deux d’entre elles ne touchent même pas le terminal : elles réparent la façon dont on le vérifie.

### Livrés

| Élément | Section | PR |
|---|---|---|
| Historique FRED complet (observation_start, units, frequency) | Socle technique | back #99 |
| FMP sorti de la tête des chaînes, cache négatif sur les refus | Socle technique | back #111 |
| Libellés corrigés : « DXY » → « Dollar large (Fed) », BCE MRR → DFR | Socle technique | back #99 + front #54 |
| Repli prix quotidien TwelveData time_series | Socle technique | back #111 |
| Alertes de péremption des mises à jour (univers, 13F, bulk, estimations) | Socle technique | back #111 + #116 + #122 · 5 crons Railway |
| Nettoyage : twelvedata.get_news, 9 méthodes mortes | Socle technique | back #111 |
| Bandeau d’alertes de dépôt : NT 10-K/Q, 10-K/A, 8-K 4.02, 4.01, 5.02, 1.05 | Fiche ticker › Vue d’ensemble | back #108 |
| Drawdown maximal, graphique « underwater », durée de récupération | Fiche ticker › Prix & Graphique | back #102 + front #56 |
| Force relative contre l’indice, rendements glissants | Fiche ticker › Prix & Graphique | back #102 + front #56 |
| Postes manquants : intérêts, impôt, D&A, SBC, dette CT, actions diluées, dividendes versés, rachats, R&D, goodwill, stocks, créances | Fiche ticker › Fondamentaux | back #101 |
| Historique du nombre d’actions (get_shares_full, dei) | Fiche ticker › Fondamentaux | back #109 |
| Bêta calculé par régression (R², bêta ajusté de Blume) | Fiche ticker › Valorisation › Valeur intrinsèque | back #102 + front #56 |
| Coût du capital (WACC) : taux 10 ans, coût de la dette, prime de risque affichée | Fiche ticker › Valorisation › Valeur intrinsèque | back #110 |
| DCF FCFF 2 ou 3 étapes, scénarios bas / central / haut | Fiche ticker › Valorisation › Valeur intrinsèque | back #110 |
| DCF inversé : croissance implicite dans le cours | Fiche ticker › Valorisation › Valeur intrinsèque | back #110 |
| Bandes historiques de P/E, P/FCF, EV/EBITDA | Fiche ticker › Valorisation › Valorisation relative | back #109 |
| Comparables des pairs : médiane, prime ou décote | Fiche ticker › Valorisation › Valorisation relative | back #109 |
| Percentiles sectoriels d’un indicateur (API frames) | Fiche ticker › Valorisation › Valorisation relative | back #109 |
| DuPont à 3 et 5 facteurs | Fiche ticker › Qualité | back #103 + front #56 |
| Piotroski F-score (9 critères) | Fiche ticker › Qualité | back #103 + front #56 |
| Altman Z et Z″ (non-industriels) | Fiche ticker › Qualité | back #103 + front #56 |
| Beneish M-score et accruals de Sloan | Fiche ticker › Qualité | back #103 + front #56 |
| Statut manuel : verdict, source, date, péremption | Fiche ticker › Halal | front #54 |
| Estimations CA et BPA (earnings_estimate, revenue_estimate) | Fiche ticker › Analystes | back #100 + front #55 |
| Historique des révisions d’estimations | Fiche ticker › Analystes | back #100 + front #55 |
| Relèvements et abaissements datés, par courtier | Fiche ticker › Analystes | back #100 + front #55 |
| Objectif de cours médian | Fiche ticker › Analystes | back #100 + front #55 |
| Croissance attendue du titre contre l’indice | Fiche ticker › Analystes | back #100 + front #55 |
| Croissance du dividende, couverture par le FCF, rendement actionnaire (dividendes + rachats), dilution | Fiche ticker › Résultats & Calendrier | back #109 |
| Liste des dépôts et recherche plein texte | Fiche ticker › News & Filings | front #54 |
| Volatilité GARCH (carte existante, déplacée ici) | Fiche ticker › Risque | front #56 |
| VaR et CVaR historiques | Fiche ticker › Risque | back #102 + front #56 |
| Drawdown maximal du portefeuille | Portefeuille › Portefeuille | back #102 + front #56 |
| Panneau calendrier des résultats | Portefeuille › Watchlist | front #54 |
| Prix spot officiels : WTI, Brent, gaz, cuivre, minerai de fer | Marchés › Indices · Forex · Matières | back #105 + front #57 |
| VIX sur longue période | Marchés › Volatilité | back #105 + front #57 |
| Positions des spéculateurs sur les futures : indices, taux, pétrole, métaux | Marchés › Positionnement | back #105 + front #57 |
| Calendrier des introductions en bourse | Marchés › IPO & splits | front #54 |
| Courbe complète 1 mois → 30 ans et écart 10 ans − 3 mois | Macro › Courbe & taux réels | back #105 + front #57 |
| Taux réels et points morts d’inflation | Macro › Courbe & taux réels | back #105 + front #57 |
| Taux directeurs quotidiens : EFFR, SOFR, IORB, fourchette Fed, DFR BCE | Macro › Courbe & taux réels | back #105 + front #57 |
| Écarts de crédit IG, BBB, CCC, émergents, HY euro | Macro › Crédit | back #105 + front #57 |
| Rendements Moody’s BAA / AAA et écarts au 10 ans | Macro › Crédit | back #105 + front #57 |
| Durcissement du crédit bancaire et encours de crédit | Macro › Crédit | back #105 + front #57 |
| Liquidité nette : bilan Fed − compte du Trésor − reverse repo, réserves | Macro › Liquidité | back #105 + front #57 |
| Règle de Sahm, probabilité de récession, dates NBER | Macro › Cycle & récession | back #105 + front #57 |
| Inscriptions au chômage, créations d’emplois, offres et démissions (JOLTS) | Macro › Cycle & récession | back #105 + front #57 |
| Production industrielle, utilisation des capacités, commandes de biens d’équipement | Macro › Cycle & récession | back #105 + front #57 |
| Indicateurs avancés OCDE par pays | Macro › Cycle & récession | back #105 + front #57 |
| Sentiment des ménages | Macro › Cycle & récession | back #105 + front #57 |
| Conditions financières et stress | Macro › Stress financier | back #105 + front #57 |
| Dates de publication officielles (CPI, emploi, PIB…) | Macro › Calendrier macro | back #105 + front #57 |
| Un outil par nouvelle route, mêmes règles (lecture seule, 200 Ko) | Agent MCP | back #100 à #107 |
| Indicateurs dérivés : drawdown, bêta, force relative, VaR | Agent MCP | back #102 |
| Comptes IFRS des émetteurs étrangers (ifrs-full) | Fiche ticker › Fondamentaux | back #101 + #117 + front #61 |
| Capitalisation en montant et dette / capitalisation | Screener | back #113 + front #60 |
| Scores Piotroski et Altman en filtre | Screener | back #113 + front #60 |
| Achats groupés d’initiés sur tout le marché | Screener | back #113 + front #60 |
| Poids, leaders, meilleures croissances et ETF par secteur et industrie | Marchés › Secteurs | back #114 + front #60 |
| Médianes sectorielles des fondamentaux | Marchés › Secteurs | back #114 + front #60 |
| CAPE de Shiller, P/E et rendement du S&P depuis 1871 | Marchés › Valorisation du marché | back #114 + front #60 |
| Profits des entreprises (NIPA) | Marchés › Valorisation du marché | back #114 + front #60 |
| Résolution de symbole et choix de la place (yf.Search, yf.Lookup) | Recherche globale | back #114 + front #60 |
| Calendrier des dividendes à venir | Portefeuille › Portefeuille | back #143 |
| Composition d’ISDW : principales positions, poids sectoriels, frais | Portefeuille › Benchmark | back #144 + front #66 |
| Écarts sectoriels portefeuille contre ISDW | Portefeuille › Benchmark | back #144 + front #66 |
| Actualités générales du marché | Actualités | back #148 + front #68 |
| Deuxième source, monde : 85 critères gratuits en FILTRE (dette nette/EBITDA, ROE, marges, secteur, région) | Screener | back #149 + front #71 |
| OHLCV hebdomadaire et mensuel | Agent MCP | back #151 |
| TTM hors US (ttm_income_stmt, ttm_cashflow) | Fiche ticker › Fondamentaux | back #152 + front #70 |
| ROIC contre WACC (écart de création de valeur) | Fiche ticker › Qualité | back #150 + front #69 |
| Contribution de chaque ligne au risque | Portefeuille › Portefeuille | back #154 + front #73 |
| Stress tests historiques (2008, 2020, 2022) | Portefeuille › Portefeuille | back #155 + front #73 |
| Rendement pondéré par le temps (TWR) et MIRR, à côté du XIRR | Portefeuille › Portefeuille | back #153 + front #73 |
| Cônes de volatilité réalisée | Fiche ticker › Risque | back #157 + front #72 |
| Volatilité implicite et chaîne d’options | Fiche ticker › Risque | back #156 + front #72 |
| Intraday en yfinance 1h (730 j), hebdo et mensuel pour les longues périodes | Socle technique | back #151 + back #167 |
| Plans de cession 10b5-1 et valeur nette par transaction | Fiche ticker › Smart Money | back #173 |

### Livrés en partie

- **ROIC, dette/EBITDA, couverture des intérêts calculés depuis le XBRL** (back #103, Fiche ticker › Valorisation) — Le ROIC est calculé et affiché dans l’onglet Qualité ; dette/EBITDA et couverture des intérêts restent vides dans l’onglet Valorisation.
- **Taux sans risque euro pour les lignes européennes** (back #102, Fiche ticker › Valorisation › Valeur intrinsèque) — €STR utilisé pour la performance du portefeuille ; pas encore comme taux d’actualisation sur la fiche titre.
- **Bêta, Sharpe, Sortino, Treynor, ratio d’information, tracking error, alpha, Calmar contre ISDW** (back #102 + front #56, Portefeuille › Portefeuille) — Calculés et affichés, mais volontairement vides : 134 observations sur les 756 requises. Le compteur est montré à la place du chiffre.
- **VaR et CVaR du portefeuille** (back #102 + front #56, Portefeuille › Portefeuille) — Mêmes seuils d’observations : servis dès que l’historique suffit.
- **Rapport hebdomadaire pétrole, perspectives à court terme** (back #107 + front #58, Macro › Énergie & commerce mondial) — Stocks, production et raffinage servis sans clé. L’écart à la moyenne 5 ans du pétrole attend `EIA_API_KEY` ; celui du gaz est déjà là, publié par l’EIA.
- **Classement SIC et Fama-French** (back #113, Screener) — La division SIC est servie et filtrable dans le screener ; le classement Fama-French n’est pas fait.

- **Dates ex-dividende et de paiement ; 3e source pour les dates de résultats** (back #143, Fiche ticker › Résultats & Calendrier) — Les deux dates sont servies. Le 3e TÉMOIN, lui, est refusé sur mesure : le calendrier Yahoo est identique à la lecture yfinance déjà servie (26 comparaisons sur 26), donc il ne départage rien et n’est pas compté. Le désaccord entre les deux routes reste ENTIER, confirmé à 54,5 %. La date de paiement manque sur 13 titres sur 21 et n’est jamais dérivée.

## À faire

### Priorité 1

| Élément | Section | Type | Fiabilité | Pourquoi |
|---|---|---|---|---|
| Passer yfinance en 1.x, ou corriger la compatibilité pandas 3 | Socle technique | Correctif | non officiel | repair=True plante avec pandas 3.0.5 (ValueError) ; la branche 0.2 n’est plus maintenue. Tester history, .info et earnings_dates avant. |

### Priorité 2

| Élément | Section | Type | Fiabilité | Pourquoi |
|---|---|---|---|---|
| Profil enrichi : code SIC, catégorie de déposant, fin d’exercice, places | Fiche ticker › Vue d’ensemble | Ajout | officiel | Champs présents dans la réponse actuelle mais non relayés. |
| Rapports 20-F / 6-K et conversion de devise (TwentyF, SixK, CurrencyConverter) | Fiche ticker › Fondamentaux | Ajout | officiel | Couvre RIO et les émetteurs étrangers. |
| Clés .info normalisées : EV, EBITDA, FCF, dette totale, trésorerie, flottant | Fiche ticker › Valorisation | Ajout | non officiel | Présentes dans /profile en brut, jamais exploitées. |
| Croissance durable g = ROE × taux de rétention | Fiche ticker › Valorisation › Valeur intrinsèque | Ajout | calcul interne | Borne réaliste de la croissance saisie dans le DCF. |
| Auditeur et attestation du contrôle interne | Fiche ticker › Qualité | Ajout | officiel | Tiré du XBRL du dépôt. |
| Dilution à venir : programme ATM, enregistrement S-3 | Fiche ticker › Qualité | Ajout | officiel | Signal utile sur les petites capitalisations. |
| Présence dans les fonds islamiques US (SPUS, HLAL, UMMA, Amana) | Fiche ticker › Halal | Ajout | officiel | Un signal « détenu par des fonds charia », jamais un verdict. |
| Initiés et détenteurs hors US : major_holders, insider_purchases, insider_roster_holders | Fiche ticker › Smart Money | Ajout | non officiel | Le Form 4 ne couvre que les US. **Fiche corrigée le 24/10/2026** : « get_major_holders est déjà écrit » se lisait comme « déjà dans le back ». Mesuré : **0 occurrence dans tout le dépôt**. La méthode existe côté yfinance, elle n’est branchée nulle part ici — la feuille coûte une implémentation entière, pas un branchement. |
| Accumulation d’un bloc 13D/G (comparaison au dépôt précédent) | Fiche ticker › Smart Money | Ajout | officiel | Repère un activiste qui monte. |
| Historique propre des surprises, profondeur 10 ans | Fiche ticker › Résultats & Calendrier | Remplace | scraping | Remplace les 12 lignes actuelles, dont la forme diffère de FMP. |
| Guidance et réconciliation non-GAAP du communiqué de résultats | Fiche ticker › Résultats & Calendrier | Ajout | officiel | Le vrai manque du module résultats, avant les transcripts. Parsing heuristique. |
| Recherche filtrée par formulaire, item et dates | Fiche ticker › News & Filings | Remplace | officiel | La recherche actuelle envoie la requête brute, sans filtre. |
| Prochains résultats, BPA forward et état de séance en un appel | Portefeuille › Watchlist | Ajout | non officiel | 81 clés par titre, en lot. |
| Alertes de nouveaux dépôts SEC | Portefeuille › Watchlist | Ajout | officiel | Quasi temps réel sur les titres suivis. |
| Structure par terme des futures VIX, SKEW, instantané des indices | Marchés › Volatilité | Ajout | non officiel | Absent du terminal ; stable dans les faits mais non documenté. |
| Courbe des taux zone euro, Bund 10 ans | Macro › Courbe & taux réels | Ajout | officiel | **Back livré (#174)**, front à faire. La seule courbe euro publiée est un MODÈLE (Svensson, capitalisation continue), nommé dans le payload ; deux variantes de notation servies côte à côte (72 pb d’écart à 10 ans), 11 maturités de 3 mois à 30 ans, Bund 10 ans chez la Bundesbank. |
| Estimation du PIB en temps réel | Macro › Cycle & récession | Ajout | officiel | Fed d’Atlanta. |
| Consensus, réel et précédent, tous pays | Macro › Calendrier macro | Ajout | non officiel | 575 événements testés ; point d’accès interne, repli silencieux. |
| Recherche libre de séries FRED | Macro › Exploration | Ajout | officiel | Surtout utile à l’agent MCP. |
| Flux CNBC : Top News, Economy, Earnings, Market Insider | Actualités | Ajout | non officiel | RSS publié pour la syndication ; titres et liens seulement, cache 30-60 min. |
| Outil multi-tickers (comparaison, watchlist) | Agent MCP | Ajout | calcul interne | Trou n°12 de l’audit. |

### Priorité 3

| Élément | Section | Type | Fiabilité | Pourquoi |
|---|---|---|---|---|
| Place de cotation officielle (company_tickers_exchange) | Recherche globale | Ajout | officiel | Complète la table universe, qui n’est pas une autorité d’existence. |
| Fiche synthèse d’une page (profil, valorisation, qualité, risques) | Fiche ticker › Vue d’ensemble | Ajout | calcul interne | Le format « tear sheet » des simulations JPMorgan, Citi et BofA. |
| Indicateurs techniques servis par l’API (aujourd’hui calculés dans le front) | Fiche ticker › Prix & Graphique | Ajout | calcul interne | L’agent MCP ne voit ni RSI, ni MACD, ni moyennes mobiles. |
| Métadonnées : première cotation, place, fuseau (history_metadata) | Fiche ticker › Prix & Graphique | Ajout | non officiel | Vient avec history, sans appel de plus. |
| Chiffre d’affaires par segment et par zone | Fiche ticker › Fondamentaux | Ajout | officiel | Trou coûteux : les axes sont propres à chaque émetteur. |
| DDM (Gordon, 2 étapes) et residual income | Fiche ticker › Valorisation › Valeur intrinsèque | Ajout | calcul interne | Utile pour les titres de rendement et les financières. |
| Pairs alternatifs « les gens regardent aussi » | Fiche ticker › Valorisation › Valorisation relative | Ajout | non officiel | AIXA.DE → WAF.DE, EVT.DE, JEN.DE, IFX.DE : pairs hors US. |
| Multiples justifiés (P/E, P/B) | Fiche ticker › Valorisation › Valorisation relative | Ajout | calcul interne | Multiple cohérent avec la croissance et le ROE. |
| Lettres de commentaires de la SEC (CORRESP) | Fiche ticker › Qualité | Ajout | officiel | Alerte comptable précoce. |
| Défauts de livraison (fails-to-deliver) | Fiche ticker › Smart Money | Ajout | officiel | Complète le short interest FINRA. |
| Volumes échangés hors bourse (ATS, hebdomadaire) | Fiche ticker › Smart Money | Ajout | officiel | Publié avec 2 à 4 semaines de retard. |
| Politique de trading des initiés, attributions proches d’une info privilégiée, TSR des pairs, courses aux procurations | Fiche ticker › Gouvernance | Ajout | officiel | Champs non lus du même document. audit_fees et beneficial_ownership restent exclus (doctrine). |
| Résultats de vote en assemblée (8-K 5.07) | Fiche ticker › Gouvernance | Ajout | officiel | Parsing de texte, effort moyen. |
| Estimations forward pluriannuelles (fourchette, nombre d’analystes) | Fiche ticker › Analystes | Ajout | scraping | Anti-robot agressif : risque élevé depuis Railway. |
| Communiqués des émetteurs étrangers (6-K) | Fiche ticker › Résultats & Calendrier | Ajout | officiel | Équivalent du 8-K pour RIO. |
| Actualités hors US en repli | Fiche ticker › News & Filings | Ajout | scraping | Finnhub ne couvre que les US. |
| Attribution de performance (Brinson) | Portefeuille › Benchmark | Ajout | calcul interne | Poids de l’indice approximés. |
| Frais et performances des ETF halal US | Portefeuille › Benchmark | Ajout | officiel | Comparaison entre véhicules charia. |
| État des séances par région | Marchés › Indices · Forex · Matières | Ajout | non officiel | Ouvert ou fermé, sans table de jours fériés. |
| Performance et valorisation par secteur et industrie | Marchés › Secteurs | Ajout | scraping | Exposé aux blocages et aux changements de HTML. |
| Positions des primary dealers | Marchés › Positionnement | Ajout | officiel | Hebdomadaire, sans clé. |
| Hausses, baisses, plus actifs, plus shortés | Marchés › Mouvements du jour | Ajout | non officiel | US seulement ; peu utile à 3-10 ans. |
| Splits à venir, monde | Marchés › IPO & splits | Ajout | non officiel | Point d’accès interne : repli silencieux. |
| Prime de terme | Macro › Courbe & taux réels | Ajout | officiel | Modèle Kim-Wright. |
| Portefeuille de titres de la Fed (SOMA) | Macro › Liquidité | Ajout | officiel | Détail du bilan, hebdomadaire. |
| Trafic des détroits et des ports | Macro › Énergie & commerce mondial | Ajout | officiel | Quotidien ; flux du commerce mondial. |
| Valeurs telles que publiées à l’époque, ampleur des révisions | Macro › Exploration | Ajout | officiel | Évite les biais de relecture. |
| Documents du FOMC | Actualités | Ajout | officiel | Communiqués et minutes. |
| Simulateur d’objectif : valeur future, mensualité, durée | Outils | Ajout | calcul interne | Saisie libre, sans donnée externe. |

### Tranché : refusé

- **Récupération groupée : yf.download et /v7/finance/quote en lot** (Écarté sur mesure, Socle technique) — yf.download n’est pas un appel groupé : la bibliothèque télécharge titre par titre dans des fils parallèles. Mesuré dans des processus neufs : aucun gain (1,01 s contre 1,02 s sur 25 titres). Le gain du premier essai était un artefact.
- **Ratios AAOIFI mesurés, sans verdict : dette / cap. moyenne 36 mois, trésorerie et placements / cap., créances / actif, revenus d’intérêts / CA** (Refusé le 17/09/2026, Fiche ticker › Halal) — Un ratio calculé et affiché passerait pour un contrôle de conformité, même présenté comme une mesure. Le statut halal reste une saisie manuelle et sourcée.
- **Montant de purification des dividendes** (Refusé le 17/09/2026, Fiche ticker › Halal) — Même décision, et aucune source gratuite ne donne la part de revenus non conformes.
- **Achats nets des initiés sur 6 mois** (Refusé sur mesure le 24/10/2026, Fiche ticker › Smart Money) — La fiche annonçait « utile hors US » : **mesuré faux sur 7 tickers hors US sur 7**. `netSharePurchaseActivity` rend `Purchases 0 / 0 transaction` et `Sales <NA>` sur AIXA.DE, RIO.L, NVO, 6525.T, MC.PA et SAP.DE, et **lève** sur VOXR.DE. La cause est structurelle : Yahoo dérive cette synthèse des Form 4 de la SEC, qui n’existent pas hors US — et ces zéros sont des ABSENCES, pas des mesures. Sur US c’est un DOUBLON de `net_shares`/`net_value`, que `/insiders` sert déjà sur 180 jours par défaut, soit exactement 6 mois — **et un doublon qui compte autre chose** : sur EOG, Yahoo annonce **83 987 actions achetées en 36 transactions** quand la doctrine open-market en compte **0**, parce qu’il range les attributions et les exercices d’options dans ses « achats ». Les ventes, elles, concordent à l’action près (54 204 / 4). Voir `docs/smart-money-10b5-1.md` §3.
- **Drapeaux d’anomalie des Form 144, Forms 3 et 5** (Refusé sur mesure le 24/10/2026, Fiche ticker › Smart Money) — Mesuré sur 8 émetteurs et **730 jours**, la fenêtre maximale de l’endpoint : **2 Form 5** en tout, sur un seul émetteur et un seul initié, soit **0,13 %** des 1 563 Form 4 de la même fenêtre ; et **17 Form 3 portant 0 transaction**, puisque c’est un état de détention initial. edgartools 5.49 n’expose **aucun** des champs d’anomalie du schéma (`form3HoldingsReported`, `form4TransactionsReported`, `notSubjectToSection16`, `deemedExecutionDate`, `dateOfOriginalSubmission` : 0 occurrence chacun). Quant au volet Form 144 « annoncé vs exécuté », c’est la jointure que le dépôt a déjà refusée, et elle reste réellement coûteuse. Un drapeau à portée a été **nommé sans être livré**, parce que la feuille ne le nomme pas : le retard de déclaration du Form 4 (433 transactions, médiane 2 jours, 6,5 % au-delà de 4). Voir `docs/smart-money-10b5-1.md` §4.

### Constaté pendant les livraisons, hors arborescence

- **`/insiders` et `/ownership-filings` : il faudrait une UNION, pas une substitution** — les Form 4 existent des DEUX côtés avec une date de bascule (CLBK : 900 sous l’ancien CIK jusqu’au 14/07, puis 36 sous le nouveau dès le 22/07), donc aucun CIK ne porte l’histoire complète. back #126 a refusé de les toucher et la mesure lui donne raison : imposer notre CIK faisait passer XOM de 20 blocs à 0. L’union doublerait le travail edgartools sous un plafond déjà consommé à 10 s, pour un gain d’un ticker sur trois.
- **Les tests réseau ne sont pas dans la CI, et c’est un choix** — ils dépendent de la SEC, de la BCE et de Yahoo : un run du 19/09 a rendu 3 échecs dus à un HTTP 503 de la BCE, étrangers à la branche. Une CI qui rougit sur la panne d’un tiers apprend à ignorer le rouge. Ils restent à lancer à la main avant une livraison sensible — et le poste ne peut plus les lancer tous.
- **Le bulk `financial_metrics` n’est pas résolu** — `refresh_bulk_facts.py` est centré CIK et ne connaît pas le ticker : les trois émetteurs substitués (XOM, CLBK, DMRC) restent sans ratios de screener.
- **1 265 tickers sortent en 404 nu, sans étiquette** — leur CIK est absent de l’archive bulk. Défaut distinct de celui que back #124 a fermé (534 tickers à entité vide, 3 corrigés, 531 en refus nommé), et il n’a pas encore sa mesure.
- **L’industrie mêle des modèles économiques, et le tri par taille le rend visible** — les pairs de taille d’EOG sont majoritairement des midstream, d’où un P/E qui passe de +6,3 % à −32,4 % : deux chiffres justes, deux questions. Couper par SIC n’est pas mesuré.
- **Fonds de roulement et conversion de devises** — 7 fichiers modifiés non commités (`wt-wc`). Les dettes fournisseurs sont arrivées avec back #115, donc le fonds de roulement est débloqué ; la conversion attend une DÉCISION : quel taux pour un exercice clos (clôture, moyenne, ou jour).
- **Aucune borne financière hors US dans le screener** — les bornes ne couvrent que les déposants SEC. Le front le dit depuis front #61, mais la couverture reste à faire côté back.
- **`AIXA` et `AIXA.DE` en double** — deux lignes ouvertes pour le même ISIN, deux clés halal distinctes, et la capture quotidienne des estimations passe deux fois.
- **Clé `EIA_API_KEY` à poser sur Railway** — gratuite ; débloque l’écart saisonnier du pétrole, rien d’autre. Seule action qui reste côté utilisateur.
- **Le badge « last run failed » de Railway reste figé** — il garde le dernier échec connu même quand le service est sain. L’API Railway n’expose aucun historique de runs cron : le prochain passage l’écrase.
- **Unité de la capitalisation sur les cotations en sous-unité** — le back ne sert pas l’unité de l’agrégat ; hors US, `market_cap_status` manque aussi par ligne.
- **Aucun taux d’échec mesuré en continu** — les échecs ne vivent que dans les journaux Railway ; la sonde de santé interroge AAPL en dur. Le full-text SEC a rendu 44 HTTP 500 passagers sur 987 appels, sans que rien ne le compte.
- **Réveil à froid du service Railway** — 33 s après une longue inactivité contre 0,17 s à chaud, là où le front abandonne à 20 s.
- **Ticket yfinance rédigé, jamais envoyé** — le défaut `Adj Close` des cotations en sous-unité est contourné chez nous, pas corrigé en amont.
- **Clé FRED absente en local** — elle existe sur Railway ; sans elle les mesures locales passent par l’export public.
- **Les branches locales anciennes restent à trier** — les 16 worktrees de chantiers fusionnés ont été retirés le 19/09 (il ne reste que `wt-wc`, intact), mais les branches elles-mêmes sont toujours là dans les deux dépôts.

## Décisions à prendre avant de coder

Ces éléments contredisent une décision documentée du dépôt.

- **Trimestriel et TTM américains (faits 10-Q + TTMCalculator)** (P1, Fiche ticker › Fondamentaux) — La doctrine exclut les faits hors rapports annuels (erreurs ×1000 du DEF 14A). À rouvrir avec un filtre 10-Q strict.
- **Ratios AAOIFI mesurés, sans verdict : dette / cap. moyenne 36 mois, trésorerie et placements / cap., créances / actif, revenus d’intérêts / CA** (P1, Fiche ticker › Halal) — La doctrine l’interdit aujourd’hui (« un chiffre calculé passerait pour mesuré ») ; l’audit propose la mesure sans verdict. À trancher.
- **Change officiel H.10 en repli du spot yfinance** (P2, Portefeuille › Portefeuille) — La doctrine refuse une troisième source de change ; ici c’est un repli, pas un taux affiché.
- **États comparables sur plusieurs périodes (XBRLS)** (P3, Fiche ticker › Fondamentaux) — La doctrine a écarté la standardisation edgartools, qui coupe la série d’Apple en 2019.
- **Montant de purification des dividendes** (P3, Fiche ticker › Halal) — Interdit aussi par la doctrine, et aucune source gratuite ne donne la part de revenus non conformes.
- **Sections du 10-K : activité, facteurs de risque, MD&A** (P3, Fiche ticker › News & Filings) — La doctrine n’accepte qu’une forme réduite (volume de l’Item 1A + lien).
- **Régression Fama-French 5 facteurs + momentum** (P3, Portefeuille › Portefeuille) — Écartée par la doctrine (« 4 lignes seulement »).
- **Projection Monte Carlo des versements DCA** (P3, Portefeuille › Portefeuille) — La doctrine refuse le backtest DCA (biais de survie).

## Vue d’ensemble

```
FinTerminal
├─ Socle technique  (9)
├─ Recherche globale  (2)
├─ Fiche ticker  (69)
│  ├─ Vue d’ensemble  (3)
│  ├─ Prix & Graphique  (4)
│  ├─ Fondamentaux  (8)
│  ├─ Valorisation  (14)
│  │  ├─ Valeur intrinsèque  [nouveau]  (7)
│  │  └─ Valorisation relative  [nouveau]  (5)
│  ├─ Qualité  [nouveau]  (8)
│  ├─ Halal  [nouveau]  (4)
│  ├─ Smart Money  (7)
│  ├─ Gouvernance  (2)
│  ├─ Analystes  (6)
│  ├─ Résultats & Calendrier  (5)
│  ├─ News & Filings  (4)
│  └─ Risque  [nouveau]  (4)
├─ Portefeuille  (17)
│  ├─ Portefeuille  (10)
│  ├─ Watchlist  (3)
│  └─ Benchmark  [nouveau]  (4)
├─ Marchés  (14)
│  ├─ Indices · Forex · Matières  (2)
│  ├─ Secteurs  [nouveau]  (3)
│  ├─ Volatilité  [nouveau]  (2)
│  ├─ Valorisation du marché  [nouveau]  (2)
│  ├─ Positionnement  [nouveau]  (2)
│  ├─ Mouvements du jour  [nouveau]  (1)
│  └─ IPO & splits  [nouveau]  (2)
├─ Macro  (23)
│  ├─ Courbe & taux réels  (5)
│  ├─ Crédit  [nouveau]  (3)
│  ├─ Liquidité  [nouveau]  (2)
│  ├─ Cycle & récession  [nouveau]  (6)
│  ├─ Stress financier  [nouveau]  (1)
│  ├─ Énergie & commerce mondial  [nouveau]  (2)
│  ├─ Calendrier macro  [nouveau]  (2)
│  └─ Exploration  [nouveau]  (2)
├─ Screener  (5)
├─ Actualités  [nouveau]  (3)
├─ Outils  [nouveau]  (1)
└─ Agent MCP  (4)
```

## Détail par onglet

### Socle technique

À faire avant tout le reste : les ajouts Yahoo et macro en dépendent.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Passer yfinance en 1.x, ou corriger la compatibilité pandas 3 | Correctif | P1 | non officiel | yfinance | repair=True plante avec pandas 3.0.5 (ValueError) ; la branche 0.2 n’est plus maintenue. Tester history, .info et earnings_dates avant. |
| Historique FRED complet (observation_start, units, frequency) | Correctif | P1 | officiel | FRED | Aujourd’hui 120 points, soit ~6 mois en quotidien. units=pc1 donne le glissement annuel calculé par FRED. |
| FMP sorti de la tête des chaînes, cache négatif sur les refus | Remplace | P1 | officiel | FMP → yfinance | FMP répond 0 fois sur 37 titres tirés au hasard ; chaque refus consomme le quota de 250/jour. |
| Libellés corrigés : « DXY » → « Dollar large (Fed) », BCE MRR → DFR | Correctif | P1 | officiel | FRED DTWEXBGS · ECBDFR | DTWEXBGS n’est pas le DXY ; le taux pilote de la BCE est la facilité de dépôt. |
| Intraday en yfinance 1h (730 j), hebdo et mensuel pour les longues périodes | Remplace | P2 | non officiel | yfinance history | **LIVRÉ** : hebdo et mensuel par back #151, horaire et 4 h par back #167. Servis par yfinance et non FMP, ancrés sur l’ouverture de séance, bougie en cours NOMMÉE. Borne de l’horaire : 5 mois, la plus courte du catalogue. |
| Récupération groupée : yf.download et /v7/finance/quote en lot | Remplace | P2 | non officiel | Yahoo | Watchlist ~4,5 s à froid avec un Ticker par titre ; 4 titres sur 1 an en 0,4 s en lot. |
| Repli prix quotidien TwelveData time_series | Ajout | P2 | officiel | TwelveData | Méthode déjà écrite, jamais appelée : première vraie redondance face à yfinance. |
| Alertes de péremption des mises à jour (univers, 13F, bulk, estimations) | Ajout | P3 | calcul interne | interne | Les refresh sont manuels et le cron des estimations n’est pas confirmé. |
| Nettoyage : twelvedata.get_news, 9 méthodes mortes | Correctif | P3 | calcul interne | interne | get_news brûle un crédit /quote et rend toujours []. |

### Recherche globale

Existant : autocomplétion via /screener?q=.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Résolution de symbole et choix de la place (yf.Search, yf.Lookup) | Ajout | P2 | non officiel | Yahoo | AIXTRON → AIXA.DE en premier : règle le piège AIXA / AIXA.DE à l’import. |
| Place de cotation officielle (company_tickers_exchange) | Ajout | P3 | officiel | SEC | Complète la table universe, qui n’est pas une autorité d’existence. |

### Fiche ticker

9 onglets aujourd’hui → 11 (Qualité, Halal, Risque).

#### Vue d’ensemble

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Bandeau d’alertes de dépôt : NT 10-K/Q, 10-K/A, 8-K 4.02, 4.01, 5.02, 1.05 | Ajout | P1 | officiel | SEC submissions | Comptes en retard, retraitement, changement d’auditeur, départ de dirigeant. Fichier déjà téléchargé, coût réseau nul. |
| Profil enrichi : code SIC, catégorie de déposant, fin d’exercice, places | Ajout | P2 | officiel | SEC submissions | Champs présents dans la réponse actuelle mais non relayés. |
| Fiche synthèse d’une page (profil, valorisation, qualité, risques) | Ajout | P3 | calcul interne | méthode Forage | Le format « tear sheet » des simulations JPMorgan, Citi et BofA. |

#### Prix & Graphique

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Drawdown maximal, graphique « underwater », durée de récupération | Ajout | P1 | calcul interne | OHLCV existant | Mesure la tolérance aux baisses ; absent de l’API et du MCP. |
| Force relative contre l’indice, rendements glissants | Ajout | P2 | calcul interne | OHLCV existant | Trou n°9 de l’audit. |
| Indicateurs techniques servis par l’API (aujourd’hui calculés dans le front) | Ajout | P3 | calcul interne | interne | L’agent MCP ne voit ni RSI, ni MACD, ni moyennes mobiles. |
| Métadonnées : première cotation, place, fuseau (history_metadata) | Ajout | P3 | non officiel | yfinance | Vient avec history, sans appel de plus. |

#### Fondamentaux

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Comptes IFRS des émetteurs étrangers (ifrs-full) | Ajout | P1 | officiel | SEC companyfacts | RIO renvoie 404 aujourd’hui ; les faits sont déjà dans le cache. |
| Postes manquants : intérêts, impôt, D&A, SBC, dette CT, actions diluées, dividendes versés, rachats, R&D, goodwill, stocks, créances | Ajout | P1 | officiel | SEC companyfacts | Débloque le DCF et les ratios de solidité. Même fichier, coût réseau nul. |
| Trimestriel et TTM américains (faits 10-Q + TTMCalculator) | À arbitrer | P1 | officiel | SEC · edgartools | La doctrine exclut les faits hors rapports annuels (erreurs ×1000 du DEF 14A). À rouvrir avec un filtre 10-Q strict. |
| TTM hors US (ttm_income_stmt, ttm_cashflow) | Ajout | P1 | non officiel | yfinance | Testé sur RIO.L : fonctionne là où la SEC ne répond pas. |
| Historique du nombre d’actions (get_shares_full, dei) | Ajout | P1 | non officiel | yfinance · SEC | AAPL : 420 points depuis 2015. Base des multiples historiques et de la dilution. |
| Rapports 20-F / 6-K et conversion de devise (TwentyF, SixK, CurrencyConverter) | Ajout | P2 | officiel | edgartools | Couvre RIO et les émetteurs étrangers. |
| États comparables sur plusieurs périodes (XBRLS) | À arbitrer | P3 | officiel | edgartools | La doctrine a écarté la standardisation edgartools, qui coupe la série d’Apple en 2019. |
| Chiffre d’affaires par segment et par zone | Ajout | P3 | officiel | SEC Financial Statement and Notes · by_dimension | Trou coûteux : les axes sont propres à chaque émetteur. |

#### Valorisation

Existant : 4 cartes (valorisation, rentabilité, solidité, dividendes).

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| ROIC, dette/EBITDA, couverture des intérêts calculés depuis le XBRL | Remplace | P1 | calcul interne | SEC + interne | Ces trois cases sont vides via yfinance : seule la forme FMP les remplissait. |
| Clés .info normalisées : EV, EBITDA, FCF, dette totale, trésorerie, flottant | Ajout | P2 | non officiel | yfinance | Présentes dans /profile en brut, jamais exploitées. |

##### Valeur intrinsèque · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Bêta calculé par régression (R², bêta ajusté de Blume) | Remplace | P1 | calcul interne | OHLCV + indice | Remplace le bêta brut de yfinance, non contrôlable. |
| Coût du capital (WACC) : taux 10 ans, coût de la dette, prime de risque affichée | Ajout | P1 | officiel | FRED DGS10, DBAA, BAA10Y | Taux d’actualisation cohérent ; la prime de risque est une hypothèse, montrée comme telle. |
| DCF FCFF 2 ou 3 étapes, scénarios bas / central / haut | Ajout | P1 | calcul interne | méthode AnalystPrep, Forage | Valeur intrinsèque et marge de sécurité. |
| DCF inversé : croissance implicite dans le cours | Ajout | P1 | calcul interne | méthode FAST Graphs, Forage | Dit ce que le marché anticipe ; moins fragile que le DCF direct. |
| Croissance durable g = ROE × taux de rétention | Ajout | P2 | calcul interne | méthode AnalystPrep | Borne réaliste de la croissance saisie dans le DCF. |
| Taux sans risque euro pour les lignes européennes | Ajout | P2 | officiel | BCE courbe YC | AIXA et les valeurs européennes s’actualisent au taux euro. |
| DDM (Gordon, 2 étapes) et residual income | Ajout | P3 | calcul interne | méthode AnalystPrep | Utile pour les titres de rendement et les financières. |

##### Valorisation relative · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Bandes historiques de P/E, P/FCF, EV/EBITDA | Ajout | P2 | calcul interne | prix × actions × XBRL | Cher ou bon marché par rapport à sa propre histoire. |
| Comparables des pairs : médiane, prime ou décote | Ajout | P2 | calcul interne | /peers existant | Réutilise la table universe, sans appel externe. |
| Percentiles sectoriels d’un indicateur (API frames) | Ajout | P2 | officiel | SEC frames | Un concept pour toutes les sociétés sur une période. |
| Pairs alternatifs « les gens regardent aussi » | Ajout | P3 | non officiel | Yahoo recommendationsbysymbol | AIXA.DE → WAF.DE, EVT.DE, JEN.DE, IFX.DE : pairs hors US. |
| Multiples justifiés (P/E, P/B) | Ajout | P3 | calcul interne | méthode AnalystPrep | Multiple cohérent avec la croissance et le ROE. |

#### Qualité · nouveau

Nouvel onglet.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| DuPont à 3 et 5 facteurs | Ajout | P1 | calcul interne | XBRL + méthode AnalystPrep | D’où vient le ROE : marge, rotation ou levier. |
| ROIC contre WACC (écart de création de valeur) | Ajout | P1 | calcul interne | XBRL + FRED | Premier critère d’un avantage durable à 3-10 ans. |
| Piotroski F-score (9 critères) | Ajout | P1 | calcul interne | XBRL | Solidité et tendance ; aussi utilisable en filtre. |
| Altman Z et Z″ (non-industriels) | Ajout | P1 | calcul interne | XBRL + capitalisation | Risque de faillite. |
| Beneish M-score et accruals de Sloan | Ajout | P2 | calcul interne | XBRL | Alerte sur la qualité des bénéfices (seuil −1,78). |
| Auditeur et attestation du contrôle interne | Ajout | P2 | officiel | edgartools AuditorInfo | Tiré du XBRL du dépôt. |
| Dilution à venir : programme ATM, enregistrement S-3 | Ajout | P2 | officiel | edgartools Prospectus424B | Signal utile sur les petites capitalisations. |
| Lettres de commentaires de la SEC (CORRESP) | Ajout | P3 | officiel | SEC | Alerte comptable précoce. |

#### Halal · nouveau

Nouvel onglet ; la route /halal existe mais n’est affichée nulle part.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Statut manuel : verdict, source, date, péremption | À afficher | P1 | calcul interne | /halal existant | Déjà codé et servi en MCP, absent du front. |
| Ratios AAOIFI mesurés, sans verdict : dette / cap. moyenne 36 mois, trésorerie et placements / cap., créances / actif, revenus d’intérêts / CA | À arbitrer | P1 | calcul interne | XBRL + capitalisation | La doctrine l’interdit aujourd’hui (« un chiffre calculé passerait pour mesuré ») ; l’audit propose la mesure sans verdict. À trancher. |
| Présence dans les fonds islamiques US (SPUS, HLAL, UMMA, Amana) | Ajout | P2 | officiel | SEC N-PORT | Un signal « détenu par des fonds charia », jamais un verdict. |
| Montant de purification des dividendes | À arbitrer | P3 | calcul interne | — | Interdit aussi par la doctrine, et aucune source gratuite ne donne la part de revenus non conformes. |

#### Smart Money

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Plans de cession 10b5-1 et valeur nette par transaction | Ajout | P1 | officiel | edgartools TransactionSummary | Distingue une vente programmée d’une vente discrétionnaire. |
| Initiés et détenteurs hors US : major_holders, insider_purchases, insider_roster_holders | Ajout | P2 | non officiel | yfinance | Le Form 4 ne couvre que les US. **Fiche corrigée le 24/10/2026** : « get_major_holders est déjà écrit » se lisait comme « déjà dans le back ». Mesuré : **0 occurrence dans tout le dépôt**. La méthode existe côté yfinance, elle n’est branchée nulle part ici — la feuille coûte une implémentation entière, pas un branchement. |
| Accumulation d’un bloc 13D/G (comparaison au dépôt précédent) | Ajout | P2 | officiel | edgartools | Repère un activiste qui monte. |
| Achats nets des initiés sur 6 mois | Ajout | P3 | non officiel | Yahoo netSharePurchaseActivity | **ÉCARTÉ SUR MESURE le 24/10/2026.** « Utile hors US » est **mesuré faux sur 7 tickers hors US sur 7** : `netSharePurchaseActivity` rend `Purchases 0 / 0 transaction` et `Sales <NA>`, et lève sur VOXR.DE — Yahoo dérive cette synthèse des Form 4, absents hors US. Sur US, doublon de `net_shares`/`net_value` déjà servis sur 180 j (= 6 mois), **et doublon qui compte autre chose** : 83 987 actions « achetées » sur EOG contre 0 en open-market. Voir `docs/smart-money-10b5-1.md` §3. |
| Drapeaux d’anomalie des Form 144, Forms 3 et 5 | Ajout | P3 | officiel | edgartools | **ÉCARTÉ SUR MESURE le 24/10/2026.** Sur 730 j, la fenêtre maximale de l’endpoint : **2 Form 5** (0,13 % des 1 563 Form 4, un seul émetteur, un seul initié) et **17 Form 3 portant 0 transaction**. edgartools 5.49 n’expose aucun des cinq champs d’anomalie du schéma. Le volet Form 144 « annoncé vs exécuté » est la jointure déjà refusée. Voir `docs/smart-money-10b5-1.md` §4. |
| Défauts de livraison (fails-to-deliver) | Ajout | P3 | officiel | SEC | Complète le short interest FINRA. |
| Volumes échangés hors bourse (ATS, hebdomadaire) | Ajout | P3 | officiel | FINRA OTC | Publié avec 2 à 4 semaines de retard. |

#### Gouvernance

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Politique de trading des initiés, attributions proches d’une info privilégiée, TSR des pairs, courses aux procurations | Ajout | P3 | officiel | edgartools DEF 14A | Champs non lus du même document. audit_fees et beneficial_ownership restent exclus (doctrine). |
| Résultats de vote en assemblée (8-K 5.07) | Ajout | P3 | officiel | SEC | Parsing de texte, effort moyen. |

#### Analystes

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Estimations CA et BPA (earnings_estimate, revenue_estimate) | Remplace | P1 | non officiel | yfinance | La carte actuelle lit FMP, refusé sur les lignes du portefeuille. Fonctionne sur RIO.L. |
| Historique des révisions d’estimations | À afficher | P1 | calcul interne | table analyst_estimates_snapshot | Déjà capturé en base, servi par aucune route. |
| Relèvements et abaissements datés, par courtier | Remplace | P1 | non officiel | yfinance upgrades_downgrades | Remplace FMP grades-consensus, vide. 969 lignes pour AAPL. |
| Objectif de cours médian | Remplace | P2 | non officiel | yfinance analyst_price_targets | Plus robuste que la moyenne lue dans .info. |
| Croissance attendue du titre contre l’indice | Ajout | P2 | non officiel | yfinance growth_estimates | Entrée du DCF, y compris hors US. |
| Estimations forward pluriannuelles (fourchette, nombre d’analystes) | Ajout | P3 | scraping | Seeking Alpha | Anti-robot agressif : risque élevé depuis Railway. |

#### Résultats & Calendrier

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Dates ex-dividende et de paiement ; 3e source pour les dates de résultats | Ajout | P1 | non officiel | yfinance calendar | Aide à trancher les 34 désaccords sur 63 entre les deux routes actuelles. |
| Croissance du dividende, couverture par le FCF, rendement actionnaire (dividendes + rachats), dilution | Remplace | P1 | calcul interne | XBRL + dividendes | La croissance est aujourd’hui calculée dans le front seulement. |
| Historique propre des surprises, profondeur 10 ans | Remplace | P2 | scraping | yfinance earnings_history, get_earnings_dates(40) | Remplace les 12 lignes actuelles, dont la forme diffère de FMP. |
| Guidance et réconciliation non-GAAP du communiqué de résultats | Ajout | P2 | officiel | edgartools EightK → EarningsRelease | Le vrai manque du module résultats, avant les transcripts. Parsing heuristique. |
| Communiqués des émetteurs étrangers (6-K) | Ajout | P3 | officiel | edgartools SixK | Équivalent du 8-K pour RIO. |

#### News & Filings

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Liste des dépôts et recherche plein texte | À afficher | P1 | officiel | /filings, /filings/search | Routes codées, non câblées dans le front. |
| Recherche filtrée par formulaire, item et dates | Remplace | P2 | officiel | SEC EFTS | La recherche actuelle envoie la requête brute, sans filtre. |
| Actualités hors US en repli | Ajout | P3 | scraping | yfinance get_news | Finnhub ne couvre que les US. |
| Sections du 10-K : activité, facteurs de risque, MD&A | À arbitrer | P3 | officiel | edgartools TenK | La doctrine n’accepte qu’une forme réduite (volume de l’Item 1A + lien). |

#### Risque · nouveau

Nouvel onglet ticker.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Volatilité GARCH (carte existante, déplacée ici) | À afficher | P2 | calcul interne | /volatility existant | Regroupe les mesures de risque au même endroit. |
| VaR et CVaR historiques | Ajout | P1 | calcul interne | OHLCV existant | Perte extrême probable. |
| Volatilité implicite et chaîne d’options | Ajout | P2 | non officiel | yfinance option_chain · Cboe | Mesure de risque seulement ; aucune option détenue. |
| Cônes de volatilité réalisée | Ajout | P3 | calcul interne | méthode OpenBB | **Back livré (#157)**, front à faire. Distribution de la volatilité réalisée glissante (min/p25/médiane/p75/max), valeur courante et son percentile, par fenêtre. Seuil en fenêtres NON CHEVAUCHANTES (`k = 5`, part recouvrante ≤ 25 %) et non les 1 000 séances de `/volatility` : un cône n'estime aucun paramètre. TTAN sert 5 fenêtres sur 8 là où son GARCH est entièrement `null`. Quotidien seul (3,05 % des seaux hebdo de RIO.L portent une ouverture orpheline), close-to-close seul (20,07 % des séances de RIO.L ont `High == Low`), devise de cotation sans conversion, payload 7,3 à 7,6 Ko. Aucun verdict. |
| Profil de volatilité intrajournalier (saisonnalité horaire) | Ajout | P3 | calcul interne | /ohlcv 1hour (back #167) · Andersen & Bollerslev 1997 | Volatilité moyenne par heure de séance, mesurée sur les barres horaires déjà servies : elle dit à quelle heure un titre bouge le plus, pas dans quel sens. Mesuré dans deux vidéos indépendantes : la saisonnalité de la volatilité tient hors échantillon, les biais de direction calendaires non. Profondeur limitée à 5 mois, comme l’horaire servi. |

### Portefeuille

Onglets Portefeuille et Watchlist ; un sous-onglet Benchmark à créer.

#### Portefeuille

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Bêta, Sharpe, Sortino, Treynor, ratio d’information, tracking error, alpha, Calmar contre ISDW | Ajout | P1 | calcul interne | séries /benchmark + FRED | Rendement ajusté du risque ; les séries sont déjà chargées. |
| Drawdown maximal du portefeuille | Ajout | P1 | calcul interne | /history existant | Trou n°19 de l’audit. |
| VaR et CVaR du portefeuille | Ajout | P1 | calcul interne | covariance /risk existante | S’appuie sur la matrice déjà calculée. |
| Calendrier des dividendes à venir | Ajout | P1 | non officiel | yfinance calendar | Dates ex-dividende et de paiement par ligne. |
| Rendement pondéré par le temps (TWR) et MIRR, à côté du XIRR | Ajout | P2 | calcul interne | transactions | Isole la performance de gestion de l’effet des versements. |
| Contribution de chaque ligne au risque | Ajout | P2 | calcul interne | corrélations + volatilités /risk, covariance RECONSTRUITE | Repère les concentrations cachées. **Mesuré le 2026-10-10 : `/risk` ne sert AUCUNE covariance** — il sert `correlation` et `volatility_daily_pct_by_ticker`, et `cov_ij = ρ_ij × σ_i × σ_j` la reconstruit exactement (écart ≤ 2,2e-19). Zéro appel réseau. Le piège : les σ du bloc sont sur les séances INTERSECTÉES, pas sur la fenêtre propre des lignes — écart mesuré de −12,07 à +11,05 points annualisés. Voir `docs/portfolio-risk-contribution.md`. |
| Stress tests historiques (2008, 2020, 2022) | Ajout | P2 | calcul interne | OHLCV long | Impact d’un krach connu sur le portefeuille actuel. |
| Change officiel H.10 en repli du spot yfinance | À arbitrer | P2 | officiel | FRED DEXUSEU | La doctrine refuse une troisième source de change ; ici c’est un repli, pas un taux affiché. |
| Régression Fama-French 5 facteurs + momentum | À arbitrer | P3 | officiel | Ken French (via OpenBB) | Écartée par la doctrine (« 4 lignes seulement »). |
| Projection Monte Carlo des versements DCA | À arbitrer | P3 | calcul interne | méthode MIT 18.S096 | La doctrine refuse le backtest DCA (biais de survie). |

#### Watchlist

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Panneau calendrier des résultats | À afficher | P1 | calcul interne | /watchlist/calendar | Route codée et servie en MCP, non affichée. |
| Prochains résultats, BPA forward et état de séance en un appel | Ajout | P2 | non officiel | Yahoo /v7/finance/quote | 81 clés par titre, en lot. |
| Alertes de nouveaux dépôts SEC | Ajout | P2 | officiel | SEC flux Atom / RSS XBRL | Quasi temps réel sur les titres suivis. |

#### Benchmark · nouveau

Nouveau sous-onglet.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Composition d’ISDW : principales positions, poids sectoriels, frais | Ajout | P1 | non officiel | yfinance funds_data | **Back livré (#144)**, front à faire. Top 10 = 36,43 % du fonds, 11 secteurs, frais en fraction ; encours et multiples refusés avec leur mesure. |
| Écarts sectoriels portefeuille contre ISDW | Ajout | P1 | calcul interne | funds_data + exposition existante | **Back livré (#144)**, front à faire. 11 secteurs énumérés, correspondance Yahoo↔GICS par table explicite, aucun verdict. |
| Attribution de performance (Brinson) | Ajout | P3 | calcul interne | méthode AnalystPrep L3 | Poids de l’indice approximés. |
| Frais et performances des ETF halal US | Ajout | P3 | officiel | SEC N-CSR, 497K | Comparaison entre véhicules charia. |

### Marchés

Existant : Indices, Forex, Matières premières. 5 sous-onglets à créer.

#### Indices · Forex · Matières

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Prix spot officiels : WTI, Brent, gaz, cuivre, minerai de fer | Ajout | P2 | officiel | FRED · FMI | Recoupe les futures yfinance ; pertinent pour RIO et EOG. |
| État des séances par région | Ajout | P3 | non officiel | yf.Market | Ouvert ou fermé, sans table de jours fériés. |

#### Secteurs · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Poids, leaders, meilleures croissances et ETF par secteur et industrie | Ajout | P1 | non officiel | yf.Sector, yf.Industry | 11 secteurs, 50 leaders chacun ; univers US. |
| Médianes sectorielles des fondamentaux | Ajout | P2 | officiel | SEC frames | Agrégats pour tout le marché, sans dimension. |
| Performance et valorisation par secteur et industrie | Ajout | P3 | scraping | Finviz | Exposé aux blocages et aux changements de HTML. |

#### Volatilité · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Structure par terme des futures VIX, SKEW, instantané des indices | Ajout | P2 | non officiel | Cboe (JSON du CDN) | Absent du terminal ; stable dans les faits mais non documenté. |
| VIX sur longue période | Ajout | P2 | officiel | FRED VIXCLS | Historique officiel du VIX déjà affiché en direct. |

#### Valorisation du marché · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| CAPE de Shiller, P/E et rendement du S&P depuis 1871 | Ajout | P2 | scraping | multpl | Un appel par mois : contexte de valorisation de long terme. |
| Profits des entreprises (NIPA) | Ajout | P3 | officiel | FRED CP, CPATAX | Agrégat des bénéfices américains. |

#### Positionnement · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Positions des spéculateurs sur les futures : indices, taux, pétrole, métaux | Ajout | P1 | officiel | CFTC COT | Marqué « à prendre » par la doctrine, jamais fait ; 75,8 % du portefeuille est adossé aux matières. |
| Positions des primary dealers | Ajout | P3 | officiel | NY Fed | Hebdomadaire, sans clé. |

#### Mouvements du jour · nouveau

Secondaire.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Hausses, baisses, plus actifs, plus shortés | Ajout | P3 | non officiel | Yahoo écrans prédéfinis | US seulement ; peu utile à 3-10 ans. |

#### IPO & splits · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Calendrier des introductions en bourse | À afficher | P2 | officiel | /markets/ipo-calendar (Finnhub) | Route codée, non affichée. |
| Splits à venir, monde | Ajout | P3 | non officiel | Yahoo visualization | Point d’accès interne : repli silencieux. |

### Macro

Existant : bandeau de situation, politique monétaire, courbe, inflation, activité (14 séries FRED, 6 BCE).

#### Courbe & taux réels

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Courbe complète 1 mois → 30 ans et écart 10 ans − 3 mois | Ajout | P1 | officiel | FRED DGS1MO…DGS20, T10Y3M | Le 10 ans − 3 mois est le meilleur signal de récession de la courbe. |
| Taux réels et points morts d’inflation | Ajout | P1 | officiel | FRED DFII5/10/30, T5YIE, T10YIE, T5YIFR | Actualisation des valorisations, anticipations d’inflation. |
| Taux directeurs quotidiens : EFFR, SOFR, IORB, fourchette Fed, DFR BCE | Ajout | P2 | officiel | FRED · NY Fed | FEDFUNDS actuel est mensuel. |
| Courbe des taux zone euro, Bund 10 ans | Ajout | P2 | officiel | BCE YC `SV_C_YM` · Bundesbank BBSIS | **Back livré (#174)**, front à faire. La BCE ne publie aucune courbe euro cotée : seul un Svensson en capitalisation continue (`SV_C_YM`), désormais nommé dans le payload. Deux variantes de notation servies (AAA et toutes notations, **71,93 pb** d’écart à 10 ans, 773 octets chacune donc aucun arbitrage de budget) ; `G_N_W` écarté sur trois mesures (deux maturités et son propre calendrier). Zéro-coupon `SR_` retenu contre `PY_` (coût borné à 2,81–6,51 pb), `IF_` écarté (47 pb). Écarts 10 ans − 2 ans et 10 ans − 3 mois recalculés, **38/38** concordants avec les séries officielles — et `SRS_*` manque dans `G_N_C`, donc le recalcul est la seule option uniforme. Profondeur 2004-09-06, une seule séance par courbe, `missing_tenors` nommés. Registre de courbe SÉPARÉ de `EcbClient.SERIES` : y ranger les 22 clés aurait fait passer le tableau de bord zone euro de 7 à 29 appels sortants. Bund en SDMX-JSON 1.0 (tout sous `data`), hôte distinct avec son propre limiteur, lu à l’`as_of` de la courbe. |
| Prime de terme | Ajout | P3 | officiel | FRED THREEFYTP10 | Modèle Kim-Wright. |

#### Crédit · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Écarts de crédit IG, BBB, CCC, émergents, HY euro | Ajout | P1 | officiel | FRED ICE BofA | 3 ans d’historique maximum depuis avril 2026 (licence ICE). |
| Rendements Moody’s BAA / AAA et écarts au 10 ans | Ajout | P1 | officiel | FRED DBAA, DAAA, BAA10Y | Historique long, compense la limite ICE ; coût de la dette du WACC. |
| Durcissement du crédit bancaire et encours de crédit | Ajout | P2 | officiel | FRED SLOOS, H.8 | Indicateur avancé des défauts et de l’investissement. |

#### Liquidité · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Liquidité nette : bilan Fed − compte du Trésor − reverse repo, réserves | Ajout | P1 | officiel | FRED WALCL, WTREGEN, RRPONTSYD, WRESBAL | Moteur des marchés actions à moyen terme. |
| Portefeuille de titres de la Fed (SOMA) | Ajout | P3 | officiel | NY Fed | Détail du bilan, hebdomadaire. |

#### Cycle & récession · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Règle de Sahm, probabilité de récession, dates NBER | Ajout | P1 | officiel | FRED SAHMREALTIME, RECPROUSM156N, USREC | Complète le signal de récession du bandeau. |
| Inscriptions au chômage, créations d’emplois, offres et démissions (JOLTS) | Ajout | P1 | officiel | FRED ICSA, CCSA, PAYEMS, JTSJOL, JTSQUR | ICSA est hebdomadaire : l’emploi en quasi temps réel. |
| Production industrielle, utilisation des capacités, commandes de biens d’équipement | Ajout | P2 | officiel | FRED INDPRO, TCU, NEWORDER | Remplace le PMI ISM, absent de FRED depuis 2016. |
| Estimation du PIB en temps réel | Ajout | P2 | officiel | FRED GDPNOW | Fed d’Atlanta. |
| Indicateurs avancés OCDE par pays | Ajout | P2 | officiel | OCDE CLI | Débit limité par IP : cache obligatoire. |
| Sentiment des ménages | Ajout | P3 | officiel | FRED UMCSENT | Publié avec un décalage (licence). |

#### Stress financier · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Conditions financières et stress | Ajout | P1 | officiel | FRED NFCI, ANFCI, STLFSI4 | Régime de risque, hebdomadaire. |

#### Énergie & commerce mondial · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Rapport hebdomadaire pétrole, perspectives à court terme | Ajout | P2 | officiel | EIA (clé gratuite) | Marqué « à prendre » par la doctrine ; EOG en dépend. |
| Trafic des détroits et des ports | Ajout | P3 | officiel | FMI PortWatch | Quotidien ; flux du commerce mondial. |

#### Calendrier macro · nouveau

Remplace l’entrée « Calendrier » désactivée de la barre latérale.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Dates de publication officielles (CPI, emploi, PIB…) | Ajout | P1 | officiel | FRED releases/dates | Calendrier à venir, sans consensus. |
| Consensus, réel et précédent, tous pays | Ajout | P2 | non officiel | Yahoo visualization | 575 événements testés ; point d’accès interne, repli silencieux. |

#### Exploration · nouveau

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Recherche libre de séries FRED | Ajout | P2 | officiel | FRED series/search | Surtout utile à l’agent MCP. |
| Valeurs telles que publiées à l’époque, ampleur des révisions | Ajout | P3 | officiel | ALFRED | Évite les biais de relecture. |

### Screener

Existant : univers ~112 k titres, 9 ratios pré-calculés.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Capitalisation en montant et dette / capitalisation | Ajout | P1 | officiel | SEC frames × prix | La capitalisation n’est aujourd’hui qu’une catégorie texte. |
| Deuxième source, monde : 85 critères gratuits en FILTRE (dette nette/EBITDA, levier, rentabilité, secteur, région) | Ajout | P1 | non officiel | yf.screen | Présélection charia hors US. **Mesuré le 2026-10-04 : 85 critères et non ~190, et ce sont des FILTRES — l'endpoint ne rend aucune valeur de critère.** Le bug `netepsbasic`/`netepsdiluted` est une virgule manquante dans `yfinance.const` : le nom collé n'est pas refusé, il est IGNORÉ en silence et la réponse s'élargit au périmètre entier. Voir `docs/phase0/global-screener.md`. |
| Scores Piotroski et Altman en filtre | Ajout | P2 | calcul interne | XBRL | Réutilise les calculs de l’onglet Qualité. |
| Achats groupés d’initiés sur tout le marché | Ajout | P2 | officiel | SEC Insider Transactions Data Sets | Sans les 10 s par titre du Form 4. |
| Classement SIC et Fama-French | Ajout | P3 | officiel | SEC submissions, edgartools | Complète le GICS approximé. |

### Actualités · nouveau

Nouvelle page : le terminal n’a aucun flux marché général.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Actualités générales du marché | Ajout | P1 | officiel | Finnhub /news?category=general | Clé gratuite déjà en place. |
| Flux CNBC : Top News, Economy, Earnings, Market Insider | Ajout | P2 | non officiel | CNBC RSS | RSS publié pour la syndication ; titres et liens seulement, cache 30-60 min. |
| Documents du FOMC | Ajout | P3 | officiel | Federal Reserve | Communiqués et minutes. |

### Outils · nouveau

Nouvelle page.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Simulateur d’objectif : valeur future, mensualité, durée | Ajout | P3 | calcul interne | méthode Exceljet FV, PMT, NPER | Saisie libre, sans donnée externe. |

### Agent MCP

Existant : 46 outils en lecture seule.

| Élément | Type | P | Fiabilité | Source | Pourquoi |
|---|---|---|---|---|---|
| Un outil par nouvelle route, mêmes règles (lecture seule, 200 Ko) | Ajout | P1 | calcul interne | interne | L’agent doit voir ce que voit le front. |
| OHLCV hebdomadaire et mensuel | Remplace | P1 | non officiel | yfinance | Aujourd’hui plafonné à ~4 ans en quotidien. |
| Indicateurs dérivés : drawdown, bêta, force relative, VaR | Ajout | P1 | calcul interne | interne | Trou n°9 de l’audit. |
| Outil multi-tickers (comparaison, watchlist) | Ajout | P2 | calcul interne | interne | Trou n°12 de l’audit. |

## Écartés

- **FMP, Intrinio, Benzinga, Trading Economics, Tradier, Biztoc** — Payants ou inutilisables gratuitement.
- **OpenBB installé en bloc** — FastAPI épinglé à 0.136.3 et build automatique dans site-packages : reprendre ses URL à la place.
- **Modules SEC, FRED, BCE et short interest FINRA d’OpenBB** — Doublons ; le module SEC envoie un User-Agent factice.
- **Tiingo, Alpha Vantage** — Quotas faibles, doublons de TwelveData et yfinance.
- **Stockgrid, WSJ, TMX, Deribit, Congress.gov** — Trop fragiles ou hors sujet pour des actions halal à long terme.
- **ESG Yahoo (sustainability)** — Mort : le point d’accès renvoie 404.
- **Yahoo : recommendations_summary, actions, sec_filings, capital_gains** — Doublons ou vides.
- **Yahoo : flux temps réel, tendances, insights** — Inutile à 3-10 ans, pauvre hors US, ou réservé au premium.
- **Cotations et graphiques CNBC** — Doublons de Yahoo ; les CGU interdisent la collecte automatique. Au mieux un repli pour le 10 ans en direct.
- **Wilshire 5000, USSLIND, TEDRATE, ISM** — Retirés ou absents de FRED.
- **Transcripts de conférences de résultats** — Aucune source gratuite.
- **Financial Statement Data Sets** — Redondant avec companyfacts.zip.
- **Form D, Reg A, crowdfunding, N-MFP, N-CEN, MIDAS** — Sans intérêt pour des actions cotées à long terme.
- **Fonctions obligataires Exceljet (PRICE, YIELD, DURATION)** — Le terminal ne suit pas d’obligations.
- **Optimisation moyenne-variance, risk parity, ARIMA** — Optimiseurs refusés par la doctrine ; ARIMA peu utile pour choisir des titres.

## Sources de formation

- **AnalystPrep** — Notes publiques CFA/FRM : DCF, DDM, residual income, DuPont, Beneish, Altman, VaR, ratios de performance.
- **MIT OpenCourseWare** — 15.401, 15.433, 18.S096 : CAPM, bêta, facteurs, VaR, volatilité, Monte Carlo.
- **Forage** — Simulations JPMorgan, Citi, BofA, Goodbody : fiche synthèse, DCF à scénarios, comparables.
- **Exceljet** — XIRR, XNPV, MIRR, FV/PMT/NPER, SLOPE/RSQ pour le bêta.
- **Reasoned** — Non identifié : reasoned.ai est un domaine à vendre. Piste la plus proche : la newsletter Substack « Reasoned Speculations », sans outil. Lien à fournir.
- **Patrick Boyle** — Rappel : analyser ses vidéos avec claude-watch (thèmes : bulles, rachats, fraudes comptables, liquidité, volatilité).
