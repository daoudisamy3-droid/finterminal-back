# D208-5 : deux colonnes de jetons, une seule servie (J.B. Hunt, Citigroup)

Causes et règles tirées des gels le 2026-12-17 ; critères écrits le même jour, **avant** de lire les panels.
Rejouer : `python -m scripts.measure_jetons_plusieurs_colonnes`.

## Constat

La dette nommait `JBHT` : 201 465 $ de jetons payés en actions servis à Brett Biggs comme du numéraire, pour
108 500 $ publiés. La cause est plus large : de deux colonnes qu'il lit comme des jetons, edgartools garde la
**dernière**. Sur 2 471 tableaux d'administrateurs gelés, huit sociétés servent un montant faux ou aucun :

| Titre | Colonnes publiées | Servi |
|---|---|---|
| `JBHT`, `DLTH`, `FBK` | en numéraire ; en actions | l'une des deux, l'autre tue |
| `C` | « Fees Earned » ; « Other Fees Earned » (vide le plus souvent) | aucun jeton pour douze administrateurs sur quatorze |
| `WTBA`, `CBNA` | versés par la société ; par sa banque | la banque seule |
| `WSBF` | conseil ; comités | les comités seuls (11 000 pour 75 000) |
| `GTE` | « Fees Earned » ; « Equity Retainer », sous-titré « Stock Awards » | les actions, comme du numéraire |

Second défaut nommé par la dette, les milliers : `SDOT` écrit « $’000 » sous ses intitulés, forme que D200 ne
connaît pas (65 $ servis pour 65 000). `CMMB` ne dit l'unité que dans un autre tableau.

## Règles

- **R1** : les colonnes de jetons en numéraire sont additionnées ; celles que l'intitulé dit payées en actions
  (« stock », « shares », « units ») rejoignent les actions. « Equity Retainer » n'est des actions que si le
  sous-titre le dit.
- **R2** : rien n'est réuni si un intitulé laisse le choix, « Paid in Cash or Stock » (`CUZ`), ou si une colonne porte
  ce à quoi l'administrateur a **renoncé** (`NESR`, « Waived Fees » : refus posé par D210-2).
- **R3** : mêmes personnes, mêmes totaux, et chaque ligne changée tombe sur son total. Un tableau absent n'est
  servi qu'entier.
- **R4** : « $’000 » est une unité en milliers, aux conditions de D200 (près de la ligne, petit total).
- `CMMB` reste tel quel : rien, près du tableau, ne dit l'unité, et elle ne se devine pas.

## Critères (fixés avant lecture)

Panels lus en direct à la SEC : `controle` (les huit, `HL` et `SDOT`) ; `inchange` (dix-sept titres à ne pas
toucher, dont les titres détenus ou suivis) ; `hors_total` (toutes les sociétés servies à côté de leur total à
D210-5) ; `neuf` (recherche plein texte de neuf intitulés, sociétés jamais gelées ni relues).

- **C0** : les huit sociétés servent chaque administrateur sur son total ; `JBHT`, Biggs : 108 500 et 201 465.
- **C1** : aucun tableau de `inchange` ne change, et sur les gels aucune ligne juste ne change sauf pour passer
  des jetons en actions de « jetons » à « actions ».
- **C2** : chaque tableau changé de `hors_total` et `neuf` est relu contre ses colonnes publiées.
- **C3** : aucun total servi ne change ; aucune personne n'apparaît ni ne disparaît d'un tableau servi.
- **C4** : le nombre de gains hors des gels est dit, même nul ; moins de trois, la règle n'est pas prouvée.
- **C5** : moins de 3 s de plus au pire.
- **Second relevé**, écrit après le premier et avant d'être lu : `CVS` (« Cash Fees Elected to be Paid in
  Stock ») était écartée par R2, qui refusait le mot « cash » partout ; seul « in cash » à côté de « stock »
  ne tranche pas. Règle retouchée, donc un panel de plus, mêmes critères : `juste_2` (une société sur douze de
  celles que D210-5 servait sur leur total) et `neuf_2` (quinze intitulés, circulaires de 2022 à 2025).
- **Refus** : un seul montant faux ajouté. Aucune règle retouchée après lecture sans un panel de plus.
