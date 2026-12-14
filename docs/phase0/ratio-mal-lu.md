# D176 — le rapport « paie du dirigeant / salarié médian » mal lu

Sonde : `python -m scripts.measure_ratio_mal_lu` (relit les gels ;
`--fetch` lit le panel neuf à la SEC, avec `EDGAR_IDENTITY`).

## 1. Ce qui est relevé

Pendant D173 : `ratio` servi **17** chez `C` (le passage publie « 1,309 to 1 »),
**93** chez `AVGO` (le ratio supplémentaire ; publié « 543 to 1 »), **3** chez
`RDDT` (publié « 11.3:1 »). edgartools prend la première tournure « N to 1 »
qu'un de ses cinq motifs attrape, sans lire la virgule des milliers après un
autre nombre ni la décimale.

## 2. Règle R, écrite avant la lecture du panel neuf

Témoins : ceux de D173 (totaux non nuls du dernier exercice, personne par
personne). Impliqué = témoin / médiane.

Le ratio lu est remplacé si, et seulement si :

1. il y a un ratio lu, une médiane, au moins un témoin et le passage ;
2. **pour chaque témoin**, `impliqué / ratio lu` tombe hors de **[0,5 ; 2]**
   (l'intervalle de D173 : une paie annualisée reste dedans) ;
3. le passage publie « N to 1 », « N:1 » ou « N-to-1 » avec N à 1 % près d'un
   impliqué (la tolérance de `ratio_in_text`), et **une seule** valeur N distincte
   remplit cette condition.

La valeur servie est alors N, **tel que publié**. Aucun ratio n'est calculé :
`témoin / médiane` ne sert qu'à choisir entre des nombres écrits dans le texte.
Sinon le ratio lu reste, avec `consistent` comme aujourd'hui.

## 3. Critères

- **C0** (contrôle) : le gel relit `C` 17, `AVGO` 93, `RDDT` 3. Sinon on s'arrête.
- **C1** : R rend 1309, 543 et 11,3.
- **C2** : sur le panel neuf et sur les deux gels, chaque valeur que R change est
  relue dans son passage : N est le ratio principal que la circulaire publie.
  Une seule fausse, et R est refusée.
- **C3** (hors de portée, à nommer) : chaque ratio gardé que le texte ne publie
  pas sous une de ces trois tournures est listé.

Panel neuf : les sociétés de rang **121 à 240** de `company_tickers.json` (un CIK
compté une fois), jamais lues par D171 ni D173.

## 4. Lecture du 2026-12-14, 10:28 UTC : R juste mais incomplète

C0 à C2 tenus : 71 ratios lus sur le panel neuf, R change `AVGO`, `C`, `RDDT`
(contrôles) et `FTNT` (34 lu, « 75.34 to 1 » publié), tous relus et principaux.
C3 montre trois ratios faux que R laisse : `WM` servi **1** (publié « 1:190 »),
`USB` servi **1** (« 1:178 »), `SCCO` servi **49** (« 27.49 to 1 », écart de moins
d'un facteur deux). `MAR` et `CVNA` (« 1-to-474 », « 1-to-194 ») sont bien lus
mais leur tournure inversée n'est pas reconnue.

## 5. Règle R2, écrite après cette lecture

Comme R, avec deux élargissements :

- les tournures inversées « 1:N », « 1 to N », « 1-to-N » comptent comme publiées ;
- la condition 2 devient : le ratio lu **n'est écrit nulle part** sous une de ces
  tournures, **ou** il est à plus d'un facteur deux de chaque impliqué. La
  condition 3 ne bouge pas.

Panel neuf : rangs **241 à 360**. Critères : **C2'** chaque valeur que R2 change
sur ce panel et sur les gels est relue et est le ratio principal publié, une
seule fausse et R2 est refusée ; **C4** `WM` 190, `USB` 178, `SCCO` 27,49,
`MAR` inchangé.

## 6. Verdict de R2 (lecture du 2026-12-14) : retenue, C4 manqué sur `USB`

- **C2'** tenu. Panel neuf (rangs 241 à 360) : 87 circulaires lues, 78 ratios,
  un seul cas hors contrôles, `ADSK` (**5** lu, « 203.5 to 1 » publié), relu et
  principal. Sur les gels, `WM` (190), `SCCO` (27,49) et `FTNT` (75,34), relus,
  principaux. **Aucune valeur fausse.**
- **C4 manqué sur `USB`** : il reste **1** au lieu de 178. Son ratio est calculé
  sur la paie annualisée d'un dirigeant arrivé en cours d'année (16 980 162 $),
  qui n'est à 1 % d'aucun total balisé (16 674 515 et 19 054 648). C'est un
  manque de couverture, pas une valeur fabriquée ; aucune troisième règle n'est
  écrite après coup. `WM`, `SCCO` et `MAR` tiennent.
- **Hors de portée, nommés** (ligne D180) : `USB` ; et, faute de médiane lue,
  `BE` (**6** lu dans « up to 5% … », « 35.6 to 1 » publié), `HOOD` (5) et `XYZ`
  (1), dont le passage gelé ne porte pas de tournure reconnue.
