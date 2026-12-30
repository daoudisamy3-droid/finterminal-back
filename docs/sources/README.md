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
| `msci-islamic-index-series-methodology-2025-12.pdf` | MSCI, méthodologie des indices islamiques, **décembre 2025**, version en vigueur au 2026-12-27 | lot 3, le filtre sectoriel charia (`msci-islamic-index-series-methodology-2025-12.md`) — remplace 2016 |
| `sp-shariah-indices-methodology-2026-12.pdf` | S&P DJI, méthodologie des indices Shariah, **décembre 2026** (imprimée en PDF, le site refuse le téléchargement) | lot 3, le filtre sectoriel charia (`sp-shariah-indices-methodology-2026-12.md`) |
| `sec-form-8-k.pdf` | SEC, formulaire 8-K (« SEC 873 (02-25) ») | lot 12-1, la liste fermée de 24 événements (`sec-form-8-k.md`) |
| `impots-brochure-ir-2026-rcm.pdf` | impots.gouv.fr, brochure IR 2026, capitaux mobiliers (folios 121-136) | lot 27, la fiche fiscale : 12,8 %, dispense, IFU, 2778-DIV (`impots-brochure-ir-2026-rcm.md`) |
| `impots-brochure-ir-2026-nouveautes.pdf` | impots.gouv.fr, brochure IR 2026, nouveautés | lot 27, la CSG à 10,6 % sur les produits de placement depuis le 1.1.2026 (`impots-brochure-ir-2026-nouveautes.md`) |
| `bofip-2778-div-2026-11-30.md` (page web, empreinte citée) | BOFiP BOI-RPPM-RCM-30-20-50 | lot 27, l'échéance du 15 et ce qui fait un payeur « établi en France » |
| `bofip-comptes-etranger-3916-2026-11-30.md` (pages web, empreintes citées) | BOFiP BOI-CF-CPF-30-20 et BOI-CF-INF-20-10-50 | lot 27, la 3916 et son amende |
| `service-public-prelevements-sociaux-2026-11-30.md` (page web, empreinte citée) | Service-Public F2329, vérifiée le 30/06/2026 | lot 27, 18,6 % de prélèvements sociaux, PFU à 31,4 % |
| `impots-notice-2047-2026.pdf` | impots.gouv.fr, notice 2047-NOT « Revenus 2025 » (n° 50545#28) | lot 28, la table des taux par pays, exprimés sur le NET (`impots-notice-2047-2026.md`) |
| `impots-formulaire-2047-2026.pdf` | impots.gouv.fr, formulaire 2047 « Revenus 2025 » (cerfa 11226*28) | lot 28, les lignes 202 à 208 : crédit = min(net × taux, impôt étranger) (`impots-formulaire-2047-2026.md`) |
| `impots-brochure-ir-2026-etranger.pdf` | impots.gouv.fr, brochure IR 2026, revenus encaissés à l'étranger (folios 365-368) | lot 28, 8VL / 8PL et la conversion au cours du jour de l'encaissement (`impots-brochure-ir-2026-etranger.md`) |
| `bofip-plus-values-pmp-2026-12-01.md` (pages web, empreintes citées) | BOFiP BOI-RPPM-PVBMI-20-10-20-40, 20-10-20-20, 20-10-20-10, 20-10-10-10 | lot 29, le PMP et son exemple (= 103 €), le change de chaque opération, les frais |
| `impots-formulaire-2074-2026.pdf` | impots.gouv.fr, formulaire 2074 « réalisées en 2025 » (n° 11905*26) | lot 29, les lignes 512 à 524 du cadre 510 (`impots-formulaire-2074-2026.md`) |
| `impots-notice-2074-2026.pdf` | impots.gouv.fr, notice 2074-NOT « revenus 2025 » (n° 50789*26) | lot 29, la dispense, la date de règlement-livraison, le PMP obligatoire (`impots-notice-2074-2026.md`) |
| `omb-familles-metiers-2026-12-30.md` (pages web, empreintes citées, **aucun texte recopié** : tous droits réservés) | Observatoire des métiers de la banque, 12 familles sur 22 | R126 (P12-1), l'ossature de la taxonomie des métiers de BFI |
| `rome-v463-2026-12-30.md` (archive open data, empreinte citée) | France Travail, ROME 4.0 v63 « 26M12 », Licence Ouverte | R126 (P12-1), 22 fiches et la recherche dans 14 330 appellations |
| `onet-2026-12-30.md` (pages web, empreintes citées) | O*NET OnLine, US Department of Labor, CC BY 4.0 | R126 (P12-1), le quant et le risque de marché, absents du ROME |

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
