# D46 — un montant total écrit dans la case du prix par action

## 1. Le symptôme

- **`REEMF`** (D43-2, jeu `2026q1`) : deux achats de 100 149 060 titres déclarés
  à « 24 035 774,4 $ par action » — soit 100 149 060 × 0,24 $, le total de
  l'opération. `aggregate_insider_buys` multiplie sans borne : 4,8 × 10¹⁵ $.
- **Relu au MCP le 2026-11-27 à 14:05 UTC, avant toute lecture du jeu** :
  `screener_insider_cluster_buys` (`min_buyers=1`, tri par valeur, instantané
  du 2026-09-18) **ne sert pas `REEMF`** — il serait en tête. Hors du périmètre
  servi (`financial_metrics`), donc. Mais il sert en tête **`QUCY`** (Mainz
  Biomed) : **258 828 734 350 $** d'achats d'initiés, 1 acheteur, 2 achats, pour
  une capitalisation servie de **51,0 M$** (×5 000). Puis `SVREW` (un bon de
  souscription à 0,0102 $) à 919 M$. Le défaut est donc visible à l'écran.

## 2. Ce qu'on mesure, et la règle candidate, écrites avant la lecture

Pour chaque achat (`P`) de prix et de quantité positifs, la **référence** est la
**médiane des prix par action des AUTRES lignes du même émetteur dans le même
jeu**, codes `P`, `S` et `F` (achat, vente, retenue fiscale : les trois au prix
du marché ; les attributions et les levées d'options portent un prix d'exercice
ou zéro), prix positif, lignes du même dépôt comprises sauf la ligne elle-même.

Classes :

- `total_dans_le_prix` : prix > 100 × référence **et** prix ÷ quantité entre la
  moitié et le double de la référence (la signature de `REEMF`) ;
- `prix_lointain` : prix > 100 × référence, sans cette signature ;
- `sans_reference` : aucune autre ligne au prix du marché ; on relève alors les
  achats dont le montant (prix × quantité) dépasse **100 Md$**.

**Règle candidate** : un prix par action supérieur à 100 fois la référence, ou
un montant au-dessus de 100 Md$ sans référence, est traité comme un prix
absent — l'achat et l'acheteur restent comptés, **le montant n'entre pas dans
la valeur**, et la ligne est comptée à part. Jamais de correction (diviser par
la quantité serait fabriquer un prix que le déclarant n'a pas écrit).

## 3. Critères, poussés AVANT la lecture du jeu

Jeu `2026q1` (le dernier publié, celui de D43-2 à D45), lu par `read_form345`.

- **K1 — les cas nommés** : après la règle, la valeur de `QUCY` passe sous sa
  capitalisation servie (51,0 M$) et celle de `REEMF` sous la sienne
  (542 M$, `ticker_quote` du 2026-11-25).
- **K2 — la lecture, 100 % exigé** : chaque ligne écartée de la valeur est
  relue (quantité, prix, notes du dépôt, autres lignes du dépôt). **Aucune** ne
  doit être un prix plausible (ex. un regroupement d'actions dans le
  trimestre, qui multiplie le cours). Une seule suffit à refuser la règle.
- **K3 — innocuité** : aucun émetteur sans ligne écartée ne change de valeur ;
  acheteurs et nombre d'achats ne changent pour **aucun** émetteur.
- **K4 — ce qui reste, servi sans seuil** : les quinze premières valeurs après
  la règle, et celles qui dépassent encore leur capitalisation servie (MCP),
  nommées.

K1 à K3 tiennent, ou rien n'entre dans `app/`.
