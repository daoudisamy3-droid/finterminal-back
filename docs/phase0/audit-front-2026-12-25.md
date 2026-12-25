# Audit d'affichage du front FinTerminal — 25/12/2026

Lignes de la file : F163 à F171 (`docs/chantiers.md`, bloc Front).

Front relu : `finterminal-front` main `0e33952` (21/12). Back de référence : main `65c132f1`, annoté par l'audit des unités.
Méthode : 6 relecteurs (adaptateurs ×2, portefeuille, macro et marchés, fiche action, reste), lecture seule ; puis 6 vérificateurs adverses, un par zone, chargés de démolir chaque constat. 74 constats signalés, 73 gardés (1 réfuté : « TWR annualisé — », le back sert toujours `annualized: true`), 3 nouveaux trouvés en vérifiant. Les doublons entre zones sont rangés dans la même ligne.

## Mesuré en production (MCP, 25/12)
- **NVO** : `/profile` sort de FMP avec `currency: USD`, sans `financialCurrency` ; `/fundamentals` (Yahoo) sert les comptes en DKK. Défaut grave F163 confirmé.
- **NVO dividendes** : servis aujourd'hui par yfinance (déjà ajustés des divisions) ; la croissance sur 5 ans faussée par `dividend` brut (voie FMP) est donc latente. Classée moyen.

## Ce qui a été trouvé juste
Aucune fraction lue comme pourcentage sur le portefeuille ; aucune conversion de devise faite à tort côté front ; `api.js` et les hooks ne transforment aucune erreur en tableau vide ; le statut halal n'affiche jamais « conforme » sur une donnée manquante ; unités du screener (y compris les bornes saisies) conformes au back ; variations de taux en points justes, sens EUR/USD juste.

## Les constats

| Constat | Gravité | Atteignabilité | Ligne | Défaut |
|---|---|---|---|---|
| Z5-1 | grave | atteint | F163 | Les comptes d'un titre étranger coté aux États-Unis (NVO) s'affichent en dollars alors qu'ils sont en couronnes danoises |
| Z1-2 | moyen | atteint | F163 | Valorisation (résultat résiduel) : les fonds propres par action et le BPA prévu d'un ADR prennent le « $ » de la cotation, alors qu'ils sont dans la devise des comptes (NVO en portefeuille) |
| Z1-3 | moyen | latent | F163 | Estimations des analystes (chemin Yahoo) : le chiffre d'affaires prévu prend la devise du BPA, et la note la présente comme la « devise de publication des comptes » |
| Z1-1 | moyen | atteint | F164 | Présélection mondiale : le bénéfice par action et l'actif net par action des titres de Londres et de Johannesburg sont étiquetés en pence au lieu de livres (100 fois trop petits) |
| Z5-2 | moyen | atteint | F164 | Les ratios retirés par le back pour devises mélangées s'affichent « — » sans raison, et l'en-tête donne une fausse raison |
| Z2-1 | moyen | latent (mesuré NVO : voie yfinance) | F165 | Croissance du dividende sur 5 ans faussée par les divisions d'actions (titres US servis par FMP) |
| Z2-2 | moyen | atteint | F165 | La colonne « Δ vs N-1 » compare au versement précédent, pas à celui d'il y a un an |
| Z6-1 | moyen | atteint | F165 | La colonne « Δ vs N-1 » des dividendes compare souvent au versement précédent, pas à celui de l'an dernier |
| Z6-3 | moyen | atteint | F165 | « Dernier dividende versé · Versé » s'affiche dès la date de détachement, avant le paiement |
| Z1-4 | moyen | atteint | F166 | Macro, carte « Croissance PIB » : un glissement annuel (zone euro) est posé à côté d'un trimestre annualisé (États-Unis) sans que l'écran le dise |
| Z4-1 | moyen | atteint | F166 | Les écarts de taux et les spreads de crédit sont affichés en « % » alors que ce sont des points, et la même page montre le même écart en « pt » |
| Z4-3 | moyen | atteint | F166 | La carte « Croissance PIB » met côte à côte deux mesures différentes : glissement annuel en zone euro, rythme trimestriel annualisé aux États-Unis |
| Z4-2 | moyen | atteint | F167 | La position de l'EUR/USD dans sa plage d'un an est écrite à l'envers (« 85 % du haut » quand le cours est près du plus haut) |
| Z2-4 | moyen | latent | F168 | La courbe de valeur du portefeuille plonge sans marque quand une ligne n'est pas valorisée |
| Z3-1 | moyen | atteint | F168 | Sur l'accueil, la carte d'une position met un pourcentage « hors change et hors dividendes » à côté d'un montant « change et dividendes compris », sans le dire |
| Z5-3 | moyen | atteint | F169 | Le tableau de performance donne pour « prix » des cours corrigés des dividendes, sans le dire |
| Z5-4 | moyen | atteint | F169 | « 3 ans » et « 5 ans » affichent la performance depuis la première séance quand l'historique est plus court |
| Z2-3 | moyen | atteint | F170 | « Prochains résultats » : BPA et chiffre d'affaires estimés vides pour les titres US |
| Z1-5 | faible | incertain | F163 | Dates clés : « CA attendu » est étiqueté dans la devise des comptes, alors que l'estimation Yahoo est dans la devise du consensus |
| Z1-6 | faible | incertain | F163 | Estimations FMP : la devise de repli est celle de la cotation, alors que les prévisions suivent la devise des comptes |
| Z5-11 | faible | incertain | F163 | Les estimations FMP sans devise reçoivent la devise de cotation, pas celle des comptes |
| Z2-N1 | faible | atteint | F165 | NOUVEAU |
| Z5-6 | faible | latent | F165 | Sur la voie FMP, la croissance du dividende sur 5 ans compare des montants d'avant et d'après une division d'actions |
| Z6-4 | faible | latent | F165 | La carte « Prochain dividende » prend le plus lointain quand plusieurs sont annoncés |
| Z6-5 | faible | atteint | F165 | La frise « 90 prochains jours » fait disparaître un détachement ou un versement du jour même |
| Z6-NOUVEAU-1 | faible | atteint | F165 | Fréquence du dividende affichée en anglais brut — CONFIRMÉ |
| Z6-NOUVEAU-2 | faible | atteint | F165 | La frise perd le versement dès que l'ex-div est passé — CONFIRMÉ |
| Z1-13 | faible | atteint | F166 | Valorisation du marché : le rendement du dividende et le rendement des bénéfices du S&P 500 s'affichent sans « % » |
| Z1-14 | faible | latent | F166 | Macro étendue : une variation en milliards de dollars peut s'afficher en « pt » quand le niveau de référence vaut 0 |
| Z4-4 | faible | atteint | F166 | Les dates des séries mensuelles et trimestrielles des tuiles macro s'affichent comme un jour précis (« 01/10/2026 ») |
| Z4-10 | faible | atteint | F166 | Le bandeau Situation appelle « Taux des Fed Funds » une moyenne mensuelle, à côté du taux BCE du jour |
| Z6-7 | faible | atteint | F166 | Valorisation du marché : l'unité servie est lue puis jamais affichée |
| Z4-6 | faible | latent | F167 | La barre de plage d'un an de l'EUR/USD se dessine au plus bas quand la position n'est pas servie |
| Z1-15 | faible | latent | F168 | `formatPercent` : une variation minuscule ou infinie s'affiche avec un signe ou un symbole trompeur (« +0,00 % » en vert, « ∞ % ») |
| Z1-16 | faible | latent | F168 | Frais de courtage : un taux de change absent ferait compter des dollars comme des euros (piège connu, laissé ouvert) |
| Z2-8 | faible | latent | F168 | Fiche fiscale : le reçu et le seuil s'affichent au même pourcentage avec des verdicts opposés |
| Z2-10 | faible | atteint | F168 | Le Treynor du portefeuille s'affiche comme un ratio nu alors que c'est un rendement annuel |
| Z3-2 | faible | latent | F168 | Une ligne dont le dividende n'est pas saisi affiche « — » en P&L total et en dividendes, sans en donner la raison ; un zéro mesuré s'affiche aussi « — » |
| Z3-3 | faible | latent | F168 | La tuile « XIRR annualisé » affiche « — » sans dire pourquoi, alors que le back sert la raison |
| Z3-4 | faible | atteint | F168 | « Dividendes perçus » oublie les dividendes des lignes vendues |
| Z3-5 | faible | ? | F168 | Fonds fictif : une ligne « en attente » affiche dans la colonne Coût le montant proposé, comme si elle avait été achetée |
| Z3-6 | faible | latent | F168 | Le total des frais du registre compte des dollars comme des euros si un taux manque, et un frais inconnu comme zéro |
| Z3-8 | faible | latent | F168 | Fiche fiscale : le rapport « reçu / brut » arrondi à 0,1 % peut afficher la même valeur que le seuil avec le verdict opposé |
| Z2-5 | faible | atteint | F169 | « 3 ans » et « 5 ans » affichent la performance depuis l'introduction en bourse |
| Z5-7 | faible | atteint | F169 | « Croissance du CA sur un an » reste « — » sans dire que Yahoo ne sert plus le chiffre d'affaires |
| Z5-8 | faible | atteint | F169 | L'excès sur la médiane, mesuré en points, est affiché en pourcentage |
| Z5-9 | faible | atteint | F169 | En-tête : une baisse s'écrit « $ -4,82 » et une hausse « +$ 3,33 » |
| Z5-10 | faible | atteint | F169 | « Mis à jour il y a … » disparaît de l'en-tête dès que le cours vient de Yahoo |
| Z1-7 | faible | latent | F171 | Dates clés : l'avertissement servi « paiement avant détachement » n'est jamais affiché |
| Z1-8 | faible | atteint | F171 | Alertes de dépôt : la phrase « il ne dépose pas auprès de la SEC » est fausse pour une cotation hors US d'un émetteur qui dépose des 20-F |
| Z1-9 | faible | latent | F171 | Volatilité implicite par échéance : l'IV du put peut s'afficher sous le strike du call |
| Z1-10 | faible | incertain | F171 | Exclusions : un titre présent deux fois dans la même liste est annoncé « sur 2 listes publiées » |
| Z1-11 | faible | latent | F171 | Fonds islamiques : une petite position détenue s'affiche « 0,00 % de l'actif net » |
| Z1-12 | faible | atteint | F171 | Position CFTC : « publié le … (vendredi) » est affirmé, alors que le back ne sert qu'une date de publication habituelle calculée |
| Z1-17 | faible | atteint | F171 | Agenda : le prix indicatif d'une introduction en bourse est affiché brut, sans devise et avec un point décimal |
| Z2-6 | faible | quasi nulle | F171 | Repli FMP sur `/ratios` : rendement du dividende divisé par 100 et EV/EBITDA présenté comme « EV/Revenue » |
| Z2-7 | faible | atteint | F171 | Deux défauts de date mineurs (exercice clos en ISO brut, détachement du jour masqué) |
| Z2-9 | faible | atteint | F171 | Sections du 10-K : « Volume identique » pour une section qui a changé |
| Z2-11 | faible | latent | F171 | Liste suivie : « raison non servie » sous une volatilité dont le serveur donne la raison |
| Z2-12 | faible | incertain | F171 | Signaux de recherche : le choix « (non renseigné) » du filtre renvoie toujours une liste vide |
| Z3-7 | faible | latent | F171 | Watchlist : la colonne Clôture se trie sur des cours de devises différentes |
| Z4-5 | faible | atteint | F171 | Quand le back refuse les performances 5 jours / 1 mois d'un indice ou d'une paire, la case montre « — » sans dire pourquoi |
| Z4-7 | faible | atteint | F171 | « Perf moyenne jour » et « Meilleur du jour » des indices mélangent des séances de jours différents sans les dater |
| Z4-8 | faible | atteint | F171 | Les prix des matières premières n'ont pas d'unité de quantité, et le cuivre apparaît à deux échelles sans explication |
| Z4-9 | faible | incertain | F171 | Le blé et le maïs sont divisés par 100 d'après leur nom, pas d'après la devise servie |
| Z4-11 | faible | atteint | F171 | La courbe du SKEW (Volatilité) affiche ses dates au format brut « 2026-12-24 » |
| Z4-12 | faible | atteint | F171 | Dans le détail d'un secteur, l'infobulle des courbes quotidiennes n'affiche que le mois |
| Z5-5 | faible | quasi nulle | F171 | Sur la voie de secours FMP de `/ratios`, le rendement du dividende est 100 fois trop petit et l'EV/EBITDA est affiché sous « EV/Revenue » |
| Z6-2 | faible | atteint | F171 | Page d'une industrie : son poids est dit « de son secteur » alors que le back le traite comme une part du marché |
| Z6-6 | faible | atteint | F171 | Des nombres bruts au point anglais au milieu d'écrans en français |
| Z6-8 | faible | atteint | F171 | Fondamentaux sectoriels : la barre de la médiane perd le signe |
| Z6-9 | faible | atteint | F171 | L'abréviation « Bn » pour 1 000 milliards se lit « billion » anglais (facteur 1 000) |
| Z6-10 | faible | latent | F171 | Rail Univers : une position sans valorisation s'affiche « — » sans raison |

Rapports détaillés par zone (chemins front et back, valeurs d'exemple, correctifs proposés) : sur le poste, `dev/finterminal-audit/front_audit/z1.md` à `z6.md` et `v1.md` à `v6.md`.
