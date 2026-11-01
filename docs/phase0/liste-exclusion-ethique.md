# Phase 0 du lot 2 — les deux sources que personne n'avait sondées, et l'URL qui mentirait sans jamais échouer

> Mesures du 2026-10-31, rejouables par
> `python -m scripts.measure_exclusion_sources` (sous-mesures `klp`, `dbio`,
> `afsc`, `urls`). Résultats bruts : `docs/phase0/liste-exclusion-ethique-mesures.json`.
> La décision qui en découle vit dans `docs/liste-exclusion-ethique.md`.

La Phase 0 commune (`docs/phase0/equipe-fonds.md` §4) a mesuré sept sources :
AFSC, l'OHCHR, OFAC NS-CMIC, les trois listes de sanctions, GLEIF, NBIM et le
NZ Super Fund. Elle a laissé **deux sources que l'arborescence nomme comme socle
sans que quiconque les ouvre** — KLP et DBIO — et **une question qu'aucune des
deux Phase 0 n'a posée** : l'URL de chaque source est-elle stable ?

Les trois taux de rapprochement sont calculés par `_match_names` et
`_clean_name` de `scripts.measure_equipe_fonds`, **importés et non recopiés** :
deux normalisations de nom différentes rendraient deux taux qu'on croirait
comparables.

---

## 1. KLP est la MEILLEURE source à noms seuls du lot, et elle était hors mesure

Le classeur `KLP List per October 2026.xlsx` (106 460 octets) est en
libre-service, daté **du mois courant** — à comparer aux 16 mois du pivot AFSC.

| | mesure |
|---|---:|
| lignes du classeur | **940** |
| dont un nom en colonne « Excluded companies » | **785** |
| dont un nom en colonne « Re-included companies » | **155** |
| lignes portant une date en « Exclusion revoked » | **155** |
| lignes sans aucun nom | **0** |
| noms exclus distincts | **785** |

**LE PIÈGE EST DANS L'EN-TÊTE, et il inverse le sens de 155 lignes.** La feuille
porte **deux** colonnes de noms — `Excluded companies` et
`Re-included companies` — plus deux colonnes de dates (`Excluded`,
`Exclusion revoked`). Un lecteur qui prend « la » colonne de noms, ou qui
concatène, range **155 sociétés RÉINTÉGRÉES parmi les exclues** : exactement
l'inverse de ce que le lot sert. Le contrôle interne est propre et il faut
l'exiger à l'ingestion : **155 noms réintégrés pour 155 dates de révocation**,
et 785 + 155 = 940.

Le motif est publié **par ligne**, et les dix classes couvrent une partie du
périmètre du lot 3 :

| critère KLP | lignes |
|---|---:|
| Coal production | 335 |
| Conduct based | 239 |
| Gambling | 133 |
| Alcohol production | 88 |
| Controversial weapons | 54 |
| Tobacco production | 37 |
| Coal power production | 24 |
| Oil sand | 16 |
| Cannabis production | 13 |
| Adult Entertainment | 1 |

Rapprochement avec `universe` (127 143 lignes) :

| | KLP | AFSC (Phase 0 commune) |
|---|---:|---:|
| nom exact | **113 / 785 = 14,39 %** | 66 / 255 = 25,88 % |
| après nettoyage des formes juridiques | **305 / 785 = 53,25 %** | — |
| ticker exact | **aucune colonne de ticker** | 144 / 255 = 56,47 % |

**Le nettoyage des formes juridiques multiplie le rapprochement par 3,7** (113 →
305). C'est la mesure qui justifie l'ordre « nom exact, puis nom nettoyé » du
plan, sur une source que le plan ne chiffrait pas.

**Et le refus de `WRatio` est confirmé sur une SECONDE source.** Sur un
échantillon de 200 noms non rapprochés, à seuil 90 :

| scoreur | candidats | après la garde de longueur |
|---|---:|---:|
| `WRatio` | 184 | 72 |
| `token_sort_ratio` | **26** | **26** |
| `ratio` | 17 | 17 |

La Phase 0 commune l'avait mesuré sur AFSC (131 candidats de bruit contre 9
bons). Deux sources, même verdict : **jamais `WRatio`**.

---

## 2. L'URL de KLP porte une EMPREINTE, et la date n'est que dans son nom

```
/_/attachment/inline/f1f3be45-…-4984b135455b:679b5b6f10f33bcae6c619597bafc702b30657aa/KLP%20List%20per%20October%202026.xlsx
```

Deux faits mesurés, et c'est leur conjonction qui est dangereuse :

1. **l'URL change à chaque mise à jour** (UUID + empreinte SHA-1 dans le
   chemin) ;
2. **ni le fichier ni la page ne servent `Last-Modified`** — la seule date
   publiée est **dans le nom du fichier** (« per October 2026 »).

Coder cette URL en dur donne donc le pire mode de panne du lot : le job
**réussit** tous les jours, télécharge éternellement la version d'octobre 2026,
et `/health` affiche la fraîcheur de notre TÉLÉCHARGEMENT. Rien ne crie. Le lien
doit être **découvert dans la page** à chaque exécution, et la date de la liste
**lue dans le nom du fichier** — un fichier dont le nom ne porte pas de mois est
un refus, pas une valeur par défaut.

### Les sept autres URL, mesurées une à une

| source | codable en dur | `Last-Modified` servi |
|---|:--:|---|
| AFSC (fichier public) | oui | **Thu, 31 Jul 2025** — figé |
| OFAC `CONS_PRIM.CSV` | oui | Wed, 28 Oct 2026 |
| ONU, Conseil de sécurité | oui | Fri, 30 Oct 2026 |
| UE, liste consolidée (FSF) | **non** (`?token=`) | Fri, 23 Oct 2026 |
| Royaume-Uni, FCDO | oui | Fri, 30 Oct 2026 |
| GLEIF ISIN↔LEI | **non** (UUID par version) | aucun |
| NBIM (page HTML) | oui | aucun |
| KLP (classeur) | **non** (empreinte) | aucun |

Trois conséquences pour l'ingestion :

- **quatre sources datent leur fichier** (OFAC, ONU, UE, Royaume-Uni), toutes à
  moins de 8 jours : leur seuil d'âge dans `/health` peut porter sur la date de
  la LISTE ;
- **quatre ne la datent pas** (AFSC gelé, GLEIF, NBIM, KLP) : leur seuil ne peut
  porter que sur la date de notre ingestion, et la date de la liste doit être
  **servie à côté**, avec son âge, jamais confondue avec elle ;
- le jeton de l'UE n'est pas un secret — il décode `token-2017` — mais il reste
  un paramètre qui peut être révoqué : il est nommé dans le code, pas deviné.

**La garde de la mesure elle-même a failli manquer le cas GLEIF.** Le premier
relevé classait son URL « codable en dur » : le motif ne cherchait qu'une
empreinte de 32 ou 40 caractères hexadécimaux, pas un **UUID à tirets**. La
correction est dans le script (`measure_urls`), et la leçon est la même que
celle des compteurs d'outils MCP : un motif écrit pour une forme ne voit pas
l'autre.

---

## 3. AFSC : les pages répondent **403**, donc le lien ne peut PAS être découvert

| | mesure |
|---|---|
| `investigate.afsc.org/` | **HTTP 403**, 560 octets |
| `afsc.org/investigate` | **HTTP 403**, 560 octets |
| le fichier figé par la Phase 0 commune | **HTTP 200**, 47 592 octets |
| sa date | **Thu, 31 Jul 2025 16:07:01 GMT** |
| un fichier plus récent est-il publié ? | **non détectable** (pages refusées) |

Le pivot du lot est donc **inchangé depuis 16 mois**, confirmé par l'en-tête HTTP
de la source elle-même et par un octet pour octet identique à la Phase 0
commune. Et contrairement à KLP, **on ne peut pas découvrir son lien** : la
porte d'entrée nous refuse. Deux conséquences, assumées :

1. l'URL figée est le SEUL chemin automatisable, et sa fraîcheur est celle d'un
   fichier qui ne bouge pas ;
2. un seuil d'âge posé sur la **date de la liste** AFSC serait donc en alerte
   **en permanence**, ce que le dépôt proscrit (« une alerte qui se déclenche
   sans qu'il y ait rien à faire apprend à ne plus la lire »). Le seuil porte
   sur notre ingestion ; `list_date` est servie comme donnée, avec son âge.

---

## 4. DBIO est REFUSÉ, et c'est le rapport lui-même qui le dit

La sous-mesure `dbio` a d'abord été fausse, et de deux façons qu'il faut écrire :

- **le site canonique sert d'abord une TRADUCTION.** Le premier PDF de
  `dontbuyintooccupation.org` est le résumé **en arabe** de l'édition IV
  (1 277 519 octets, 16 pages). « Prendre le premier PDF assez gros » mesurait
  donc un résumé et concluait « pas d'annexe » ;
- **le rapport complet n'est pas sur le site canonique** : les seuls liens
  trouvés y sont des résumés de 2021 (néerlandais, espagnol, français). Le
  rapport DBIO V (**5 765 943 octets, 120 pages, 0 page sans texte**, publié le
  **25/11/2025**) n'a été obtenu que par un **miroir de membre de la coalition**
  (Rights Forum).

Mais la mesure qui tranche n'est aucun de ces deux faits, ni un taux de
rapprochement : **c'est le critère de sélection que le rapport publie**. Page 29,
les trois conditions d'entrée exigent que la société soit documentée dans **« UN
Database; Who Profits; and AFSC Investigate »** ; page 34, l'annexe 2 précise que
« the profile is taken from the company profiles listed in the Who Profits
database and/or AFSC Investigate database ». Les cinq marqueurs sont vérifiés
`true` dans le JSON.

**DBIO n'est donc pas une liste de plus : c'est l'union de listes que le lot lit
déjà** (l'OHCHR et AFSC), augmentée de Who Profits, et son apport propre porte
sur les **institutions financières européennes** — des banques, pas l'activité de
la société. Ses 104 sociétés ne peuvent pas ajouter une appartenance que le
socle n'a pas déjà.

S'y ajoute le coût : l'annexe n'est pas un tableau mais **120 pages de profils
rédigés**. L'extracteur par ligne y rend **89 « noms » dont 0 rapproché**, et les
exemples montrent ce qu'il a réellement lu — des notes de bas de page
(`See https://docs.un.org/en/A/HRC/56/55`). Écrire un extracteur fiable sur ce
document se paierait pour **zéro appartenance nouvelle**.

Décision : **DBIO quitte le socle du lot 2** et reste un outil de recoupement
humain, au même rang que Who Profits, Storebrand et bl00d.money — le rang que
l'arborescence leur donne déjà. Le jour où la coalition publierait un fichier
structuré, la mesure à refaire est celle-ci : apporte-t-il une société que ni
l'OHCHR ni AFSC ne portent ?

---

## 5. Ce que cette Phase 0 change au plan du lot 2

| point du plan | ce que la mesure dit |
|---|---|
| « NZ Super Fund et **KLP** (armes controversées, motif par ligne) » | KLP est **bien plus** que les armes controversées : **dix** critères, 785 sociétés, et le **meilleur** rapprochement à noms seuls du lot (53,25 %). Il entre au socle, au rang 2 derrière AFSC |
| « **DBIO** » | **refusé** sur son propre critère de sélection : union d'AFSC, de l'OHCHR et de Who Profits. Recoupement humain seulement |
| URL des sources | **trois sur huit** ne sont pas codables en dur ; KLP doit être **découvert dans sa page** et sa date **lue dans le nom du fichier** |
| seuil d'âge dans `/health` | **deux régimes**, pas un : la date de la LISTE pour les quatre sources qui la servent, la date de notre INGESTION pour les quatre autres — et pour AFSC, dire que la liste a 16 mois plutôt que de l'alerter tous les jours |
| rapprochement approché | `token_sort_ratio`, jamais `WRatio` — **confirmé sur une seconde source** |

Ce que cette Phase 0 n'a **pas** mesuré, et qu'il ne faut pas croire mesuré :
le coût d'ingestion réel de chaque source (lignes écrites, secondes), le
comportement des quatre listes de sanctions sur une semaine (une seule date de
`Last-Modified` par source a été relevée), et Who Profits — que DBIO nomme comme
base primaire alors que l'arborescence le classe en recoupement.
