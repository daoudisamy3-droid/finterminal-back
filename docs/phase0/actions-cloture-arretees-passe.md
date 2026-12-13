# Phase 0 — D166 : le repli de D165, rejugé sur des exercices jamais lus

Rejouable :

    python -m scripts.measure_actions_arretees_passe --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/actions-cloture-arretees-passe.json`.

## La question

D165 (`docs/phase0/actions-cloture-arretees.md`) a refusé le repli sur la
moyenne diluée : 87,5 % de bases justes pour 90 % exigés. Son témoin a montré,
après lecture, que le nombre de clôture servi d'ordinaire n'est juste que chez
81,2 % des émetteurs. On repose donc la question contre ce témoin, sur d'autres
exercices. Les chiffres de D165 étaient connus en écrivant ce qui suit ; ceux
des exercices passés, non.

## Le protocole, fixé AVANT la lecture

**Se placer au dépôt.** Pour chaque émetteur du périmètre de D165 et chaque 10-K
ou 10-KT original déposé à la date `F`, on ne garde de l'archive que les faits
déposés au plus tard à `F`, puis on applique le code de D165 tel quel
(`read_issuer`). Un exercice ne compte qu'une fois, à son premier dépôt. **Le
dernier exercice de l'archive complète est écarté** : c'est celui que D165 a lu.

**Le juge** reste la page de garde du premier 10-Q déposé après le rapport
annuel (240 jours au plus), lue, elle, dans l'archive complète. 10 % de bande.

**Les règles** : R2 (la page de garde du rapport annuel confirme la moyenne
diluée) et R3 (R2, et l'histoire commune de l'émetteur concorde). R1, la plus
large, est restée à 65,7 % : non rejouée.

**L'unité est l'émetteur.** Un émetteur présent sur cinq exercices compte une
fois, par la moyenne de ses exercices jugés.

**Le témoin** : le nombre de clôture, jugé de la même façon chez les émetteurs où
il existe au même exercice. Chaque exercice d'un émetteur couvert est comparé à
la part juste du témoin **de la même année** : `écart = juste − témoin(année)`,
moyenné par émetteur, puis entre émetteurs.

### Critères

- **K0** : au moins **30** émetteurs jugés.
- **K1a, pas moins bon que la base ordinaire** : borne basse de l'écart moyen
  (moyenne − 1,645 × écart-type entre émetteurs / √n) au-dessus de **−5 points**.
- **K1b, plancher absolu** : part juste moyenne d'au moins **85 %**. Choisi en
  sachant que D165 a lu 87,5 % ; il refuse un repli qui ne vaudrait que parce que
  le témoin est mauvais.
- **K2, l'histoire** : sur les paires (clôture, diluée) connues au dernier
  exercice couvert de chaque émetteur, au moins **90 %** à 10 % près. Presque
  vrai par construction pour R3, comme dans D165.
- **K3** : `BSX` est couverte à au moins un exercice passé, et juste au plus
  récent.

**Contrôle de robustesse, sans effet sur la décision** : les mêmes chiffres sans
les 96 émetteurs de la population de D165.

**Décision.** La première règle, dans l'ordre R2, R3, qui tient les cinq entre
dans `share_count_concept`, une fois par émetteur, avec une raison à elle. La
page de garde confirme, elle n'est jamais servie comme nombre d'actions. Aucune
ne tient : la question se ferme, sans troisième seuil.

## Résultats (lus le 2026-12-13, archive du 2026-11-23)

Protocole et sonde poussés avant la lecture. 6 931 émetteurs, aucun illisible ;
972 exercices passés chez 437 émetteurs ont un nombre de clôture arrêté, contre
33 106 exercices où il existe.

| règle | émetteurs jugés | justes | témoin, mêmes années | écart (borne basse) | histoire | BSX | verdict |
|---|---|---|---|---|---|---|---|
| R2 page de garde | 295 | 95,0 % | 87,4 % | +7,6 (+5,9) | 1 611/1 924 = **83,7 %** | juste | K2 échoue |
| R3 et histoire | 137 | **95,8 %** | 87,2 % | +8,6 (+6,1) | 1 054/1 073 = 98,2 % | juste | **tient** |

Sans les émetteurs de D165, R3 donne 95,8 % sur 116 émetteurs, écart +8,3
(+5,5), histoire 98,4 %.

**R3 entre dans `app/`** (`xbrl_facts._check_stopped_shares`, lue par
`share_count_concept`). Comparée à la sonde sur les 20 609 fichiers de
l'archive : 46 émetteurs désignés par les deux, aucun écart.

### Ce que le verdict ne dit pas

- Au **dernier** exercice, sur les mêmes 46 fichiers, 36 des 40 jugés sont
  justes (90 %). C'est en partie la population de D165 : contexte, pas preuve.
- Le juge est une page de garde, comme le premier témoin : il éprouve surtout la
  stabilité du compte d'un dépôt au suivant.
- Une moyenne diluée compte les options : `BSX` sort à 65,7 Md$ contre 63,7 Md$ à
  la cotation (+3 %), au même cours.

### Effet sur `BSX`, cours du 2026-12-11 (43,96 $)

P/E **22,7** (`null` avant), P/FCF 18,0, P/B 2,7, EV/EBITDA 15,1. Les exercices
2020 à 2025 entrent dans l'historique. `GMED` n'a pas les deux preuves et garde
son `null`. Piotroski et Altman ne changent pas : ils lisent le nombre de clôture.
