# Parallèle — mesures et décisions

Copie de travail de l'artefact [« Parallèle — projet futur FinTerminal »](https://claude.ai/artifact/JvMdW5PbKMEZmcdKnAy1GG).
Ce dossier n'existait pas avant le 11/12/2026 : le lot P0 n'avait jamais été appliqué une seule fois.

Règle du chantier, posée par Daoudi le 10/12/2026 au soir : **tout ce qui est analysé ET validé
est transféré en feuille de l'Arborescence**. Ce qui ne passe pas reste ici, avec la mesure
qui le refuse. Rien de payant, aucune clé qui demande une carte, aucun contournement d'une
limite ou d'une détection de robot.

## L'onglet Veille ne contient AUCUN depot

Releve le 11/12/2026, avant d'analyser quoi que ce soit, et il corrige
l'attente : les 116 liens sont des **reels Instagram** et **17 videos
YouTube**. Les deux tables « Messages prives transmis » et surtout
**« Depots et sites directs » sont VIDES**.

Ce n'est pas une lacune de l'artefact : son propre protocole V2 le prevoit
ainsi. L'etape 2 extrait « tous les depots, outils, sites et noms cites »
**depuis la video**, l'etape 4 les analyse ensuite. **L'extraction n'a pas
encore eu lieu**, donc la table est vide a bon droit.

Les reels Instagram ne sont pas lisibles sans connexion ni contournement
d'une detection de robots : ils restent **non analyses**, et c'est dit.
Les 17 videos YouTube sont telechargeables par `claude-watch` : c'est le
prochain pas, et c'est lui qui remplira la table des depots.

En attendant, les depots mesures viennent de la section **R8** de
l'artefact, qui en nomme sept en les marquant « candidats a passer a la
grille P0, **aucun n'est encore mesure** », et d'une recherche GitHub.

- Mesures des depots : [`docs/phase0/parallele-veille-depots.md`](../phase0/parallele-veille-depots.md)
- Mesures des positions vendeuses hors US : [`docs/phase0/parallele-positions-vendeuses-hors-us.md`](../phase0/parallele-positions-vendeuses-hors-us.md)

## L'artefact porte VINGT-ET-UN lots, pas treize

Sa propre prose dit encore « treize lots, de P0 à P12 » (texte du 28/11). La table `LOTS`
du code de la page en contient **21** : P0 à P20. Répartition réelle au 11/12/2026 :

| Phase | Lots | Nombre |
| --- | --- | --- |
| Maintenant, en lecture seule | P17, P16, P0, P11, P10, P5, P7, P6, P8, P9, P13, P14, P15, P18, P19, P20 | **16** |
| Dès la fin de l'Arborescence | P1, P2, P3, P4 | **4** |
| Bloqué (accord hors code) | P12 | **1** |

À quoi s'ajoutent, dans l'onglet Recherche, **dix-neuf spécifications S1 à S19** (la prose
dit « S1 à S9 » par endroits et « S1 à S17 » à un autre : trois comptes différents dans une
même page), et dans l'onglet Veille **116 liens** tous au statut « à analyser ».

## Les huit lignes « Déjà en place » sont justes

Vérifié dans le code le 11/12/2026 sur `main@525ef9e5`, par `list_tools()` et non par grep :
**129 outils MCP**. Les huit familles nommées existent toutes —
`fund_book`, `fund_proposals`, `fund_scorecard`, `fund_committee`, `fund_committee_ranking`,
`fund_committee_scores` ; `ticker_off_exchange_volume`, `ticker_fails_to_deliver`,
`ticker_short_interest` ; `ticker_insiders`, `screener_insider_cluster_buys`,
`ticker_holders` ; `cftc_positioning`, `macro_primary_dealers` ; `screener`,
`screener_global`. Aucune ligne de ce tableau n'est à corriger.

## Méthode de mesure, et le piège payé à la première passe

Un `200` ne prouve rien par lui-même. **Stooq a rendu `200` sur une page de vérification
anti-robot** (preuve de travail en JavaScript, `content-type: text/html` sur une URL de CSV,
796 octets). C'est la même famille de piège que le repli SPA d'un front : on vérifie ce qui
est **servi**, jamais le code de retour. Toute mesure de ce dossier porte donc, au minimum :
code HTTP, octets réellement reçus, type de contenu, et pour une série sa première et sa
dernière observation lues dans le fichier.

Second enseignement, sur FINRA : un `403` tombe aussi sur un **samedi**. Un refus d'archive
et un jour non ouvré se ressemblent, donc une borne de profondeur ne se déduit jamais d'un
seul code.

## État des mesures du 11/12/2026

| Lot | Source | Décision | Fiche |
| --- | --- | --- | --- |
| P7 | FINRA Reg SHO, volume short quotidien | **Retenue** | [P7.md](P7.md) |
| P14 | Banque mondiale, prix mensuels des matières premières | **Retenue** | [P14.md](P14.md) |
| P14 | Correctif du bandeau de la fiche action | **Déjà livré** (front #257) | [P14.md](P14.md) |
| P18 | Open Source Asset Pricing (Chen, Zimmermann) | **Retenue, données seules** | [P18.md](P18.md) |
| P18 | Global Factor Data (Jensen, Kelly, Pedersen) | **Retenue sous condition** (CC BY-NC) | [P18.md](P18.md) |
| P18 | Données d'Aswath Damodaran | **Retenue** | [P18.md](P18.md) |
| P18 | Historiques quotidiens mondiaux par Stooq | **Écartée** (détection de robot) | [P18.md](P18.md) |
| P19 | Incertitude de politique économique (EPU) | **Retenue** | [P19.md](P19.md) |
| P19 | GDELT | **Retenue, par l'API seule** | [P19.md](P19.md) |
