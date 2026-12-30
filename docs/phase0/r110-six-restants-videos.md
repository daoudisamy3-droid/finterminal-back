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

---

# RÉSULTATS — mesurés le 2026-12-30, après les critères ci-dessus

Rejouable sur le poste : `mesures/r110_videos.py` (téléchargement et une vue
toutes les 5 s), `mesures/r110_fiches.py` (fiches `gh api`). Les vidéos et les
vues restent dans `mesures/` (gitignoré) : ce sont des contenus sous droits.

## C1 : six sur six lisibles

| | publiée | vues lues | sous-titres | ce qui se lit |
|---|---|---:|---:|---|
| IG-12 | 2026-12-09 | 5 | 0 | six sites pour traders, puis « Finova Terminal » |
| IG-22 | 2026-12-01 | 4 | 0 | trois écrans de l'application Finova |
| IG-43 | 2026-11-21 | 11 | 0 | neuf dépôts, adresse GitHub écrite à l'image |
| IG-48 | 2026-11-19 | 2 | 0 | une page de titre ; les cinq projets sont dans la légende |
| IG-71 | 2026-11-08 | 12 | 0 | un dépôt, adresse écrite à l'image |
| IG-79 | 2026-11-06 | 11 | 0 | trois dépôts, nommés dans la légende |

Aucune connexion demandée, aucun refus. Comme à R111, **aucun sous-titre** :
c'est l'image et la légende qui portent les noms.

## C2 : ce qui est nommé, et ce qui ne l'est pas

**Ce que le tri attendait n'est pas ce que les vidéos montrent.** Le tri
espérait des dépôts financiers « qui remplacent un logiciel payant » ; IG-43 et
IG-71 n'en montrent **aucun de financier**.

- **IG-12 / IG-22 — Finova Terminal est NOMMÉ, et ce n'est pas un dépôt.** Le
  nom et le logo sont à l'image (IG-12, cinquième et dernière vue, vers 20 s) ; IG-22 montre l'application :
  une application web en français, orientée change (« Indices des 8 devises »,
  « Force des devises », « Performance FX »), avec calendrier, fil d'actualités
  « Squawk », heatmaps, saisonnalité, macro, géopolitique, banques centrales.
  **Aucune adresse, aucun dépôt, aucun site n'est montré** : le lien s'obtient
  en commentant « TERMINAL » pour le recevoir en message privé. Le menu porte
  deux encarts commerciaux lus à l'image : « Équipe Finova — Réserve un appel,
  gratuit et sans engagement » et « Gratuit — Teste ton trading, 10 min ».
  **C4** : la vidéo dit bien « gratuit et sans carte bancaire » (légende
  d'IG-12) ; **non vérifié**, puisque le produit ne s'essaie pas (porte 3).
  Le parcours — lien en privé contre un commentaire, appel à réserver — est
  celui d'une **captation de prospects**, et c'est un constat sur la forme, pas
  un jugement du produit. **L'hypothèse `FinceptTerminal` de la note de R110
  tombe** : Finova est un produit distinct, en français, sans rapport.
  Les six autres « sites » d'IG-12 ne sont pas des dépôts ; un seul nom s'y lit
  en toutes lettres, « FX Replay » (backtest), les autres ne sont que des
  logos et **ne sont pas nommés ici**.
- **IG-43 — neuf dépôts lus à l'image, aucun financier** : alternatives libres
  à Higgsfield, ElevenLabs, Semrush, Notion, Wispr Flow, Asana, Calendly,
  Intercom et Loom.
- **IG-71 — un dépôt** : `HeyPuter/everything`, bureautique, visio, messagerie
  et agenda dans le navigateur. Il mène à une communauté payante (« Le Club
  Automatisé », adresse `skool.com` lue à l'image).
- **IG-48 — aucun dépôt.** La légende décrit cinq **idées de projets**, pas des
  dépôts ; la seule autre vue est un tableau de bord étiqueté « simulated
  data · educational only ». Rien à nommer.
- **IG-79 — trois dépôts nommés dans la légende** : `TradingAgents`, `OpenBB`,
  `Microsoft Qlib`.

## C3 : les fiches d'identité, relevées le 2026-12-30 par `gh api`

| dépôt (vidéo) | licence | dernier commit | archivé | étoiles annoncées → réelles |
|---|---|---|---|---|
| `Autom8AI/Open-Higgsfield-AI` (IG-43) | — | — | — | **404 : le dépôt montré n'existe pas** |
| `debpalash/VoiceStudio` (IG-43) | AGPL-3.0 | 2026-12-30 | non | 101 363 → 138 210 |
| `every-app/open-seo` (IG-43) | MIT | 2026-12-30 | non | 26 433 → 31 780 |
| `AppFlowy-IO/AppFlowy` (IG-43) | AGPL-3.0 | 2026-10-28 | non | 75 701 → 81 089 |
| `OpenWhispr/openwhispr` (IG-43) | MIT | 2026-12-28 | non | 10 753 → 14 428 |
| `opf/openproject` (IG-43) | GPL-3.0 | 2026-12-29 | non | 9 161 → 18 666 |
| `calcom/cal.diy` (IG-43) | MIT | 2026-12-25 | non | 39 448 → 51 180 |
| `chatwoot/chatwoot` (IG-43) | non déclarée (`NOASSERTION`) | 2026-12-30 | non | 38 906 → 42 117 |
| `CapSoftware/Cap` (IG-43) | non déclarée (`NOASSERTION`) | 2026-12-30 | non | 24 386 → 27 316 |
| `HeyPuter/everything` (IG-71) | MIT | 2026-12-18 | non | 4 142 → 18 628 |
| `TauricResearch/TradingAgents` (IG-79) | Apache-2.0 | 2026-12-23 | non | — |
| `OpenBB-finance/OpenBB` (IG-79) | non déclarée (`NOASSERTION`) | 2026-11-29 | non | — |
| `microsoft/qlib` (IG-79) | MIT | 2026-12-07 | non | — |

**Aucun compte d'étoiles n'est gonflé** : les neuf chiffres lus à l'image sont
tous **sous** le compte du jour, ce qu'explique l'écart de trois à sept semaines
entre la vidéo et la mesure. Le défaut est ailleurs : **un dépôt sur neuf
d'IG-43 n'existe pas** (404), et sa légende annonce « 9 liens » quand son propre
récapitulatif, lu à la dernière vue, n'en liste que **sept**. La licence est
écrite à l'image pour huit dépôts : elle est **juste** pour les six que GitHub
déclare ; pour `chatwoot` (« MIT » à l'image) et `Cap` (« AGPL-3.0 »), GitHub ne
reconnaît pas le fichier de licence, et l'écart n'est pas instruit (porte B).

`OpenBB-finance/OpenBB` est **redirigé** par GitHub vers `openbq-org/OpenBB` :
noté, non instruit (OpenBB n'est pas renoté, C5).

### Les trois portes

| dépôt | porte fermée | décision |
|---|---|---|
| les dix d'IG-43 et IG-71 | **B** — bureautique, voix, SEO, agenda, support client, vidéo : aucune case du terminal | **écartés**, non notés |
| `TradingAgents` | décision antérieure (`gs-quant.md`), **et confirmée à l'image** : l'animation d'IG-79 conclut « Decision: BUY NVDA », stop à −8 %, taille 3 % — un verdict d'achat, que la doctrine interdit | **écarté**, non renoté (C5) |
| `OpenBB` | décision antérieure (`docs/parallele/lots.md`, « écarté en bloc ; on n'en reprend que des URL ») | **écarté**, non renoté (C5) |
| `microsoft/qlib` | **B** — voir plus bas | **écarté**, non noté |

### `microsoft/qlib` : porte B, et pourquoi elle se ferme

`docs/parallele/lots.md` le rangeait en « inspiration seulement » sans l'avoir
passé à la grille. Lu par `gh api` (Gitingest est refusé au pilote : README,
`pyproject.toml`, arbre, `.github/workflows/`, `tests/`) :

- **Ce qu'il calcule** : son README le présente comme une plateforme qui
  « utilise l'IA » pour la recherche quantitative — des modèles qui
  **prévoient des rendements**, puis un backtest de ces prévisions. C'est
  exactement ce que la frontière écrite dans `gs-quant.md` interdit : une
  prévision de prix est un objectif de cours. **Même porte que TimesFM.**
- **Les deux cases voisines sont déjà servies autrement** : tester une règle de
  panier (R120) a son moteur, `bt` + `ffn`, mesuré à R112 ; les fondamentaux
  « tels que connus à une date » (R121) sont livrés depuis les données de la SEC
  (`#1525`), alors que la base point-in-time de Qlib est bâtie sur des données
  chinoises.
- **Ses données** : le jeu officiel est « désactivé temporairement » (README,
  l. 233), remplacé par une source « contribuée par la communauté » ; le
  collecteur lit Yahoo, « et les données peuvent ne pas être parfaites »
  (l. 274).

Faits relevés, **sans total** puisque la porte est fermée : **23 dépendances
directes inconditionnelles**, dont `mlflow`, `redis`, `pymongo`, `jupyter`,
`nbconvert` et `matplotlib` — une pile de notebook et de tracé, le zéro de la
grille pour le poids ; ses classificateurs s'arrêtent à Python 3.12 (le dépôt
tourne en 3.13) ; trois flux de test dans `.github/workflows/` et un dossier
`tests/` fourni.

## IG-48 : les cinq idées, cherchées dans le code

| idée de la légende | chez nous |
|---|---|
| deux agents débattent haussier/baissier sur les dépôts SEC, un troisième juge | **déjà fait**, et sans verdict : `app/services/committee_ranking.py` confronte un côté haussier et un côté baissier sur la même fenêtre et départage par l'observation (`claim_holds`) |
| radar d'achats groupés de dirigeants | **déjà servi** : `GET /screener/insider-cluster-buys` (`app/routes/screener.py`) et l'outil `screener_insider_cluster_buys` |
| inflation personnelle depuis les tickets de caisse | hors périmètre : aucune case du terminal |
| détection de réseaux de mules financières | hors périmètre |
| stress des dirigeants à la voix pendant les conférences de résultats | hors périmètre, et la transcription audio est payante ou lourde (Whisper) : porte A |

## C4 et C6

- **C4** tenu : la promesse « gratuit, sans carte » est **lue**, pas vérifiée.
- **C6** tenu : rien n'est recommandé ; le seul verdict d'achat rencontré est
  celui de l'animation de `TradingAgents`, cité comme motif d'écart.

## Décision

- **Les six candidats sont tranchés, et aucun n'est retenu.** Dix dépôts
  écartés à la porte B, deux écarts antérieurs confirmés, Qlib écarté à la
  porte B, Finova n'est pas un dépôt et ne s'essaie pas.
- **Ce que la ligne R110 attendait du tri — « trouver le libre là où on
  paie » — ne se trouve pas dans ces vidéos.** Leur sujet est le logiciel
  grand public, pas la finance.
- **Un apport, de méthode** : sur ces vidéos de « dépôts gratuits », les
  comptes d'étoiles et six licences sur huit écrits à l'image se vérifient, mais **un dépôt sur
  neuf n'existait pas** et un compte de liens était faux. La fiche `gh api`
  reste obligatoire avant toute note, même quand l'image affiche une adresse.

## Ce que cette mesure ne prouve pas

- **L'audio n'a pas été transcrit** : ce qui n'est dit qu'à l'oral (les six
  sites d'IG-12, par exemple) n'est pas relevé.
- **Les vues sont prises toutes les cinq secondes** : un écran affiché moins
  longtemps a pu passer entre deux. Les neuf cartes d'IG-43 sont pourtant
  toutes lues, numérotées de 1 à 9.
- **Qlib n'a pas été lu au-delà de son README, de son manifeste et de son
  arbre** : « il prévoit des rendements » vient de sa propre présentation, pas
  de son code ; ses tests ont été listés, pas lus.
- **Finova n'a pas été cherché de nouveau sur le web** : la note de R110 en
  avait déjà mesuré l'absence de trace publique, et la vidéo n'en donne aucune.
