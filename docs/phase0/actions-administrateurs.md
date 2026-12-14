# D172 — les actions des administrateurs ne sont pas lues

Sonde : `python -m scripts.measure_actions_administrateurs --fetch` (lit la SEC,
fige `actions-administrateurs-brut.json`), puis sans option (relit le gel).

## 1. La cause, lue sur `TTAN` et `PODD` avant d'écrire les critères

edgartools (`proxy/html_extractor.py`) reconnaît une colonne par son en-tête, avec
une espace **obligatoire** entre les mots (`stock\s+award`). Le texte d'une
cellule à retour à la ligne arrive collé : « Stockawards($)(2) » chez `TTAN`,
« StockAwards(1) » chez `PODD`. La colonne n'est pas reconnue, la valeur publiée
sort à `null`, et rien ne le dit. Le même motif sert le tableau des dirigeants
(`summary_compensation_table`), donc il est mesuré aussi.

## 2. Panel, fixé avant lecture

Celui de D171 : les dix titres américains détenus, suivis ou déjà détenus, et les
40 premières sociétés de `company_tickers.json` de la SEC. `TTAN` et `PODD`, lus
pour trouver la cause, ne jugent pas la règle : ils en sont le contrôle.

## 3. Règle candidate R, écrite avant la lecture du panel

Dans les motifs d'en-tête des deux tableaux, l'espace obligatoire entre deux mots
devient facultative (`\s+` → `\s*`, `non[- ]equity` → `non[- ]?equity`). Rien
d'autre : ni ordre, ni motif neuf, ni valeur déduite d'une soustraction.

## 4. Critères

- **C0** (contrôle) : sans la règle, le rejeu du gel rend `stock_awards` à `null`
  sur toutes les lignes d'administrateurs de `TTAN` et `PODD`.
- **C1** (rien de perdu) : toute valeur non nulle aujourd'hui sort identique, et
  aucune ligne ne disparaît. Zéro écart toléré.
- **C2** (justesse) : sur chaque ligne qui gagne une valeur et publie un total, la
  somme des composantes lues égale le total à 2 $ près. Chaque ligne qui ne tient
  pas est relue dans la circulaire ; une seule valeur mal rangée et la règle est
  refusée ou réécrite. La somme **contrôle**, elle ne remplit rien.
- **C3** (portée) : compter, avant et après, les titres dont une ligne a
  `total − fees_earned > 0` et aucune autre composante. Le reste est nommé.

## 5. Résultat (2026-12-14, 50 circulaires lues)

| | administrateurs | dirigeants |
|---|---|---|
| valeurs retrouvées | 76 (9 titres) | 93 (9 titres) |
| valeurs changées ou perdues | 0 | 0 |
| lignes dont la somme ne tombe pas | 2 | 4 |
| titres au total inexpliqué, avant → après | 11 → 2 (`JNJ`, `GE`) | 1 → 0 (`TMDX`) |

- **C0 tenu** : `TTAN` et `PODD` à `null` sans la règle.
- **C1 tenu**. Le premier passage comptait 32 « pertes » chez les dirigeants :
  défaut de la sonde, qui appariait par (nom, année) alors que deux lignes sortent
  sous le même « nom » (un intitulé de poste lu comme un nom). Appariement par
  position, écrit après lecture.
- **C2 tenu**, les six lignes relues : `AVGO` (4), une colonne que le lecteur ne
  voit toujours pas (valeur décalée d'une cellule à gauche de son en-tête), la
  différence est exactement la prime manquante ; `PM` (1), appel de note en
  lettre (« 44,541(d) ») non lu ; `PODD` Huffines (1), la circulaire publie
  elle-même un total de 149 306 $ qui n'inclut pas les honoraires différés
  (14 443 $, note 2). Aucune valeur mal rangée.
- **C3** : `JNJ` et `GE` restent, leurs montants sont à plus d'une cellule de
  leur en-tête (« $ » intercalé). Autre défaut, inscrit en D175.

La règle R va dans `governance.relax_proxy_headers`, et la sonde la rejoue depuis
ce même code.
