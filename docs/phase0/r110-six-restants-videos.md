# R110 — les six candidats restants du tri : CRITÈRES, figés avant toute lecture

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. **Écrit et poussé le 2026-12-30 AVANT d'avoir téléchargé ou ouvert la
moindre des six vidéos.** Suite de `docs/parallele/veille-tri-six-restants.md`,
qui a retourné la dépendance (R111 d'abord) ; R111 est livrée (`#1315`) et a
établi la méthode : `yt-dlp` télécharge le *reel* public, `ffmpeg` en tire une
vue toutes les cinq secondes, et l'image se lit.

## Le périmètre

| | compte | reel | ce que la légende annonce |
|---|---|---|---|
| IG-12 | `corentin_macrotrader` | `DgubPQTAxfb` | « Finova Terminal », gratuit, sans carte |
| IG-22 | `finovaterminal` | `DgafYHlME6K` | idem |
| IG-43 | `atizia.fr` | `DgAZlPOAb9I` | un dépôt qui remplace un logiciel payant |
| IG-48 | `darshcoded` | `Df7jPVGPf8U` | débat haussier/baissier sur dépôts SEC |
| IG-71 | `club.automatise` | `DffCB_EChx_` | un dépôt qui remplace un logiciel payant |
| IG-79 | `nishantaqc` | `DfZSFS9BVJo` | trois dépôts « ce que font les fonds » |

## Les portes reprises de R111, écrites d'avance

1. **Aucun contournement d'accès** : connexion exigée, témoins de session,
   client refusé → on s'arrête, le lien est compté **inconnu**, pas écarté.
2. **Rien de payant** : pas d'API de transcription payante. Une vidéo qui ne
   se lit ni par l'image ni par des sous-titres gratuits est un trou compté.
3. **Aucun code téléchargé n'est lancé**, aucun compte créé, aucun produit
   essayé.

## Critères de réussite, chiffrés d'avance

- **C1** — le nombre de vidéos réellement lisibles est mesuré et publié, même
  s'il vaut zéro.
- **C2** — un candidat n'est dit **nommé** que si le nom (dépôt `owner/repo` ou
  produit) est **lu à l'image** ou dans la légende, avec l'horodatage de la vue.
  Une ressemblance de nom n'est jamais une identification — le piège
  `FinceptTerminal` est nommé dans la note de R110.
- **C3** — tout dépôt nommé passe la grille P0 (`docs/parallele/P0.md`) : fiche
  d'identité par `gh api` (licence, dernier commit de la branche principale,
  archivé), les trois portes, puis les huit critères **détaillés** ; un critère
  non mesuré s'écrit « non mesuré » et le total ne se fait pas. Gitingest est
  refusé au pilote : l'arbre et les fichiers se lisent par `gh api`, et la
  fiche le dit.
- **C4** — pour « Finova Terminal » : la vidéo dit-elle **gratuit sans carte**,
  et quelle trace publique (site, dépôt) montre-t-elle ? Le produit n'est pas
  essayé (porte 3) ; ce qu'on n'a pas vérifié s'écrit non vérifié.
- **C5** — un candidat déjà noté (`gs-quant.md`, `P8`, `P13-DECISION-*`) n'est
  pas renoté : on renvoie à sa fiche.
- **C6** — aucune décision d'achat, aucun palmarès : ce sont des légendes de
  réseau social.

## Ce qui serait un échec de méthode

Nommer un dépôt qu'on n'a pas lu à l'image, ou le noter sur la foi de son
README sans relever sa fiche d'identité.
