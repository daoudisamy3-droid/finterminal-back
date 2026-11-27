# D47 — un achat d'un autre papier que l'action compté comme un achat de l'action

## 1. Le symptôme

- **`PRHI`** (D46-0, jeu `2026q1`) : 1 600 actions de **Series C Preferred
  Stock** à 5 000 $, soit 8,0 M$, comptées dans les 17,1 M$ d'« achats
  d'initiés » servis pour l'action ordinaire. **`GPUS`** : 33 titres de
  **13 % Series D Preferred**.
- **`KYN`** (D46-1, jeu `2025q4`) : des achats d'**obligations** (4,43 % Series
  AAA Notes, 4,60 % Series BBB Notes) déclarés dans le tableau non dérivé du
  Form 4. D46-1 les a écartés parce que le prix était le montant total ; au
  bon prix, ils entreraient dans la valeur.
- `aggregate_insider_buys` ne lit pas `SECURITY_TITLE` pour décider ce qu'est
  un achat : tout code `P` du tableau non dérivé compte. Le tableau non dérivé
  du Form 4 porte pourtant tout titre qui n'est pas un dérivé — actions
  ordinaires, de préférence, obligations.

## 2. La règle candidate, écrite AVANT toute lecture des libellés

Le libellé du papier (`SECURITY_TITLE`) est découpé en mots (lettres et
chiffres, sans casse). Un achat porte sur **un autre papier que l'action** si
l'un de ses mots est dans cette liste fermée, tirée des catégories de titres
qu'un Form 4 peut déclarer, non de ce que le jeu contient :

`preferred`, `preference`, `pref`, `note`, `notes`, `debenture`,
`debentures`, `bond`, `bonds`, `warrant`, `warrants`.

Tout autre libellé, vide compris, reste l'action : « Common Units » d'une
société en commandite, « American Depositary Shares », « Class B », « Units »
ne sont pas écartés — un libellé sans mot de la liste n'est pas une preuve.

**Effet** : un tel achat n'est **pas un achat de l'action** — ni achat, ni
acheteur, ni valeur. Il est compté à part (`other_paper_excluded`). C'est
plus large que D46, qui gardait l'achat et l'acheteur : une obligation ou une
action de préférence n'est pas le titre dont la famille mesure les achats
groupés. Un acheteur qui n'achète que des obligations n'est pas un acheteur
de l'action.

Ce que la règle ne fait pas : elle ne regroupe pas les classes d'actions
(Class A et Class B restent l'action), et ne touche pas la référence de D46-1
(elle est déjà par papier).

## 3. Critères, poussés AVANT la lecture

**Jeu jugé : `2025q2`**, qu'aucune mesure du dépôt n'a lu (téléchargé après
ce commit). Lu par `read_form345`, le code servi.

- **P1 — précision, 100 % exigé** : chaque libellé distinct écarté est relu
  (libellé, et notes du dépôt s'il est ambigu). **Aucun** ne doit désigner
  l'action ordinaire ou une part ordinaire (un libellé comme « Common Stock
  (see Note 1) » serait un faux écart). Un seul suffit à refuser la règle.
- **P2 — rappel, 90 % exigé en lignes ET en valeur** : parmi les achats
  gardés, chaque libellé distinct qui ne contient ni `common` ni `ordinary`
  est relu ; ceux qui désignent un autre papier que l'action sont des
  **manqués**, nommés avec leur valeur. Rappel = écartés ÷ (écartés +
  manqués), en lignes et en valeur.
- **P3 — innocuité** : aucun émetteur sans ligne écartée ne change de valeur,
  d'acheteurs ni d'achats.
- **P4 — la règle a été mise à l'épreuve** : au moins **3 lignes écartées**.
  En dessous, elle n'est ni acceptée ni refusée, et rien n'entre dans `app/`.

**Puis en contrôle**, sur les jeux déjà lus par D46 :

- **P5** : `2026q1` — les lignes de préférence de `PRHI` et `GPUS` écartées ;
  `2025q4` — les obligations de `KYN` écartées ; P1 et P3 tiennent sur ces
  deux jeux aussi.

Servi aussi, sans seuil : la part de la valeur totale des achats que les
lignes écartées portaient, et les émetteurs qui perdent tous leurs achats.

P1 à P5 tiennent, ou rien n'entre dans `app/`.

Rejouer : `python -m scripts.measure_papier_ordinaire --quarter 2025q2`
(lecture seule, `SEC_EDGAR_USER_AGENT` requise et jamais imprimée ; sortie 3,
rien d'écrit, si le jeu ne se lit pas), puis
`--zip mesures/form345-2026q1.zip` et `--zip mesures/form345-2025q4.zip`.
