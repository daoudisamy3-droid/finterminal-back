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
| `xtb-table-frais-commissions-2026-05-29.pdf` | XTB, barème officiel du 29/05/2026 | lot 8c, le coût complet d'un ordre (`xtb-table-frais-commissions-2026-05-29.md`) |
| `chicagofed-nfci-calendrier-2026-11-15.md` (page web, HTML non déposé, empreinte citée) | Chicago Fed, calendrier de publication du NFCI | lot 6b-2, le délai de publication que rejoue le backtest |
| `msci-islamic-index-series-methodology-2016-05.pdf` | MSCI, méthodologie des indices islamiques, **mai 2016** | lot 3, le filtre sectoriel charia (`msci-islamic-index-series-methodology-2016-05.md`) — **matériau de Phase 0 seulement, son actualité n'est pas établie** |
| `sec-form-8-k.pdf` | SEC, formulaire 8-K (« SEC 873 (02-25) ») | lot 12-1, la liste fermée de 24 événements (`sec-form-8-k.md`) |

## Ce qui manque encore, et pourquoi

`spglobal.com` répond **403** à `curl` comme au lecteur web, depuis le poste
comme depuis la session cloud (mesuré les 2026-11-09 à 04:10 et à 22:38 UTC).
La méthodologie S&P Shariah / Dow Jones Islamic Market — la seconde moitié du
lot 3 — n'est donc pas ici. Des copies de 2014 traînent sur des hôtes tiers :
elles ne seront **pas** déposées, parce qu'une copie périmée sur un hôte tiers
n'est pas une méthodologie publiée. Le déblocage tient en une manipulation de
navigateur, côté Daoudi : ouvrir
`https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-shariah-indices-detail.pdf`,
l'enregistrer ici, et la transcription suit.
