# Liste d'exclusion éthique — sept sources, et le même piège dans deux d'entre elles

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Les mesures qui la justifient vivent dans
> `docs/phase0/liste-exclusion-ethique.md` et `docs/phase0/equipe-fonds.md` §4,
> et sont rejouables par `python -m scripts.measure_exclusion_sources`.

**Décision** : sept listes publiées sont rechargées chaque samedi, écrites en
ajout seul avec leur date et leur URL de preuve, rapprochées de `universe` par
trois méthodes déterministes dont **une est refusée sur quatre sources**, et
servies par trois routes et trois outils MCP **de lecture**. Aucun verdict n'est
rendu ici : une exclusion est l'appartenance littérale d'un nom à une liste
datée.

---

## 1. Ce que le lot sert, et à qui

`GET /api/v1/exclusions/check?symbols=…` répond « ces titres sont-ils sur une
liste ? » et c'est l'appel que l'équipe du fonds doit faire **avant toute
proposition, même fictive**. Les deux autres routes disent ce que vaut la
réponse (`/sources`) et laissent lire les listes (`/exclusions`).

Trois tables, et la ligne de partage est celle de la preuve :

| table | ce qu'elle porte | durée de vie |
|---|---|---|
| `exclusion_entry` | ce qu'une liste **publiée** dit, mot pour mot | un instantané |
| `exclusion_match` | ce que **nous** en déduisons sur notre univers | permanente |
| `exclusion_source_state` | l'état du dernier passage, par source | en place |

Les mélanger ferait disparaître ce qui rend une exclusion défendable : le
rapprochement est une opération **séparée, faillible**, dont la méthode doit
rester lisible ligne par ligne.

**L'unicité `(source, snapshot_date, name_clean)` coûte 20 lignes sur 5 040**, et
elles ont été regardées une à une : ce sont toutes **le même groupe sous deux
formes** (`Rolls-Royce Holdings PLC` / `Rolls-Royce PLC`, `BAE Systems PLC` /
`BAE Systems Holdings Inc`, `Heineken Holding NV` / `Heineken NV`…) ou des
doublons verbatim. Aucune exclusion n'est perdue, et le compte est servi par
l'ingestion plutôt que tu.

---

## 2. LE MÊME PIÈGE EXISTE DANS DEUX SOURCES, et il inverse le sens des lignes

**KLP** range ses sociétés réintégrées dans une **seconde colonne de la même
feuille** : `Excluded companies` et `Re-included companies`, soit 940 lignes =
**785 + 155**. Un lecteur qui prend « la » colonne de noms, ou qui concatène,
range 155 sociétés **réintégrées** parmi les exclues.

**L'OHCHR** fait la même chose dans l'autre sens : son rapport porte **deux
annexes** — la « List A: Business enterprises involved in listed activities » et
la « List B: Business enterprises **no longer** involved ». Balayer le document
entier exclut une société **parce qu'elle est sortie de la base**.

Les deux parseurs sont donc bornés, et **refusent de lire** quand la borne
manque : pas de colonne « Excluded companies » ⇒ refus ; pas de titre « Annex I
… List A » ⇒ refus. Un refus garde la dernière liste écrite ; une lecture trop
large produirait une exclusion fausse, et une exclusion fausse est pire qu'une
absence de données : elle interdit un titre.

---

## 3. `name_clean` est REFUSÉ sur quatre sources, et c'est mesuré

Trois méthodes déterministes, de la plus forte à la plus faible :

| méthode | ce qu'elle compare | mesuré |
|---|---|---|
| `ticker_exact` | le ticker **publié** par la source | 144 / 255 sur AFSC (56,47 %) |
| `name_exact` | le nom publié, à la casse près | 1 062 paires sur les sept sources |
| `name_clean` | les noms nettoyés de leur forme juridique | ×3,7 sur KLP (113 → 305 noms) |

**Le nettoyage de la forme juridique est juste sur une liste de sociétés et
faux sur une liste de sanctions**, parce que la forme juridique y est
précisément ce qui distingue deux entités :

| nom de liste | rapproché à tort | lignes |
|---|---|---|
| **ENEL LLC** (russe, UK) | **Enel SpA**, l'électricien italien | 11 |
| **ADF** (groupe armé, ONU) | ADF Group Inc. | 2 |
| **AVAX** (ONU) | Avax S.A. | 2 |
| AMANA (UK) | amana inc. | 1 |

`name_clean` est donc **refusé** sur `ofac_ns_cmic`, `un_sc`, `eu_fsf` et
`uk_fcdo` — 245 paires écartées, et le compte est servi dans le rapport du job
plutôt que tu. Les mêmes listes gardent `name_exact`, et la mesure dit pourquoi :
Evraz, Rosneft, Severstal, Sovcombank, Tatneft, VTB, Polyus, Petropavlovsk,
Nizhnekamskshina, Sistema, et les 21 noms chinois d'OFAC sont tous réellement
cotés et réellement listés. La liste de l'ONU rapproche alors **zéro** titre, et
c'est la bonne réponse.

**La quatrième méthode n'est pas automatique.** `token_sort_ratio` propose,
`scripts/propose_exclusion_matches.py` l'affiche, et seul `--accept` grave une
ligne `approx_human` avec son `validated_at`. `WRatio` est refusé pour de bon :
184 candidats de bruit contre 26, et « Agrifood Marketing Ltd. » rapproché de
« d m ».

**Et la garde qu'on n'a PAS posée.** Refuser un nom qui résout trop de lignes
paraissait prudent : c'est faux. Les quatre noms de liste au-dessus de 25 lignes
d'univers sont **Alphabet (35), Berkshire Hathaway (26), Volkswagen (38) et
POSCO (42)** — exactement les sociétés qu'il faut reconnaître. L'éventail est
donc **servi** (`match_notes`), jamais refusé.

---

## 3 bis. Le défaut le plus silencieux du lot : une clé DÉRIVÉE puis STOCKÉE

`exclusion_entry.name_clean` est écrit à l'ingestion ; les rapprochements, eux,
peuvent être recalculés. **Changer la règle désynchronise les deux**, et le cas
a été rencontré sur des données réelles : KLP publie « Boeing Co/The », stocké
sous `boeing co the`. Après correction de `clean_name`, le rapprochement
recalculé portait `boeing`, la route ne joignait plus rien, et **Boeing perdait
sa ligne « Controversial weapons » sans aucune erreur** — il restait exclu par
AFSC pour « Occupations », donc rien ne clignotait.

Deux conséquences, et un test épingle chacune :

1. **la clé de jointure est celle que l'ENTRÉE porte** ; la règle courante ne
   sert qu'à CHERCHER dans l'univers. C'est la même leçon que les versions de
   clé de cache du dépôt, appliquée à une valeur dérivée stockée ;
2. **une modification de la règle exige `--rematch`**, qui recalcule les
   rapprochements de l'instantané courant sans rien télécharger. Sans lui, la
   correction n'arrive qu'au prochain changement du fichier source — c'est-à-dire
   jamais, pour AFSC.

`--rematch` n'efface rien : un rapprochement validé à la main ne doit jamais
être supprimé par un job, donc les liens devenus orphelins après un changement
de règle restent en base, inertes (ils ne joignent aucune entrée).

**Et la correction qui a produit ce défaut valait la peine** : l'article tombe
désormais DANS la boucle de nettoyage, parce que l'univers écrit « Boeing
Company (The) » — article en FIN, donc les formes juridiques ne tombaient plus.
La variante « article retiré après la boucle » a été écrite, mesurée à **+0**, et
jetée. La bonne version vaut **+8 noms rapprochés** (KLP 419 → 427), zéro
nouvelle clé au-dessus de 25 lignes, zéro clé vide.

## 4. Deux régimes de date, et un seuil d'âge qui ne porte pas sur la donnée

`list_date` est la date que la **source** publie ; `snapshot_date` est le jour
où **nous** avons lu. Trois sources sur sept ne datent pas leur fichier.

| source | lignes | date de la liste | où elle se lit |
|---|---:|---|---|
| AFSC | 255 | 2025-07-31, **figée** | en-tête HTTP |
| OHCHR | 212 / **214** numérotées | — | en-tête HTTP |
| KLP | 785 | 2026-10-01 | **dans le nom du fichier** |
| OFAC NS-CMIC | 68 | — | en-tête HTTP |
| ONU | 274 | 2026-10-31 | attribut `dateGenerated` |
| UE | 1 779 | 2026-10-23 | attribut `generationDate` |
| Royaume-Uni | 1 667 | 2026-10-30 | élément `<DateGenerated>`, en **JJ/MM/AAAA** |

Trois émetteurs, trois endroits, trois formats : supposer un format commun
servait « liste non datée » pour une liste parfaitement datée.

**Le seuil d'âge de `/health` porte sur la date de VÉRIFICATION**
(`exclusion_source_state.last_checked_on`), pas sur l'instantané. La raison est
mesurée : on n'écrit un instantané que si le fichier a changé, et le fichier
public d'AFSC n'a pas bougé depuis 16 mois — un seuil sur `snapshot_date`
crierait en permanence sur une source en parfait état, et une alerte qui se
déclenche sans qu'il y ait rien à faire apprend à ne plus la lire. L'âge de
chaque liste est servi séparément par `/exclusions/sources`.

Ordre invariant du dépôt : `min_interval_days` **5** < cadence **7** (samedi
04:00 UTC) < `max_age_days` **10**.

---

## 5. L'empreinte remplace la décision d'âge

Le job compare le **SHA-256** du fichier téléchargé à la dernière empreinte
connue et n'écrit un instantané que si elle a changé. Sans cette garde, sept
sources rechargées quotidiennement feraient **5 040 lignes par jour**, soit 1,8
million par an, pour des listes dont trois bougent par mois.

Quatre issues, et un booléen les confondrait :

| `last_outcome` | sens |
|---|---|
| `written` | la liste a changé, l'instantané est écrit |
| `unchanged` | le fichier est identique au dernier lu |
| `unreachable` | la source est muette — **sa dernière liste continue d'être servie** |
| `refused` | le fichier a changé de forme, et on refuse de le deviner |

C'est cette table qui tient la phrase du plan — « une source muette garde sa
dernière liste et le dit, jamais une liste vide ». `exclusion_entry` ne pouvait
pas la tenir : une source injoignable n'y écrit rien, et « rien » y serait
indiscernable de « jamais ingérée ».

---

## 6. Quatre sources écartées, chacune sur une mesure

| écartée | motif mesuré |
|---|---|
| **DBIO** | refusé par son **propre critère de sélection** : le rapport exige que la société soit documentée dans « UN Database; Who Profits; and AFSC Investigate » et ses profils en sont « taken from ». C'est l'union de listes déjà lues ici. Annexe = 120 pages de profils rédigés, où l'extraction par ligne rend 89 « noms » dont **0 rapproché** (des notes de bas de page) |
| **NBIM** | page HTML **sans date de publication**, dont le corps change entre deux chargements : aucun seuil d'âge n'a de sens dessus. 287 candidats pour 8,71 % de rapprochement |
| **NZ Super Fund** | les 27 « candidats » extraits sont de la navigation (« Artboard », « Beliefs ») : il n'y a pas de liste dans cette page |
| **GLEIF ISIN↔LEI** | **aucun nom** (en-tête `LEI,ISIN` sur 9 351 997 lignes) : il ne peut pas servir le rapprochement par nom qu'on lui confiait, et `universe` n'a aucune colonne où poser l'ISIN qu'il résoudrait |

Elles sont **servies** par `/exclusions/sources` avec leur motif : une absence
expliquée vaut mieux qu'une absence muette. Who Profits, Storebrand et
bl00d.money restent des outils de recoupement humain, comme l'arborescence les
classe déjà.

**Le socle ne lit que des FICHIERS.** La seule page lue est celle de KLP, et
elle l'est pour **découvrir un lien** — son URL porte un UUID et une empreinte
SHA-1, donc la coder en dur donnerait un job qui réussit pour toujours sur la
version d'octobre 2026, sans que rien ne crie. C'est le pire mode de panne du
lot.

---

## 7. Ce que ce lot ne fait pas

- **aucun verdict charia** : il se vérifie à la main sur Musaffa, hors de cette
  API, et le payload le dit ;
- **aucun jugement par modèle** : jamais « cette société a-t-elle des liens
  avec… » posé à un LLM ou au web. Une exclusion est une ligne d'une liste
  publiée, citée avec sa date et son URL ;
- **aucune route ni outil MCP d'écriture** : les listes sont rechargées par un
  script, et un rapprochement approché n'entre en base que validé à la main. La
  clé partagée part dans le bundle du front, donc une route d'écriture
  laisserait modifier depuis les devtools la liste qui interdit de proposer un
  titre ;
- **`excluded: false` n'est jamais servi seul** : `coverage.sources_checked` et
  `verdict_is_complete` disent sur combien des sept sources le « non » s'appuie.
  Un « non » adossé à deux sources est un trou d'ingestion, et le prendre pour
  un feu vert est le seul vrai danger de ce lot ;
- **un nom non rapproché reste une exclusion** : l'essentiel des listes porte
  des sociétés non cotées — 212 sociétés à l'OHCHR, dont la plupart ne sont pas
  en bourse — donc l'absence de symbole n'est pas l'absence d'exclusion.

## 8. Rejouer et exploiter

```bash
python -m scripts.refresh_exclusions                   # les sept sources
python -m scripts.refresh_exclusions --source klp      # une seule
python -m scripts.refresh_exclusions --dry-run         # décide, n'écrit rien
python -m scripts.propose_exclusion_matches            # candidats approchés
python -m scripts.propose_exclusion_matches --accept klp "Betsson AB" BETS-B.ST
python -m scripts.measure_exclusion_sources            # les mesures de Phase 0
```

Licences : usage personnel, citation, **aucune redistribution**. Chaque entrée
porte l'URL qui la prouve.
