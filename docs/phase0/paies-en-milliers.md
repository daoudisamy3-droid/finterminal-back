# D200 : une paie publiée en milliers de dollars est servie en dollars

Constat, règle et critères écrits le 2026-12-15, **avant** la retouche et avant la
lecture du panel neuf. Rejouer : `python -m scripts.measure_paies_en_milliers`.

## Constat

`ticker_governance("ENTX")` sert un total de **1 482 $** pour la directrice générale en
2025 ; `ticker_governance("EPRT")` sert **9 634 $** pour un dirigeant dont la même réponse
porte, balisé par l'émetteur, 9 634 000 $ (relus au MCP le 2026-12-15 vers 11:33 UTC).

Sur 4 110 grilles gelées (2 481 titres), sept ont tous leurs totaux sous 20 000. Quatre
sont publiées en milliers, trois ne le sont pas :

| titre | tableau | où la circulaire dit l'unité |
|---|---|---|
| `ENTX` | dirigeants | la phrase juste avant : « The below figures are represented in thousands » |
| `EPRT` | dirigeants ; administrateurs | juste avant : « (dollar amounts in thousands) » ; dans l'en-tête : « ($000s) » |
| `INRE` | administrateurs | deux phrases avant : « (Dollar amounts in thousands) » |
| `FF` | dirigeants | en tête de section, 19 500 caractères plus haut ; le total balisé tranche |
| `PTBS`, `ACBT` | administrateurs | en dollars : 13 220 et 15 975 $ sont de vraies paies |
| `HGV` | administrateurs | autre défaut (D204) : un nombre d'actions servi comme total |

Un petit montant ne prouve donc rien : `PTBS` et `ACBT` seraient faussés par un seuil.

## Règle

Un tableau est en milliers quand la circulaire le dit, et seulement alors :

- **R1, le montant balisé** (dirigeants) : un total du tableau, multiplié par mille, tombe
  sur un total balisé du dirigeant principal (`ecd:PeoTotalCompAmt`, tous exercices :
  l'étiquette d'un exercice décalé varie), à l'arrondi du millier près. S'il tombe
  dessus SANS multiplier, le tableau est en dollars, quoi que dise le texte.
- **R2, le texte** : « in thousands », « ($000) », « ($000s) » ou « in 000s » est suivi, en moins de
  1 000 caractères, du nom ET du total d'une même ligne du tableau.
- **Garde** : aucune règle ne joue si un total atteint 100 000 (100 millions de dollars).

Tous les montants du tableau sont alors servis en dollars (× 1 000) et le bloc porte
`published_in_thousands: true` : ils sont arrondis au millier par l'émetteur. Chaque
tableau est jugé seul : chez `INRE`, les administrateurs sont en milliers et les
dirigeants en dollars.

## Critères (fixés avant lecture)

- **C0** : `ENTX`, `EPRT` (deux tableaux), `FF` et `INRE` (administrateurs seulement) sont
  convertis.
- **C1** : `PTBS`, `ACBT`, `HGV`, `LILA`, et `YARW`, `DKNG`, `ALH` (honoraires d'audit « in
  thousands » dans la circulaire) ne changent pas.
- **C2, panel neuf** : les circulaires 2026 que la recherche plein texte de la SEC rend pour
  « summary compensation table » et « dollar amounts in thousands », titres jamais gelés, 120
  au plus dans l'ordre rendu. C'est le panel le plus hostile : chacune porte la phrase.
  Chaque tableau converti est relu dans sa circulaire.
- **C3** : sur ce panel, tout tableau NON converti dont tous les totaux sont sous 20 000 est
  listé et relu.
- **Refus** : un seul tableau en dollars multiplié. La règle n'est pas retouchée après
  lecture du panel neuf sans un second panel.

## Résultats (`scripts/measure_paies_en_milliers.py`)

| | contrôles | panel neuf | second panel neuf |
|---|---|---|---|
| circulaires lues | 11 | 3 | 119 (`TPH` en erreur) |
| avec des dirigeants / administrateurs | 10 / 7 | 3 / 2 | 103 / 85 |
| tableaux convertis | 5 | 1 | 2 |
| convertis à tort | 0 | 0 | 0 |
| petits tableaux laissés, relus | 3 | 0 | 3 |

- **Le panel prévu était trop petit** : la recherche rend 21 documents, dont 3 titres
  jamais gelés. La règle n'a pas bougé ; un second panel a été ajouté avec une
  phrase plus large (« in thousands » : 1 744 documents, 256 titres jamais gelés dans le
  premier millier, 120 retenus dans l'ordre rendu).
- **C0 et C1 passent** : les cinq tableaux attendus sont convertis, aucun autre.
- **C2 passe** : les trois tableaux convertis des panels neufs ont leur unité écrite dans la
  circulaire. `MRAI` (dirigeants) : « (in thousands) », et son total balisé confirme
  (1 206 → 1 206 000 $). `POLA` (dirigeants) : « (dollar amounts in thousands) ». `AMBO`
  (administrateurs) : « (In thousands) » dans l'en-tête.
- **C3 passe** : `LEDS` (6 400 $), `WVVI` (5 400 à 15 028 $) et `UUU` (2 500 et
  10 000 $) sont bien en dollars, relus dans leur circulaire. Un seuil les aurait faussés.
- Coût : 0,12 s au pire pour relire le texte, déjà en mémoire.

Ce que le panel ne prouve pas : il ne contient que des circulaires qui écrivent « in
thousands ». Un tableau en milliers dont l'unité n'est ni écrite à côté ni confirmée par un
montant balisé reste servi tel quel ; aucun n'a été vu sur les 2 481 titres gelés.

## Vu en passant, hors de ce lot

- `HGV` (D204) : le total des administrateurs est leur nombre d'actions.
- `WU` (D205) : « ($000) » et trois exercices par case ; ses cinq dirigeants sont servis
  sans aucun montant. La règle saura l'unité le jour où les lignes seront lues.
- `ENTX` (D206) : la moyenne des autres dirigeants est comptée comme un directeur général.
- `EPRT` balise son rendement pour l'actionnaire à 141 170 au lieu de 141,17 : l'erreur est
  dans le dépôt de l'émetteur, la valeur est servie telle que balisée.
