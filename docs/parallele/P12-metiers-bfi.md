# P12-1 (R126) — Les métiers de la banque de financement : une taxonomie depuis des sources publiques

**Ce que c'est** : la liste des métiers d'une banque de financement et
d'investissement (BFI), rangés par office, chacun rattaché à une fiche publique
citée, puis mis en face des **seize postes** de l'équipe du fonds
(`docs/postes/matrice-poste-outil.json`). But du lot P12 : voir quels métiers
l'équipe couvre déjà, lesquels lui manquent, et lesquels n'ont rien à y faire.

**Ce que ce n'est pas.** Aucune donnée de l'employeur de Daoudi : ni client, ni
CV, ni nom de personne, ni appel d'offres, ni lecture d'un outil interne
(garde-fous de la ligne R126, maintenus). Aucune offre d'emploi non plus à ce
stade : une offre est éphémère et ses intitulés varient d'une banque à l'autre.
Rien n'est écrit de mémoire : chaque ligne renvoie à une fiche publiée.

## Les trois sources, et ce que chacune peut porter

| source | licence | ce qu'elle apporte | ce qu'elle ne peut pas porter | dépôt |
|---|---|---|---|---|
| Observatoire des métiers de la banque (OMB, la branche) | **tous droits réservés** | le découpage officiel de la profession en familles (12 retenues sur 22) | aucun texte recopié ici ; aucune fiche plus fine qu'une famille | `docs/sources/omb-familles-metiers-2026-12-30.md` |
| ROME 4.0 v63 (France Travail) | Licence Ouverte | 1 923 fiches, 14 330 appellations, définitions recopiables | les métiers de salle des marchés au-delà de trader et middle/back office | `docs/sources/rome-v463-2026-12-30.md` |
| O*NET OnLine (US Department of Labor) | CC BY 4.0 | les fiches que le ROME n'a pas : quant, risque de marché | le vocabulaire français ; l'organisation d'une banque européenne | `docs/sources/onet-2026-12-30.md` |

## Ce que la lecture a établi

1. **Les référentiels publics français ne connaissent pas la salle des marchés
   au-delà du trader.** Sur les 14 330 appellations du ROME : **0** « front
   office », **0** « sales », **0** « risque de marché », **0** « trading »,
   **0** « C++ », **0** « C# », aucune « structuration » en finance. Le quant n'a
   qu'**une** appellation, « Analyste quantitatif en finance », rangée sous
   l'analyste financier (M1201).
2. **Le middle et le back office forment une seule fiche** (C1302), et une
   seconde fiche se contredit : « Opérateur sur marchés financiers » (C1305) a la
   définition d'un trader (« achète et vend des produits financiers ») et pour
   appellations « opérateur back-office » et « opérateur middle-office ». La
   taxonomie suit la définition, pas l'appellation, et le signale.
3. **L'OMB s'arrête à la famille** : douze pages sur douze n'ont aucun lien vers
   une fiche de métier plus fine. Il sert l'ossature, pas le détail.
4. **O*NET comble le quant et le risque de marché**, et sa fiche quant décrit
   aussi ce que la place appelle « IT quant » (« Provide application or
   analytical support to researchers or traders », « Collaborate in the
   development or testing of new analytical software ») et la structuration
   (« quantitative structured solutions »), sans les nommer.
5. **Aucune des trois sources ne nomme le développeur C++ ou C# de salle des
   marchés, ni le support applicatif front office.** Ces deux métiers, cités dans
   la fiche P12, restent sans fiche publique : c'est la place de la section
   « Ce que Daoudi sait », plus bas, et non d'une reconstitution de mémoire.

## La taxonomie

Colonne « poste » : le poste de l'équipe du fonds qui fait **le même travail sur
le portefeuille de Daoudi**. C'est un rapprochement proposé par l'agent, à faire
relire, pas une mesure. « hors champ » : le métier suppose des clients, une
émission de titres ou un bilan de banque, que FinTerminal n'a pas.

### Front office

| métier | ce qu'il fait (fiche citée) | sources | poste de l'équipe |
|---|---|---|---|
| Gérant de portefeuille | « optimise des investissements financiers et gère le rendement de portefeuilles » | ROME C1303, C1304 ; OMB activités de marché | `gerant-principal` |
| Trader | « analyse les marchés financiers pour identifier les opportunités d'achat ou de vente » ; « Make bids or offers to buy or sell securities » | ROME C1301 ; O*NET 41-3031.00 | `fo-trader` |
| Économiste de marché, stratégiste | « analyse et interprète les données financières pour guider les décisions économiques » | ROME M1224 | `fo-strategiste-macro` |
| Analyste financier (recherche actions) | « évalue les performances financières des entreprises pour guider les décisions d'investissement » ; « Evaluate and compare the relative quality of various securities in a given industry » | ROME M1201 ; O*NET 13-2051.00 | `fo-analyste-actions`, `fo-screening` |
| Analyste quantitatif (quant) | « Apply mathematical or statistical techniques to address practical issues in finance » | ROME M1201 (appellation) ; O*NET 13-2099.01 | `fo-quant` |
| Vente (sales) | « Discuss financial options with clients » ; ROME : appellation « Vendeur produits de marchés financiers » sous C1301 | O*NET 41-3031.00 ; ROME C1301 | hors champ (pas de client) |
| Structuration | « quantitative structured solutions for new or expanded markets » ; OMB conseil en opérations et produits financiers | O*NET 13-2099.01 ; OMB | hors champ (pas de produit émis) |
| Conseil en fusion-acquisition, marché primaire | « assiste les entreprises dans leurs opérations de fusion, d'acquisition, de cession » ; « Determine the prices at which securities should be syndicated » | ROME M1219 ; O*NET 13-2051.00 | hors champ |
| Financement de projet, chargé d'affaires entreprises | « gère la recherche et la sécurisation des moyens financiers nécessaires à la réalisation de projets d'envergure » | ROME M1221 ; OMB client entreprise | hors champ |

Deux postes du front n'ont **pas** de métier public en face : `fo-smart-money`
(lecture des initiés et des grands porteurs) et `fo-haussier-baissier` (le débat
contradictoire). Ce sont des angles d'analyse que la place confie à l'analyste
financier, pas des métiers : rien à ajouter, mais rien non plus à citer.

### Middle office : risque, contrôle, conformité

| métier | ce qu'il fait (fiche citée) | sources | poste de l'équipe |
|---|---|---|---|
| Risque de marché (risk manager) | « Track, measure, or report on aspects of market risk for traded issues » ; « values-at-risk calculations » | O*NET 13-2054.00 ; ROME M1228 ; OMB risque | `mo-risque` |
| Analyste crédit | « examine la demande de crédit du client avec le risque financier » ; « Generate financial ratios […] to evaluate customers' financial status » | ROME C1202 ; O*NET 13-2041.00 | partiel : la solidité des émetteurs est lue par `fo-analyste-actions` ; pas de crédit accordé, donc pas de poste |
| Contrôle permanent, conformité | « surveille les opérations financières de la banque afin de garantir la conformité réglementaire » | ROME C1215 ; OMB contrôle/conformité | `mo-conformite` |
| Vérification client (KYC), lutte contre le blanchiment | « sécurise les transactions et la conformité réglementaire » | ROME C1209 | partiel : `mo-conformite` lit des listes publiées (sanctions, exclusions) ; pas de client à vérifier |
| Contrôle des résultats, contrôle comptable | « assure une surveillance et une analyse précise des opérations financières » | ROME M1215 ; OMB comptabilité/finance | `mo-controleur-performance`, `bo-controleur-rapports` |
| Validation indépendante des modèles | « Devise or apply independent models or tools to help verify results of analytical systems » | O*NET 13-2099.01 | **aucun poste** ; c'est le lot 20 (« un contrôle indépendant des chiffres »), découpé et bloqué |

### Back office : opérations

| métier | ce qu'il fait (fiche citée) | sources | poste de l'équipe |
|---|---|---|---|
| Gestionnaire middle et back office | « organise le suivi et l'enregistrement des opérations réalisées sur les marchés financiers » | ROME C1302 ; OMB traitement bancaire | `bo-middle-back-ops` |
| Reporting | OMB comptabilité/finance (famille) | OMB | `bo-reporting-client` |
| Fiscaliste | « optimise les obligations fiscales des entreprises et des particuliers » | ROME K1911 ; OMB juridique/fiscalité | `bo-preparateur-fiscal` |

### Informatique et données

| métier | ce qu'il fait (fiche citée) | sources | poste de l'équipe |
|---|---|---|---|
| Ingénieur des données | « collecte et analyse des volumes importants de données, tout en garantissant la sécurité de celles-ci » | ROME M1811 ; OMB donnée | `bo-data-officer` |
| Développeur | « conçoit et améliore des systèmes informatiques » ; appellation « Analyste-programmeur scientifique informatique » | ROME M1805, M1861 ; O*NET 15-1252.00 | aucun poste du fonds : c'est le rôle de l'agent qui code FinTerminal |
| Développeur C++ / C# de salle des marchés | **aucune fiche publique** (0 appellation au ROME) | — | — (section Daoudi) |
| IT quant | aucune fiche sous ce nom ; tâches décrites dans la fiche quant : « Provide application or analytical support to researchers or traders » | O*NET 13-2099.01 | aucun |
| Business analyst, maîtrise d'ouvrage | appellation « Business analyst » de M1806 ; « Interview or survey workers […] to determine what information is processed » | ROME M1806, M1881 ; O*NET 15-1211.00 ; OMB projet | aucun |
| Support, production | « chargé de garantir la fluidité et l'efficacité des systèmes informatiques » | ROME M1874, M1878 ; O*NET 15-1232.00 ; OMB informatique | aucun poste ; la surveillance des jeux (`/health`, `cron-watchdog`) en tient lieu |
| Sécurité de la donnée | OMB sécurité de la donnée (famille) | OMB | aucun |

## Le compte

- **16 postes sur 16** ont été cherchés en face d'un métier public. **14** en ont
  un ; `fo-smart-money` et `fo-haussier-baissier` sont des angles d'analyse, pas
  des métiers.
- **Un seul métier public fait un travail que le fonds attend et qu'aucun poste ne
  porte** : la validation indépendante des modèles (O*NET 13-2099.01), qui est
  déjà la ligne 20 de la file.
- **Quatre métiers sont hors champ** (vente, structuration, fusion-acquisition,
  financement de projet) : ils supposent des clients, une émission ou un bilan de
  banque. **Deux sont couverts en partie** (analyste crédit, vérification client) :
  le fonds en fait la lecture, pas la décision.
- **Deux métiers de la fiche P12 n'ont aucune source publique** : le développeur
  C++ / C# de salle des marchés et le support applicatif front office.

## Ce que Daoudi sait — à écrire de sa main

La fiche P12 prévoit cette source : « son expérience des métiers, écrite de sa
main, sans rien recopier d'un document client ». L'agent n'y écrit rien. Les
questions que les sources publiques laissent ouvertes :

1. Le développeur C++ ou C# de salle des marchés : qu'est-ce qui le distingue du
   développeur généraliste (M1805) — la latence, les bibliothèques de valorisation,
   la proximité des traders ?
2. L'IT quant : est-ce le métier que décrit la tâche O*NET « Provide application
   or analytical support to researchers or traders », ou autre chose ?
3. Le business analyst de BFI : en quoi diffère-t-il du consultant fonctionnel
   générique (M1806) ?
4. Le support front office : niveau 1 (les utilisateurs) ou niveau 2 (les
   applications de trading) ?
5. Faut-il un poste dans l'équipe pour l'un de ces métiers ? Rien dans les
   sources ne le demande ; seule la validation indépendante (lot 20) manque.

## Condition de fin du lot P12

« Taxonomie relue par Daoudi, chaque source publique citée. » Les sources sont
citées et déposées ; la relecture et la section ci-dessus sont à Daoudi. Aucun
usage d'une donnée interne de l'employeur sans accord écrit (courriel du manager
et de la conformité), archivé par Daoudi.
