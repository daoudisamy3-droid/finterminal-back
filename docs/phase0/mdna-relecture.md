# D92 — un MD&A lisible qui sort par moments illisible : page non servie ou section non découpée

Mesuré le **2026-12-05 entre 08:09 et 08:11 UTC** depuis le pilote local,
`python -m scripts.measure_mdna_relecture --fetch` ; le jugement se rejoue sans
réseau sur `mdna-relecture-brut.json` (`python -m scripts.measure_mdna_relecture`).

## Le symptôme (ligne D92)

En livrant F63, le MD&A du 10-Q et du 10-K de `TTAN` et du 10-Q de `TMDX` est
sorti `document_unreadable` / `AttributeError`, puis s'est lu une heure plus
tard ; le 10-Q `0001638826-26-000094` de `TTAN` est sorti `mdna_not_extracted`
avec `chars: null`, raison cachée 30 jours. Question : une page que la SEC n'a
pas servie peut-elle finir en raison cachée ?

## Ce que fait edgartools 5.49 quand la soumission ne vient pas (lu dans le code)

`Filing.sgml()` lit la soumission `.txt`. Sur une erreur « de contenu »
(réponse vide, page d'erreur HTML), il **se rabat sans lever** sur
`FilingSGML.from_homepage` : un objet à **en-tête vide**, sans contenu en
mémoire. `Filing.html()` va alors chercher le document principal par la page
d'index ; s'il n'y est pas, `None.download` / `None.empty` lève
`AttributeError` — l'erreur de R47-0b et de D92. Si la page d'index le donne,
le document est le même et le découpage aussi.

Le repli se voit donc **avant** le découpage : `filing.sgml().header.text`
est vide (épinglé hors réseau sur le vrai edgartools,
`test_d92_the_homepage_fallback_of_edgartools_has_an_empty_header`).

## Protocole (critères fixés dans le script avant la lecture)

Panel par règle : les 7 titres domestiques de 13-1, leurs 3 rapports les plus
récents du gel `resultats-texte-brut.json` (les trois accessions de D92 en
font partie) — **21 documents**, référence = l'issue de 13-1. Trois passes,
chaque lecture sur un `Filing` neuf, **cache disque d'edgartools coupé**
(sinon la première lecture réussie se sert pour toujours depuis le disque).

- C1 : toute lecture qui diffère de 13-1 a une soumission non servie ;
- C2 : lectures « page d'index » dont l'issue serait cachée en
  `mdna_not_extracted` ;
- C3 : les documents `none` en 13-1 restent `none` à chaque lecture servie.

## Résultat

| | |
|---|---|
| lectures | **63** (21 × 3), 1,7 s médiane, 8,5 s max |
| soumission servie (`txt`) | **63 sur 63** — aucun repli sur la page d'index |
| issues différentes de 13-1 | **0** → C1 tenu |
| C2 | **0 lecture de repli**, donc rien à compter : non observé |
| C3 | **3 documents** (`TTAN` 2026-09-08 et 2026-06-05, `MPWR` 2026-05-04) `none` aux 3 passes, page lue → tenu |

Sur ces trois documents, edgartools écrit lui-même la cause à chaque lecture :
« falling back to legacy parser for 'Part I, Item 2' … New parser sections
available: ['part_i_item_1', … » — la page est là, c'est la rubrique qui
manque à son découpage. **Le `mdna_not_extracted` de `0001638826-26-000094`
servi par D92 est donc juste** : 13-1 l'avait déjà en novembre, et le MCP le
sert encore à l'identique après cette mesure (`chars: null`).

**Ce que la mesure ne montre pas** : l'intermittence elle-même. Trois passes
en deux minutes, un samedi matin, ne l'ont pas reproduite ; sa fréquence reste
non mesurée. Le défaut se tranche donc par le code, pas par un compte.

## Ce qui en sort pour `app/`

- Une lecture dont la soumission n'est pas venue (en-tête vide) **n'est jamais
  découpée** : rien de ce qui s'y trouverait ou manquerait ne dit quelque chose
  du document.
- Elle **se refait une fois** sur un `Filing` neuf, sous le même plafond de
  18 s (lecture médiane 1,7 s ici, 6,4 s en 13-1).
- Deux fois sans soumission : **503** (`submission not served`), rien de
  caché — la même famille qu'une panne réseau, jamais `document_unreadable`.
- `mdna_not_extracted` ne sort plus que d'une page servie ; il reste caché
  30 jours (C3 : stable).
