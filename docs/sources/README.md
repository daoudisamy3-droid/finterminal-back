# `docs/sources/` — les documents publiés, déposés tels quels

**`CLAUDE.md` n'est pas versionné : ce dossier est l'exemplaire de référence des
sources tierces** dont une décision du dépôt dépend.

Un document entre ici quand trois conditions sont réunies :

1. une décision ou un calcul du dépôt a besoin d'un chiffre **publié par un
   tiers** (un barème de courtier, une méthodologie d'indice, un barème fiscal) ;
2. ce chiffre ne peut pas être mesuré depuis nos propres données ;
3. la page qui le publie n'est **pas joignable depuis l'environnement** où le
   travail se fait — proxy, 403, ou PDF que le lecteur web ne décode pas.

La règle qui va avec : **un chiffre de source tierce se cite avec sa page et sa
date, jamais de mémoire et jamais depuis un résumé de moteur de recherche.** Un
résumé qui annonce « 0,20 % au-dessus de 100 k€ » peut avoir raison ; il ne dit
pas à quelle page, ni dans quelle version du barème, ni ce que le barème dit par
ailleurs — or c'est l'« par ailleurs » qui a débloqué le lot 8c (cf. la
transcription ci-dessous : le barème dit **0 %** pour ce compte, pas 0,20 %).

Chaque document déposé est accompagné d'un `.md` de même nom qui porte :

- l'**URL exacte** d'où il vient et la date du téléchargement ;
- la **date de validité que le document se donne lui-même**, qui n'est pas celle
  de son fichier ;
- son **empreinte SHA-256**, pour qu'une relecture future sache si c'est le même
  document ;
- la **transcription des seuls passages utilisés**, chacun avec son numéro de
  page, et rien d'autre. On ne résume pas un barème, on en recopie les lignes.

## Contenu

| fichier | source | sert |
|---|---|---|
| `xtb-table-frais-commissions-2026-05-29.pdf` | XTB, barème officiel | lot 8c, le coût complet d'un ordre (`docs/sources/xtb-table-frais-commissions-2026-05-29.md`) |
