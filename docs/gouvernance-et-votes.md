# Gouvernance et votes en assemblée — ce qui est publié, sans issue prononcée

Fichiers : `app/services/governance.py`, `app/services/meeting_votes.py`
(route `/ticker/{symbol}/governance`). Mesures :
`docs/phase0/circulaire-gouvernance.md`, `docs/phase0/votes-assemblee.md`.

**Proxy annuel** : module pur. Trois champs d'edgartools sont volontairement
absents, mesurés sur 20 émetteurs : la détention (le « moins de 1 % » y devient
un faux 0,50), les honoraires d'audit (unité indécidable), les dirigeants
nommés (champs vides). Les vrais pourcentages de détention sont dans
`/ownership-filings`.

**Unité des paies** : tout est servi en dollars. Un tableau publié en milliers est
multiplié par mille et porte `published_in_thousands: true`, seulement si
l'émetteur le dit (montant balisé, ou unité écrite juste avant le tableau). Un
petit montant seul ne prouve rien : `docs/phase0/paies-en-milliers.md`.

**Bénéfice net** : comparé à celui du rapport annuel, lu à la SEC sous le même
concept. Une puissance de dix d'écart prouve une échelle fausse (6 % des sociétés) :
`null`, nommé par `scale_errors` : `docs/phase0/benefice-circulaire.md`. Les mêmes rapports
prouvent qu'une circulaire date tout son tableau un an à côté (`ESTC`, `AMSC`, `HHS`) : la ligne
reprend la vraie date, `fiscal_year_end_tagged` garde l'autre : `docs/phase0/exercice-voisin.md`.
Ils vérifient aussi la mesure choisie par la société (2 % de fausses) : `docs/phase0/mesure-choisie.md`,
et ses exercices entre eux : `docs/phase0/mesure-qui-change-d-echelle.md`. L'unité imprimée en tête
de sa colonne la dément aussi (`VC`, 492 en millions) : `docs/phase0/unite-en-tete.md`.

**Administrateurs** : un tableau à plusieurs exercices n'en sert que le dernier, et une fonction écrite sous le
nom n'est pas une personne (`OPTX`) : `docs/phase0/administrateurs-deux-exercices.md`.

**Votes (dernier 8-K, item 5.07)** : les tableaux sont lus chiffre par chiffre ;
une résolution écrite en phrases n'est pas servie et `tables_only` le dit. Aucun
« adopté » ni « rejeté », aucun seuil. Un libellé n'est repris du texte que s'il
nomme la résolution sans en donner l'issue, sinon `null`. Un tableau de votes
vu mais refusé est compté (`tables_not_read`) : `docs/phase0/votes-non-lus.md`.

Voir aussi `docs/courses-aux-procurations.md` et `docs/cik-cinq-familles.md`.
