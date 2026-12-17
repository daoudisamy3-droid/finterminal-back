# R87 — coût du capital, marges et prime de risque pays de Damodaran

Décision de Daoudi (`#1095`, 2026-12-14) : recopier, **usage personnel uniquement**, avec
l'auteur, le millésime, le fichier source et le lien ; lire « About Data » d'abord.
Sonde : `scripts/measure_references_damodaran.py`.

## Critères, écrits le 2026-12-17 AVANT la lecture des résultats

La structure des classeurs (feuilles, en-têtes, colonnes) et les tableaux américains avaient été
lus ; aucun des comptes ci-dessous ne l'était.

| | Critère | Passe si |
|---|---|---|
| C1 | La région est la bonne : les sociétés de `indname.xlsx` recomptées par secteur redonnent le « Number of firms » publié | écart nul sur tous les secteurs, pour les trois régions |
| C2 | Les colonnes sont les bonnes : coût des fonds propres × part de fonds propres + dette après impôt × part de dette redonne le coût du capital publié | écart ≤ 1e-6 sur chaque ligne |
| C3 | Prime totale d'un pays = prime d'un marché mûr + prime de risque pays | écart ≤ 1e-6 par pays, exceptions nommées |
| C4 | Un titre américain d'une société étrangère se rattache par son nom (fichier SEC contre liste de l'auteur), noms ambigus refusés | ≥ 99 % de secteurs justes sur les titres dont le secteur est déjà connu par leur symbole |
| C5 | Couverture | toutes les lignes du portefeuille, ≥ 90 % de la watchlist, manquants nommés |

Un titre non rattaché rend `null` avec sa raison : aucun secteur n'est déduit de celui de Yahoo.

## Ses conditions, lues à la source

`datahistory.html` (« About Data »), lue le 2026-12-17, HTTP 200. **Rien n'y contredit l'usage
décidé.** Mot pour mot :

- « I hope you find this data useful and there are no strings attached. »
- « I am not good at making rules and thus have very few related to the use of my data. I want the
  data to be widely used and to be a help, rather than a hindrance. »
- « If you do use my data and wish to acknowledge that you did get the data off my site, I thank
  you. If not, I will not lose any sleep and you should not either. »

Il demande de ne pas l'impliquer dans un procès et écrit que ses données ne visent ni les débats
publics ni la recherche historique. Son fournisseur (Capital IQ) lui interdit de publier des
chiffres PAR SOCIÉTÉ : nous n'en prenons aucun, seulement le secteur qu'il attribue, « my own »
selon lui. Aucune licence formelle n'est publiée, et l'usage commercial n'est pas traité.

`parallele-p18-deux-sources-ecartees.md` (11/12) concluait qu'aucune condition n'était publiée :
la page « About Data » n'avait pas été lue.

## Résultats

| | Mesuré | Verdict |
|---|---|---|
| C1 | 281 secteurs sur 282 au compte exact ; Europe, pétrole intégré : 12 au tableau, 11 dans sa liste | **manqué d'un**, écart de l'auteur, nommé dans la sonde |
| C2 | 0 écart sur 287 lignes | tenu |
| C3 | 156 pays sur 157 ; États-Unis : 4,42 % saisi, 4,4186 % par la formule | exception nommée |
| C4 | 4 655 justes, 2 faux (`ICLR`, `GORO`) : 99,96 % | tenu |
| C5 | portefeuille entier (`AIXA` lu sous `AIXA.DE`), watchlist 6 sur 6 | tenu |

- Le jeu figé porte 15 959 symboles, dont 2 732 rattachés par le nom, et couvre **5 584 titres
  NYSE et Nasdaq sur 7 566**. Manquent surtout les introductions de 2026, les fonds, et des
  sociétés étrangères nommées autrement par la SEC (`BABA`, `ARM`, `TEVA`, `BP`). Ils rendent
  `null` avec `symbol_not_in_author_list`.
- **57 symboles ont changé de titulaire ou de nom depuis janvier** (aucun mot commun entre le nom
  de la SEC et celui de l'auteur). `SATS` aurait servi « Cable TV » (EchoStar) à Strive. Tous
  refusés ; quelques simples changements de nom (`CWT`, `NRC`) y perdent leur ligne. Le contrôle
  ne couvre que les titres listés à la SEC, pas les symboles européens.
- **Banques** : marge brute de 99,6 à 100 % et opérationnelle de 0,0 à 0,4 %, des postes sans
  objet. Servies `null`, comme l'opérationnelle des courtiers.
- Sept pays de société n'ont pas de prime publiée (Monaco, Gibraltar, îles Marshall…).
- Sept secteurs comptent moins de cinq sociétés : `firms` est servi.

## Ce que `personal_only` garantit

Rien de technique. L'API n'a pas de comptes et sa clé est lisible dans le site. Le champ est servi
avec `personal_only_enforced: false`. Il deviendra un filtre le jour où un second compte existe.

## Mettre à jour

En janvier pour les secteurs, au fil des parutions pour les pays (changer `COUNTRY_FILE`) :
`python -m scripts.measure_references_damodaran --dir <dossier> --fetch --write`. Le payload passe
`stale: true` au bout de 400 jours (secteurs) ou 215 (pays).
